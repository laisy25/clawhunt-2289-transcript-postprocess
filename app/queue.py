"""Review queue: post-processing output is a draft and cannot be sent directly.

The scope says the result "仍是草稿，进入复核队列，不得直接对外发送". This module is
the only door out of the pipeline, so the rule is enforced in code rather than by
convention: :meth:`ReviewQueue.export` refuses anything that has not been
explicitly approved by a reviewer.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .models import STATUS_APPROVED, STATUS_DRAFT, SegmentResult


class DraftNotApproved(RuntimeError):
    """Raised when a draft is exported before a reviewer approves it."""


@dataclass(slots=True)
class QueueItem:
    item_id: str
    segment_id: str
    text: str
    status: str
    corrections: tuple[dict, ...]
    submitted_at: str
    reviewer: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ReviewQueue:
    """In-memory queue with an optional JSONL audit trail."""

    def __init__(self, store_path: str | Path | None = None) -> None:
        self._items: dict[str, QueueItem] = {}
        self._store = Path(store_path) if store_path else None
        if self._store:
            self._store.parent.mkdir(parents=True, exist_ok=True)

    # -- write ------------------------------------------------------------
    def submit(self, result: SegmentResult) -> QueueItem:
        if result.status != STATUS_DRAFT or not result.needs_review:
            raise ValueError("only drafts enter the review queue")
        item = QueueItem(
            item_id=uuid.uuid4().hex,
            segment_id=result.segment_id,
            text=result.text,
            status=STATUS_DRAFT,
            corrections=tuple(c.as_dict() for c in result.corrections),
            submitted_at=_now(),
        )
        self._items[item.item_id] = item
        self._append({"event": "submitted", **item.as_dict()})
        return item

    def submit_all(self, results: Iterable[SegmentResult]) -> list[QueueItem]:
        return [self.submit(result) for result in results]

    def approve(self, item_id: str, reviewer: str) -> QueueItem:
        item = self._require(item_id)
        approved = QueueItem(
            item_id=item.item_id,
            segment_id=item.segment_id,
            text=item.text,
            status=STATUS_APPROVED,
            corrections=item.corrections,
            submitted_at=item.submitted_at,
            reviewer=reviewer,
        )
        self._items[item_id] = approved
        self._append({"event": "approved", **approved.as_dict()})
        return approved

    # -- read -------------------------------------------------------------
    def pending(self) -> tuple[QueueItem, ...]:
        return tuple(item for item in self._items.values() if item.status == STATUS_DRAFT)

    def get(self, item_id: str) -> QueueItem:
        return self._require(item_id)

    def export(self, item_id: str) -> dict:
        """Hand the text to the downstream sender; drafts are refused."""
        item = self._require(item_id)
        if item.status != STATUS_APPROVED:
            raise DraftNotApproved(
                f"segment {item.segment_id} is still a draft; reviewer approval required"
            )
        self._append({"event": "exported", "item_id": item_id})
        return {"segment_id": item.segment_id, "text": item.text, "reviewer": item.reviewer}

    # -- internals --------------------------------------------------------
    def _require(self, item_id: str) -> QueueItem:
        try:
            return self._items[item_id]
        except KeyError:
            raise KeyError(f"unknown queue item: {item_id}") from None

    def _append(self, payload: dict) -> None:
        if not self._store:
            return
        with self._store.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
