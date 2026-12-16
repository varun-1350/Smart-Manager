# Smart Manager command guide

Use the file and folder names in your allowed workspace. Select an example on the welcome screen to edit it before sending. Creating a text file or folder and opening a file can run immediately. ZIP operations, copying files, moving, renaming, editing and recycling require approval.

## ZIP archives and file details

| Action | Other ways to say it | Example |
|---|---|---|
| Compress | zip, zip up, pack, archive, make a zip of, create a zip from | `Compress folder "Family Albums" into photos.zip` |
| Extract | unzip, unpack, decompress, extract all files from | `Unzip photos.zip to Restored` |
| File information | details, info, properties, attributes, metadata, stats | `Show properties of notes.txt in Downloads` |
| Directory sizes | list, display, browse, enumerate, show | `List all files and folders in Downloads with their sizes` |

### Create and extract ZIPs

Use one file or folder per request. `Zip notes.txt` creates `notes.zip` next to the file. `Archive folder Photos as Trip.zip` includes Photos itself, its nested files and empty folders. If the folder is an allowed root, the ZIP goes inside it. Use a plain output name, and quote names that contain words like “to” or “in”.

`Extract Trip.zip` creates a sibling folder named Trip. To choose another destination, try `Unpack Trip.zip into "Restored Pictures"`. An explicit folder can be a sibling of the archive or an allowed root. The preview lists every output path. Existing items are never replaced and existing subtrees are never merged. Use Undo to remove unchanged outputs if an extraction stops partway through.

Supported archives use standard ZIP storage or Deflate compression. The limits are 128 MiB of uncompressed data, 130 MiB per input ZIP, a 1 MiB central directory and 200 entries or operations including folders created during extraction. Encrypted, split and ZIP64 archives are unsupported. Links, unsafe paths, blocked programs and sensitive filenames stop the request.

### Inspect a directory

`Show metadata for notes.txt` returns file type, human-readable size, exact bytes, creation time, modification time and location. For just one detail, try `When was notes.txt created?`

`Display files and directories with sizes in Downloads` shows up to 500 immediate items. Folder sizes sum file bytes in all subfolders. If a link, protected path, permission error or the shared 100,000-entry traversal limit prevents a complete sum, that folder shows an unavailable size. Empty folders show 0 B.

## Other file commands

| Action | Other ways to say it | Example |
|---|---|---|
| List | list out, show me a list of, give me a list of, enumerate, display all, show me all, browse, print a list of | `Browse folders in Downloads` |
| Find | look for, look up, track down, hunt down, search for, locate | `Look for PDFs in Downloads where name contains "report"` |
| Create | set up, generate, build, make, add | `Set up a folder called Ideas` |
| Append | tack on, add the text, append the text, add text | `Add text "done" to notes.txt` |
| Delete | get rid of, throw away, throw out, dispose of, discard, trash, recycle, erase, remove | `Recycle notes.txt` |
| Move | relocate, transfer, shift, move over, send over | `Transfer PDFs from Downloads to Archive` |
| Copy | make a copy of, make a duplicate of, copy over | `Make a copy of folder invoices to Archive` |
| Rename | change the name of, retitle, relabel | `Change the name of notes.txt to journal.txt` |
| Open | pull up, launch, open up | `Pull up notes.txt` |
| Read | show the contents of, read the contents of, display the text of | `Show the contents of notes.txt` |
| Count | tally, count up | `Could you please tally files in Downloads` |

## More commands to try

- `List the five newest files in Downloads`
- `Enumerate files in Downloads where over 1 KB`
- `Look up files in Downloads where extension is jpg or extension is png`
- `Look for PDFs in Downloads then copy them to Archive`
- `Look for duplicate files in Downloads`
- `Recycle duplicate files in Downloads keeping the newest`

Use `add a folder named Ideas` to create a folder and `add "Ideas" to notes.txt` to append text. Keep the text in quotes even when it contains command words. For a file copy, include a destination. “Print a list of” shows the results in the app. “Send over” moves files between allowed local folders.
