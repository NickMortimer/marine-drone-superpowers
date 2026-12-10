# First labels: anything that finds the animal is a start

Steps 3 and 4 of the path in [SKILL.md](../SKILL.md): get from nothing to a few thousand rough boxes quickly.

## Sources, quickest first

| You have | Turn it into boxes |
|---|---|
| **A borrowed model** (someone else's detector for this or a similar animal) | Run it on your open surveys at a low threshold. Review its detections in a thumbnail-sorting tool: yes → box, no → hard negative. |
| **Old point marks** from human counts | A square box sized from the expected animal size in pixels ([scale-and-altitude.md](scale-and-altitude.md)). *(Practice, not measured.)* |
| **Sorted thumbnails or crops** from earlier work | Place each back in its source photo. Keep the box the crop was cut from if it was recorded; otherwise locate the crop in the photo by matching. *(Practice, not measured.)* |
| **A rough model of your own** | Train on whatever boxes exist tonight, run it on open surveys tomorrow, review, repeat. |

Only open surveys feed any of this. Marks, crops and detections from sealed surveys stay out
([sealing-and-comparison.md](sealing-and-comparison.md)).

## A borrowed model: measure, then decide

1. **Measure it first.** Run it on a pipeline-test survey and score it like any run
   ([evaluation.md](evaluation.md)). It costs an hour and no labels.
2. **Use it whatever the score.** On one survey, one borrowed model found 11% of deep and 43% of surface
   turtles at its lowest threshold, so a lower threshold would not have rescued it. It still helped:
   - as a **finder**: every animal it finds is a label you did not have;
   - as a **second reference**: its confirmed detections included animals the human marks missed;
   - as a source of **hard negatives**: detections a reviewer rejected.
3. **Ask what it was trained on.** If it may have seen your sealed surveys, its detections on them and any
   weights started from it carry sealed information.

One survey and one borrowed model: another may do far better. That is why step 1 is to measure.

## Train your own

- Start from **general pretrained weights** (the detector's standard public checkpoint). Their provenance is
  known. Starting from a borrowed model's weights is allowed when its training data is known to be clear of
  your sealed surveys; nothing has been measured on whether it helps, so treat it as a recipe to compare
  against general weights with two seeds.
- **A first model is useful sooner than you expect.** One overnight trial on a few hundred outlined turtles,
  no blank tiles, scored on the part of one survey then available, found 22 of 23 surface and 57 of 119 deep
  marks at threshold 0.5, with 12.6 unmatched detections per frame: useless as a counter, good as a finder for
  the next round of labels.

## Quantity before polish

All from one pipeline-test survey (2,316 frames, 366 deep and 166 surface turtle marks):

- **Rough boxes in quantity beat careful outlines.** Adding about 3,700 thumbnail boxes, with no outlining, to
  a set of 266 outlined turtles raised deep recall from 24% to 37% at about 0.66 unmatched detections per
  frame.
- **Outlines did not beat boxes.** Same data, two seeds each: deep marks found at threshold 0.5 were 77 and 50
  with outlines, 73 and 64 with boxes. The seed spread is larger than the difference.
- So: spend reviewer time on *more animals of the missing kind*, not on better shapes.

## Training windows

*(Practice, not measured.)* Cut tiles of the model's input size around each find at native resolution, offset
at random so the animal lies anywhere in the tile and no neighbouring animal is cut by the edge; cap the number
of animals per tile so one aggregation does not dominate. Label every known animal in the tile, not only the
one it was cut for: an unlabelled animal in a training tile is taught as background.
