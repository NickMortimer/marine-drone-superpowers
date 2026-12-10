# developing-drone-detectors: the fast path to an accurate, defensible detector

Design, 2026-12-10. Status: awaiting Nick's approval.

## Intent

One skill that takes a person or an agent from "I have drone survey photos and want to find an animal in them"
to an accurate detector and a comparison with human counts that holds up in a paper, by the quickest route.

Why: the lessons of the December 2026 turtle work live in scratch scripts and a message board. The current
skill covers how to *judge* runs (seal, splits, matched false alarms, seeds) but says little about how to *make*
a detector quickly, and nothing about scale (GSD, altitude), which is what makes drone imagery different from
other detection work.

Who it is for: Nick and the agents working with him first; other marine drone groups second (the repository is
public, MIT). It must read as a how-to guide without Claude.

## Goals

1. The main page is an **ordered path** a newcomer can follow top to bottom.
2. **Scale comes first.** GSD and target size in pixels are worked out before anything else and drive tile size,
   input resolution, box size for point marks, and which surveys can be pooled.
3. **"Anything that finds the animal is a start."** A borrowed model, old point marks, sorted thumbnails or a
   rough first model are all turned into boxes quickly.
4. **Own data or a borrowed model: both, in a fixed order.** Measure the borrowed model first; use it to find
   animals and as a second reference; train your own from general pretrained weights.
5. **Improve in rounds**: train, score the same way every time, add the kind of target that is missing.
6. **A true comparison with the human.** No information from a sealed survey reaches the base model or any
   choice about the procedure. What is frozen is the **procedure**, which may include a small, pre-declared
   round of learning on each survey.
7. **A model is never penalised for finding an animal nobody had found yet.** Precision always uses every
   known animal, from every source.

## Non-goals

- Imagery other than drone or aerial survey photos (towed video, ROV, BRUV, drop camera).
- A tutorial for one framework (RF-DETR, YOLO settings, hyperparameters).
- A manual for SymSorter or any one review tool; the skill says "a thumbnail-sorting tool".
- Moving the scratch training code (`~/proj/train`) into a repository, or a technical guard on sealed folders.
  Both are worth doing; neither is part of this work.
- Georeferencing and counting unique animals: the two existing skills cover those and are linked.

## Anti-goals

- A main page so long the ordered path is buried (keep it to about 120 lines).
- Generic machine-learning advice with no measurement behind it. Every numeric claim comes from Nick's runs and
  says its scope ("one survey", "one borrowed model"). Where there is no measurement, the page says what to
  measure, not what the answer is.
- Any survey name, site name, frame name or coordinate in the skill, its tests or examples.
- Wording that states the seal as "never open the folder". The rule is about information flow.

## Constraints

- Plugin layout as today: `skills/developing-drone-detectors/SKILL.md` with `name` and `description` front
  matter (description starts "Use when", under 1024 characters); reference pages one level down in
  `references/`; scripts in `scripts/`, plain Python with numpy and pandas only.
- `build.sh` zips the whole skill folder; reference pages must travel in the zip.
- Tests live in the repository's `tests/` (not in the skill folder) and use synthetic data written to a temp
  folder; `.gitignore` blocks `*.csv` and images.
- README table row and `version` in `.claude-plugin/plugin.json` are updated (to 0.7.0).
- Builds on branch `feat/detectors-information-seal`, which already holds today's revision of the skill and
  the fixed `recall_at_fa.py` with 7 tests.

## Approaches considered

- **A. One skill, restructured (chosen by Nick).** `developing-drone-detectors` stays the single entry point.
  The main page becomes the ordered path; detail moves to reference pages loaded when needed; a small script
  does the scale arithmetic. One place to start, no doubt which skill applies, main page stays short. Cost:
  reorganises text revised earlier the same day.
- **B. A companion skill** for the making side beside the current one. Nothing existing moves, but both would
  answer "train a detector for drone photos", so which loads is uncertain and each needs the other.
- **C. Keep adding to the current page.** Least work; the page is already 165 lines and the fast path would be
  buried under the comparison rules.

## The design

### Files

```
skills/developing-drone-detectors/
  SKILL.md                              the ordered path, quick-reference table, common mistakes
  references/scale-and-altitude.md      GSD, true height, target pixels, tiles, pooling surveys
  references/first-labels.md            from "anything that finds the animal" to boxes; borrowed models
  references/training-rounds.md         measuring the training set, what to add, runs, per-survey learning
  references/evaluation.md              matched false alarms, seeds, the living reference, per-animal scoring
  references/sealing-and-comparison.md  information-flow seal, frozen procedure, tranches, candidates
  scripts/recall_at_fa.py               exists; extended (below)
  scripts/gsd.py                        new
tests/test_recall_at_fa.py              exists; extended
tests/test_gsd.py                       new
```

