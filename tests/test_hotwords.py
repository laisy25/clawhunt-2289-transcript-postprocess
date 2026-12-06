"""Hot-word correction by pinyin similarity (acceptance 3) and its guards."""

from __future__ import annotations

from dataclasses import replace

from app.config import PostprocessConfig
from app.models import RULE_HOTWORD, Segment
from app.pinyin import is_homophone, pinyin_similarity, syllables
from app.pipeline import Postprocessor


def test_homophone_misrecognition_is_corrected_and_recorded(processor):
    """Acceptance 3: 热词表含「示例科技」时，「示例科级」被纠正并写入 corrections。"""
    result = processor.process_segment(
        Segment(segment_id="seg-h3", raw_text="示例科级的技术团队本周驻场。")
    )
    assert result.text == "示例科技的技术团队本周驻场。"

    corrections = [c for c in result.corrections if c.rule == RULE_HOTWORD]
    assert len(corrections) == 1
    correction = corrections[0]
    assert correction.segment_id == "seg-h3"
    assert correction.before == "示例科级"
    assert correction.after == "示例科技"
    assert correction.rule == "hotword"


def test_company_suffix_variant_is_corrected_as_a_whole(processor):
    result = processor.process_segment(Segment("seg-h1", "这次活动由示例科级有限公司承办。"))
    assert result.text == "这次活动由示例科技有限公司承办。"
    assert result.corrections[0].before == "示例科级有限公司"
    assert result.corrections[0].after == "示例科技有限公司"


def test_other_homophones_are_corrected(text_of):
    assert text_of("我们和示例科鸡签了三年的服务协议。") == "我们和示例科技签了3 年的服务协议。"
    assert text_of("会员空间平抬已经上线试运行。") == "会员空间平台已经上线试运行。"
    assert text_of("产业资源连接平太是今年的重点。") == "产业资源连接平台是今年的重点。"


def test_already_correct_hot_word_is_not_touched(processor):
    result = processor.process_segment(Segment("seg-ok", "会员空间平台已经上线试运行。"))
    assert result.text == "会员空间平台已经上线试运行。"
    assert not [c for c in result.corrections if c.rule == RULE_HOTWORD]


def test_protect_list_blocks_a_legitimate_homophone():
    from app.config import HotwordConfig
    from app.rules import hotwords

    unprotected = HotwordConfig(words=("会员空间",), protect=())
    guarded = HotwordConfig(words=("会员空间",), protect=("会员控件",))
    assert hotwords.apply("会员控件已上线。", "seg-p1", unprotected)[0] == "会员空间已上线。"
    assert hotwords.apply("会员控件已上线。", "seg-p2", guarded)[0] == "会员控件已上线。"


def test_threshold_blocks_partial_homophones():
    config = PostprocessConfig.defaults()
    processor = Postprocessor(config=config)
    # 期(qi)/技(ji) share the final only -> similarity 0.95, above the 0.86 default
    assert processor.process_segment(Segment("seg-t1", "示例科期的方案本周确认。")).text == "示例科技的方案本周确认。"

    strict = Postprocessor(config=config.with_hotword_threshold(0.97))
    assert strict.process_segment(Segment("seg-t2", "示例科期的方案本周确认。")).text == "示例科期的方案本周确认。"


def test_unrelated_text_is_not_rewritten(processor):
    raw = "会员企业都在园区设了接待点。"
    assert processor.process_segment(Segment("seg-u", raw)).text == raw


def test_disabling_hotword_rule_keeps_misrecognition():
    """Acceptance 4 (热词类): 关掉开关后热词纠正不再发生。"""
    config = PostprocessConfig.defaults().with_rule(RULE_HOTWORD, False)
    processor = Postprocessor(config=config)
    raw = "示例科级的技术团队本周驻场。"
    assert processor.process_segment(Segment("seg-off", raw)).text == raw


def test_pinyin_similarity_ignores_tones_and_matches_homophones():
    assert pinyin_similarity("示例科级", "示例科技") == 1.0
    assert pinyin_similarity("会员空间平抬", "会员空间平台") == 1.0
    assert pinyin_similarity("示例科技", "示例科技") == 1.0
    assert is_homophone("示例科级", "示例科技") is True
    assert pinyin_similarity("会员", "科技") < 0.2
    assert syllables("示例科技") == ("shi", "li", "ke", "ji")
