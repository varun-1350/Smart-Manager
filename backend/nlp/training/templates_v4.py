"""Phrasings for choosing files by description: 'move all PDFs in X to Y', 'delete all PDFs
older than 30 days in X', 'open the newest PDF in X'. Merged into generate_data.py."""

V4_TRAIN_POOLS: dict = {}
V4_EVAL_POOLS: dict = {}

V4_TRAIN_TEMPLATES = {
    "MOVE": [
        "move all {types} in {folder} to {dest}", "move every {type} in {folder} to {dest}",
        "move all {types} from {folder} into {dest}",
        "move all {types} in {folder} including subfolders to {dest}",
        "move all files in {folder} to {dest}", "move all files from {folder} to {dest}",
        "move the {sort} {type} in {folder} to {dest}",
        "move {types} older than {n} days from {folder} to {dest}",
    ],
    "DELETE": [
        "delete all {types} older than {n} days in {folder}",
        "delete the {sort} {type} in {folder}", "delete all files older than {n} days in {folder}",
        "remove all {types} from {folder}", "delete {types} in {folder} including subfolders",
        "delete every {type} in {folder}",
    ],
    "OPEN": [
        "open the {sort} {type} in {folder}", "open the {sort} file in {folder}",
        "open the {sort} {type} from {folder}",
    ],
    "COPY_PATH_TO_CLIPBOARD": [
        "copy the path of the {sort} {type} in {folder}",
        "copy the path of the {sort} file in {folder}",
    ],
    "RENAME": ["rename the {sort} {type} in {folder} to {new}"],
}

V4_EVAL_TEMPLATES = {
    "MOVE": ["can you move every {type} from {folder} to {dest}",
             "move all {types} out of {folder} into {dest}"],
    "DELETE": ["can you delete all {types} older than {n} days from {folder}",
               "delete the {sort} file in {folder}"],
    "OPEN": ["could you open the {sort} {type} in {folder}"],
    "COPY_PATH_TO_CLIPBOARD": ["i need the path of the {sort} {type} from {folder}"],
}