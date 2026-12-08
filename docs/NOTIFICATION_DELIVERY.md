# Notification delivery

The existing scheduler collects application workflow events and queues recruitment notices and digests. PostgreSQL stores delivery intent and uniquely identifies each source event or summary period per connection. A worker records its attempt before the external send. Telegram rate limits back off before retrying. Transport ambiguity or interruption remains uncertain to avoid an uncontrolled duplicate.

Quiet hours delay normal delivery in the configured time zone. Daily and weekly summaries report confirmed real submissions and linked recruitment events in the previous local day or week. Notifications and their failures are independent of application success.
