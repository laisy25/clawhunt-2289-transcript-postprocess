"""Filler-word deletion with a configurable word list.

Key properties the scope asks for:

* the list is configuration, not code — every entry has a ``mode`` so a
  demonstrative「那个方案」is protected while a stutter「那个那个」is collapsed;
* deletion never re-times anything: ``Segment.start_ms`` / ``end_ms`` are carried
  through untouched (the editor shows the deleted span from ``Correction``);
* deleting a filler also removes the pause mark that hung off it, so no
  「，那个，」 residue is left for the proofreader.
"""

from __future__ import annotations

import re

from ..config import PAUSE_MARKS, FillerConfig, FillerSpec
from ..models import RULE_FILLER, Correction

BOUNDS = PAUSE_MARKS + "。！？…\"'“”‘’（）()《》 "
_TIDY_DUP = re.compile(r"([，、；：])\1+")
_TIDY_BEFORE_FINAL = re.compile(r"[，、；：]+(?=[。！？])")
_TIDY_LEADING = re.compile(r"^[，、；：]+")


def _bounded(text: str, start: int, end: int) -> bool:
    left = start == 0 or text[start - 1] in BOUNDS
    right = end >= len(text) or text[end] in BOUNDS
    return left and right


def _tidy_pauses(text: str) -> str:
    text = _TIDY_DUP.sub(r"\1", text)
    text = _TIDY_BEFORE_FINAL.sub("", text)
    text = _TIDY_LEADING.sub("", text)
    return text


def _dedupe(
    text: str,
    specs: tuple[FillerSpec, ...],
    segment_id: str,
    corrections: list[Correction],
) -> str:
    for spec in specs:
        if spec.mode != "dedupe":
            continue
        pattern = re.compile(f"(?:{re.escape(spec.word)}){{2,}}")
        pieces: list[str] = []
        last = 0
        for match in pattern.finditer(text):
            pieces.append(text[last:match.start()])
            pieces.append(spec.word)
            corrections.append(
                Correction(
                    segment_id=segment_id,
                    before=match.group(0),
                    after=spec.word,
                    rule=RULE_FILLER,
                    start=match.start(),
                    end=match.end(),
                )
            )
            last = match.end()
        if pieces:
            pieces.append(text[last:])
            text = "".join(pieces)
    return text


def _delete(
    text: str,
    specs: tuple[FillerSpec, ...],
    segment_id: str,
    corrections: list[Correction],
    strip_pause: bool,
) -> str:
    removable = tuple(spec for spec in specs if spec.mode in {"always", "isolated"})
    if not removable:
        return text
    out: list[str] = []
    index = 0
    length = len(text)
    deleted = False
    while index < length:
        hit: FillerSpec | None = None
        for spec in removable:
            word = spec.word
            if not text.startswith(word, index):
                continue
            if spec.mode == "isolated" and not _bounded(text, index, index + len(word)):
                continue
            hit = spec
            break
        if hit is None:
            out.append(text[index])
            index += 1
            continue
        start, end = index, index + len(hit.word)
        if strip_pause:
            if end < length and text[end] in PAUSE_MARKS:
                end += 1
            elif start > 0 and text[start - 1] in PAUSE_MARKS:
                start -= 1
                if out and out[-1] in PAUSE_MARKS:
                    out.pop()
        corrections.append(
            Correction(
                segment_id=segment_id,
                before=text[start:end],
                after="",
                rule=RULE_FILLER,
                start=start,
                end=end,
            )
        )
        deleted = True
        index = end
    if not deleted:
        return text
    return "".join(out)


def apply(text: str, segment_id: str, config: FillerConfig) -> tuple[str, list[Correction]]:
    """Remove configured fillers, repeating until the text stops changing."""
    corrections: list[Correction] = []
    if not config.enabled or not text:
        return text, corrections
    specs = tuple(sorted(config.fillers, key=lambda spec: len(spec.word), reverse=True))
    for _ in range(8):
        before_text = text
        text = _dedupe(text, specs, segment_id, corrections)
        text = _delete(text, specs, segment_id, corrections, config.strip_pause)
        if config.strip_pause:
            text = _tidy_pauses(text)
        if text == before_text:
            break
    return text, corrections
