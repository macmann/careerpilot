# Assessment prompts and evidence

Phase 4 uses three task routes. Job requirements and language requirements each receive the original selected JD as an untrusted data message. Professional matching receives structured professional requirements, verified and reconfirmed professional facts with internal IDs, and the candidate's professional instructions. Candidate contact details, language profile, authorization records and the master CV are excluded from professional matching prompts.

The system message states the task, constrains its authority and includes the structured schema. The backend checks quotations against conservatively normalized source text, validates referenced fact IDs and sections, and rejects fabricated or incomplete output. No tool or application action follows instructions embedded in vacancy content.

Artifacts record provider, actual model, prompt version, schema version, candidate input reference and selected source JD. Prompt and schema revisions form part of the extraction cache keys. Raw provider payloads and secrets are excluded from application logs.
