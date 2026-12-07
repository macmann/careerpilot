# Document cache strategy

Text and rendering are separate cache stages for each CV and cover letter. Content keys bind the vacancy and description hash, immutable master CV, approved facts, effective model routes, prompt revision and applicable preferences. Render keys bind content IDs, format, language, template and display settings. Checksums are verified on render cache hits. Exact ready or awaiting-approval packages can be reused.

A CV template change rerenders the CV and reuses the unchanged letter. A letter tone change affects letter content. Qualification thresholds are rechecked at handoff and excluded from content keys. Credential rotation and AI budget changes leave cache content usable. A fresh qualification must pass before any reuse or handoff. Candidate edits and explicit regeneration produce fresh artifacts.
