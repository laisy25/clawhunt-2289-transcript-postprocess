"""Configuration for the four post-processing rules.

Everything that can change at deploy time comes from the environment (see
``.env.example``); the YAML files under ``config/`` are templates that the
deployment copies to a path named by ``PP_CONFIG``. No secrets belong here and
nothing is read from the repository's own defaults when the environment says
otherwise.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping

from .models import RULE_FILLER, RULE_HOTWORD, RULE_NUMBER, RULE_ORDER, RULE_PUNCTUATION

TRUTHY = {"1", "true", "yes", "on", "y", "t"}
FALSY = {"0", "false", "no", "off", "n", "f"}

PAUSE_MARKS = "，、；：,;:"


@dataclass(frozen=True, slots=True)
class FillerSpec:
    """One filler entry.

    ``mode`` is one of:

    * ``always``    – delete wherever it appears (interjections such as 嗯/呃)
    * ``isolated``  – delete only when bounded by a pause mark or the segment edge
      (protects demonstratives like「那个方案」)
    * ``dedupe``    – collapse a stutter (那个那个 / 就是说就是说) to one copy,
      which a following ``isolated`` entry then removes when it is a filler
    """

    word: str
    mode: str = "isolated"

    def __post_init__(self) -> None:
        if self.mode not in {"always", "isolated", "dedupe"}:
            raise ValueError(f"unknown filler mode: {self.mode}")
        if not self.word:
            raise ValueError("filler word must not be empty")


DEFAULT_FILLERS: tuple[FillerSpec, ...] = (
    FillerSpec("嗯", "always"),
    FillerSpec("呃", "always"),
    FillerSpec("唉", "always"),
    FillerSpec("啊", "isolated"),
    FillerSpec("那个", "dedupe"),
    FillerSpec("这个", "dedupe"),
    FillerSpec("就是说", "dedupe"),
    FillerSpec("然后", "dedupe"),
    FillerSpec("那个", "isolated"),
    FillerSpec("这个", "isolated"),
    FillerSpec("就是说", "isolated"),
)

DEFAULT_HOTWORDS: tuple[str, ...] = (
    "示例科技",
    "示例科技有限公司",
    "会员空间平台",
    "产业资源连接平台",
    "个人 IP 内容助手",
)

DEFAULT_UNITS: tuple[str, ...] = (
    "分钟", "小时", "平方米", "公里", "个", "位", "名", "家", "人", "次",
    "天", "月", "日", "年", "条", "场", "份", "届", "倍", "岁", "周",
    "台", "间", "层", "元", "块",
)


@dataclass(frozen=True, slots=True)
class PunctuationConfig:
    enabled: bool = True
    ensure_final_stop: bool = True
    collapse_repeats: bool = True


@dataclass(frozen=True, slots=True)
class FillerConfig:
    enabled: bool = True
    fillers: tuple[FillerSpec, ...] = DEFAULT_FILLERS
    strip_pause: bool = True


@dataclass(frozen=True, slots=True)
class NumberConfig:
    enabled: bool = True
    units: tuple[str, ...] = DEFAULT_UNITS


@dataclass(frozen=True, slots=True)
class HotwordConfig:
    enabled: bool = True
    words: tuple[str, ...] = DEFAULT_HOTWORDS
    threshold: float = 0.86
    min_chars: int = 2
    protect: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PostprocessConfig:
    punctuation: PunctuationConfig = PunctuationConfig()
    filler: FillerConfig = FillerConfig()
    number: NumberConfig = NumberConfig()
    hotword: HotwordConfig = HotwordConfig()
    source: str = "defaults"

    # -- switches ---------------------------------------------------------
    def is_enabled(self, rule: str) -> bool:
        section = self.section(rule)
        return bool(section.enabled)

    def section(self, rule: str):
        try:
            return getattr(self, rule)
        except AttributeError:  # pragma: no cover - guarded by callers
            raise KeyError(f"unknown rule: {rule}") from None

    def enabled_rules(self) -> tuple[str, ...]:
        return tuple(rule for rule in RULE_ORDER if self.is_enabled(rule))

    def with_rule(self, rule: str, enabled: bool) -> "PostprocessConfig":
        """Return a copy with one rule switched on/off (used by tests/CLI)."""
        section = self.section(rule)
        return replace(self, **{rule: replace(section, enabled=enabled)}, source=f"{self.source}+{rule}={enabled}")

    def with_hotword_threshold(self, threshold: float) -> "PostprocessConfig":
        return replace(self, hotword=replace(self.hotword, threshold=threshold))

    # -- loaders ----------------------------------------------------------
    @classmethod
    def defaults(cls) -> "PostprocessConfig":
        return cls()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "PostprocessConfig":
        env = os.environ if env is None else env
        config = cls.defaults()
        path = env.get("PP_CONFIG")
        if path:
            config = cls.from_yaml(path)
        return config._apply_env(env)

    def _apply_env(self, env: Mapping[str, str]) -> "PostprocessConfig":
        config = self
        for rule, var in (
            (RULE_PUNCTUATION, "PP_RULE_PUNCTUATION"),
            (RULE_FILLER, "PP_RULE_FILLER"),
            (RULE_NUMBER, "PP_RULE_NUMBER"),
            (RULE_HOTWORD, "PP_RULE_HOTWORD"),
        ):
            raw = env.get(var)
            if raw is None or not raw.strip():
                continue
            flag = _parse_bool(raw, var)
            config = config.with_rule(rule, flag)

        threshold = env.get("PP_HOTWORD_THRESHOLD")
        if threshold:
            config = config.with_hotword_threshold(float(threshold))

        words = env.get("PP_HOTWORD_WORDS")
        if words:
            config = replace(config, hotword=replace(config.hotword, words=_split(words)))

        protect = env.get("PP_HOTWORD_PROTECT")
        if protect:
            config = replace(config, hotword=replace(config.hotword, protect=_split(protect)))

        filler_words = env.get("PP_FILLER_WORDS")
        if filler_words:
            config = replace(
                config,
                filler=replace(config.filler, fillers=tuple(FillerSpec(w, "isolated") for w in _split(filler_words))),
            )

        units = env.get("PP_NUMBER_UNITS")
        if units:
            config = replace(config, number=replace(config.number, units=_split(units)))

        enabled = env.get("PP_FILLER_STRIP_PAUSE")
        if enabled is not None and enabled.strip():
            config = replace(
                config,
                filler=replace(config.filler, strip_pause=_parse_bool(enabled, "PP_FILLER_STRIP_PAUSE")),
            )
        return config

    @classmethod
    def from_yaml(cls, path: str | Path) -> "PostprocessConfig":
        import yaml  # imported lazily so the module works without the optional dep

        raw: dict[str, Any] = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        return cls.from_mapping(raw, source=str(path))

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any], source: str = "mapping") -> "PostprocessConfig":
        rules = raw.get("rules") or {}
        configuration = cls(source=source)

        punctuation = rules.get("punctuation") or {}
        if punctuation:
            configuration = replace(
                configuration,
                punctuation=PunctuationConfig(
                    enabled=bool(punctuation.get("enabled", True)),
                    ensure_final_stop=bool(punctuation.get("ensure_final_stop", True)),
                    collapse_repeats=bool(punctuation.get("collapse_repeats", True)),
                ),
            )

        filler = rules.get("filler") or {}
        if filler:
            specs = filler.get("fillers")
            filler_config = FillerConfig(
                enabled=bool(filler.get("enabled", True)),
                strip_pause=bool(filler.get("strip_pause", True)),
                fillers=(
                    tuple(FillerSpec(item["word"], item.get("mode", "isolated")) for item in specs)
                    if specs
                    else DEFAULT_FILLERS
                ),
            )
            configuration = replace(configuration, filler=filler_config)

        number = rules.get("number") or {}
        if number:
            units = number.get("units")
            configuration = replace(
                configuration,
                number=NumberConfig(
                    enabled=bool(number.get("enabled", True)),
                    units=tuple(units) if units else DEFAULT_UNITS,
                ),
            )

        hotword = rules.get("hotword") or {}
        if hotword:
            configuration = replace(
                configuration,
                hotword=HotwordConfig(
                    enabled=bool(hotword.get("enabled", True)),
                    words=tuple(hotword.get("words") or DEFAULT_HOTWORDS),
                    threshold=float(hotword.get("threshold", 0.86)),
                    min_chars=int(hotword.get("min_chars", 2)),
                    protect=tuple(hotword.get("protect") or ()),
                ),
            )
        return configuration


def _parse_bool(raw: str, name: str) -> bool:
    value = raw.strip().lower()
    if value in TRUTHY:
        return True
    if value in FALSY:
        return False
    raise ValueError(f"{name} expects on/off, got {raw!r}")


def _split(raw: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in raw.replace("，", ",").split(",") if part.strip())
