---
name: sorting-turtle-thumbnails
description: Use when sorting or reviewing detector thumbnails of sea turtles by hand in SymSorter, when setting up a classes.yaml or key mapping for a thumbnail sort, when deciding whether a turtle is surface, shallow or deep, when labelling rocks, glints, humans or rejects among turtle candidates, or when turning sorted thumbnails into known marks or depth labels for a detector or depth classifier.
---

# Sorting turtle thumbnails

Each thumbnail is one detector candidate cut from a drone frame. The sort says what it is and, for turtles,
how deep. Labels from a sort become known marks, hard negatives and depth labels, so the same rule has to be
applied to every thumbnail, survey and reviewer.

## Classes and keys

Number keys 1–9 follow the order of `classes.yaml`; 0 is reject. Classes without a key fall back to the default
Shift+F shortcuts, so rare ones go last. Never give a class a letter: it can clash with a SymSorter grid tool
(P, B, D, ...).

| Key | Class | Use when |
|---|---|---|
| 1 | `turtle_surface` | Turtle in roughly the top metre (see the depth rule) |
| 2 | `turtle_shallow` | Below the surface band and: in clear water with shell colours and/or a shadow on the seabed visible; or, near the beach, visible in turbid water or in water you know is under 2–3 m deep |
| 3 | `turtle_deep` | In clear water, no shell colours and no shadow (and, near the beach, the water is not known to be under 2–3 m) |
| 4 | `rock` | Rock or reef. The bowen model confuses these with turtles |
| 5 | `waves` | Wave, whitewater, sun glint, water surface |
| 6 | `ray` | Ray |
| 7 | `dugong` | Dugong |
| 8 | `shark` | Shark |
| 9 | `boat` | Boat, ship, buoy |
| none | `beach`, `benthic`, `ocean`, `dolphin`, `human` | Rare in turtle candidates; `human` is very rare |
| 0 | `reject` | Anything else, a turtle you cannot call, or unusable: box far off the animal, two turtles in one box, image fault. There is no `unsure` class |

This is a turtle search, so the turtle classes are what matter. The other taxa are kept in case the candidates
hold them, because every non-turtle label is a hard negative or another animal for the detector. When you cannot
decide between a non-turtle class and another, use `reject`.

## Depth rule

Source: the "Turtle depth review" doc (Nick, 2026-12-09). The classifier feeds an availability correction from
acoustic tags that record depth in 1 m bins, so **surface means roughly the top metre.**

- **Surface:** shell or head at or breaking the surface, or within about a body length below it. Sharp outline,
  full shell colour. Glints or ripples on the shell are a strong sign.
- **Below the surface band:** shallow or deep, told apart as set out under "Shallow and deep in clear water".
  A softened outline, colour washed toward the water and no surface glints all point away from surface.
- **Cannot tell:** press 0 (`reject`), do not guess. This sort verifies training labels, so a thumbnail you
  cannot call is simply left out. (The two-class review doc used a separate unsure key for a reference set; that
  does not apply here.)
- Judge each turtle against the water immediately around it, never against turtles in other surveys. Murky water
  makes everything look deeper.
- Zoom in on the shell edge and glints; they are the best cues. Compare with the next look at the same turtle.
- A thumbnail with several turtles: judge only the outlined one.
- Label each look on its own. A turtle can dive between frames, so different labels along one track are fine.

**Shallow and deep in clear water** (Nick, 2026-12-15). These two are told apart by what you can still see of
the turtle, not by metres:

- **Shallow:** obviously in clear water, and you can still see shell colours and/or a shadow separating the
  turtle from the seabed.
- **Near the beach** (beach or shoreline in or beside the thumbnail, or the survey is along the shore) two
  more rules make a turtle shallow:
  - the water is turbid and you can still see the turtle;
  - you know the water is less than 2–3 m deep, whatever the turtle looks like.
- **Deep:** in clear water, devoid of shell colours and with no shadow, and, near the beach, the water is not
  known to be under 2–3 m.

Surface still comes first: a turtle breaking the surface or within about a body length of it is `turtle_surface`
whatever the water looks like. Away from the beach, judge by the clear-water cues alone. Only press 0 (`reject`) when you
cannot tell what the thumbnail shows.

## Setup

```bash
cd ~/code/symsorter
scripts/symsorter encode <thumb folder> --model-type dinov3          # NPZ next to the thumbs
scripts/symsorter gui --embeddings-file <folder>/encoding_dinov3_000.npz --class-file <folder>/classes.yaml
```

`--model-type clip` needs open-clip-torch, which the SymSorter venv may lack. Save with Ctrl+S; labels go to
`classifications.json` beside the NPZ. Run `encode` from a scratch folder with `--doit-db ./.doit-db` so the
doit database does not land in a repo.

## Turning a sort into marks

- A table with thumbnail id, survey, image and pixel box lets each label go back to its frame. Keep pixel
  positions only; no geographic coordinates in the output.
- All three `turtle_*` classes count as one turtle label for marks and counts; keep depth as an attribute.
- The data contract in `marine_count` maps old sorted folder names to fixed classes (both old turtle folders to
  `turtle`, `benthic` to `rock`, `waves` to `glint`, `beach` to `beach_vegetation`; `ocean`, `boat`, `dolphin`
  to `other`). New names (`turtle_surface`, `turtle_shallow`, `turtle_deep`, `reject`, and `human`) need
  entries there before a new sort is imported.
- Only open surveys. Never mix thumbnails from sealed surveys into a sort.
