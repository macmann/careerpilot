# UX-06 · CV onboarding, vacancy retrieval and assessment reliability

Branch `ux-06` starts at UX-05 main `293634f8b9c747ccd8a9f9465431979ed9aa255d`. Local acceptance remains incomplete. No deployment, merge, production data access, paid AI calls, live mailbox access, employer contact or external application submission.

## Investigation

A disposable copy of the merged backend reproduced the following before editing. The synthetic CV date `Oct, 2026` failed the ISO pattern. A LinkedIn anchor followed by an explicit employer produced a null employer. A title, URL and sufficient description without an employer yielded `completed`, `details_required` and zero AI calls. A broken JSON string, an empty object and a valid requirements object with a fabricated quote all yielded the same review error.

The CV upload queued local extraction. Profile suggestions required a separate consented task. Existing evidence and editing were spread across profile sections. The alert parser retained links and labels but discarded adjacent fields. The description gate required employer identity even for matching. Run completion counted a completed prerequisite check. The detail component already polled but presented a static link to run history, without stage or terminal outcome tracking. No unconditional redirect was found in the single-job handler.

The provider boundary caught JSON, envelope, Pydantic and evidence exceptions together. Personal requests only asked for JSON objects. The common output default was 2,000 tokens. The existing length check already had its own error. Neither the model identity nor the generic error establishes which failure occurred in production. No raw owner response, usage record or authorized live account was available. A truncation, parameter rejection or reasoning-budget explanation for the reported calls remains unproven.

## UAT traceability

The eleven rows group the owner's twelve observations by combining successful Gmail connection and discovery. Fixed means reproduced or exercised locally within the stated scope.

| Finding | Status | Change and evidence |
| --- | --- | --- |
| UAT-01 CV upload and profile review | Partial | Local extraction and OCR, explicit AI consent and active-version review with source text, editable proposals, rejection and conflict comparison. Only directly quoted, unique simple skills qualify for bulk verification. Controlled DOCX journey and PDF browser exercise. Free-form facts still require human judgment. |
| UAT-02 employment dates | Fixed | English and German month names, year precision, dates, current role and ordering checks in shared schemas. Optional month and day controls. Date matrix in test_uat. |
| UAT-03 Gmail authorization and discovery | Fixed | Existing successful path retained. Controlled read-only OAuth, mailbox isolation and multi-listing import in test_easy. |
| UAT-04 missing listing metadata | Partial | Isolated cards and paragraphs, explicit fields and structured posting HTML. Unlabelled layouts and tracking links remain limited. |
| UAT-05 premature Decisions | Partial | Agent checks authorized feeds before asking. Unavailable links give a reason. Active attempts do not create a missing-JD request. |
| UAT-06 unavailable future matching | Fixed | Incomplete records present retrieval and editing. Complete records permit matching. Existing active schedule handles changed inputs. |
| UAT-07 missing employer | Fixed | Matching accepts a title and sufficient JD. Employer confirmation still gates agent document preparation and the application manifest. |
| UAT-08 misleading completed runs | Fixed | Separate execution and business results, prerequisites, per-job reference, stage, calls, cache and batch counts. |
| UAT-09 undifferentiated invalid output | Fixed locally | Contract tests separate malformed envelopes, refusals, length, JSON, schema and evidence. Failure does not create a valid score. |
| UAT-10 Luna and Sol live assessment | Blocked | Four controlled request contracts exercised. Model-specific entitlement, valid output, actual token use, provider costs and the original failure require the live procedure below. |
| UAT-11 losing vacancy context | Fixed locally | Inline stage polling, same-page retry, current results, verified language levels and independent gates. History remains available. |

## Retrieval capabilities

| Source | Permitted behavior in this build | Boundary |
| --- | --- | --- |
| Gmail | Existing sender, metadata, size, read-only OAuth and incremental checks. Parse isolated text paragraphs or HTML containers and limited single-job subject hints. | No mailbox AI transfer. Ambiguous groups are left incomplete. No claim of live template coverage. |
| LinkedIn | Direct jobs/view identifiers, title, explicit card details and Easy Apply marker. | No board crawling or automatic authenticated access. |
| Indeed | Direct jk links and labelled fields. | No automatic detail fetch. |
| StepStone | Supported German inline IDs and German or English fields. | No automatic detail fetch. |
| Greenhouse | Enabled, authorized matching board, existing fixed-host Job Board feed, exact URL or board-scoped ID filter. | Synthetic feed exercised. Bounded samples can miss a posting. |
| Lever | Existing authorized regional Postings feed with targeted filtering. | No general URL fetch or application permission. |
| Other authorized APIs, REST, MCP and Personio | Existing scheduled discovery and canonical consolidation. | No new arbitrary lookup endpoint or account access. |
| Employer HTML and pasted text | Local JobPosting JSON-LD or labelled fields. Preserve the source JD, fill gaps and use explicit corrections. | No remote resource downloads. Language hints never decide eligibility. |

