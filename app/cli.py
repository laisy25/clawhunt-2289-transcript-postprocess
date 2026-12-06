"""Command line entry point.

Examples
--------
Run the fictional sample corpus and print per-segment results::

    python -m app.cli --demo

Post-process a JSON list of segments::

    python -m app.cli --input segments.json --output result.json

``segments.json`` is ``[{"segment_id": "...", "raw_text": "...", "start_ms": 0,
"end_ms": 1000}]``.

Config is environment driven: ``PP_CONFIG`` points at a YAML file (copy
``config/postprocess.example.yaml``), and ``PP_RULE_*`` switches override it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import PostprocessConfig
from .models import Segment
from .pipeline import Postprocessor
from .queue import ReviewQueue

DEFAULT_SAMPLES = Path(__file__).resolve().parent.parent / "data" / "sentences.json"


def load_segments(path: Path) -> list[Segment]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [
        Segment(
            segment_id=item["segment_id"],
            raw_text=item["raw_text"],
            start_ms=int(item.get("start_ms", 0)),
            end_ms=int(item.get("end_ms", 0)),
            speaker=item.get("speaker"),
        )
        for item in payload
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="转写稿后处理：标点、口语词、数字、热词")
    parser.add_argument("--input", type=Path, help="segments JSON (list of objects)")
    parser.add_argument("--output", type=Path, help="write results as JSON")
    parser.add_argument("--demo", action="store_true", help="run the bundled fictional corpus")
    parser.add_argument("--config", type=Path, help="YAML config (defaults to PP_CONFIG)")
    parser.add_argument("--disable", action="append", default=[], choices=["punctuation", "filler", "number", "hotword"],
                        help="switch a rule off for this run")
    parser.add_argument("--queue-store", type=Path, help="optional JSONL audit file for the review queue")
    args = parser.parse_args(argv)

    config = PostprocessConfig.from_yaml(args.config) if args.config else PostprocessConfig.from_env()
    for rule in args.disable:
        config = config.with_rule(rule, False)

    if args.demo:
        segments = load_segments(DEFAULT_SAMPLES)
    elif args.input:
        segments = load_segments(args.input)
    else:
        parser.error("either --demo or --input is required")

    processor = Postprocessor(config=config)
    results = processor.process(segments)
    queue = ReviewQueue(args.queue_store)
    queue.submit_all(results)

    payload = [result.as_dict() for result in results]
    if args.output:
        args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8", newline="\n")

    for result in results:
        marker = "~" if result.changed else "="
        print(f"[{marker}] {result.segment_id} {result.text}")
        if result.changed:
            print(f"    {result.summary.label}")
    changed = sum(1 for result in results if result.changed)
    print(f"\n{len(results)} 段，改动 {changed} 段，待复核 {len(queue.pending())} 段（草稿，不会对外发送）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
