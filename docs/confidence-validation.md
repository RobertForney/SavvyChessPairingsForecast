# Confidence and rule-learning verification

Verified through the browser on November 25, 2026 (America/Chicago), using an independent four-player **Lakeside Swiss** fixture and an isolated temporary server state. The user's normal workspace and original XLSX were not replaced.

- With complete setup and an unconfirmed initial color, US Chess and real native Dutch each evaluated two scenarios. Alice's opponent had 100% support while the exact opponent-and-color assignment had 50% support. Switching procedures hid the old assessment until regeneration.
- Added a published opening round with the top seed assigned Black. The explicit historical comparison assessed eight US hypotheses. Four tied with both opponent boards and both known colors matching; four matched the opponents but neither color. The comparison did not declare a unique color-adjustment or transposition method.
- Chose a leading hypothesis through **Use this hypothesis**. The next forecast used initial Black. The announced initial color stayed unknown, the inference label persisted, the recorded round stayed unchanged, and previously known unaccelerated status remained known.
- Replaced one game's final result with reciprocal unresolved records while retaining its published opponents and colors. The ordinary full forecast correctly remained blocked. The separate confidence analysis evaluated 24 scenarios: eight rule configurations times three possible played outcomes. It reported 50% complete history, and conditional opponent support of 66.7% for Blair and 33.3% for Devon. It did not save hypothetical results.
- Checked 375 and 305 CSS-pixel layouts. Neither had page-level horizontal overflow. Form controls used 16px text; six navigation targets measured approximately 57×60 and 46×60 pixels. Desktop comparison cards displayed matched/comparable counts and retained ties. This is browser responsiveness testing, not physical-device installation testing.

All **385 Python tests** passed, including native Dutch calculations, and the Follow, shared controls, workspace, director and replay JavaScript suites passed. The service worker passed 22 checks. The Python cases include actual native Baku identification, rule/event uncertainty, missing-result branching, incomplete candidate coverage, prior-round cutoff isolation, stale previews, preservation of confirmed settings and immutable history. Independent review caught and added regressions for zero-support reference opponents and totals-only standings being mistaken for a round-one forecast.

Browser testing also found a blank-alternative submission defect. Blank lists now select the default supported scenario choices rather than submitting invalid empty arrays; a JavaScript regression covers it. Browser console checks after the final load returned no warnings or errors. The owned preview server was stopped after verification.

Proof images are saved in the task's artifact workspace as `pairing-confidence.jpg` and `rule-inference.jpg`. The original workbook's SHA-256 remains `c5a5369a246aaccba4332054f132b31f042069ce9535021acde78a1185c03b2d`.

These percentages measure support within declared scenarios. This verification does not establish calibrated probabilities of an arbiter's next pairing or identify every possible acceleration scheme. See [confidence methodology](forecast-confidence.md) and [inference scope](rule-inference.md).
