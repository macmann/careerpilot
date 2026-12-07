# API-first discovery

Open **Integrations** and add a provider instance. Enter its market, credential and permission confirmation, then test the connection. In **Agent Settings → Search geography**, choose countries and either nationwide scope or valid cities and radii. Discovery uses selected search queries and target roles, expands them up to the configured query bound, and fetches sources in priority order. Paged feeds stop at the provider cap, discovery cap, deadline, request budget or final page. All results pass through the existing canonical vacancy, duplicate and assessment handoff services.

| Provider | Interface and geographic behavior | JD handling |
| --- | --- | --- |
| Adzuna | Job Search API with market in the path, app ID/key, keyword, city, radius and optional age | Aggregator description remains partial |
| Jooble | Documented POST search with API key, regional instance, keyword and city/radius when accepted | Snippet remains partial |
| Arbeitnow | Public job board API, bounded pages and deterministic local filtering | Substantial published content may be complete |
| Greenhouse | Public employer Job Board API, complete content option, local filters | Employer content with title/company and sufficient text |
| Lever | Documented public Postings API, global/EU, limit and skip, local filters | Employer content with title/company and sufficient text |
| Personio | Employer’s enabled public Personio XML feed, restricted to official jobs hosts | Employer vacancy sections, safe XML parsing |
| Authorized REST | Administrator-approved HTTPS URL, query parameters, optional bearer and field mapping | Result is partial by default |
| Remote MCP | Explicit search and optional detail tools with declared field mappings | Search partial, mapped authorized detail can enrich |
| Gmail | Google OAuth and configured native job alerts | Alert metadata only, reuse matching complete JDs |

The Cloud egress policy returned HTTP 403 while probing official documentation and providers. These implementations use known documented interfaces and controlled fixtures. Verify the current credential terms, market support, limits, attribution, retention, and personal-use permission for your actual account before enabling unattended discovery. Optional JSearch and direct Indeed MCP remain restricted. Candidate alert links for LinkedIn, Indeed and Stepstone are imported without private endpoints or browser automation.

- [Adzuna search documentation](https://developer.adzuna.com/docs/search)
- [Jooble API documentation](https://jooble.org/api/about)
- [Arbeitnow job board API](https://www.arbeitnow.com/api/job-board-api)
- [Greenhouse Job Board API](https://developer.greenhouse.io/job-board.html)
- [Lever Postings API](https://github.com/lever/postings-api)
- [Personio XML feed documentation](https://developer.personio.de/docs/retrieving-information-on-open-job-positions)

Country labels are derived from the [Debian iso-codes dataset](https://salsa.debian.org/iso-codes-team/iso-codes). City suggestions are a starter subset and custom city names are supported. A numeric radius is sent only where the adapter has a corresponding documented input. Unresolved geographic distance and remote residency restrictions require eligibility review. Location changes do not enter the professional inference fingerprint.

Source coverage measures stored listings and canonical vacancies. API usage counts observed requests and reserved attempts, with configured estimated cost where available. Those counts do not measure market coverage or provider billing.
