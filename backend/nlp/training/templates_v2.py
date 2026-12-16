"""Extra phrasings for: files inside folders, folder-qualified names, 'the file I just
created', files-versus-folders, recent files, and text written without quotes.
Merged into generate_data.py."""

EXTRA_TRAIN_POOLS = {
    "relfile": [r"Archive\notes.txt", "Docs/report.pdf", r"Work\2026\plan.docx",
                "Projects/app/readme.md"],
    "reltxt": [r"Archive\notes.txt", "Docs/todo.txt", r"Projects\ideas.txt"],
    "dest": ["Archive", "Backup", "Documents", "Finance"],
    "word": ["hii", "hello world", "buy milk", "call mom", "meeting at 5 pm"],
}
EXTRA_EVAL_POOLS = {
    "relfile": [r"Backup\data.csv", "Notes/summary.pdf", r"Clients\2026\invoice.docx"],
    "reltxt": [r"Backup\log.txt", "Notes/memo.txt"],
    "dest": ["Work", "Clients", "Receipts"],
    "word": ["see you soon", "pay the rent", "good night"],
}

EXTRA_TRAIN_TEMPLATES = {
    "OPEN": [
        "open {file} in {folder}", "open {relfile}", "open the file {file} in {folder}",
        "open the file i just created", "open the file i just made", "open that file",
        "open this file", "open the last file", "open the previous file",
        "launch the file i just created",
    ],
    "LIST": [
        "list all files in {folder}", "list only the files in {folder}",
        "list folders in {folder}", "show the folders in {folder}",
        "list all recently created files", "list recently modified files in {folder}",
        "show recent files", "list the most recent files in {folder}",
        "list recently created files in {folder}",
    ],
    "SEARCH": [
        "find all files in {folder}", "find recently modified files",
        "find all recently created files in {folder}",
        "search for all folders in {folder}", "find all files modified recently",
    ],
    "CREATE_FOLDER": [
        "create a folder named {name} in {folder}",
        "make a new folder called {name} in {folder}",
        "create a new folder in {folder} named {name}",
    ],
    "CREATE_TEXT_FILE": [
        "create a new text file in {folder} named {txtfile}",
        "create a text file named {txtfile} in {folder}",
        "create a new text file in {folder} called {txtfile}",
        "make a text file {txtfile} in {folder}", "create {txtfile} in {folder}",
    ],
    "MOVE": [
        "move {file} from {folder} to {dest}", "move {file} in {folder} to {dest}",
        "move {relfile} to {dest}", "move all {types} from {folder} to {dest}",
    ],
    "DELETE": [
        "delete {file} in {folder}", "delete {relfile}", "delete the file i just created",
        "delete that file", "remove {file} from {folder}", "delete {file} from {folder}",
    ],
    "COPY_PATH_TO_CLIPBOARD": [
        "copy the path of {file} in {folder}", "copy the path of the file i just created",
        "copy the path of that file", "copy the path of {relfile}",
    ],
    "RENAME": [
        "rename {file} in {folder} to {new}", "rename {file} to {new} in {folder}",
        "rename {relfile} to {new}", "rename {file} in {folder} as {new}",
        "change the name of {file} in {folder} to {new}",
        "rename the file i just created to {new}", "rename that file to {new}",
    ],
    "EDIT_TEXT_FILE": [
        "write {word} in {txtfile}", "write {word} in {txtfile} in {folder}",
        "append {word} to {txtfile}", "add {word} to {reltxt}", "write {text} in {reltxt}",
        "write {word} in it", "append {word} to that file",
        "write {word} in the file i just created", "add {word} to the file i just made",
        "add {text} to {txtfile} in {folder}", "write {text} in {txtfile} in {folder}",
    ],
}

EXTRA_EVAL_TEMPLATES = {
    "OPEN": ["can you open the file i just created", "please open that file",
             "open {file} from {folder}", "bring up the file i just made"],
    "LIST": ["show me all files in {folder}", "list only folders in {folder}",
             "list the latest files in {folder}"],
    "SEARCH": ["look for all files in {folder}", "find all folders in {folder}"],
    "MOVE": ["can you move {file} from {folder} to {dest}", "move {relfile} into {dest}"],
    "DELETE": ["please delete {file} in {folder}", "delete the file i just made",
               "remove {relfile}"],
    "COPY_PATH_TO_CLIPBOARD": ["i need the path of {file} in {folder}",
                               "copy the path of the file i just made"],
    "RENAME": ["can you rename {file} in {folder} to {new}", "rename the file i made to {new}",
               "rename {file} from {folder} to {new}"],
    "EDIT_TEXT_FILE": ["please write {word} in {txtfile}",
                       "in {txtfile} please write {text}",
                       "append {word} to the file i just created"],
    "CREATE_TEXT_FILE": ["please create a text file in {folder} named {txtfile}"],
}