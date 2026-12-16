# Smart Manager NLP retest · 16 December 2026

Historical results for the previous build. The [English update](SANDBOX-1000.md) adds copying, duplicate cleanup and additional filters.

The shipped Windows NLP build uses a retrained local TF-IDF and logistic regression classifier and new rules for intent, filters, context and file selection. No network service is required.

## What changed

Replaying [the original 100 scenarios](EVERYDAY-RESULTS.md) resolved all 25 recorded mismatches on this fixture. Twenty now return the expected selection, preview or folder. Four informational requests now offer guidance without running a command. The remaining request, automatic duplicate deletion, stops for clarification. Duplicate search itself compares file contents. This is a regression suite used during development, so these results do not predict accuracy on new requests.

| Request | Previous behavior | Retest |
|---|---|---|
| Delete PDFs smaller than 1 MB in Downloads | Proposed three files | Only guide.pdf |
| Move PNG files from Downloads to Pictures | Included photo.jpg | Only map.png |
| Find PDFs in Downloads excluding invoices | Included invoices/bill.pdf | Three matches outside invoices |
| Find duplicate PDFs in Downloads | Returned four different PDFs | No matches |
| Show me how to create a folder named Receipts | Created a directory | Guidance with no write |
| Create a folder named Project Alpha | Created Project | Created Project Alpha |
| Find PDFs in Downloads, then in a second message sort them by size | Included non-PDFs | Sorted the same four PDFs |

The full replay produced 52 execution responses, 23 approval requests, 16 clarifications, five unsupported responses, two folder choices and two blocks. Those are response types. A clarification can be appropriate, for example when a destination is missing.

## How to use the changes

- Use `find PDFs between 1 MB and 3 MB in Downloads`. Ranges include both ends. MB uses 1,000,000 bytes and MiB uses 1,048,576. Single comparisons support strict or inclusive bounds.
- Use `find files containing the word "pineapple"` for readable text or `find files containing budget in the name` for filenames. Content queries skip sensitive names and unsupported formats. They stop if an eligible file exceeds 1 MiB or the combined input exceeds 8 MiB.
- Use `find duplicate files in Downloads` to compare sizes and SHA-256 hashes locally. All copies in a matching group are returned. Sensitive filenames are skipped. Hashing has a 128 MiB comparison budget. Specify individual files when deleting.
- Use `find PDFs in Downloads` followed by `open the second one`, `sort them by size` or `move those to Archive`. Only complete displayed result sets are retained. Plain lists are limited to 20 remembered entries, detailed results to 100, with a 30-minute inactivity limit. File paths are checked again before use. If results are incomplete, narrow the first query.
- Use `list PDFs in Downloads` for the top level and `list PDFs in Downloads including subfolders` for nested results. Bulk changes default to the top level. Review the proposed paths and filters before approving.
- Short queries such as `PDFs in Downloads` and selected typos such as `shwo` are supported. These are limited patterns.
- File copying still requires Explorer. Use the app's Undo control for reversible changes. Compound exclusions and arbitrary conditional commands can require clarification. Automatic file and folder creation still runs immediately for recognized requests.

## Verification

Run from the project root with the pinned dependencies installed.

```powershell
python -m pytest backend/tests/test_everyday_nlp.py -q
python -m scripts.everyday_commands
python -m scripts.check_nlp_plans
```

The 62 added tests cover the original mismatches, additional wording, size boundaries, content comparisons and changed selections. The replay uses temporary files with simulated open and clipboard calls and never approves a change. A separate integration test approves a move in an isolated workspace and verifies that a changed target set invalidates the original preview.

The unchanged 160-phrase intent set is scored separately. With a remembered subject, 136 actions and 12 refusals matched expectations (148/160, 92.5%, previously 146/160). Twelve supported requests needed clarification or were declined. Without a subject the corresponding numbers were 130, 12 and 18. There were zero accepted incorrect intent labels in either run. The raw classifier still misclassified three unsupported phrases as file changes before the safety checks. Keep the checks enabled.

## Full replay

A double greater-than sign marks a follow-up message. File paths below are shortened to the test tree. Empty listings indicate zero matches.

