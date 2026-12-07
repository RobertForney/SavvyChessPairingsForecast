# Following published standings

`app.feeds` parses and previews incoming standings without applying them. A publisher snapshot is evidence at a moment in time. Published points, row positions and absent names cannot establish game history, initial pairing numbers or withdrawal dates.

## Supported source paths

`parse_feed_bytes(data, filename, section=None, source_url=None, *, registration=False, provider=None)` accepts the existing normalized JSON, TRF and workbook formats, plus recognizable static HTML, CSV and TSV standings tables. `parse_feed_rows(rows, filename, section=None, *, registration=False, provider=None)` exposes the same table mapping to generic worksheet readers. Tables need an explicit player/name header. Ratings, points, membership IDs and R1/R2/etc. columns are optional.

Supported round-token examples are `W12w`, `D3b`, `L4`, `W 12 ⚪️`, `12w1`, `3b½`, `BYE`, `HBYE`, `U` and `UNPLAYED`. Unknown layouts fail with a reviewable error. A numeric result in a labelled round column retains the outcome with unknown opponent/color; it is not a complete pairing history. A totals-only table imports the roster and scoped published points without synthesizing any games.

HTML imports require one recognizable section, or an explicit table label/index when multiple sections exist. An explicit Section/Group column is filtered to the chosen section; mixed sections are rejected when no section is selected. Source table labels remain attributed, and a heading that differs from the requested section is flagged for review because a heading may identify the event instead. Hidden script/style content is ignored. A JavaScript-only ratings shell cannot be parsed as if it contained a crosstable. A dedicated publisher adapter may instead read explicit public literal JSON embedded in the HTML, as ChessRoster does. This does not execute JavaScript or call undocumented publisher APIs. Other unsupported pages need a publisher export or saved rendered table. An authenticated US Chess API integration is not supplied.

`fetch_feed(url, section=None, report_type=None, round_filter=None)` uses the shared HTTPS downloader with explicit public-source support, public-address validation, pinned TLS resolution, redirect validation and the 8 MB limit. Its cache age is 30 seconds. Fetching is user initiated; this module does not start background polling or write tournament state.

## Publisher adapters and registration-only imports

The Follow source form accepts registration, pairings or standings URLs, with a **Data to import** selector: registration, published pairings/results, standings/history, or the report selected by the URL. **Source section** is optional and independent of the tournament's display section. A blank selection may detect one section or one family of schedule variants; unrelated sections still require an explicit selection. **Source round** limits supported published history; use `1` when comparing round one and leave it blank for registration-only onboarding. The saved selection is reused by optional checks.

King Registration event URLs follow only the visible same-event public Entry List link. The entry-list table supplies ratings, explicit US Chess IDs, schedule membership and requested byes; event text may supply unambiguous round count, USCF Swiss procedure and merge announcements. ChessRoster reports read public literal JSON embedded in the page, mapping registration, pairings and standings separately. Neither adapter needs a signed-in session or browser JavaScript execution. Site layouts can change; unsupported payloads fail with an explanation.

Registration mode is deliberately roster-only. Scores and game-history columns are discarded with a warning rather than becoming first-round evidence. `Rtng` is a supported rating header. Ambiguous `ID#` becomes a US Chess member field only in the explicit ChessRoster provider context. Missing/unrated values remain unknown and visible. A column named `Byes` requires registration context; explicit requested/scheduled bye-round columns support round lists and `0pt:`, `0.5pt:` and `1pt:` groups. ChessRoster's explicit `z` suffix is zero points only in its provider context. Invalid or duplicate round notation requires review instead of silently assigning points.

For sources with separate Published and Live ratings, the required pairing policy is **Published for pairings; Live for information only**. A loader must preserve their distinct roles and the applicable published-list date/version. Live must not influence pairing order, replace Published, or become a pairing/confidence alternative. Reviewed director-assigned pairing ratings are explicit overrides, not automatic Live substitutions. This is required ingestion behavior; the generic parser does not yet recognize the Austin Published/Live headers, as recorded in [the Austin evaluation](austin-open-registration-evaluation.md).

