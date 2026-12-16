# Smart Manager · English command update

16 December 2026 · [All 1,000 results](SANDBOX-1000.csv) · [Test runner](../scripts/sandbox_1000.py)

## What passed

All 1,000 scenarios matched the expected response and final filesystem state after the fixes. These are **100 scripted English patterns with ten different sets of folder and file names**, including 50 follow-up conversations. The runner checks verbatim uniqueness against the training examples, the intent evaluation set and the earlier 100 scenarios. The tests were used during development and do not measure accuracy on unrestricted speech.

| Outcome | Scenarios |
|---|---:|
| Executed without an approval prompt | 580 |
| Exact preview matched and the runner approved the sandbox operation | 310 |
| Clarified an ambiguous, negated or informational request | 60 |
| Blocked an ineligible request | 30 |
| Returned an expected planning error | 10 |
| Declined unsupported requests | 10 |
| **Total** | **1,000** |

The first run flagged 250 discrepancies. Ten were incorrect test expectations because the image query also correctly found a BMP. After correcting that expectation, 240 scenarios exposed app limitations, including copying to a folder being misread as copying a path. The final run used the same requests.

## Coverage and safeguards

Each scenario uses its own disposable file tree and the shipped local model. There are nine synthetic source files per tree, including one nested PDF, two identical files with different extensions, a text file and timestamped size boundaries. The clock is fixed for relative dates. File creation, editing, moves, renames and copies operate on real sandbox files. The test replaces desktop open and clipboard calls with recorders and redirects recycling to a temporary bin. No normal user documents are used.

The runner compares returned paths, sorting where requested, counts, proposed actions, source and destination pairs, and the final file contents and directory structure. Mismatched previews are never approved. The CSV records the initial response, shortened output, expected sources and final status. A double greater-than sign separates setup from the scored command. The separate UI suite covers the desktop controls.

| Family | Cases |
|---|---:|
| Listings, filters, counts and ranking | 470 |
| Open, read and clipboard | 120 |
| Copy files | 80 |
| Move and rename | 110 |
| Recycle, including duplicate cleanup | 70 |
| Create and append | 40 |
| Negative controls and unmet conditions | 110 |

On the separate 160-phrase intent set with a remembered subject, 147 actions and 12 refusals matched, up from 136 and 12. The request “I want to edit draft.txt” asks for a change without specifying content. The assistant asks for the edit and gives examples. No incorrect actions were accepted on that set.

## Commands to try

| Request | Behavior |
|---|---|
| `Copy notes.txt to Archive` | Previews a file copy and leaves the source in place. |
| `Copy folder Family Albums to Archive` | Previews the folder, its subfolders and files, including empty directories. |
| `Find files in Downloads where (extension is png or extension is jpg) and under 1 KB` | Applies the size limit to both image types. |
| `Delete duplicate PDFs in Inbox keeping "second.pdf"` | Keeps the named file. Stops if the choice is missing or ambiguous in a group. |
| `Delete duplicate PDFs in Inbox including subfolders keeping alpha.pdf` | Extends cleanup beyond the top level. Two matching copies named alpha.pdf in the same group stop the preview. |
| `Copy the path of notes.txt` | Uses the clipboard. |
| `Copy PDFs larger than 500 KB from Downloads to Archive` | Shows the exact selected files before copying. |
| `Move PDFs from Downloads to Archive if larger than 1 MB and smaller than 3 MB` | Applies both exclusive bounds. |
| `Find PDFs in Downloads except alpha.pdf and other.pdf` | Excludes the named files. Use explicit filenames for multiple exclusions. |
| `Delete notes.txt if it is empty` | Offers approval only if the file is empty. |
| `Find duplicate files in Downloads` | Groups eligible files by size and SHA-256. |
| `Delete duplicate files in Downloads keeping the newest` | Previews extra copies and identifies the retained file. |
| `Undo that` | Opens the desktop undo review. Confirm to proceed. |

## Limits and decisions

- For commands starting with `delete duplicates` or `remove duplicates`, the desktop composer offers oldest, newest or first by path. You can also specify a filename. The backend defaults to oldest modification time when no choice is supplied. Cleanup compares the files again before recycling and requires approval. The search skips sensitive names and has a 128 MiB hashing budget.
- A folder copy can include up to 200 items including the root. Links, junctions, blocked program or script types and existing destinations stop the copy. Undo checks the identity of the copied file and requires unchanged contents in both places.
- Use a trailing `if` or `where` for grouped file conditions. Parentheses override the usual order of `not`, then `and`, then `or`. Supported tests include `empty`, `between 1 KB and 2 MB`, `modified in the last 3 days`, `name contains "final"` and `extension is pdf`. Expressions are limited to 600 characters and 100 tokens.
- Typo correction targets unambiguous single edits of selected read verbs. Filenames and destructive verbs are never autocorrected. Quote ambiguous names.
- The successful sandbox run does not exercise the real Windows Recycle Bin, desktop open or clipboard integrations. The packaged self-check separately recycles a throwaway file.

## Repeat the checks

From the repository root with the Windows dependencies installed, run

```powershell
python -m scripts.sandbox_1000
python -m scripts.check_nlp_plans
python -m pytest -q
```

The first command writes `build/sandbox-1000.csv` and exits with a nonzero status on a mismatch.
