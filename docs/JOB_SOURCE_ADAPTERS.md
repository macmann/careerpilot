# Job source adapters

## Employer feeds

The candidate authorizes a public board under **Discovered Jobs → Discovery settings and runs**. Set the employer name, adapter, public board account, region and optional country. Use **Validate an employer feed** to make one bounded sample request. Discovery reads the documented Greenhouse Job Board API and Lever Postings API. Greenhouse uses the global board endpoint. Lever supports global and EU endpoints. These endpoints use public board identifiers.

- [Greenhouse Job Board API](https://developer.greenhouse.io/job-board.html)
- [Lever Postings API](https://github.com/lever/postings-api)

The adapter registry declares supported methods and public board routing. Feeds have fixed request destinations and fetch a bounded listing sample in one response. Query keywords and supported fields filter the sample locally. Prefer narrow authorized employer boards. Larger feeds can require higher size and listing limits, within the configured maximums.

## Manual, alert and previous application imports

Open **Discovered Jobs → Import jobs**. Enter a direct vacancy URL or provide an employer and title, with an optional JD and application URL. Pasted HTML supports JobPosting JSON-LD and a plain-text fallback. Private board URLs are saved without server-side retrieval. Import alerts as pasted plain text, HTML or email source, or select a small .eml file and load its text. Direct supported vacancy links are extracted without opening links or remote tracking resources. The alert checksum prevents repeated processing.

A known Greenhouse or Lever vacancy can be refreshed through **Refresh from employer feed** when the corresponding board is authorized. A missing vacancy in one sample leaves historical availability intact. A failed board yields a source-specific error and successful results from other boards remain stored.

For a previous application, enter the vacancy, date and known outcome. Future submissions must honor the imported application marker. Existing vacancies can also be marked as previously applied from their detail view.

Cloud feed probes were blocked by its network policy. Fixture validation covers the adapter conversion paths. Enable and verify the actual employer feeds on the target host before arranging a production schedule.
