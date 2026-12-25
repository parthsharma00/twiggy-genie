"""Writes what happened in each chat message to a file, one JSON object per line. Off by default."""

import json
import logging
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


class Trace:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, turn: str, event: str, data: dict[str, Any]) -> None:
        # The address is private and no check needs it.
        data = {key: value for key, value in data.items() if key != "address"}
        line = {"time": datetime.now(UTC).isoformat(), "turn": turn, "event": event}
        text = json.dumps(line | data, ensure_ascii=False)
        try:
            with self._lock, self.path.open("a", encoding="utf-8") as file:
                file.write(text + "\n")
        except OSError:  # a full disk must not stop the chat
            log.exception("could not write the trace")
