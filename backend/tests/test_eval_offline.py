"""eval_offline: leakage guard and report generation (docs/09)."""

import csv
import importlib.util
import json
from pathlib import Path

import pytest

from app.ml.dummy_backend import DummyBackend
from app.ml.meta import ModelMeta
from app.moderation.policy import default_policy, merge_policy

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "eval_offline.py"
spec = importlib.util.spec_from_file_location("eval_offline", SCRIPT)
eval_offline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eval_offline)


def write_csv(path: Path, rows: list[dict]) -> Path:
    columns = [
        "id",
        "text",
        "y_toxic",
        "y_spam",
        "rating",
        "source",
        "lang",
        "quality",
        "neg_legit",
        "variant",
        "split_id",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})
    return path


def rows(split_id: str = "test-v2") -> list[dict]:
    return [
        {
            "id": "1",
            "text": "Hang ok, giao nhanh",
            "y_toxic": 0,
            "y_spam": 0,
            "rating": 5,
            "source": "shopee",
            "lang": "vi",
            "quality": "real",
            "split_id": split_id,
        },
        {
            "id": "2",
            "text": "Goi ngay 0901234567 de mua",
            "y_toxic": 0,
            "y_spam": 1,
            "rating": 5,
            "source": "shopee",
            "lang": "vi",
            "quality": "real",
            "split_id": split_id,
        },
    ]


def meta(data_split_id: str) -> ModelMeta:
    return ModelMeta(
        version="dummy-0",
        arch="xlm-roberta-base",
        head_type="multilabel2",
        label_order=["toxic", "spam"],
        max_length=256,
        preprocess="clean_text_v1",
        temperature={"toxic": 1.0, "spam": 1.0},
        data_split_id=data_split_id,
    )


def test_leakage_guard_refuses_model_trained_on_the_same_split(tmp_path):
    path = write_csv(tmp_path / "test.csv", rows("test-v2"))

    with pytest.raises(SystemExit):
        eval_offline.run_eval(
            path,
            tmp_path / "reports",
            DummyBackend(),
            merge_policy(default_policy()),
            meta=meta("test-v2"),
        )


def test_allow_mismatch_records_a_warning(tmp_path):
    path = write_csv(tmp_path / "test.csv", rows("test-v2"))

    summary = eval_offline.run_eval(
        path,
        tmp_path / "reports",
        DummyBackend(),
        merge_policy(default_policy()),
        meta=meta("test-v2"),
        allow_mismatch=True,
    )

    assert any("split mismatch" in warning for warning in summary["warnings"])


def test_report_has_all_sections_and_error_files(tmp_path):
    path = write_csv(tmp_path / "test.csv", rows("test-v2"))
    out = tmp_path / "reports"

    summary = eval_offline.run_eval(
        path, out, DummyBackend(), merge_policy(default_policy()), meta=meta("train-v2")
    )

    assert summary["rows"] == 2
    assert summary["warnings"] == []
    markdown = (out / f"eval_{summary['date']}.md").read_text(encoding="utf-8")
    for section in (
        "## 1. Model-only",
        "## 2. System-level",
        "## 3. Safety",
        "## 4. By source",
        "## 5. Layer attribution",
        "## 6. Ablation",
        "## 7. Error analysis",
    ):
        assert section in markdown
    assert "Dataset prevalence differs from production" in markdown
    payload = json.loads((out / f"eval_{summary['date']}.json").read_text(encoding="utf-8"))
    assert payload["headline"]["items"] == 2
    assert (out / f"errors_{summary['date']}.csv").is_file()
