"""Golden cases 1-18 from docs/03, as table-driven tests of the pure `decide()`."""

import json
from pathlib import Path

import pytest

from app.moderation.decide import decide
from app.moderation.normalize import normalize
from app.moderation.policy import merge_policy
from app.moderation.types import Evidence, Signal

GOLDEN = json.loads((Path(__file__).parent / "golden_decisions.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", GOLDEN, ids=[str(case["id"]) for case in GOLDEN])
def test_golden_decision(case):
    views = normalize(case["text"])
    evidence = Evidence(**case.get("evidence", {}))
    signals = [
        Signal(
            layer=item["layer"],
            code=item["code"],
            severity=item["severity"],
            label=item.get("label"),
            detail=item.get("detail", ""),
            meta=item.get("meta", {}),
        )
        for item in case.get("signals_pre", [])
    ]
    policy = merge_policy(case.get("policy"))
    scores = case["scores"]

    result = decide(views, evidence, signals, scores, case.get("rating"), policy)

    expect = case["expect"]
    assert result.decision == expect["decision"]
    assert result.labels == sorted(expect["labels"])
    if "layer" in expect:
        assert result.layer == expect["layer"]
    codes = {signal.code for signal in result.signals}
    for code in expect.get("has_codes", []):
        assert code in codes, f"case {case['id']} expected {code} in {sorted(codes)}"
    for code in expect.get("not_codes", []):
        assert code not in codes, f"case {case['id']} did not expect {code}"


def test_approve_with_l1_rules_signal_and_model_scores_uses_l2_model_layer():
    views = normalize("goi hotline 0901234567")
    evidence = Evidence(whitelisted_contact=True)
    signals = [
        Signal("l1_rules", "whitelist_exempt", "APPROVE", None, "whitelisted contact removed")
    ]
    result = decide(
        views,
        evidence,
        signals,
        {"toxic": 0.05, "spam": 0.10},
        5,
        merge_policy({}),
    )
    assert result.decision == "APPROVE"
    assert result.layer == "l2_model"
