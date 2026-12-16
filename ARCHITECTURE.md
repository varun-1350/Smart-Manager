# Smart Manager - Architecture Specification

This document details the architectural design, component interactions, security model, and execution lifecycle of **Smart Manager**, a local-first autonomous desktop file management system for Windows.

---

## 1. High-Level Architectural Overview

Smart Manager follows a unidirectional, defensive pipeline where natural language user instructions are sequentially sanitized, parsed, planned, security-audited, approved by the human operator, executed with transactional file journaling, and rendered in the user interface.

```mermaid
flowchart TD
    User([User Request]) --> InputVal["1. Input Validation\n(length, null bytes, characters)"]
    InputVal --> NLP["2. NLP Analysis Pipeline\n(intent classification, entity extraction, triggers, negation)"]
    NLP --> Planner["3. Task Planner & Resolver\n(DAG generation, reference resolution, dates)"]
    Planner --> Security["4. Preflight Security & Policy\n(path containment, blocked extensions, risk calculation)"]
    
    Security --> CheckRisk{Requires\nApproval?}
    
    CheckRisk -- Yes --> ApprovalGate["5. Human Approval Gate\n(HMAC digest preview in UI/CLI)"]
    CheckRisk -- No --> ExecEngine
    
    ApprovalGate -- Approved --> ExecEngine["6. Execution Engine\n(atomic step execution, pre-mutation backups)"]
    ApprovalGate -- Rejected --> RejectAudit["Record Rejection in History"]
    
    ExecEngine <--> Journal[("7. JSONL Safety Journal\n(operation logs & recovery metadata)")]
    ExecEngine --> UndoEngine["8. Undo & Crash Recovery Subsystem"]
    ExecEngine --> Storage[("9. Local SQLite Storage\n(history, audit trail, user settings)")]
    
    ExecEngine --> UIResponse([User Interface / CLI Output])
```

---

## 2. Pipeline Subsystems Breakdown

### 2.1 Input Validation (`backend/input_validation/`, `backend/services/assistant.py`)
- **Primary Modules**: `validator.py`, `assistant.py`
- **Responsibilities**:
  - Enforces character bounds (`MAX_INPUT_CHARS = 4000`).
  - Guards against null byte injections (`\x00`) and unprintable control characters.
  - Sanitizes user input before passing it downstream to linguistic and planning layers.

### 2.2 NLP & Machine Learning Engine (`backend/nlp/`)
- **Key Modules**:
  - `intent_classifier.py`: Scikit-learn TF-IDF n-gram vectorizer paired with a Logistic Regression model trained on task commands.
  - `entity_extractor.py`: High-precision regular expression and rule-based extraction for target file names, folder paths, file extensions, numbers, and text payloads.
  - `pipeline.py`: Orchestrates clause splitting (supporting multi-action compound sentences like *"find PDFs in Downloads and move the largest to Archive"*).
  - `negation.py`: Intercepts negative syntactic constructions (*"do not"*, *"don't delete"*, *"never"*) to prevent prohibited actions from executing.
  - `intents.py`: Enforces positive trigger words (`has_trigger`) before any mutating intent (`MOVE`, `DELETE`, `RENAME`, `EDIT_TEXT_FILE`, `CREATE_FOLDER`, `CREATE_TEXT_FILE`) can be scheduled.
  - `confidence.py`: Calibrated thresholds distinguishing high-confidence executions from clarification requests (`clarify`) or unsupported queries (`UNSUPPORTED`).

### 2.3 Task Planner & Dependency Resolver (`backend/planner/`)
- **Key Modules**:
  - `builder.py`: Constructs an `ExecutionPlan` containing ordered `Task` objects.
  - `actions.py`: Maps NLP intents to concrete planner actions (`search_files`, `list_files`, `open_file`, `create_folder`, `create_text_file`, `move_file`, `rename_file`, `edit_text_file`, `move_to_recycle_bin`, `copy_path_to_clipboard`).
  - `references.py`: Resolves pronouns and contextual qualifiers (*"the largest"*, *"the newest"*, *"the rest"*, *"it"*, *"them"*) against preceding task results.
  - `dates.py`: Computes absolute ISO timestamps from natural relative date queries (*"older than 30 days"*, *"last month"*, *"2026-10-01"*).
  - `validator.py`: Verifies plan semantics, cyclical dependencies, and missing parameters.

