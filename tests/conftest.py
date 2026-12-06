"""Shared fixtures for the post-processing test suite."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import PostprocessConfig, PostprocessConfig as Config  # noqa: E402
from app.models import Segment  # noqa: E402
from app.pipeline import Postprocessor  # noqa: E402

SAMPLES_PATH = ROOT / "data" / "sentences.json"


def load_samples() -> list[dict]:
    return json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def samples() -> list[dict]:
    return load_samples()


@pytest.fixture()
def processor() -> Postprocessor:
    return Postprocessor(config=PostprocessConfig.defaults())


@pytest.fixture()
def run(processor):
    """Process one raw string and return the SegmentResult."""

    def _run(raw: str, segment_id: str = "seg-0001", start_ms: int = 0, end_ms: int = 4200):
        return processor.process_segment(
            Segment(segment_id=segment_id, raw_text=raw, start_ms=start_ms, end_ms=end_ms)
        )

    return _run


@pytest.fixture()
def make_processor():
    """Build a processor with selected rule switches overridden."""

    def _make(**switches) -> Postprocessor:
        config: Config = PostprocessConfig.defaults()
        for rule, enabled in switches.items():
            config = config.with_rule(rule, enabled)
        return Postprocessor(config=config)

    return _make


@pytest.fixture()
def text_of(make_processor):
    def _text(raw: str, **switches) -> str:
        processor = make_processor(**switches)
        return processor.process_segment(Segment(segment_id="seg-x", raw_text=raw)).text

    return _text
