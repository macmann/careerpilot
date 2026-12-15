# Gmail OAuth setup

Create a Google Cloud web OAuth client with Gmail API access and register the exact redirect URI shown in Platform Administration → OAuth applications. Save the shared OAuth client credentials there once. Each candidate connects their own mailbox under Integrations → Email and verifies its address when granting access.

JobRovo requests the `gmail.readonly` scope. Phase 08 uses the same mailbox connection for job alerts and recruitment, with separate filters, schedules and cursors. Enable recruitment monitoring and configure its own filter and schedule under the existing Gmail integration. See [Recruitment monitoring](RECRUITMENT_EMAIL_MONITORING.md).
