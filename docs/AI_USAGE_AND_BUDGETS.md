# AI usage and budgets

The candidate chooses models for job requirements, language requirements and professional assessment in Integrations. Each task honors its configured primary and fallback, output budget and timeout. Phase 4 uses the existing owner-scoped encrypted credential and HTTPS provider transport.

Per-run request and estimated-token bounds apply across primary and fallback attempts. Daily and monthly spending estimates use configured prices and provider-reported usage. The budget check runs before each request under the same per-candidate transaction lock used by Phase 2 provider callers. A budget or output rejection preserves completed stages for later reuse.

Usage metrics show provider-reported tokens when returned. Monetary values are estimates, and unknown cost is tracked separately. Cache hits are observed reuse counts. They are not actual token or monetary savings. Verify model compatibility, billed usage, and pricing with the target provider.

## Document preparation

Document task routes use the same credential vault, budgets and usage ledger as assessment. Selection and repair share a per-run request cap. Each attempted provider request consumes that cap. Rendering and exact cache reuse make no inference calls. Document statistics report provider usage when supplied, with unpriced attempts counted separately.
