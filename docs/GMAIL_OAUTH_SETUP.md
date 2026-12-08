# Gmail OAuth setup

Create a Google Cloud web OAuth client with Gmail API access and register the exact redirect URI shown under CareerPilot's Integrations page. Save the OAuth client credentials in the existing Gmail integration. Connect the intended mailbox and verify its address when granting access.

CareerPilot requests the `gmail.readonly` scope. Phase 08 uses the same mailbox connection for job alerts and recruitment, with separate filters, schedules and cursors. Enable recruitment monitoring and configure its own filter and schedule under the existing Gmail integration. See [Recruitment monitoring](RECRUITMENT_EMAIL_MONITORING.md).
