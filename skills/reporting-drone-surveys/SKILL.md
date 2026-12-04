---
name: reporting-drone-surveys
description: Use when writing a report, summary page, field-trip summary, funder or agency report, or per-survey table of animal counts and densities (turtles, dugongs, sharks, rays, birds) from drone survey outputs — image coverage tables, grouped-animal tables, grouping or review summary.json files — or when deciding which surveys to re-fly, how to state survey area, zero counts or uncertainty, or what location detail can go in a shared document.
---

# Reporting drone surveys

A survey report says three things: **what ground was actually looked at, how many animals were found on it,
and how sure that number is.** Readers act on the headline number, so it must carry its range and its
settings with it. Locations stay out of anything shared.

Inputs this skill expects (any equivalent works):

- per-survey image coverage: planned area, images logged/found, nadir images, footprint area, glare/blur flags
- grouped animals (one row per animal) and the grouping `summary.json` (**grouping-drone-sightings**):
  `animals_total`, `line_overlap.max_possible_repeats`, settings
- review and detector figures: reviewer, screens, detector version, recall on a held-out set
  (**developing-drone-detectors**)

## The report: these parts, in this order

Every report, short or long, has all eight. A one-page summary just makes each part one or two lines.

1. **Headline count as a range.** Per survey and for the trip: `total − max_possible_repeats` to `total`
   (from the grouping summary). Sum the low ends and the high ends separately for the trip; a trip
   density uses only surveys with a reliable result, and names the ones left out. Call it a
   *minimum count of animals visible in the imagery*, not a population.
2. **Area looked at.** Planned ha, imaged ha (union of near-nadir footprints), usable ha (imaged minus frames
   flagged for glare, blur or sea state), and images logged / found / nadir. Density divides by **usable**
   area if you have it, else imaged area; say which. Never the planned area. If usable area is estimated
   (e.g. imaged × (1 − glare-flagged fraction of frames)), give the formula and call it an estimate.
3. **Conditions.** Wind and visible bottom per survey, with what each can and can't tell (next section).
   Use them to judge zeros and deep/surface splits; never to scale counts.
4. **Per-survey table.** Survey, date, range, area used, density range, flag. A survey with no animals
   shows **0**, never a blank or NaN, and its flag says whether the zero is reliable (good coverage, low
   glare) or not (poor coverage, heavy glare: "not surveyed adequately", density not reported).
5. **Detection and review.** Detector and version, score threshold, recall on which held-out set, who
   reviewed and how much. A recall-corrected figure, if given at all, goes here, labelled, never in the
   headline.
6. **Settings, verbatim.** Copy every setting from the summary files: gate, max_gap, score threshold,
   height correction, overlap radius. A count without its settings can't be compared with next year's.
7. **Flags and re-fly list, with the rule.** State the rule before the list, e.g. "re-fly if usable area <
   60 % of planned or glare-flagged > 25 %". Use the project's rule if it has one; if you set one, say so.
8. **What the numbers can't say.** No availability (diving) or perception correction, so not an abundance
   estimate. Do **not** put a Poisson or other sampling interval on a minimum count: the uncertainty that
   matters is the repeat range, missed area and detection, which a count interval doesn't describe.

## Survey conditions: wind and visible bottom

Both come from data every survey already has. `scripts/survey_conditions.py` computes them:

```bash
python scripts/survey_conditions.py wind   META.csv -o cond/           # metadata only, seconds
python scripts/survey_conditions.py bottom META.csv IMAGES/ -o cond/   # overlapping photo pairs, minutes
python scripts/survey_conditions.py selftest
```

| Measure | What it is | What it is not |
|---|---|---|
| **Tilt wind** (`wind.json`) | Wind speed and direction at **flight height**, from how far the airframe leans against its ground velocity (fitted per battery). Lines flown in opposite directions should agree. | Not surface wind (expect it ~25 % lower at 10 m), and not sea state: swell, fetch and recent wind roughen the sea too. Report as "wind at N m from airframe tilt". |
| **Visible bottom** (`bottom.json`) | Share of each photo where the same seabed texture matches between two overlapping looks. `share_ge_0_5` = share of photo pairs where at least half the frame sees the bottom. | Not water clarity on its own: it falls with **depth** and on **featureless sand**, too. Comparable for the same area across days; **between different areas it mixes clarity, depth and bottom type** unless you have bathymetry (LiDAR) to separate them. Not a depth in metres. |

How to use them:

- Report both in a conditions table beside density, with `share_ge_0_5` (not only the median): a good median
  with a low share means much of the survey couldn't be seen into. Optionally "area seen to the bottom" =
  usable ha × `share_ge_0_5`.
- A zero is only reliable if the bottom was visible over most of the area and the wind was light; say which.
  A low visible-bottom share also makes a low *deep*-animal count uninformative, even with low glare.
- With a handful of surveys, don't claim conditions explain density differences; say whether they could.
- If the report sets condition limits for re-flying (e.g. wind > 8 m/s, `share_ge_0_5` < 0.3), state them as
  the project's rule or as your judgement, as for the other limits.

## Locations: shared copy vs internal copy

Animal positions can be sensitive (nesting beaches, threatened species, sealed or embargoed surveys). Make
two outputs:

- **Shared** (funder, agency, team drive, email, web): counts, areas, densities, survey IDs and dates.
  No coordinates, no coordinate ranges or bounding boxes, no mean survey positions, no maps with animal
  points, no image file names that encode position. If a map is wanted, ask first and show survey blocks
  only.
- **Internal** (access-controlled): the GeoPackage of footprints and animals, and the full tables.

Even a data-quality remark ("all positions fall in 200,000–200,900 E") is a location. Describe the problem
without the numbers.

## Pitfalls seen in real reporting pipelines

| Pitfall | Effect | Do instead |
|---|---|---|
| "Coverage" = images found / images logged | 100 % coverage on a survey with half the frames oblique | report footprint and usable area |
| Density over planned area | density too low where coverage was poor | usable (or imaged) area |
| Joining counts onto surveys leaves NaN for zero-animal surveys | zero surveys drop out of means and totals | fill 0, add the reliability flag |
| One exact count | reader treats it as exact; repeats between lines hidden | range from `max_possible_repeats` |
| Averaging clusters within a time window into one point | counts windows, not animals (one pipeline: 710 vs 1,234) | count groups from the grouping step |
| Rounding before scaling (`round(per_ha, 3) * 100`) | lost precision in per-km² | scale, then round once for display |
| Filters like `Longitude > 0` | silently drops data in another hemisphere | filter on survey ID or a flag |
| Writing GeoJSON with a `.gpkg` name | GIS tools fail or mislead | write the format the name says |
| Template fields (same reviewer stats on every survey) | false confidence in review effort | report per survey, or say they're not recorded |

## Before you send it

- [ ] Headline is a range, trip range = sum of lows to sum of highs
- [ ] Area used for density is named, and isn't the planned area
- [ ] Zero surveys show 0 and a reliability flag; unreliable zeros have no density
- [ ] Conditions table: tilt wind labelled with its height; visible bottom with `share_ge_0_5`; not compared across areas as clarity
- [ ] All settings copied from the summary files
- [ ] Re-fly rule stated before the list
- [ ] No sampling interval on the count; limits section present
- [ ] Shared copy has no coordinates, ranges of coordinates, mean positions or animal maps