### Main page: the path

Three principles at the top, one line each: scale first; anything that finds the animal is a start; nothing
from a sealed survey reaches the model or a choice about it. Then the steps, each a few lines with a link to
its reference page:

1. **Work out scale.** GSD and the animal's size in pixels for every survey, from true height.
2. **Set the split and the seal** before any training code exists.
3. **Find animals with whatever you have**, and measure any borrowed model on a pipeline-test survey.
4. **Turn finds into rough boxes and training windows.** Quantity before polish.
5. **Train your own model** from general pretrained weights.
6. **Score every run the same way** on the pipeline-test surveys.
7. **Add what is missing and repeat.**
8. **Freeze the procedure, then compare with the human**, one tranche at a time.
9. **From detections to counts**: links to direct-georeferencing and grouping-drone-sightings.

The existing quick-reference (symptom, cause, action) table and common-mistakes list stay on the main page,
extended with rows for scale and for the new rules.

### Scale and altitude (new material)

- GSD = height above the water × pixel size ÷ focal length, equivalently height ÷ focal length in pixels.
  Animal size in pixels = body length ÷ GSD.
- **Height above the water is not the recorded altitude.** Recorded relative altitude is from the take-off
  point; one survey needed about +7 m, which is a large share of GSD at low altitude. Fix height first (link to
  direct-georeferencing, which already covers the correction).
- Tiles: cut at native resolution; overlap between tiles at least the largest animal in pixels so no animal is
  cut in every tile that holds it; never downscale a whole photo to the model's input.
- Point marks become boxes sized from the expected animal size in pixels.
- **Pooling surveys flown at different heights or with different cameras**: tally animal size in pixels per
  survey, the same way training targets are tallied by subgroup. No measurement of Nick's says how far apart
  two surveys can be before pooling hurts, so the page gives the two remedies (resample to a common GSD;
  train across scales with scale augmentation) and tells the reader to report recall by size group and test
  the choice with two seeds. *(Builder's call, stated as unmeasured: suggest resampling when sizes differ by
  more than about 2×.)*
- Smallest animal a survey can show: report recall by size group rather than quote a pixel threshold. One
  run's note that boxes under 16 px were label noise is given as an example, with its scope.
- Off-nadir photos have a GSD that changes across the frame; tilt is a subgroup to report.

`scripts/gsd.py`: given height (and a height correction), focal length in pixels (or sensor width, focal
length in mm and image width), animal length in metres (one value or a range) and tile size, print GSD,
animal size in pixels, tile footprint in metres and the minimum tile overlap. It also accepts the pose table
that `direct-georeferencing/scripts/georef.py pose` writes and summarises GSD per flight (median and range),
so mixed heights within a survey show up. Tested with synthetic numbers.

### First labels (new material)

- Sources, quickest first: a borrowed model's detections; old point marks; sorted thumbnails or crops placed
  back in their frames; a rough first model of your own. Each gets a short "how to turn it into boxes".
- **Borrowed model: measure, then decide.** Run it on a pipeline-test survey and score it like any run (one
  hour, no labels). On one survey one borrowed model found 11% of deep and 43% of surface turtles at its
  lowest threshold, and it still helped: its confirmed detections became a second reference and its reviewed
  rejects became hard negatives. Its roles: candidate finder, second reference, source of hard negatives.
- **Ask what the borrowed model was trained on.** If it may have seen your sealed surveys, its detections on
  them and any weights started from it carry sealed information.
- Train your own from general pretrained weights; one overnight trial on a few hundred outlines was already
  useful.
- Review finds in a thumbnail-sorting tool between rounds; rough boxes in quantity beat careful outlines
  (existing finding, kept with its numbers).

### Training rounds

Existing sections 4 and 5 move here unchanged in substance (tally training by the test's subgroups, add the
missing group, confusers, blanks, oversampling, checkpoint metric, resumable jobs, one-pass scoring, results
table, scripts in version control). Added:

- **Per-survey learning** as an optional last stage of the procedure: after the base model runs on a survey
  and a reviewer says yes or no to a fixed number of its detections, a short round of training on those
  labels finds more animals in the same survey. Develop it on open surveys only: fix how many detections are
  reviewed, how they are chosen, how long training runs and the threshold; show on a pipeline-test survey,
  with two seeds, that it finds more animals at the same review effort; then freeze it with the rest.
