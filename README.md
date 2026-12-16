# Smart Manager

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg)](https://fastapi.tiangolo.com)
[![React 19](https://img.shields.io/badge/React-19-61DAFB.svg)](https://react.dev/)
[![Tests](https://img.shields.io/badge/Python%20tests-837%20passed-brightgreen.svg)](#running-tests)
[![Frontend Tests](https://img.shields.io/badge/frontend%20tests-72%20passed-brightgreen.svg)](#running-tests)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-0078D6.svg)](https://www.microsoft.com/windows)
[![Privacy](https://img.shields.io/badge/privacy-100%25%20local%20%7C%20zero%20cloud-success.svg)](#core-principles)

> **A secure, local-first, privacy-respecting autonomous desktop file management assistant for Windows.**  
> Execute complex multi-step file operations using plain natural language—with zero cloud telemetry, strict sandbox enforcement, transparent human approval, atomic transaction journaling, and instant one-click undo.

---

## Highlights & Core Principles

- **100% Offline & Private**: Zero external network calls. No cloud LLMs, no remote API subscriptions, no analytics, and no telemetry. All machine learning models and heuristics run strictly on your CPU.
- **Fail-Safe Sandboxing**: Constrained within user-configured allowed folders (`allowed_roots`) or a disposable test sandbox (`--sandbox`). Whole drives and critical Windows operating system directories (`C:\Windows`, `Program Files`, `System Volume Information`, etc.) are blocked by default.
- **Human-in-the-Loop Safety Gate**: Low-risk operations (searching, listing, copying paths) execute immediately. Any mutating or destructive operation (moving, renaming, editing, deleting) presents an exact preview with an HMAC SHA-256 digest check requiring explicit operator confirmation.
- **Deletion and undo**. Delete commands use the Windows Recycle Bin. Confirmed undo can remove unchanged generated files and empty folders directly.
- **Atomic Journaling & Instant Undo**: Every mutating step is logged to an append-only JSONL journal (`data/journal/`). File edits create automated backups in `data/backups/`, allowing you to roll back the last action at any time.
- **Automatic Crash Recovery**: If a system crash or power outage interrupts an active task, Smart Manager detects the orphaned journal on next launch, surfaces an inspection summary, and allows clean rollback or acknowledgment.
- **Multiple Interfaces**: Choose between a native Windows desktop GUI (`pywebview`), an interactive terminal REPL (`cli.py`), or a local REST API (`serve.py`).

---

## Capabilities
- **Questions & Ranking**: Counts, sizes, modification dates, `"the N largest/newest"`, sorted lists, and `"how big is it"`.
- **Follow-up Steps in One Sentence**: `"list files in Archive and count them"` (subsequent steps refine previous results with no extra disk scan).
- **Safe Text Reading**: `"give me the contents of notes.txt"` (text files only, truncated for long files; binary or credential-like files are refused).
- **Smart Folder Names**: `"list files in Archive"`. Full paths are used directly; short names search workspace, allowed folders, and drives with a side panel (`FolderPicker`) when ambiguous, remembering your choice.
- **Name-Clash Resolution**: Destination collisions open a side panel (`ClashPanel`) to **Keep both**, **Replace** (moves existing file to Recycle Bin), **Skip** (per-file or all), or **Cancel**.
- **Persistent Undo & Storage Maintenance**: Multi-step undo rebuilt from safety journals (last 10 changes within 30 days) and automatic 90-day cleanup of old journals/backups.

## Architecture at a Glance
Smart Manager processes natural language through a defensive 9-stage pipeline:

```
[User Request]
       │
       ▼
1. Input Validation          ── Rejects >4000 chars, null bytes, invalid control codes
       │
       ▼
2. NLP & Entity Extraction   ── TF-IDF + Logistic Regression, entity parsing, negation & trigger validation
       │
       ▼
3. Task Planner & Resolver   ── Builds dependency DAG, resolves relative dates & pronoun references
       │
       ▼
4. Preflight Security Check  ── Enforces allowed_roots, blocks dangerous extensions (.exe, .bat, .ps1, etc.)
       │
       ▼
5. Safety Approval Gate      ── High-risk tasks require HMAC-verified user approval
       │
       ▼
6. Execution Engine          ── Step-by-step execution using safe filesystem adapters
       │
       ▼
7. Safety Journal            ── Transactional JSONL logging with pre-mutation backups
       │
       ▼
8. Undo & Crash Recovery     ── One-click reverse operations and interrupted run restoration
       │
       ▼
9. Persistent History        ── SQLite audit storage with auto-quarantine on corruption
```

For full architectural diagrams and deep-dive documentation, see [ARCHITECTURE.md](ARCHITECTURE.md).

---

## Supported Natural Language Commands

Smart Manager supports single-intent and multi-clause compound instructions:

| Command Category | Example Utterance | Risk Level |
|---|---|---|
| **Search & Find** | `"find PDFs in Downloads"` | LOW (Immediate) |
| **List Contents** | `"list files in Documents modified last week"` | LOW (Immediate) |
| **Open File** | `"open notes.txt"` | MEDIUM (Safe) |
| **Folder Creation** | `"create a folder named Project Alpha in Work"` | MEDIUM (Safe) |
| **File Creation** | `"create a text file called summary.txt in Desktop"` | MEDIUM (Safe) |
| **Move Files** | `"move all PNG images from Downloads to Pictures"` | HIGH (Needs Approval) |
| **Rename Files** | `"rename draft.docx to final_report.docx"` | HIGH (Needs Approval) |
| **Edit Text File** | `"add 'Meeting concluded at 5 PM' to notes.txt"` | HIGH (Needs Approval) |
| **Delete (Recycle)** | `"delete all temporary files older than 30 days"` | DESTRUCTIVE (Needs Approval) |
| **Copy Path** | `"copy the path of budget.xlsx to clipboard"` | LOW (Immediate) |
| **Multi-Step Workflows** | `"find PDFs in Downloads, open the largest, and move the rest to Archive"` | HIGH (Needs Approval) |

---

## Installation & Setup

### Prerequisites

- **Operating System**: Windows 10 (Build 19041+) or Windows 11 (64-bit)
- **Python**: Version 3.12 or newer
- **Node.js** 20.x, 22.x or 24 and later, with npm
- **Web Runtime**: Microsoft Edge WebView2 (pre-installed on Windows 10/11)

### 1. Clone & Set Up Python Environment

```powershell
# Clone the repository
git clone https://github.com/varun-1350/Smart-Manager.git
cd Smart-Manager

# Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install Python dependencies
python -m pip install -r requirements-windows.lock
```

### 2. Build the Desktop Frontend

```powershell
cd frontend
npm ci
npm run build
cd ..
```

---

## Running Smart Manager

On Windows, double-click `Run Smart Manager.bat` with the English build installed under
`dist`, or keep the launcher beside `SmartManager-1.0.0-beta.1-Portable.exe`.

See the [command guide](docs/COMMANDS.md) for English synonyms and examples to try.

See [English commands and sandbox results](docs/SANDBOX-1000.md) for file copying,
duplicate cleanup, conditions, follow-up commands and current limits.

Try **show all files in archives**. If the folder is missing or the suggested folders
look wrong, choose **Search deeper**. This retries the request within your workspace
and allowed folders, up to 32 levels with a 15-second search budget per folder name.
Use **Stop** to cancel. If the search is incomplete, give the full path or narrow the workspace.

Click the file or folder icon beside a result to select it in Windows File Explorer.
In the folder picker, this lets you inspect a location before choosing **Use this folder**.

### Mode 1: Native Desktop Application (Recommended)

Launches the native desktop window with embedded FastAPI server and React frontend:

```powershell
# Run with configured folders from data/security.json
python -m backend.desktop --allow-real-folders

# Run in safe sandbox mode (recommended for evaluation)
python -m backend.desktop --sandbox "D:\test_sandbox"
```

### Mode 2: Interactive Command-Line Interface (CLI)

Run directly inside PowerShell or Windows Terminal:

```powershell
# Run CLI on configured folders
python -m backend.cli

# Run CLI strictly confined to a sandbox
python -m backend.cli --sandbox "D:\test_sandbox"
```

In CLI mode, type any command, type `undo` to reverse the last action, or type `quit` to exit.

### Mode 3: Local REST API Server (Headless / Dev Mode)

Run the backend server for headless integration or frontend development:

```powershell
python -m backend.serve --allow-real-folders --port 8765
```

For frontend live-reload development:

```powershell
# In a separate terminal
cd frontend
npm run dev
```

---

## Security Configuration

Smart Manager is configured via `data/security.json`:

```json
{
  "include_default_folders": false,
  "allowed_drives": ["D:\\"],
  "allowed_roots": [
    "C:\\Users\\<username>\\Documents",
    "C:\\Users\\<username>\\Downloads",
    "C:\\Users\\<username>\\Pictures"
  ],
  "default_scope": "C:\\Users\\<username>\\Downloads"
}
```

### Safety Rules Enforced by Policy:
1. **Root Containment**: Operations attempting to traverse outside `allowed_roots` raise `SecurityError`.
2. **Drive Safety**: Whole system drives (`C:\`) cannot be configured as allowed roots.
3. **Executable Blacklist**: Opening, creating, or renaming files to `.exe`, `.bat`, `.cmd`, `.ps1`, `.vbs`, `.reg`, `.msi`, `.dll`, or other binary/script types is strictly rejected.
4. **Editable Document Whitelist**: Modifying contents is restricted to text documents (`.txt`, `.md`, `.log`, `.csv`).
5. **Session Isolation**: Every launch generates an ephemeral 32-byte cryptographic token (`X-Session-Token`). External browser pages cannot interact with the local API.

---

## Running Tests

Smart Manager includes a comprehensive test suite across backend and frontend layers:

```powershell
# Run Python tests, including ZIP packaging checks
.\.venv\Scripts\python -m pytest

# Run frontend tests with Vitest
npm --prefix frontend test

# Run offline NLP evaluation benchmark
.\.venv\Scripts\python -m backend.nlp.training.evaluate
```

---

## Project Structure

```
Smart-Manager/
├── backend/
│   ├── api/                  # FastAPI REST endpoints, schemas, and serializers
│   │   ├── app.py            # Route handlers, security headers, token verification
│   │   ├── schemas.py        # Pydantic request/response models
│   │   └── serialize.py      # Object-to-dict transformation helpers
│   ├── execution/            # Execution engine, safety journal, undo & recovery
│   │   ├── approval.py       # Cryptographic plan approval verification
│   │   ├── engine.py         # Sequential plan execution runtime
│   │   ├── file_journal.py   # Transactional JSONL journal manager
│   │   ├── prepare.py        # Dry-run plan preview & clash detection
│   │   ├── recovery.py       # Interrupted run inspection and recovery
│   │   ├── report.py         # Execution summary dataclasses
│   │   ├── undo.py           # Reverse operation executors
│   │   └── undostack.py      # Persistent multi-step undo stack
│   ├── input_validation/     # Request sanitization and bounds checking
│   │   └── validator.py      # Input validator
│   ├── nlp/                  # Local NLP intent classification & entity extraction
│   │   ├── confidence.py     # Intent confidence calibration
│   │   ├── entity_extractor.py # Regex and pattern-based entity extraction
│   │   ├── intent_classifier.py# Scikit-learn TF-IDF + LogisticRegression model
│   │   ├── negation.py       # Negative syntax interceptor
│   │   ├── pipeline.py       # End-to-end multi-clause query analyzer
│   │   └── training/         # Model training, dataset generation, and evaluation
│   ├── planner/              # Task planning and dependency resolution
│   │   ├── actions.py        # Intent-to-action mapping and risk levels
│   │   ├── builder.py        # ExecutionPlan generator
│   │   ├── dates.py          # Relative and temporal date calculation
│   │   └── references.py     # Pronoun and ordinal reference resolution
│   ├── resolution/           # Smart folder resolution and remembered folder choices
│   ├── security/             # Sandboxing, path policy, and extension rules
│   │   ├── config.py         # SecurityConfig loader and drive validator
│   │   ├── paths.py          # PathPolicy containment validator
│   │   ├── preflight.py      # Preflight safety & text-edit checks
│   │   └── readtext.py       # Safe text-file reader & secret/binary guards
│   ├── services/             # Top-level coordinator
│   │   ├── assistant.py      # Assistant facade orchestrating the pipeline
│   │   └── context.py        # Short-term session memory
│   ├── storage/              # SQLite persistence layer
│   │   ├── db.py             # Database connection and corruption auto-quarantine
│   │   ├── feedback.py       # User feedback storage
│   │   ├── history.py        # Command history and audit store
│   │   └── settings.py       # User settings key-value store
│   ├── tools/filesystem/     # Low-level Windows filesystem adapters
│   │   ├── files.py          # File moving, renaming, and Recycle Bin deletion
│   │   ├── naming.py         # Auto-numbering for keep-both clash resolution
│   │   ├── scan.py           # Directory listing and file search
│   │   ├── system.py         # Default system file opener and clipboard writer
│   │   └── textedit.py       # Safe text file editing and appending
│   ├── cli.py                # Interactive CLI application
│   ├── desktop.py            # PyWebView native desktop window launcher
│   ├── maintenance.py        # Journal/backup storage breakdown and cleanup
│   ├── selfcheck.py          # Packaged executable smoke check
│   └── serve.py              # Uvicorn HTTP server launcher
├── data/
│   ├── backups/              # Automated pre-mutation file backups
│   ├── journal/              # Append-only JSONL transaction journals
│   ├── security.json         # Security sandboxing configuration
│   └── smartmanager.db       # Local SQLite history database
├── frontend/                 # React 19 + Vite desktop UI
│   ├── src/
│   │   ├── App.jsx           # Main chat interface and state coordinator
│   │   ├── actions.jsx       # Per-message copy, reuse, and undo actions
│   │   ├── api.js            # Frontend HTTP client
│   │   ├── clash.jsx         # Name-clash resolution drawer (ClashPanel)
│   │   ├── clipboard.js      # Cross-platform clipboard helper
│   │   ├── components.jsx    # Cards, dialogs, progress indicators, recovery panels
│   │   ├── feedback.jsx      # User feedback widget
│   │   ├── format.js         # Human-friendly path and message formatting
│   │   ├── icons.jsx         # Inline SVG icon set
│   │   ├── panels.jsx        # Slide-out History and Settings panels
│   │   ├── picker.jsx        # Smart folder disambiguation drawer (FolderPicker)
│   │   ├── sidebar.jsx       # Collapsible navigation sidebar
│   │   ├── storage.jsx       # Storage usage & cleanup settings UI
│   │   ├── styles.css        # Clean responsive modern styling
│   │   └── transcript.js     # Formatted chat export generator
│   └── package.json          # Node dependencies and build scripts
├── scripts/                  # PyInstaller build, zip packaging, and smoke tests
├── backend/tests/            # Backend unit and integration tests
├── ARCHITECTURE.md           # In-depth architectural design specifications
├── CHANGELOG.md              # Version release history and change tracking
├── PROJECT_REQUIREMENTS.md   # Complete functional and non-functional requirements
└── README.md                 # Project guide and documentation
```

---

## Documentation Links

- [Architecture Specification](ARCHITECTURE.md)
- [Project Requirements Document](PROJECT_REQUIREMENTS.md)
- [Release Changelog](CHANGELOG.md)
- [NLP Evaluation Benchmark](backend/nlp/models/stat.md)

---

## License

This project is licensed under the [MIT License](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.txt) for dependency terms.


## Install the packaged app (Windows)
1. Unzip SmartManager-<version>.zip anywhere (not into a folder you want Smart Manager to manage).
2. Run SmartManager.exe. It needs the free Microsoft Edge WebView2 Runtime (already present on
   current Windows 10/11). It never uses the internet.
3. Your settings live in %LOCALAPPDATA%\SmartManager (security.json, history, safety journal,
   backups). By default it may use Desktop, Documents, Downloads, Pictures, Music and Videos.
   Edit security.json there to change that, then restart.
4. Check the download: Get-FileHash SmartManager-<version>.zip -Algorithm SHA256

## Build it yourself
For a reproducible Windows x64 build, use Python 3.12 and the pinned environment.

```powershell
python -m pip install -r requirements-windows.lock
scripts\build.ps1 -Portable  # also build and check the standalone executable
scripts\build.ps1            # tests, model, UI, package, self-check, zip
scripts\build.ps1 -DebugConsole   # shows a console, for diagnosing a failed build

```

The [audit follow-up](docs/audit/FIXES.md) lists changes and verification. Mixed training/evaluation generations are detected with `backend/nlp/training/corpus.json`. Regenerate both sets through `python -m backend.nlp.training.generate_data` before retraining.

### Environment tracking

`scripts\untrack_venv.ps1` only previews the tracked file count. The optional `-Apply` switch stages removal of the repository's .venv entries from Git while preserving local files. Review those changes separately. Running the build never stages files.
