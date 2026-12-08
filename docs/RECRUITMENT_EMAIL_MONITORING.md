# Recruitment email monitoring

Connect Gmail through the existing read-only OAuth integration. In Gmail settings, enable recruitment monitoring and choose at least one recruitment label, sender or subject filter. The independent recruitment schedule has its own interval, initial lookback and message limit. Use **Sync recruitment mail** to request a run through the same queue.

Job-alert and recruitment cursors advance independently. A cursor advances after the page's message events are committed. Replay uses mailbox and message identity, including after an expired history cursor. Recruitment monitoring continues when the application agent is paused. Gmail message bodies and attachments are not persisted. A configurable retention window removes stored subjects while retaining event and replay identity.

See [Gmail history API](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.history/list) and [Gmail OAuth setup](GMAIL_OAUTH_SETUP.md).
