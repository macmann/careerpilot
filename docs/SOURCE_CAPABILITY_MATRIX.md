# Source capability matrix

| Source | Available method | Validation | Credentials and constraints |
| --- | --- | --- | --- |
| LinkedIn | Direct URL, native alert, pasted JD | URL and alert fixtures | Automated retrieval requires authorized access. Easy Apply is represented as candidate-provided metadata. |
| Indeed | Direct URL with job key, native alert, pasted JD | URL and alert fixtures | Automated retrieval requires authorized access. Hosted apply is represented as candidate-provided metadata. |
| Stepstone | Direct URL with a listing ID when recognizable, native alert, pasted JD | URL and alert fixtures | Automated retrieval requires authorized access. German and English content can be stored. |
| Greenhouse | Public Job Board feed, direct URL and pasted JD | Fixture verified. Live Cloud request blocked by egress policy. | Public board token and candidate confirmation of employer authorization. Global endpoint. |
| Lever | Public Postings feed, direct URL and pasted JD | Fixture verified. Live Cloud request blocked by egress policy. | Public site identifier and candidate confirmation of employer authorization. Global and EU endpoints. |
| Other ATS | Manual URL and JD | Generic import covered | An automated adapter requires a documented and authorized endpoint. |

Employer feed availability is observed through validation or discovery. Discovery results may be configured, completed, limited or temporarily unavailable. Application submission permissions are independent of feed access.

## Application execution capability

Greenhouse, Lever, Personio, LinkedIn, Indeed, Stepstone and generic HTTPS destinations currently route to manual handoff. Controlled fixture API and browser methods are enabled only in the isolated test overlay. See [ATS capabilities](ATS_ADAPTERS.md).
