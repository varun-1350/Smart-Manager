# Local classifier results · 16 December 2026

The Windows NLP build uses TF-IDF unigrams and bigrams with logistic regression. Training used 873 local examples. The 160 evaluation phrases were unchanged and share no verbatim examples with the training split.

| Stage | Correct supported actions | Correct refusals | Clarifications or missed supported actions | Incorrect accepted actions |
|---|---:|---:|---:|---:|
| Pipeline with remembered subject | 147 | 12 | 1 | 0 |
| Pipeline without remembered subject | 138 | 12 | 10 | 0 |

The raw classifier predicted the expected label for 152 of 160 examples (95%). Three unsupported requests involving duplicate, zip and clone produced a file-changing label before checks. The pipeline rejected all three. Keep confidence checks, action triggers, constraint validation and file previews enabled.

Run `python -m scripts.check_nlp_plans` to evaluate the saved model. The one incomplete instruction with context requests an edit without saying what to change. The app asks for the edit. See the [1,000-scenario test](../../../docs/SANDBOX-1000.md) for file selection and on-disk behavior.