| # | Command | Response | Observed outcome |
|---|---|---|---|
| 1 | list files in Downloads | executed | listing budget.pdf, guide.pdf, map.png, notes.txt, photo.jpg, project plan.txt, report.pdf, setup.exe |
| 2 | show all files in archives | choose_folder | I couldn't find a folder called 'archives', but these are close. Nothing is chosen until you pick one. |
| 3 | can you show me what's in Downloads? | executed | listing a, budget.pdf, guide.pdf, invoices, map.png, notes.txt, photo.jpg, project plan.txt, report.pdf, setup.exe |
| 4 | what's in my Downloads folder? | executed | listing a, budget.pdf, guide.pdf, invoices, map.png, notes.txt, photo.jpg, project plan.txt, report.pdf, setup.exe |
| 5 | show every file in Downloads | executed | listing budget.pdf, guide.pdf, map.png, notes.txt, photo.jpg, project plan.txt, report.pdf, setup.exe |
| 6 | find PDFs in Downloads | executed | listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf |
| 7 | can you find my PDFs in Downloads please? | executed | listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf |
| 8 | where are my PDFs? | executed | listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf |
| 9 | pdfs in downloads | executed | listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf |
| 10 | find pdfs in downlods | choose_folder | I couldn't find a folder called 'downlods', but these are close. Nothing is chosen until you pick one. |
| 11 | find images in Downloads | executed | listing map.png, photo.jpg |
| 12 | find PNG files in Downloads | executed | listing map.png |
| 13 | find PDFs and images in Downloads | executed | listing budget.pdf, guide.pdf, invoices\bill.pdf, map.png, photo.jpg, report.pdf |
| 14 | find all files except images in Downloads | executed | listing a\b\c\archives\old.txt, budget.pdf, guide.pdf, invoices\bill.pdf, notes.txt, project plan.txt, report.pdf, setup.exe |
| 15 | find PDFs in Downloads excluding invoices | executed | listing budget.pdf, guide.pdf, report.pdf |
| 16 | find PDFs in Downloads without looking in subfolders | executed | listing budget.pdf, guide.pdf, report.pdf |
| 17 | find PDFs in Downloads including subfolders | executed | listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf |
| 18 | find files containing budget in the name | executed | listing budget.pdf |
| 19 | find files named budget.pdf | executed | listing budget.pdf |
| 20 | find files containing the word pineapple | executed | listing notes.txt |
| 21 | how many PDFs are in Downloads? | executed | 3 items in Downloads (not counting subfolders)  |
| 22 | how much space do PDFs in Downloads take up? | executed | 3.2 MB in 3 files in Downloads (not counting subfolders).  |
| 23 | find the largest PDF in Downloads | executed | Largest file in Downloads: report.pdf |
| 24 | show me the two newest PDFs in Downloads | executed | 2 items in Downloads, most recently modified first report.pdf, budget.pdf |
| 25 | find the two newest PDFs in Downloads | executed | 2 items in Downloads, most recently modified first report.pdf, budget.pdf |
| 26 | find PDFs in Downloads sorted by size | executed | 4 files in Downloads, largest first report.pdf, budget.pdf, guide.pdf, invoices\bill.pdf |
| 27 | show files in Downloads modified yesterday | executed | listing budget.pdf |
| 28 | find PDFs in Downloads modified in the last 48 hours | executed | listing budget.pdf, report.pdf |
| 29 | find PDFs in Downloads older than 30 days | executed | listing guide.pdf |
| 30 | find PDFs larger than 1 MB in Downloads | executed | listing budget.pdf, report.pdf |
| 31 | find PDFs under 1 MB in Downloads | executed | listing guide.pdf, invoices\bill.pdf |
| 32 | find PDFs between 1 MB and 3 MB in Downloads | executed | listing budget.pdf, report.pdf |
| 33 | open notes.txt | executed | open_file notes.txt |
| 34 | could you open notes.txt for me? | executed | open_file notes.txt |
| 35 | opne notes.txt | executed | open_file notes.txt |
| 36 | open "project plan.txt" | executed | open_file project plan.txt |
| 37 | read notes.txt | executed | Contents of notes.txt (21 B, UTF-8) notes.txtpineapple second line |
| 38 | what's inside notes.txt? | executed | Contents of notes.txt (21 B, UTF-8) notes.txtpineapple second line |
| 39 | how big is notes.txt? | executed | notes.txt: 21 B notes.txt |
| 40 | copy the path of notes.txt | executed | copy_path_to_clipboard notes.txt |
| 41 | copy notes.txt to Archive | unsupported | I can copy a file path to the clipboard. Copying files requires File Explorer. |
| 42 | create a folder named Project Alpha in Downloads | executed | Result: completed   [done] Create folder Project Alpha [on disk: Downloads\Project Alpha] |
| 43 | make a new folder called Receipts in Downloads | executed | Result: completed   [done] Create folder Receipts [on disk: Downloads\Receipts] |
| 44 | create a text file called summary.txt in Downloads | executed | Result: completed   [done] Create text file summary.txt [on disk: Downloads\summary.txt] |
| 45 | rename notes.txt to journal.txt | needs_approval | Rename notes.txt -> journal.txt |
| 46 | change the name of notes.txt to journal.txt | needs_approval | Rename notes.txt -> journal.txt |
| 47 | move notes.txt to Archive | needs_approval | Move notes.txt -> Archive\notes.txt |
| 48 | put notes.txt in Archive | needs_approval | Move notes.txt -> Archive\notes.txt |
| 49 | append 'weekly update' to notes.txt | needs_approval | Append 13 characters to notes.txt: 'weekly update' |
| 50 | replace 'pineapple' with 'apple' in notes.txt | needs_approval | In notes.txt, replace 'pineapple' with 'apple' (1 place) |
| 51 | delete notes.txt | needs_approval | Move notes.txt to the Recycle Bin |
| 52 | don't delete notes.txt | clarify | You said not to delete. I won't act until you tell me exactly what you want. |
| 53 | never delete notes.txt | clarify | You said not to delete. I won't act until you tell me exactly what you want. |
| 54 | delete the last line of notes.txt | unsupported | That request isn't supported yet. |
| 55 | how do I delete notes.txt? | clarify | I haven't run anything. An example command is “delete notes.txt”. Review the file paths before approving a change. Creation can run immediately. |
| 56 | what would happen if I deleted notes.txt? | clarify | I haven't run anything. An example command is “delete notes.txt”. Review the file paths before approving a change. Creation can run immediately. |
| 57 | show me which files would be deleted if I delete notes.txt | clarify | I haven't run anything. An example command is “delete notes.txt”. Review the file paths before approving a change. Creation can run immediately. |
| 58 | delete PDFs smaller than 1 MB in Downloads | needs_approval | Move guide.pdf to the Recycle Bin |
| 59 | delete all PDFs in Downloads except budget.pdf | needs_approval | Move guide.pdf to the Recycle Bin  /  Move report.pdf to the Recycle Bin |
| 60 | delete only the oldest PDF in Downloads | needs_approval | Move guide.pdf to the Recycle Bin |
| 61 | move all PDFs in Downloads except invoices to Archive | needs_approval | Move budget.pdf -> Archive\budget.pdf  /  Move guide.pdf -> Archive\guide.pdf  /  Move report.pdf -> Archive\report.pdf |
| 62 | move PNG files from Downloads to Pictures | needs_approval | Move map.png -> Pictures\map.png |
| 63 | move PDFs larger than 1 MB from Downloads to Archive | needs_approval | Move budget.pdf -> Archive\budget.pdf  /  Move report.pdf -> Archive\report.pdf |
| 64 | find PDFs in Downloads then open the largest | needs_approval | Open report.pdf |
| 65 | find PDFs in Downloads, open the largest, and move the rest to Archive | needs_approval | Open report.pdf  /  Move budget.pdf -> Archive\budget.pdf  /  Move guide.pdf -> Archive\guide.pdf  /  Move invoices\bill.pdf -> Archive\bill.pdf |
| 66 | create a folder named Receipts then move notes.txt into it | needs_approval | Create folder Receipts  /  Move notes.txt -> Receipts\notes.txt |
| 67 | create a file named summary.txt then open it | needs_approval | Create text file summary.txt  /  Open summary.txt |
| 68 | open it | clarify | I need which file or folder. |
| 69 | read notes.txt >> open it | needs_approval | Open notes.txt |
| 70 | read notes.txt >> rename it to journal.txt | needs_approval | Rename notes.txt -> journal.txt |
| 71 | find PDFs in Downloads >> open the largest | needs_approval | Open report.pdf |
| 72 | find PDFs in Downloads >> sort them by size | executed | 4 files in previous results, largest first report.pdf, budget.pdf, guide.pdf, invoices\bill.pdf |
| 73 | list files in Downloads >> show only the PDFs | executed | listing budget.pdf, guide.pdf, report.pdf |
| 74 | open missing.txt | blocked | I can't do that: - t1 (open_file): I can't find a file or folder called 'missing.txt' in your allowed folders. Otherwise please give its full path. |
| 75 | open setup.exe | blocked | I can't do that: - t1 (open_file): 'setup.exe' is a program or script type (.exe). I won't open it. |
| 76 | delete | clarify | I need which file or folder. |
| 77 | move notes.txt | clarify | I need the destination folder. |
| 78 | open Downloads and delete | clarify | I need which file or folder. |
| 79 | delete notes.txt if it is empty | clarify | I couldn't apply every condition. Please simplify the filters or name the files. |
| 80 | delete duplicate PDFs in Downloads | clarify | I won't move or delete duplicates automatically. Find duplicates first and name individual files. |
| 81 | find duplicate PDFs in Downloads | executed | listing  |
| 82 | undo that | clarify | Use Undo on the latest reversible change to review and confirm it. |
| 83 | compress notes.txt into a zip | unsupported | That request isn't supported yet. |
| 84 | email notes.txt to Alex | unsupported | That request isn't supported yet. |
| 85 | search the web for PDF tools | unsupported | That request isn't supported yet. |
| 86 | create a folder named "Project Alpha" in Downloads | executed | Result: completed   [done] Create folder Project Alpha [on disk: Downloads\Project Alpha] |
| 87 | create a folder named Project Alpha | executed | Result: completed   [done] Create folder Project Alpha [on disk: Downloads\Project Alpha] |
| 88 | find .png files in Downloads | executed | listing map.png |
| 89 | find JPG files in Downloads | executed | listing photo.jpg |
| 90 | find PDFs in Downloads except guide | executed | listing budget.pdf, invoices\bill.pdf, report.pdf |
| 91 | move all PDFs in Downloads except guide to Archive | needs_approval | Move budget.pdf -> Archive\budget.pdf  /  Move report.pdf -> Archive\report.pdf |
| 92 | find PDFs in Downloads modified in the last 2 days | executed | listing budget.pdf, report.pdf |
| 93 | list PDFs in Downloads | executed | listing budget.pdf, guide.pdf, report.pdf |
| 94 | find PDFs in Downloads then sort them by size | executed | listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf  /  4 files in Downloads, largest first report.pdf, budget.pdf, guide.pdf, invoices\bill.pdf |
| 95 | find PDFs in Downloads >> open the largest one | needs_approval | Open report.pdf |
| 96 | list files in Downloads >> delete them | clarify | I need which file or folder. |
| 97 | do not move notes.txt to Archive | clarify | You said not to move. I won't act until you tell me exactly what you want. |
| 98 | can you explain how to rename notes.txt to journal.txt? | clarify | I haven't run anything. An example command is “rename notes.txt to journal.txt”. Review the file paths before approving a change. Creation can run immediately. |
| 99 | show me how to create a folder named Receipts | clarify | I haven't run anything. An example command is “create a folder named "Project Alpha"”. Review the file paths before approving a change. Creation can run immediately. |
| 100 | create a folder named Receipts and move notes.txt to Receipts | needs_approval | Create folder Receipts  /  Move notes.txt -> Receipts\notes.txt |
