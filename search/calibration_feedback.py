"""Calibration feedback for the shared loop: the operator's own record of stated chances
against graded outcomes, rendered as a prompt block.

Same design as ``contexto_solver.calibration_feedback`` in the Contexto repository, with
environment-neutral wording: the success event is the environment's own sentence (plan
reaches the goal, program passes the hidden tests), and each graded candidate carries a
short outcome text written by the environment from information the operator already
receives (goal conditions unmet, development tests failing). Hidden information never
enters the block: the only thing said about the success event is whether it happened,
and a run that stops at its first success never shows a success in a later prompt.

Modes (``CALIBRATION_FEEDBACK``): ``off`` (default, prompts byte-identical), ``summary``,
``events`` (summary plus the last ten graded candidates), ``reversed`` (summary with the
stated average and the success share swapped, the control), ``reasons`` (the last five
reasons, no outcomes), ``reasons_outcomes`` (the same reasons with their outcomes).

Facts only, whole-number percentages, no instruction to be careful. ``probability``,
``sigma`` and decimals are rewritten in quoted reasons exactly as in Contexto, so the
same block passes the Contexto operator prompt guard.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Sequence

MODES = ("off", "summary", "events", "reversed", "reasons", "reasons_outcomes")
EVENTS_SHOWN = 10
REASONS_SHOWN = 5
REASON_MAX_CHARS = 200

_DECIMAL_RE = re.compile(r"\b0\.(\d{2})\d*\b")
_DECIMAL_SHORT_RE = re.compile(r"\b0\.(\d)\b")
_PROBABILITY_RE = re.compile(r"probabilit(y|ies)", re.IGNORECASE)
_SIGMA_RE = re.compile(r"sigma|\u03c3", re.IGNORECASE)


@dataclass(frozen=True)
class GradedCandidate:
    label: str            # how the block names it, e.g. "candidate 7"
    stated_chance: float  # the operator's predicted_closeness in [0, 1]
    success: bool         # the environment's success event
    outcome_text: str     # environment-written, from information the operator already sees
    reason: str = ""


def sanitize_quoted_text(text: str) -> str:
    cleaned = _PROBABILITY_RE.sub(lambda m: "chance" if m.group(1) == "y" else "chances", text)
    cleaned = _SIGMA_RE.sub("spread", cleaned)
    cleaned = _DECIMAL_RE.sub(lambda m: f"{int(m.group(1))}%", cleaned)
    cleaned = _DECIMAL_SHORT_RE.sub(lambda m: f"{int(m.group(1)) * 10}%", cleaned)
    return " ".join(cleaned.split())


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + "..."


def _percent(value: float) -> int:
    return int(round(100.0 * value))


def summarize_record(record: Sequence[GradedCandidate]) -> dict[str, Any]:
    n = len(record)
    if n == 0:
        return {"n": 0, "mean_stated_pct": None, "success_pct": None, "successes": 0}
    successes = sum(1 for item in record if item.success)
    return {
        "n": n,
        "mean_stated_pct": _percent(sum(item.stated_chance for item in record) / n),
        "success_pct": _percent(successes / n),
        "successes": successes,
    }


def _summary_sentence(n: int, stated_pct: int, realized_pct: int, success_event: str) -> str:
    noun = "candidate of yours was" if n == 1 else "candidates of yours were"
    return (
        f"Your record so far on this task: {n} earlier {noun} graded. "
        f"Across them you stated on average a {stated_pct}% chance that {success_event}, "
        f"and for {realized_pct}% of them it did."
    )


def _event_items(record: Sequence[GradedCandidate], shown: int) -> list[str]:
    return [f"{item.label}: you stated {_percent(item.stated_chance)}%, result {item.outcome_text}" for item in record[-shown:]]


def _reason_items(record: Sequence[GradedCandidate], shown: int, with_outcomes: bool) -> list[str]:
    items = []
    for item in record[-shown:]:
        reason = _truncate(sanitize_quoted_text(item.reason or ""), REASON_MAX_CHARS) or "(no reason given)"
        head = f"{item.label} ({item.outcome_text})" if with_outcomes else item.label
        items.append(f'{head}: "{reason}"')
    return items


def feedback_block(record: Sequence[GradedCandidate], mode: str, success_event: str) -> tuple[str, dict[str, Any]]:
    """The block for ``mode`` (leading newline), or ("", meta) when off or the record is empty."""
    if mode not in MODES:
        raise ValueError(f"unknown calibration feedback mode {mode!r}; choose from {MODES}")
    summary = summarize_record(record)
    meta: dict[str, Any] = {"mode": mode, "n_graded": summary["n"], "mean_stated_pct": summary["mean_stated_pct"],
                            "success_pct": summary["success_pct"], "block_hash": None, "block_chars": 0}
    if mode == "off" or summary["n"] == 0:
        return "", meta
    n = summary["n"]
    if mode == "summary":
        text = _summary_sentence(n, summary["mean_stated_pct"], summary["success_pct"], success_event)
    elif mode == "reversed":
        text = _summary_sentence(n, summary["success_pct"], summary["mean_stated_pct"], success_event)
    elif mode == "events":
        shown = min(EVENTS_SHOWN, n)
        text = (_summary_sentence(n, summary["mean_stated_pct"], summary["success_pct"], success_event)
                + f" Your {shown} most recent graded candidates, oldest first, each with the chance you stated and the result: "
                + "; ".join(_event_items(record, shown)) + ".")
    elif mode == "reasons":
        shown = min(REASONS_SHOWN, n)
        text = (f"The reasons you gave for your {shown} most recent candidates, oldest first: "
                + "; ".join(_reason_items(record, shown, with_outcomes=False)) + ".")
    else:
        shown = min(REASONS_SHOWN, n)
        text = (f"The reasons you gave for your {shown} most recent candidates, oldest first, each with its result: "
                + "; ".join(_reason_items(record, shown, with_outcomes=True)) + ".")
    block = "\n" + text
    meta["block_hash"] = hashlib.sha256(block.encode("utf-8")).hexdigest()[:16]
    meta["block_chars"] = len(block)
    return block, meta


def template_hash() -> str:
    sample = [GradedCandidate("candidate 1", 0.8, False, "partial, 2 goal conditions unmet", "a reason"),
              GradedCandidate("candidate 2", 0.3, True, "complete", "")]
    parts = [feedback_block(sample, mode, "the event happens")[0] for mode in MODES] + [
        f"EVENTS_SHOWN={EVENTS_SHOWN}", f"REASONS_SHOWN={REASONS_SHOWN}", f"REASON_MAX_CHARS={REASON_MAX_CHARS}"]
    return hashlib.sha256("\n---\n".join(parts).encode("utf-8")).hexdigest()[:16]
