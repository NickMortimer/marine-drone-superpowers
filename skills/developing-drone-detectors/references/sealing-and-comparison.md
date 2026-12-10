# Sealing and the comparison with the human

Steps 2 and 8 of the path in [SKILL.md](../SKILL.md): what keeps the comparison true, and how a model gets
better without spoiling it.

## Seal and split before any training code exists

The paper compares the model with a human on surveys the model has never learned from. **The seal is about
information flow, not folder access: nothing learned from a sealed survey may reach the base model, or any
choice made about the procedure, until that survey is retired into training.** (The one declared exception,
a small round of learning *within* a survey that stays in that survey, is [below](#per-survey-learning-on-a-sealed-survey).)

| Feeds back into the model (never) | Does not feed back (allowed, logged, owner's decision) |
|---|---|
| Training or validating the **base model** on sealed photos, marks, crops, thumbnails, old detections, or weights from a model trained on them | Running the **frozen procedure** on sealed surveys for the comparison itself |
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

**The procedure is frozen, not just the weights.** Before it meets sealed data, fix and record: the base
weights (hashed), thresholds, grouping settings, the per-survey learning recipe if one is used, and the
score floor for adjudication; and check the training manifest against the denylist. Every one of those is
chosen on the pipeline-test surveys. The result is reported as it comes. The next procedure cannot be built
from what that result showed and then scored on the same surveys as if blind.

1. Before the first comparison, divide the sealed surveys into **tranches by site**. Tranche A is for the
   first model; the rest stay closed.
2. Develop on open data and the pipeline-test surveys only. Freeze. Run tranche A once. Report.
3. Tranche A is now spent. **Retire it into training** (its human marks are new labelled data) or keep it as
   an extra development survey. This is how sealed data makes the next model better.
4. Develop the next procedure. Freeze. Run it, and the earlier frozen ones, on tranche B: a like-for-like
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


## Per-survey learning on a sealed survey

A small round of learning on each survey ([training-rounds.md](training-rounds.md)) does not break the seal
when it is a declared part of the frozen procedure and all of these hold:

1. **Identical for every survey**: the same number of detections reviewed, chosen the same way, the same
   training length and threshold, all fixed on open surveys.
2. **Only labels made inside the procedure**: a reviewer's yes or no on the model's own detections in that
   survey. Never the blind human marks the comparison rests on.
3. **Nothing carries across surveys**: the adapted weights are used on that survey only. They never reach the
   base model or another sealed survey.
4. **Both stages are reported**: the frozen base alone, then after the per-survey round.
5. **The reviewer's time in the loop is reported**: the comparison is "procedure plus so many minutes of
   review" against a full human count.

How that stage is scored: the thing compared with the human is the procedure *including its reviewer*. Its
result is cumulative: animals the reviewer confirmed in the loop plus what the adapted model then finds; the
second stage's new finds are also reported on their own. The loop reviewer's decisions are the procedure's
claims, scored against the reference like any detection. They are **not adjudication** (that reviewer sees
boxes and knows the source) and do not enter the comparison's reference.

Animals confirmed by blind adjudication ([evaluation.md](evaluation.md)) on a sealed survey join the
comparison's reference. They reach the model only when the tranche is retired into training.

## Test mode and normal use

- **Test mode** (a survey used for the comparison): the blind marks are made by someone who has not seen that
  survey through the model: not its loop reviewer, and with no boxes or scores shown. The loop reviewer is the
  kind of person who would do it in normal use, working to the same fixed effort, so the test measures the
  procedure as it will really be run.
- **Normal use** (every other survey): there are no blind marks. One person runs the model, reviews, does the
  per-survey round and reviews again; the aim is the best count for that survey. The independence rules above
  do not apply. What still applies is the flow back into the base model: nothing learned on a sealed survey
  reaches it until that survey is retired into training.
