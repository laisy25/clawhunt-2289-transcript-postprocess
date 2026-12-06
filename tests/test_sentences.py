"""Acceptance 1: 30+ fictional sentences covering the four rule classes.

Every sentence is hand-authored together with its expected output; the corpus
lives in ``data/sentences.json`` so it can be reviewed without reading code.
"""

from __future__ import annotations

import pytest

from conftest import load_samples

SAMPLES = load_samples()
COVERED_RULES = ("punctuation", "filler", "number", "hotword")


@pytest.mark.parametrize("sample", SAMPLES, ids=[s["segment_id"] for s in SAMPLES])
def test_fictional_sentence_matches_expected_output(sample, processor):
    """Acceptance 1: 每一句的期望输出都必须逐字一致。"""
    from app.models import Segment

    result = processor.process_segment(
        Segment(
            segment_id=sample["segment_id"],
            raw_text=sample["raw_text"],
            start_ms=sample["start_ms"],
            end_ms=sample["end_ms"],
        )
    )
    assert result.text == sample["expected_text"], (
        f"{sample['segment_id']} 期望 {sample['expected_text']!r} 实际 {result.text!r}"
    )


def test_corpus_has_at_least_thirty_sentences():
    assert len(SAMPLES) >= 30
    assert len({s["segment_id"] for s in SAMPLES}) == len(SAMPLES)
    assert len({s["raw_text"] for s in SAMPLES}) == len(SAMPLES)


@pytest.mark.parametrize("rule", COVERED_RULES)
def test_every_rule_class_is_covered_by_at_least_six_sentences(rule):
    covering = [s for s in SAMPLES if rule in s["categories"]]
    assert len(covering) >= 6, f"{rule} 只有 {len(covering)} 句"


def test_every_sentence_is_marked_fictional():
    assert all(s["fictional"] is True for s in SAMPLES)


def test_corpus_actually_exercises_all_four_rules():
    """语料不能只是标点题：四类规则都要有独立可判定的样本。"""
    for rule in COVERED_RULES:
        assert any(rule in s["categories"] for s in SAMPLES)
    # 混合样本必须同时命中四类，用来验证规则叠加顺序
    mixed = [s for s in SAMPLES if set(s["categories"]) == set(COVERED_RULES)]
    assert mixed, "缺少同时覆盖四类规则的样本"
