# Smart Manager - Project Requirements Document (PRD / SRS)

**Project Name**: Smart Manager  
**Version**: 1.0.0  
**Target Environment**: Microsoft Windows 10 / 11 (64-bit)  
**Classification**: Local-First Autonomous Desktop File Management System  

---

## 1. Executive Summary

Smart Manager is an autonomous desktop file management assistant designed for Windows power users and professionals. It translates natural language instructions into validated, multi-step filesystem actions without ever connecting to external cloud services or sending user data to third-party language models.

### 1.1 Core Value Proposition
- **100% Privacy & Local Operation**: Zero cloud LLMs, zero telemetry, zero remote tracking. All NLP classification, entity extraction, planning, and execution run strictly on the local machine.
- **Fail-Safe Security Sandbox**: Operations are strictly constrained within configurable allowed folders or sandboxes; whole drives and system directories (`Windows`, `Program Files`, `System Volume Information`) are strictly blocked.
- **Human-in-the-Loop Safety Gate**: Mutating actions (moving, deleting, renaming, editing) require explicit user approval via cryptographic digest verification before changes are made.
- **Atomic Journaling & Instant Undo**: Every execution step is logged into an append-only JSONL transaction journal, enabling one-click undo and automated recovery from unexpected crashes.

---

## 2. Functional Requirements (FR)

### FR-1: Natural Language Processing & Input Validation
- **FR-1.1 Input Length & Character Validation**: Reject requests exceeding 4,000 characters or containing NULL bytes (`\x00`).
- **FR-1.2 Intent Classification**: Categorize user utterances into supported intents (`SEARCH`, `LIST`, `OPEN`, `CREATE_FOLDER`, `CREATE_TEXT_FILE`, `MOVE`, `DELETE`, `COPY_TO_CLIPBOARD`, `COPY_PATH_TO_CLIPBOARD`, `RENAME`, `EDIT_TEXT_FILE`, `READ_TEXT_FILE`, `FILE_INFO`, `REFINE_RESULTS`, etc.) or flag as `UNSUPPORTED`.
- **FR-1.3 Entity Extraction**: Extract filenames, file extensions, folder paths, folder names, target strings for text editing, numbers (item counts, sizes), and dates.
- **FR-1.4 Temporal & Relative Date Parsing**: Resolve relative dates (e.g., *"older than 30 days"*, *"created last week"*, *"modified in 2026"*) into ISO date boundaries (`YYYY-MM-DD`).
- **FR-1.5 Negation Recognition**: Identify and intercept negative commands (e.g., *"do not delete"*, *"never remove"*) to ensure forbidden actions are blocked.
- **FR-1.6 Trigger Word Verification**: Require positive trigger vocabulary (e.g., *"move"*, *"transfer"*, *"delete"*, *"recycle"*) before permitting mutating operations, preventing false positives from statistical confidence.

### FR-2: Task Planning & Dependency Resolution
- **FR-2.1 DAG Generation**: Generate a directed acyclic execution plan (`ExecutionPlan`) comprising sequential and dependent tasks (`Task`).
- **FR-2.2 Reference Resolution**: Dynamically resolve pronoun and ordinal references (e.g., *"the largest"*, *"the newest"*, *"the rest"*, *"it"*, *"them"*) against previous search or list step outputs.
- **FR-2.3 Dry-Run Preflight**: Run pre-execution parameter verification without altering the filesystem to determine prerequisites, validate text edits (encoding, binary/oversized status, mixed line endings, target match count, read-only status), and detect potential errors.
- **FR-2.4 Smart Folder Resolution**: Resolve bare folder names against the workspace, `allowed_roots`, and drives with bounded traversal, surfacing ambiguous matches or typos via `choose_folder` and remembering confirmed choices.

### FR-3: Security & Sandboxing Policies
- **FR-3.1 Path Containment**: Restrict read/write operations strictly to paths inside `allowed_roots`.
- **FR-3.2 System Path Blacklist**: Hard-block modifications to sensitive system locations (`C:\Windows`, `Program Files`, `ProgramData`, `$RECYCLE.BIN`, `Recovery`, etc.).
- **FR-3.3 Blocked Executable Extensions**: Prohibit opening, creating, or renaming files into executable or script extensions (`.exe`, `.bat`, `.cmd`, `.ps1`, `.vbs`, `.reg`, `.msi`, `.dll`, etc.).
- **FR-3.4 Editable Extension Whitelist**: Allow text modifications only on designated safe document types (`.txt`, `.md`, `.log`, `.csv`).
- **FR-3.5 Maximum Modification Limit**: Enforce size bounds (default 10,000 characters) on single text insertion or editing operations.
- **FR-3.6 Ephemeral Sandbox Mode**: Support command-line `--sandbox <folder>` flag to constrain execution strictly within an isolated folder.

