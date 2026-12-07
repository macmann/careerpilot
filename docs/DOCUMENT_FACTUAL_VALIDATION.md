# Document factual validation

A selection response carries `claims` with `evidence_id` and `text`. The ID refers to a candidate-owned source field and the supplied text must match its normalized value. Unknown IDs, duplicates and modified claims fail validation. Candidate edits pass the same check. The model never supplies identity fields, dates, titles, languages or screening answers.

Optional semantic validation returns an `issues` array with evidence ID, severity and explanation. References must resolve to selected claims. Major and critical findings prevent handoff. Validation is conservative and preserves the exact wording of selected facts. Evidence selection cannot write back to the knowledge base.
