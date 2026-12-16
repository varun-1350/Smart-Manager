# Changelog

All notable changes to the **Smart Manager** project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

## [1.0.0-beta.1] - 2026-12-16

- Prepare a clean source snapshot, versioned Windows packages, license notices and optional timestamped signing. Public builds require signing and tests.
- Update the development dependency semver to 6.3.2.

### ZIP archives, file properties and directory sizes

- Compress one file or folder into a ZIP and extract ZIPs locally. Both actions require approval, check the source again before execution, refuse overwrites and support undo of unchanged outputs.
- Validate archive paths, types, expanded sizes and contents before extraction. Preserve empty directories. Reject links, protected locations and sensitive or blocked filenames.
- Recognize properties, metadata, attributes and other requests for type, exact byte count, created and modified dates and location.
- Show files alongside folders with recursive folder sizes. Mark incomplete totals as unavailable when permissions, links, protected paths or scan limits prevent a full count.
- Add desktop examples and ZIP previews. The [command guide](docs/COMMANDS.md) lists supported synonyms and limits.

### English synonyms and examples

- Recognize 51 alternative phrases across 11 actions, including polite requests and commands joined by “then”. The same local model, permissions and approval checks apply.
- Distinguish folder creation from text edits when using “add”. Preserve quoted text and recognize negated synonyms.
- Add four clickable desktop examples and extend the duplicate keeper prompt to recycling synonyms.
- Verify all 51 phrases against their standard command in isolated workspaces. See the [command guide](docs/COMMANDS.md).

### Folder copies, conditions and duplicate cleanup

- Copy complete folders, including empty directories, with a per-item preview, approval and undo. The 200-item limit includes directories. Links, blocked file types and existing destinations stop the copy.
- Combine file size, emptiness, modification age, name and extension tests using parentheses, `not`, `and` and `or` after `if` or `where`. Incomplete expressions prompt for clarification.
- Choose the oldest, newest or alphabetically first path in the desktop composer, or name a specific file to keep. Recycling still requires approval.

### English commands and sandbox verification
- Removed the non-English command shortcuts. Expanded English phrasing, read-command typo handling and clarification for incomplete edits. Typing `undo that` opens the desktop undo review.
- Added approved file copies with checksums, collision protection and undo for unchanged copies. Clipboard requests remain separate.
- Duplicate cleanup now previews identical files, keeps one per group and rechecks both copies before recycling. The oldest modified file is kept by default. Request `keeping the newest` to change that choice.
- Added size conditions on named files, combined bounds, exact sizes and multiple filename exclusions. Added a [1,000-command sandbox test and results](docs/SANDBOX-1000.md).

### NLP and file selection
- Retrained the local classifier and added help detection, multiword folder names, short search phrases, and follow-ups on complete results. The [retest report](docs/NLP-RETEST.md) records all 100 commands.
- Added exact extension matching, exclusions, size bounds, rolling hours, bounded local text search and read-only duplicate detection.
- Approval cards show selection details. Unsupported restrictions and unmatched exclusions can stop changes. Added 62 regression tests, including changed files between preview and approval.

