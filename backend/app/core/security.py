import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

_hasher = PasswordHasher()
ALGORITHM = "HS256"
API_KEY_PREFIX = "ssk_"


# --- passwords -------------------------------------------------------------


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


# --- JWT -------------------------------------------------------------------


def create_access_token(user_id: UUID, role: str, tenant_id: UUID | None) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "role": role,
        "tenant_id": str(tenant_id) if tenant_id else None,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.JWT_TTL_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Raises `jwt.PyJWTError` when the token is invalid or expired."""
    return jwt.decode(token, settings.JWT_SECRET, algorithms=[ALGORITHM])


# --- API keys --------------------------------------------------------------


def hash_api_key(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Return `(full_key, prefix, sha256_hash)`. The full key is shown once."""
    prefix = secrets.token_hex(4)  # 8 characters
    secret = secrets.token_urlsafe(32)
    full = f"{API_KEY_PREFIX}{prefix}_{secret}"
    return full, prefix, hash_api_key(secret)


def api_key_matches(secret: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_api_key(secret), stored_hash)


def split_api_key(full: str) -> tuple[str, str] | None:
    """`ssk_<prefix>_<secret>` -> `(prefix, secret)`."""
    if not full.startswith(API_KEY_PREFIX):
        return None
    rest = full[len(API_KEY_PREFIX) :]
    prefix, sep, secret = rest.partition("_")
    if not sep or not prefix or not secret:
        return None
    return prefix, secret


# --- personal data ---------------------------------------------------------


def author_key(tenant_salt: str, identifier: str) -> str:
    """HMAC-SHA256 of the reviewer identifier; the raw identifier is never stored."""
    return hmac.new(
        tenant_salt.encode(), identifier.strip().lower().encode(), hashlib.sha256
    ).hexdigest()


# --- channel credentials ---------------------------------------------------


def get_fernet() -> Fernet:
    if not settings.SECRETS_KEY:
        raise RuntimeError("SECRETS_KEY is not set")
    return Fernet(settings.SECRETS_KEY.encode())


def encrypt_json(payload: str) -> bytes:
    return get_fernet().encrypt(payload.encode())


def decrypt_json(blob: bytes) -> str:
    """Raises `RuntimeError` when the key is missing or the blob is not decryptable."""
    try:
        return get_fernet().decrypt(blob).decode()
    except InvalidToken as exc:
        raise RuntimeError("channel credentials cannot be decrypted") from exc
