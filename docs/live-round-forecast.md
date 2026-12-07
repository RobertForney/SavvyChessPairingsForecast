# Forecast the next round while games are still being played

This workflow uses **Follow tournament** in the app. The Python pairing backend performs the analysis. Users do not need this chat or a Python console to import reports, enter results or recalculate possible opponents.

## Start from a section's published report

1. Open **Follow tournament**, start an event and save its name and section. Leave unannounced setup details unknown.
2. Under **Import tournament data by URL**, paste the section's ChessRoster current-pairings link. The app recognizes that it contains **Published pairings and results**. For an ongoing event, use that mode rather than Registration list.
3. Set **Source round** to the latest paired round. For the Texas Thanksgiving round-three walkthrough, enter `2`. This imports completed round-one history and published round-two assignments while excluding later records and standings totals.
4. Choose **Check published standings**, review the section, names, ratings, results and warnings, then choose **Apply reviewed standings**.
5. At the top of Follow, choose your name in **Forecast for**. Selection saves immediately and refreshes your personal forecast. Keep unknown starting numbers, acceleration and procedure variations labeled as assumptions.

Example source links:

- [Texas Thanksgiving Open(2100+)](https://www.chessroster.com/tournaments/wSL1pf8EQkdK/reports?section=3&reportType=current-pairings)
- [Texas Thanksgiving U1300](https://www.chessroster.com/tournaments/wSL1pf8EQkdK/reports?section=2&reportType=current-pairings)

The browser workspace holds one section. Keep sections in independent workspaces when following both at once. The Python director run described elsewhere is for locally issued rounds; it does not turn practice pairings into official published history.

## Read the round-three scenario forecast

After applying an import, Follow brings **Published round 2 pairings & results** into view. Each published round has its own **Round 1, Round 2, … tab**, containing that round's White and Black players, known results and pending games. Byes appear separately beneath the games.

The next card, **Round 3 ranked opponent possibilities**, shows the selected player's forecast automatically. **View forecast ↓** jumps to it; the main **Forecast** page shows the same future-round analysis while the current round is unfinished. Opponents are ranked by conditional support in assessed scenarios. Each card shows an **Example route to this opponent**: a complete tested combination of remaining game outcomes, the player's tested colors, and the rule and participation assumptions. More tested routes can be expanded. These are observed examples, rather than necessary conditions or guarantees.

Saving a result, choosing a player, applying source data or saving settings refreshes the ranking, including when changes are made on another page. Saved outcomes remain fixed, and the remaining conditions shorten as results arrive. An update already running finishes before the newest saved inputs are assessed; intermediate saves are combined and obsolete responses are discarded. **Recalculate round 3 forecast** is an optional retry. A complete candidate appears when completed history permits it.

**What can change this forecast?** lists missing results and assumptions alongside the forecast. With a player selected, controlled scenario comparisons identify unfinished games observed to change that player's modeled opponent support or assignment. Other game results and rule choices are held fixed for each comparison. Unmatched or incomplete cases remain uncertain; no observed change does not establish that a game is irrelevant. Focused sampling tests an all-draw baseline and individual result changes within the existing analysis budget. Its percentages describe those assessed hypotheses, rather than a representative sample or a probability of the official pairing.

**Forecast confidence, coverage & assumptions** expands the detailed analysis; event settings and source controls remain below the main cards.

Round two remains unfinished in the saved event. The analysis temporarily completes each known pending encounter as a played White win, draw or Black win and generates round-three assignments for those hypotheses. It never saves hypothetical outcomes. Known encounters need reciprocal opponents and colors. If unfinished-game analysis was disabled, **Forecast with unfinished games** enables these outcome branches.

When exactly one otherwise unassigned player lacks a current-round record, the forecast explicitly compares withdrawal before that round with zero-, half- and full-point unplayed awards followed by returning next round. A notice names the missing participation record, and every example route states its participation choice. Confirm the player's actual bye, absence or withdrawal to narrow these possibilities. Unknown played opponents, new entrants and multiple missing assignments are outside these hypotheses and still require evidence. None of the participation assumptions changes saved history or the completed-round boundary.

Read **scenario coverage** alongside opponent support. Six unresolved games already have 729 possible W/D/L outcome combinations; eleven have 177,147, before variations in pairing rules. The calculation has a scenario and time budget, so early assessments cover a fraction of the possibilities. A leading opponent in the assessed cases is not a calibrated probability or a guaranteed pairing. Unknown rules and unassessed cases remain visible.

## Enter results as they arrive

1. In **Follow tournament**, choose the round tab, then **Enter results** beside its pairings. No page change is needed.
2. Find the game by the White and Black player names and choose its confirmed result. Leave unfinished games **Result pending**. Opponents and colors stay fixed; only changed game outcomes are submitted.
3. Optionally describe the result source, then choose **Review results**. Inspect the changes and choose **Save results**. Changing a previously recorded outcome requires an explicit review acknowledgement.
4. The forecast refreshes from the saved history. Entering one confirmed result removes that game's outcome branches and preserves every other game, bye, request and round.
5. When every participant has a final result and the history passes its checks, saving marks the round complete automatically. Round three can then be forecast from completed history.

Use **Correct pairings or byes** for assignment corrections or manual pairing entry. Games with unknown or inconsistent colors require that advanced review before their results can be entered. A roster-only import shows **No pairings imported** with direct actions to import or enter assignments.

**Follow live results automatically**, beside the player selector, checks the saved public URL every two minutes while Follow is open. **Check live now** performs a check immediately. New published assignments and confirmed results on unchanged boards can be applied automatically, refreshing the forecast. Corrections to recorded outcomes, opponents, colors or setup require review. Unknown source cells do not erase reviewed local results. Unsaved result or settings edits pause application; an update arriving during entry is retained for review.

A saved source-round cutoff remains visible beside these controls. **Follow latest published rounds** removes both that saved cutoff and any `round` parameter in the URL. Keep a cutoff when replaying the round-three example; clear it to follow the event as later rounds are published. Use **Update from URL** for changing the source, file/paste imports and reviewing corrections.

## Run the prepared local walkthrough

The repository's normal server can use a dedicated state file for each section:

```powershell
py -3.13 -m app.server --port 8023 --state-file .local/texas-third-round/open-state.json
py -3.13 -m app.server --port 8022 --state-file .local/texas-third-round/u1300-state.json
```

Run these in separate terminals using a supported installed interpreter. Open the corresponding loopback URL and follow the on-screen instructions. These prepared files contain actual published history through round two, with unentered results left unknown. The separate `ui-demo-state.json` is explicitly for synthetic UI verification; it must not be used as official history.

The reusable API accepts an optional `targetRound` in `POST /api/confidence`. By default it analyzes the round after the imported pending assignments. Projection metadata separates actual completed rounds from the temporary analysis horizon. Every result or rule update invalidates the previous assessment, and the API rejects stale input snapshots.
