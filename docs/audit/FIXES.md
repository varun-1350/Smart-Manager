# Smart Manager audit follow-up

15 December 2026 · Windows x64 · source and packaged application

The [original audit](README.md) is a historical baseline. Its 34 acceptance cases now pass. The [audit suite](test_audit.py) now has 39 cases and runs with the default pytest command. The clean Windows build passed 837 Python tests and 71 frontend tests. A final frontend run including the additional late-progress regression passed all 72 tests. Both packaged variants passed their self-checks.

## Changes by original finding

| Audit row | Implementation | Verification or remaining boundary |
|---|---|---|
| 1 · Consent | The client returns the run ID and remaining-step revision. The API checks both under the command gate and rejects a stale request with 409. | The regression creates a second folder between preview and confirmation and verifies it survives. |
| 2 · File identity | Preparation binds source identity, size and nanosecond modification time. Edits also bind a content hash. Dispatch rechecks the fingerprint. Undo checks the affected object's identity. | Replacement tests pass. Legacy move and create records without reliable identity are excluded from automatic undo. Path-based operations still have a narrow interval between final check and OS call. |
| 3 · Recovery replay | Ordinary and interrupted undo share the same resolved-step filtering. Journal entries carry step indices. Completed and manual steps are excluded, failures remain retryable. | An already undone file recreated at the same path is excluded. A verified edit restoration can carry forward the original identity for a previous create. |
| 4 · Lost journal writes | A failed after-event halts remaining work and leaves the run incomplete. Undo records an intent before each step and persists its result before continuing. | Simulated storage failure no longer hides the affected run. A missing undo result requires manual review. |
| 5 · Stop | The frontend sends per-command IDs. The server allocates cancellation before planning and checks scans, hashes and tool boundaries. | A paused HTTP request accepts progress and matching cancellation, rejects a stale ID and rejects a second command. OS calls already in progress can still take time. |
| 6 · Journal privacy | Start and before records whitelist edit metadata and omit the literal change. Settings explain backup retention. | With history off, a marker was absent from new journal records and the history table. Existing records and original-content backups were preserved. |
| 7 · Preferences | Database errors disable optional features. History reports a failed setting read instead of persisting the request. | Invalid and unavailable preference tests pass. |
| 8 · Backup retention | Missing journal information blocks backup cleanup. All eligible changes within the undo period contribute protection, including entries below the visible ten. | Cleanup tests cover damaged records, interrupted work and old reused backups. |
| 9 · Search | Root errors propagate. Child access errors mark results incomplete and block conclusions from partial data. | Permission failure no longer produces a successful empty listing. |
| 10 · Record validation | The parser validates nested paths, checksums, identities and statuses. Recovery isolates per-run inspection failures. | Damaged records are reported alongside readable runs. |
| 11 · Strict confirmation | All four confirmation schemas require real booleans. | String confirmations fail validation. |
| 12 · Undo horizon | Pure reads produce no new safety journal. Undo examines eligible runs before applying the ten-entry limit. | A change remains available after 201 newer empty journals. |
| 13 · Duplicate read | The engine reuses the initial prepared snapshot only for entirely read-only plans. | One listing invokes one scan. Mixed plans still undergo fresh checks. |
| 14 · Startup I/O | One undo snapshot provides both steps and metadata. A bounded in-memory journal index reuses small records. Desktop cleanup runs after the first snapshot. | Directory enumeration remains linear. Large records bypass the cache. Timings below. |
| 15 · Large folders | Scans stream entries. The resolver checks time within a directory and bounds stored names. | Search limits and ambiguous-folder tests pass. |
| 16 · Unknown approval | The API keeps the last ten completed approvals in memory. The client queries by turn instead of repeating a lost submission. | Vitest verifies one approval POST. Restart or eviction can require checking history and recovery. |
| 17 · New chat | A gated reset clears conversation context, cached approval results, draft, recall and transcript. | Saved history and remembered folder preferences remain independent. |
| 18 · Rendering | The chat keeps recent cards plus pending approvals. Older content is retained as text for Copy chat. Progress requests run sequentially and abort on cleanup. | Scrolling respects the reader's position. Copied transcript size still grows with conversation length until New chat. |
| 19 · Availability | Bridge failure offers retry. Undo and settings sections report unavailability. | Desktop bridge rejection and API errors have frontend coverage. |
| 20 · Persistence | Staged writes, checksum validation and flushing protect new backups and restores. | Windows sharing lock, changed files, replacement objects and damaged backups are covered. |
| 21 · Training | Staged JSON, a checksum manifest published last and verified model replacement prevent silent use of a partially generated training pair. | Generated, trained and reloaded in an isolated copy. An interrupted pair may require regeneration. The production model was not replaced. |
| 22 · Lifecycle | The WebView paints a starting screen while the backend loads. Shutdown closes admission, requests cancellation and drains active work before joining the server. | Opened the packaged welcome screen and observed clean process exit. |
| 23 · Logging | The packaged startup log prints the root count. | The sandbox launch logged only the count for configured folders. |
| 24 · Cleanup preview | A five-minute revision binds candidate paths, identities, sizes, modification times and age threshold. Execution rechecks the plan and individual files. | A newly eligible backup invalidates an existing preview. |
| 25 · Accessibility | Darker primary fills, reduced motion, focused Close, Escape, busy guards and focus restoration. | Keyboard dismissal and initial focus have Vitest coverage. High-DPI and screen-reader testing remain manual. |
| 26 · NLP | Speech requests are declined. Shipped-model and retrained-model checks run alongside HTTP command tests. | On 160 evaluation phrases, 134 supported classifications were correct, 12 unsupported requests were refused and 14 needed clarification. Zero wrong read-only or mutating classifications after pipeline checks. The raw classifier can still guess incorrectly. |
| 27 · Duplicate code | Removed the unused security copy of the text reader. Eligibility and reading stay in their respective modules. | Filesystem, security and packaging tests pass. |
| 28 · Distribution | Pinned Windows dependencies, generated profiling sandbox, reduced test imports and optional portable packaging. | Installed in a clean environment and ran pip check. Per user instruction, Git tracking is unchanged. The cleanup script was run only in preview mode. |

## Local performance

Medians in milliseconds, 20 calls per operation. The [profile](profile_local.py) uses temporary folders and FastAPI TestClient. These samples include normal machine load and are not release guarantees.

| Operation | Audit | Follow-up |
|---|---:|---:|
| List one file | 11.99 | 8.75 |
| Create a folder | 25.83 | 17.34 |
| Find PDFs in a tree with 2,000 added files | 42.12 | 18.45 |
| Undo preview with 1,000 extra journals | 40.70 | 16.38 |
| Recovery with 1,000 extra journals | 97.10 | 18.65 |

The first WebView process appeared after 1.14 seconds in the updated folder build, compared with 2.59 seconds in the audit. This measures browser startup, not readiness to execute a command. The profiler held 350 handles from the first response through completion. A sustained soak test, real power loss and physical cross-volume interruption were not simulated.

## Reproduction

```powershell
python -m pip install -r requirements-windows.lock
python -m pip check
python -B -m pytest -q -p no:cacheprovider
python -B -m docs.audit.profile_local
npm.cmd --prefix frontend test
.\scripts\build.ps1 -Portable
.\scripts\untrack_venv.ps1
```

The last command previews the .venv count without staging changes. Each packaged self-check sends one throwaway test file to the Windows Recycle Bin.
