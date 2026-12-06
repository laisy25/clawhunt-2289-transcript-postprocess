"""Number normalisation: Chinese numerals -> Arabic digits.

Scope rules (deliberately conservative, because the scope forbids any arithmetic
on amounts):

* years read digit by digit: 二零二五年 -> ``2025 年``
* percentages: 百分之三十 -> ``30%``, 百分之二十八点五 -> ``28.5%``
* amounts are *formatted*, never converted: 三万元 -> ``3 万元`` (the unit is
  preserved, nothing is expanded to 30000); a numeral that needs magnitude
  arithmetic to read (三亿五千万) is left untouched instead of being guessed
* a bare numeral with no unit (一 in 第一阶段, 一下) is left untouched
"""

from __future__ import annotations

import re

from ..config import NumberConfig
from ..models import RULE_NUMBER, Correction

DIGITS = "零〇一二三四五六七八九"
DIGIT_VALUE = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
SMALL_UNITS = {"十": 10, "百": 100, "千": 1000}
MAGNITUDES = "万亿"
POINT = "点"
NUMERAL_CHARS = DIGITS + "十百千两" + MAGNITUDES + POINT
PERCENT_UNITS = {"%", "％"}

_PERCENT_RE = re.compile(rf"百分之([{NUMERAL_CHARS}]+)")


def _parse_int_text(text: str) -> int | None:
    """Read 三十/十五/一百二十/二零二五 as an integer; ``None`` if unreadable."""
    if not text:
        return None
    if all(char in DIGITS for char in text):
        if len(text) == 1:
            return DIGIT_VALUE[text]
        # digit-by-digit reading (years, codes) rather than a value with units
        return int("".join(str(DIGIT_VALUE[char]) for char in text))
    total = 0
    section = 0
    number = 0
    seen = False
    for char in text:
        if char == "两":
            number = 2
            seen = True
        elif char in DIGITS:
            number = DIGIT_VALUE[char]
            seen = True
        elif char in SMALL_UNITS:
            if number == 0:
                number = 1
            section += number * SMALL_UNITS[char]
            number = 0
            seen = True
        else:
            return None
    if not seen:
        return None
    return section + number


def _parse_decimal_text(text: str) -> str | None:
    """Read 二十八点五 as ``'28.5'``."""
    if POINT not in text:
        return None
    head, _, tail = text.partition(POINT)
    if not tail or not all(char in DIGITS for char in tail):
        return None
    integer = _parse_int_text(head) if head else 0
    if integer is None:
        return None
    fraction = "".join(str(DIGIT_VALUE[char]) for char in tail)
    return f"{integer}.{fraction}"


def _unit_at(text: str, index: int, units: tuple[str, ...]) -> str:
    for unit in units:
        if text.startswith(unit, index):
            return unit
    return ""


def _format(value: str, unit: str) -> str:
    if unit in PERCENT_UNITS:
        return f"{value}%"
    return f"{value} {unit}" if unit else value


def _format_run(run: str, unit: str) -> str | None:
    if not run:
        return None
    magnitudes = [char for char in run if char in MAGNITUDES]
    if len(magnitudes) > 1:
        # 三亿五千万 needs arithmetic to read; the scope forbids it, so skip
        return None
    if magnitudes:
        if run[-1] not in MAGNITUDES:
            return None
        coefficient_text = run[:-1]
        if not coefficient_text or any(char in MAGNITUDES for char in coefficient_text):
            return None
        coefficient = (
            _parse_decimal_text(coefficient_text)
            if POINT in coefficient_text
            else _parse_int_text(coefficient_text)
        )
        if coefficient is None:
            return None
        magnitude = run[-1]
        if unit in {"元", "块"}:
            return f"{coefficient} {magnitude}{unit}"
        return f"{coefficient} {magnitude}" + (f" {unit}" if unit else "")
    if POINT in run:
        value = _parse_decimal_text(run)
        if value is None:
            return None
        return _format(value, unit)
    if unit == "年" and len(run) == 4 and all(char in DIGITS for char in run):
        return "".join(str(DIGIT_VALUE[char]) for char in run) + " 年"
    value = _parse_int_text(run)
    if value is None or not unit:
        return None
    return _format(str(value), unit)


def _convert_percent(text: str, segment_id: str, corrections: list[Correction]) -> str:
    pieces: list[str] = []
    last = 0
    for match in _PERCENT_RE.finditer(text):
        numeral = match.group(1)
        value = _parse_decimal_text(numeral) if POINT in numeral else _parse_int_text(numeral)
        if value is None:
            continue
        after = f"{value}%"
        pieces.append(text[last:match.start()])
        pieces.append(after)
        corrections.append(
            Correction(
                segment_id=segment_id,
                before=match.group(0),
                after=after,
                rule=RULE_NUMBER,
                start=match.start(),
                end=match.end(),
            )
        )
        last = match.end()
    if not pieces:
        return text
    pieces.append(text[last:])
    return "".join(pieces)


def _convert_runs(
    text: str,
    segment_id: str,
    units: tuple[str, ...],
    corrections: list[Correction],
) -> str:
    out: list[str] = []
    index = 0
    length = len(text)
    ordered_units = tuple(sorted(units, key=len, reverse=True))
    while index < length:
        char = text[index]
        if char in NUMERAL_CHARS and (index == 0 or text[index - 1] not in NUMERAL_CHARS):
            if index > 0 and text[index - 1] == "第":
                # ordinals (第一期 / 第二阶段) are names, not counts
                out.append(char)
                index += 1
                continue
            end = index
            while end < length and text[end] in NUMERAL_CHARS:
                end += 1
            run = text[index:end]
            unit = _unit_at(text, end, ordered_units)
            stop = end + len(unit) if unit else end
            replacement = _format_run(run, unit)
            if replacement is not None and replacement != text[index:stop]:
                out.append(replacement)
                corrections.append(
                    Correction(
                        segment_id=segment_id,
                        before=text[index:stop],
                        after=replacement,
                        rule=RULE_NUMBER,
                        start=index,
                        end=stop,
                    )
                )
            else:
                out.append(text[index:stop])
            index = stop
            continue
        out.append(char)
        index += 1
    return "".join(out)


def apply(text: str, segment_id: str, config: NumberConfig) -> tuple[str, list[Correction]]:
    """Normalise percentages, years and unit-suffixed numerals."""
    corrections: list[Correction] = []
    if not config.enabled or not text:
        return text, corrections
    text = _convert_percent(text, segment_id, corrections)
    text = _convert_runs(text, segment_id, config.units, corrections)
    return text, corrections