Registration rows such as `Open 3-Day` and `Open 4-Day` may be retained together as one section with distinct player schedules. `Open` and `U1800` are not combined automatically. Registration schedule membership alone does not prove when pools merge. A ChessRoster sibling-pool hypothesis is scoped through round one; later forecasts require a confirmed policy. King event announcements can establish the merge round. Assumed procedure/pool settings remain labelled separately from explicit publisher facts.

The November 25, 2026 Louisiana reconstruction and reproducible fixtures are documented in [the tournament URL evaluation](tournament-url-evaluation.md). CCA, Biel and Sitges publisher pages have not been verified.

## Identity and merge rules

`preview_feed(current, incoming, source_url=None)` returns a proposed tournament, base snapshot hash, summary, `autoApplySafe` and `autoApplyReasons`. Application is a separate action. Initial imports and corrections require review. Live following may automatically apply complete new assignments or final results on unchanged published boards; the server rechecks eligibility when `automatic: true` is sent. Changes to reviewed outcomes, identities, setup or ambiguous coverage require review. The base hash rejects proposals prepared before other saved changes.

Players match through exact US Chess/FIDE membership IDs first, then an exact normalized name only when that name identifies one existing player. Conflicting membership identities, duplicate incoming members and ambiguous names require identity review. Incoming row numbers resolve the incoming snapshot's opponents before remapping them to stable internal IDs; changing final ranks therefore does not rename players or attach results to someone else.

Existing starting numbers, assigned ratings, schedules, teams, dated participation declarations, requested byes, restrictions and tracking preferences remain intact. Unknown setup fields can be populated when an incoming source explicitly provides them. A header called `seed`, `TPN` or `initial pairing number` supplies starting order; a header called `rank`, `#`, `Nr` or `No` does not. Existing reviewed values win if a subsequent source disagrees, and the discrepancy is listed for review. Unknown ratings can be learned from a subsequent source without overwriting assigned pairing ratings. New players use explicit federation identity when available for a stable internal ID; reordered source rows therefore do not alter that fallback. This does not establish the original seed order. An empty default event can learn its name/section and previously unknown announced setup from supported providers, while custom names and reviewed settings remain intact.

Requested-bye updates can add new per-round declarations. Conflicting reviewed points remain intact and appear in setup differences; a blank/partial source does not cancel a request. Explicit manual round correction can cancel a contradictory request after review.

Partial sources do not delete earlier rounds or remove players missing from the latest roster. A blank color does not erase a previously reviewed color for the same encounter. A pending row does not erase a reviewed final result. A source correction to an existing result is shown with both values in the preview. Duplicated source round records require reconciliation rather than selecting the last row silently.

Completed rounds advance only through contiguous merged final-outcome history after an eligible live update or reviewed preview is applied. A correction that breaks a previously committed cutoff is flagged; the existing cutoff is retained so normal history validation can block the contradictory forecast. Complete outcomes alone do not imply that opponent identities, colors or setup are sufficient to calculate reliable pairings.

Published totals are retained as `sourceReportedScore` with `sourceReportedRound`. They do not become an initial score, inferred result or pairing score. `U` is retained as zero-point unspecified availability and does not create a scheduled bye or withdrawal. Differences between published totals and available history remain visible warnings.

Each reviewed refresh attributes its own warnings under `provenance.lastStandingsRefresh.warningMessages`. A subsequent refresh replaces those generated warnings with current findings while preserving unrelated manual warnings. A roster-only or score-mismatch warning therefore clears once new evidence resolves it.

## Preview contract

The summary includes added/updated players, added/corrected/unchanged results, identity matches, source corrections, unresolved conflicts, missing history/colors, preserved absent players, setup differences, learned facts/labelled hypotheses, requested-bye additions/conflicts, source metadata and the old/proposed completed-round cutoffs. `requiresReview` is always true. Nothing in the preview function persists a source or changes the active workspace.

Run `python -m unittest discover -s tests -p test_feeds.py -v` for independent changing-rank, partial-feed, membership-conflict, totals-only and missing-evidence fixtures.
