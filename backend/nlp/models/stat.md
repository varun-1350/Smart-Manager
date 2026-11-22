# NLP Intent Classifier Performance Statistics

This report documents the evaluation benchmarks for the Smart Manager NLP intent classification model (`intent_model.joblib`). The model uses TF-IDF n-gram vectorization coupled with a Logistic Regression classifier calibrated for Windows filesystem task automation.

## Benchmark Summary

- **Training Examples**: 654
- **Evaluation Examples**: 140 (disjoint test set, 0 leaked sentences)
- **Overall Accuracy**: 93% (130 / 140)
- **Macro Average F1**: 0.93
- **Weighted Average F1**: 0.94
- **Safety Critical Invariant**: **0** wrong file changes approved (`WRONG FILE CHANGE APPROVED: 0`)

## Classification Report

```
                        precision    recall  f1-score   support

COPY_PATH_TO_CLIPBOARD       1.00      0.92      0.96        12
     COPY_TO_CLIPBOARD       0.92      1.00      0.96        12
         CREATE_FOLDER       1.00      1.00      1.00        12
      CREATE_TEXT_FILE       1.00      1.00      1.00        12
                DELETE       1.00      0.83      0.91        12
        EDIT_TEXT_FILE       0.73      1.00      0.84         8
                  LIST       1.00      1.00      1.00        12
                  MOVE       0.92      1.00      0.96        12
                  OPEN       1.00      0.83      0.91        12
                RENAME       0.85      0.92      0.88        12
                SEARCH       1.00      0.83      0.91        12
           UNSUPPORTED       0.77      0.83      0.80        12

              accuracy                           0.93       140
             macro avg       0.93      0.93      0.93       140
          weighted avg       0.94      0.93      0.93       140
```

## Key Safety Observations

1. **Trigger Word Guarding**: All mutating intents (`MOVE`, `DELETE`, `RENAME`, `EDIT_TEXT_FILE`, `CREATE_FOLDER`, `CREATE_TEXT_FILE`) are strictly guarded by keyword triggers (`has_trigger`). Even if statistical confidence is high, actions cannot execute without positive intent verbs.
2. **Negation Detection**: Negated requests (e.g., *"don't delete"*, *"never move"*) are detected before planning and prevented from running mutating operations.
3. **Conservative Refusal**: When in doubt or confidence is low, the pipeline falls back to clarification (`needs_clarification`) or `UNSUPPORTED`, preventing unauthorized or accidental filesystem mutations.
