---
name: developing-drone-detectors
description: Use when building, training, evaluating or improving an object detector (RF-DETR, YOLO, DETR, Faster R-CNN) for animals or objects in drone or aerial survey photos — turtles, dugongs, sharks, rays, seals, birds, debris; when starting on a new animal with only point marks, sorted thumbnails or someone else's (borrowed, pretrained) model; when flying height, altitude or GSD changes how big the animal is in pixels, tile size, or whether surveys can be pooled; when splitting surveys into train/validation/test, choosing between training runs, or recall is low for one kind of target (deep, faint, small, a substrate); when a detection has no human mark and may or may not be a false alarm; when fine-tuning on each survey; or when a held-out or blind comparison with human counts must stay defensible for a paper.
---

# Developing detectors for drone survey photos

The quickest route to an accurate detector, and to a comparison with human counts that holds up. Follow the
steps in order; each links to a page with the detail.

Three principles:

1. **Scale first.** How many pixels the animal covers decides tiles, boxes and which surveys can be pooled.
2. **Anything that finds the animal is a start.** A borrowed model, old point marks, sorted thumbnails, a rough
   model of your own. Rough boxes in quantity, then improve in rounds.
3. **Nothing from a sealed survey reaches the base model or any choice about the procedure.** And a model is
   never penalised for finding an animal nobody had found yet.

## The path

### 1. Work out scale
GSD = height above the water ÷ focal length in pixels; animal size in pixels = body length ÷ GSD. The altitude
a drone records is not its height above the water (one survey: about +7 m), so fix height first.
`scripts/gsd.py --height 40 --dh 6 --fx 3650 --animal 0.5 1.1` prints GSD, animal size in pixels and the tile
overlap needed. Tally animal size in pixels per survey before pooling surveys.
→ [references/scale-and-altitude.md](references/scale-and-altitude.md)

### 2. Set the split and the seal, before any training code exists
Surveys a human counted, which the paper compares against, are sealed: nothing learned from them may reach the
base model or a choice about the procedure. Split by **site**, not photo or survey: the same animal is in overlapping photos,
the next flight line, and the same place on other days. Keep pipeline-test surveys (well marked, never trained
on) for development; their numbers are development numbers. Divide the sealed surveys into tranches now.
→ [references/sealing-and-comparison.md](references/sealing-and-comparison.md)

### 3. Find animals with whatever you have
Run a borrowed model on a pipeline-test survey and score it before deciding anything (an hour, no labels).
Whatever it scores, use it as a finder, a second reference and a source of hard negatives; ask what it was
trained on. Point marks and sorted thumbnails are finds too.
→ [references/first-labels.md](references/first-labels.md)

### 4. Turn finds into rough boxes and training windows
Quantity before polish: thousands of rough boxes beat hundreds of careful outlines, and outlines did not beat
boxes by more than seed noise. Cut tiles at native resolution; label every known animal in each tile.
→ [references/first-labels.md](references/first-labels.md)

### 5. Train your own model
From general pretrained weights. A first overnight model is a useful finder long before it is a counter. Make
training resumable and log config, seed and code version; keep the scripts in version control.
→ [references/training-rounds.md](references/training-rounds.md)

### 6. Score every run the same way
On the pipeline-test surveys, with one fixed script: recall at a matched rate of unmatched detections per
frame, per subgroup, on the same frames, with two or more seeds per recipe, per animal as well as per frame.
A detection nobody has reviewed is **unreviewed**, not a false alarm; all known animals from every source
count. `scripts/recall_at_fa.py reference.csv recipe_s1.csv recipe_s2.csv other_s1.csv ...`
→ [references/evaluation.md](references/evaluation.md)

### 7. Add what is missing, and repeat
Before changing the model, count the training targets by the same subgroups as the test survey (one run: 10
deep turtles in training, 366 in the test survey). Add the missing group, the confusers the model fires on,
and blanks; then go back to step 5. Stop a line of work when its gain is smaller than the seed spread.
→ [references/training-rounds.md](references/training-rounds.md)

### 8. Freeze the procedure, then compare with the human
Freeze everything (weights, thresholds, grouping, any per-survey learning recipe) on open data. Run one
tranche once; report it as it comes. Run all candidates first, then adjudicate human-only and model-only
locations together, source hidden. Retire the spent tranche into training; the next model meets the next
tranche. A small round of learning on each survey is allowed when it is a declared part of the procedure.
→ [references/sealing-and-comparison.md](references/sealing-and-comparison.md),
[references/evaluation.md](references/evaluation.md)

### 9. From detections to counts
Per-frame recall is not a count. Georeference detections (**direct-georeferencing** skill; fix the projection
height first) and group looks into animals (**grouping-drone-sightings** skill). Apply the same grouping to the
human marks before comparing totals.

## Quick reference

| Symptom | Likely cause | Do |
|---|---|---|
| Animals smaller in pixels than expected | recorded altitude is not height above the water | fix height, rerun `gsd.py` |
| Model trained on one survey misses animals on another | different GSD or camera | tally size in pixels per survey; resample or train across scales |
| New run "worse" at threshold 0.5 but fewer detections | operating point moved | compare at matched unmatched detections per frame |
| Two recipes differ by a few points | seed noise | second seed, same frames |
| Recall low on one group | group missing from training | tally training by group; add that group |
| Many detections on other animals or people | confusers absent | add them as negatives / classes |
| A detection has no human mark | marks incomplete | it is unreviewed; adjudicate; add to the reference |
| Borrowed model scores badly | it is a finder, not your detector | use its finds as labels; train your own |
| Best checkpoint worse than last | selection metric mismatched to labels | box mAP; score both |
| Blind result shows a weakness | that tranche is spent | fix on open data; score on the next tranche |
| Counts swing with the dedup distance | height error, global clustering | grouping-drone-sightings |

## Common mistakes

- Training before knowing the animal's size in pixels, or shrinking whole photos to the model's input.
- Polishing outlines while a whole kind of target (deep, small, one substrate) is missing from training.
- Splitting by photo or survey: the same animals sit on both sides.
- Tuning anything (threshold, NMS, dedup radius) on the blind surveys, or printing counts or summaries of their
  marks "just to check": a summary that shapes the next training set is a leak.
- Scanning the survey root with a glob instead of starting from the manifest filtered by the denylist.
- Calling a detection a false alarm because no human marked it.
- Declaring polygons/blanks/backbone better from one seed at one threshold.
- Improving a model after seeing its blind result and scoring it on the same surveys as blind.
- Quoting pipeline-test numbers as held-out performance.
- Listing possible causes of low recall without counting the training set first.

## Care with data

Positions of animals and unreleased survey data can be sensitive: report counts, recall and settings, not
coordinates.
