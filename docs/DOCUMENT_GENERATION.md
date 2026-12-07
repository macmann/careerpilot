# Document generation

Select a currently qualified vacancy, then use **Prepare documents**. Documents also offers a bounded batch of current qualifications. The API accepts explicit vacancy IDs for selected batches. Agent Settings controls manual or automatic preparation, an optional additional score floor for automatic runs, output formats, and consent. The settings editor also exposes stage-specific model routing through the existing AI configuration.

A run rechecks the vacancy, current complete description, independent eligibility gates and active master CV. It selects verified evidence, uses the configured routes where generation is needed, renders private artifacts, validates them and records package issues. Check Preparation runs and Application packages for results. Candidate review, when required, is tied to exact file versions.

Each run shares the assessed candidate's provider budget. The worker stores progress and receipts in PostgreSQL and sends the execution ID through Celery. See [Document quality](DOCUMENT_QUALITY_GATE.md), [cache behavior](DOCUMENT_CACHE_STRATEGY.md) and [approval](DOCUMENT_APPROVAL.md).
