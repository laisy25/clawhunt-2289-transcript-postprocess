"""Punctuation restoration (rule-based, deterministic).

Steps, in order:

1. normalise spaces (silent: whitespace is not a semantic edit)
2. ASCII , . ? ! : ; -> full-width when touching Chinese
3. collapse duplicated marks and drop pauses in front of 。！？
4. strip a leading pause mark left behind by a deleted filler
5. make sure the segment ends with a sentence-final mark

Steps 1-2 run before the other rules; steps 3-5 run again after them so that a
deleted filler cannot leave 「，。」 behind.
"""

from __future__ import annotations

import re

from ..config import PunctuationConfig
from ..models import RULE_PUNCTUATION, Correction

PAUSE = "，、；："
FINAL = "。！？…"
CLOSERS = "）】》”’\"'"
CJK = r"\u4e00-\u9fff"

ASCII_TO_FULL = {
    ",": "，",
    ".": "。",
    "?": "？",
    "!": "！",
    ":": "：",
    ";": "；",
}

_SPACE_RE = re.compile(r"[ \t\u3000]+")
_CJK_SPACE_RE = re.compile(rf"(?<=[{CJK}])[ \t\u3000]+(?=[{CJK}])")
_ASCII_AFTER_CJK = re.compile(rf"(?<=[{CJK}])([,\.\?\!:;]+)")
_ASCII_BEFORE_CJK = re.compile(rf"([,\.\?\!:;]+)(?=[{CJK}])")
_DUP_RE = re.compile(r"([，。！？；：、])\1+")
_PAUSE_BEFORE_FINAL = re.compile(r"[，、；：]+(?=[。！？])")
_LEADING_PAUSE = re.compile(r"^[，、；：]+")


def normalize_spaces(text: str) -> str:
    """Collapse runs of spaces and drop spaces between Chinese characters."""
    text = _SPACE_RE.sub(" ", text)
    text = _CJK_SPACE_RE.sub("", text)
    return text.strip()


def _record(
    segment_id: str,
    corrections: list[Correction],
    before: str,
    after: str,
    start: int,
    end: int,
) -> None:
    corrections.append(
        Correction(
            segment_id=segment_id,
            before=before,
            after=after,
            rule=RULE_PUNCTUATION,
            start=start,
            end=end,
        )
    )


def _sub_with_record(
    pattern: re.Pattern[str],
    text: str,
    segment_id: str,
    corrections: list[Correction],
    replacement,
) -> str:
    """Regex substitution that records every changed match."""
    pieces: list[str] = []
    last = 0
    for match in pattern.finditer(text):
        after = replacement(match) if callable(replacement) else replacement
        if after == match.group(0):
            continue
        pieces.append(text[last:match.start()])
        pieces.append(after)
        _record(segment_id, corrections, match.group(0), after, match.start(), match.end())
        last = match.end()
    if not pieces:
        return text
    pieces.append(text[last:])
    return "".join(pieces)


def _ascii_to_full(text: str, segment_id: str, corrections: list[Correction]) -> str:
    def swap(match: re.Match[str]) -> str:
        run = match.group(1)
        if run == "." and _is_decimal_dot(match):
            return run
        return "".join(ASCII_TO_FULL[char] for char in run)

    def _is_decimal_dot(match: re.Match[str]) -> bool:
        before = match.string[match.start() - 1] if match.start() > 0 else ""
        after = match.string[match.end()] if match.end() < len(match.string) else ""
        return before.isdigit() and after.isdigit()

    text = _sub_with_record(_ASCII_AFTER_CJK, text, segment_id, corrections, swap)
    text = _sub_with_record(_ASCII_BEFORE_CJK, text, segment_id, corrections, swap)
    return text


def normalize(text: str, segment_id: str, config: PunctuationConfig) -> tuple[str, list[Correction]]:
    """First punctuation pass: full-width marks, tidy spaces, no final stop yet."""
    corrections: list[Correction] = []
    if not config.enabled:
        return text, corrections
    text = normalize_spaces(text)
    text = _ascii_to_full(text, segment_id, corrections)
    if config.collapse_repeats:
        text = _sub_with_record(_DUP_RE, text, segment_id, corrections, lambda m: m.group(1))
        text = _sub_with_record(_PAUSE_BEFORE_FINAL, text, segment_id, corrections, "")
    text = _sub_with_record(_LEADING_PAUSE, text, segment_id, corrections, "")
    return text, corrections


def finalize(text: str, segment_id: str, config: PunctuationConfig) -> tuple[str, list[Correction]]:
    """Second punctuation pass: clean up after deletions and close the sentence."""
    corrections: list[Correction] = []
    if not config.enabled:
        return text, corrections
    if config.collapse_repeats:
        text = _sub_with_record(_DUP_RE, text, segment_id, corrections, lambda m: m.group(1))
        text = _sub_with_record(_PAUSE_BEFORE_FINAL, text, segment_id, corrections, "")
    text = _sub_with_record(_LEADING_PAUSE, text, segment_id, corrections, "")
    if not config.ensure_final_stop or not text:
        return text, corrections
    if text[-1] in FINAL or text[-1] in CLOSERS:
        return text, corrections
    if text[-1] in PAUSE:
        removed = text[-1]
        start = len(text) - 1
        text = text[:-1]
        _record(segment_id, corrections, removed, "", start, start + 1)
    text = text + "。"
    _record(segment_id, corrections, "", "。", len(text) - 1, len(text))
    return text, corrections
