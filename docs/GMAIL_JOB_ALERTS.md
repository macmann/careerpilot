# Gmail job alerts

1. Enable the Gmail API in a Google Cloud project.
2. Configure the OAuth consent screen and add the mailbox as a test user where required.
3. Create a Web application OAuth client. Register the exact redirect URI shown in CareerPilot Integrations. It is formed from the trusted public application origin.
4. Save the OAuth client ID, secret and expected mailbox in CareerPilot, then connect with Google and grant Gmail read-only access.
5. Configure a Gmail label or trusted sender filter. Inspect label IDs from the connected mailbox if you use labels. Add optional subject filters and select the initial lookback.
6. Use **Sync now** before enabling scheduled monitoring.

A personal Google OAuth project in testing mode may issue refresh tokens that expire. Google may apply restricted-scope verification requirements. Validate refresh and reconnect behavior on the target deployment before relying on unattended synchronization. Disconnect deletes local tokens and attempts Google revocation. A failed revocation is reported separately.

Configure native alerts in LinkedIn Jobs, Indeed, and Stepstone. On each board select target roles, countries and cities, frequency, and the same connected notification mailbox. These search settings are managed on the external boards. CareerPilot geographic settings apply independently to its API searches and eligibility checks. Gmail filters can apply a label such as CareerPilot/JobAlerts.

The initial lookback is bounded. Later polls use the Gmail history cursor. Metadata is inspected before downloading a message payload. Direct vacancy links in plain text and inline HTML are parsed offline. Matching uses the actual sender address and provider patterns, with a conservative check for explicit Gmail authentication failure. It does not guarantee email authenticity. Tracking redirects, remote resources, images and attachments are not opened. Raw email bodies are not retained, and message IDs prevent duplicate ingestion. CareerPilot does not change mailbox contents.

- [Google OAuth for web server applications](https://developers.google.com/identity/protocols/oauth2/web-server)
- [Gmail history list](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.history/list)
