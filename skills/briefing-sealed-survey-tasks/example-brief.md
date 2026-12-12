# Example brief: first candidate run with a borrowed detector

An attended run. Fill in the brackets. For an unattended run, replace step 1 as described in
[SKILL.md](SKILL.md#the-gate-step-1).

```
# Task: first [MODEL] detection run (candidates only)

## Why
I am restarting a [ANIMAL] detector from a model that has never seen my data, for a
paper that compares it with human observers. Some surveys hold the human results
and are SEALED. Nothing from them may be touched, or the comparison is invalid.

## Paths
- Data root: [PATH]
- [MODEL] weights: [PATH]
- Output folder (new, empty): [PATH]
- Sealed surveys and sites: [LIST]
- Pipeline-test survey (leave out of this run): [NAME]
- Contaminated material (v1 weights, v1 detections, old training sets, crops): [PATHS]

## Rules
1. Never list, open, count or read anything in a sealed or contaminated path. Not
   even `ls`. If unsure whether a path is sealed, stop and ask me.
2. Load data only through one function that checks a denylist and refuses those
   paths. Write and test it first, using a made-up path name.
3. Do not train anything. Do not change the threshold after seeing results.
4. No coordinates in reports or chat; animal locations are sensitive.

## Steps
1. Show me the list of surveys you intend to process, with their sites, and the
   denylist. STOP until I confirm.
2. Log the [MODEL] weights hash, architecture, and the input size, tiling and
   preprocessing it expects. If any of that is unclear from its files, ask me.
3. Run [MODEL] unchanged on every confirmed survey, at native resolution in tiles,
   threshold [VALUE]. Make the run resumable and skip frames already written.
4. Write one detections file per survey: image, x1, y1, x2, y2, score. Include a row
   for every frame processed, with empty box fields where nothing was found.
5. Export candidate thumbnails for my sorting tool in random order, with an ID table
   linking each thumbnail to its image, box and score.
6. Write a list of frames with four or more detections. For my review only; do not
   filter them out.
7. Add a row to provenance_ledger.csv: date, model, weights hash, threshold, surveys,
   frames processed, output path, code commit.

## Report when done
- Surveys and frames expected, processed, failed or skipped
- Detections per survey, and the score distribution
- Anything surprising, and any questions

Then STOP. Do not start anything else.
```
