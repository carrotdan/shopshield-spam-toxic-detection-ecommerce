from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import write_audit
from app.core.errors import not_found, validation_error
from app.db.models import Rule
from app.db.session import get_db
from app.deps import Principal, require_roles
from app.moderation.rules import MAX_PATTERN_LENGTH, is_safe_regex

router = APIRouter(prefix="/v1/rules", tags=["rules"])

KINDS = ("blacklist", "whitelist_phone", "whitelist_domain", "whitelist_phrase")


class RuleBody(BaseModel):
    kind: str = Field(pattern="^(" + "|".join(KINDS) + ")$")
    pattern: str = Field(min_length=1, max_length=500)
    is_regex: bool = False
    action: str | None = Field(default=None, pattern="^(review|hide)$")
    label: str | None = Field(default=None, pattern="^(toxic|spam)$")
    enabled: bool = True


class RuleUpdateBody(BaseModel):
    pattern: str | None = Field(default=None, min_length=1, max_length=500)
    is_regex: bool | None = None
    action: str | None = Field(default=None, pattern="^(review|hide)$")
    label: str | None = Field(default=None, pattern="^(toxic|spam)$")
    enabled: bool | None = None


def _validate(body: RuleBody | RuleUpdateBody, current: Rule | None = None) -> None:
    is_regex = body.is_regex if body.is_regex is not None else bool(current and current.is_regex)
    pattern = body.pattern if body.pattern is not None else (current.pattern if current else "")
    if not pattern:
        raise validation_error("pattern is required")
    if is_regex and not is_safe_regex(pattern):
        raise validation_error(
            "regex pattern is invalid or unsafe", {"max_length": MAX_PATTERN_LENGTH}
        )


def _out(rule: Rule) -> dict:
    return {
        "id": str(rule.id),
        "kind": rule.kind,
        "pattern": rule.pattern,
        "is_regex": rule.is_regex,
        "action": rule.action,
        "label": rule.label,
        "enabled": rule.enabled,
        "created_at": rule.created_at.isoformat(),
    }


def _own_rule(db: Session, principal: Principal, rule_id: UUID) -> Rule:
    rule = db.scalar(select(Rule).where(Rule.id == rule_id, Rule.tenant_id == principal.tenant_id))
    if rule is None:
        raise not_found("Rule not found")
    return rule


@router.get("")
def list_rules(
    principal: Principal = Depends(require_roles("owner")), db: Session = Depends(get_db)
) -> dict:
    rows = db.scalars(
        select(Rule).where(Rule.tenant_id == principal.tenant_id).order_by(Rule.created_at)
    ).all()
    return {"items": [_out(row) for row in rows]}


@router.post("", status_code=201)
def create_rule(
    body: RuleBody,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> dict:
    _validate(body)
    rule = Rule(
        tenant_id=principal.tenant_id,
        kind=body.kind,
        pattern=body.pattern,
        is_regex=body.is_regex,
        action=body.action,
        label=body.label,
        enabled=body.enabled,
    )
    db.add(rule)
    db.flush()
    write_audit(
        db,
        action="rule.create",
        user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        entity="rule",
        entity_id=rule.id,
        meta={"kind": rule.kind},
    )
    db.commit()
    db.refresh(rule)
    return _out(rule)


@router.put("/{rule_id}")
def update_rule(
    rule_id: UUID,
    body: RuleUpdateBody,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> dict:
    rule = _own_rule(db, principal, rule_id)
    _validate(body, rule)
    changed: dict = {}
    for field in ("pattern", "is_regex", "action", "label", "enabled"):
        value = getattr(body, field)
        if value is not None and value != getattr(rule, field):
            setattr(rule, field, value)
            changed[field] = value
    if changed:
        write_audit(
            db,
            action="rule.update",
            user_id=principal.user_id,
            tenant_id=principal.tenant_id,
            entity="rule",
            entity_id=rule.id,
            meta=changed,
        )
        db.commit()
        db.refresh(rule)
    return _out(rule)


@router.delete("/{rule_id}", status_code=204)
def delete_rule(
    rule_id: UUID,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> Response:
    rule = _own_rule(db, principal, rule_id)
    write_audit(
        db,
        action="rule.delete",
        user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        entity="rule",
        entity_id=rule.id,
        meta={"kind": rule.kind},
    )
    db.delete(rule)
    db.commit()
    return Response(status_code=204)
