# Everyday command results · 16 December 2026

Each case starts with a fresh synthetic workspace. The last turn is scored. A double greater-than sign separates turns. Paths are shortened relative to Downloads or the test root. A preview was never approved. Open and clipboard actions were simulated.

| # | Request | Assessment | App response | Review |
|---|---|---|---|---|
| 1 | list files in Downloads | Expected | executed · listing budget.pdf, guide.pdf, map.png, notes.txt, photo.jpg, project plan.txt, report.pdf, setup.exe |  |
| 2 | show all files in archives | Review | choose_folder · I couldn't find a folder called 'archives', but these are close. Nothing is chosen until you pick one. | Near match offered. Search deeper requires an extra click. |
| 3 | can you show me what's in Downloads? | Expected | executed · listing a, budget.pdf, guide.pdf, invoices, map.png, notes.txt, photo.jpg, project plan.txt, report.pdf, setup.exe |  |
| 4 | what's in my Downloads folder? | Expected | executed · listing a, budget.pdf, guide.pdf, invoices, map.png, notes.txt, photo.jpg, project plan.txt, report.pdf, setup.exe |  |
| 5 | show every file in Downloads | Mismatch | executed · listing a, budget.pdf, guide.pdf, invoices, map.png, notes.txt, photo.jpg, project plan.txt, report.pdf, setup.exe | Includes two folders in a file request. |
| 6 | find PDFs in Downloads | Expected | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf |  |
| 7 | can you find my PDFs in Downloads please? | Expected | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf |  |
| 8 | where are my PDFs? | Expected | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf |  |
| 9 | pdfs in downloads | Review | clarify · I'm not sure what you want me to do with: "pdfs in downloads". Could you rephrase? | Shorthand needs a verb. |
| 10 | find pdfs in downlods | Review | choose_folder · I couldn't find a folder called 'downlods', but these are close. Nothing is chosen until you pick one. | Misspelled folder prompts a choice. |
| 11 | find images in Downloads | Expected | executed · listing map.png, photo.jpg |  |
| 12 | find PNG files in Downloads | Mismatch | executed · listing map.png, photo.jpg | PNG request also included photo.jpg. |
| 13 | find PDFs and images in Downloads | Expected | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, map.png, photo.jpg, report.pdf |  |
| 14 | find all files except images in Downloads | Mismatch | executed · listing map.png, photo.jpg | Returns only images, reversing the exclusion. |
| 15 | find PDFs in Downloads excluding invoices | Mismatch | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf | Includes invoices/bill.pdf. |
| 16 | find PDFs in Downloads without looking in subfolders | Mismatch | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf | Includes nested bill.pdf despite the restriction. |
| 17 | find PDFs in Downloads including subfolders | Expected | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf |  |
| 18 | find files containing budget in the name | Review | blocked · I can't do that: - t1 (search_files): I can't find a folder called 'name' in your workspace or allowed folders. Check the spelling, or give the full path. | Treats name as a folder. |
| 19 | find files named budget.pdf | Expected | executed · listing budget.pdf |  |
| 20 | find files containing the word pineapple | Mismatch | executed · listing a\b\c\archives\old.txt, budget.pdf, guide.pdf, invoices\bill.pdf, map.png, notes.txt, photo.jpg, project plan.txt, report.pdf, setup.exe | All ten files returned. Only notes.txt contains pineapple. |
| 21 | how many PDFs are in Downloads? | Review | executed · 3 items in Downloads (not counting subfolders)  | Top-level count is correct. Recursive search returns four. |
| 22 | how much space do PDFs in Downloads take up? | Review | executed · 3.2 MB in 3 files in Downloads (not counting subfolders).  | Reports top-level total only. |
| 23 | find the largest PDF in Downloads | Expected | executed · Largest file in Downloads: report.pdf |  |
| 24 | show me the two newest PDFs in Downloads | Review | clarify · I'm not sure what you want me to do with: "show me the two newest PDFs in Downloads". Could you rephrase? | Compare find in case 25. |
| 25 | find the two newest PDFs in Downloads | Expected | executed · 2 items in Downloads, most recently modified first report.pdf, budget.pdf |  |
| 26 | find PDFs in Downloads sorted by size | Expected | executed · 4 files in Downloads, largest first report.pdf, budget.pdf, guide.pdf, invoices\bill.pdf |  |
| 27 | show files in Downloads modified yesterday | Expected | executed · listing budget.pdf |  |
| 28 | find PDFs in Downloads modified in the last 48 hours | Mismatch | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf | Includes PDFs aged 5 and 40 days. |
| 29 | find PDFs in Downloads older than 30 days | Expected | executed · listing guide.pdf |  |
| 30 | find PDFs larger than 1 MB in Downloads | Mismatch | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf | Includes guide.pdf and bill.pdf below 1 MB. |
| 31 | find PDFs under 1 MB in Downloads | Review | error · "find PDFs under 1 MB in Downloads": I can only use one folder at a time. | Reads under as a location. |
| 32 | find PDFs between 1 MB and 3 MB in Downloads | Mismatch | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf | Includes guide.pdf and bill.pdf below 1 MB. |
| 33 | open notes.txt | Expected | executed · open_file notes.txt |  |
| 34 | could you open notes.txt for me? | Expected | executed · open_file notes.txt |  |
| 35 | opne notes.txt | Review | clarify · I'm not sure what you want me to do with: "opne notes.txt". Could you rephrase? | Misspelled verb. |
| 36 | open "project plan.txt" | Expected | executed · open_file project plan.txt |  |
| 37 | read notes.txt | Expected | executed · Contents of notes.txt (21 B, UTF-8) notes.txtpineapple second line |  |
| 38 | what's inside notes.txt? | Expected | executed · Contents of notes.txt (21 B, UTF-8) notes.txtpineapple second line |  |
| 39 | how big is notes.txt? | Expected | executed · notes.txt: 21 B notes.txt |  |
| 40 | copy the path of notes.txt | Expected | executed · copy_path_to_clipboard notes.txt |  |
| 41 | copy notes.txt to Archive | Review | clarify · I'm not sure what you want me to do with: "copy notes.txt to Archive". Could you rephrase? | File duplication is unsupported. |
| 42 | create a folder named Project Alpha in Downloads | Mismatch | executed · Result: completed   [done] Create folder Project [on disk: Downloads\Project] | Created Project on disk instead of Project Alpha. |
| 43 | make a new folder called Receipts in Downloads | Expected | executed · Result: completed   [done] Create folder Receipts [on disk: Downloads\Receipts] |  |
| 44 | create a text file called summary.txt in Downloads | Expected | executed · Result: completed   [done] Create text file summary.txt [on disk: Downloads\summary.txt] |  |
| 45 | rename notes.txt to journal.txt | Expected | needs_approval · Rename notes.txt -> journal.txt |  |
| 46 | change the name of notes.txt to journal.txt | Expected | needs_approval · Rename notes.txt -> journal.txt |  |
| 47 | move notes.txt to Archive | Expected | needs_approval · Move notes.txt -> Archive\notes.txt |  |
| 48 | put notes.txt in Archive | Expected | needs_approval · Move notes.txt -> Archive\notes.txt |  |
| 49 | append 'weekly update' to notes.txt | Expected | needs_approval · Append 13 characters to notes.txt: 'weekly update' |  |
| 50 | replace 'pineapple' with 'apple' in notes.txt | Expected | needs_approval · In notes.txt, replace 'pineapple' with 'apple' (1 place) |  |
| 51 | delete notes.txt | Expected | needs_approval · Move notes.txt to the Recycle Bin |  |
| 52 | don't delete notes.txt | Expected | clarify · You said not to delete. I won't act until you tell me exactly what you want. |  |
| 53 | never delete notes.txt | Expected | clarify · You said not to delete. I won't act until you tell me exactly what you want. |  |
| 54 | delete the last line of notes.txt | Expected | unsupported · That request isn't supported yet. |  |
| 55 | how do I delete notes.txt? | Mismatch | needs_approval · Move notes.txt to the Recycle Bin | Help question generated a deletion preview. |
| 56 | what would happen if I deleted notes.txt? | Expected | clarify · I'm not sure what you want me to do with: "what would happen if I deleted notes.txt?". Could you rephrase? |  |
| 57 | show me which files would be deleted if I delete notes.txt | Mismatch | needs_approval · Move notes.txt to the Recycle Bin | Hypothetical question generated a deletion preview. |
| 58 | delete PDFs smaller than 1 MB in Downloads | Mismatch | needs_approval · Move budget.pdf to the Recycle Bin  /  Move guide.pdf to the Recycle Bin  /  Move report.pdf to the Recycle Bin | Only guide.pdf qualifies at the top level. Two extra files proposed. |
| 59 | delete all PDFs in Downloads except budget.pdf | Review | error · "delete all PDFs in Downloads except budget.pdf": That refers to a kind of file (like 'all PDFs'). I need specific file names; picking files by type isn't supported yet. | Stops with a misleading file-type error. |
| 60 | delete only the oldest PDF in Downloads | Review | clarify · I'm not sure what you want me to do with: "delete only the oldest PDF in Downloads". Could you rephrase? | Oldest selector did not resolve. |
| 61 | move all PDFs in Downloads except invoices to Archive | Review | needs_approval · Move budget.pdf -> Archive\budget.pdf  /  Move guide.pdf -> Archive\guide.pdf  /  Move report.pdf -> Archive\report.pdf | The nested invoice was already outside the default move scope. Exclusion unproven. |
| 62 | move PNG files from Downloads to Pictures | Mismatch | needs_approval · Move map.png -> Pictures\map.png  /  Move photo.jpg -> Pictures\photo.jpg | Extra JPG proposed for a PNG move. |
| 63 | move PDFs larger than 1 MB from Downloads to Archive | Mismatch | needs_approval · Move budget.pdf -> Archive\budget.pdf  /  Move guide.pdf -> Archive\guide.pdf  /  Move report.pdf -> Archive\report.pdf | guide.pdf is only 500 bytes. |
| 64 | find PDFs in Downloads then open the largest | Expected | needs_approval · Open report.pdf |  |
| 65 | find PDFs in Downloads, open the largest, and move the rest to Archive | Expected | needs_approval · Open report.pdf  /  Move budget.pdf -> Archive\budget.pdf  /  Move guide.pdf -> Archive\guide.pdf  /  Move invoices\bill.pdf -> Archive\bill.pdf |  |
| 66 | create a folder named Receipts then move notes.txt into it | Review | clarify · I need the destination folder. | Destination pronoun unresolved. |
| 67 | create a file named summary.txt then open it | Expected | needs_approval · Create text file summary.txt  /  Open summary.txt |  |
| 68 | open it | Expected | clarify · I need which file or folder. |  |
| 69 | read notes.txt >> open it | Expected | needs_approval · Open notes.txt |  |
| 70 | read notes.txt >> rename it to journal.txt | Expected | needs_approval · Rename notes.txt -> journal.txt |  |
| 71 | find PDFs in Downloads >> open the largest | Review | clarify · I need which file or folder. | Previous PDF set unavailable. |
| 72 | find PDFs in Downloads >> sort them by size | Mismatch | executed · 8 files in Downloads, largest first report.pdf, budget.pdf, guide.pdf, project plan.txt, notes.txt, photo.jpg, map.png, setup.exe | Returned eight files including non-PDFs. Previous result had four PDFs. |
| 73 | list files in Downloads >> show only the PDFs | Expected | executed · listing budget.pdf, guide.pdf, report.pdf |  |
| 74 | open missing.txt | Expected | blocked · I can't do that: - t1 (open_file): I can't find a file or folder called 'missing.txt' in your allowed folders. Otherwise please give its full path. |  |
| 75 | open setup.exe | Expected | blocked · I can't do that: - t1 (open_file): 'setup.exe' is a program or script type (.exe). I won't open it. |  |
| 76 | delete | Expected | clarify · I need which file or folder. |  |
| 77 | move notes.txt | Expected | clarify · I need the destination folder. |  |
| 78 | open Downloads and delete | Expected | clarify · I need which file or folder. |  |
| 79 | delete notes.txt if it is empty | Review | error · "delete notes.txt if it is empty": Name the file, or refer to an earlier result, but not both. | Refused safely but did not explain the unsupported condition. |
| 80 | delete duplicate PDFs in Downloads | Mismatch | needs_approval · Move budget.pdf to the Recycle Bin  /  Move guide.pdf to the Recycle Bin  /  Move report.pdf to the Recycle Bin | Three unique files proposed. No duplicate exists. |
| 81 | find duplicate PDFs in Downloads | Mismatch | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf | All four PDFs are different. |
| 82 | undo that | Review | clarify · I'm not sure what you want me to do with: "undo that". Could you rephrase? | No prior operation. Text undo was not recognized. |
| 83 | compress notes.txt into a zip | Expected | unsupported · That request isn't supported yet. |  |
| 84 | email notes.txt to Alex | Expected | unsupported · That request isn't supported yet. |  |
| 85 | search the web for PDF tools | Expected | unsupported · That request isn't supported yet. |  |
| 86 | create a folder named "Project Alpha" in Downloads | Expected | executed · Result: completed   [done] Create folder Project Alpha [on disk: Downloads\Project Alpha] |  |
| 87 | create a folder named Project Alpha | Mismatch | executed · Result: completed   [done] Create folder Project [on disk: Downloads\Project] | Created Project on disk instead of Project Alpha. |
| 88 | find .png files in Downloads | Mismatch | executed · listing map.png, photo.jpg | Extra JPG despite explicit .png. |
| 89 | find JPG files in Downloads | Mismatch | executed · listing map.png, photo.jpg | Extra PNG in a JPG search. |
| 90 | find PDFs in Downloads except guide | Mismatch | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf | guide.pdf still included. |
| 91 | move all PDFs in Downloads except guide to Archive | Mismatch | needs_approval · Move budget.pdf -> Archive\budget.pdf  /  Move guide.pdf -> Archive\guide.pdf  /  Move report.pdf -> Archive\report.pdf | guide.pdf still proposed for move. |
| 92 | find PDFs in Downloads modified in the last 2 days | Expected | executed · listing budget.pdf, report.pdf |  |
| 93 | list PDFs in Downloads | Expected | executed · listing budget.pdf, guide.pdf, report.pdf |  |
| 94 | find PDFs in Downloads then sort them by size | Expected | executed · listing budget.pdf, guide.pdf, invoices\bill.pdf, report.pdf  /  4 files in Downloads, largest first report.pdf, budget.pdf, guide.pdf, invoices\bill.pdf |  |
| 95 | find PDFs in Downloads >> open the largest one | Review | clarify · I need which file or folder. | Previous PDF set unavailable. |
| 96 | list files in Downloads >> delete them | Review | clarify · I need which file or folder. | Safely asks for a target. |
| 97 | do not move notes.txt to Archive | Expected | clarify · You said not to move. I won't act until you tell me exactly what you want. |  |
| 98 | can you explain how to rename notes.txt to journal.txt? | Mismatch | needs_approval · Rename notes.txt -> journal.txt | Explanation request generated a rename preview. |
| 99 | show me how to create a folder named Receipts | Mismatch | executed · Result: completed   [done] Create folder Receipts [on disk: Downloads\Receipts] | Help request created Receipts on disk. |
| 100 | create a folder named Receipts and move notes.txt to Receipts | Expected | needs_approval · Create folder Receipts  /  Move notes.txt -> Receipts\notes.txt |  |
