# Changelog

All notable changes to the **Smart Manager** project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [0.8.2] - 2026-10-30

### Added
- **Chat Transcript Export**: Added utility (`frontend/src/transcript.js`) and tests (`frontend/src/transcript.test.jsx`) to export and copy formatted session transcripts directly from the UI.
- **Clipboard Utility**: Created cross-browser safe clipboard copy helper (`frontend/src/clipboard.js`) with fallback mechanisms.
- **Desktop Text Selection**: Enabled native text selection in the PyWebView window (`text_select=True`) for improved accessibility and ease of copying output paths and messages.
- **Frontend Transcript Actions**: Added a "Copy chat" button to the chat header for quick transcript auditing.

### Changed
- Refactored `App.jsx` to incorporate transcript state management, copy notification alerts, and improved keyboard history recall.
- Updated API tests (`backend/tests/test_api.py`) to validate additional edge cases and CORS/header invariants.

---

## [0.8.1] - 2026-10-30

### Added
- **Native Desktop Application**: Built desktop launcher (`backend/desktop.py`) using `pywebview` with Edge WebView2 rendering and embedded loopback FastAPI server.
- **Session Token Bridge**: Introduced `JsApi` class to bridge the ephemeral session token securely into the desktop UI without exposing sensitive credentials in URL query strings.
- **History & Settings Panels**: Built interactive slide-out panels (`frontend/src/panels.jsx`) for querying historical runs, clearing audit trails, and toggling history retention.
- **Live Progress & Cancellation**: Added progress polling card (`ProgressCard`) displaying active task statuses and an instant cancel trigger.
- **Crash Recovery & Undo Dialogs**: Implemented `RecoveryPanel` and `UndoDialog` components to display interrupted run alerts and confirm reverse actions.

### Fixed
- Fixed host header validation to reject non-loopback hosts, mitigating DNS rebinding attacks.
- Standardized error serialization across API routers.

---

## [0.8.0] - 2026-10-29

### Added
- **Enhanced NLP Pipeline**: Upgraded intent classifier to use TF-IDF n-gram vectorization with calibrated Logistic Regression (`backend/nlp/intent_classifier.py`).
- **Trigger Word Verification**: Added mandatory positive trigger keyword matching (`backend/nlp/intents.py`) before permitting any mutating actions (`MOVE`, `DELETE`, `RENAME`, `EDIT_TEXT_FILE`, `CREATE_FOLDER`, `CREATE_TEXT_FILE`).
- **Temporal Entity Extraction**: Added relative date extraction and ISO date calculation (`backend/planner/dates.py`) supporting queries like *"older than 30 days"* or *"created last month"*.
- **Comprehensive Benchmark Suite**: Added offline evaluation harness (`backend/nlp/training/evaluate.py`) achieving 93% accuracy with 0 false-positive mutating operations.

### Changed
- Expanded synthetic training data (`intents.json`) to 654 examples and disjoint evaluation data (`eval_set.json`) to 140 examples.
- Updated confidence scoring thresholds to conservatively request clarification when queries lack clear intent markers.

---

## [0.7.0] - 2026-10-29

### Added
- **Interactive Command Line Interface**: Introduced `backend/cli.py` featuring an interactive REPL, colored operation summaries, and real-folder confirmation prompts.
- **Sandbox Flag (`--sandbox`)**: Added CLI and server argument to enforce an isolated single-folder boundary for safe automated testing.
- **Interrupted Run Recovery in CLI**: On CLI launch, existing incomplete runs are detected from the transaction journal and surfaced for operator review.

---

## [0.6.0] - 2026-10-29

### Added
- **Crash Resilience & Journaling Subsystem**: Added append-only JSONL transaction logging (`backend/execution/file_journal.py`) in `data/journal/`.
- **Automated Pre-Mutation Backups**: Pre-modification file snapshots are automatically created in `data/backups/` before performing text editing operations.
- **Instant Rollback Engine**: Implemented `backend/execution/undo.py` to reverse movements, file edits, empty folder creations, and renames.
- **Interrupted Run Recovery Engine**: Implemented `backend/execution/recovery.py` to inspect broken runs from unexpected power loss or process kill events.

---

## [0.5.0] - 2026-10-28