Each incomplete record uses its existing listing, description version, grant and source fingerprint. Candidate-scoped processing events reference durable discovery executions. The queue's single active run, source rechecks, existing transport limits and bounded feed retries apply. A failed execution can be retried automatically once for the same fingerprint. Missing matches require changed inputs or explicit refresh. The scheduler inspects at most 100 recent records per tick and queues one targeted lookup at a time. Older records can require manual refresh. Existing general feed schedules remain independent. Matching requires a title and at least 40 normalized characters without a partial or restricted flag. This is a minimum check, not a semantic guarantee. Existing stored incomplete revisions may need re-saving. No schema, volume or permission changes.

References reviewed include the [official Lever Postings reference](https://github.com/lever/postings-api) and OpenAI Python SDK [model catalog](https://github.com/openai/openai-python/blob/main/src/openai/types/chat_model.py) and [Chat parameters](https://github.com/openai/openai-python/blob/main/src/openai/types/chat/completion_create_params.py). The network proxy denied the OpenAI structured-output guide, Greenhouse Job Board documentation, Microsoft LinkedIn Talent, Indeed and StepStone documentation requests even on retry. Access rights beyond existing adapters remain unverified.

## Model contract and recovery

The existing Chat Completions path supports both credential sources. For the official OpenAI endpoint and the four catalog IDs below, assessment stages request strict JSON Schema. The transport requires explicit properties and rejects extra keys. Pydantic and local evidence rules remain authoritative. Personal tasks outside this contract retain JSON object mode. Other configured providers retain their existing transport. The SDK supports the parameter generally. Per-model acceptance must be tested. No unverified reasoning parameter or automatic model upgrade was introduced.

| Controlled ID | End-to-end seconds for single assess request, task and readback | Worker milliseconds | Serialized request bytes in order |
| --- | ---: | ---: | --- |
| gpt-6-luna | 0.962 | 713 | 7878, 8102, 4780, 4505 |
| gpt-6.1-terra | 2.330 | 1554 | 7881, 8105, 4783, 4508 |
| gpt-6.2-sol | 0.631 | 469 | 7879, 8103, 4781, 4506 |
| gpt-6.3-astra | 1.912 | 1551 | 7881, 8105, 4783, 4508 |

Each synthetic run deliberately returned an empty object, then three valid stage results. Four requests reported 348 simulated tokens including five reasoning tokens in the first attempt. Test process peak RSS reached 215,356 KiB, including pytest, API and in-process worker. These timings reflect local contention, not provider speed or VPS sizing. Unknown pricing remains unknown. No real provider charge.

Default GPT-6 completion limits are 5,000 for requirements, 3,000 for language, 6,000 for professional matching and 7,000 for CV parsing. Explicit routes prevail. Attempts pass existing request, token and cost checks. Reasoning tokens are a subset of completion tokens. A failed structured assessment can regenerate once on the same model with a sanitized hint. Refusals stop repair. Credential, billing, model, parameter, rate, timeout and budget problems are distinguished. A refused or invalid response cannot earn credit. Operators can correlate the run UUID with sanitized worker categories and the run's stage. Successful matching never overrides a failed mandatory gate.

## Live verification after separate deployment approval

1. Use a disposable workspace and synthetic candidate. Keep employer submission, browser access and mailbox monitoring off. Obtain explicit test-key, maximum request and currency approvals, verify prices, configure caps and stop if any are unknown.
2. In Easy Configuration check available models and record whether each model appears. Approve the connection probe only within the allowance. Budget for two probes and up to six calls per assessment including one correction per stage. Include CV analysis separately if authorized.
3. Confirm a synthetic financial reporting skill and English C1. Set a 75% threshold. Use the same synthetic posting and exact JD for both runs. Use “Financial reporting is required. English B2 required.” Set the employer to Example AG. Enable only assessment consent.
4. Select Luna, request fresh assessment and inspect the three stages, evidence, referenced fact IDs, gates and score. Record sanitized run UUID, model, status, response category, elapsed time, token breakdown, reported provider usage and actual billed amount. Stop on access, parameter or budget error. Do not copy prompts, keys, private files or raw responses.
5. Repeat with Sol after checking remaining allowance. Force fresh assessment to avoid cache reuse. Compare identical inputs. If separately authorized, repeat for Terra and Astra. Confirm a higher mandatory language requirement blocks qualification despite a high professional score. Revoke test credentials and remove disposable data. Keep production acceptance open pending owner review.

## Local test record

These suites overlap. Counts are per invocation and should not be added.

- UX-05 reproduction ran on a separate copy before editing. The first focused regression passed 34 checks. The new controlled contracts and Easy journey passed 24 including the original journey variant.
- Full PostgreSQL 17 and Redis backend run during implementation took 1,192.57 seconds. 232 passed, 15 conditional tests skipped and one failed. Document selection had depended on the removed generic error string. After changing it to typed output failures, the failing document repair test passed in both a 35-check retest and a 67-check sweep covering assessment, Easy, candidate, discovery, history and UX-06. A later 36-check subset passed after tighter CV bulk confirmation. A separate partial-JD correction and metadata preservation check also passed. No second full backend pass is claimed.
- All 15 conditional cases passed in a separate local Chromium fixture run (23 other tests deselected). These exercise isolated workflows without establishing compatibility with real employer sites. No Docker overlay or target-host deployment was performed.
- Local trusted HTTPS Full QA with fresh PostgreSQL, Redis, FastAPI, Celery, scheduler, Next standalone and Chromium passed 17 of 32 planned scenarios, zero failures, 15 blocked. Thirteen require separate service-level suites. Browser execution requires the Docker overlay and integrations require explicit live approval. The report retains those blockers despite separate local coverage. Runner peak RSS was 140,420 KiB and summed scenario time 63,543 ms. Three additional authentication-only runs passed. Both controlled diagnostic failure categories and Chromium launch passed.
- The controlled backend journey uses an isolated account, read-only OAuth simulation, personal Easy key, consented CV processing, two employment entries, qualification, skill and language confirmation, a multi-job message with repeated link, approved feed recovery, separate eligibility checks, documents and approval after logout. It initializes onboarding requirements directly. The browser journey uses a different disposable account and a real local worker with controlled provider and feed responses. The complete setup wizard is tested separately. These checks do not prove a single live user session through all steps.
- Ruff, changed-file Python formatting, TypeScript, ESLint, Next production build and both Coolify Compose renders passed. Alembic upgrade to head and schema checks passed on disposable databases. No new migrations. The Starlette TestClient deprecation warning remains.

- Initial Chromium pass ran 18 tests with two assertion failures. The old history assertion still expected Completed and a language assertion matched history and the current result. The second pass completed all 17 existing tests and failed the new journey's bulk selector because the PDF contained a longer skill phrase. The test now individually confirms that suggestion. The dedicated retry passed, including reload and all three inline outcomes. The DOCX journey independently verifies direct skill bulk confirmation. All 18 scenarios therefore have passing evidence across runs.

### Reproducing browser coverage

Use a fresh local-only HTTPS instance, PostgreSQL and Redis and the existing synthetic workspace test configuration. Run the normal workspace suite with the disposable administrator. For `frontend/tests/uat.spec.ts` provision a separate candidate with the synthetic provider response from `tests/test_easy.py`, use the Easy save endpoint with consent, a 75% threshold and no active agent. Set `UAT_TEST_EMAIL` and `PRIVATE_TEST_PASSWORD` only in the test process. The evidence archive includes the local synthetic worker response module used for this test on localhost port 3431. Load it in the disposable solo Celery worker before starting the worker. Never load it on a deployed service. The dedicated retry used port 3430 with the corresponding local guard. Set `UX_SCREENSHOTS` to an isolated directory and run Playwright with the local trusted HTTPS origin. Only the worker transport is replaced for the dedicated UI flow. Separate backend tests exercise OAuth and the automatic scheduler.

[Captured views](screenshots/ux-06/) include initial missing information, upload, extracted profile review in both themes, targeted retrieval, stage progress and the three outcomes on desktop and mobile. The same 95% score qualified with English B2 and failed with mandatory English C2 against verified C1. A separate invalid-output case exposed a retry without a score.

### Remaining limitations

- Gmail interpretation is deterministic. No additional AI mailbox consent or unstructured mail fallback was added. Source labels and explicit HTML markers are required for reliable field association. An unresolved link may still require manual paste. Metadata is filled on save, with no separate proposal preview.
- The Jobs attention and qualification selectors narrow the current page. Existing server filters and pagination still apply. The branch does not add a background backfill of old partial descriptions. Missing employers and unsupported destinations still need manual resolution.
- The CV parser can reject a response containing unsupported evidence. Review the underlying document or correct the facts manually. Replacement versions must be activated to use consolidated review. Ambiguous values and credentials never receive bulk approval.
- The measured process RSS includes test overhead. There is no separate per-task worker CPU profile or deployed Contabo capacity measurement. The owner should verify the actual provider, alert formats, worker recovery and deployed resource limits before release.
