"""Independent rule switches (acceptance 4) and configuration loading."""

from __future__ import annotations

import pytest

from app.config import FillerSpec, PostprocessConfig
from app.models import Segment
from app.pipeline import Postprocessor

ALL_RULES = ("punctuation", "filler", "number", "hotword")


@pytest.mark.parametrize("rule", ALL_RULES)
def test_turning_a_rule_off_suppresses_only_its_own_edits(rule):
    raw = "嗯，项目在二零二五年三月由示例科级有限公司交付"
    on = Postprocessor(config=PostprocessConfig.defaults())
    off = Postprocessor(config=PostprocessConfig.defaults().with_rule(rule, False))

    assert on.process_segment(Segment("seg-on", raw)).text != raw
    result_off = off.process_segment(Segment("seg-off", raw))

    if rule == "filler":
        assert result_off.text.startswith("嗯，")
    elif rule == "number":
        assert "二零二五年" in result_off.text
    elif rule == "hotword":
        assert "示例科级" in result_off.text
    else:  # punctuation: no final stop is added
        assert not result_off.text.endswith("。")
    # the other rules still run
    assert result_off.text != raw


def test_all_rules_off_returns_the_raw_text_for_every_sample(samples):
    config = PostprocessConfig.defaults()
    for rule in ALL_RULES:
        config = config.with_rule(rule, False)
    processor = Postprocessor(config=config)
    for sample in samples:
        result = processor.process_segment(
            Segment(sample["segment_id"], sample["raw_text"], sample["start_ms"], sample["end_ms"])
        )
        assert result.text == sample["raw_text"], sample["segment_id"]
        assert not result.corrections


def test_enabled_rules_reflects_the_switches():
    config = PostprocessConfig.defaults().with_rule("filler", False)
    assert config.enabled_rules() == ("punctuation", "number", "hotword")
    assert config.is_enabled("filler") is False


def test_unknown_rule_switch_is_rejected():
    with pytest.raises(KeyError):
        PostprocessConfig.defaults().with_rule("punctuation_extra", False)


def test_env_switches_override_defaults(monkeypatch):
    monkeypatch.setenv("PP_RULE_FILLER", "off")
    monkeypatch.setenv("PP_RULE_HOTWORD", "0")
    monkeypatch.setenv("PP_HOTWORD_THRESHOLD", "0.93")
    config = PostprocessConfig.from_env()
    assert config.is_enabled("filler") is False
    assert config.is_enabled("hotword") is False
    assert config.is_enabled("number") is True
    assert config.hotword.threshold == 0.93


def test_env_rejects_unreadable_switch_value(monkeypatch):
    monkeypatch.setenv("PP_RULE_NUMBER", "maybe")
    with pytest.raises(ValueError):
        PostprocessConfig.from_env()


def test_env_can_replace_word_lists(monkeypatch):
    monkeypatch.setenv("PP_HOTWORD_WORDS", "示例科技,会员空间平台")
    monkeypatch.setenv("PP_FILLER_WORDS", "嗯,啊")
    config = PostprocessConfig.from_env()
    assert config.hotword.words == ("示例科技", "会员空间平台")
    assert [spec.word for spec in config.filler.fillers] == ["嗯", "啊"]
    assert all(isinstance(spec, FillerSpec) for spec in config.filler.fillers)


def test_yaml_example_loads(tmp_path):
    example = tmp_path / "config.yaml"
    example.write_text(
        "rules:\n"
        "  punctuation: {enabled: true}\n"
        "  filler: {enabled: false, fillers: [{word: 嗯, mode: always}]}\n"
        "  number: {enabled: true}\n"
        "  hotword: {enabled: true, threshold: 0.9, words: [示例科技], protect: [会员控件]}\n",
        encoding="utf-8",
        newline="\n",
    )
    config = PostprocessConfig.from_yaml(example)
    assert config.is_enabled("filler") is False
    assert config.hotword.threshold == 0.9
    assert config.hotword.words == ("示例科技",)
    assert config.hotword.protect == ("会员控件",)
    assert config.filler.fillers == (FillerSpec("嗯", "always"),)


def test_committed_example_config_is_valid():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    config = PostprocessConfig.from_yaml(root / "config" / "postprocess.example.yaml")
    assert config.enabled_rules() == ALL_RULES
    assert config.hotword.threshold == 0.86
    assert len(config.filler.fillers) >= 8
    assert "示例科技" in config.hotword.words


def test_env_config_path_is_used(monkeypatch, tmp_path):
    path = tmp_path / "pp.yaml"
    path.write_text(
        "rules:\n  number: {enabled: false}\n",
        encoding="utf-8",
        newline="\n",
    )
    monkeypatch.setenv("PP_CONFIG", str(path))
    config = PostprocessConfig.from_env()
    assert config.is_enabled("number") is False
    assert config.is_enabled("punctuation") is True
