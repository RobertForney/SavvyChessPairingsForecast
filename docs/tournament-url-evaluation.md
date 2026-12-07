# Tournament URL onboarding and first-round evaluation

This evaluation uses the repository's original Louisiana test event to distinguish source ingestion from pairing-engine behavior. The benchmark captures were made on **November 25, 2026, America/Chicago**; UTC timestamps in some artifacts fall on November 26. They are current/post-event captures, not independently archived pre-event registration lists. The result is a retrospective registration-only reconstruction, not a prospective accuracy estimate across tournaments.

## Sources and held-out comparison

The two input paths are the [ChessRoster reports page](https://www.chessroster.com/tournaments/ojVrDd5j2R9x/reports) and the [King Registration event page](https://www.kingregistration.com/event/2026LAStateChamp). King links visibly to its same-event public entry list. The published ChessRoster first-round pairings are the source of truth, saved separately for comparison.

Registration-only inputs contain names, published ratings, federation identities, schedule membership, requested byes and supported announced setup. They contain no played-game history, later standings totals, future pairings or original-workbook overlays. White-first was frozen as the primary default; Black-first was frozen as a separate initial-color hypothesis. The primary candidate was compared directly, without selecting a better-fitting candidate after seeing actual opponents.

The actual first round contains 24 games: eight in Open 3-Day and 16 in Open 4-Day. Both registrations contain 51 entrants, with three published unrated entries and no confirmed original pairing numbers. King explicitly announces seven rounds, a USCF-rated Swiss and merging for round two. Initial color, acceleration, assigned ratings for unrated players and the director's complete ordering choices remain unconfirmed.

## Frozen baseline, before URL adapters

Both original URLs initially failed to yield a supported standings table through the application. Exporting a file externally was therefore necessary for this baseline; these are not successful URL-only tests.

| Baseline condition | Predicted games | Actual opponent pairs matched | By schedule, 3-Day / 4-Day |
| --- | ---: | ---: | --- |
| Existing parser on official registration CSV | 25 | 1 / 24 (4.2%) | 0 / 8; 1 / 16 |
| Official registration fields mapped explicitly | 24 | 20 / 24 (83.3%) | 8 / 8; 12 / 16 |
| King registration fields mapped explicitly | 23 | 16 / 24 (66.7%) | 4 / 8; 12 / 16 |

The old official CSV path did not recognize `Rtng`, did not classify `ID#` as federation identity and ignored requested bye rounds. Its zero ratings and lost availability are ingestion failures, rather than evidence that a properly populated pairing engine matches only one game.

Explicit mapping supplied the published registration fields to the existing engine without modifying its pairing logic. The official baseline still differs on four boards: two involve the ordering of players without published numeric ratings, and two interchange the opponents of the top two seeds. The available registrations do not establish the director's explanation for these choices. Missing original pairing order, assigned ratings and director decisions remain limitations; the comparison does not prove that all four differences have one cause.

King additionally lists Tagorda as requesting a first-round half-point bye, while the official first-round sheet assigns him a game. Honoring the registration request changes the 3-Day pool and leads to an additional pairing-allocated bye. This is conflicting source evidence, not a reason to silently rewrite the registration from the answer sheet.

With White-first, all matched baseline games also match their published colors. Black-first retains the same opponent matches and reverses their colors. This does not establish certainty about an unannounced initial color draw.

## Automatic application paths added after the baseline

The application now has publisher adapters rather than requiring this event's manual CSV mapping:

- **ChessRoster:** read the public literal JSON already embedded in the reports HTML. No JavaScript execution, browser session, authenticated API or tournament-specific player table is needed. Registration mode excludes opponents, game results, standings scores and completed-round counters. Pairings and standings modes map explicit published history separately.
- **King Registration:** follow the visible same-event public Entry List link from the supplied event URL, parse the static registration table and read explicit event announcements. Names, federation IDs, ratings, schedule membership and requested bye points survive the preview.
- **Shared review:** source changes produce a preview before application. Existing reviewed settings win on conflicts. Provider facts and forecast hypotheses have distinct labels. New identities use explicit federation membership when available so reordering a roster does not change an internal tie fallback; federation ID is still not claimed as the director's original pairing number.

For combined ChessRoster sibling schedules, a separate-pool hypothesis applies only through round one. The page does not by itself establish a later merge policy. Confirm that policy before forecasting another round. The King announcement supplies the actual merge-at-round-two fact. A public US Chess membership link can support an explicitly assumed US Chess profile; it is not a publisher announcement of the complete pairing procedure.

### Post-adapter URL-only verification

Both original URLs passed the actual browser → API → public page → preview → apply → forecast flow from independent empty workspaces. No CSV download, manual field mapping, entered ratings, schedule labels or original-workbook overlay was needed.

| Live URL registration import | Entrants / numeric ratings | Requested byes, all rounds / R1 | Predicted R1 games | Actual games matched |
| --- | ---: | ---: | ---: | ---: |
| ChessRoster reports URL | 51 / 48 | 14 / 3 | 24 | **20 / 24 (83.3%)** |
| King Registration event URL | 51 / 48 | 16 / 4 | 23 | **16 / 24 (66.7%)** |

Both imports contained **zero game records and zero completed rounds**. The live forecast assignments, including colors, exactly reproduced their corresponding primary frozen mapped baselines. The results therefore demonstrate successful source-to-forecast ingestion without adjusting the engine to the held-out answers. They do not establish the director's unknown inputs or a calibrated probability.

The same ChessRoster URL in **Published pairings and results** mode, with **Source round = 1**, then imported 51 player-round records: all **24 games with the correct opponents and colors**, plus the three actual half-point byes. No later-round records or later standings totals were imported.

The combined-source workflow correctly stopped a round-two forecast while the retained King first-round bye request contradicted Tagorda's actual game. In the manual editor, an explicit reviewed correction cancelled only that superseded round-one request. All 51 published outcomes/assignments and future requests remained unchanged; the correction was recorded in the audit history. The app then generated **25 round-two games with no blocking history issues and no round-one rematches**, using the announced round-two merge. That run used 9,812 search nodes and 715 ms; this is one local run, not a general performance guarantee. Round-two prediction accuracy was not evaluated here.

A separate hypothetical two-board opponent swap was previewed and discarded. Its four player records became reciprocal **UNPLAYED** assignments, and the previous wins/losses were not carried to different opponents. Applying a change that discards outcomes or cancels requests requires explicit review acknowledgement.

Verification passed **471 Python tests**, every JavaScript suite (including 22 service-worker checks), desktop browser checks and a 375-pixel mobile check. The mobile page had no horizontal overflow and editor controls used 16-pixel text. The browser console had no warnings or errors. Browser testing also found and fixed event creation with an unknown initial color.

Machine-readable results, source selections, input hashes and code hashes are in [the live URL verification record](../data/la-state-2026-r1.url-verification.json). The screenshot of the hypothetical, unapplied correction is supporting UI evidence; it is not a corrected official result.

Confidence remains partial when starting order and other setup are unknown. Conditional stability across declared hypotheses must not be reported as real-world pairing accuracy.

## Reproduction and artifacts

The `data/la-state-2026-r1.*` files contain the frozen registration exports, explicitly mapped inputs, original parser audit, W/B forecasts, held-out truth and board-level comparison. In particular, `la-state-2026-r1.baseline-boards.csv` lists every actual board and whether its opponents and colors matched. The original workbook is not an input to this benchmark.

Run from the repository root with a supported Python environment; Python 3.13 was used for verification. On Windows, `py -3.13` can replace `python` below.

```sh
python scripts/benchmark_round_one.py freeze data/la-state-2026-r1.official-current-parser.json .local/r1-original-parser.json --color W
python scripts/benchmark_round_one.py compare .local/r1-original-parser.json data/la-state-2026-r1.truth.json .local/r1-original-comparison.json
python scripts/benchmark_round_one.py freeze data/la-state-2026-r1.official-mapped.json .local/r1-official.json --color W
python scripts/benchmark_round_one.py compare .local/r1-official.json data/la-state-2026-r1.truth.json .local/r1-official-comparison.json
python scripts/benchmark_round_one.py freeze data/la-state-2026-r1.king-mapped.json .local/r1-king.json --color W
python scripts/benchmark_round_one.py compare .local/r1-king.json data/la-state-2026-r1.truth.json .local/r1-king-comparison.json
```

Use `--color B` with a different output filename to reproduce the second frozen color hypothesis. These commands run the fixed-input benchmark without fetching websites. The benchmark tool rejects completed-round/game-history input and later positive standings scores before calculating round one. It is not a website adapter.

The production adapters and shared normalized tournament contract contain no hardcoded Louisiana entrant list, actual-pairing overlay or event-ID lookup table. Synthetic fixtures for other event names and schedule labels exercise the same behavior. CCA, Biel and Citges/Sitges have not been verified as publisher integrations; recognizing a general format is not a claim that those sites work automatically.

## Operational correction after publication

Use Follow's **Data to import** selector to keep registration-only forecasting distinct from importing published pairings. For a first-round comparison, select **Published pairings and results**, set **Source round** to `1`, and review the separate update. Do not use those assignments to repair the registration input and then report the repaired forecast as a blind prediction.

If the director changes a published encounter, **Players & results → Correct published pairings & results** provides an explicit round editor. Load the round, retain every unchanged board and bye, edit the actual assignments and give the correction source or reason. Changing opponents resets the board to Unknown/unplayed; an abandoned encounter's outcome cannot silently move to its replacement. A new known outcome requires explicit verification. Review the complete correction preview and acknowledge affected outcomes and contradictory bye requests before applying it. A contradictory request can be cancelled for that round through this explicit review; normal source refreshes do not revoke it automatically.

The current workspace validator and forecasting layer still limit an individual section to 200 players. This sample verifies 51; it does not validate large-field performance or every publisher layout. Text CSV captures use normalized UTF-8/newlines; recorded original-download hashes identify the original bytes rather than the normalized repository text.
