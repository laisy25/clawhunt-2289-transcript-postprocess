"""Number normalisation: years, percentages, unit-suffixed counts, money.

The money cases are the important ones: the scope allows formatting only, so a
formatted amount must keep its unit and must never become an expanded number.
"""

from __future__ import annotations

from app.config import PostprocessConfig
from app.models import RULE_NUMBER, Segment
from app.pipeline import Postprocessor


def test_year_is_read_digit_by_digit(text_of):
    assert text_of("项目在二零二五年启动。") == "项目在2025 年启动。"


def test_percentage_uses_the_percent_sign(text_of):
    assert text_of("本月招商转化率达到百分之三十。") == "本月招商转化率达到30%。"


def test_decimal_percentage(text_of):
    assert text_of("本月招商转化率达到百分之二十八点五。") == "本月招商转化率达到28.5%。"


def test_money_is_formatted_but_never_converted(text_of):
    result = text_of("合同金额三万元，不含税。")
    assert result == "合同金额3 万元，不含税。"
    assert "30000" not in result
    assert "3 万元" in result


def test_ten_thousand_coefficient_keeps_the_magnitude_unit(text_of):
    assert text_of("预算一百万，需要三次审批。") == "预算100 万，需要3 次审批。"
    assert text_of("合同金额三千元。") == "合同金额3000 元。"


def test_expression_needing_magnitude_arithmetic_is_left_alone(text_of):
    # 三亿五千万 would require multiplying by 10000 in the middle; scope forbids it
    raw = "项目规模三亿五千万。"
    assert text_of(raw) == raw


def test_bare_numeral_without_unit_is_left_alone(text_of):
    assert text_of("第一阶段先做会员数据中台。") == "第一阶段先做会员数据中台。"


def test_ordinal_prefix_is_not_treated_as_a_count(text_of):
    assert text_of("第一期共30周，6个阶段。") == "第一期共30周，6个阶段。"


def test_long_unit_is_preferred_over_short_unit(text_of):
    assert text_of("会议时长九十分钟，线上参与一百二十人。") == "会议时长90 分钟，线上参与120 人。"


def test_number_corrections_record_before_and_after(processor):
    result = processor.process_segment(Segment("seg-n", "合同金额三万元，不含税。"))
    numbers = [c for c in result.corrections if c.rule == RULE_NUMBER]
    assert numbers
    assert numbers[0].before == "三万元"
    assert numbers[0].after == "3 万元"
    assert numbers[0].segment_id == "seg-n"


def test_number_rule_is_idempotent(processor):
    once = processor.process_segment(Segment("seg-ni", "项目在二零二五年三月启动。")).text
    twice = processor.process_segment(Segment("seg-ni", once)).text
    assert once == twice


def test_disabling_number_rule_keeps_chinese_numerals():
    """Acceptance 4 (数字类): 关掉开关后数字规范不再发生。"""
    config = PostprocessConfig.defaults().with_rule(RULE_NUMBER, False)
    processor = Postprocessor(config=config)
    raw = "项目在二零二五年三月启动。"
    assert processor.process_segment(Segment("seg-off", raw)).text == raw
