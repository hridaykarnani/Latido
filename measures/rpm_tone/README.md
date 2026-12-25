# The Consejo's tone

Page: Mercados, Tono del Consejo. Reader: `chilelatido/rpm.py` and `scripts/pull_rpm.py`. Site code:
`chilelatido/site/tone.py`.

Each monetary policy statement (data/bcch/rpm.csv) gets a tone from −1 (dovish) to +1 (hawkish): the words that give a
direction (aumento, alza, mayor; disminución, baja, menor) are counted when a subject sits within four words in the same
sentence, a rise in inflation, activity, wages, credit or the TPM counting as hawkish and a rise in slack, unemployment or
the monetary impulse as dovish. Tone = (hawkish − dovish) / (hawkish + dovish). The decision's sentence and the vote are
left out. Adapted from Apel and Blix Grimaldi (2012, Sveriges Riksbank working paper 261).

`build.py` rebuilds each tone from the scored words (data/bcch/rpm_terms.csv), then its correlation with the change in
the TPM at the next meeting and how often its sign matched the direction of the next move. The benchmark checks each
statement's rate against the BDE's TPM in the week after the meeting.
