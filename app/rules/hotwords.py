"""Hot-word correction by pinyin similarity.

For every character position we try each project hot word (longest first) and
score the candidate span against the hot word with tone-less pinyin similarity
(``app.pinyin``). A span is replaced when it is similar but not identical, i.e.
an ASR homophone such as「示例科级」for「示例科技」.

Guards against over-correction:

* ``threshold`` (default 0.86) — a span must be a near-perfect homophone;
* ``min_chars`` — short hot words are risky, 2 is the floor;
* ``protect`` — an explicit keep-list of legitimate homophones;
* spans containing digits, spaces or punctuation are never touched;
* every replacement is recorded in ``corrections`` so the proofreader can undo
  it, and the result still goes to the review queue as a draft.
"""

from __future__ import annotations

from typing import Mapping

from ..config import PAUSE_MARKS, HotwordConfig
from ..models import RULE_HOTWORD, Correction
from ..pinyin import load_lexicon, pinyin_similarity

FORBIDDEN = set(PAUSE_MARKS + "。！？…、（）()《》\"'“”‘’ \t\u3000")


def _clean_span(span: str) -> bool:
    return not any(char in FORBIDDEN or char.isdigit() for char in span)


def apply(
    text: str,
    segment_id: str,
    config: HotwordConfig,
    lexicon: Mapping[str, str] | None = None,
) -> tuple[str, list[Correction]]:
    """Replace homophone misrecognitions of project hot words."""
    corrections: list[Correction] = []
    if not config.enabled or not text or not config.words:
        return text, corrections
    table = lexicon if lexicon is not None else load_lexicon()
    protect = set(config.protect)
    words = tuple(sorted({w for w in config.words if len(w) >= config.min_chars},
                         key=len, reverse=True))
    out: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        exact = None
        best: tuple[float, str] | None = None
        for word in words:
            size = len(word)
            span = text[index:index + size]
            if len(span) < size:
                continue
            if span == word:
                exact = word
                break
            if span in protect or not _clean_span(span):
                continue
            score = pinyin_similarity(span, word, table)
            if score >= config.threshold and (best is None or score > best[0]):
                best = (score, word)
        if exact is not None:
            out.append(exact)
            index += len(exact)
            continue
        if best is not None:
            _, word = best
            span = text[index:index + len(word)]
            corrections.append(
                Correction(
                    segment_id=segment_id,
                    before=span,
                    after=word,
                    rule=RULE_HOTWORD,
                    start=index,
                    end=index + len(word),
                )
            )
            out.append(word)
            index += len(word)
            continue
        out.append(text[index])
        index += 1
    if not corrections:
        return text, corrections
    return "".join(out), corrections
