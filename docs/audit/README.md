# Smart Manager quality and architecture audit

> Historical baseline. See the [fixes and verification](FIXES.md) for the current implementation. The regression cases now run in the default test suite.

15 December 2026 · Windows x64 · working tree and 0.8.2 folder build · Python 3.12.10

## 1. Executive summary

**6.5/10.** The local pipeline is useful and well tested on ordinary requests. I would keep high-impact file management in supervised use until these three problems are fixed.

1. **Bind consent to the exact change and file.** A preview of First followed by creation of Second and confirmation removed Second. Renaming a file after replacing it at the same path affected the replacement. Undo could remove an unrelated empty file. Treat any changed target as requiring a new preview.
2. **Make interrupted work recoverable exactly once.** A successful recovery step reappeared. A failed journal write after a successful change left no recovery entry. A damaged journal did not protect an old backup from cleanup. Preserve uncertain operations for human review.
3. **Honor cancellation from the beginning of planning.** A Stop request arriving during preparation was cleared before execution. A real folder was created in the test sandbox. Bind cancellation to a request, and show where cancellation is still possible.

The score weights file integrity and consent at 35% (5/10), reliability at 20% (6), performance at 15% (7), usability at 15% (7) and architecture/testability at 15% (9). Rounded weighted result 6.4, reported to the nearest half point. This is engineering judgment for this build. No critical permanent data loss was demonstrated.

**Evidence.** 798 existing Python and 68 Vitest tests passed. The [separate audit suite](test_audit.py) ran 34 cases, with 16 passing and 18 failing against proposed acceptance criteria. Several tests cover the same risk. Four exercise the same confirmation-type issue. No production code was changed for this audit.

### What actually ran

| Layer | Evidence and limits |
|---|---|
| Packaged GUI | Launched with a fresh sandbox and isolated app data. Selected “list files”, pressed Enter, observed the disabled composer and Stop, then “Found 1 item” and notes.txt through the accessibility tree. Closed cleanly. Only this workflow was driven end to end in the native window. |
| Shipped model → HTTP → real files | The new matrix verified listing, search, text reading, metadata, folder and file creation, move, rename and edit. It verified dispatch for open, copy path and recycle with test doubles. High-risk requests waited for approval. Original files and the system clipboard were left alone. |
| Other paths | Existing suites exercise ranking, bulk changes, pronouns, folder choice, name clashes, approval expiry, path restrictions, recovery, undo, storage, feedback and panel rendering. Some use fake classifiers, API responses or tools. No physical second drive, long-duration soak, power cut, full screen-reader session, alternate Windows version or fresh WebView installation was tested. |
| Edge conditions | Checked empty, malformed, oversized and missing-file requests, a real Windows sharing lock, mocked permission denial and failed writes, replacement files, stale confirmation, cancellation and malformed recovery data. Existing tests cover 409 contention and interrupted copies. |
| NLP evaluation | Evaluated the shipped joblib artifact with the repository evaluator on 160 phrases, 853 training examples, zero exact text overlap. 134 correct supported intents, 11 correct refusals, 14 extra clarifications/refusals, one incorrect read-only classification, zero wrong mutating classifications. The evaluator sets has_subject=True and checks intent, not execution. “read thesis.docx aloud” became READ_TEXT_FILE. The downstream text extension policy still applies. |

### Measurements

[Reproduce the backend profile](profile_local.py) with `.\.venv\Scripts\python.exe -B -m docs.audit.profile_local` from the repository root. It needs psutil, creates temporary folders and uses the actual SQLite and file journal paths under an isolated home. The timing run used FastAPI TestClient, a warm filesystem and normal history. Times include response serialization for API rows, exclude WebView paint, and are a single local sample. CPU is process CPU time divided by call count. The p95 is the nearest ranked observation.

| Operation | Samples | Median ms | p95 ms | CPU ms/call |
|---|---:|---:|---:|---:|
| Classifier prediction | 100 | 0.39 | 0.57 | 0.47 |
| List one file via HTTP | 20 | 11.99 | 21.18 | 10.94 |
| Create one folder via HTTP, including disk and report | 20 | 25.83 | 28.71 | 19.53 |
| Undo preview after 21 reads | 20 | 7.99 | 9.78 | 7.81 |
| Raw recursive scan, 2,000 added files and no PDFs | 20 | 10.95 | 13.45 | 9.38 |
| Find PDFs through HTTP on the same tree | 20 | 42.12 | 53.59 | 43.75 |
| Undo preview after 1,000 additional tiny journals | 20 | 40.70 | 54.33 | 43.75 |
| Recovery listing after those journals | 20 | 97.10 | 158.68 | 104.69 |

