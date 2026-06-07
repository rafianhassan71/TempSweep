"""Safety scoring engine for TempSweep.

The scoring engine assigns each file a 0–100 score representing how
confident the agent is that the file can be safely deleted.  A higher score
means a higher likelihood of being junk.  Scores are computed by summing
heuristics; negative values lower the score.  After summing, the score is
clamped to the range [0, 100].

The engine also supports a simple learning mechanism: when a user restores a
file from quarantine, the extension of that file is stored in a feedback
database.  On subsequent runs the engine will reduce the score for that
extension, making it less likely that similar files are flagged as junk.
"""

from __future__ import annotations

import json
import pathlib
from typing import Dict, List, Iterable

from .scanner import FileMetadata


class SafetyScorer:
    """Compute and manage safety scores for files.

    Parameters
    ----------
    feedback_path: pathlib.Path
        Path to a JSON file storing extension feedback.  The file maps
        extensions (without a dot) to a numeric penalty that will be
        subtracted from the base score.  If the file does not exist, an
        empty dictionary is used.
    """

    # Age threshold (days) above which we consider a file stale
    STALE_DAYS = 30
    # Access threshold (days) below which we consider a file recently used
    RECENT_ACCESS_DAYS = 1
    # Size threshold (bytes) above which we consider a file large
    LARGE_SIZE_BYTES = 100 * 1024 * 1024  # 100 MB
    # Known junk extensions
    JUNK_EXTENSIONS = {
        'tmp', 'temp', 'cache', 'old', 'bak', 'dmp', 'log', 'swp', 'ds_store',
        'thumbs', 'partial', 'crdownload', 'download', 'aria2', 'pyc', 'class'
    }
    # Critical extensions we should never touch
    CRITICAL_EXTENSIONS = {
        'dll', 'sys', 'exe', 'so', 'dylib', 'ko', 'kernel', 'drv'
    }
    # Paths that should never be touched (case‑insensitive match)
    CRITICAL_PATH_KEYWORDS = [
        'program files', 'windows', 'system32', 'syswow64', '/usr', '/bin', '/sbin', '/lib'
    ]

    def __init__(self, feedback_path: pathlib.Path):
        self.feedback_path = feedback_path
        self.extension_penalties: Dict[str, float] = {}
        self._load_feedback()

    def _load_feedback(self) -> None:
        """Load extension penalties from the feedback file if present."""
        try:
            if self.feedback_path.exists():
                with self.feedback_path.open('r', encoding='utf-8') as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        # ensure keys are lowercase
                        self.extension_penalties = {k.lower(): float(v) for k, v in data.items()}
        except (OSError, json.JSONDecodeError):
            self.extension_penalties = {}

    def save_feedback(self) -> None:
        """Persist the current extension penalties back to the feedback file."""
        try:
            self.feedback_path.parent.mkdir(parents=True, exist_ok=True)
            with self.feedback_path.open('w', encoding='utf-8') as f:
                json.dump(self.extension_penalties, f, indent=2)
        except OSError:
            # ignore save errors
            pass

    def record_restore(self, extension: str) -> None:
        """Decrease the penalty for a given extension when a user restores a file.

        This method should be called from the quarantine review logic.  Each
        restore reduces the penalty by a fixed step (default 20 points).  A
        lower penalty means the file will receive a lower overall score in
        subsequent runs, making it less likely to be deleted.
        """
        ext = extension.lower()
        # Decrease the penalty by 20 points, saturating at a minimum of -60
        current = self.extension_penalties.get(ext, 0.0)
        new_val = current - 20.0
        if new_val < -60:
            new_val = -60.0
        self.extension_penalties[ext] = new_val
        self.save_feedback()

    def score_file(self, meta: FileMetadata) -> int:
        """Compute a safety score for a single file.

        The scoring rules are intentionally conservative: they favour preserving
        potentially important files and penalise only when there are strong
        signals that a file is junk.
        """
        score: float = 0.0

        # Never touch critical extensions or open files
        if meta.open_by_process or meta.extension in self.CRITICAL_EXTENSIONS:
            return 0

        # Check for critical directories
        p_str = str(meta.path).lower()
        if any(key in p_str for key in self.CRITICAL_PATH_KEYWORDS):
            return 0

        # Age heuristics
        if meta.age_days() > self.STALE_DAYS:
            score += 40

        # Junk extension
        if meta.extension in self.JUNK_EXTENSIONS:
            score += 30

        # Large file
        if meta.size > self.LARGE_SIZE_BYTES:
            score += 20

        # Recently accessed?  Penalise heavily
        if meta.last_access_days() < self.RECENT_ACCESS_DAYS:
            score -= 50

        # Apply feedback penalty if any
        if meta.extension in self.extension_penalties:
            score += self.extension_penalties[meta.extension]

        # Clamp into [0, 100]
        if score < 0:
            score = 0
        elif score > 100:
            score = 100
        return int(score)

    def score_files(self, metas: Iterable[FileMetadata]) -> List[int]:
        """Compute scores for an iterable of file metadata objects."""
        return [self.score_file(m) for m in metas]
