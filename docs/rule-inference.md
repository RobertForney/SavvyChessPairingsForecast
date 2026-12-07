# Inferring settings from published pairings

The historical settings comparison tests supported rule hypotheses against the first three reviewed rounds by default, with an optional horizon of one to five rounds. It uses the current reviewed round cutoff: later rows in a workbook or crosstable are not evidence for this comparison until that round is reviewed. It returns ranked suggestions; it does not change the event, confirm an arbiter's settings or choose a forecast hypothesis automatically.

For US Chess, the supported automatic hypotheses vary the initial color, look-ahead versus top-down color adjustment, and shift versus direct-swap transpositions. Confirmed settings stay fixed. For native FIDE Dutch, the comparison varies the initial color and, when the event length and original consecutive TPNs are known, ordinary versus standard Baku acceleration. The Dutch procedure and its prescribed tie-breaking sequence remain fixed.

Existing declared manual virtual points are retained. The comparison does not invent arbitrary US acceleration schedules or manual point schedules. Custom acceleration overrides are not silently replaced by standard Baku. A known acceleration stays fixed across procedure hypotheses; an unsupported Baku/US combination or missing Baku prerequisites remains a blocked Baku hypothesis, rather than becoming ordinary unaccelerated pairings. Unknown starting-number permutations, historical rating revisions and undisclosed director restrictions are outside this search.

## Evidence boundaries

To forecast round r, the engine receives only results from rounds before r. The observed round-r outcomes never enter that round's pairing input. Its observed reciprocal opponent assignments and known colors are used afterward for comparison. Later entries/reentries, future withdrawal boundaries, undated inactive flags, final score totals and prize-contender flags are excluded from historical inputs. Declared requests, dated participation boundaries and explicit virtual points effective by that round are treated as known then; the source does not provide announcement timestamps.

Missing reciprocal assignments are excluded with a reason. Missing colors allow opponent-only comparison. Color agreement is measured only on correctly matched opponent boards with known colors. Allocated-bye agreement has its own denominator. The first candidate returned by the selected procedure is compared; the system does not choose whichever candidate fits the observed pairing best after seeing it.

## Reading the ranking

Each suggestion shows matched and comparable opponent boards, color boards and allocated byes, together with per-round evidence, calculation status and evidence coverage. The ranking prioritizes the number of rounds and assignments successfully compared before agreement rates. A hypothesis fitting one of three rounds perfectly therefore cannot outrank a hypothesis evaluated across all three solely because its denominator is smaller. Suggestions with the same ranking key share a rank.

An agreement rate is historical fit, not a calibrated probability that the settings are correct. Several settings can generate identical early rounds; these ties remain visible. A correctly inferred early-round convention can also fail to describe an unannounced later variation. Subsequent published rounds provide additional validation rather than certainty.

The calculation permits at most 24 evaluated hypotheses and an eight-second shared engine deadline. Blocked and unassessed hypotheses remain in the result, including their reasons; the system does not discard them and inflate the remaining suggestions' apparent confidence. Native and US engine limitations still apply.

Applying a suggestion is a separate reviewed action. It selects an inferred forecast hypothesis and must leave announced facts distinct from inferred choices. The application checks that the evidence and settings have not changed since the suggestion was prepared before accepting it. The saved tournament results remain unchanged.
