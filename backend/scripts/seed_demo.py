"""Create the admin, a demo tenant, its owner and moderator, a default channel and an API key.

Run from `backend/`:  python scripts/seed_demo.py
Passwords come from the environment (see `.env.example`). The API key is printed once.
Running it again does not duplicate anything and does not print an existing key.
"""

import secrets
import sys

from sqlalchemy import select

from app.config import settings
from app.core import security
from app.db.models import ApiKey, Channel, Tenant, User
from app.db.session import SessionLocal
from app.moderation.policy import new_tenant_policy

DEMO_SLUG = "demo"


def _require(value: str, env_name: str) -> str:
    if not value:
        print(f"error: {env_name} is not set", file=sys.stderr)
        sys.exit(2)
    return value


def _user(db, email: str, password: str, role: str, tenant_id) -> tuple[User, bool]:
    email = email.lower()
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        return existing, False
    user = User(
        tenant_id=tenant_id,
        email=email,
        password_hash=security.hash_password(password),
        role=role,
    )
    db.add(user)
    db.flush()
    return user, True


def main() -> None:
    admin_password = _require(settings.SHOPSHIELD_ADMIN_PASSWORD, "SHOPSHIELD_ADMIN_PASSWORD")
    owner_password = _require(
        settings.SHOPSHIELD_DEMO_OWNER_PASSWORD, "SHOPSHIELD_DEMO_OWNER_PASSWORD"
    )
    moderator_password = _require(
        settings.SHOPSHIELD_DEMO_MODERATOR_PASSWORD, "SHOPSHIELD_DEMO_MODERATOR_PASSWORD"
    )

    with SessionLocal() as db:
        _, admin_created = _user(db, settings.SHOPSHIELD_ADMIN_EMAIL, admin_password, "admin", None)

        tenant = db.scalar(select(Tenant).where(Tenant.slug == DEMO_SLUG))
        if tenant is None:
            tenant = Tenant(
                name="Demo Shop",
                slug=DEMO_SLUG,
                tenant_salt=secrets.token_hex(32),
                policy=new_tenant_policy(),
            )
            db.add(tenant)
            db.flush()

        owner, owner_created = _user(
            db, settings.SHOPSHIELD_DEMO_OWNER_EMAIL, owner_password, "owner", tenant.id
        )
        _, moderator_created = _user(
            db, settings.SHOPSHIELD_DEMO_MODERATOR_EMAIL, moderator_password, "moderator", tenant.id
        )

        channel = db.scalar(
            select(Channel).where(Channel.tenant_id == tenant.id, Channel.type == "generic_api")
        )
        if channel is None:
            channel = Channel(
                tenant_id=tenant.id, type="generic_api", name="default", status="active"
            )
            db.add(channel)
            db.flush()

        simulator = db.scalar(
            select(Channel).where(Channel.tenant_id == tenant.id, Channel.type == "simulator")
        )
        if simulator is None:
            simulator = Channel(
                tenant_id=tenant.id, type="simulator", name="simulator", status="active"
            )
            db.add(simulator)
            db.flush()

        key_row = db.scalar(select(ApiKey).where(ApiKey.tenant_id == tenant.id))
        full_key = None
        if key_row is None:
            full_key, prefix, key_digest = security.generate_api_key()
            db.add(
                ApiKey(tenant_id=tenant.id, name="demo key", key_prefix=prefix, key_hash=key_digest)
            )

        db.commit()

    admin_state = "(created)" if admin_created else "(exists)"
    print(f"admin:     {settings.SHOPSHIELD_ADMIN_EMAIL} {admin_state}")
    print(f"tenant:    {tenant.slug} {tenant.id}")
    print(f"owner:     {owner.email} {'(created)' if owner_created else '(exists)'}")
    print(
        f"moderator: {settings.SHOPSHIELD_DEMO_MODERATOR_EMAIL} "
        f"{'(created)' if moderator_created else '(exists)'}"
    )
    print(f"channel:   {channel.name} {channel.id} (generic_api)")
    print(f"simulator: {simulator.name} {simulator.id} (simulator)")
    if full_key:
        print(f"api key:   {full_key}")
        print("           Store it now: it is not shown again.")
    else:
        print("api key:   already exists (not shown again; create a new one via POST /v1/api-keys)")


if __name__ == "__main__":
    main()