### 2.4 Preflight Security, Folder Resolution & Policy Engine (`backend/security/`, `backend/resolution/`)
- **Key Modules**:
  - `config.py` & `SecurityConfig`: Loads configuration from `data/security.json` (or `%LOCALAPPDATA%\SmartManager\security.json` when packaged) or `--sandbox` arguments. Identifies allowed folder roots (`allowed_roots`), default scopes (`default_scope`), and whole-drive allowances (`allowed_drives`).
  - `paths.py` & `PathPolicy`: Validates every target path against containment rules (`is_within`). Rejects any path escaping allowed roots or pointing into system-reserved locations or the app's own install/data folders.
  - `resolution/` (`finder.py`, `matching.py`, `memory.py`, `resolver.py`): Resolves bare folder names (workspace first, then `allowed_roots`, then drives) with bounded traversal (depth, 20,000 listings, 3s timeout, no symlinks). Ambiguous matches or typos trigger a `choose_folder` turn; user choices are remembered in SQLite and re-validated on reuse.
  - `preflight.py` & `readtext.py`:
    - Blocks dangerous executable file extensions (`.exe`, `.bat`, `.cmd`, `.ps1`, `.vbs`, `.reg`, etc.) from being opened, created, or targeted for rename.
    - Restricts text editing to safe document types (`.txt`, `.md`, `.log`, `.csv`), validating UTF-8 encoding, binary/oversized status, mixed line endings, target text presence, and read-only attributes during preview.
    - Restricts `read_text_file` to non-binary, non-credential text files; contents are never persisted to history or journals.
    - Calculates the composite risk level (`LOW`, `MEDIUM`, `HIGH`, `DESTRUCTIVE`).

### 2.5 Execution Engine, Name-Clash Resolution & File Journal (`backend/execution/`)
- **Key Modules**:
  - `engine.py`: Sequentially executes planned tasks using tool adapters (`backend/tools/filesystem/`).
  - `prepare.py`: Produces a `Prepared` plan preview containing atomic `Operation` descriptors, an HMAC SHA-256 digest (`Prepared.digest`), and destination name-clash detection (`NameClash`).
  - `Assistant.resolve_clash`: Handles `name_clash` turns with global or per-file choices across `keep_both` (auto-numbered via `naming.py`), `replace` (moves existing target to Recycle Bin, blocked for hidden clashes beyond `MAX_CLASHES_SHOWN`), `skip` (omits clashing operations; returns a `rejected` turn if all operations are skipped), and `cancel`. Validates inputs before consuming the pending clash turn.
  - `approval.py`: Validates that the user approved the exact plan presented, comparing cryptographic digests to guard against race conditions or mid-flight tampering.
  - `file_journal.py`: Writes append-only transaction records to `data/journal/<timestamp>-<run_id>.jsonl`. Tracks start, progress, outcome, and undo metadata.
  - `report.py`: Produces structured execution summaries (`ExecutionReport`) with status, execution duration, items changed, and non-fatal warnings.

### 2.6 Undo, Crash Recovery & Storage Maintenance (`backend/execution/undo.py`, `undostack.py`, `recovery.py`, `backend/maintenance.py`)
- **Persistent Undo Stack (`undostack.py`)**:
  - Rebuilt from safety journals on startup (up to the last 10 changes within 30 days, newest first).
  - Reverses file movements, text file edits (via `data/backups/` snapshots), empty folder creations, and renames.
  - Failed undo steps (e.g., locked files) remain on the stack for retry; unrecoverable entries can be dismissed via "Forget this change".
- **Crash Recovery (`recovery.py`)**:
  - On application startup, `find_interrupted` scans `data/journal/` for incomplete sessions (e.g. from power cuts or sudden process termination).
  - Categorizes task states into known finished, known failed, and undetermined states, offering one-click recovery or rollback via UI and CLI.
- **Storage Maintenance (`maintenance.py`)**:
  - Reports disk usage across journals, backups, and SQLite history, and supports confirmed or automatic 90-day cleanup while protecting journals/backups referenced by interrupted runs or active undo entries.

