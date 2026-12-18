"""L1.5 memory: overrides, exact-text cache, near-duplicate SimHash and author burst.

`decide()` stays pure; this module owns the DB reads and the SimHash maths (docs/03 §L1.5).
"""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Decision, Event, Override, SpamSignature
from app.moderation.normalize import norm_key, normalize


def find_override(db: Session, tenant_id: UUID, norm_hash: str) -> Override | None:
    return db.scalar(
        select(Override).where(Override.tenant_id == tenant_id, Override.norm_hash == norm_hash)
    )


def find_exact_cache(
    db: Session,
    tenant_id: UUID,
    text_hash: str,
    policy_version: int,
    model_version: str,
    exclude_event_id: UUID,
) -> Decision | None:
    """Newest machine decision for the same text, policy version and model version."""
    since = datetime.now(UTC) - timedelta(days=7)
    return db.scalar(
        select(Decision)
        .join(Event, Event.id == Decision.event_id)
        .where(
            Decision.tenant_id == tenant_id,
            Event.text_hash == text_hash,
            Decision.policy_version == policy_version,
            Decision.model_version == model_version,
            Decision.shadow.is_(False),
            Decision.created_at >= since,
            Decision.event_id != exclude_event_id,
        )
        .order_by(Decision.created_at.desc())
        .limit(1)
    )


def count_author_events(db: Session, tenant_id: UUID, author_key: str, window_minutes: int) -> int:
    """Events of the same author inside the window, including the event being processed."""
    since = datetime.now(UTC) - timedelta(minutes=window_minutes)
    return db.scalar(
        select(func.count())
        .select_from(Event)
        .where(
            Event.tenant_id == tenant_id,
            Event.author_key == author_key,
            Event.received_at >= since,
        )
    )


def simhash_64(norm_key: str) -> int:
    """64-bit SimHash over char 5-gram shingles, blake2b(digest_size=8) per shingle."""
    shingles = [norm_key[index : index + 5] for index in range(max(len(norm_key) - 4, 1))]
    vector = [0] * 64
    for shingle in shingles:
        digest = int.from_bytes(hashlib.blake2b(shingle.encode(), digest_size=8).digest(), "big")
        for bit in range(64):
            vector[bit] += 1 if (digest >> bit) & 1 else -1
    value = 0
    for bit in range(64):
        if vector[bit] >= 0:
            value |= 1 << bit
    # `spam_signatures.simhash` is a signed BIGINT.
    return value - (1 << 64) if value >= (1 << 63) else value


SIGNATURE_MAX_AGE_DAYS = 30
NEAR_DUP_MAX_HAMMING = 3


def _bands(value: int) -> dict:
    unsigned = value & ((1 << 64) - 1)
    return {
        "simhash": value,
        "band0": unsigned & 0xFFFF,
        "band1": (unsigned >> 16) & 0xFFFF,
        "band2": (unsigned >> 32) & 0xFFFF,
        "band3": (unsigned >> 48) & 0xFFFF,
    }


def hamming(left: int, right: int) -> int:
    """Bit distance between two 64-bit values (signed or unsigned storage)."""
    mask = (1 << 64) - 1
    return bin((left & mask) ^ (right & mask)).count("1")


def bands_for_norm_key(key: str) -> dict | None:
    """Bands for `spam_signatures`; `None` when the text is too short to be a duplicate."""
    if len(key) < 20 or len(key.split()) < 5:
        return None
    return _bands(simhash_64(key))


def simhash_bands(text: str) -> dict | None:
    """Convenience wrapper: normalise the text, then build the bands."""
    return bands_for_norm_key(norm_key(normalize(text).norm_text))


def find_near_dup(db: Session, tenant_id: UUID, bands: dict) -> tuple[SpamSignature, int] | None:
    """Closest live signature that shares a band and is within the Hamming limit."""
    since = datetime.now(UTC) - timedelta(days=SIGNATURE_MAX_AGE_DAYS)
    rows = db.scalars(
        select(SpamSignature).where(
            SpamSignature.tenant_id == tenant_id,
            SpamSignature.revoked_at.is_(None),
            SpamSignature.created_at >= since,
            or_(
                SpamSignature.band0 == bands["band0"],
                SpamSignature.band1 == bands["band1"],
                SpamSignature.band2 == bands["band2"],
                SpamSignature.band3 == bands["band3"],
            ),
        )
    ).all()
    best: tuple[SpamSignature, int] | None = None
    for row in rows:
        distance = hamming(bands["simhash"], row.simhash)
        if distance <= NEAR_DUP_MAX_HAMMING and (best is None or distance < best[1]):
            best = (row, distance)
    return best
