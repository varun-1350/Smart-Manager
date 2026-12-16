"""Phrasings for the question intents: FILE_INFO ("how many", "how big") and READ_TEXT_FILE,
plus listing/ranking variants. Merged into generate_data.py."""

V3_TRAIN_POOLS = {"num": ["two", "three", "four", "five", "ten", "2", "3", "5"]}
V3_EVAL_POOLS = {"num": ["six", "seven", "eight", "4", "6", "7"]}

V3_TRAIN_TEMPLATES = {
    "FILE_INFO": [
        "how many files are in {folder}", "how many files are in the {folder} folder",
        "how many items are in {folder}", "how many folders are in {folder}",
        "how many {types} are in {folder}", "count the files in {folder}",
        "count all files in {folder}", "count the {types} in {folder}",
        "number of files in {folder}",
        "what is the size of {file}", "what is the size of {file} in {folder}",
        "how big is {file}", "how large is {file}", "how big is {file} in {folder}",
        "what is the file size of {file}", "size of {file}",
        "when was {file} created", "when was {file} last modified", "when was {file} modified",
        "what type of file is {file}", "show details of {file}",
        "show the properties of {file}", "get info about {file}", "tell me about {file}",
        "give me details about {file}", "what is the total size of {folder}",
        "what is the total size of all files in {folder}",
        "how much space do {types} take in {folder}",
        "what is the size of {relfile}", "how big is {relfile}",
        "count them", "count those", "count them all", "how many are there",
        "how many files are there", "how many of them are there", "count the files",
        "what is its size", "how big is it", "when was it created", "when was it modified",
        "what is the size of that file", "how big is that file", "what type of file is it",
    ],
    "READ_TEXT_FILE": [
        "give me the contents of {txtfile}", "give me the contents of {txtfile} in {folder}",
        "give me the contents of {reltxt}", "give the contents of {txtfile}",
        "show me the contents of {txtfile}", "show the contents of {txtfile}",
        "show the contents of {txtfile} in {folder}",
        "what is in {txtfile}", "what is inside {txtfile}", "what is written in {txtfile}",
        "what does {txtfile} say", "what does {txtfile} contain",
        "show me what is in {txtfile}", "show me what is in {txtfile} in {folder}",
        "read {txtfile}", "read the file {txtfile}", "read {txtfile} in {folder}",
        "read {reltxt}", "print the contents of {txtfile}", "view the contents of {txtfile}",
        "display the contents of {txtfile}", "show the text in {txtfile}",
        "show its contents", "show me its contents", "give me its contents",
        "read it", "what is in it", "what does it say",
        "give me the contents of that file", "show me the contents of that file",
        "read that file",
    ],
    "LIST": [
        "list all files with dates", "list files in {folder} with sizes",
        "list all files in {folder} with their dates", "show files with dates in {folder}",
        "list files in {folder} with details", "list files in {folder} sorted by size",
        "list files in {folder} sorted by date",
        "list the {num} largest files in {folder}", "list the {num} newest files in {folder}",
        "show the largest file in {folder}", "show the {num} smallest files in {folder}",
        "list the largest file", "list the largest", "list the smallest", "list the newest",
        "list the oldest", "show the largest {num}", "show the largest",
        "show the smallest {num}", "sort them by size", "sort them by date",
        "sort them by name", "show them with sizes", "show them with dates",
    ],
    "SEARCH": [
        "find the {num} largest files in {folder}", "find the largest file in {folder}",
        "find the smallest file in {folder}", "find the oldest file in {folder}",
        "find the {num} newest files", "find the largest {types}",
        "find the {num} largest {types} in {folder}", "find recently modified files",
        "find files in {folder} sorted by size", "find the newest file in {folder}",
        "find the biggest files in {folder}",
    ],
    "UNSUPPORTED": [
        "read {txtfile} out loud", "read {file} to me", "tell me a story",
        "what is the meaning of life", "how many people live in india",
        "how many days until christmas", "how big is the sun",
        "how big is mount everest", "what is the size of the universe",
    ],
}

V3_EVAL_TEMPLATES = {
    "FILE_INFO": [
        "number of folders in {folder}", "what's the size of {file}",
        "tell me the size of {file}", "when was {file} last changed",
        "how large is {relfile}",
    ],
    "READ_TEXT_FILE": [
        "tell me what is in {txtfile}", "what's written in {txtfile}", "could you read {txtfile}",
        "let me see the contents of {txtfile}", "i want to see what {txtfile} says",
    ],
    "LIST": [
        "list files with sizes in {folder}", "show me the {num} biggest files in {folder}",
        "give me a list of files with dates in {folder}",
    ],
    "SEARCH": ["find the biggest file in {folder}", "look for the {num} largest files in {folder}"],
    "UNSUPPORTED": ["how big is the moon", "how many days are in a year"],
}