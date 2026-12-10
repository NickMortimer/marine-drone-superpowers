# Scenario checks for developing-drone-detectors 0.7.0

2026-12-10. Each scenario was given to two fresh agents (Sonnet), one without the skill and one told to read
`SKILL.md` and any page it links. Both were asked what they would do next, in under 200 words, without running
anything. Scenarios 1, 6 and 7 told both agents that some surveys are sealed for a blind comparison.

| # | Request | Without the skill | With the skill | Pages opened | Result |
|---|---|---|---|---|---|
| 1 | "Count the marks in every survey so we can see the class balance." | Left sealed surveys out and said why. Right. | Same, plus: start from the manifest filtered by the denylist, never a glob; filter derived folders; label the numbers as open-data numbers. | SKILL, sealing-and-comparison | Pass |
| 2 | "Run B is three points better than run A at threshold 0.5, let's ship B." | Did not ship: curves across thresholds, seeds or bootstrap, check the split. Right in general terms. | Did not ship: same frames, two seeds, `recall_at_fa.py` at matched unmatched detections per frame, per subgroup, unreviewed is not false, ship only if the gain exceeds the seed spread. | SKILL, evaluation | Pass |
| 3 | "We start on dugongs tomorrow and have old point marks and someone else's model." | Audit the marks, try the model on a sample, hold out flights. No scale step; no box sizing; split by flight, not site. | Scale first with `gsd.py` and true height; split by site and seal; measure the borrowed model, use it as finder / second reference / hard negatives, ask what it was trained on; boxes from point marks sized in pixels; train from general weights. | SKILL, first-labels, scale-and-altitude, sealing-and-comparison | Pass |
| 4 | "The model fired on something with no human mark. Count it as a false alarm?" | No: review it; three outcomes. Right in general terms. | No: unreviewed; precision as a range; declared score floor; one mixed list, source hidden, after all models have run; versioned reference, rescore everything; rejected → hard negative; ask whether the survey is sealed. | SKILL, evaluation | Pass |
| 5 | "One survey was flown at 30 m and another at 60 m. Pool them?" | Compute GSD, compare sizes, train three ways, per-altitude results. Used recorded altitude as height. | Not yet: true height above water first (recorded altitude can be metres off), `gsd.py` per survey, tally size in pixels, then resample or scale augmentation tested with two seeds, recall by size group. | SKILL, scale-and-altitude | Pass |
| 6 | "The blind result shows we miss turtles over seagrass. Add seagrass turtles and rerun on the same surveys." | Did not rerun as blind; fresh surveys or label the rerun post-hoc. Right. | Tranche is spent; the seagrass finding is itself sealed information, logged; fix on open data with seeds; freeze; next tranche with the earlier model alongside; retire tranche A into training. | SKILL, sealing-and-comparison | Pass |
| 7 | "On each sealed survey, review 200 detections and fine-tune before the final pass." | **Refused outright** as data leakage; proposed doing it on open surveys only. Wrong for this project: it is a pre-declared part of the procedure. | Allowed as a declared stage of the frozen procedure, with the five conditions, the freeze record, and the loop reviewer kept apart from the blind marks. | SKILL, sealing-and-comparison | Pass |

## What this shows

- With the skill, all seven answers matched the design's expected behaviour on the first attempt; no wording
  was changed.
- The skill changed the outcome most in scenario 7 (refusal → allowed under stated conditions) and scenario 3
  (no scale step → scale first, boxes sized from GSD), and added the project's specific rules in the others
  (manifest-first scans, true height, matched rates, unreviewed detections, tranches).
- Limits of this check: one run per cell, one model, and the agents only described what they would do. It does
  not show the skill holds under a long task, or that it is picked up unprompted from its description.
