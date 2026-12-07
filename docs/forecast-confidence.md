# Forecast confidence and uncertainty

US Chess and FIDE Dutch forecasts use the same scenario-stability assessment. Choose the settings you know, mark guesses as assumed, and declare plausible alternatives. Fresh forecasts receive a bounded background assessment; **Analyze confidence** reruns it explicitly. Evaluation does not change the saved tournament, its results or its issued pairings.

The output quantifies three sources of uncertainty:

- **Rules:** the count of uncertain settings and plausible configurations actually declared. A setting marked known stays fixed. US-specific settings do not multiply the number or weight of Dutch cases. Each included procedure has equal total weight, divided equally among its configurations and result completions.
- **Equally good alternatives:** distinct returned candidates with the selected procedural objective share their scenario's weight. Inferior candidates and duplicate assignments do not increase ambiguity. Separate schedules use their own pool alternatives; uncertainty in one pool does not dilute an unrelated player's pool. Dutch supplies its prescribed deterministic assignment for each input rather than an enumeration of all legal pairings.
- **Missing results:** explicit `UNPLAYED` records with reciprocal known opponents and opposite known colors are completed as played White-win/draw/Black-win hypotheses. All three outcomes have equal scenario weight. This is a sensitivity experiment, not a rating-based game-outcome model. Forfeits, absences, unknown opponents and unknown colors are not inferred. Explicit `ADJOURNED` games keep their provisional half-point pairing score.

Opponent support and exact opponent-and-color support are separate. Changing the initial color draw can leave opponent support at 100% while splitting exact assignment support between White and Black. The displayed forecast's opponent receives its own support value; it does not inherit a different modal opponent's percentage.

## Acceleration hypotheses

Native FIDE Dutch analysis can compare ordinary unaccelerated pairings (`none`) with standard native Baku acceleration (`baku`). When acceleration is unconfirmed, this becomes an automatic event axis only if the event length and complete consecutive original pairing numbers are available and there are no nonzero manual virtual points. Each choice is a hypothetical input to the same native engine. It does not confirm that the tournament actually uses either choice or apply an inferred schedule to saved evidence.

An announced acceleration remains fixed unless `eventKnowledge.acceleration` is explicitly marked `assumed`. The optional `eventAlternatives.acceleration` list contains supported none/Baku hypotheses. An applied but unconfirmed Baku guess still gets compared with ordinary pairings. Rule axes and event axes are identified separately in the assessment, and irrelevant US controls do not multiply Dutch acceleration cases.

Reviewed manual virtual points are retained. The analysis does not replace them with an invented standard schedule. Missing event length or original numbers leaves Baku uncertainty unassessed. Arbitrary unknown US Chess acceleration schedules are also unassessed; native FIDE Baku is not silently substituted for a US event.
## Reading the numbers

For a fully evaluated declared scenario space, support is the sum of the relevant scenario/candidate weights. For example, if a player meets the same opponent under two equally weighted settings but changes color between them, opponent support is 100% and each exact assignment has 50% support.

A conditional percentage uses only usable evaluated scenarios as its denominator. It must be read alongside coverage and support ranges. Failed engines, unsupported assumptions, execution limits and unevaluated scenarios retain unknown weight; they are not silently discarded. If one of two equal-weight cases succeeds and one fails, a returned assignment can have 100% conditional support but only a 50–100% support range across the declared model.

A US candidate quota can leave further equal-priority alternatives unexplored. The assessment labels that limitation and widens the support range. An exhaustive result describes the implemented procedural search, not proof of agreement with every director-permitted US choice. Unknown starting order, acceleration, event length or undeclared alternative settings remain explicit limitations; an unbounded unknown is not assigned an invented uniform distribution. In those cases conditional support can still be shown, while overall confidence is left unquantified.

The percentages are **not calibrated probabilities of the arbiter's next pairing**. They measure robustness to the declared assumptions. Establishing an empirical probability would require independent historical events, forecasts made at their original cutoffs, source completeness labels and calibration against the pairings subsequently announced.

## Boundaries and performance

Analysis targets exactly the round after `completedRounds`. Later records retained for replay are excluded from every hypothetical engine input. The original tournament and published evidence remain unchanged.

The scenario count and execution budget are bounded. With no focus player, deterministic spread samples include the endpoints of each procedure's scenario space. With a focus player and pending results, the same budget first tests all draws, then individual White/Black wins while other games remain draws, prioritizing that player's own game when space is tight. Remaining slots use deduplicated spread samples. This targeted subset is not a random or representative sample; conditional percentages describe those tests. The output reports `samplingMethod`, tested counts and weighted coverage. Execution deadlines also apply to the underlying US and native Dutch engines. A failed calculation contributes unknown mass rather than a fabricated candidate.

`focusImpact` compares usable executions differing in exactly one pending outcome, holding all other results and rule/event settings fixed. It distinguishes observed changes in opponent support or assignments, no observed change in matched cases, and untested effects. Partial coverage or incomplete alternatives retain unknown flags. Even a complete comparison concerns the declared hypotheses only; it does not prove that a game cannot affect the director's actual decision. No extra engine calls are made for these comparisons.

For the selected player, each opponent also includes `conditions`: bounded examples of successful scenario completions, retaining all pending results and the actual rule/event choices used. These full witnessed conjunctions are not minimized into unsupported “if and only if” claims. Equal-priority alternatives remain explicit. Finished wins and draws are fixed inputs rather than new branches. Conditions are derived from existing executions, with no additional engine calls.

The live projection wrapper can extend the temporary horizon past published unfinished assignments. A sole missing participant record becomes an explicit participation axis: withdrawal, or a zero/half/full-point unplayed award and return. `projection.unknownParticipation` identifies the missing fact; `eventChoices` and each condition retain the chosen hypothesis. Multiple missing participants and unknown played encounters are not synthesized. Reported totals scoped to the unfinished round do not constrain hypothetical completions. Withdrawal support is separate from a pairing bye. The actual tournament, result ledger and completed-round count remain unchanged.

Data completeness is unavailable when published totals establish points beyond the reviewed history but no eligible known pending-game completion establishes the round boundary. Aggregate points cannot create a fictitious round-one forecast. Otherwise, data completeness is reported separately: complete reviewed player-round records divided by expected participation records, with recorded, resolved, known-opponent and known-color counts. A missing historical opponent or color can make numerical pairing confidence unavailable even when aggregate points are known. Declaring a plausible rules range does not repair missing evidence.

The tests cover conditional support, confidence ranges, failed and quota-limited scenarios, replay cutoff isolation, known pending-game completion, equal-priority alternatives, separate pools, profile weighting, displayed-opponent support, and real US/native Dutch execution.

