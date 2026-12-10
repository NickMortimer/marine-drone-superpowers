# Training rounds

Steps 5 and 7 of the path in [SKILL.md](../SKILL.md): train, find out what the training set lacks, add it,
repeat. Score every round the same way ([evaluation.md](evaluation.md)).

## Low recall on one group: measure the training set before changing the model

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

## Training runs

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

## When to stop a line of work

A change smaller than the seed spread, two rounds running, is not a gain. Stop adding that kind of data or
tuning that setting and go back to the tally: which group is still short? *(Practice, not measured.)*

## Per-survey learning (optional last stage)

The idea: after the base model has run on a survey and a reviewer has said yes or no to some of its
detections, a short round of training on those labels finds more animals **in that same survey**: its water,
light and substrate. **This has not been measured yet.** Develop and test it on open surveys only:

1. Fix the recipe: how many detections are reviewed, how they are chosen (highest score, a spread of scores,
   one per group of sightings), how long the extra training runs, and the threshold afterwards.
2. On a pipeline-test survey, with two seeds, compare animals found by the base model plus the reviewer
   against animals found after the per-survey round, **at the same total review effort**.
3. If it is a gain larger than the seed spread, it becomes part of the procedure that is frozen
   ([sealing-and-comparison.md](sealing-and-comparison.md) has the conditions for using it on a sealed
   survey). If not, leave it out.

The adapted weights belong to that survey. They are not the base model and do not carry to the next survey.
