# Authorized application API integrations

The adapter contract has submission and read-only receipt lookup operations. The controlled adapter authenticates to a fixed private service, maps typed candidate and screening fields, sends exact approved files, and checks the execution ID, vacancy and artifact SHA-256 values in the receipt. The portal uses the execution UUID for idempotency and rejects reuse with changed fields or files.

Production has no enabled official submission API. Public discovery access grants no application permission. Employer or partner credentials and authorized uses must be verified before an official adapter can be enabled.
