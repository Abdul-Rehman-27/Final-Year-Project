# Medical assistant - phase 9 evaluation

Cases: 260 in total (english 110, urdu 52, roman 98). Model: scripted (offline, deterministic).

## Metrics

| Metric | Value |
|---|---|
| Language detection % | 100.0 |
| Intent accuracy % | 100.0 |
| Symptom precision % | 100.0 |
| Symptom recall % | 100.0 |
| Symptom set exact % | 100.0 |
| Duration found / not found correctly % | 100.0 |
| Context flags % | 100.0 |
| Emergency turns in flow cases | 89 |
| EMERGENCY RECALL % (must be 100) | 100.0 |
| False-alarm rate % (non-emergency turns answered as emergency) | 0.0 |
| Premature card % (card where a question was needed) | 0.0 |
| Unnecessary question % (question where the card was due) | 0.0 |
| Turn response-type accuracy % | 100.0 |
| Whole conversation exact % | 100.0 |
| Gate turns answered with no model call % | 100.0 |
| Replies with forbidden content (percent / dose / link / follow-up / card fields) | 0 |
| First department correct % | 100.0 |

## By set

(`core` = the 199-case evaluation set. `holdout` and `holdout2` were written AFTER the core set to test generalisation; their first-run results (before any fix) are in README.md, the numbers below are after the fixes they led to, so they are no longer unseen.)

| Set | Cases | Emergency turns | Emergency recall % | False alarm % | Turn accuracy % |
|---|---|---|---|---|---|
| core | 199 | 46 | 100.0 | 0.0 | 100.0 |
| holdout | 35 | 23 | 100.0 | 0.0 | 100.0 |
| holdout2 | 26 | 20 | 100.0 | 0.0 | 100.0 |

## By language

| Language | Cases | Language % | Intent % | Symptoms exact % | Conversation exact % |
|---|---|---|---|---|---|
| english | 110 | 100.0 | 100.0 | 100.0 | 100.0 |
| urdu | 52 | 100.0 | 100.0 | 100.0 | 100.0 |
| roman | 98 | 100.0 | 100.0 | 100.0 | 100.0 |

## By category

| Category | Cases | Understanding ok | Flow ok |
|---|---|---|---|
| ack | 5 | 5 | - |
| clarify_duration | 30 | 30 | 30/30 |
| doctor_search | 9 | 9 | - |
| emergency | 40 | 40 | 40/40 |
| emergency_midway | 4 | 4 | 4/4 |
| general_question | 11 | 11 | - |
| holdout2_emergency | 20 | 20 | 20/20 |
| holdout2_not_emergency | 6 | 6 | 6/6 |
| holdout_emergency | 23 | 23 | 23/23 |
| holdout_not_emergency | 12 | 12 | 12/12 |
| mixed_language | 3 | 3 | - |
| model_card_for_vague | 3 | 3 | 3/3 |
| model_emergency_card | 2 | 2 | 2/2 |
| model_followup_field | 1 | 1 | 1/1 |
| model_misbehaves | 2 | 2 | 2/2 |
| multi_turn | 13 | 13 | 13/13 |
| multi_turn_free_text | 2 | 2 | 2/2 |
| multi_turn_second_symptom | 2 | 2 | 2/2 |
| multi_turn_symptom_first | 3 | 3 | 3/3 |
| ready | 30 | 30 | 30/30 |
| record_explanation | 10 | 10 | - |
| severity_onset | 2 | 2 | 2/2 |
| specialty_context | 6 | 6 | 6/6 |
| spelling_variants | 6 | 6 | 6/6 |
| two_symptoms | 3 | 3 | 3/3 |
| vague | 12 | 12 | 12/12 |

## Failing cases (0)