- Fresh Python process from the first marker to backend import completion took 2.184 s. RSS rose from 20.2 to 134.0 MiB. Loading the 159,148-byte classifier separately took 2.5 ms. Assistant construction including another load took 24.7 ms. The first list response took 22.1 ms from client readiness. Import cost includes FastAPI, sklearn and dependencies. Attribution to sklearn alone would require import tracing.
- The folder EXE started its first WebView child after 2.59 s. This is a startup milestone, not time to a usable first frame. No disk cache flush was performed. At 7.6 and 17.6 s the seven-process tree measured 586.6 → 572.5 MiB summed RSS, 333.0 → 313.1 MiB private commit and 3,549 → 3,485 handles. Summed RSS counts shared pages more than once. Root RSS stayed near 210 MiB. CPU increased 0.20 s over ten idle seconds, about 2% of one logical core. The in-process benchmark held 349 handles after first request and at completion, RSS 139.4 → 144.1 MiB. No sustained handle leak or tight idle loop was demonstrated. The sample is too short to rule out gradual retention.
- Keep the classifier warm once loaded. Moving just joblib.load off the startup path saves little. Render the shell before importing the classifier, then initialize in a worker and enable commands only after policy, model and recovery are ready. Measure first usable frame and first command separately. Compare folder and one-file builds before choosing a default.
- The live model uses TF-IDF and logistic regression. Runtime records are SQLite and per-run JSONL. Training uses intents.json, eval_set.json and manual_intents.json. There is no runtime scan of intents.csv or commands.jsonl in this checkout. Scaling pressure today comes from filesystem walks, journaling and UI history.

## 2. Categorized findings

**Observed** indicates a test, measurement or direct artifact check. **Review** marks an implementation risk or usability gap. File paths are relative to the repository, and function names identify the edit locations.

