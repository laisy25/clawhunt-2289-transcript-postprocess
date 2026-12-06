"""Punctuation restoration: full-width conversion, tidy-up, final stop."""

from __future__ import annotations

from app.config import PostprocessConfig
from app.models import RULE_PUNCTUATION, Segment
from app.pipeline import Postprocessor


def test_ascii_question_mark_becomes_full_width(text_of):
    assert text_of("报价包含实施与培训吗?") == "报价包含实施与培训吗？"


def test_ascii_comma_between_chinese_becomes_full_width(text_of):
    assert text_of("第一期共30周,6个阶段。") == "第一期共30周，6个阶段。"


def test_ascii_colon_becomes_full_width(text_of):
    assert text_of("客户说:先看驾驶舱。") == "客户说：先看驾驶舱。"


def test_ascii_exclamation_becomes_full_width(text_of):
    assert text_of("系统私有化部署,数据不出境!") == "系统私有化部署，数据不出境！"


def test_missing_final_stop_is_added(text_of):
    assert text_of("会员空间平台已上线") == "会员空间平台已上线。"


def test_duplicated_marks_are_collapsed(text_of):
    assert text_of("交付方按阶段提交，，，里程碑清单") == "交付方按阶段提交，里程碑清单。"


def test_trailing_pause_is_replaced_by_final_stop(text_of):
    assert text_of("先把范围对齐，") == "先把范围对齐。"


def test_leading_pause_is_stripped(text_of):
    assert text_of("，先看驾驶舱。") == "先看驾驶舱。"


def test_spaces_between_chinese_characters_are_removed(text_of):
    assert text_of("招商页面的首屏文案 需要重写。") == "招商页面的首屏文案需要重写。"


def test_decimal_point_is_not_turned_into_a_full_stop(text_of):
    assert text_of("年度增长3.5个百分点。") == "年度增长3.5个百分点。"


def test_final_stop_is_not_doubled(text_of):
    assert text_of("会员空间平台已完成一期验收。。") == "会员空间平台已完成一期验收。"


def test_punctuation_rule_records_corrections(processor):
    result = processor.process_segment(Segment(segment_id="seg-p", raw_text="报价包含实施吗?"))
    rules = {correction.rule for correction in result.corrections}
    assert rules == {RULE_PUNCTUATION}
    assert any(c.before == "?" and c.after == "？" for c in result.corrections)


def test_disabling_punctuation_keeps_raw_text_as_is():
    """Acceptance 4 (标点类): 关掉开关后标点类改动不再发生。"""
    config = PostprocessConfig.defaults().with_rule(RULE_PUNCTUATION, False)
    processor = Postprocessor(config=config)
    raw = "报价包含实施吗?"
    assert processor.process_segment(Segment("seg-off", raw)).text == raw


def test_punctuation_is_idempotent(processor):
    once = processor.process_segment(Segment("seg-i", "会员空间平台已上线")).text
    twice = processor.process_segment(Segment("seg-i", once)).text
    assert once == twice == "会员空间平台已上线。"
