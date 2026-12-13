# Phase 11.4 candidate documents

## Candidate workflow

Open **Candidate Profile → Documents** to upload supporting documents, review extracted text, manage metadata and archive or replace files. The Master CV keeps its existing upload and version history. Onboarding offers supporting documents within the CV step. Generated application documents remain available in Workspace.

Upload validation checks the supported type and file structure. The library stores original bytes in the private file volume and records their checksum and owner in PostgreSQL. Reuploading the same bytes returns the existing document. PDF and DOCX previews display extracted text. Images have an authenticated image preview. Downloads require candidate ownership and return the original file as an attachment.

Queue local extraction to process a document. Digital PDF and DOCX use embedded text. Scanned PDFs and PNG or JPEG images use local Tesseract OCR with English and German data. Processing has bounds for page count, OCR pages, decoded pixels, subprocess time and text size. Encrypted PDFs, unsupported active PDF content and unsafe DOCX structures are rejected. OCR may need candidate correction, especially for poor scans, handwriting, complex layouts and languages without installed OCR data. Image-only DOCX content requires export to a supported scan format.

The candidate can consent to AI classification and evidence extraction on a processing run. The two tasks use the shared Phase 11.3 provider settings and budget controls, with no candidate API key required. The provider receives bounded, minimized text, with common contact and identification details filtered. Extracted text can still contain identifying details. Proposed facts cite source passages. Candidates can accept, edit, link, defer or reject proposals and review conflicts with existing facts. Reprocessing preserves verified facts. Archiving or replacing source evidence triggers reconfirmation when the fact loses its remaining current evidence. Only current, verified facts contribute to assessment or application documents. A historical cover letter can suggest writing style. It cannot verify professional claims.

## Application packages

The preparation workflow can recommend current supporting documents based on the vacancy text and document metadata. The rules recognize common English and German requests and distinguish indications of required and optional attachments. Candidates choose the files and approve a manifest that binds the destination and checksums of the generated artifacts and selected originals. The ZIP endpoint verifies every file against that approval. A changed or archived selection requires a new approval. Packages with supporting attachments are for manual handoff and download. The existing automated submission path retains its separate controls.

## Deployment and recovery

Build and deploy all services from the same revision. The backend image installs Poppler, Tesseract and English and German language data. Image build checks PDF rendering tooling and OCR language availability under UID 10001. The existing Celery worker consumes extraction tasks. Keep the current worker concurrency of one on the 4-vCPU, 8-GB host until host measurements justify a change. No new services, credentials, ports or volumes are required. Optional environment controls are listed in [.env.coolify.example](../.env.coolify.example).

Back up PostgreSQL and the private application file volume together before migrating. Preserve the existing encryption key and configuration. Migration `0019_candidate_documents` adds library metadata, fact-evidence links and exact supporting-file selections. It imports legacy supporting records under their existing owners and retains original storage keys and bytes. User-owned legacy files without a candidate profile receive a private profile in their existing workspace. The migration and application require the existing PostgreSQL and Redis services. For rollback, retain the pre-deployment database and file backups and redeploy the matching prior release. Preview restoring on a separate deployment first. Restoring those backups discards library changes made after the backup, so preserve a snapshot of the current data before a restore.

## Validation

- The backend suite reported 111 passed and 15 skipped on PostgreSQL 17 and Redis 7. The skipped tests require private submission or graphical fixture services. Fresh migration and Alembic schema check succeeded. Both the Coolify and standalone Compose configurations rendered successfully. A separate upgrade from revision 0018 retained two legacy documents and their original records under separate owners.
- Frontend lint and the production Next.js build passed, including type checking. Three targeted Playwright workspace tests passed with the scheduler running, covering onboarding, storage, diagnostics, mobile document preparation and package review. A Chromium mobile smoke test against Next.js, FastAPI, PostgreSQL, Redis and an actual Celery worker covered upload, extraction, preview, byte-for-byte authenticated download, metadata editing and search.
- The controlled provider tests exercise consent, evidence proposals, usage and budgets. No real provider tokens were consumed. The controlled two-call run reports 124 tokens and an estimated $0.000148 using synthetic pricing.
- The Docker daemon was unavailable in the validation environment. Production image construction, actual runner UID and Compose security validation, the Docker QA Center scenario and Coolify deployment remain unverified.

One-page synthetic inputs were measured with Tesseract 5.5.0 using local binaries. CPU is process CPU time and memory is peak child RSS. These measurements exclude the web server and worker baseline and are not estimates of total production capacity.

| Input | Wall time | CPU time | Peak child RSS |
| --- | ---: | ---: | ---: |
| Digital PDF | 0.160 s | 0.153 s | 29.4 MiB |
| English scanned PDF | 0.376 s | 0.376 s | 34.6 MiB |
| German scanned PDF | 0.413 s | 0.397 s | 30.8 MiB |
