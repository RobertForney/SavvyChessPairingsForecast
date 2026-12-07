# Austin Open 2000+ registration test

The [AGCA November Open event URL](https://austin-chess.com/events/agca-november-open-2026-11-14) was evaluated on November 25, 2026, America/Chicago. This is a retrospective test of the current public page, not an archived pre-event registration list. The application code and pairing engine were not changed for this evaluation.

**Rating-policy clarification:** the user confirmed that Published ratings are used for pairings; Live ratings are informational only. The earlier Live-based runs are retained as historical diagnostics, excluded from valid operational forecast alternatives and pairing-accuracy evaluation. The Published-based result remains 0/3 opponent matches.

## Ingestion result

**The URL is insufficient for the current importer.** Both `fetch_feed(url, report_type="registration")` and the same call with `section="Open 2000+"` fail with the existing unsupported-table error. The actual HTTP response is 27,916 bytes and contains an empty Angular `<app-root>`, no static tables and no embedded registration JSON. Its SHA-256 is recorded in the case artifact. The readable event and participants are loaded by the browser afterward.

The public browser view lists 45 registrations across five sections. Selecting **Participants → Open 2000+** displays six entrants and leaves the URL unchanged. The URL therefore does not encode the requested section. A loader must discover/select the registration section explicitly; it must not substitute a standings tab or combine the event's sections into one pool. The pairing report calls this section **2000+**, while the participant selector calls it **Open 2000+**.

A saved, already filtered registration table parses farther: the current generic parser retains all six names and US Chess IDs. Its responsive DOM contains a combined `Name` column, although the desktop view shows First Name and Last Name. However, neither `Published` nor `Live` is a recognized rating header, so every rating remains zero/unknown, with an explicit missing-rating warning. Supplying a section name to this already filtered table only labels it; that does not prove the importer selected the correct section from the original website.

## Captured registration roster

| Registrant | US Chess ID | Published (pairing basis) | Live (informational) |
| --- | --- | ---: | ---: |
| Santhosh Ayyappan | 16959235 | 2271 | 2276 |
| Kai Lan | 30658202 | 2065 | 2072 |
| Shahin Cazares Masoumi | 16669663 | 1994 | 2007 |
| Muhammad Abdur Rahman Kadher Sulaimon | 32149890 | 1871 | 1966 |
| Alan Ni | 30701271 | 1867 | 1948 |
| Yixin Wang | 31926688 | 1871 | 1929 |

All six entrants were retained. A section named 2000+ is not a rating-threshold filter: the source explicitly includes players with lower ratings. The website permits playing up.

The event's Sections and Schedule panels announce four rounds, G/60; d5, for this section. The Rules panel links the US Chess rulebook and permits requested first-round half-point byes. Individual bye requests, definitive starting order, acceleration and initial color remain unconfirmed. Published is the pairing-rating basis under the user's clarification. The forecast runs deliberately select the app's ordinary US Chess Swiss model; that selection is a hypothesis rather than proof of the director's precise procedure.

## Registration-only forecasts

After the URL failure was recorded, the six rendered registration rows were mapped explicitly. **This preparation is manual assistance, not successful URL ingestion.** Published ratings were the primary input, frozen with White-first and Black-first hypotheses before the actual first-round pairings were opened. Live ratings were also tested before the policy clarification; those runs are archived as excluded diagnostics, not plausible pairing inputs. No original-workbook data, scores, game history, ratings copied from the published pairing sheet or starting numbers were supplied to the registration-only runs. The displayed registration row number was not treated as a seed. All six entrants were assumed available because individual availability was not supplied.

| Board | Published ratings, primary White hypothesis | Actual first round, White–Black |
| --- | --- | --- |
| 1 | Ayyappan–Wang | Ni–Ayyappan |
| 2 | Sulaimon–Lan | Lan–Wang |
| 3 | Masoumi–Ni | Sulaimon–Masoumi |

The Published-based forecast produces three games and **0/3 matching opponent pairs**. Black-first reverses the forecast colors but also matches **0/3 opponents**. Color agreement conditional on matching opponents is therefore undefined, rather than a useful accuracy percentage. All six actual players are included in the comparison. The excluded Live-based diagnostic also matched 0/3, but is not part of the operational accuracy result.

The Published vector has an equal-rating group at 1871. The existing deterministic federation-ID fallback was used because original starting order was unknown; the registration row order was not promoted to official pairing order.

## Why the assigned ratings matter

The published first-round sheet uses a different rating vector:

| Player | Published registration (pairing basis) | Live registration (informational) | Rating on actual R1 sheet |
| --- | ---: | ---: | ---: |
| Ayyappan | 2271 | 2276 | 2271 |
| Lan | 2065 | 2072 | **2082** |
| Masoumi | 1994 | 2007 | 1994 |
| Sulaimon | 1871 | 1966 | 1871 |
| Ni | 1867 | 1948 | 1948 |
| Wang | 1871 | 1929 | **1933** |

The current Published registration values differ from the R1 sheet for Lan, Ni and Wang. Published gives the lower-half order Wang/Sulaimon/Ni, while the R1 sheet gives Ni/Wang/Sulaimon. This changes every first-round opponent in this small field. The unresolved issue is the published-rating list/version or other source-data discrepancy, not a choice between Published and Live. The evidence does not establish why the values differ; substituting Live or choosing whichever column fits the results would not resolve it.

A **post-comparison diagnostic**, using only the assigned ratings revealed on the actual pairing sheet, reproduces **3/3 opponent pairs** with the unchanged engine. The predeclared Black-first color option also reproduces all colors; White-first reproduces the opponents but reverses colors. These diagnostic results are excluded from registration-only forecast accuracy. They explain a compatible input ordering, not a successful prospective prediction or proof of the director's algorithm.

Kai Lan and Kai Zhou Lan were reconciled through their identical US Chess ID. Final standings were consulted only for name/ID identity mapping after the forecasts were frozen; their scores, ranks and tiebreaks were not forecast inputs.

## Changes needed

1. **Load the registration data behind the event page.** Add a supported Austin public-data adapter, or a browser-rendering fallback with schema validation. The present HTTP table reader cannot read this client-rendered page. Prefer an explicit public data source when one is available; no backing endpoint was assumed or implemented in this test.
2. **Discover and select sections.** Present the event's section catalog, select Open 2000+, preserve its stable identity, and reconcile its 2000+ report label. Keep registration separate from final standings and current pairings. Never infer section membership from the numerical rating alone.
3. **Map Published to pairing ratings.** Import Published as the pairing-rating source and retain Live only as informational metadata, with provenance/as-of information. Do not substitute Live, take the larger value, or include Live in pairing or confidence alternatives. Explicit reviewed director-assigned overrides remain separate from informational Live values.
4. **Capture operational pairing setup.** Retain the pre-round published-rating snapshot and confirm the applicable published list/version, any explicit assigned-rating overrides, starting order, individual bye/attendance declarations and initial color. The announced four-round section setup can be loaded separately. Published-rating discrepancies require source review rather than a switch to Live. Published R1 assignments can supply reviewed evidence for later-round forecasts, not retroactively repair a claimed blind R1 prediction.

These are required ingestion and setup improvements identified by the test; they were not added to the application during this evaluation. No result-specific rule or opponent override was introduced.

## Artifacts and reproduction

[The case record](../data/austin-agca-20261114-open2000.case.json) contains the original URL failure, structural/parser audits, selected registration rows, pre-comparison freeze manifest and primary-forecast projections, actual R1 evidence and independent comparison results. Original artifact hashes refer to the temporary full captures; repository JSON is normalized text. Raw page HTML and later game results are not registration inputs.

The Published input fixture can be run with the existing benchmark:

```sh
python scripts/benchmark_round_one.py freeze data/austin-agca-20261114-open2000.published-input.json .local/austin-published-W.json --color W
python scripts/benchmark_round_one.py compare .local/austin-published-W.json data/austin-agca-20261114-open2000.truth.json .local/austin-published-comparison.json
```

On this Windows workspace Python 3.13 was used (`py -3.13 -B`). Use `--color B` with a different output filename to reproduce the other predeclared color hypothesis. The Live input and frozen runs remain archived solely to preserve the original experiment; they must not be used as operational forecasts or counted toward pairing accuracy.