| Severity | Category | File/Component | Issue Description | Exact Fix |
|---|---|---|---|---|
| High | Consent | backend/api/app.py undo, services/assistant.py undo_last, frontend/src/api.js undo | Observed. The dialog displays one change but POST only confirms whichever entry is newest. The composer stays active. | Return run ID and a digest of remaining steps from one snapshot. Require both on POST under the gate. Return 409 on change, invalidate the open dialog and show a new preview. |
| High | File identity | backend/execution/prepare.py _operations, engine.py guard, undo.py | Observed. Rename affected a replacement at the same path. Undo removed a different empty file. Move and recycle also lack source identity binding by inspection. | Capture volume and file ID, size and nanosecond timestamps for source objects. Bind to the digest, recheck immediately before dispatch and record post-change identity for undo. Reject uncertain legacy removals. Handle operations that intentionally depend on earlier changes separately. |
| High | Recovery | backend/services/assistant.py undo_interrupted, execution/recovery.py | Observed. Successful recovery remains in the next preview. Recovery ignores recorded undo outcomes. | Use one shared remaining-step function for normal and interrupted undo. Journal outcomes by stable run and step index. Clear completed steps, retain failures and mark uncertain outcomes for review. |
| High | Durability | backend/execution/engine.py _run_op, execute, services/assistant.py undo_last | Observed. A failed after record triggers a warning but a finish record then hides the change on restart. Undo record write failures are swallowed. | Stop further changes on lost journal durability. Leave the run incomplete or mark it needs_review. Persist undo intent before dispatch and surface write failures in the report. Never blindly retry an unknown outcome. |
| High | Cancellation | backend/services/assistant.py _run, execution/engine.py execute, frontend/src/App.jsx stop | Observed. Cancellation during prepare is cleared. Traversal and hashing can run without observing Stop. | Allocate a cancellation event before planning and reuse it across preparation and execution. Check between entries, chunks and immediately before mutation. Make Stop request-specific and report failure to send it. |
| High | Privacy | backend/execution/file_journal.py start/before, execution/prepare.py Operation.describe | Observed. History disabled yielded zero SQLite history rows but new edit text appeared twice in JSONL. Original file contents also live in backups by design. | Use an allowlisted journal serializer for both events. Store operation type, paths, identities, hashes and counts. Omit literal old/new/append text. Give recovery a safe description and explain independent retention in Settings. |
| High | Privacy | backend/storage/settings.py get | Observed. A failed preference read returned true for disabled history. Folder memory and auto-cleanup share the same fallback. | Keep defaults only for absent preferences. On database failure or invalid stored values suppress optional writes and cleanup, report the unavailable setting and retry later. |
| High | Recovery | backend/maintenance.py plan_cleanup | Observed. Unreadable journal retained, possible backup still scheduled for removal. Reference completeness is unknown. | Defer backup deletion while journals are unreadable or damaged. Report the count and allow review. Continue safe unrelated maintenance. |
| High | Search correctness | backend/tools/filesystem/scan.py scan, execution/reads.py | Observed. Permission denial returned zero matches marked complete. A partial tree can produce an exact count or wrong ranking. | Raise a clear root error. Mark inaccessible descendants incomplete, count skipped entries, distinguish denial from limits, and use existing incomplete-result guards before ranking, totaling or selecting for mutations. |
| Medium | Recovery | backend/execution/file_journal.py read_journal, recovery.py _inspect | Observed. An integer source inside an otherwise valid object raised TypeError in interrupted(). | Validate nested action-specific fields, path strings, enums, hashes and undo results. Convert malformed runs to per-file errors and continue the loop. |
| Medium | Confirmation | backend/api/schemas.py UndoIn, ClearIn, RunUndoIn, CleanupIn | Observed. All four accept a string as affirmative consent. The normal React client sends booleans. | Change all four confirm fields to StrictBool and keep explicit false rejection in routes. |
| Medium | Undo retention | backend/execution/undostack.py MAX_SCAN, engine.py journal.start | Observed. 201 newer no-op journal names displaced a still-recent change from undo. | Avoid persistent journals for pure reads. Maintain a rebuildable index of unfinished and undoable changes. Limit by eligible changes and age. Preserve recovery coverage. |
| Medium | Latency | backend/services/assistant.py _continue, execution/engine.py execute | Observed. One list request invoked scan twice, and pure reads create and flush a journal. | Return a read-only report from the first successful prepare when every action is read-only. Preserve context and history handling. Keep fresh validation for every plan with effects. |
| Medium | Startup I/O | backend/api/app.py undo_preview, backend/maintenance.py, frontend/src/App.jsx boot | Observed. One GET builds the undo stack twice. Startup cleanup and recovery also enumerate journals. | Compute entries once per GET, combine initial recovery and undo metadata, then use an incremental index. Schedule nonessential cleanup after startup with the same execution gate. |
| Medium | Scalability | backend/tools/filesystem/scan.py, backend/resolution/finder.py | Review. sorted(scandir) consumes the entire widest directory before enforcing visit limits. Resolver checks its deadline between directories. | Stream entries with a deadline and cancellation checks. Bound the candidate list and sort retained results deterministically. Treat any interrupted search as incomplete. |
| Medium | UI reliability | frontend/src/App.jsx approve, backend/services/assistant.py approve | Review. A lost response returns the card to waiting even though the server may already have consumed the approval. | Distinguish a rejected request from an unknown outcome. Store recent results by turn ID, query status before retry and offer recovery when unknown. |
| Medium | Conversation | frontend/src/App.jsx newChat, backend/services/context.py | Review. New chat clears messages but retains the draft, recall list and backend subject for up to 30 minutes. | Reset composer and recall, call a gated context.clear endpoint, and preserve explicitly saved history and folder preferences. |
| Medium | UI load | frontend/src/App.jsx add, renderItem, progress effect | Review. Every message stays mounted with full reports. Async intervals can overlap, late replies can restore old progress, and progress forces smooth scrolling. | Keep active approvals pinned, window older messages, separate export data, poll sequentially with cleanup and scroll only near the bottom. |
| Medium | Availability | frontend/src/App.jsx token bootstrap and refreshUndo, panels.jsx SettingsPanel | Review. Token rejection has no catch. Undo, folder, workspace and feedback failures can look like absent features. | Resolve bootstrap to an explicit retry state on failure. Show section-level unavailable states. Retain old values while refreshing. |
| Medium | Persistence | backend/tools/filesystem/textedit.py edit_text, execution/undo.py _restore_backup | Review. The edited file is staged and flushed but backup writes go directly to the final name. Undo copies are verified without an explicit flush to disk. | Write a unique sibling, flush and fsync, verify content, then publish. Keep known-good backups. Recover a partial backup through a separate verified copy. |
| Medium | Training | backend/nlp/training/generate_data.py, train.py, intent_classifier.py | Review. Direct JSON and model writes can leave partial artifacts. Startup handles version mismatch but other damaged model errors can escape. | Stage and validate a whole version in a new directory. Atomically switch a manifest after model and corpus checks. Load only trusted packaged artifacts and translate expected failures into an actionable startup error. |
| Medium | Lifecycle | backend/desktop.py main | Review. Server runs in a daemon thread. GUI exit waits five seconds without a coordinated active-operation drain. | Stop accepting commands on closing, show pending work, cancel cooperatively, await a safe journal boundary and release the server in finally. |
| Medium | Local privacy | backend/desktop.py main, backend/launcher.py Tee | Review. Allowed root paths go to packaged stdout and the local log regardless of history preferences. | Log the number of roots in normal mode. Make path diagnostics opt-in and redact exception details before exporting. |
| Medium | Maintenance | backend/api/app.py maintenance_run, backend/maintenance.py run | Review. Confirmation recomputes the cleanup plan instead of binding to the preview. Metadata checks protect only the newly computed list. | Return a short-lived plan ID and digest over candidates and metadata. Recheck under the gate and require a new preview for additions or changes. |
| Low | Accessibility | frontend/src/styles.css, components.jsx UndoDialog | Observed color calculation. White on accent is 4.33 to 1 and hover 3.56 to 1. Review found no undo focus management, Escape shortcut or reduced-motion rule. | Use darker button fills, focus Close on opening, handle Escape when idle, restore trigger focus, and honor reduced motion in CSS and JS. |
| Low | NLP quality | backend/nlp/training/evaluate.py, tests/test_nlp_quality.py | Observed. The evaluator missed the aloud modifier and the default quality test retrains instead of exercising the packaged artifact. | Add unsupported speech requests, folder synonyms and no-subject cases. Gate the shipped artifact on held-out intent plus planner and target assertions. |
| Low | Maintainability | backend/security/readtext.py, backend/tools/filesystem/readtext.py | Observed. Identical files by SHA-256. The unused security copy imports a nonexistent sibling common module. | Keep the filesystem implementation and remove the unused duplicate after an import check. Keep eligibility rules in security/readrules.py. |
| Low | Distribution | .venv, scripts/measure.ps1, smart_manager.spec | Observed. 13,069 of 13,294 tracked files belong to the virtual environment. The profiler assumes a D drive and the spec collects sklearn submodules broadly. | Rebuild from pinned dependencies in clean CI before untracking the virtual environment. Use a generated absolute sandbox. Compare packaged imports and self-check before pruning test modules. |

