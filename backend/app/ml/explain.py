"""Occlusion explanations (docs/04 §Explanations, decision A).

For each word we remove it from `model_text`, score the text again and report the drop in the
probability of the label. The offsets always slice the original `model_text`, so the UI can
highlight the exact word. Explanations are advisory: they show model sensitivity, not truth.
"""

import re
from typing import Literal

from app.ml.backend import ModelBackend, Scores

MAX_WORDS = 64
WINDOW_CHUNK = 8
TOP_K = 5
MIN_DROP = 0.05


def words(text: str) -> list[tuple[int, int, str]]:
    """Whitespace words with their character offsets."""
    return [(match.start(), match.end(), match.group(0)) for match in re.finditer(r"\S+", text)]


def _probability(score: Scores, label: str) -> float:
    return score.p_toxic if label == "toxic" else score.p_spam


def _mask(text: str, start: int, end: int) -> str:
    return text[:start] + text[end:]


def _window(
    backend: ModelBackend,
    text: str,
    items: list[tuple[int, int, str]],
    p_full: float,
    label: str,
) -> list[tuple[int, int, str]]:
    """Long texts: find the most influential chunk of 8 words, then keep a 64-word window."""
    if len(items) <= MAX_WORDS:
        return items
    chunks = [(start, min(start + WINDOW_CHUNK, len(items))) for start in range(0, len(items), 8)]
    masked = [_mask(text, items[a][0], items[b - 1][1]) for a, b in chunks]
    drops = [p_full - _probability(score, label) for score in backend.predict(masked)]
    best = chunks[max(range(len(drops)), key=drops.__getitem__)]
    offset = max(0, min(best[0] - (MAX_WORDS - WINDOW_CHUNK) // 2, len(items) - MAX_WORDS))
    return items[offset : offset + MAX_WORDS]


def occlusion_scores(
    backend: ModelBackend, text: str, label: Literal["toxic", "spam"]
) -> list[tuple[int, int, float]]:
    """`(start, end, drop)` per word of the scored window, drop = p_full - p_without_word."""
    items = words(text)
    if not items:
        return []
    p_full = _probability(backend.predict([text])[0], label)
    window = _window(backend, text, items, p_full, label)
    scored = backend.predict([_mask(text, start, end) for start, end, _ in window])
    return [
        (start, end, round(p_full - _probability(score, label), 4))
        for (start, end, _), score in zip(window, scored, strict=True)
    ]


def explain(backend: ModelBackend, text: str, labels: list[str]) -> list[dict]:
    """Top 5 words per fired label with `drop >= 0.05`, ready for `decisions.explain`."""
    explanations: list[dict] = []
    for label in labels:
        if label not in ("toxic", "spam"):
            continue
        candidates = [
            (start, end, drop)
            for start, end, drop in occlusion_scores(backend, text, label)
            if drop >= MIN_DROP
        ]
        candidates.sort(key=lambda row: row[2], reverse=True)
        for start, end, drop in candidates[:TOP_K]:
            explanations.append(
                {
                    "start": start,
                    "end": end,
                    "word": text[start:end],
                    "label": label,
                    "drop": drop,
                }
            )
    return explanations


def explain_batch(backend: ModelBackend, items: list[tuple[str, list[str]]]) -> list[list[dict]]:
    """Batch version of `explain()` with identical results, sharing model predict calls.

    All full texts/chunk masks are scored in one call and all window masks across the batch in
    another, so a worker batch pays per-call overhead once instead of once per item/label.
    """
    results: list[list[dict]] = [[] for _ in items]
    words_by_item = [words(text) for text, _ in items]
    active: list[int] = []
    for index, (_text, labels) in enumerate(items):
        if words_by_item[index] and any(label in ("toxic", "spam") for label in labels):
            active.append(index)
    if not active:
        return results

    full_scores = backend.predict([items[index][0] for index in active])
    score_by_item = dict(zip(active, full_scores, strict=True))

    chunks_by_item: dict[int, list[tuple[int, int]]] = {}
    chunk_texts: list[str] = []
    chunk_spans: list[tuple[int, int, int]] = []
    for index in active:
        word_items = words_by_item[index]
        if len(word_items) <= MAX_WORDS:
            continue
        text = items[index][0]
        chunks = [
            (start, min(start + WINDOW_CHUNK, len(word_items)))
            for start in range(0, len(word_items), WINDOW_CHUNK)
        ]
        start_pos = len(chunk_texts)
        chunk_texts.extend(
            _mask(text, word_items[left][0], word_items[right - 1][1]) for left, right in chunks
        )
        chunks_by_item[index] = chunks
        chunk_spans.append((index, start_pos, len(chunk_texts)))

    chunk_scores: dict[int, list[Scores]] = {}
    if chunk_texts:
        scored_chunks = backend.predict(chunk_texts)
        for index, start_pos, end_pos in chunk_spans:
            chunk_scores[index] = scored_chunks[start_pos:end_pos]

    tasks: list[tuple[int, str, float, list[tuple[int, int, str]]]] = []
    for index in active:
        text = items[index][0]
        word_items = words_by_item[index]
        score = score_by_item[index]
        for label in items[index][1]:
            if label not in ("toxic", "spam"):
                continue
            p_full = _probability(score, label)
            if index in chunks_by_item:
                chunks = chunks_by_item[index]
                drops = [
                    p_full - _probability(chunk_score, label) for chunk_score in chunk_scores[index]
                ]
                best = chunks[max(range(len(drops)), key=drops.__getitem__)]
                offset = max(
                    0,
                    min(best[0] - (MAX_WORDS - WINDOW_CHUNK) // 2, len(word_items) - MAX_WORDS),
                )
                window = word_items[offset : offset + MAX_WORDS]
            else:
                window = word_items
            tasks.append((index, label, p_full, window))

    masked_texts: list[str] = []
    task_spans: list[tuple[int, int]] = []
    for index, _label, _p_full, window in tasks:
        text = items[index][0]
        start_pos = len(masked_texts)
        masked_texts.extend(_mask(text, start, end) for start, end, _ in window)
        task_spans.append((start_pos, len(masked_texts)))
    masked_scores = backend.predict(masked_texts) if masked_texts else []

    for (index, label, p_full, window), (start_pos, end_pos) in zip(tasks, task_spans, strict=True):
        scored = masked_scores[start_pos:end_pos]
        candidates = []
        for (start, end, _word), score in zip(window, scored, strict=True):
            drop = round(p_full - _probability(score, label), 4)
            if drop >= MIN_DROP:
                candidates.append((start, end, drop))
        candidates.sort(key=lambda row: row[2], reverse=True)
        text = items[index][0]
        for start, end, drop in candidates[:TOP_K]:
            results[index].append(
                {
                    "start": start,
                    "end": end,
                    "word": text[start:end],
                    "label": label,
                    "drop": drop,
                }
            )
    return results


def should_explain(enabled: bool, backlog: int, max_backlog: int) -> bool:
    """Skip explanations when disabled or when the queue is behind (docs/04)."""
    return bool(enabled) and backlog <= max_backlog
