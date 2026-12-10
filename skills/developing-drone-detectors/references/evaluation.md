# Evaluation

Step 6 of the path in [SKILL.md](../SKILL.md): score every run the same way, and never count a find as wrong
because nobody had found it before.

## Two runs can only be compared like this

A single number at a fixed confidence threshold is not a comparison: runs sit at different operating points.

| Rule | Why |
|---|---|
| Compare **recall at a matched rate of unmatched detections per frame** (detections with no known animal under them; e.g. 0.5, 1, 2, 3), from the full threshold sweep | A run with more blanks or harder negatives is less confident; at a fixed 0.5 it looks worse while being better at every matched rate |
| Report recall **per subgroup** (surface/deep, substrate, size, survey) | An overall number hides the group that matters |
| Score every run on **the same frames** | Frames still copying, a crashed predict, a skipped folder: recall moves several points |
| **≥ 2 seeds per recipe** before claiming a gain | On one survey with a few hundred targets, two seeds of one recipe differed by 4–7 recall points, more than most recipe changes |
| Match point marks with a fixed rule (box grown a few px contains the point, one point per box) | Same rule for every run, written in the script |

`scripts/recall_at_fa.py reference.csv poly_s1.csv poly_s2.csv box_s1.csv ...` does all five (common frames
only, per group, recall at each level of unmatched detections per frame; files named `<recipe>_s<N>` are reported together as mean,
min and max over seeds). Each run must write every frame it processed, including frames with no detections;
otherwise an unfinished run looks like a clean one. Use the same image naming in every file.

## Human marks are not complete truth

- Per-photo human marks miss animals (on one test survey, ≥ 6% of turtles another reviewed source found).
  "Unexplained" detections include real animals. Build a **union reference** from independent sources (marks
  plus a reviewed detector pass) and report against each.
- Review the model-only detections that several runs agree on before calling them anything: until reviewed they are unreviewed, not false alarms.
- Detections a reviewer looked at and **rejected are hard negatives**, not candidate misses. Find out who reviewed
  what: two passes by the same person disagreeing is a consistency question, not an outside check.
- Check precision of the marks by reviewing a sample (fast in a thumbnail-sorting tool); their usual weakness is
  completeness, not precision.

## The living reference

**A model is never penalised for finding an animal nobody had found yet.** Every location anyone or anything
has pointed at is in one of three states:

| State | Meaning | In `reference.csv` |
|---|---|---|
| Known animal | found by any source (human mark, reviewed model detection, another model's confirmed find) and not rejected | `status` = `animal` (or blank) |
| Reviewed, not an animal | someone looked and said no | `status` = `not_animal` |
| Not yet reviewed | a detection with nothing known under it | not in the file |

- Precision and recall use **all known animals from every source, at all times**. Record who found each in
  the `source` column (`human`, `model_a`, `human+model_a`).
- A detection on a location nobody has reviewed is **unreviewed, never a false alarm**. `recall_at_fa.py`
  reports `reviewed_false` and `unreviewed` separately, and precision as a range: `precision_min` (every
  unreviewed detection wrong) to `precision_max` (every one right). Adjudicate to close the range. A second
  box on an animal already found is counted as `duplicates` and left out of precision. These fields are
  reported for all animals together, not per group.
- **One row per animal per photo.** When two sources point at the same animal, merge them into one row
  (`source` = `human+model_a`); two rows for one animal cost every run, and the human, a miss. The report's
  `reference_points_closer_than_grow` counts animal points lying within `--grow` pixels of each other.
- Runs are still matched on **detections that find no new animal, per frame** (reviewed false, unreviewed
  and duplicates). That is the review load, and it never calls an unreviewed find wrong.
- **The human is scored against the same reference.** An animal only a model found is a human miss. Pass the
  human's marks as a run: a fixed-size box around each mark, score 1, **plus one empty row for every frame
  they looked at and marked nothing in**. Without those rows only the frames the human marked are compared and
  the human appears to have missed nothing; check `frames_compared` in the report. A human has one operating
  point, so read their recall at a level above their own rate of unmatched marks per frame.
- **The reference has a version.** When it grows, rescore every run and the human on the new version. Never
  compare numbers from two versions.

### Adjudication

Order of work: run **all** candidate models first, then build one list and adjudicate it in one go.

1. Write down a score floor before the run (the frozen operating threshold, or a lower declared floor).
   "Found by a model" means a detection at or above it. Without a floor, some low-score detection sits on
   almost every mark and nothing is ever "human only".
2. The list is: human marks that no model found, plus model detections with no human mark, from every
   candidate together.
3. Mix them and show them **without their source**. The adjudicator must not know whether a human or a model,
   or which model, pointed there.
4. Locations both human and model found are accepted. Adjudicate a small random sample of them as well, to
   check that shortcut.
5. Until adjudicated, a human-only mark counts as a known animal (on one survey, 7 of 532 human marks changed
   on review: marks are precise, their weakness is completeness) and a model-only detection is unreviewed.

With two independent observers (human and model), the overlap between what each found gives a
capture-recapture estimate of the animals both missed. It assumes independence, which fails for animals that
are hard for both (deep, faint), so treat it as a lower bound on what is missing.

## Per frame and per animal

Score **per animal** as well as per frame. An animal is seen in several photos and needs to be found only once,
so per-animal recall runs well above per-frame recall (one survey: 96% of animals at a threshold where 63% of
deep per-frame marks were found). The model's grouped locations are a **review list**, not a count: most are
not the animal. Compare runs by animals found against locations a person must review.

