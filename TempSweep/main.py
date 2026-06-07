"""Command‑line entry point for TempSweep.

This script ties together the scanner, scorer, action engine and undo logger
to perform a cleaning pass over specified directories.  It can run in
destructive mode or dry‑run mode, and it can also review and restore files
from the quarantine.

Usage:

    python3 main.py --paths ~/Downloads /tmp  # run on specific directories
    python3 main.py --dry-run                # simulate without deleting
    python3 main.py --review                 # review quarantined files

For details on the scoring thresholds and learning mechanism, see the
respective modules.
"""

from __future__ import annotations

import argparse
import pathlib
import sys
from typing import List

from rich.console import Console
from rich.table import Table
from rich import box

from .scanner import FileScanner
from .scorer import SafetyScorer
from .actions import FileActions
from .undo import UndoLogger
import shutil
import json


DEFAULT_SCAN_DIRS = [
    '~/Downloads',
    '/tmp'
]


def run_scan(paths: List[str], dry_run: bool, verbose: bool) -> None:
    console = Console()
    # Resolve base directory (project root) where quarantine and logs live
    project_dir = pathlib.Path(__file__).parent
    quarantine_dir = project_dir / 'quarantine'
    log_dir = project_dir / 'logs'
    log_dir.mkdir(exist_ok=True)
    feedback_path = log_dir / 'feedback.json'
    undo_path = log_dir / 'undo_log.json'
    # Instantiate components
    scanner = FileScanner(paths)
    scorer = SafetyScorer(feedback_path)
    undo_logger = UndoLogger(undo_path)
    actions = FileActions(quarantine_dir, undo_logger, dry_run=dry_run)

    metas = scanner.scan()
    if not metas:
        console.print("[bold yellow]No files found to scan.[/bold yellow]")
        return

    if verbose:
        table = Table(title="Scan Results", box=box.MINIMAL_DOUBLE_HEAD)
        table.add_column("File")
        table.add_column("Score", justify="right")
        table.add_column("Action")
        table.add_column("Size")
    # Process files
    for meta in metas:
        score = scorer.score_file(meta)
        action = actions.perform_action(meta, score)
        if verbose:
            size_str = f"{meta.size/1024/1024:.2f} MB"
            table.add_row(str(meta.path), str(score), action, size_str)
    # Display verbose table if requested
    if verbose:
        console.print(table)

    # Print summary/dashboad
    stats = actions.stats
    dashboard = Table(title="TempSweep Summary", box=box.ROUNDED)
    dashboard.add_column("Metric")
    dashboard.add_column("Value", justify="right")
    dashboard.add_row("Files scanned", str(len(metas)))
    dashboard.add_row("Files deleted", str(stats.deleted))
    dashboard.add_row("Files quarantined", str(stats.quarantined))
    dashboard.add_row("Files ignored", str(stats.ignored))
    dashboard.add_row("Space freed", f"{stats.bytes_freed/1024/1024:.2f} MB")
    dashboard.add_row("Dry run", "Yes" if dry_run else "No")
    console.print(dashboard)
    if not dry_run:
        console.print(f"Undo log: {undo_path}")


def review_quarantine(verbose: bool) -> None:
    console = Console()
    project_dir = pathlib.Path(__file__).parent
    quarantine_dir = project_dir / 'quarantine'
    log_dir = project_dir / 'logs'
    feedback_path = log_dir / 'feedback.json'
    undo_path = log_dir / 'undo_log.json'
    scorer = SafetyScorer(feedback_path)
    undo_logger = UndoLogger(undo_path)

    files = list(quarantine_dir.glob('*'))
    if not files:
        console.print("[bold green]No files in quarantine.[/bold green]")
        return
    table = Table(title="Quarantined Files", box=box.SQUARE)
    table.add_column("Index", justify="right")
    table.add_column("File")
    for idx, fpath in enumerate(files, start=1):
        table.add_row(str(idx), fpath.name)
    console.print(table)
    if not sys.stdin.isatty():
        # Non‑interactive environment: just list files and return
        return
    try:
        choice = console.input(
            "Enter indices of files to restore, separated by commas (or press Enter to cancel): "
        ).strip()
    except EOFError:
        return
    if not choice:
        return
    indices: List[int] = []
    for part in choice.split(','):
        part = part.strip()
        if part.isdigit():
            indices.append(int(part))
    restored_any = False
    for idx in indices:
        if 1 <= idx <= len(files):
            fpath = files[idx - 1]
            # Find corresponding entry in undo log
            entries = undo_logger.list_actions()
            target_entry = None
            for e in reversed(entries):
                if e.new_path and pathlib.Path(e.new_path) == fpath:
                    target_entry = e
                    break
            if target_entry is None:
                console.print(f"[yellow]No log entry found for {fpath} — cannot restore.[/yellow]")
                continue
            # Restore file
            try:
                orig = pathlib.Path(target_entry.original_path)
                orig.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(fpath), str(orig))
                # Update log: remove this entry
                all_entries = [entry.__dict__ for entry in undo_logger.list_actions()]
                # Remove the first matching log entry
                for i, entry in enumerate(all_entries):
                    if entry['original_path'] == target_entry.original_path and entry['new_path'] == str(fpath):
                        all_entries.pop(i)
                        break
                with undo_logger.log_file.open('w', encoding='utf-8') as f:
                    json.dump(all_entries, f, indent=2)
                # Record feedback to scorer
                scorer.record_restore(orig.suffix.lower().lstrip('.'))
                restored_any = True
                console.print(f"[green]Restored {fpath.name} to {orig}[/green]")
            except Exception as e:
                console.print(f"[red]Failed to restore {fpath}: {e}[/red]")
    if restored_any:
        console.print("[bold green]Feedback recorded.  Future runs will score similar files lower.[/bold green]")


def main(argv: List[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="TempSweep — The Self‑Driving Temp Folder Cleaner")
    parser.add_argument('--paths', nargs='*', default=None, help='Directories to scan (default: ~/Downloads and /tmp)')
    parser.add_argument('--dry-run', action='store_true', help='Simulate actions without deleting or moving files')
    parser.add_argument('--review', action='store_true', help='Review quarantined files and optionally restore them')
    parser.add_argument('--verbose', action='store_true', help='Display per‑file scores and actions')
    args = parser.parse_args(argv)

    if args.review:
        review_quarantine(args.verbose)
        return
    # Determine scan paths
    paths = args.paths if args.paths else DEFAULT_SCAN_DIRS
    run_scan(paths, args.dry_run, args.verbose)


if __name__ == '__main__':
    main()