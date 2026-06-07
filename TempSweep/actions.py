"""Action module for TempSweep.

This module defines a `FileActions` class responsible for interpreting
safety scores and performing the corresponding actions: deleting files,
moving them to a quarantine folder, or ignoring them.  All operations are
logged through an associated `UndoLogger` so that they can be reversed.

When run in dry‑run mode, the class still computes what it *would* do but
never deletes or moves anything; the undo log is also not updated in this
case.  Statistics such as the number of files deleted, quarantined, and
total bytes freed are tracked and can be displayed in a dashboard.
"""

from __future__ import annotations

import shutil
import datetime
import pathlib
from dataclasses import dataclass
from typing import Tuple, Optional

from .scanner import FileMetadata
from .undo import UndoLogger


@dataclass
class ActionStats:
    """Aggregated statistics about the actions performed."""
    deleted: int = 0
    quarantined: int = 0
    ignored: int = 0
    bytes_freed: int = 0


class FileActions:
    """Decide and perform actions on files based on their score."""

    def __init__(self, quarantine_dir: pathlib.Path, undo_logger: UndoLogger, dry_run: bool = False):
        self.quarantine_dir = quarantine_dir
        self.undo_logger = undo_logger
        self.dry_run = dry_run
        self.stats = ActionStats()
        # Ensure quarantine directory exists when not a dry run
        if not dry_run:
            self.quarantine_dir.mkdir(parents=True, exist_ok=True)

    # Thresholds for deciding actions
    DELETE_THRESHOLD = 70
    QUARANTINE_THRESHOLD = 40

    def decide_action(self, score: int) -> str:
        """Return 'delete', 'quarantine' or 'ignore' based on the score."""
        if score >= self.DELETE_THRESHOLD:
            return 'delete'
        elif score >= self.QUARANTINE_THRESHOLD:
            return 'quarantine'
        else:
            return 'ignore'

    def _make_quarantine_path(self, original_path: pathlib.Path) -> pathlib.Path:
        """Construct a unique path inside the quarantine directory for a file."""
        # Use the original file name with a timestamp appended to avoid collisions
        timestamp = datetime.datetime.now().strftime('%Y%m%d%H%M%S%f')
        dest_name = f"{original_path.name}.{timestamp}"
        return self.quarantine_dir / dest_name

    def perform_action(self, meta: FileMetadata, score: int) -> str:
        """Execute the appropriate action for a file and update stats/logs.

        Returns the action taken ('delete', 'quarantine' or 'ignore').
        """
        action = self.decide_action(score)
        if action == 'delete':
            self.stats.deleted += 1
            self.stats.bytes_freed += meta.size
            if not self.dry_run:
                try:
                    # Record the original file for undo before deleting
                    self.undo_logger.record(meta.path, 'delete', None)
                    meta.path.unlink(missing_ok=True)
                except Exception:
                    # If deletion fails, treat as ignored
                    action = 'ignore'
                    self.stats.deleted -= 1
                    self.stats.bytes_freed -= meta.size
                    self.stats.ignored += 1
        elif action == 'quarantine':
            self.stats.quarantined += 1
            if not self.dry_run:
                try:
                    dest_path = self._make_quarantine_path(meta.path)
                    self.undo_logger.record(meta.path, 'quarantine', dest_path)
                    dest_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(meta.path), str(dest_path))
                except Exception:
                    # If move fails, treat as ignored
                    action = 'ignore'
                    self.stats.quarantined -= 1
                    self.stats.ignored += 1
        else:
            self.stats.ignored += 1
        return action
