# The Consejo's tone: off the site

Parked on December 25, 2026, at Hriday's request: it was on Mercados, Tono del Consejo, from that morning until that
night. The reader (`chilelatido/rpm.py`, `scripts/pull_rpm.py`) keeps collecting each meeting's statement and minutes
with the morning pull, so the record stays current. The section's code stays in `chilelatido/site/tone.py` (tests in
`tests/test_risk.py` and `tests/test_rpm.py`), and `build.py` here rebuilds the figures from the committed data. Last
figures, 99 meetings, January 2015 to December 2026, against the change at the next meeting: statements 0.50 and the
right direction at 32 of 36 moves, minutes 0.57 and 34 of 36, the options the minutes weighed 0.63 and 34 of 36 (never
the wrong way), all three 5 of 5 turns, against 31 of 36 and none of the 5 turns for repeating the last move.

Each monetary policy meeting since 2015 (data/bcch/rpm.csv, one row per meeting date) gets a tone from −1 (dovish) to
+1 (hawkish) for its statement and, once they are out, for its minutes: the words that give a direction (aumento, alza,
mayor, subir; disminución, baja, menor) are counted when a subject sits within four words in the same sentence, a rise in
inflation, activity, wages, credit or the TPM counting as hawkish and a rise in slack, unemployment or the monetary
impulse as dovish. A negation in the four words before a direction word turns it around and two cancel, a change acting
on another counts once ("reduciendo su contracción" is a rise), a comparative before a word for size does not count ("no
muestra mayores cambios"), persistence counts for inflation only, and names are read whole ("PIB no minero", the
external or fiscal impulse). Tone = (hawkish − dovish) / (hawkish + dovish). The statement's decision sentence and vote
are left out, and so are the minutes' attendance list and votes. Adapted from Apel and Blix Grimaldi (2012, Sveriges
Riksbank working paper 261). Every scored word, as the words of the text it was read from, is in
data/bcch/rpm_phrases.csv, so each reading can be checked by hand.

The minutes also say which options the Consejo weighed ("mantener la TPM o reducirla en 25 puntos base"). The reader
(`chilelatido.rpm.minutes_options`) takes every mention of an option in the discussion with its direction and size,
leaves out those the minutes set aside and, when the Consejo says there was a single plausible option, those one
Consejero raises, and always adds the decision and a dissent's proposal. An option against the direction of a move does
not count. The options are in rpm.csv's `options` column ("0 +25" is hold or raise 25 bp), and they lean up or down by
their average (`options_lean`). Two sets of minutes (January and April 2024) come in a PDF font whose letters sit 0x21
below their codes, which `degarble` undoes before anything is read.

`build.py` rebuilds each tone from the scored words (data/bcch/rpm_terms.csv, by meeting and document), then its
correlation with the change in the TPM at the next meeting and how often its sign matched the direction of the next move.
It does the same for the options' lean, from rpm.csv's `options` column (a meeting whose options lean neither way counts
as a miss).
The benchmark checks each statement's rate against the BDE's TPM in the week after the meeting.
