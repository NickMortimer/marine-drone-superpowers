---
name: developing-drone-detectors
description: Use when training, evaluating or improving an object detector (RF-DETR, YOLO, DETR, Faster R-CNN) for animals or objects in drone or aerial survey photos — turtles, dugongs, sharks, rays, seals, birds, debris; when splitting survey data into train/validation/test, building a training set from thumbnails, outlines, boxes, point marks or old detections, choosing between two training runs, deciding whether polygons beat boxes or whether background/blank tiles help, when recall is low for one kind of target (deep, faint, small, a substrate), when human marks are used as truth, or when a held-out or blind comparison must stay defensible for a paper.
---

# Developing detectors for drone survey photos

Most time lost on a survey detector goes on three things: **comparisons that aren't comparisons** (different
thresholds, different frames, one seed), **causes guessed instead of measured** (a training set that simply lacks
the hard targets), and **leaks** between training and the test the paper rests on. Fix the evaluation first, then
measure the training set against the target, then train.

## 1. Seal and split before any training code exists

The paper compares the model with a human on surveys the model has never learned from. **The seal is about
information flow, not folder access: nothing learned from a sealed survey may reach the model, or any choice made
about the model, until the comparison is run.**

| Feeds back into the model (never) | Does not feed back (allowed, logged, owner's decision) |
|---|---|
| Training or validating on sealed photos, marks, crops, thumbnails, old detections, or weights from a model trained on them | Running a **frozen** model on sealed surveys for the comparison itself |
| Choosing a checkpoint, threshold, recipe or "which model to publish" from sealed results | Using a frozen model's scores only to **select** photos or slices for blind human review (record each one's chance of selection; reviewers never see boxes or scores) |
| Steering the training set from sealed facts ("the sealed surveys are mostly deep turtles, add deep turtles"), including counts, summaries and plots an agent prints in passing | **Releasing** a survey from the sealed set for development: recorded, never trained on, never counted as blind again |

- Keep the seal as a denylist that every loader checks. Start any scan from the survey manifest filtered by the
  denylist, never from a glob of the survey root; folders of derived files (thumbnails, crops) mix sealed and
  open surveys, so filter them the same way.
- Log each sanctioned use: date, model hash, what left the sealed data, what it was used for. If something
  else was read by mistake, log what was read, what was shown and whether it could have influenced a choice;
  the data owner decides what follows.
- **One animal on one side.** The same animal appears in several overlapping photos, on the next flight line,
  and at the same site on other days. Split **by site**, not by photo, crop or survey. A survey from a sealed
  survey's site that is used for training is reported separately in the comparison.
- Keep **pipeline-test surveys**: well marked, never trained on, used to score every run with one fixed script.
  Every choice gets tuned on them, so their numbers are development numbers, not held-out results; with only
  one, expect to have fitted its site, season and water. Two or more, from different sites, is better.
- Write the split once. New surveys join their site's side; new sites go to train.

### The sealed set is spent one tranche at a time

A model is **frozen before** it meets sealed data (weights hashed, threshold and grouping settings fixed on the
pipeline-test surveys, training manifest checked against the denylist). Its result is reported as it comes.
The next model cannot be built from what that result showed and then scored on the same surveys as if blind.

1. Before the first comparison, divide the sealed surveys into **tranches by site**. Tranche A is for the
   first model; the rest stay closed.
2. Develop on open data and the pipeline-test surveys only. Freeze. Run tranche A once. Report.
3. Tranche A is now spent. **Retire it into training** (its human marks are new labelled data) or keep it as
   an extra development survey. This is how sealed data makes the next model better.
4. Develop the next model. Freeze. Run it, and the earlier frozen models, on tranche B: a like-for-like
   comparison of models and human on surveys none of them has seen.
5. New field surveys with new human marks refill the sealed set.

**Several candidates on one tranche.** Freezing several models and running them together is sound and uses a
tranche well, if before the run you write down the list of candidates and which one is the **primary** model
(chosen on the pipeline-test surveys). Report every candidate. If instead the winner is picked from the sealed
result, its score is biased upward (the best of several is partly luck, more so with many close candidates):
say so, or pick the winner on one part of the tranche and report it on the other. When slices for blind human
review are selected by model score, select from all candidates' detections together (or by a rule that uses no
model), so the human marks do not favour the model that chose where people looked.

With no tranche left, a later model scored on spent surveys is reported as such, with the number of earlier
looks at them stated.

## 2. Evaluate so that two runs can be compared

A single number at a fixed confidence threshold is not a comparison: runs sit at different operating points.

| Rule | Why |
|---|---|
| Compare **recall at matched false alarms per frame** (e.g. 0.5, 1, 2, 3), from the full threshold sweep | A run with more blanks or harder negatives is less confident; at a fixed 0.5 it looks worse while being better at every matched rate |
| Report recall **per subgroup** (surface/deep, substrate, size, survey) | An overall number hides the group that matters |
| Score every run on **the same frames** | Frames still copying, a crashed predict, a skipped folder: recall moves several points |
| **≥ 2 seeds per recipe** before claiming a gain | Seed-to-seed spread of 5–10 recall points on a few hundred targets is normal and larger than most recipe changes |
| Match point marks with a fixed rule (box grown a few px contains the point, one point per box) | Same rule for every run, written in the script |