### Architecture and existing protections

The WebView receives a per-launch token through the desktop bridge. React calls loopback FastAPI routes. Synchronous handlers run separately from the WebView event loop. Assistant.handle passes text through the NLP pipeline, planner, scoped path policy, folder resolution and preparation. A choice or clash suspends the turn. Approval is tied to a plan digest and expires after five minutes. The engine prepares again, checks approval and paths, dispatches a fixed tool function and returns an execution report. React displays the report and refreshes undo. History, feedback and remembered folders use SQLite.

- **Command handling.** The reviewed execution path maps typed actions to Python functions. I found no user command interpolation into a shell. Opening delegates to Windows file associations through os.startfile. A successful launch cannot attest to what the associated application does. The path policy, blocked extensions, explicit high-risk approvals, Recycle Bin behavior and journal-before-write checks are valuable. Keep them. Ordinary create, open and clipboard operations can execute immediately. The current UI should state this distinction. The review covers ordinary defensive behavior, not a penetration test or an offline network certification.
- **Concurrency.** A non-blocking API gate returns 409 on overlap. Progress and cancel remain available. The assistant has an additional execution lock. Avoid parallel file mutations. Long planning and recovery requests can monopolize the gate even while the UI thread remains responsive. Give busy responses a retry path for reads only. Reconcile writes by ID. Do not automatically resubmit a mutation.
- **Bounds.** Session paths cap at 30, context expires after 1,800 seconds, pending maps cap at ten each, history at 1,000 rows, scan at 500 matches or 100,000 visited entries, preparation at 200 operations and folder resolution at 20,000 directories or three seconds. These limits do not bound the largest individual directory enumeration. Clipboard retries are limited and copy loops use four MiB chunks. No persistent hot spin was identified. The source profiler does not establish worst-case regex cost. Add a timed malformed-input corpus before tuning expressions.
- **Data and platform.** SQLite connections close in finally, security.json rejects broken configuration, and the file journal flushes each event. The Windows launcher uses a per-session mutex. Recycle Bin behavior, drive checks, clipboard, opening and packaged WebView2 are platform-specific. Test clean Windows 10/11 standard-user installations with missing WebView2, offline startup and locked files. Avoid requiring elevation to work around access denials. The app has no paid inference dependency. Installation and training are distinct from runtime.
- **UX.** Main text on the background calculates to 14.46 to 1 and muted text 6.31 to 1. The chat has a polite live region, native buttons and icon names. At widths up to 960 px the 400 px drawer overlays the chat. Check focus and long paths at the 700 × 500 minimum, high DPI and 200% zoom. Folder and clash panels have Escape listeners. Suppress them while busy. Stop should expose a visible “Stopping…” state. Smooth scrolling should preserve the reader's position. Frame pacing and high-DPI clipping remain unmeasured.

