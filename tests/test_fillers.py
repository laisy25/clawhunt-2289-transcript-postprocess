"""Filler deletion: configurable list, protected demonstratives, stable timing."""

from __future__ import annotations

from dataclasses import replace

from app.config import FillerSpec, PostprocessConfig
from app.models import RULE_FILLER, Segment
from app.pipeline import Postprocessor


def test_interjection_is_deleted(text_of):
    assert text_of("嗯，这个方案先对齐范围。") == "这个方案先对齐范围。"


def test_three_interjections_in_a_row_are_all_deleted(text_of):
    assert text_of("嗯，啊，呃，都记下了。") == "都记下了。"


def test_demonstrative_is_not_deleted_when_it_heads_a_noun(text_of):
    assert text_of("那个方案我们下周复盘。") == "那个方案我们下周复盘。"
    assert text_of("这个功能先放一放。") == "这个功能先放一放。"


def test_isolated_demonstrative_is_deleted(text_of):
    assert text_of("呃，那个，报价里有三项是选配。") == "报价里有三项是选配。"


def test_stutter_is_collapsed_then_removed(text_of):
    assert text_of("那个那个，我们下周再确认排期。") == "我们下周再确认排期。"
    assert text_of("就是说就是说，客户要的是可配置流程。") == "客户要的是可配置流程。"


def test_stutter_before_noun_collapses_to_one_copy(text_of):
    result = text_of("这个这个方案要拆成两步。")
    assert result == "这个方案要拆成两步。"
    assert "这个这个" not in result


def test_filler_in_the_middle_takes_its_comma_with_it(text_of):
    assert text_of("我们先把需求聊清楚，嗯，然后再排期。") == "我们先把需求聊清楚，然后再排期。"


def test_timestamps_are_untouched_by_deletion(processor):
    result = processor.process_segment(
        Segment("seg-t", "嗯，这个方案先对齐范围。", start_ms=1200, end_ms=5400)
    )
    assert (result.start_ms, result.end_ms) == (1200, 5400)


def test_deletion_is_recorded_with_the_removed_text(processor):
    result = processor.process_segment(Segment("seg-r", "嗯，这个方案先对齐范围。"))
    filler_corrections = [c for c in result.corrections if c.rule == RULE_FILLER]
    assert filler_corrections
    assert filler_corrections[0].before == "嗯，"
    assert filler_corrections[0].after == ""
    assert filler_corrections[0].segment_id == "seg-r"


def test_custom_word_list_replaces_the_default(make_processor):
    config = PostprocessConfig.defaults()
    config = replace(config, filler=replace(config.filler, fillers=(FillerSpec("那个", "always"),)))
    processor = Postprocessor(config=config)
    assert processor.process_segment(Segment("seg-c", "那个方案我们下周复盘。")).text == "方案我们下周复盘。"


def test_strip_pause_can_be_switched_off(make_processor):
    config = PostprocessConfig.defaults().with_rule("punctuation", False)
    config = replace(config, filler=replace(config.filler, strip_pause=False))
    processor = Postprocessor(config=config)
    assert processor.process_segment(Segment("seg-s", "先说清楚，嗯，再排期。")).text == "先说清楚，，再排期。"


def test_disabling_filler_rule_keeps_every_filler():
    """Acceptance 4 (口语词类): 关掉开关后口语词删减不再发生。"""
    config = PostprocessConfig.defaults().with_rule(RULE_FILLER, False)
    processor = Postprocessor(config=config)
    raw = "嗯，那个那个，我们下周再确认排期。"
    assert processor.process_segment(Segment("seg-off", raw)).text == raw
