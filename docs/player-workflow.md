# Following a tournament as a player

The primary workflow starts with the event a player is joining. Historical replay and the Louisiana sources are optional examples for checking behavior.

## Before the roster is published

Open **Follow** and enter the tournament name. Section, your name/member ID and the published results URL can be added when known. Save the event with no players and no opponents. The app does not create placeholder opponents or treat the absence of published pairings as a data error.

Leave unannounced details at **Not known yet**. This includes the total rounds, pairing procedure, initial color draw, acceleration, original pairing order and schedule merge. A published standings rank is not an original pairing number. Confirming that order requires actual original numbers. Different schedules require an explicit decision about whether they pair separately, share a pool or merge at a particular round.

The acceleration choices are unknown, none, native FIDE Baku, or manual virtual points. Baku requires a confirmed event length and the FIDE Dutch procedure. Manual points are configured in Players & results; selecting no acceleration cannot silently retain conflicting virtual points.

US Chess Swiss and FIDE Dutch Swiss have forecasting engines. An event with another format can be followed, but it requires an appropriate engine before the app can claim valid predictions for that format.

## As results appear

Paste the registration, pairings or standings URL into Follow, choose **Data to import**, then choose **Check published standings**. Registration list imports only the roster and declared setup/availability; published pairings/results and standings/history import explicit game evidence. The automatic option uses the report selected by the URL. Supported public King Registration and ChessRoster pages have dedicated adapters; recognizable exports and static tables also work. Other JavaScript-only pages or authenticated sources may require a downloadable export or pasted supported table. The app reports unsupported layouts instead of guessing results.

Use **Source section** when a source contains unrelated sections. It is independent of your event's display section; leave it blank to detect one section or one family of schedules. Set **Source round** to `1` to inspect only published round-one history, or leave it blank for all supported history. Registration imports do not bring in results. The selected report, section and round are saved after applying the update. Preview the roster and result changes, including any corrections to previously recorded results, then choose **Apply reviewed standings**. A preview does not change the workspace. An expired preview or a preview made before settings/results changed must be fetched and reviewed again.

A supported source can populate an empty default event's name/section and learn unknown explicit announcements. It leaves unannounced initial color, acceleration and starting order uncertain. A ChessRoster assumption that sibling schedules pair separately is valid only through round one; confirm later pool/merge choices. King's announced merge round can provide that fact.

The merge preserves confirmed event setup, identifies players using stable federation identities or unambiguous names, and retains earlier evidence absent from a partial update. Missing players do not become withdrawals. Final ranking does not replace the original pairing order. Standings totals alone do not establish opponents, results or played colors.

**Follow live results automatically**, above the round tabs, checks the saved URL every two minutes while Follow is open. Routine new assignments and confirmed results on unchanged boards refresh the saved history and forecast automatically. Corrections to recorded outcomes, assignments, identities or setup remain for review. Unsaved edits pause application; an update arriving during entry waits for review. **Check live now** checks immediately. Any saved historical round cutoff stays visible; **Follow latest published rounds** clears it and the URL's round filter.

When a check finds a later published round that needs review, Follow displays a banner above the pairings. The review shows three separate values: the latest published round, the rounds recorded complete, and the round to forecast after applying the update. Open the review and apply it to make those pairings part of the saved event. A missing player's assignment can require review even when every published board is unchanged; it does not establish a withdrawal or bye. The forecast can then compare explicitly labeled participation hypotheses where supported.

The published-round table follows new rounds when you were viewing the previous latest round. If you were reviewing an earlier round, it keeps your selection and offers a jump to the latest pairings. Publishing round six advances the forecast to round seven without marking unfinished round-six games complete. When the final round is published, Follow shows that round in progress instead of forecasting pairings beyond the configured event length.

## Find your next opponent

Choose your name in **Forecast for** at the top of Follow. It saves immediately and refreshes your personal forecast. **View forecast ↓** jumps to the opponent options below the round tabs. Saved manual results, applied source updates and settings changes automatically recalculate that forecast; unfinished drafts are explicitly excluded until saved. This is a prediction, not an official pairing assignment.

Player names carry their known recorded points and due-color preference. Points include saved results in an unfinished round; an asterisk marks pending, missing or provisional score information. Due W/B comes from recorded played colors: equalize an imbalance, otherwise alternate the last color. A dash means no preference and a question mark means incomplete history. Assigned colors on pending games and unplayed awards do not count as played colors. Due color is a preference, so the pairing procedure can assign the other side. Historical replay and issued-round views label the round cutoff used for their badges.

Each tested opponent route separately shows both players' **scenario points** before the forecast round and their actual **White/Black assignment** in that tested completion. These can differ from the current name badges because unfinished games have hypothetical outcomes in the scenario. Multiple witnessed color allocations remain separate. Older saved analyses without those details ask for recalculation rather than substituting a score or inferring an assigned color from the due color.

The forecast lists pending games observed to change your modeled opponent support or assignment in controlled comparisons. Other outcomes and settings are held fixed. Limited or untested effects remain uncertain, and rule assumptions and scenario coverage stay visible beside the prediction.

Confirm known byes, withdrawals and event details as announcements become available. If the director's exact setup is still unknown, any supported forecast hypothesis remains labelled. Current results can establish a next-round forecast without the next round's opponents being known.

Unfinished games, missing opponent history or missing played colors can prevent a reliable complete forecast. The app shows what is missing. It does not turn aggregate scores or a later published pairing into the evidence used for an earlier forecast.

## Correct a changed published pairing

Open **Players & results → Correct published pairings & results**, choose the round and **Load round**. Keep every unchanged board and bye in the editor: applying the review replaces that round's recorded assignments. Other rounds and next-round restrictions remain intact.

Change the actual players/colors, enter the published outcome only when verified, and add the correction source or reason. Changing opponents resets the board's outcome to Unknown/unplayed. Assigned colors on unfinished games do not count as played color history. A changed encounter cannot inherit the abandoned encounter's result.

Choose **Review round correction**, inspect every changed/removed outcome and any contradictory requested bye, and acknowledge those changes when required. Then choose **Apply reviewed correction**. A conflicting bye request can be cancelled explicitly for that round; routine feed updates preserve existing requests. Only mark the next recorded round complete when every participant has a reviewed final outcome. Corrections for events created in Run tournament use that feature's managed-event controls.

The [Louisiana URL evaluation](tournament-url-evaluation.md) separates frozen registration-only predictions from importing the published answer sheet. Its baseline numbers are retrospective and should not be treated as a general prospective accuracy guarantee.

## Connection and storage

New checks, edits, imports and forecasts use the pairing backend. An installed mobile web app can show a previously saved view without a connection, clearly marked read only. Such a view may be stale. Source checks are not queued for later submission.

The current server holds one active tournament workspace. Starting another event replaces that active workspace; export the existing event first if it needs to be retained. Browser and device setup is described in [platform support](platforms.md).

## Verification

`node tests/test_follow_ui.js` exercises unknown setup, event creation without opponents, escaped source text, source checks that do not apply results, reviewed application, correction notices, optional polling, offline blocking and stale-forecast suppression. Backend identity/merge and pairing-procedure tests check the corresponding data boundaries.
