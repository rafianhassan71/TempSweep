TempSweep — The Self‑Driving Temp Folder Cleaner
=================================================

TempSweep is a Python project that demonstrates how an autonomous agent can clean up
temporary folders on a computer without endangering important or system files.  The
agent follows a simple **Sense → Think → Act → Learn** loop:

* **Sense**: Recursively scan specified directories and gather metadata about every file
  (path, extension, size, last modified/accessed times).
* **Think**: Score each file on a 0–100 “safety” scale using heuristics such as age,
  extension, and size.  Higher scores imply a higher likelihood that the file is junk.
* **Act**: Based on the score, either delete the file, move it to a quarantine folder
  for later review, or ignore it completely.  All actions are logged so they can be
  undone.
* **Learn**: When the user restores a quarantined file, TempSweep reduces the score for
  similar files in future runs.  This feedback is persisted in a small JSON file and
  influences the scoring engine.

Project Structure
-----------------

```
TempSweep/
 ├── main.py         # Command‑line entry point and dashboard
 ├── scanner.py      # Walk directories and collect file metadata
 ├── scorer.py       # Compute safety scores using simple heuristics
 ├── actions.py      # Decide and perform delete/quarantine/ignore
 ├── undo.py         # Log actions and restore files from quarantine
 ├── quarantine/     # Holds quarantined files safely
 ├── logs/           # Stores undo logs and feedback data
 └── README.md       # This documentation
```

Installation
------------

TempSweep is written for Python 3.10+.  Clone or copy the repository into your
workspace and install the required dependencies:

```sh
python3 -m pip install -r requirements.txt
```

Dependencies
------------

The project uses a few third‑party libraries:

* `psutil` – to detect running processes and open files (used for the whitelist)
* `rich` – to render colourful dashboards in the terminal
* `plyer` – optional, can be used to send desktop notifications (not required here)

These are all included in `requirements.txt`.  If you do not need certain features
(e.g. notifications), feel free to omit those packages.

Usage
-----

Run the main script with the directories you wish to clean:

```sh
python3 main.py --paths ~/Downloads /tmp --dry-run
```

The `--dry-run` flag prevents any destructive actions; TempSweep will simply
report what it *would* have done.  Omitting `--dry-run` will delete and
quarantine files according to the safety score thresholds.

After a run, you can review the quarantined files:

```sh
python3 main.py --review
```

For a full description of the available options, invoke

```sh
python3 main.py --help
```

Design Notes
------------

* **Safety**: The scoring engine is intentionally conservative.  Anything that looks
  like an active system file (e.g. open by a process, system directory, critical
  extension) receives a large negative score so it will be ignored.  Only files
  crossing certain age and size thresholds with known junk extensions will be
  deleted automatically.
* **Undo**: Every action (delete or move) is logged with a timestamp.  A separate
  script can replay these logs to undo actions, restoring files to their original
  locations when possible.
* **Learning**: When you restore a file from quarantine, TempSweep records the
  extension and reduces its score in subsequent runs.  Over time this feedback
  makes the agent less aggressive on file types you care about.

This README serves as a high‑level overview.  See the individual modules for
implementation details.