### 2.7 Storage & Audit Subsystem (`backend/storage/`)
- **Key Modules**:
  - `db.py`: SQLite connection manager (Schema v2 with folder memory and workspace support) using thread-local connections and auto-quarantine upon corruption detection.
  - `history.py`: Stores requests, execution statuses, plans, journals, and change flags. Provides pagination (`before_id`, `limit`) and audit clearing.
  - `feedback.py`: Persists optional user feedback on assistant turns for offline NLP evaluation/training.
  - `settings.py`: Stores user preferences (such as `history_enabled`, workspace folder, folder memory toggle, and auto-cleanup toggle).
- **Resilience Principle**: A storage failure never aborts filesystem execution; storage errors degrade gracefully into non-blocking warnings.

---

## 3. Host Application & Presentation Layers

### 3.1 Desktop Shell (`backend/desktop.py`)
- Initializes an embedded local web server (`uvicorn` on loopback `127.0.0.1` with a dynamic random port).
- Creates an ephemeral 32-byte URL-safe session token.
- Spawns a native Windows desktop window using `pywebview` with Microsoft Edge WebView2 rendering.
- Injects a minimal JavaScript bridge (`JsApi.get_token`) to supply the session token exclusively to the loaded window.

### 3.2 REST API Server (`backend/api/app.py`, `backend/serve.py`)
- FastAPI ASGI application configured with:
  - `TrustedHostMiddleware` (blocks non-loopback Host headers to protect against DNS rebinding).
  - Security headers (strict CSP, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`).
  - Token-authenticated endpoints via `X-Session-Token` header.
  - Concurrency gate (`threading.Lock`): Mutating operations run exclusively; cancel requests and progress polling are non-blocking.

### 3.3 Frontend Application (`frontend/src/`)
- Built with React 18 and Vite.
- Modular component layout:
  - `App.jsx`: State orchestrator, token negotiation, command input, keyboard history recall (Up/Down arrow navigation).
  - `components.jsx`: `ApprovalCard`, `ProgressCard`, `ResultView`, `UndoDialog`, `RecoveryPanel`.
  - `clash.jsx`: `ClashPanel` right-hand drawer for resolving destination filename collisions (`keep_both`, `replace`, `skip`, `cancel`, per-file overrides).
  - `picker.jsx`: `FolderPicker` right-hand drawer for disambiguating smart folder matches and typos.
  - `panels.jsx` & `storage.jsx`: Slide-out `HistoryPanel` (search, pagination, audit clear) and `SettingsPanel` (workspace, folder memory, storage maintenance).
  - `sidebar.jsx`, `actions.jsx`, `feedback.jsx`, `icons.jsx`, `format.js`: Collapsible navigation sidebar, per-message actions, feedback controls, inline SVG icons, and human-friendly formatting.
  - `transcript.js`: Formatted chat transcript generation for session exporting and auditing.
  - `clipboard.js`: Safe clipboard copy integration.

---

## 4. Threat Model & Security Mitigations

| Threat Vector | Mitigation Strategy |
|---|---|
| **Arbitrary Code Execution** | Strict blacklist of executable and script extensions (`.exe`, `.bat`, `.ps1`, `.vbs`, etc.). Smart Manager never opens or creates executable files. |
| **Path Traversal Attacks** | Strict canonical path resolution (`Path.resolve()`) and containment checks (`is_within(target, allowed_root)`). Relative references (`..`) cannot escape allowed roots. |
| **System File Destruction** | System folders (`C:\Windows`, `Program Files`, `System Volume Information`, etc.) are hardcoded as protected and cannot be configured as allowed roots. |
| **Permanent Accidental Deletion** | All delete operations route to Windows Recycle Bin via `send2trash`. Raw un-journaled unlinks are forbidden. |
| **DNS Rebinding & Local API Hijacking** | `TrustedHostMiddleware` rejects any HTTP request without `Host: 127.0.0.1` or `Host: localhost`. In addition, every API request requires a cryptographically random session token. |
| **Approval Bypass / Race Condition** | Approval relies on an HMAC SHA-256 digest of the planned tasks. If the underlying plan or files change between preview and approval, the digest check fails. |
| **Database Corruption** | SQLite files that suffer bitrot or improper shutdown are detected via SQLite integrity checks, quarantined safely, and cleanly re-initialized. |