### Added
- **Task Planning Subsystem**: Built `backend/planner/builder.py` to translate multi-clause NLP analysis results into structured `ExecutionPlan` task DAGs.
- **Contextual & Referential Resolution**: Added pronoun and ordinal resolution (`backend/planner/references.py`) to connect multi-step actions (e.g., finding files, selecting the largest, and moving the rest).
- **Cryptographic Approval Gate**: Implemented preflight verification (`backend/execution/prepare.py`) with HMAC SHA-256 digest validation to prevent race conditions during user approvals.
- **Plan Semantics Validator**: Added `backend/planner/validator.py` ensuring plans contain valid task dependencies and complete parameters.

---

## [0.4.0] - 2026-10-28

### Added
- **Filesystem Tools Layer**: Created safe filesystem adapters (`backend/tools/filesystem/`) for searching, listing, opening, creating folders/files, renaming, editing text, and copying file paths to clipboard.
- **Recycle Bin Deletion**: Integrated `send2trash` to guarantee all delete actions move files to the Windows Recycle Bin rather than permanently unlinking them.
- **Path Security Policy**: Introduced `PathPolicy` and `SecurityConfig` (`backend/security/`) enforcing root containment (`is_within`), drive whitelisting, and blocking access to critical system directories (`Windows`, `Program Files`, `System Volume Information`).
- **Blocked Extension Blacklist**: Hard-blocked opening, creating, or renaming files into executable and script extensions (`.exe`, `.bat`, `.cmd`, `.ps1`, `.vbs`, etc.).

---

## [0.2.0] - 2026-10-27

### Added
- Machine learning training scripts and dataset generator (`backend/nlp/training/generate_data.py`, `train.py`).
- Initial entity extractor (`backend/nlp/entity_extractor.py`) for file extensions, names, and paths.
- Negation detection module (`backend/nlp/negation.py`) and confidence evaluation.

---

## [0.1.0] - 2026-10-27

### Added
- Initial project scaffolding for local-first desktop assistant.
- Core schema definitions (`ExecutionPlan`, `Task`, `RiskLevel`, `PlanStatus`).
- Basic input validation layer and initial pytest configuration.

## [Unreleased]
### Added
- Short-term conversation memory: "it", "that file" and "the file I just created" mean the
  file the conversation last used. A remembered file is always shown for approval first.
- Files can be named with their folder: "Hello.txt in Archive", "Archive\Hello.txt".
- A bare file name can match files used recently in this conversation. Two matches are
  never guessed: you are asked which one.
- "List files" and "list folders" return only what was asked; "recently created/modified"
  sorts newest first.
- Text to write no longer needs quotes when the sentence clearly ends with a file.
- Typos in folder names suggest the closest real folder.
### Added
- Packaged Windows app (PyInstaller, folder build) with a build script, a self-check that runs
  against the packaged exe, a zip and a SHA-256 checksum.
- The app's data now lives in %LOCALAPPDATA%\SmartManager when packaged (unchanged in
  development). The install and data folders are always protected from requests.
- One running copy at a time, a log file, and clear messages when the app can't start.
### Changed
- Rename keeps the extension unless you give one, never overwrites, and never moves.
- A trailing "in" or "to" in a request is ignored.
### Fixed
- "Write hii in Hello.txt", "Hello.txt in Archive", "Archive/Hello.txt" and rename-in-folder
  requests were refused or misread.

### Added
- Questions about files: "how many files are in Archive", "what is the size of a.pdf",
  "when was it last modified", "what is the total size of Downloads", sizes in KB/MB/GB.
- Ranking and sorting: "the five largest files in Downloads", "sort them by date",
  "list all files with dates", "list recently created files" (files only, newest first).
- Multi-step answers: "list files in Archive and list the largest", "... and count them".
  Later steps work on the earlier step's results, with no new disk access and no approval.
- Reading text files: "give me the contents of Hello.txt". Large files show the start only.
  Binary files, non-text types and files that look like they hold passwords or keys are refused.
  Contents are shown in the window and never saved to history or the journal.

### Added
- Smart folder names: say "Archive" instead of a full path. The workspace is searched first,
  then your allowed folders, then whole drives. The search is bounded (depth, 20,000
  listings, 3 seconds) and never follows links or enters protected folders.
- One match is used automatically. Several matches open a right-hand panel with each
  folder's full path, parent, size and date, and you choose. Typos and abbreviations are
  offered in the same panel and never chosen for you.
- The folder you pick is remembered for that name and re-checked every time. A deleted or
  no-longer-allowed folder is forgotten. Remembering can be turned off in Settings.
- Settings: choose a workspace folder, forget remembered folders.
- Approval cards show how each folder name was resolved.
### Changed
- Database schema 2 (adds folder memory and the workspace). Upgrades automatically.