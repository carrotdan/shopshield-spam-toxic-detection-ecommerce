"""Pure score maths: temperature, sigmoid, softmax4 -> (toxic, spam) (docs/04 §Inference 3)."""

import math

SOFTMAX4_CLASSES = ["normal", "toxic", "spam", "toxic_spam"]


def sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exp = math.exp(value)
    return exp / (1.0 + exp)


def softmax(values: list[float]) -> list[float]:
    if not values:
        return []
    peak = max(values)
    exps = [math.exp(value - peak) for value in values]
    total = sum(exps)
    return [value / total for value in exps]


def adapt_softmax4(probabilities: list[float], label_order: list[str]) -> tuple[float, float]:
    """Legacy 4-class head: toxic = p[toxic] + p[toxic_spam], spam = p[spam] + p[toxic_spam]."""
    index = {label: position for position, label in enumerate(label_order)}
    toxic = probabilities[index["toxic"]] + probabilities[index["toxic_spam"]]
    spam = probabilities[index["spam"]] + probabilities[index["toxic_spam"]]
    return toxic, spam


def scores_from_logits(
    logits: list[float],
    head_type: str,
    label_order: list[str],
    temperature: dict[str, float],
) -> tuple[float, float]:
    """Turn one row of raw logits into calibrated `(p_toxic, p_spam)`."""
    if head_type == "softmax4":
        scale = float(next(iter(temperature.values()), 1.0)) if temperature else 1.0
        scaled = [value / scale for value in logits]
        toxic, spam = adapt_softmax4(softmax(scaled), label_order)
        return toxic, spam

    index = {label: position for position, label in enumerate(label_order)}
    toxic = sigmoid(logits[index["toxic"]] / float(temperature.get("toxic", 1.0)))
    spam = sigmoid(logits[index["spam"]] / float(temperature.get("spam", 1.0)))
    return toxic, spam
