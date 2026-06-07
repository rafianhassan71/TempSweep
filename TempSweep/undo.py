"""Undo logging and restoration for TempSweep.

The `UndoLogger` class records every destructive action performed by
TempSweep—deletions and quarantines—in a JSON log.  Each log entry
contains the timestamp of the action, the original file path, the type of
action, and the new path (for quarantines).  The log allows the user
to review what happened during a run and undo actions if necessary.
"""

from __future__ import annotations

import json
import datetime
import pathlib
import shutil
from dataclasses import dataclass
from typing import Optional, List, Dict


@dataclass
class LogEntry:
    timestamp: str
    original_path: str
    action: str
    new_path: Optional[str] = None


class UndoLogger:
    """Manage undo logs for TempSweep actions."""

    def __init__(self, log_file: pathlib.Path):
        self.log_file = log_file
        # Ensure directory exists
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        # Initialise file if missing
        if not self.log_file.exists():
            with self.log_file.open('w', encoding='utf-8') as f:
                json.dump([], f)

    def _load_entries(self) -> List[Dict[str, object]]:
        try:
            with self.log_file.open('r', encoding='utf-8') as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
        except (OSError, json.JSONDecodeError):
            pass
        return []

    def _save_entries(self, entries: List[Dict[str, object]]) -> None:
        try:
            with self.log_file.open('w', encoding='utf-8') as f:
                json.dump(entries, f, indent=2)
        except OSError:
            pass

    def record(self, original_path: pathlib.Path, action: str, new_path: Optional[pathlib.Path]) -> None:
        """Append a new entry to the undo log."""
        entry = {
            'timestamp': datetime.datetime.now().isoformat(timespec='seconds'),
            'original_path': str(original_path),
            'action': action,
            'new_path': str(new_path) if new_path is not None else None
        }
        entries = self._load_entries()
        entries.append(entry)
        self._save_entries(entries)

    def list_actions(self) -> List[LogEntry]:
        """Return all logged actions as `LogEntry` dataclass instances."""
        entries = self._load_entries()
        result: List[LogEntry] = []
        for d in entries:
            try:
                result.append(LogEntry(
                    timestamp=str(d.get('timestamp', '')),
                    original_path=str(d.get('original_path', '')),
                    action=str(d.get('action', '')),
                    new_path=d.get('new_path')
                ))
            except Exception:
                continue
        return result

    def undo(self, count: int = 1) -> None:
        """Undo the last `count` actions recorded in the log.

        For deletions there is unfortunately no way to restore the file once
        removed.  Quarantined files, however, can be moved back to their
        original location.
        """
        entries = self._load_entries()
        if not entries:
            return
        to_undo = entries[-count:]
        kept = entries[:-count]
        for entry in reversed(to_undo):
            action = entry.get('action')
            orig = pathlib.Path(entry.get('original_path'))
            new_path_str = entry.get('new_path')
            if action == 'quarantine' and new_path_str:
                qpath = pathlib.Path(new_path_str)
                try:
                    if qpath.exists():
                        # Ensure original directory exists
                        orig.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(qpath), str(orig))
                except Exception:
                    # Ignore errors; file may have been moved/deleted manually
                    pass
            # For deletes we cannot restore
        # Remove undone entries
        self._save_entries(kept)