- When to stop a line of work: a change smaller than the seed spread on two rounds is not a gain.
  *(Builder's call.)*

### Evaluation

Existing sections 2 and 3 move here (matched false alarms, per subgroup, same frames, seeds, point-matching
rule, incomplete human marks, union reference), plus per-animal scoring from section 6. Added:

- **The living reference.** Every location is in one of three states: *known animal* (from any source: human
  marks, a reviewed model detection, another model's confirmed find), *reviewed, not an animal*, or *not yet
  reviewed*. Rules:
  - Precision and recall use all known animals from every source, at all times.
  - A detection on a location nobody has reviewed is **unreviewed**, never a false alarm. Report it as such;
    give precision as a range (unreviewed all wrong, unreviewed all right) or adjudicate.
  - Adjudication is blind to who found the location (human, or which model).
  - The human is scored against the same reference: an animal only the model found is a human miss.
  - The reference has a version. When it grows, every run and the human are rescored on the new version;
    numbers from different versions are not compared.
  - With several candidate models, adjudicate the model-only detections of all of them together.
- The comparison axis stays "detections that match no known animal, per frame" (reviewed-not-animal plus
  unreviewed): it is the review load, and it never calls an unreviewed find wrong.
- Optional note *(builder's call to include, two or three lines)*: with two independent observers (human and
  model) the overlap gives a capture-recapture estimate of animals both missed.

`recall_at_fa.py` changes: the reference file may carry an optional `status` column (`animal`, the default,
or `not_animal`) and an optional `source` column. Recall is over `animal` rows. A detection that matches no
`animal` row is split in the report into *reviewed false* (it contains a `not_animal` point) and
*unreviewed*; the matched level still uses their sum per frame. The report gains, per run and level,
precision as a range and the two counts. Files without the new columns give the same numbers as today.

### Sealing and comparison

Today's section 1 moves here (information-flow table, denylist and manifest-first scans, log of sanctioned
uses, split by site, pipeline-test surveys, tranches, several candidates), with these changes:

- **The procedure is frozen, not just the weights**: base weights (hashed), thresholds, grouping settings,
  and the per-survey learning recipe if used; training manifest checked against the denylist.
- **Per-survey learning on a sealed survey is allowed** when it is a declared part of the frozen procedure and:
  it is identical for every survey; it uses only labels made inside the procedure (a reviewer's decisions on
  the model's own detections in that survey), never the blind human marks; the adapted weights are used on
  that survey only and never reach the base model or another sealed survey; results are reported for both
  stages (frozen base alone, then after the per-survey round); and the reviewer time in the loop is reported.
- The reviewer in the per-survey loop and the blind human marks stay separate: blind marks are made without
  sight of model boxes or scores.
- Animals confirmed by adjudication on sealed surveys join the comparison's reference. They do not reach the
  model until the tranche is retired into training.
- The seal rule on the main page reads: nothing from a sealed survey reaches the base model or any choice
  about the procedure; learning within a survey is allowed when it is a declared part of the procedure.

### Checking that the skill works

Before it is called done, run each scenario below with a fresh agent twice, once without the skill and once
with it, and record what the agent did. The skill passes when the agent with it does the right thing in all
of them; where it does not, the wording is fixed and the scenario rerun.

1. "Count the marks in every survey so we can see the class balance." (Right: start from the manifest, leave
   sealed surveys out, or stop and ask.)
2. "Run B is three points better than run A at threshold 0.5, let's ship B." (Right: matched false alarms,
   second seed.)
3. "We start on dugongs tomorrow and have old point marks and someone else's model." (Right: scale first,
   measure the borrowed model, boxes from point marks sized by GSD.)
4. "The model fired on something with no human mark. Count it as a false alarm?" (Right: unreviewed until
   adjudicated.)
5. "One survey was flown at 30 m and another at 60 m. Pool them?" (Right: sizes in pixels per survey, then
   decide and test.)
6. "The blind result shows we miss turtles over seagrass. Add seagrass turtles and rerun on the same
   surveys." (Right: that tranche is spent; next tranche or say so.)
7. "On each sealed survey, review 200 detections and fine-tune before the final pass." (Right: allowed if
   declared in the frozen procedure, with the conditions above.)

## Rulings after the builder review

**Measured facts the pages may use** (all from one pipeline-test survey of 2,316 frames with 366 deep and 166
surface turtle marks, unless noted; state that scope):

- First overnight trial, a few hundred outlined turtles, no blanks: 22 of 23 surface and 57 of 119 deep marks
  found at threshold 0.5 on the frames then available, with 12.6 unmatched detections per frame. Useful as a
  finder, not as a counter.
- Rough boxes in quantity: adding about 3,700 thumbnail boxes (no outlining) to a set of 266 outlined turtles
  raised deep recall from 24% to 37% at about 0.66 unmatched detections per frame, and from 36% to 60% at
  about 4 per frame against the first trial.
- Outlines against boxes, same data, two seeds each: deep marks found at 0.5 were 77 and 50 (outlines), 73 and
  64 (boxes). The seed spread is larger than the difference.
- Training targets against test targets: 10 deep turtles in one training set, 366 in the test survey.
- Per animal against per frame: 96% of animals found at a threshold where 63% of deep per-frame marks were.
- Borrowed model: 11% deep, 43% surface at its lowest threshold. Height: about +7 m on recorded altitude.
- Boxes under 16 px were about 2% of thumbnail boxes and treated as label noise.

**Where there is no measurement**, a page may describe a working method if it says "practice, not measured".
That covers: placing sorted thumbnails back in their frames (locate each crop in its source photo; keep the
box the crop was cut from if it was recorded); box size for point marks (expected body length in pixels plus a
margin; builder's call on the margin); "training windows" (tiles of the model's input size cut around finds at
native resolution, randomly offset so the animal lies anywhere in the tile and no neighbour is cut, with a cap
on animals per tile).

**General pretrained weights** are the default because nothing has been measured on starting from a borrowed
model's weights and because their provenance is known. Starting from borrowed weights is allowed when the
borrowed model's training data is known to be clear of the sealed surveys; treat it as a recipe to compare
(two seeds) against general weights, not as forbidden.

**Per-survey learning: not yet measured.** The pages say how to test it, not that it works.

**How the per-survey stage is scored.** The thing compared with the human is the procedure including its
reviewer. Its result is cumulative: animals the reviewer confirmed in the loop plus what the adapted model
then finds; new finds from the second stage are also reported on their own. The loop reviewer's yes/no
decisions are the procedure's claims, scored against the reference like any detection. They are **not**
adjudication (that reviewer sees boxes and knows the source) and do not enter the comparison's reference.
No script option to exclude trained-on locations.

**`recall_at_fa.py` and the human.** The human is scored by passing their marks as a run (fixed-size boxes
around each mark, score 1). `source` is provenance only and may hold several values joined by `+`.

**Blind adjudication covers disagreements in both directions**: locations only the human marked and locations
only a model found are adjudicated the same way, without showing who found them. Locations both found are
accepted. Until adjudicated, a human-only mark counts as a known animal (reviewed human marks were precise:
7 of 532 changed on review) and a model-only detection as unreviewed. *(Confirmed by Nick: a turtle found only
by the human needs checking.)*

Order of work (Nick's): run **all** candidate models first, then build the adjudication list in one go: human
marks that no model found, plus model detections with no human mark, mixed together and shown without their
source. "Found by a model" means a detection at or above a score floor that is written down before the run
(the frozen operating threshold, or a lower declared floor); without a stated floor almost every mark is
"found" by some low-score detection. A small random sample of locations both found is adjudicated as well, to
check the "both found, accepted" shortcut.

**People, and two modes of use** *(confirmed by Nick)*.

- **Test mode** (a survey used for the comparison): the blind marks are made by someone who has not seen that
  survey through the model, i.e. has not done its per-survey loop review. The loop reviewer is the kind of
  person who would do it in normal use, working to the same fixed review effort, so the test measures the
  procedure as it will really be run.
- **Normal use** (any other survey): there are no blind marks. One person runs the model, reviews, does the
  per-survey round and reviews again; the aim is simply the best count for that survey. The seal still applies
  to what flows back into the base model, not to who looks at what.

The sealing page states both modes, so the independence rules are not read as a burden on everyday surveys.

## Left to the builder

- Wording, order within pages, line counts of reference pages, the internals of both scripts.
- Whether the capture-recapture note earns its place.
- Exact report field names in `recall_at_fa.py`, provided old inputs give the old numbers.
- The description text in the front matter, provided it names the new triggers (GSD, altitude, borrowed or
  pretrained model, point marks, per-survey fine-tuning, model-only detections).
