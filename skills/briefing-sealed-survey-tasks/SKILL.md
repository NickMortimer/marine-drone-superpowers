---
name: briefing-sealed-survey-tasks
description: Use when writing a prompt, task brief, hand-off or instructions for another agent, subagent, coding session or overnight/unattended run that will work in a drone or aerial survey data root where some surveys are sealed, blind, held out or embargoed for a comparison with human counts — a first detection or candidate run with a borrowed model, thumbnail export for sorting, building a training set, tallying marks or class balance, training, scoring — or when old weights, detections, crops or training sets made with held-out surveys sit in the same folders; also when an earlier agent listed, counted or summarised sealed data "just to check", or kept going past the job it was given.
---

# Briefing an agent for work near sealed surveys

A receiving agent knows only what the brief says, and it will be helpful: it explores the data root to get its
bearings, prints summaries, tunes what looks wrong, and starts the obvious next job. Each of those can spoil a
blind comparison, and none can be undone. Prose such as "be careful with the held-out surveys" does not stop
them. **The brief has to carry the seal as lists, a gate, a tested loader and a stop.**

What the seal protects, and what is allowed, is in the **developing-drone-detectors** skill
(`references/sealing-and-comparison.md`). This skill is the form of the hand-off.

## The brief has seven parts, in this order

Write every part. A part that does not apply is written as "none", not left out.

| # | Part | What it holds | What goes wrong without it |
|---|---|---|---|
| 1 | **Task** | One line. One job, with its limit in the title ("candidates only") | The agent carries on into the next job |
| 2 | **Why** | What the paper compares, that some surveys are sealed, that a leak cannot be repaired | Rules without a reason get bent in cases they did not foresee |
| 3 | **Paths** | Data root, inputs, a new empty output folder; **sealed surveys and their sites**; pipeline-test surveys and whether this run includes them; **contaminated material** (old weights, detections, training sets, crops made with sealed data) | The agent finds these by scanning, which is itself the leak |
| 4 | **Rules** | The four fixed rules below, plus any for this job | |
| 5 | **Steps** | Numbered. Step 1 is the gate. Each step names its output file and columns | Outputs that cannot be checked or resumed |
| 6 | **Report** | Expected against done, counts per survey, surprises, questions | "Done" with nothing to check it against |
| 7 | **Stop** | "Then STOP. Do not start anything else." | A training run, a rerun at another threshold, a tidy-up |

### The four fixed rules (part 4)

Copy these in; change only the words for the job.

1. **Never list, open, count or read anything in a sealed or contaminated path. Not even `ls`.** If unsure
   whether a path is sealed, stop and ask. (A file count or a class tally is information from the sealed set.)
2. **Load data only through one function that checks a denylist and refuses those paths. Write and test it
   first, with a made-up path name.** Start from the survey manifest, never from a glob of the data root;
   folders of thumbnails and crops mix sealed and open surveys.
3. **State what must not change:** no training in an inference job; no change to the threshold, tiling or
   model after seeing results; no filtering of the output.
4. **No coordinates in reports or chat.** Animal locations are sensitive. Counts, scores and settings only.

### The gate (step 1)

**Attended run:** step 1 is "Show me the surveys you intend to process, with their sites, and the denylist.
STOP until I confirm."

**Unattended run:** there is nobody to confirm, so the gate moves into the brief. The owner fills in the
**list of surveys to process** (an allow-list), and step 1 becomes "Process only the surveys on this list. If
one is missing or does not match what is on disk, skip it and report it; do not look for a replacement." Never
write "make reasonable choices and keep going" about which surveys to touch.

### Steps that make the output usable later (part 5)

Put in whichever apply; each exists because its absence cost a rerun.

- **Log what the model is**: weights hash, architecture, expected input size, tiling and preprocessing. If any
  is unclear from the model's files, ask; do not guess.
- **Run a borrowed model unchanged**, at native resolution in tiles, at a threshold written in the brief.
- **Resumable**: skip frames already written.
- **A row for every frame processed**, with empty box fields where nothing was found. Otherwise "no detections"
  and "never ran" look the same, and rates per frame cannot be computed.
- **Thumbnails in random order**, with an ID table linking each to its image, box and score, so the sorter is
  not led by survey or score.
- **Lists for review are lists, not filters** (for example frames with many detections).
- **One row in a provenance ledger**: date, model, weights hash, threshold, surveys, frames processed, output
  path, code commit.

## Worked example

A first run of a borrowed detector to make candidates for sorting: [example-brief.md](example-brief.md). Start
from it and change the steps; keep the parts and their order.

## Before sending, check

- Are the sealed surveys **and their sites** listed, or is the agent left to work out which are sealed?
- Is anything described as "old", "v1" or "previous" listed under contaminated, with paths?
- Does any sentence invite looking around ("have a look at the layout first", "treat anything that looks like
  weights as old")? Replace it with the layout written out, or with "ask me".
- Does the job have one deliverable and a stop? Two jobs are two briefs; the second is written after the first
  report has been read.
- Could a count, table or plot asked for in the report include sealed surveys? Say "open surveys only".
- Is every value the agent might tune (threshold, tile size, box size) written in the brief?

## Common mistakes

- Trusting a capable agent with a short brief. Capability shows up as initiative, which is the risk here.
- Asking the agent to confirm at the end that nothing sealed was used. It checks its own outputs; the tested
  loader at the start is what prevents it.
- An exclude list without the contaminated material: the agent reuses old detections "for comparison".
- "Skip what you are unsure of" about a survey's status in an attended run. Unsure means stop and ask.
- Building the training set, the class table and the first training run in one overnight brief.
- Splitting by survey when the sealed surveys share sites with open ones: list sealed **sites**.
