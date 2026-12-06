"""Pipeline invariants: raw_text stability (acceptance 2), draft status, summary."""

from __future__ import annotations

import hashlib
from dataclasses import FrozenInstanceError

import pytest

from app.models import Segment


def test_raw_text_is_never_modified(processor, samples):
    """Acceptance 2: 处理前后 raw_text 完全一致（逐段断言 + 摘要校验）。"""
    for sample in samples:
        segment = Segment(
            segment_id=sample["segment_id"],
            raw_text=sample["raw_text"],
            start_ms=sample["start_ms"],
            end_ms=sample["end_ms"],
        )
        result = processor.process_segment(segment)
        assert result.raw_text == sample["raw_text"]
        assert result.raw_digest == hashlib.sha256(sample["raw_text"].encode("utf-8")).hexdigest()


def test_multiple_changes_still_leave_raw_text_intact(processor):
    raw = "嗯，二零二六年三月示例科级有限公司交付三万元。"
    result = processor.process_segment(Segment("seg-multi", raw))
    assert result.text != raw
    assert result.raw_text == raw


def test_segment_is_frozen_so_a_rule_cannot_rewrite_raw_text():
    segment = Segment("seg-f", "嗯，先对齐范围。")
    with pytest.raises(FrozenInstanceError):
        segment.raw_text = "改掉"  # type: ignore[misc]


def test_result_is_a_draft_that_needs_review(processor):
    result = processor.process_segment(Segment("seg-d", "嗯，先对齐范围。"))
    assert result.status == "draft"
    assert result.needs_review is True


def test_summary_lists_every_rule_that_fired(processor):
    result = processor.process_segment(
        Segment("seg-sum", "嗯，项目在二零二五年三月由示例科级有限公司交付")
    )
    label = result.summary.label
    assert label.startswith("已自动修改：")
    for word in ("标点", "口语词", "数字", "热词"):
        assert word in label, label
    assert result.summary.total == len(result.corrections) > 0
    assert result.summary.counts["hotword"] == 1


def test_summary_says_untouched_when_nothing_changed(processor):
    result = processor.process_segment(Segment("seg-none", "会员空间平台已完成一期验收。"))
    assert result.summary.total == 0
    assert result.summary.label == "未改动"


def test_empty_segment_stays_empty(processor):
    result = processor.process_segment(Segment("seg-empty", ""))
    assert result.text == ""
    assert result.status == "draft"


def test_pipeline_is_idempotent(processor, samples):
    for sample in samples:
        first = processor.process_segment(
            Segment(sample["segment_id"], sample["raw_text"], sample["start_ms"], sample["end_ms"])
        )
        second = processor.process_segment(Segment(sample["segment_id"], first.text))
        assert second.text == first.text, sample["segment_id"]


def test_timestamps_and_speaker_survive_the_pipeline(processor):
    segment = Segment("seg-ts", "嗯，先对齐范围。", start_ms=2000, end_ms=8000, speaker="嘉宾A")
    result = processor.process_segment(segment)
    assert (result.start_ms, result.end_ms, result.speaker) == (2000, 8000, "嘉宾A")


def test_batch_processing_keeps_order(processor, samples):
    segments = [
        Segment(sample["segment_id"], sample["raw_text"]) for sample in samples[:10]
    ]
    results = processor.process(segments)
    assert [r.segment_id for r in results] == [s.segment_id for s in segments]


def test_as_dict_is_json_ready(processor):
    result = processor.process_segment(Segment("seg-json", "嗯，先对齐范围。"))
    payload = result.as_dict()
    assert payload["status"] == "draft"
    assert payload["raw_text"] == "嗯，先对齐范围。"
    assert payload["summary"]["label"].startswith("已自动修改")
    assert isinstance(payload["corrections"], list)
