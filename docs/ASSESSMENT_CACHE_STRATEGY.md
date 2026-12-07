# Assessment cache strategy

Phase 3 supplies separate deterministic fingerprints in the vacancy detail API:

| Stage | Inputs |
| --- | --- |
| Professional score | Normalized JD SHA-256, verified professional profile version, scoring weight and instruction versions, model, prompt and schema versions |
| Professional eligibility threshold | Professional fingerprint and threshold revision |
| Mandatory language extraction | Normalized JD SHA-256, extraction model, prompt and schema versions |
| Language eligibility | Language requirement fingerprint, verified proficiency revision and language policy revision |
| Future documents | JD SHA-256, professional profile and active CV revisions, document settings revision, model, prompt and template versions |

A worker compares the stored relevant stage keys with current keys to determine reusable work. Threshold edits preserve the professional score key. Language changes permit deterministic reevaluation against existing extracted requirements. Document settings and automation changes leave professional assessment inputs unchanged. Provider key replacement leaves keys unchanged when model assignments remain the same.

The detail API reports the current stage and JD identifier. New or revised complete selected JDs enter pending assessment subject to vacancy availability and candidate history. Discovery stores actual request and reuse counts and makes zero AI calls. Assessment execution, scoring and actual cache-result storage belong to Phase 4.
