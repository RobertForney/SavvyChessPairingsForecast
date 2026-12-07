# Pairing priorities and forecast hypotheses

The US Chess and FIDE Dutch profiles use ordered procedures. A lower-priority improvement cannot simply compensate for violating a higher-priority rule. Their priorities are displayed as an ordered list, not interchangeable numeric weights. Custom constraint matching remains a separate exploratory procedure.

The US Chess baseline follows the hierarchy in rules 27A1–27A5: avoid repeat encounters, pair equal scores, use the upper/lower-half structure, equalize colors, then alternate colors, subject to the documented exceptions. Defaults retain ordinary color policy, look-ahead adjustment, shift transpositions and 80/200-point switch limits. Optional equalization-over-ratings and last-round overrides start off. These are the app's rule-based baseline; it has no empirical survey establishing which variations every organizer most often selects. [US Chess 2026 rules](https://new.uschess.org/sites/default/files/media/documents/us-chess-rule-book-online-2026.pdf)

FIDE Dutch retains its prescribed absolute criteria and ordered C1–C21 procedure, including the specified candidate-generation sequence as the final tie resolution. Its score-bracket, color and float priorities cannot be reordered while retaining the FIDE Dutch label. For fixed supported inputs the native engine returns the prescribed assignment. Uncertainty concerns those inputs and supported settings, rather than an invented set of equally discretionary native alternatives. [FIDE Dutch rules effective February 1, 2026](https://handbook.fide.com/chapter/C0403202602)

## Customize a forecast

Follow and Forecast share a catalog of the settings supported by each engine. The controls distinguish procedure choices, optional variations, custom restrictions and execution limits. Inapplicable US controls do not act as FIDE tuning parameters. The Dutch starting-order default uses original tournament pairing numbers and its candidate count is one.

Mark an uncertain supported choice as **Assumed** and enter the plausible alternatives you want compared. Mark it **Known** when the organizer confirms it. The selected value drives the ordinary forecast; alternatives drive a separate read-only sensitivity analysis. Equal scenario treatment expresses a comparison convention, not evidence that real organizers choose those settings equally often.

The event controls still carry tournament length, acceleration, pairing pools and merge round. Player controls carry original order, pairing ratings, availability, requested byes, reentries and manual virtual points. Unsupported systems and unrecorded details remain explicit limits; a setting is not silently simulated by an engine that does not implement it.

Save the settings and regenerate before analyzing confidence. The app invalidates the old analysis when evidence or hypotheses change. An analysis never changes recorded results, fills missing source history or issues a managed round. Run tournament continues to require a complete reviewed draft and freezes the procedure after issuance.

See [confidence methodology](forecast-confidence.md), [US Chess coverage limits](us-chess-algorithm.md) and [native Dutch integration](dutch-engine.md).
