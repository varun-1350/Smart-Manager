# Everyday language review · 16 December 2026

This is the original baseline. See the [retest and current limitations](NLP-RETEST.md) for the updated build.

[All 100 cases and observed results](EVERYDAY-RESULTS.md) · [Reproducible test script](../scripts/everyday_commands.py)

## What the results mean

56 responses matched expectations, including safe refusals and correct previews. 25 clearly missed the request. 19 need review, including clarification, ambiguous scope, and unsupported features. These are manual judgments on a deliberately difficult set. They do not estimate production accuracy. The earlier 91.25% figure counted intent labels and refusals. This review also checks which files were selected and whether an action was appropriate.

Run `python -m scripts.everyday_commands` with the project's dependencies. Each scenario uses the saved classifier and Assistant.handle with a fresh local folder tree and a fixed date. Seven scenarios have two turns. The script prints the final response or proposed operations. It simulates opening files and copying paths, allows real creation inside the temporary tree, and never approves a preview. It does not exercise WebView rendering, GUI undo or the deep-search button. All examples refer to synthetic data.

The 25 mismatches include **three immediate folder creations** (42, 87, 99), **eight inappropriate or overbroad approval previews** (55, 57, 58, 62, 63, 80, 91, 98) and **14 incorrect read results**. The approval step still protected files in all eight preview cases.

## Fix order and acceptance criteria

1. **Distinguish questions from commands before building a plan.** In `backend/nlp/pipeline.py`, detect instructional and hypothetical frames on unquoted text before splitting clauses. Handle “how do I”, “show me how to”, “what would happen if” and “explain how to” with local help or clarification. Keep polite commands such as “could you open notes.txt” working. Cases 55, 57, 98 and 99 should yield no operations. In 99 verify that Receipts does not exist on disk.
2. **Require every restriction to survive planning.** Add typed constraints to `backend/nlp/result.py` and track consumed phrases in `entity_extractor.py`. Validate them in `backend/planner/builder.py` for explicit and implicit searches. When a requested constraint cannot be applied, ask for clarification before scanning or preparing changes. Cover exclusions, size, duplicates, recursion, time units, conditional actions and file-content searches. Keep quoted text and literal filenames out of this check. For case 58 the only valid top-level deletion candidate is guide.pdf. For case 80 there are zero duplicates. Until supported, neither command should offer approval.
3. **Preserve exact extensions.** `_FILE_TYPE_WORDS` collapses PNG and JPG into image. `backend/tools/filesystem/scan.py` then expands image to seven extensions. Carry a separate exact-extension set through the planner and scanner. Case 62 must select only map.png. Case 11 must still select both images. Add matching negative tests for move and delete.
4. **Parse multiword names as spans.** The unquoted branch of `_NAMED` stops at whitespace. For folder creation, consume the name until a recognized location or clause boundary, preserving case. Ask when ambiguous. Cases 42, 86 and 87 should all create exactly Project Alpha. Use double quotes around names today.
5. **Keep the previous result set available.** `backend/services/context.py` remembers individual paths and a single subject. Store a short-lived ordered list of result IDs and their source scope. In cases 71, 72 and 95, resolve “largest” and “them” against those four PDFs. If expired or incomplete, ask. Revalidate each path before proposing any change. Never silently rescan Downloads in place of that set.
6. **Improve training after fixing selection.** Add held-out pairs for “show me” versus “find”, short queries, and typo recovery for read-only verbs. Keep help questions separate from commands. Split by paraphrase family so near-identical templates cannot inflate the score. Retain stricter mutation thresholds. Track exact target-set match, unexpected side effects, overbroad previews and unnecessary clarification separately in `backend/nlp/training/evaluate.py`. Require zero unwanted writes and overbroad previews on safety cases before release.

## Wording that worked in this build

- Use `create a folder named "Project Alpha" in Downloads` to keep the full name.
- Use `find the two newest PDFs in Downloads` for ranked results.
- Use `find PDFs in Downloads then sort them by size` as one request.
- Use `list PDFs in Downloads` for the top level. Use `find PDFs in Downloads` for nested folders.
- Prefer explicit filenames for changes. Inspect every proposed path. Avoid relying on exclusions, duplicate detection, exact image formats or size limits until those checks are implemented.
