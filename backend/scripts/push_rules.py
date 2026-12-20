"""Push tenant rules from a CSV file into the ShopShield database.

Run from `backend/`:
    python scripts/push_rules.py --csv data/rules.csv --tenant demo --dry-run
    python scripts/push_rules.py --csv data/rules.csv --tenant demo

CSV header: kind,pattern,is_regex,action,label,enabled

- kind: blacklist, whitelist_phone, whitelist_domain or whitelist_phrase
- pattern: rule text, up to 500 characters (regex up to 200 characters)
- is_regex: true or false (default false). Whitelist rules are plain text.
- action: review or hide (blacklist only; leave empty for whitelists)
- label: toxic or spam (blacklist only; leave empty for whitelists)
- enabled: true or false (default true)

Blacklist patterns are matched as whole words or phrases. A plain pattern with
Vietnamese diacritics matches the accented text exactly (`cặc` matches `cặc`,
not `các`). A plain pattern without diacritics matches the folded (lowercase,
unaccented) text, so it covers accented, unaccented and teen-code spellings
(`cac` matches `cặc`, `các` and `cac`). Regular expressions are matched against
both the folded and the accented text. Whitelist phrases are folded and matched
as whole words, so they can be written with or without diacritics.

Blank lines and lines whose first cell starts with `#` are ignored.
Re-running is safe: a rule with the same kind, pattern and is_regex is skipped
when it is identical, and reported as a conflict when it differs.
Each added rule gets one `rule.create` audit-log entry.
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select

from app.api.audit import write_audit
from app.db.models import Rule, Tenant
from app.db.session import SessionLocal
from app.moderation.rules import MAX_PATTERN_LENGTH, is_safe_regex

COLUMNS = ("kind", "pattern", "is_regex", "action", "label", "enabled")
KINDS = ("blacklist", "whitelist_phone", "whitelist_domain", "whitelist_phrase")
ACTIONS = ("review", "hide")
LABELS = ("toxic", "spam")
TRUE_VALUES = {"1", "true", "yes", "y"}
FALSE_VALUES = {"0", "false", "no", "n"}


@dataclass(frozen=True)
class RuleRow:
    kind: str
    pattern: str
    is_regex: bool
    action: str | None
    label: str | None
    enabled: bool


def _parse_bool(raw: str, default: bool, column: str, row_no: int) -> bool:
    value = raw.strip().lower()
    if value == "":
        return default
    if value in TRUE_VALUES:
        return True
    if value in FALSE_VALUES:
        return False
    raise ValueError(f"row {row_no}: {column} must be true or false, got {raw!r}")


def _validate_row(cells: dict[str, str], row_no: int) -> RuleRow:
    kind = (cells.get("kind") or "").strip().lower()
    if kind not in KINDS:
        raise ValueError(f"row {row_no}: kind must be one of {', '.join(KINDS)}")

    pattern = (cells.get("pattern") or "").strip()
    if not pattern:
        raise ValueError(f"row {row_no}: pattern is empty")
    if len(pattern) > 500:
        raise ValueError(f"row {row_no}: pattern is longer than 500 characters")

    is_regex = _parse_bool(cells.get("is_regex") or "", False, "is_regex", row_no)
    action = (cells.get("action") or "").strip().lower() or None
    label = (cells.get("label") or "").strip().lower() or None
    enabled = _parse_bool(cells.get("enabled") or "", True, "enabled", row_no)

    if kind == "blacklist":
        if action not in ACTIONS:
            raise ValueError(f"row {row_no}: blacklist rules need action review or hide")
        if label not in LABELS:
            raise ValueError(f"row {row_no}: blacklist rules need label toxic or spam")
        if is_regex and not is_safe_regex(pattern):
            raise ValueError(
                f"row {row_no}: regex pattern is invalid or unsafe "
                f"(max {MAX_PATTERN_LENGTH} characters, no nested quantifiers)"
            )
    else:
        if action or label:
            raise ValueError(f"row {row_no}: whitelist rules take no action or label")
        if is_regex:
            raise ValueError(f"row {row_no}: whitelist rules are plain text, set is_regex to false")
    return RuleRow(kind, pattern, is_regex, action, label, enabled)


def read_rows(path: Path) -> tuple[list[RuleRow], list[str]]:
    rows: list[RuleRow] = []
    errors: list[str] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError("CSV file is empty; the first row must be the header")
        header = [name.strip().lower() for name in reader.fieldnames]
        missing = [name for name in COLUMNS if name not in header]
        if missing:
            raise ValueError(f"CSV header is missing columns: {', '.join(missing)}")
        reader.fieldnames = header
        for row_no, cells in enumerate(reader, start=2):
            values = {key: (value or "") for key, value in cells.items() if key is not None}
            if all(not value.strip() for value in values.values()):
                continue
            first = values.get(header[0], "")
            if first.strip().startswith("#"):
                continue
            try:
                rows.append(_validate_row(values, row_no))
            except ValueError as exc:
                errors.append(str(exc))
    return rows, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Push ShopShield tenant rules from a CSV file")
    parser.add_argument("--csv", default="data/rules.csv", help="path to the rules CSV file")
    parser.add_argument("--tenant", default="demo", help="tenant slug (default: demo)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="validate the CSV and show changes without writing to the database",
    )
    args = parser.parse_args(argv)

    path = Path(args.csv)
    if not path.is_file():
        print(f"error: CSV file not found: {path}", file=sys.stderr)
        return 1
    try:
        rows, errors = read_rows(path)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if errors:
        print(f"error: {len(errors)} row(s) in {path} are not valid:", file=sys.stderr)
        for message in errors:
            print(f"  - {message}", file=sys.stderr)
        return 1
    if not rows:
        print(f"no rules found in {path} (header only or all rows are comments)")
        return 0

    with SessionLocal() as db:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == args.tenant))
        if tenant is None:
            print(f"error: tenant with slug '{args.tenant}' does not exist", file=sys.stderr)
            return 1

        existing = db.scalars(select(Rule).where(Rule.tenant_id == tenant.id)).all()
        by_key = {(rule.kind, rule.pattern, rule.is_regex): rule for rule in existing}
        added_rows: list[RuleRow] = []
        skipped = 0
        conflicts: list[str] = []

        for row in rows:
            key = (row.kind, row.pattern, row.is_regex)
            current = by_key.get(key)
            if current is not None:
                if (current.action, current.label, current.enabled) == (
                    row.action,
                    row.label,
                    row.enabled,
                ):
                    skipped += 1
                else:
                    conflicts.append(
                        f"{row.kind}: {row.pattern!r} already exists with "
                        f"action={current.action}, label={current.label}, "
                        f"enabled={current.enabled}; CSV asks for action={row.action}, "
                        f"label={row.label}, enabled={row.enabled}"
                    )
                continue

            added_rows.append(row)
            if args.dry_run:
                continue
            rule = Rule(
                tenant_id=tenant.id,
                kind=row.kind,
                pattern=row.pattern,
                is_regex=row.is_regex,
                action=row.action,
                label=row.label,
                enabled=row.enabled,
            )
            db.add(rule)
            db.flush()
            write_audit(
                db,
                action="rule.create",
                user_id=None,
                tenant_id=tenant.id,
                entity="rule",
                entity_id=rule.id,
                meta={"kind": rule.kind},
            )
            by_key[key] = rule

        if not args.dry_run and added_rows:
            db.commit()

    verb = "would add" if args.dry_run else "added"
    print(f"tenant: {args.tenant}")
    print(f"rows read: {len(rows)}")
    print(f"{verb}: {len(added_rows)}")
    for row in added_rows:
        state = "enabled" if row.enabled else "disabled"
        print(f"  + [{row.kind}] {row.pattern} ({state})")
    print(f"already present, skipped: {skipped}")
    if args.dry_run:
        print("dry run: no database changes were made")
    if conflicts:
        print(f"conflicts, not written: {len(conflicts)}", file=sys.stderr)
        for message in conflicts:
            print(f"  ! {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
