"""Small JSON files on disk for assistant state (gitignored)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, Optional


class StoreError(RuntimeError):
    """A local JSON store could not be read or written."""


class JsonStore:
    def __init__(
        self,
        path: Path,
        default: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.path = Path(path)
        self.default = default if default is not None else {}

    def read(self) -> Dict[str, Any]:
        if not self.path.is_file():
            return json.loads(json.dumps(self.default))
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, json.JSONDecodeError) as exc:
            raise StoreError("Could not read {0}: {1}".format(self.path, exc)) from exc
        if not isinstance(data, dict):
            raise StoreError("{0} must contain a JSON object.".format(self.path))
        return data

    def write(self, data: Dict[str, Any]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(data, indent=2, sort_keys=True) + "\n"
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(payload, encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            raise StoreError("Could not write {0}: {1}".format(self.path, exc)) from exc

    def update(self, mutator: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
        data = self.read()
        mutator(data)
        self.write(data)
        return data
