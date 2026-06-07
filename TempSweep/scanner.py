"""File system scanner for TempSweep.

This module defines a `FileScanner` class that walks one or more directories
recursively, collecting basic metadata about every file it encounters.  The
metadata is represented as a lightweight dataclass to make it easier to feed
into the scoring engine.

The scanner also queries running processes via `psutil` to build a set of
paths currently in use.  Files that are open by a running process are
considered sensitive and may be excluded from destructive actions later on.
"""

from __future__ import annotations

import os
import pathlib
import datetime
import stat
from dataclasses import dataclass, field
from typing import Iterable, List, Set

import psutil  # type: ignore


@dataclass
class FileMetadata:
    """Simple representation of a file used for scoring and actions.

    Attributes:
        path: The full absolute path to the file.
        extension: The file extension in lower case (without the leading dot).
        size: The file size in bytes.
        mtime: Last modification time as a datetime.
        atime: Last access time as a datetime.
        open_by_process: Whether the file is currently open by any process.
    """

    path: pathlib.Path
    extension: str
    size: int
    mtime: datetime.datetime
    atime: datetime.datetime
    open_by_process: bool = field(default=False)

    def age_days(self) -> float:
        """Return the age of the file in days since last modification."""
        delta = datetime.datetime.now() - self.mtime
        return delta.total_seconds() / 86400

    def last_access_days(self) -> float:
        """Return the age of the file in days since last access."""
        delta = datetime.datetime.now() - self.atime
        return delta.total_seconds() / 86400


class FileScanner:
    """Recursively walk directories and collect file metadata.

    The scanner can be configured with multiple root directories.  Hidden
    directories and system mountpoints can be skipped by the caller before
    instantiation if desired.  During scanning, the scanner will build a set
    of all files currently open by any running process.  This information is
    stored on each `FileMetadata` instance so that later components can
    privilege those files.
    """

    def __init__(self, paths: Iterable[str | os.PathLike[str]]):
        self.paths = [pathlib.Path(p).expanduser().resolve() for p in paths]

    def _get_open_files(self) -> Set[pathlib.Path]:
        """Return a set of paths currently open by running processes.

        Uses `psutil.process_iter` to iterate through all processes and
        collects all file names from their open files list.  On some
        platforms or for processes owned by other users this may raise
        exceptions; those are swallowed and ignored.
        """
        open_files: Set[pathlib.Path] = set()
        for proc in psutil.process_iter(['open_files']):
            try:
                flist = proc.info.get('open_files') or []
                for f in flist:
                    try:
                        open_files.add(pathlib.Path(f.path).resolve())
                    except Exception:
                        continue
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return open_files

    def scan(self) -> List[FileMetadata]:
        """Walk all configured directories and return a list of file metadata.

        Any errors reading file metadata (e.g. permission errors) are silently
        ignored.  Directories and special files (FIFOs, devices) are skipped.
        """
        open_files = self._get_open_files()
        results: List[FileMetadata] = []
        for root in self.paths:
            if not root.exists():
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                for fname in filenames:
                    fpath = pathlib.Path(dirpath) / fname
                    try:
                        st = fpath.stat()
                        # Skip directories or special files
                        if not stat.S_ISREG(st.st_mode):
                            continue
                        extension = fpath.suffix.lower()[1:] if fpath.suffix else ''
                        mtime = datetime.datetime.fromtimestamp(st.st_mtime)
                        atime = datetime.datetime.fromtimestamp(st.st_atime)
                        is_open = fpath.resolve() in open_files
                        meta = FileMetadata(
                            path=fpath.resolve(),
                            extension=extension,
                            size=st.st_size,
                            mtime=mtime,
                            atime=atime,
                            open_by_process=is_open,
                        )
                        results.append(meta)
                    except (FileNotFoundError, PermissionError, OSError):
                        continue
        return results
