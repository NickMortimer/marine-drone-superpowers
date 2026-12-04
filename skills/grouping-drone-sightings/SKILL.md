---
name: grouping-drone-sightings
description: Use when counting unique animals (turtles, dugongs, sharks, rays, birds, seals) or objects from detections or hand marks in overlapping drone survey photos, when the same animal is seen in several photos and must be counted once, when deduplicating or tracking sightings across frames, choosing a clustering distance (MeanShift, DBSCAN, agglomerative) for georeferenced detections, when counts change a lot with the clustering threshold, when one animal's positions spread several metres along the flight direction, when an animal is missed or only marked in some of the photos it appears in, when detections carry several species or class labels and the label of one animal changes between photos, or when photos from neighbouring flight lines overlap.
---

# Grouping sightings into unique animals

A survey drone photographs each animal several times (forward overlap), and sometimes again from the next
flight line. Each sighting in one photo is a **look**. The count you report is the number of **animals**, so
looks have to be grouped. Do it in this order: **fix the height, then link looks photo to photo within each
flight line, then deal with neighbouring lines explicitly.** Position clustering with a threshold picked from a
count-vs-threshold plateau looks reasonable and is wrong in a specific way, explained below.

Input: georeferenced looks (image, time, easting, northing, camera position, optionally score and class). The
**direct-georeferencing** skill produces them (`georef.py project` writes every column needed here and carries
a `class` column through).

```bash
python scripts/group_sightings.py positions.csv -o grouped/   # defaults: --gate 4, in-view rule, --height-scale auto
```

It writes `looks.csv` (look → animal), `animals.csv`, and `summary.json`: counts per line and per class, the
height check, the between-line range, and every setting.

## Step 1: a spread along the flight direction is a height error, not noise

If one animal's looks spread several metres, check the direction first. Positions that **move forward with the
drone** (the later the photo, the further along track) mean the projection height is wrong: with height too low
by a fraction f, every look moves f × the drone's travel. 8% low at 14 m photo spacing gives ~1 m per photo and
~5 m across one animal's five looks. Neighbouring animals are often closer than that.

`summary.json → height_check.median_forward_drift` measures it (slope of look position against camera position,
per animal with ≥ 3 looks). Above ~3%: fix the height properly (direct-georeferencing Step 4), re-run
georeferencing and group again.

If you can't re-run georeferencing, the script corrects it for you: `--height-scale auto` (the default) groups
once, measures the drift on its own tracks, rescales each look's offset from the camera (exact for a flat
surface), and groups again until the drift is within 3%. `height_scale_applied` and
`height_check_before_auto_scale` record what it did; `--height-scale 1` turns it off, a number forces a scale.
The positions written to `looks.csv` and `animals.csv` are the rescaled ones.
It needs no labels, only tracks with ≥ 3 looks. A scale far from 1 (beyond ~1.15) is a georeferencing problem
to fix at the source, not a number to accept. **Do not widen the clustering distance to absorb the spread**: a
wider distance swallows the drift and also merges real neighbours, and the error then varies with flying height
and speed from survey to survey.

## Step 2: link within a flight line, photo to photo

Within one straight line the photos are a time sequence. Link each photo's looks to the open tracks from the
previous photos with a one-to-one assignment on ground distance (Hungarian), accepting a pair only within the
**gate**. Each track is one animal.

Why this beats clustering all looks at once: linking compares positions **one photo apart**, where drift and
movement are small, so the gate can stay small (3–5 m) and close neighbours stay separate. Global clustering
compares looks from the whole pass, so its distance has to cover the full spread and merges neighbours.

**Two looks in one photo are always two animals**, however close. Linking enforces this by construction
(assignment is one-to-one). If you use clustering anyway, add this as a cannot-link constraint and count a
cluster holding k looks from one photo as at least k animals.

### How long a track stays open: the in-view rule

