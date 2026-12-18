"""Opaque cursor for `(received_at desc, id)` pagination (docs/05).

The hidden queue sorts pending items first, so its cursor also carries the group `rank`
(0 = pending, 1 = resolved). Other lists leave `rank` empty.
"""

import base64
import json
from datetime import datetime
from uuid import UUID

from app.core.errors import validation_error


def encode_cursor(received_at: datetime, event_id: UUID, rank: int | None = None) -> str:
    payload = {"t": received_at.isoformat(), "i": str(event_id)}
    if rank is not None:
        payload["r"] = rank
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID, int | None]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
        rank = payload.get("r")
        if rank not in (None, 0, 1):
            raise ValueError("bad rank")
        return datetime.fromisoformat(payload["t"]), UUID(payload["i"]), rank
    except (ValueError, KeyError, TypeError):
        raise validation_error("invalid cursor") from None
