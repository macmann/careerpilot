# JobRovo design system

Tokens live in `frontend/app/globals.css`.

| Colour | Hex |
| --- | --- |
| Obsidian Navy | `#0B192C` |
| Electric Cobalt | `#1D63ED` |
| Royal Indigo | `#1649C8` |
| Pulse Cyan | `#00A8C6` |
| Growth Emerald | `#18B888` |
| Cloud Mist | `#F4F7FB` |
| Slate Graphite | `#475569` |
| White | `#FFFFFF` |
| Slate | `#1E293B` |

Momentum Spectrum runs at 135° from `#1649C8` through `#1D63ED` at 42%, `#00A8C6` at 74% and `#18B888` at 100%. Obsidian Vault runs at 145° through `#061024`, `#0D2558` at 55%, and `#1649C8`. Clean Canvas Tint runs at 180° from `#F8FAFC` to `#EFF6FF`. Gradients are used for the sign-in panel, dashboard cards and professional-match progress. Actions use solid colours.

Plus Jakarta Sans sets headings. Inter sets body text, forms and controls. The Latin and Latin Extended variable WOFF2 assets are vendored from Fontsource 5.3.1, with their SIL Open Font License text under `frontend/app/fonts/`. Other scripts fall back to the system stack. No external font request is required.

Use 8 px control and 12 px card radii, visible focus rings and text labels on status chips. Navy and slate carry hierarchy. Reserve semantic green for positive states. Use visible warning or error labels for reviews, uncertainty and rejection. Checked controls, disabled actions and form edges have dedicated styles. Metrics and tabular data use tabular numerals.

## Phase 11.2 dashboard and controls

Dashboard discovery, pipeline activity, and recruitment analytics share compact metric cards and breakdown rows. Agent totals correspond to reserved backend stages. Application analytics keeps real data and controlled fixtures separate and renders unavailable ratios explicitly. The vacancy toolbar keeps its existing query parameters and resets to page one when filters change.

The candidate profile and scheduling forms use a shared searchable regional selector. Time zones use the IANA zone table, browser-supported identifiers, and offsets calculated at display time. The locale picker offers common BCP 47 choices and preserves a saved value verbatim, including older language-only or underscore forms. The application locale does not set the interface language or substitute for verified proficiency.

Validation used the isolated test stack. Twelve Chromium workspace tests passed, including profile preference persistence, invalid values, filter reset and pagination. All 18 discovery and assessment regressions passed. After correcting the mobile dropdown placement in visual review, the final build passed 40 layout checks across dashboard, Agent, Discovered Jobs, Analytics and Candidate Profile at 1920, 1366, 768 and 390 px in both themes. The recheck also verified mobile dropdown placement and preserved legacy `de` and `US/Eastern` values on save. Screenshots show a populated vacancy list and empty analytics cohorts. Live production and populated analytics visual validation remain open.