An animal is often not seen in a photo that covers it: it dives, glare hides it, the detector misses it, or a
reviewer marks it in every few photos only. A fixed "survives N photos" rule breaks one animal into several
whenever the miss runs longer than N, and N depends on overlap, so it does not transfer between surveys.

The script instead keeps a track open **while its last position is still inside the ground the current photo
covers**, and closes it for good once the drone has flown past. A photo that covers the spot without a look is
a miss, however many there are; a photo that no longer covers it ends the track. The coverage (half-length
along track, half-width across) is measured from the looks themselves: the largest offsets of any look from
its camera, in the direction of travel. A position within one gate of that edge still counts as covered,
because positions are least certain at the photo edge. `summary.json → settings` reports `track_survival: "in view"` and the
two extents; check them against the footprint you expect (height × sensor size ÷ focal length). `--view L W`
sets them by hand. With fewer than 30 looks, or no camera positions, the script falls back to `--max-gap 1`
and says so. `--max-gap N` asks for the fixed rule (N counts photos that hold looks, not all photos).

Use a low percentile of the offsets and the coverage comes out too small (looks are rare at the very edge);
tracks then close early. The maximum is the right statistic because a look is always inside its photo.

The in-view rule needs a correct height. With positions that drift forward, a track kept open longer drifts
out of the gate; that is why the height correction in Step 1 comes first and is on by default.

Settings: gate ≈ 2–3 × (position noise + per-photo drift after Step 1), usually 3–5 m. Run gates 3–6 m: the
count should barely change (a big jump at small gates is fragmentation; a steady fall at large gates is
neighbours merging). Report the gate and the sensitivity. Check on a sample: view the looks of 10–20 animals
(crops, or looks plotted on the photo footprints). Two animals swimming under ~1 m apart can swap identities
along their tracks; the count is still right.

## Step 3: several classes — class breaks ties, it is not a wall

When looks carry a species or category label (`class` column), it is tempting to group each class separately.
With detector labels this over-counts: a detector relabels the same animal from photo to photo (a turtle in
one photo, a ray in the next), and every relabel starts a new animal. Ignoring class entirely is safe for the
count but throws away the one case where class helps: two animals of different species close together.

The script uses class as a **tie-breaker** (`--classes prefer`, the default): a track of another class counts
as `--class-penalty` metres (default 1) further away, and the gate still applies to the true distance. So a
relabelled animal keeps its track when nothing of its own class is nearer, and two species side by side each
keep their own. Each animal's class is the label carrying the most score across its looks (the most looks,
without scores). `looks.csv` flags `cross_class` links, `animals.csv` has `class` and `classes_seen`, and the
summary gives counts `by_class` and `animals_with_mixed_class_looks`. Review the mixed animals: they are where
the detector is unsure of the species, which matters for a per-species count even when the total is right.

`--classes strict` (never link across classes) is right only when labels are reliable, e.g. assigned by a
reviewer. `--classes ignore` drops the column.

## Step 4: neighbouring flight lines — decide, don't let the clustering decide

The next line passes the side-overlap strip minutes later. Animals move in that time (a turtle easily 5–20 m),
so a position match across lines is weak evidence: merging can join two different animals, and not merging
counts some animals twice. The script counts each line separately and reports
`line_overlap.max_possible_repeats` (animals with an animal from another line within `--overlap-radius`, default
15 m). Report the count as a range: **total − max_possible_repeats to total**, or state the rule you used. Never
fold this silently into one clustering run. The in-view rule does not link across lines: a track ends with its
line.

## Step 5: report

- the count per line, per class and the total, with the between-line range
- gate, track-survival rule and view extents, class rule, score threshold, height scale applied, overlap radius
- looks per animal (median ~ forward overlap; many single-look animals suggest the gate is too small, the height
  is off, or false positives)
- the height check before and after correction
- animals with mixed class looks

## Quick reference

