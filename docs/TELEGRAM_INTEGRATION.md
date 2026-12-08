# Telegram integration

CareerPilot calls the fixed Telegram Bot API host using the encrypted, application-managed token. Pairing requires a short-lived single-use code and a private-chat message from the same chat identity. A dedicated bot prevents another consumer from draining pairing updates. The app can verify connectivity, replace a token, pair a new chat, disconnect and queue a test.

Telegram receives generic category notices and aggregate summaries. It receives no email bodies, private subjects, credentials or application documents. Interactive approvals and recruiter replies remain future work.

[Telegram Bot API](https://core.telegram.org/bots/api)
