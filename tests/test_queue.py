"""Review queue: the result is a draft and cannot be sent without approval."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from app.models import Segment
from app.pipeline import Postprocessor
from app.queue import DraftNotApproved, ReviewQueue


@pytest.fixture()
def queue(tmp_path):
    return ReviewQueue(tmp_path / "queue.jsonl")


@pytest.fixture()
def result(processor):
    return processor.process_segment(Segment("seg-q", "嗯，先对齐范围。"))


def test_pipeline_output_enters_the_queue_as_a_draft(queue, result):
    item = queue.submit(result)
    assert item.status == "draft"
    assert item.segment_id == "seg-q"
    assert queue.pending() == (item,)


def test_exporting_a_draft_is_refused(queue, result):
    item = queue.submit(result)
    with pytest.raises(DraftNotApproved):
        queue.export(item.item_id)


def test_export_is_allowed_after_a_reviewer_approves(queue, result):
    item = queue.submit(result)
    approved = queue.approve(item.item_id, reviewer="reviewer-01")
    assert approved.status == "approved"
    assert approved.reviewer == "reviewer-01"
    exported = queue.export(item.item_id)
    assert exported["text"] == result.text
    assert exported["reviewer"] == "reviewer-01"


def test_only_drafts_can_be_submitted(queue, result):
    approved = replace(result, status="approved", needs_review=False)
    with pytest.raises(ValueError):
        queue.submit(approved)


def test_queue_writes_an_audit_trail(tmp_path, result):
    store = tmp_path / "queue.jsonl"
    queue = ReviewQueue(store)
    item = queue.submit(result)
    queue.approve(item.item_id, reviewer="reviewer-02")
    lines = [json.loads(line) for line in store.read_text(encoding="utf-8").splitlines()]
    assert [line["event"] for line in lines] == ["submitted", "approved"]
    assert lines[0]["corrections"], "审计记录里要能还原每次自动修改"


def test_submit_all_queues_every_segment(queue, processor, samples):
    results = processor.process(
        [Segment(sample["segment_id"], sample["raw_text"]) for sample in samples[:5]]
    )
    items = queue.submit_all(results)
    assert len(items) == 5
    assert {item.segment_id for item in items} == {sample["segment_id"] for sample in samples[:5]}


def test_unknown_item_raises(queue):
    with pytest.raises(KeyError):
        queue.export("nope")