### FR-4: Human-in-the-Loop Safety Gate & Clash Resolution
- **FR-4.1 Risk Assessment**: Automatically assign risk levels to each task (`LOW`, `MEDIUM`, `HIGH`, `DESTRUCTIVE`).
- **FR-4.2 Approval Gate for Mutating Operations**: Require explicit approval for any plan containing `HIGH` or `DESTRUCTIVE` operations.
- **FR-4.3 Cryptographic Plan Digest**: Generate an HMAC/SHA-256 digest of the planned operations (`Prepared.digest`). Reject approval if the digest has been altered or expired (TTL: 300 seconds).
- **FR-4.4 Name-Clash Resolution**: Detect destination filename collisions before approval and prompt the user via `name_clash` (`keep_both`, `replace`, `skip`, or `cancel`, globally or per-file). Disallow `replace` on hidden clashes beyond `MAX_CLASHES_SHOWN`, return a `rejected` turn if all operations are skipped, and preserve the pending question on malformed responses.

### FR-5: Filesystem Execution Engine
- **FR-5.1 Non-Destructive Deletion**: Always route deletions to the Windows Recycle Bin (`send2trash` / Windows Shell API); permanent deletion is strictly forbidden.
- **FR-5.2 File Backups Before Mutation**: Create automated timestamped backups in `data/backups/` before modifying existing text files.
- **FR-5.3 Asynchronous Progress Streaming**: Provide real-time task progress reporting (`pending`, `running`, `completed`, `failed`) queryable by UI clients.
- **FR-5.4 Mid-Run Cancellation**: Support non-blocking mid-run cancellation requests to cleanly abort multi-file batch operations.

### FR-6: Journaling, Undo, & Crash Recovery
- **FR-6.1 Transactional Journaling**: Record each operation's start, metadata, and outcome into an append-only JSONL journal (`data/journal/<timestamp>-<run_id>.jsonl`).
- **FR-6.2 Persistent Multi-Step Undo**: Rebuild an undo stack from safety journals (last 10 changes within 30 days, newest first), supporting full reversibility (`undo_last`), retry of failed steps, and dismissal of unrecoverable entries.
- **FR-6.3 Interrupted Run Detection**: On assistant startup, scan journal files for incomplete runs and report unfinished or orphaned tasks.
- **FR-6.4 Interrupted Run Recovery & Rollback**: Provide mechanisms to inspect, dismiss, or rollback partially executed runs from previous sessions.
- **FR-6.5 Storage Maintenance**: Provide disk usage breakdown and confirmed/automatic 90-day cleanup of old journals and backups while protecting files needed by interrupted runs or undoable entries.

### FR-7: Persistence & Settings Management
- **FR-7.1 SQLite Storage**: Store historical commands, statuses, execution durations, and user preferences in `data/smartmanager.db`.
- **FR-7.2 Auto-Quarantine on Corruption**: Automatically detect corrupted SQLite databases, quarantine the corrupted file as `.damaged.<timestamp>`, and initialize a clean database.
- **FR-7.3 Configurable Audit Trail**: Allow users to toggle history recording and clear history records on demand.

### FR-8: User Interfaces
- **FR-8.1 Desktop GUI Application**: Native Windows desktop window powered by `pywebview` and React 18 / Vite.
- **FR-8.2 Command Line Interface (CLI)**: Interactive REPL interface (`backend/cli.py`) with colored status output and interactive approval prompts.
- **FR-8.3 Local REST API**: FastAPI server (`backend/serve.py`) bound to loopback `127.0.0.1` protected by session tokens and TrustedHost middleware.
- **FR-8.4 Chat Transcript Export**: Ability to copy or export complete formatted session transcripts from the UI.

---

## 3. Non-Functional Requirements (NFR)

