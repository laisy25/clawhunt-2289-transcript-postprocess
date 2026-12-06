"""Domain models shared by every rule, the pipeline and the review queue.

Design notes
------------
* ``Segment`` is frozen: a rule physically cannot rewrite ``raw_text``.
* Every edit is recorded as a :class:`Correction` with the four fields the scope
  asks for (``segment_id``, ``before``, ``after``, ``rule``) plus the character
  span so the proofreading editor can highlight it.
* A result is always a draft (``status="draft"``, ``needs_review=True``); the
  queue is the only way to move it forward and it refuses to export a draft.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Mapping

STATUS_DRAFT = "draft"
STATUS_APPROVED = "approved"

RULE_PUNCTUATION = "punctuation"
RULE_FILLER = "filler"
RULE_NUMBER = "number"
RULE_HOTWORD = "hotword"

RULE_ORDER: tuple[str, ...] = (
    RULE_PUNCTUATION,
    RULE_FILLER,
    RULE_NUMBER,
    RULE_HOTWORD,
)

RULE_LABELS: Mapping[str, str] = {
    RULE_PUNCTUATION: "标点",
    RULE_FILLER: "口语词",
    RULE_NUMBER: "数字",
    RULE_HOTWORD: "热词",
}


def digest(text: str) -> str:
    """Stable SHA-256 of a text, used to prove ``raw_text`` did not move."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class Segment:
    """One ASR segment exactly as the transcription service produced it."""

    segment_id: str
    raw_text: str
    start_ms: int = 0
    end_ms: int = 0
    speaker: str | None = None

    def __post_init__(self) -> None:
        if not self.segment_id:
            raise ValueError("segment_id is required")
        if not isinstance(self.raw_text, str):
            raise TypeError("raw_text must be a string")
        if self.start_ms < 0 or self.end_ms < 0:
            raise ValueError("timestamps must be non-negative")
        if self.end_ms and self.start_ms and self.end_ms < self.start_ms:
            raise ValueError("end_ms must not be earlier than start_ms")

    @property
    def raw_digest(self) -> str:
        return digest(self.raw_text)


@dataclass(frozen=True, slots=True)
class Correction:
    """One automatic edit, as displayed by the editor's "已自动修改" marker."""

    segment_id: str
    before: str
    after: str
    rule: str
    start: int
    end: int

    def __post_init__(self) -> None:
        if self.rule not in RULE_LABELS:
            raise ValueError(f"unknown rule: {self.rule}")
        if self.start < 0 or self.end < self.start:
            raise ValueError("invalid span")

    def as_dict(self) -> dict[str, object]:
        return {
            "segment_id": self.segment_id,
            "before": self.before,
            "after": self.after,
            "rule": self.rule,
            "start": self.start,
            "end": self.end,
        }


@dataclass(frozen=True, slots=True)
class ChangeSummary:
    """Per-segment edit summary for the proofreading editor."""

    counts: Mapping[str, int]
    label: str
    total: int

    def as_dict(self) -> dict[str, object]:
        return {"counts": dict(self.counts), "label": self.label, "total": self.total}

    @classmethod
    def build(cls, corrections: tuple[Correction, ...]) -> "ChangeSummary":
        counts = {rule: 0 for rule in RULE_ORDER}
        for correction in corrections:
            counts[correction.rule] += 1
        parts = [
            f"{RULE_LABELS[rule]} {counts[rule]} 处"
            for rule in RULE_ORDER
            if counts[rule]
        ]
        label = "已自动修改：" + "、".join(parts) if parts else "未改动"
        return cls(counts=counts, label=label, total=len(corrections))


@dataclass(frozen=True, slots=True)
class SegmentResult:
    """Post-processing result. ``raw_text`` is copied, never rewritten."""

    segment_id: str
    raw_text: str
    raw_digest: str
    text: str
    start_ms: int
    end_ms: int
    corrections: tuple[Correction, ...]
    summary: ChangeSummary
    status: str = STATUS_DRAFT
    needs_review: bool = True
    speaker: str | None = None

    @property
    def changed(self) -> bool:
        return self.text != self.raw_text

    def as_dict(self) -> dict[str, object]:
        return {
            "segment_id": self.segment_id,
            "raw_text": self.raw_text,
            "raw_digest": self.raw_digest,
            "text": self.text,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "speaker": self.speaker,
            "status": self.status,
            "needs_review": self.needs_review,
            "corrections": [c.as_dict() for c in self.corrections],
            "summary": self.summary.as_dict(),
        }
