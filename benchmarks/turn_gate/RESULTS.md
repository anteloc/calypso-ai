# How much does Jev improve full-sentence detection?

On **300 recorded English turns**, adding Jev's completion score to Moonshine cut premature endings from **127 to 91** (28% fewer). It caught **161 of 250** genuine endings, up from **155**. That is **2.4 more correct endings per 100 completed turns**, with a paired 95% confidence interval of **−0.9 to +5.9**. The sample supports a benefit in waiting through unfinished speech. The improvement in recognizing genuine endings is uncertain.

**Calypso as configured** also lets quit and rephrase decisions override the completion score. It cut premature endings further, to **83** (35% fewer than Moonshine alone), and caught **149 of 250** genuine endings. That is **2.4 fewer correct endings per 100 completed turns** (95% CI **−6.0 to +1.2**). The added decision time was **147 ms median** and **200 ms p95** on the 139 recorded turns Moonshine and Calypso both ended correctly.

## Recorded speech

All three policies received identical Moonshine lines. The sample contained 250 completed turns and 50 unfinished short replies. A correct decision means accepting the first genuine ending or holding an unfinished clip open to its end. The precision and F1 rows score the location of the first accepted endpoint. An early acceptance on a completed turn is both a false endpoint and a failure to capture the genuine ending.

| Metric | Moonshine alone | Moonshine + Jev completion only | Calypso as configured |
|---|---:|---:|---:|
| Completed turns captured at the right ending | 155/250 (62.0%) | 161/250 (64.4%) | 149/250 (59.6%) |
| Premature cutoffs, all clips | 127/300 (42.3%) | 91/300 (30.3%) | 83/300 (27.7%) |
| Completed turns with no accepted ending | 0/250 (0.0%) | 15/250 (6.0%) | 32/250 (12.8%) |
| Unfinished replies correctly held open | 18/50 (36.0%) | 33/50 (66.0%) | 35/50 (70.0%) |
| Correct decisions, including holds | 173/300 (57.7%) | 194/300 (64.7%) | 184/300 (61.3%) |
| Precision of accepted endings | 55.0% | 63.9% | 64.2% |
| Endpoint F1 | 0.583 | 0.641 | 0.618 |

The isolated score rescued **13** completed turns that Moonshine cut short and missed **7** that Moonshine got right. For Calypso as configured, those counts were **10 rescued** and **16 lost**. Counting correct holds as well as correct endings, the gain over Moonshine was **7.0 percentage points** for completion only (95% CI **+3.6 to +10.7**) and **3.7 points** for Calypso (95% CI **0.0 to +7.4**).

In the 18 unfinished recordings that produced no natural final line, all three systems held open. All had a chance to act on the other 32. Calypso held 17 of those open and treated one as a quit. Across all recorded fragments, production control actions took precedence on 27 calls that cleared the completion threshold, comprising 18 rephrase actions and nine quits. Against the isolated score, this changed 13 correctly captured endings into misses and recovered one correct ending.

| Recorded cohort | Genuine endings | Right ending, Moonshine | Right ending, completion only | Right ending, Calypso | Premature cutoffs, Moonshine → Calypso |
|---|---:|---:|---:|---:|---:|
| General conversation | 100 | 55 | 58 | 54 | 45 → 33 of 100 clips |
| Accented English | 100 | 50 | 54 | 48 | 50 → 36 of 100 clips |
| Short replies | 50 | 50 | 49 | 47 | 32 → 14 of 100 clips |

## Scripted Calypso holdout

The 30 scenarios yielded 33 reference turns. Of these, 30 had an unambiguous ending, two were abandoned, and one explicitly allowed either boundary. All three policies accepted the first allowed boundary on the ambiguous turn. The table covers the other 32 turns.

| Metric | Moonshine alone | Moonshine + Jev completion only | Calypso as configured |
|---|---:|---:|---:|
| Completed turns captured at the right ending | 13/30 (43.3%) | 18/30 (60.0%) | 16/30 (53.3%) |
| Premature cutoffs | 19/32 (59.4%) | 10/32 (31.3%) | 10/32 (31.3%) |
| Completed turns with no accepted ending | 0/30 | 3/30 | 5/30 |
| Abandoned turns correctly held open | 0/2 | 1/2 | 1/2 |
| Correct decisions, including holds | 13/32 (40.6%) | 19/32 (59.4%) | 17/32 (53.1%) |
| Endpoint F1 | 0.419 | 0.621 | 0.571 |

The gain in correct endings was **16.7 points** for completion only (95% CI **−3.3 to +39.3**) and **10.0 points** for Calypso (95% CI **−9.4 to +30.0**). Calypso waited through “Schedule a meeting with” and accepted after “Sarah and Tom on Monday.” On the complete single-word “Okay,” Jev scored completion at 0.44, below the 0.6 threshold. The scripted sample used the opening-request path and one synthesized voice. The recorded sample used the reply path with conversational context.

## Time to accept a correct ending

Times are milliseconds after the labeled end of speech. For each comparison, both policies are evaluated on the same correctly ended turns. The last column takes the percentile of each turn's paired delay.

| Dataset and comparison | Paired turns | Moonshine median / p95 | With Jev median / p95 | Added median / p95 |
|---|---:|---:|---:|---:|
| Recorded, completion only | 148 | 589 / 813 | 747 / 1,013 | 147 / 206 |
| Recorded, Calypso | 139 | 580 / 818 | 744 / 1,019 | 147 / 200 |
| Scripted, either Jev policy | 10 | 618 / 810 | 784 / 1,005 | 150 / 261 |

## Reproduction and limits

The run used Moonshine Voice 0.1.6, English medium streaming build `quantized_26_11_02`, and Jev `jev-1.14.0` on an Apple M4. The production comparison used 387 Jev calls for recorded speech and 43 for scripted speech. The completion-only check reused 400 of those responses at identical decision points. Four additional live calls were needed because skipping a rephrase action changed the accumulated transcript. Scoring with 0, 150 or 300 ms of endpoint alignment tolerance gave the same primary production effect on both datasets.

The confidence intervals describe this English sample and its chosen cohort proportions. The short-reply group deliberately contains 50% unfinished clips. The latency estimates combine a replay clock, measured ASR compute time and live service latency. Conversation playback, microphone hardware and speaker reactions could change the timing in use. The metric measures when Calypso considers the speaker finished. Transcript word accuracy is a separate task.

Recompute the results or inspect any decision by recording ID. [Benchmark instructions and data attribution](README.md) · [Machine-readable summary](results/summary.json) · [Per-turn outcomes](results/scores.jsonl)
