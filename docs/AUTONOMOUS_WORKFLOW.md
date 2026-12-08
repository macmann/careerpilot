# Autonomous workflow

Activate CareerPilot from the dashboard after resolving blocking readiness checks. Configure operating mode, time zone, operating hours and daily limits under Agent settings. Existing profile, source, AI, Gmail, document and browser settings remain authoritative for their domains.

Each scheduler tick reconciles candidate-owned vacancies against current assessment decisions and document packages. The coordinator queues work through the existing execution services and writes its stage reservation in the same PostgreSQL transaction. PostgreSQL retains the queue intent if broker publication fails. Qualification and mandatory language and other eligibility decisions remain separate. Only a fresh, validated and approved package can create an application draft.

Ready controlled applications advance according to the selected mode. A saved screening answer is scoped to the isolated fixture. Real destinations remain manual. The application worker verifies the exact manifest, approval and checksums, persists the attempt and validates the receipt. An uncertain result requires reconciliation.

The dashboard shows persisted stage status and current application and document interventions. A pending review leaves other stage work eligible. Browser preparation uses the existing one-slot worker, which provides a private capacity check and a configurable disconnected-session idle timeout. Cross-application browser profile selection remains open.

## Local validation

The controlled integration exercised scheduled synthetic discovery, duplicate consolidation, model-backed assessment, independent language rejection, preparation, supervised approval and agent-authorized fixture submission. It delivered the final attempt through Celery and verified the exact uploaded document checksum and controlled receipt. It also checked that the next eligible draft stayed pending after reaching the submission reservation limit. The browser regression suite exercised the existing adaptive and deterministic portal paths. Local validation did not involve external employers.

The backend Docker image built successfully. Next.js lint, type checking and the local production build passed. Clean frontend and browser image builds remain open because of the workspace disk ceiling. The local Compose stack was upgraded and exercised using the existing runtime images with updated source.