### Added
- Search deeper retries missing or uncertain folder lookups within the allowed locations. Click a result's file or folder icon to select it in Windows File Explorer.
- Added `Run Smart Manager.bat` for the December 16 portable Windows build and a [shipped-model NLP check](docs/NLP-CHECK-2026-12-16.md) covering intent accuracy and file selection risks.
- The default pytest run includes the audit regression suite, with shipped-model and concurrent cancellation checks. Windows builds can produce a standalone executable with the `-Portable` switch.
- A pinned Windows dependency file and a preview-only-by-default virtual environment cleanup script support clean builds without altering local environments.
- **Name-Clash Resolution**: Interactive `ClashPanel` (`frontend/src/clash.jsx`) and backend `resolve_clash` flow supporting `keep_both` (auto-numbering via `naming.py`), `replace` (moves existing target to Recycle Bin, restricted to visible items), `skip` (per-file or all, returning a `rejected` turn when all operations are skipped), and `cancel`, with per-file mode overrides.
- **Persistent Undo Stack**: Multi-step undo (`backend/execution/undostack.py`) rebuilt from safety journals for the last 10 changes within 30 days, with retryable failed steps and "Forget this change" dismissal.
- **Storage Maintenance**: Storage usage breakdown and confirmed cleanup (`backend/maintenance.py`, `frontend/src/storage.jsx`) with automatic 90-day tidying that preserves journals and backups still needed for undo or crash recovery.
- **Smart Folder Resolution & Memory**: Say folder names like `"Archive"` instead of full paths; bounded search across workspace, allowed folders, and drives, with `FolderPicker` (`frontend/src/picker.jsx`) for ambiguous matches or typos and remembered choices in Settings.
- **Questions, Ranking & Text Reading**: File counts, sizes, modification dates, top-N sorting/ranking, multi-step result refinement (`refine_results`), and safe read-only text file previews (`read_text_file`) with binary/secret-file guards.
- **Short-Term Conversation Memory**: Pronoun and recent-file resolution (`"it"`, `"that file"`, `"the file I just created"`) and folder-qualified filenames (`"Hello.txt in Archive"`).
- **Feedback & UI Polish**: Collapsible `Sidebar`, `MessageActions`, `icons.jsx`, human-friendly `format.js`, and user feedback capture (`backend/storage/feedback.py`, `frontend/src/feedback.jsx`).
- **Packaged Windows App**: PyInstaller folder build (`scripts/build.ps1`), self-check (`backend/selfcheck.py`), zip + SHA-256 checksum, `%LOCALAPPDATA%\SmartManager` data directory, single-instance lock, and startup logging.
- **Robustness & Expansion Tests**: Comprehensive tests for name clashes (`test_clash.py`), edit previews (`test_edit_preview.py`), bulk operations (`test_bulk.py`), maintenance (`test_maintenance.py`), undo stack (`test_undo_stack.py`), and sentence fuzzing (`test_robustness.py`).

### Changed
- Updated Vite, Vitest and their dependencies to address npm audit findings. React and React DOM are now explicit dependencies. Frontend tests require Node.js 20.x, 22.x or 24 and later.
- **Text Edit Preflight Validation**: Text edits are validated during preview (UTF-8, binary/oversized checks, mixed line endings, missing target text, read-only status) and show replacement counts before approval.
- **Database Schema v2**: Added folder memory and workspace preference storage with automatic migration.
- **Rename Safety**: Rename preserves extensions unless specified, never overwrites, and never moves across folders.
- **Trailing Prepositions**: Trailing `"in"` or `"to"` in requests is ignored gracefully.

### Fixed
- Undo and recovery confirmations now identify the reviewed change and revision. Source identity checks block actions on replacement files, and interrupted undo records preserve uncertain outcomes for manual review.
- Storage cleanup requires a fresh matching plan and retains possible backups when journals are unreadable. Failed preference reads suppress optional recording and cleanup.
- New safety records omit literal edit text. Desktop startup logs the allowed folder count. Existing journals and original-content backups are unchanged.
- Stop now follows the active command through planning, scanning and execution. Search reports incomplete access. Pure reads skip duplicate preparation and journal writes.
- The native window starts while dependencies load. The backend drains on close. Journal lookups reuse bounded cached records and no longer drop recent changes after 200 reads.
- New chat clears session context and draft recall. Approval responses can be reconciled after a connection failure. Progress polling, scrolling, keyboard focus, button contrast and reduced motion were updated.
- Model and training writes use staged files with validation. Speech requests are explicitly unsupported. Removed the duplicate text reader and excluded test modules from broad packaging imports.
- Startup cleanup now keeps journals and backups needed by recent undo entries, including older backups reused by a new edit.
- Undo checks the backup against the original file hash and rechecks the edited file before replacing it. Recovery reports unreadable backups and malformed journal records without hiding unrelated runs.
- Date searches for February 29 without a year now use the most recent leap day.
- Browsing command history with the arrow keys now restores an unfinished draft. Failed rejection requests leave the approval or folder choice available for retry.
- Windows builds now install frontend dependencies before testing. The default Python suite includes the ZIP tests, which now locate the packaging script correctly.
- Fixed parsing of `"Write hii in Hello.txt"`, `"Hello.txt in Archive"`, `"Archive/Hello.txt"`, and rename-in-folder requests.
- Fixed `resolve_clash` consuming pending clash questions on malformed `per_item` inputs and asking for approval when all clashing files were skipped.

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
