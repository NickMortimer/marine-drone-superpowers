# Marine drone superpowers

Skills for working with marine drone survey imagery. Claude loads a skill automatically when a question
matches it. Every skill also works without Claude: each `SKILL.md` reads as a how-to guide, and the scripts are
plain Python.

| Skill | What it does |
|---|---|
| [direct-georeferencing](skills/direct-georeferencing/SKILL.md) | Turns pixel positions of detections in drone photos (any drone) into ground coordinates from camera pose alone. Covers reading pose from EXIF/XMP or logs, checking conventions, fixing projection height, and counting unique animals. |
| [grouping-drone-sightings](skills/grouping-drone-sightings/SKILL.md) | Groups sightings of the same animal across overlapping photos into a count of unique animals: height-drift check, photo-to-photo linking within flight lines, same-photo rule, and a range for repeats between neighbouring lines. |
| [developing-drone-detectors](skills/developing-drone-detectors/SKILL.md) | Training and evaluating detectors for drone survey photos: keeping sealed-survey information out of the model, spending the sealed set one tranche at a time, splitting by site, recall at matched false alarms per group on the same frames, seeds, incomplete human marks, measuring the training set against the target before changing the model. `recall_at_fa.py` compares runs. |
| [reporting-drone-surveys](skills/reporting-drone-surveys/SKILL.md) | Writing survey reports and summary pages from coverage, grouping and review outputs: counts as a range, density over usable area, reliable vs unreliable zeros, settings, a stated re-fly rule, limits, and a shared copy with no locations. `survey_conditions.py` gives wind from airframe tilt and visible-bottom fraction from overlapping photos. |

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
