# 04 — ML serving, calibration, explanations

The model is trained elsewhere (human's notebook). This doc defines the **contract** the system needs. Build everything against `DummyBackend` first; plug the real model at M3.

## Backend interface (`ml/backend.py`)
```python
@dataclass class Scores: p_toxic: float; p_spam: float          # calibrated, in [0,1]
class ModelBackend(Protocol):
    name: str; version: str; device: str; max_length: int
    def predict(self, texts: list[str]) -> list[Scores]: ...    # texts are model_text; batching is internal
    def occlusion_scores(self, text: str, label: Literal["toxic","spam"]) -> list[tuple[int,int,float]]: ...  # (start,end,drop) per word
    def health(self) -> dict
```
Implementations: `TorchBackend` (real), `DummyBackend` (dev/test, deterministic), `FixedScoresBackend` (tests: dict text→Scores).
`DummyBackend`: `p_spam` = 0.9 if text has a phone/url else 0.05; `p_toxic` = 0.9 if it contains a token from `toxic_soft_vi.yaml` else 0.05; version `dummy-0`.

## Model directory contract (`models/current/`)
Hugging Face format loadable by `AutoTokenizer` + `AutoModelForSequenceClassification` (`.safetensors`), plus `model_meta.json`:
```json
{
  "version": "2026-xx-xx-xlmr-a",
  "arch": "xlm-roberta-base",
  "head_type": "multilabel2",
  "label_order": ["toxic", "spam"],
  "max_length": 256,
  "needs_word_segmentation": false,
  "preprocess": "clean_text_v1",
  "temperature": {"toxic": 1.0, "spam": 1.0},
  "thresholds": {"toxic": {"review": 0.60, "hide": 0.95}, "spam": {"review": 0.60, "hide": 0.95}},
  "metrics_file": "metrics.json",
  "trained_on": "data-pipeline-v2 <git/hash>"
}
```
- `head_type = "multilabel2"`: logits shape `[B,2]`, sigmoid per head (`label_order` gives the column order).
- `head_type = "softmax4"` (legacy 4-class notebook): classes `["normal","toxic","spam","toxic_spam"]`; adapt: `p_toxic = p[toxic]+p[toxic_spam]`, `p_spam = p[spam]+p[toxic_spam]`. Temperature (single value) is applied to logits before softmax.
- Unknown/missing meta or wrong `preprocess` id → **refuse to load**, go degraded, log the reason.
- Load with `from_pretrained(..., output_loading_info=True)`; if `missing_keys` is non-empty (ignore only `pooler.*`) → **refuse to load** (weights would be randomly initialised). Pin the same `transformers` major version as `model_meta.versions.transformers`.
- Meta also carries `data_split_id` (which data split the model was trained on) and `uncalibrated: true` until `calibrate.py` has run.
- `needs_word_segmentation = true` (PhoBERT) → backend must call a Vietnamese word segmenter (VnCoreNLP needs Java). **Not implemented by default**: raise `NotImplementedError` at load and report in `/v1/system/model`. Prefer XLM-R / ViSoBERT-style models that need no segmenter.

## Inference rules (`TorchBackend`)
1. Load once at worker start, `model.eval()`, move to device (`auto`: CUDA if available), fp16 autocast on CUDA. Warm up with one dummy batch.
2. `predict(texts)`: tokenize with `truncation=True, max_length=meta.max_length`, **no padding to max**; sort indices by token length, process sub-batches of `INFER_SUBBATCH` with `padding=True` (dynamic), `torch.inference_mode()`, then restore original order.
3. Apply temperature, then sigmoid (or softmax4 adaptation). Return floats rounded to 4 decimals.
4. On CUDA OOM: halve the sub-batch size once, retry; if it fails again raise → pipeline enters degraded mode for that batch.
5. Thread-safety: one inference at a time (a lock); the worker calls it from a thread executor.

## Calibration and thresholds (`ml/calibrate.py`, CLI: `python -m app.ml.calibrate --val val_logits.npz --out models/current/model_meta.json`)
Input `.npz`: `logits` `[N,2]`, `y_toxic` `[N]`, `y_spam` `[N]` with values `{1,0,-1}` (**-1 = unknown, excluded for that head**), plus `source`, `lang`, `quality` string arrays.
**Calibrate only on Vietnamese, non-synthetic rows by default** (`--lang vi --exclude-quality synthetic,foreign`); English/synthetic rows would dominate and make thresholds unrepresentative. Print the number of known positives per head used; abort if fewer than 100.
For each head:
1. Fit a temperature `T>0` minimizing masked BCE on the validation set (1-D optimizer, e.g. `scipy`-free golden-section search or LBFGS on `log T`).
2. With calibrated probabilities pick:
   - `hide` = smallest threshold `t ≥ 0.80` such that precision(`p ≥ t`) ≥ `TARGET_HIDE_PRECISION` (default **0.98**) with at least 30 predicted positives; if impossible use `0.99` and print a warning.
   - `review` = largest `t` such that recall(`p ≥ t`) ≥ `TARGET_REVIEW_RECALL` (default **0.90**), clamped to `[0.30, hide−0.05]`.
3. Write `temperature` and `thresholds` into `model_meta.json`; write `calibration_report.json` (ECE before/after, chosen thresholds, counts). Thresholds are chosen on **validation only**; final numbers are reported on test (docs/09).

## Explanations (P1, `ml/explain.py`) — occlusion (decision A)
For items with final decision REVIEW/HIDE (not APPROVE), for each label that fired:
1. Split `model_text` into words (whitespace) keeping character offsets; if more than 64 words keep a 64-word window around the highest-drop region found by a coarse pass over chunks of 8 words.
2. Build one batch: the text with each word removed. Score drop = `p_full − p_without_word` (calibrated).
3. Return the top 5 words with `drop ≥ 0.05` as `[{"start":int,"end":int,"word":str,"label":"toxic","drop":0.31}]`, stored in `decisions.explain`.
Skip when `EXPLAIN_ENABLED=false` or backlog `> EXPLAIN_MAX_BACKLOG`. Explanations are advisory (they show model sensitivity, not ground truth) — the UI must say "Words that influenced the score".

## Latency/throughput targets (to be measured; see docs/09)
Targets are proposals for a single consumer GPU / modest CPU. **Report actual numbers**; never tune code to fake them.
| Metric | Target |
|---|---|
| Model forward, GPU fp16, batch 16, dynamic padding, typical review (~60 tokens) | p95 ≤ 60 ms per batch |
| Worker end-to-end (event inserted → decision stored) at 20 events/s offered | p95 ≤ 3 s |
| Worker sustained throughput, GPU | ≥ 50 events/s |
| CPU fallback, one worker | ≥ 5 events/s (report measured value) |

## Current model facts (v1, from the human's notebook)
`xlm-roberta-base`, `AutoModelForSequenceClassification` with `problem_type="multi_label_classification"`, `num_labels=2` (order: toxic, spam), `max_length=256`, trained in fp32, `clean_text` = `clean_text_v1`, no word segmentation. Weakness the system must tolerate: probabilities are **over-confident** (validation loss rose from 0.18 to 0.31 over 4 epochs) → calibration is mandatory before thresholds are used.
The notebook's own thresholds (toxic 0.378, spam 0.965) maximise F1 on a mixed, English-heavy validation set; **do not use them**, `calibrate.py` replaces them.
Delivered artefacts (produced by `step10_export_for_serving.py`): model dir, `model_meta.json`, `val_logits.npz`, `test_logits.npz`, `val_v1.csv`, `test_v1.csv`, `logit_parity.json`, `clean_text_parity.json`.
**Parity tests (M3, required):** (1) `TorchBackend` logits on the texts in `logit_parity.json` match the stored logits within atol 1e-2 (fp32); (2) `clean_text_v1(raw) == expected` for every pair in `clean_text_parity.json` (the HTML-strip step must not change these inputs).

## Training-notebook handoff checklist (human does this; agent only verifies at load)
Save with `trainer.save_model("models/current")` + tokenizer; model created with `problem_type="multi_label_classification", num_labels=2` (or 4-class softmax with `head_type="softmax4"`);
export validation logits to `val_logits.npz` (format above) and test predictions to `data/`; copy `clean_text` source into `tests/preprocess_parity.json` examples (20 raw → expected cleaned strings) so parity can be tested.
