---
name: grouping-drone-sightings
description: Use when counting unique animals (turtles, dugongs, sharks, rays, birds, seals) or objects from detections or hand marks in overlapping drone survey photos, when the same animal is seen in several photos and must be counted once, when deduplicating or tracking sightings across frames, choosing a clustering distance (MeanShift, DBSCAN, agglomerative) for georeferenced detections, when counts change a lot with the clustering threshold, when one animal's positions spread several metres along the flight direction, or when photos from neighbouring flight lines overlap.
---

# Grouping sightings into unique animals

A survey drone photographs each animal several times (forward overlap), and sometimes again from the next
flight line. Each sighting in one photo is a **look**. The count you report is the number of **animals**, so
looks have to be grouped. Do it in this order: **fix the height, then link looks photo to photo within each
flight line, then deal with neighbouring lines explicitly.** Position clustering with a threshold picked from a
count-vs-threshold plateau looks reasonable and is wrong in a specific way, explained below.

Input: georeferenced looks (image, time, easting, northing, camera position). The **direct-georeferencing**
skill produces them (`georef.py project` writes every column needed here).

```bash
python scripts/group_sightings.py positions.csv --photos photos.csv -o grouped/   # defaults: --gate 4 --max-gap 1
python scripts/group_sightings.py --selftest                                     # built-in checks
```

`photos.csv` lists **every photo of the survey**, with or without detections: `image`, `time`, `cam_easting`,
`cam_northing` (or `lat`, `lon`, as in georef.py's `pose.csv`; the CRS then comes from `positions.csv`). It makes
`max_gap` count photos with no detection too. Without it the photos are taken from the looks alone, `max_gap` then
counts only photos that have looks (a miss over empty photos looks shorter than it is), and a warning is printed.

It writes `looks.csv` (look → animal), `animals.csv`, and `summary.json`: counts per line, the height check,
the between-line range, and every setting.

## Step 1: a spread along the flight direction is a height error, not noise

If one animal's looks spread several metres, check the direction first. Positions that **move forward with the
drone** (the later the photo, the further along track) mean the projection height is wrong: with height too low
by a fraction f, every look moves f × the drone's travel. 8% low at 14 m photo spacing gives ~1 m per photo and
~5 m across one animal's five looks. Neighbouring animals are often closer than that.

`summary.json → height_check.median_forward_drift` measures it (slope of look position against camera position,
per animal with ≥ 3 looks). Above ~3%: fix the height properly (direct-georeferencing Step 4), re-run
georeferencing and group again. If you can't re-run georeferencing, `--height-scale <height_scale_suggested>`
rescales each look's offset from the camera (exact for a flat surface); run once more and confirm the drift is
near zero. **Do not widen the clustering distance to
absorb the spread**: a wider distance swallows the drift and also merges real neighbours, and the error then
varies with flying height and speed from survey to survey.

## Step 2: link within a flight line, photo to photo

Within one straight line the photos are a time sequence. Link each photo's looks to the live tracks from the
previous photos with a one-to-one assignment on ground distance (Hungarian), accepting a pair only within the
**gate**. A track survives `max_gap` photos without a look (counted over all photos in `photos.csv`) (dives, glare, missed detections). Each track is one
animal.

Why this beats clustering all looks at once: linking compares positions **one photo apart**, where drift and
movement are small, so the gate can stay small (3–5 m) and close neighbours stay separate. Global clustering
compares looks from the whole pass, so its distance has to cover the full spread and merges neighbours.

**Two looks in one photo are always two animals**, however close. Linking enforces this by construction
(assignment is one-to-one). If you use clustering anyway, add this as a cannot-link constraint and count a
cluster holding k looks from one photo as at least k animals.

Settings: gate ≈ 2–3 × (position noise + per-photo drift after Step 1), usually 3–5 m; `max_gap` 1–2. Run
gates 3–6 m: the count should barely change (a big jump at small gates is fragmentation). Run `max_gap` 1 and 2:
if 2 gives fewer animals and the extra ones at 1 are short tracks (1–2 looks) along the same line, they are
missed detections, so use 2. Report both settings and the sensitivity. Check them on a sample: view the looks of 10–20 animals (crops, or looks plotted on the photo footprints).
Two animals swimming under ~1 m apart can swap identities along their tracks; the count is still right.

## Step 3: neighbouring flight lines — decide, don't let the clustering decide

The next line passes the side-overlap strip minutes later. Animals move in that time (a turtle easily 5–20 m),
so a position match across lines is weak evidence: merging can join two different animals, and not merging
counts some animals twice. The script counts each line separately and reports
`line_overlap.max_possible_repeats` (animals with an animal from another line within `--overlap-radius`, default
15 m). Report the count as a range: **total − max_possible_repeats to total**, or state the rule you used. Never
fold this silently into one clustering run.

## Step 4: report

- the count per line and the total, with the between-line range
- gate, max_gap, score threshold, height correction applied, overlap radius
- looks per animal (median ~ forward overlap; many single-look animals suggest the gate is too small, the height
  is off, or false positives)
- the height check before and after correction

## Quick reference

| Symptom | Cause | Fix |
|---|---|---|
| One animal's looks spread metres along track | projection height wrong | Step 1, then re-run |
| Count falls steeply as distance grows, then flattens | distance absorbing drift | fix height; link with a small gate |
| Clusters with 2× the usual looks | two animals merged, or merged across lines | link within lines; check the cannot-link rule |
| Many single-look animals | gate too small, height off, or false positives | check drift; view them |
| Two detections in one photo in one group | clustering without the same-photo rule | link instead (one-to-one) |

## Common mistakes

- **Averaging all clusters in a time window into one point.** Counts time windows, not animals; one past
  pipeline reported 710 turtles where its clusters held 1,234.
- **Picking the threshold where the count plateaus.** The plateau is where the distance has swallowed the drift;
  neighbours are already merging. It moves with flying height and speed.
- **Clustering all lines together** and calling the cross-line merges deduplication.
- **Treating the count as exact.** State the between-line range and the settings.

## Care with locations

Animal positions can be sensitive. Keep coordinates in output files with the right access; report counts,
distances and settings, not positions.