### NFR-1: Privacy & Zero Cloud Dependency
- No outbound HTTP/HTTPS requests to external hosts.
- All models, assets, and libraries are local.
- No third-party analytical or error-reporting telemetry.

### NFR-2: Security & Defense-in-Depth
- Local API must reject non-loopback Host headers (prevention of DNS rebinding attacks).
- Session tokens must be at least 32 URL-safe bytes, generated dynamically per application launch.
- No Cross-Origin Resource Sharing (CORS) wildcard allowances.
- Content Security Policy (CSP) headers: `default-src 'self'`.

### NFR-3: Performance & Latency
- Intent classification and entity extraction must complete within < 50ms on standard desktop CPUs.
- Plan generation and dry-run validation must execute within < 30ms.
- API response times for command submission and progress polling must remain under 15ms.

### NFR-4: Reliability & Data Integrity
- In-memory execution gate (`threading.Lock`) ensures only one mutating operation executes at a time.
- Read operations (history browsing, settings inspection, progress polling) remain non-gated.
- Journal writes utilize filesystem sync guarantees where supported.

### NFR-5: Quality & Test Coverage
- Backend test suite must maintain comprehensive unit and integration tests (784 tests) covering security, NLP, planning, clash resolution, execution, undo, maintenance, and storage.
- Frontend test suite must maintain automated component and integration tests (66 tests across 10 files) using Vitest and Testing Library.

---

## 4. System Constraints & Tech Stack

| Layer | Component | Version / Specification |
|---|---|---|
| **OS** | Windows | Windows 10 (Build 19041+) / Windows 11 (x64) |
| **Runtime** | Python | Python 3.12+ (64-bit) |
| **Web Framework** | FastAPI / Uvicorn | FastAPI 0.115+, Uvicorn 0.34+ (ASGI loopback) |
| **Desktop Shell** | PyWebView / pythonnet | PyWebView 5.1+, Microsoft Edge WebView2 runtime |
| **Frontend Framework** | React / Vite | React 18, Vite 5.4, Vitest 2.1 |
| **Machine Learning** | scikit-learn / joblib | scikit-learn 1.5+, numpy 2.x |
| **Database** | SQLite3 | Native Python `sqlite3`, WAL-compatible |
| **Filesystem Safety** | send2trash | send2trash 1.8+ (Windows Recycle Bin integration) |

---

## 5. Verification & Acceptance Criteria Matrix

| Feature | Acceptance Criteria | Test Module |
|---|---|---|
| Input Sanitization | Length > 4000 or null byte rejected immediately | `backend/tests/test_input_validation.py`, `test_assistant.py` |
| NLP Classification | Precision and Recall >= 0.85 across core intents | `backend/tests/test_nlp_quality.py` |
| Security Policy | Access outside `allowed_roots` strictly raises `SecurityError` | `backend/tests/test_security.py` |
| Blocked File Types | Renaming to `.exe` or editing `.py` blocked | `backend/tests/test_security.py` |
| Plan Generation | Multi-clause sentences generate multi-task DAG | `backend/tests/test_planner.py` |
| Approval Gate | Modifying files requires explicit token digest match | `backend/tests/test_execution_prepare.py` |
| Name-Clash Resolution | `keep_both`, `replace`, `skip`, `cancel`, per-file choices & hidden-replace guard | `backend/tests/test_clash.py` |
| Text Edit Preflight | Encoding, binary, line endings, missing target & read-only checked at preview | `backend/tests/test_edit_preview.py` |
| Recycle Bin Deletion | Deletions go to Recycle Bin; zero permanent deletions | `backend/tests/test_tools.py` |
| Persistent Undo & Stack | Multi-step undo survives restarts; failed steps retryable | `backend/tests/test_journal_recovery_undo.py`, `test_undo_stack.py` |
| Crash Recovery | Incomplete runs identified and presented for recovery | `backend/tests/test_journal_recovery_undo.py` |
| Storage Maintenance | Old journals/backups tidied without removing active undo/recovery files | `backend/tests/test_maintenance.py` |
| Smart Folder Resolution | Bounded search, ambiguity picker, remembered choices | `backend/tests/test_resolution.py`, `test_resolution_flow.py` |
| API Authentication | Missing/invalid token returns HTTP 401 | `backend/tests/test_api.py` |
| Database Corruption | Damaged SQLite database is quarantined safely | `backend/tests/test_storage.py` |

