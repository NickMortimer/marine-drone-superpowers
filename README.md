# Marine drone superpowers

Skills for working with marine drone survey imagery. Claude loads a skill automatically when a question
matches it. Every skill also works without Claude: each `SKILL.md` reads as a how-to guide, and the scripts are
plain Python.

| Skill | What it does |
|---|---|
| [direct-georeferencing](skills/direct-georeferencing/SKILL.md) | Turns pixel positions of detections in drone photos (any drone) into ground coordinates from camera pose alone. Covers reading pose from EXIF/XMP or logs, checking conventions, fixing projection height, and counting unique animals. |
| [grouping-drone-sightings](skills/grouping-drone-sightings/SKILL.md) | Groups sightings of the same animal across overlapping photos into a count of unique animals: height-drift check, photo-to-photo linking within flight lines, same-photo rule, and a range for repeats between neighbouring lines. |
| [developing-drone-detectors](skills/developing-drone-detectors/SKILL.md) | The quickest route to an accurate detector for drone survey photos, as an ordered path: scale first (GSD and animal size in pixels from true height), first labels from anything that finds the animal (a borrowed model, point marks, thumbnails), training rounds that add what is missing, scoring that never counts an unreviewed find as wrong, and a comparison with human counts that stays blind (sealed surveys, frozen procedure, tranches). `gsd.py` does the scale arithmetic; `recall_at_fa.py` compares runs. |
| [reporting-drone-surveys](skills/reporting-drone-surveys/SKILL.md) | Writing survey reports and summary pages from coverage, grouping and review outputs: counts as a range, density over usable area, reliable vs unreliable zeros, settings, a stated re-fly rule, limits, and a shared copy with no locations. `survey_conditions.py` gives wind from airframe tilt and visible-bottom fraction from overlapping photos. |
| [briefing-sealed-survey-tasks](skills/briefing-sealed-survey-tasks/SKILL.md) | Writing the task brief that hands work to another agent in a data root with sealed (blind, held-out) surveys: seven parts in order (task, why, paths with sealed sites and contaminated material, fixed rules, gated steps, report, stop), a denylist loader tested first, and a worked example for a first candidate run with a borrowed detector. |

## Install

**Claude Code** (all skills, kept up to date):

```
/plugin marketplace add NickMortimer/marine-drone-superpowers
/plugin install marine-drone-superpowers@marine-drone-superpowers
```

Or copy one skill by hand: `cp -r skills/direct-georeferencing ~/.claude/skills/`

**Claude app / claude.ai:** run `./build.sh`, then upload `dist/<skill>.skill` in Settings → Capabilities
(skills must be enabled for your account or organisation).

**No Claude:** `pip install numpy pandas scipy pyproj pillow opencv-python`, then run the scripts in `skills/*/scripts/`.

## Adding a skill

1. Create `skills/<name>/SKILL.md` with `name` and `description` front matter. The description decides when
   Claude uses the skill, so say what it does and when to reach for it.
2. Put helper code in `skills/<name>/scripts/`.
3. Test it on real data, add a row to the table above, and bump `version` in `.claude-plugin/plugin.json`.

## Data care

Don't commit survey photos, detections or positions. Animal locations can be sensitive (nesting sites,
threatened species, embargoed surveys); examples in skills use distances and errors, not coordinates.