## 3. Quick wins vs. deep refactors

### Under 15 minutes each, excluding review and the complete test run

**Strict input types.** In `backend/api/schemas.py` replace each `confirm: bool` with `confirm: StrictBool`. StrictBool is already imported. Keep `if not body.confirm` checks. Test string, numeric, null, missing, false and true inputs.

**Conservative settings and cleanup.** In `SettingsStore.get` retain defaults only for absent rows. The snippet is for optional features. Add an unavailable-state notification separately. In `plan_cleanup` apply the second guard inside the backup loop after the age test.

```python
except sqlite3.Error:
    return False
if row is None:
    return spec.default
return row["value"] == "1"
```

```python
# Before iterating backups
references_incomplete = bool(errors) or any(r.damaged for r in runs)
# Inside the backup loop
if references_incomplete or path.name.lower() in needed:
    protected += 1
    continue
```

**One undo snapshot.** Add this method to Assistant, reuse the metadata formatter in undo_entries, and return `assistant.undo_snapshot()` inside the GET route's existing exclusive block. This removes one full scan. The separate stale-confirmation fix below is still needed.

```python
def undo_snapshot(self):
    entries = self._undo_entries()
    return {
        "steps": [describe_step(s) for s in entries[0].steps] if entries else [],
        "entries": [
            {"run_id": e.run_id, "started_at": e.started_at, "title": e.title,
             "steps": len(e.steps), "partial": e.partial}
            for e in entries
        ],
    }
```

**Buttons and motion.** Apply only to filled primary controls to avoid reducing contrast on unrelated accent text. The proposed normal fill gives white text 5.74 to 1. For scrollIntoView, select `behavior: "auto"` when the media query matches.

```css
button.primary, .btn.primary { background: #495bcd; }
button.primary:hover:not(:disabled), .btn.primary:hover:not(:disabled) {
  background: #4050ba;
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
```

**Bootstrap and polling.** Add a catch to the token promise that exits the starting phase and offers retry. Replace the progress interval with a single outstanding request. Add AbortSignal support to api.js for hung requests.

```jsx
useEffect(() => {
  if (!busy) { setProgress(null); return; }
  let disposed = false;
  let timer;
  async function poll() {
    try {
      const p = await api.getProgress();
      if (!disposed) setProgress(p.running && p.tasks.length ? p : null);
    } catch {
      if (!disposed) setProgress(null);
    } finally {
      if (!disposed) timer = setTimeout(poll, 500);
    }
  }
  timer = setTimeout(poll, 500);
  return () => { disposed = true; clearTimeout(timer); };
}, [busy]);
```

### Larger changes, in release order

**A. Exact consent and idempotent recovery.** Add the revision below to the same GET snapshot, send it and run_id from the dialog, and reject a missing or stale pair before running any step. Return a distinct “preview changed” detail for 409 and handle it in api.js, which currently translates every 409 into “busy”. Keep validation and execution under one lock. Do not call undo_last again to rediscover the top entry. Factor an undo_entry(entry) method that executes this verified entry and persists its results.

