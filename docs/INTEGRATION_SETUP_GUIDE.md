# Live integration setup

Add each integration in JobRovo using an authorized test account. Keep automation paused during setup.

- **AI**. Configure the shared OpenAI-compatible provider, task models, model pricing and budgets under Platform Administration. Candidates use the shared service with their own allowance. Run one disposable assessment and verify usage, mandatory language gating and document evidence. See [AI usage and budgets](AI_USAGE_AND_BUDGETS.md).
- **Job discovery**. Select a documented [source capability](SOURCE_CAPABILITY_MATRIX.md), authorize its exact API or feed and cap requests. Run a manual sync and verify completeness, provenance and deduplication.
- **Gmail**. Configure Google OAuth using the exact redirect `https://jobrovo.online/api/v1/integrations/gmail/callback`. Use a disposable mailbox and verify read-only scope, both independent cursors, refresh, reauthorization and revocation. See [Gmail setup](GMAIL_OAUTH_SETUP.md).
- **Telegram**. Pair a private test chat using [Telegram setup](TELEGRAM_SETUP.md). Verify quiet hours, deduplication and one authorized test notification. Keep production credentials and private chat identifiers out of reports.
- **Remote MCP discovery**. Configure an approved public HTTPS endpoint and the fixed discovery tool mapping in JobRovo. Verify its capability response, bounded result and source provenance. The controlled transport tests cover correlated responses and allowlisting. See [remote MCP discovery](REMOTE_MCP_DISCOVERY.md).
- **Employer destinations**. Check exact host, vacancy and provider permissions. The production application uses manual handoff for external destinations. See the [ATS matrix](ATS_CAPABILITY_MATRIX.md).

Record observed results and risks before enabling automatic schedules. Connecting an account does not authorize an external submission.
