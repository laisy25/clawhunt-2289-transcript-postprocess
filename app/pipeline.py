"""Pipeline: run the enabled rules over each segment and keep raw_text intact.

Order: punctuation (normalise) -> filler -> number -> hot-word -> punctuation
(close the sentence). Every step is an independent if-block on its config
switch, so turning one off removes exactly that class of edit.

``raw_text`` is copied from the frozen ``Segment`` into the result and compared
byte-for-byte afterwards; a rule that somehow rewrote it aborts the run instead
of silently corrupting the transcript.
"""

from __future__ import annotations

from typing import Iterable, Mapping, Sequence

from .config import PostprocessConfig
from .models import (
    RULE_FILLER,
    RULE_HOTWORD,
    RULE_NUMBER,
    RULE_PUNCTUATION,
    ChangeSummary,
    Correction,
    Segment,
    SegmentResult,
    digest,
)
from .pinyin import load_lexicon
from .rules import fillers, hotwords, numbers, punctuation


class RawTextMutatedError(RuntimeError):
    """Raised when a rule changes ``raw_text`` (must never happen)."""


class Postprocessor:
    """Deterministic, side-effect free post-processing of ASR segments."""

    def __init__(
        self,
        config: PostprocessConfig | None = None,
        lexicon: Mapping[str, str] | None = None,
    ) -> None:
        self.config = config or PostprocessConfig.from_env()
        self.lexicon = lexicon if lexicon is not None else load_lexicon()

    # -- single segment ---------------------------------------------------
    def process_segment(self, segment: Segment) -> SegmentResult:
        text = segment.raw_text
        corrections: list[Correction] = []

        if self.config.is_enabled(RULE_PUNCTUATION):
            text, added = punctuation.normalize(text, segment.segment_id, self.config.punctuation)
            corrections.extend(added)
        if self.config.is_enabled(RULE_FILLER):
            text, added = fillers.apply(text, segment.segment_id, self.config.filler)
            corrections.extend(added)
        if self.config.is_enabled(RULE_NUMBER):
            text, added = numbers.apply(text, segment.segment_id, self.config.number)
            corrections.extend(added)
        if self.config.is_enabled(RULE_HOTWORD):
            text, added = hotwords.apply(text, segment.segment_id, self.config.hotword, self.lexicon)
            corrections.extend(added)
        if self.config.is_enabled(RULE_PUNCTUATION):
            text, added = punctuation.finalize(text, segment.segment_id, self.config.punctuation)
            corrections.extend(added)

        result = SegmentResult(
            segment_id=segment.segment_id,
            raw_text=segment.raw_text,
            raw_digest=segment.raw_digest,
            text=text,
            start_ms=segment.start_ms,
            end_ms=segment.end_ms,
            speaker=segment.speaker,
            corrections=tuple(corrections),
            summary=ChangeSummary.build(tuple(corrections)),
        )
        if result.raw_text != segment.raw_text or result.raw_digest != digest(segment.raw_text):
            raise RawTextMutatedError(f"raw_text changed for {segment.segment_id}")
        return result

    # -- batch ------------------------------------------------------------
    def process(self, segments: Iterable[Segment]) -> list[SegmentResult]:
        return [self.process_segment(segment) for segment in segments]

    def process_raw(self, pairs: Sequence[tuple[str, str]]) -> list[SegmentResult]:
        """Convenience for ``(segment_id, raw_text)`` pairs."""
        return self.process(Segment(segment_id=sid, raw_text=raw) for sid, raw in pairs)


def build_default(config: PostprocessConfig | None = None) -> Postprocessor:
    return Postprocessor(config=config)