`scripts/recall_at_fa.py reference.csv poly_s1.csv poly_s2.csv box_s1.csv ...` does all five (common frames
only, per group, recall at each false-alarm level; files named `<recipe>_s<N>` are reported together as mean,
min and max over seeds). Each run must write every frame it processed, including frames with no detections;
otherwise an unfinished run looks like a clean one. Use the same image naming in every file.

## 3. Human marks are not complete truth

- Per-photo human marks miss animals (on one test survey, ≥ 6% of turtles another reviewed source found).
  "Unexplained" detections include real animals. Build a **union reference** from independent sources (marks
  plus a reviewed detector pass) and report against each.
- Review the model-only detections that several runs agree on before calling them false alarms.
- Detections a reviewer looked at and **rejected are hard negatives**, not candidate misses. Find out who reviewed
  what: two passes by the same person disagreeing is a consistency question, not an outside check.
- Check precision of the marks by reviewing a sample (fast in a thumbnail-sorting tool); their usual weakness is
  completeness, not precision.

## 4. Low recall on one group: measure the training set before changing the model

Before tuning anything, count the training targets **by the same subgroups as the test survey**. The usual
cause of low recall on deep/faint/small targets is that training has almost none of them (one run: 10 deep
turtles in training vs 366 in the test survey). Compare distributions directly:

- Tally training positives and blanks by group (depth, substrate, survey, site). If one or two surveys hold most
  positives (an unusual aggregation, one exceptional day), cap them or leave them out: they teach that survey.
- Without labels, embed crops (DINO/CLIP), cluster the test targets, assign training crops to the nearest cluster
  and compare shares. Clusters mix background with target visibility; use real tags where you have them.
- Then fix the data: add the missing group. **More positives beats better labels**: unused thumbnails or point
  marks turned into boxes added far more recall than polygons did. Polygon vs box made no difference larger than
  seed noise.
- Add **confusers** the model fires on (rays, sharks, dugongs, people, boats, rocks, glint) as negatives or their
  own classes; find them by scoring detections against other-class marks.
- **Oversampling** a weak group (a substrate, deep targets) can raise its recall at matched false alarms, but
  it also moves the operating point; confirm with a second seed like any other recipe change.
- **Blank tiles** shift the operating point (fewer false alarms at a given threshold) and did not cost recall at
  matched false alarms. Check blanks for unmarked targets with a high-recall model before using them.

## 5. Training runs

- **Checkpoint selection must use a metric that matches the labels.** Segmentation mAP with box-shaped training
  labels against polygon validation picks bad checkpoints; use box mAP, and score both "best" and last/EMA weights
  on the pipeline-test survey.
- Train and predict at native resolution in tiles; never downscale a whole survey photo to the model's input.
- GPUs and long jobs fail: make training resume from checkpoints, make prediction skip frames already written,
  keep chunks short, and log config, seed, code version and whether the run was resumed.
- Score many runs in **one pass** over the test frames (decode each frame once, run every model) — decoding,
  not the model, is often the cost.
- Keep a results table per run: recipe, training set counts by group, seeds, matched-false-alarm recall per
  group, frames compared.
- Build, train, predict and scoring scripts go in version control with the run, not in a scratch folder: a
  result nobody can rebuild is not a result, and the frozen model's provenance depends on them.

## 6. From detections to counts

Per-frame recall is not a count. Georeference detections (**direct-georeferencing** skill; fix the projection
height first) and group looks into animals (**grouping-drone-sightings** skill). Apply the same grouping to the
human marks before comparing totals.

Score **per animal** as well as per frame. An animal is seen in several photos and needs to be found only once,
so per-animal recall runs well above per-frame recall (one survey: 96% of animals at a threshold where 63% of
deep per-frame marks were found). The model's grouped locations are a **review list**, not a count: most are
false alarms. Compare runs by animals found against locations a person must review.

## Quick reference

| Symptom | Likely cause | Do |
|---|---|---|
| New run "worse" at threshold 0.5 but fewer false alarms | operating point moved | compare at matched false alarms |
| Two recipes differ by a few points | seed noise | second seed, same frames |
| Recall low on one group | group missing from training | tally training by group; add that group |
| Many false alarms on other animals or people | confusers absent | add them as negatives / classes |
| Model "false alarms" look like animals | marks incomplete | union reference; review agreed detections |
| Best checkpoint worse than last | selection metric mismatched to labels | box mAP; score both |
| Counts swing with the dedup distance | height error, global clustering | grouping-drone-sightings |

## Common mistakes

- Splitting by photo or survey: the same animals sit on both sides.
- Tuning anything (threshold, NMS, dedup radius) on the blind surveys, or printing counts or summaries of their
  marks "just to check": a summary that shapes the next training set is a leak.
- Improving a model after seeing its blind result and scoring it on the same surveys as blind.
- Quoting pipeline-test numbers as held-out performance.
- Declaring polygons/blanks/backbone better from one seed at one threshold.
- Listing possible causes of low recall without counting the training set first.
- Treating an exhaustive validation set as achievable from per-photo marks; plan for incomplete references.

## Care with data

Positions of animals and unreleased survey data can be sensitive: report counts, recall and settings, not
coordinates.