| Symptom | Cause | Fix |
|---|---|---|
| One animal's looks spread metres along track | projection height wrong | Step 1, then re-run |
| Count falls steeply as distance grows, then flattens | distance absorbing drift | fix height; link with a small gate |
| Clusters with 2× the usual looks | two animals merged, or merged across lines | link within lines; check the cannot-link rule |
| Many single-look animals | gate too small, height off, or false positives | check drift; view them |
| Two detections in one photo in one group | clustering without the same-photo rule | link instead (one-to-one) |
| One animal split wherever it was missed for a few photos | fixed max-gap shorter than the miss | in-view rule (default) |
| Count much higher per class than with classes ignored | detector relabels animals between photos | `--classes prefer`; review mixed-class animals |
| View extents much smaller than the footprint | too few looks, or looks only near the centre | `--view L W` |

## Common mistakes

- **Averaging all clusters in a time window into one point.** Counts time windows, not animals; one past
  pipeline reported 710 turtles where its clusters held 1,234.
- **Picking the threshold where the count plateaus.** The plateau is where the distance has swallowed the drift;
  neighbours are already merging. It moves with flying height and speed.
- **Clustering all lines together** and calling the cross-line merges deduplication.
- **Treating the count as exact.** State the between-line range and the settings.
- **Counting missed photos with a fixed number.** The right number is "as many as still cover the animal",
  which changes with overlap; and counting only photos that hold looks is not counting photos.
- **Grouping each detector class separately.** Class flips become extra animals.
- **Scaling a matching distance with the photo footprint.** A gate of a tenth of the footprint is tens of
  metres at survey heights and links neighbours. The gate is set by position error, in metres.

## How the defaults were tested

Against reviewer-linked same-animal sets from multirotor surveys over shallow water (about 90 m height),
scoring every pair of looks as same-animal or not, and the animal count:

- **25 surveys held out from tuning** (hand-marked looks, 1,931 animals, 4,984 same-animal pairs,
  georeferenced with barometric height): the fixed `max_gap 1` rule gave pairwise F1 0.87 and counted 27% too
  many animals; the defaults here give F1 0.97 and 3.9% too many. False links fell from 106 to 77 pairs, missed
  links from 1,031 to 242. Better on both measures across surveys (bootstrap 95% intervals exclude zero).
- **One held-out survey with detector looks** (688 pairs): F1 0.97 → 0.99 and count error +3.9% → +1.1% with
  barometric height; no change (0.98, within 3 pairs) when the height and lens were already corrected in
  georeferencing.
- **One development survey with ~94% forward overlap**, where reviewers marked each animal every 2–8 photos:
  hand marks F1 0.49 → 0.98 and count error +116% → 0%; detector looks F1 0.93 → 0.99, +19% → -0.4%.
- **Height:** with lens distortion already handled, the automatic scale matched a height offset fitted
  independently in georeferencing to within 0.5% of the height. Without lens correction the scale also absorbs
  part of the distortion; it ranged 1.05–1.12 across surveys with at least 100 looks.
- **Classes:** 8% of detector looks had a different class from the reviewer's, and 6% of animals carried more
  than one class. Strict per-class grouping cost 0.01–0.04 F1 and added 6–11 points of over-count; the
  tie-breaker matched class-blind linking within a few pairs. Class earns its place in the per-class report
  and the mixed-class flag more than in the linking.
- **Coverage:** measuring it as the 98th percentile of offsets came out about 10% short and closed tracks
  early; using the maximum scored the same as the true footprint size.

Limits: one camera type and one region, near-nadir, animals at or near the surface. Dense herds were rare.
Re-check the gate and the view extents on a sample for a new platform.

The in-view rule, the class tie-breaker and the test harness were contributed from the Marine Megafauna Mapper
project (James Cook University), adapting the footprint-overlap and joint one-to-one matching ideas of its
auto-resight method to this skill's photo-to-photo linking.

## Care with locations

Animal positions can be sensitive. Keep coordinates in output files with the right access; report counts,
distances and settings, not positions.