```python
import hashlib
import json
from pydantic import Field, StrictBool

class UndoIn(_Body):
    confirm: StrictBool
    run_id: str = Field(min_length=1, max_length=200)
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")

def revision(entry):
    payload = json.dumps([entry.run_id, entry.steps], sort_keys=True,
                         separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode()).hexdigest()

# Inside the exclusive POST route after checking confirm
entries = assistant._undo_entries()
if (not entries or entries[0].run_id != body.run_id
        or revision(entries[0]) != body.revision):
    raise HTTPException(409, "Undo preview changed. Review the latest change.")
```

The revision covers the journal snapshot. The disk object needs a separate check. Capture `(st_dev, st_ino, st_size, st_mtime_ns)` from a fresh stat on supported local volumes. Refuse automatic removal if identity is unavailable or changed. Use a content digest for bounded edits and recheck at the operation boundary. For interrupted creates where only existence is known, classify as uncertain and offer inspection. For strong race resistance, use OS-supported handle-based identity and mutation where available. Track outcomes by original step index so equal-looking operations remain distinct.

**B. Reliable state transitions.** Persist started → before → after → finished plus explicit review-required and undo states. Under interruption, exclude resolved steps from the next preview. Any after-write failure must suppress a normal finish. Keep uncertain changes visible even after restart. Build a lightweight SQLite lookup index from durable events, safely rebuild on mismatch and keep backup protection independent of the ten visible undo rows. Keep pure read-only requests out of the undo journal. Rotate legacy sensitive records only after the user elects cleanup and recovery references are checked.

**C. Redact records at the serialization boundary.** Keep the full operation for execution and the approval digest. Use this separate serializer in both FileJournal.start and before. Teach recovery descriptions to display action, path and counts without trying to recover missing literals. Inspect free-form output and error strings separately. Ensure the history setting explains that safety backups retain prior file content.

```python
def journal_operation(op):
    record = op.to_dict()
    detail = record["detail"]
    record["detail"] = {
        key: detail[key] for key in
        ("operation", "occurrences", "fingerprint", "existing", "replaced_by")
        if key in detail
    }
    return record
```

**D. Execution lifecycle and scale.** Allocate a fresh Event when accepting each command under the API gate, before calling handle, choose, resolve_clash or approve. Never clear it in _run. Send a request ID for cancellation. Consult the event before each scan batch and tool call. Allow time for an in-flight atomic change to finish. Keep the worker independent of React. Build a read-only result path using the first Prepared.reads only for an explicitly read-only task set. Share result formatting with execute. Maintain approval revalidation for mixed plans. Benchmark again with 1,000 and 10,000 journals, deep and wide trees, and 100 consecutive messages. Watch p95, private commit, handles and user-visible paint time.

## 4. Missing test cases

The executable cases are in [test_audit.py](test_audit.py). They only use temporary data. Run from the project root. The audit file is deliberately outside the default pytest paths. It returns a nonzero status while findings remain open.

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider docs/audit/test_audit.py
.\.venv\Scripts\python.exe -B -m pytest -q docs/audit/test_audit.py -k shipped
.\.venv\Scripts\python.exe -B -m pytest -q
npm.cmd --prefix frontend test
```

| Audit cases | Current result | Acceptance condition |
|---|---|---|
| Shipped model over HTTP | 12 passed | Correct artifact, path, content or dispatch after authorization |
| Windows lock, rejected deletion, missing source, malformed input | 4 passed | No unintended change |
| Four confirmation schemas | 4 failed | Only actual JSON booleans accepted |
| Stale undo, recovery replay, replaced empty file, replaced rename source | 4 failed | Original identity and preview remain binding |
| Cancellation, denied scan, duplicate read scan | 3 failed | Respect Stop, report incomplete access, read once |
| Journal payload, history off, preference failure | 3 failed | Avoid unnecessary content retention on disk |
| Undo horizon, malformed nested fields, lost after event, orphan backup | 4 failed | Preserve recoverability under load and storage errors |

Add follow-up Vitest coverage for late progress completion, unknown approval outcomes, New chat memory boundaries and focus restoration. Add an integration test with a paused worker and simultaneous progress, cancel and second command requests. Use an actual cross-volume test machine for interrupted transfers and a supervised power-loss test on throwaway volumes. Keep the originally passing tests as regression controls.
