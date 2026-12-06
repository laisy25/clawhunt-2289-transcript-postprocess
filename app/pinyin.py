"""Tone-less pinyin lookup and homophone similarity.

The syllable table ships as ``app/data/pinyin_lexicon.tsv`` (26,703 characters,
generated once from a throwaway pypinyin install, see
``scripts/build_pinyin_lexicon.py``). Shipping the derived table keeps the
runtime dependency-free and makes the similarity score reproducible offline.

Similarity = 1 - weighted Levenshtein distance / max length, where a
substitution costs ``1 - syllable_similarity``. Syllables are compared without
tones; near-miss initials (zh/z, ch/c, sh/s, n/l, f/h) and near-miss finals
(in/ing, en/eng, an/ang, ...) get partial credit so that ASR confusions such as
"科级" -> "科技" (ji/ji) and "平抬" -> "平台" (tai/tai) both score 1.0.
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Mapping

LEXICON_PATH = Path(__file__).resolve().parent / "data" / "pinyin_lexicon.tsv"

INITIALS: tuple[str, ...] = (
    "zh", "ch", "sh",
    "b", "p", "m", "f", "d", "t", "n", "l", "g", "k", "h",
    "j", "q", "x", "r", "z", "c", "s", "y", "w",
)

FUZZY_INITIALS: tuple[frozenset[str], ...] = (
    frozenset({"zh", "z"}),
    frozenset({"ch", "c"}),
    frozenset({"sh", "s"}),
    frozenset({"n", "l"}),
    frozenset({"f", "h"}),
)

FUZZY_FINALS: tuple[frozenset[str], ...] = (
    frozenset({"in", "ing"}),
    frozenset({"en", "eng"}),
    frozenset({"an", "ang"}),
    frozenset({"ian", "iang"}),
    frozenset({"uan", "uang"}),
    frozenset({"ong", "iong"}),
    frozenset({"u", "v"}),
)

UNKNOWN = "\x00"


@functools.lru_cache(maxsize=8)
def _load(path: str) -> Mapping[str, str]:
    table: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            if not line or line.startswith("#"):
                continue
            char, _, syllable = line.rstrip("\n").partition("\t")
            if char and syllable:
                table[char] = syllable
    return table


def load_lexicon(path: str | Path | None = None) -> Mapping[str, str]:
    """Load (and cache) the syllable table."""
    return _load(str(path or LEXICON_PATH))


def syllables(text: str, lexicon: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """Return one tone-less syllable per character.

    Unknown characters become ``UNKNOWN`` so they never compare equal to a real
    syllable, while ASCII letters/digits compare to themselves.
    """
    table = lexicon if lexicon is not None else load_lexicon()
    out: list[str] = []
    for char in text:
        if char in table:
            out.append(table[char])
        elif char.isascii():
            lowered = char.lower()
            out.append(lowered if lowered.isalnum() else UNKNOWN)
        else:
            out.append(UNKNOWN)
    return tuple(out)


def split_syllable(syllable: str) -> tuple[str, str]:
    """Split a syllable into (initial, final); ``y``/``w`` stay initials."""
    for initial in INITIALS:
        if syllable.startswith(initial):
            return initial, syllable[len(initial):]
    return "", syllable


def syllable_similarity(left: str, right: str) -> float:
    """Similarity of two tone-less syllables in [0, 1]."""
    if left == right:
        return 1.0
    if UNKNOWN in (left, right):
        return 0.0
    left_initial, left_final = split_syllable(left)
    right_initial, right_final = split_syllable(right)
    finals_close = left_final == right_final or any(
        left_final in group and right_final in group for group in FUZZY_FINALS
    )
    initials_close = left_initial == right_initial or any(
        left_initial in group and right_initial in group for group in FUZZY_INITIALS
    )
    if initials_close and finals_close:
        return 0.9
    if finals_close:
        return 0.8
    if initials_close:
        return 0.5
    return 0.0


def weighted_distance(left: tuple[str, ...], right: tuple[str, ...]) -> float:
    """Levenshtein distance with fuzzy syllable substitution costs."""
    if not left:
        return float(len(right))
    if not right:
        return float(len(left))
    previous = [float(j) for j in range(len(right) + 1)]
    for i, left_syllable in enumerate(left, start=1):
        current = [float(i)]
        for j, right_syllable in enumerate(right, start=1):
            substitution = previous[j - 1] + (1.0 - syllable_similarity(left_syllable, right_syllable))
            current.append(
                min(
                    substitution,
                    previous[j] + 1.0,
                    current[j - 1] + 1.0,
                )
            )
        previous = current
    return previous[-1]


def pinyin_similarity(
    left: str,
    right: str,
    lexicon: Mapping[str, str] | None = None,
) -> float:
    """Similarity of two phrases in [0, 1] based on tone-less pinyin."""
    if left == right:
        return 1.0
    if not left or not right:
        return 0.0
    left_syllables = syllables(left, lexicon)
    right_syllables = syllables(right, lexicon)
    distance = weighted_distance(left_syllables, right_syllables)
    return max(0.0, 1.0 - distance / max(len(left_syllables), len(right_syllables)))


def is_homophone(before: str, after: str, threshold: float = 0.86,
                 lexicon: Mapping[str, str] | None = None) -> bool:
    """True when ``before`` is a homophone-style ASR error for ``after``."""
    if before == after:
        return False
    return pinyin_similarity(before, after, lexicon) >= threshold
