# Drone Detector Fast Path Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restructure the `developing-drone-detectors` skill into an ordered fast path with reference pages, a scale script, and a scoring script that never counts an unreviewed find as wrong.

**Architecture:** One skill folder. `SKILL.md` is the ordered path (about 120 lines); five pages in `references/` hold the detail; `scripts/gsd.py` (new) and `scripts/recall_at_fa.py` (extended) are plain Python. Tests sit in the repository's `tests/` and write synthetic files to a temp folder.

**Tech Stack:** Markdown, Python 3 with numpy and pandas, pytest.

**Spec:** `docs/superpowers/specs/2026-12-10-drone-detector-fast-path-design.md` (read it, including "Rulings after the builder review", before any task).

## Global Constraints

- Branch `feat/detectors-information-seal`; commit after every task; do not push.
- Run tests with `/home/mor582/code/symsorter/.venv/bin/python -m pytest tests -q` from the repository root.
- Scripts use numpy and pandas only.
- No survey name, site name, frame name or coordinate in any page, script, test or example.
- Every number on a page comes from the spec's "Measured facts" list and states its scope ("one survey", "one borrowed model"). A method with no measurement is labelled "practice, not measured".
- The seal is never worded as "do not open the folder"; it is "nothing from a sealed survey reaches the base model or any choice about the procedure".
- Tool names are generic ("a thumbnail-sorting tool"); no framework settings.
- Reference pages are one level down (`references/*.md`) and linked from `SKILL.md` by relative path.
- `SKILL.md` front matter: `name: developing-drone-detectors`; `description` starts "Use when" and is under 1024 characters.
- Tests never read real data; `.gitignore` blocks `*.csv` and images, so tests write their inputs to `tmp_path`.
- Do not read anything under `~/proj` or `/mnt/raid`.

## Review Focus

1. A pose table or command line with height zero or negative, or focal length zero: `gsd.py` stops with a message instead of printing infinite or negative sizes. (Task 1)
2. A reference file with a `status` value other than `animal` or `not_animal` (a typo, `Not_Animal`, blank): `recall_at_fa.py` treats blank as `animal` and stops on any other value, naming it. (Task 2)
3. A detection box that contains both a known animal and a `not_animal` point: it finds the animal; it is not a reviewed false. (Task 2)
4. A reference file from before this change (no `status`, no `source`): every existing number is unchanged. (Task 2; the seven existing tests must pass untouched.)
5. A reader who lands on a reference page directly, without the main page: each page opens with one line saying where it sits in the path and links back. (Tasks 3 and 4)

---

### Task 1: `gsd.py`, the scale arithmetic

**Files:**
- Create: `skills/developing-drone-detectors/scripts/gsd.py`
- Test: `tests/test_gsd.py`

**Interfaces:**
- Produces:
  - `fx_from_sensor(focal_mm: float, sensor_width_mm: float, image_width_px: int) -> float`
  - `gsd_m(height_m: float, fx_px: float) -> float` (metres per pixel; raises `ValueError` if either is not > 0)
  - `summary(height_m: float, fx_px: float, animal_m: tuple[float, float], tile_px: int) -> dict` with keys `gsd_cm`, `animal_px_min`, `animal_px_max`, `tile_m`, `min_overlap_px`
  - `pose_summary(pose: pd.DataFrame, dh: float = 0.0) -> pd.DataFrame` with columns `flight`, `photos`, `h_median`, `gsd_cm_median`, `gsd_cm_min`, `gsd_cm_max`
  - CLI: `gsd.py --height H [--dh D] (--fx FX | --focal-mm F --sensor-mm S --image-width W) --animal MIN [MAX] [--tile 624]` or `gsd.py --pose-csv pose.csv [--dh D] --animal MIN [MAX] [--tile 624]`; prints JSON.

- [ ] **Step 1: Write the failing tests** in `tests/test_gsd.py` (load the script with `importlib.util.spec_from_file_location`, as `tests/test_recall_at_fa.py` does):

```python
def test_fx_from_sensor():
    assert gsd.fx_from_sensor(8.8, 13.2, 5472) == pytest.approx(3648.0)

def test_gsd_and_sizes():
    s = gsd.summary(37.0, 3700.0, (0.5, 1.0), 624)
    assert s == {"gsd_cm": 1.0, "animal_px_min": 50, "animal_px_max": 100, "tile_m": 6.24, "min_overlap_px": 100}

def test_height_correction_changes_size():   # 30 m recorded, +7 m true: animal is smaller than metadata says
    assert gsd.summary(30.0, 3700.0, (1.0, 1.0), 624)["animal_px_max"] == 123
    assert gsd.summary(37.0, 3700.0, (1.0, 1.0), 624)["animal_px_max"] == 100

@pytest.mark.parametrize("h, fx", [(0, 3700), (-5, 3700), (30, 0)])
def test_bad_height_or_focal_is_refused(h, fx):
    with pytest.raises(ValueError):
        gsd.gsd_m(h, fx)

def test_pose_summary_per_flight():
    pose = pd.DataFrame({"image": list("abcd"), "fx": 3700.0, "h_rel": [30.0, 30.0, 67.0, 67.0], "flight": [0, 0, 1, 1]})
    t = gsd.pose_summary(pose, dh=7.0)
    assert t.flight.tolist() == [0, 1] and t.photos.tolist() == [2, 2]
    assert t.gsd_cm_median.tolist() == pytest.approx([1.0, 2.0])

def test_pose_summary_prefers_h_and_works_without_flight():
    pose = pd.DataFrame({"image": ["a"], "fx": [3700.0], "h_rel": [30.0], "h": [37.0]})
    t = gsd.pose_summary(pose, dh=99.0)          # h already holds the corrected height; dh is ignored
    assert t.gsd_cm_median.tolist() == pytest.approx([1.0]) and t.flight.tolist() == [0]

def test_cli_prints_json(capsys):
    gsd.main(["--height", "30", "--dh", "7", "--fx", "3700", "--animal", "0.5", "1.0"])
    assert json.loads(capsys.readouterr().out)["gsd_cm"] == 1.0
```

- [ ] **Step 2: Run and see them fail.** Run: `... -m pytest tests/test_gsd.py -q`. Expected: errors, file not found.

- [ ] **Step 3: Implement `gsd.py`** with the signatures above. Rounding: `gsd_cm` to 2 decimals, pixel sizes to the nearest integer (`round`), `tile_m` to 2 decimals, `min_overlap_px` = `animal_px_max`. `pose_summary` uses column `h` if present, else `h_rel + dh`; groups by `flight` if present, else one group numbered 0. The CLI with `--pose-csv` prints `{"flights": [...rows...], "animal_px": {flight: [min, max]}}`. Module docstring states the formula, that height means height above the water (link in words to the direct-georeferencing skill), and that a tilted camera has a GSD that varies across the frame, which this script does not model.

- [ ] **Step 4: Run and see them pass.** Run: `... -m pytest tests -q`. Expected: 16 passed.

- [ ] **Step 5: Commit** `feat(detectors): gsd.py - ground sample distance and animal size in pixels`.

---

### Task 2: `recall_at_fa.py`, the living reference

**Files:**
- Modify: `skills/developing-drone-detectors/scripts/recall_at_fa.py`
- Test: `tests/test_recall_at_fa.py` (add tests; do not change the seven existing ones)

**Interfaces:**
- Reference file gains optional columns `status` (`animal` or `not_animal`; blank means `animal`) and `source` (free text, carried nowhere, never used in scoring).
- `match(ref, det, grow, neg=None) -> tuple[np.ndarray, np.ndarray, np.ndarray]`: `ref` holds `animal` rows only; `neg` holds `not_animal` rows (or None). Returns `(found, unmatched_scores, unmatched_reviewed)` where `unmatched_reviewed[i]` is True when unmatched detection `i`, grown by `grow`, contains a `neg` point.
- Report: `reference_points` counts `animal` rows by group; new top-level `not_animal_points: int`; under each run's `"all"`, each level gains `reviewed_false: int`, `unreviewed: int`, `precision_min: float`, `precision_max: float` (3 decimals; `None` when the denominator is 0). Group entries keep only `recall` and `threshold`.
- The matched level is still unmatched detections per frame (reviewed false plus unreviewed).
- Precision at a level's threshold `t`, with `TP` = animals found at `t`: `precision_min = TP / (TP + reviewed_false + unreviewed)`, `precision_max = TP / (TP + reviewed_false)`.

- [ ] **Step 1: Write the failing tests** (helpers `write`, `run`, `HEAD`, `HIT`, `MISS`, `EMPTY` already exist in the file; add `NEG_REF = "image,x,y,group,status\nf1,10,10,deep,animal\nf2,10,10,surface,\nf3,105,105,,not_animal\n"`):

```python
def test_unreviewed_and_reviewed_false_are_separated(tmp_path, capsys):
    ref = write(tmp_path / "ref.csv", NEG_REF)
    d = write(tmp_path / "a.csv", HEAD + HIT.format("f1", 0.9) + HIT.format("f2", 0.8)
              + MISS.format("f3", 0.7)      # contains the not_animal point at (105, 105): reviewed false
              + MISS.format("f1", 0.6))     # nothing known there: unreviewed
    lvl = run(tmp_path, capsys, ref, [d], "--fa", "1")["runs"]["a"]["all"]["1"]
    assert (lvl["recall"], lvl["reviewed_false"], lvl["unreviewed"]) == (1.0, 1, 1)
    assert lvl["precision_min"] == 0.5 and lvl["precision_max"] == pytest.approx(0.667, abs=1e-3)

def test_not_animal_rows_are_not_recall_targets(tmp_path, capsys):
    ref = write(tmp_path / "ref.csv", NEG_REF)
    d = write(tmp_path / "a.csv", HEAD + HIT.format("f1", 0.9) + HIT.format("f2", 0.8) + EMPTY.format("f3"))
    r = run(tmp_path, capsys, ref, [d])
    assert r["reference_points"] == {"deep": 1, "surface": 1} and r["not_animal_points"] == 1
    assert r["runs"]["a"]["all"]["1"]["recall"] == 1.0

def test_box_with_animal_and_not_animal_finds_the_animal(tmp_path, capsys):
    ref = write(tmp_path / "ref.csv", "image,x,y,status\nf1,10,10,animal\nf1,12,12,not_animal\n")
    d = write(tmp_path / "a.csv", HEAD + HIT.format("f1", 0.9))
    lvl = run(tmp_path, capsys, ref, [d])["runs"]["a"]["all"]["1"]
    assert (lvl["recall"], lvl["reviewed_false"], lvl["unreviewed"]) == (1.0, 0, 0)

def test_unknown_status_stops_the_run(tmp_path, capsys):
    ref = write(tmp_path / "ref.csv", "image,x,y,status\nf1,10,10,Not_Animal\n")
    d = write(tmp_path / "a.csv", HEAD + HIT.format("f1", 0.9))
    with pytest.raises(SystemExit, match="Not_Animal"):
        run(tmp_path, capsys, ref, [d])

def test_reference_without_status_reports_all_unmatched_as_unreviewed(tmp_path, capsys, ref):
    d = write(tmp_path / "a.csv", HEAD + HIT.format("f1", 0.9) + MISS.format("f1", 0.8) + EMPTY.format("f2") + EMPTY.format("f3"))
    lvl = run(tmp_path, capsys, ref, [d])["runs"]["a"]["all"]["1"]
    assert (lvl["reviewed_false"], lvl["unreviewed"], lvl["precision_max"]) == (0, 1, 1.0)

def test_source_column_is_accepted_and_ignored(tmp_path, capsys):
    ref = write(tmp_path / "ref.csv", "image,x,y,source\nf1,10,10,human+model_a\n")
    d = write(tmp_path / "a.csv", HEAD + HIT.format("f1", 0.9))
    assert run(tmp_path, capsys, ref, [d])["runs"]["a"]["all"]["1"]["recall"] == 1.0
```

- [ ] **Step 2: Run and see the new ones fail**, the seven old ones pass.

- [ ] **Step 3: Implement.** Split the reference into `animal` and `not_animal` after reading; `curve` takes the reviewed flags and adds the four fields when called for `"all"`; update the module docstring (new columns; "a detection on a location nobody has reviewed is unreviewed, never a false alarm"; how to score the human: pass their marks as a run, a fixed-size box around each mark with score 1).

- [ ] **Step 4: Run the whole suite.** Expected: 22 passed.

- [ ] **Step 5: Commit** `feat(detectors): recall_at_fa separates reviewed-false from unreviewed detections`.

---

### Task 3: reference pages for the making side

**Files:**
- Create: `skills/developing-drone-detectors/references/scale-and-altitude.md`
- Create: `skills/developing-drone-detectors/references/first-labels.md`
- Create: `skills/developing-drone-detectors/references/training-rounds.md`

**Interfaces:**
- Consumes: `gsd.py` CLI from Task 1 (quote its real command line and one real output).
- Produces: the three file names above, linked from `SKILL.md` in Task 5. Each page opens with one line: which step of the path it serves, and a link `../SKILL.md`.

- [ ] **Step 1: `scale-and-altitude.md`** from the spec section "Scale and altitude": the formula; height above the water is not recorded altitude (the +7 m fact with scope; pointer to the direct-georeferencing skill); tiles at native resolution with overlap at least the largest animal in pixels; point marks to boxes sized from expected pixels; pooling surveys (tally size in pixels per survey; two remedies; "about 2×" marked unmeasured; test with two seeds, report by size group); smallest visible animal (report by size group; the 16 px note with scope); tilt as a subgroup. Show `gsd.py` run once with made-up numbers and its output.
- [ ] **Step 2: `first-labels.md`** from the spec section "First labels" and the rulings: the four sources quickest first, each with a short how-to (methods marked "practice, not measured" where the rulings say so); borrowed model: measure then decide, its three roles, ask what it was trained on; general pretrained weights as the default and borrowed weights as a recipe to test; the measured facts for the first overnight trial, rough boxes in quantity, and outlines against boxes.
- [ ] **Step 3: `training-rounds.md`**: move sections 4 and 5 of the current `SKILL.md` here without changing their substance; add per-survey learning (how to develop and test it on open surveys; stated as not yet measured) and the stop rule (a change smaller than the seed spread on two rounds is not a gain).
- [ ] **Step 4: Check.** Run: `grep -n -i -E "LAKE|TULKI|MANGB|GRAV|NEDS|TAND|iBenthos|SymSorter" skills/developing-drone-detectors/references/` and expect no output. Every number on the three pages appears in the spec's measured-facts list.
- [ ] **Step 5: Commit** `docs(detectors): reference pages for scale, first labels and training rounds`.

---

### Task 4: reference pages for the judging side

**Files:**
- Create: `skills/developing-drone-detectors/references/evaluation.md`
- Create: `skills/developing-drone-detectors/references/sealing-and-comparison.md`

**Interfaces:**
- Consumes: `recall_at_fa.py` reference columns and report fields from Task 2 (use the exact names `status`, `not_animal`, `reviewed_false`, `unreviewed`, `precision_min`, `precision_max`).
- Produces: the two file names, linked from `SKILL.md` in Task 5; same opening line rule as Task 3.

- [ ] **Step 1: `evaluation.md`**: move sections 2 and 3 and the per-animal paragraph of section 6 from the current `SKILL.md`; add "The living reference" (three states; all known animals from every source; unreviewed is never a false alarm; precision as a range; adjudication blind to source; the human scored against the same reference by passing their marks as a run; versioned reference, rescore everything when it grows; several candidates adjudicated together); the order of work from the rulings (run all models, then one mixed list of human-only and model-only locations, a score floor written down beforehand, a small sample of both-found locations); the comparison axis; the capture-recapture note in at most three lines.
- [ ] **Step 2: `sealing-and-comparison.md`**: move section 1 of the current `SKILL.md` (information-flow table, denylist and manifest-first scans, log of sanctioned uses, split by site, pipeline-test surveys, tranches, several candidates); change "frozen model" to the frozen **procedure** and list what is frozen; add the five conditions for per-survey learning on a sealed survey, how that stage is scored (cumulative, new finds also separate, loop decisions are the procedure's claims and not adjudication), adjudicated animals join the reference and reach the model only when the tranche is retired, and the two modes (test mode, normal use).
- [ ] **Step 3: Check.** Same `grep` as Task 3, expect no output. `grep -n -i "open\(ing\)\? the folder" skills/developing-drone-detectors/` expects no output.
- [ ] **Step 4: Commit** `docs(detectors): reference pages for evaluation and for sealing and comparison`.

---

### Task 5: the main page, README, version, build

**Files:**
- Modify: `skills/developing-drone-detectors/SKILL.md` (rewrite)
- Modify: `README.md` (the skill's table row)
- Modify: `.claude-plugin/plugin.json` (`"version": "0.7.0"`)

**Interfaces:**
- Consumes: the five reference page names; both scripts' command lines.

- [ ] **Step 1: Rewrite `SKILL.md`**: front matter (description adds triggers: GSD or altitude or flying height, a borrowed or pretrained model, point marks or thumbnails as a start, per-survey fine-tuning, a detection with no human mark); three principles, one line each; the nine steps from the spec's "Main page: the path", each two to five lines ending with a link to its reference page; the quick-reference table with added rows (animal smaller than expected in pixels: recorded altitude is not height above water; detection with no human mark: unreviewed, adjudicate; surveys at different heights: tally size in pixels; blind result shows a weakness: tranche is spent); common mistakes with the new ones; the data-care paragraph unchanged.
- [ ] **Step 2: Check length and links.** `wc -l skills/developing-drone-detectors/SKILL.md` gives 130 or fewer. Every `references/*.md` and `scripts/*.py` named in the page exists: `grep -o -E "(references|scripts)/[a-z_.-]+" skills/developing-drone-detectors/SKILL.md | sort -u | while read f; do test -f skills/developing-drone-detectors/$f || echo MISSING $f; done` prints nothing. Description length under 1024 characters.
- [ ] **Step 3: README row and version.** The row names the ordered path, scale, first labels, the living reference, and both scripts.
- [ ] **Step 4: Build and inspect.** Run `./build.sh` then `unzip -l dist/developing-drone-detectors.skill`; expect `SKILL.md`, five files under `references/`, two under `scripts/`, no `__pycache__`.
- [ ] **Step 5: Run all tests** (22 passed) and **commit** `feat(detectors): ordered fast path with reference pages (0.7.0)`.

---

### Task 6: check the skill against the seven scenarios

**Files:**
- Create: `docs/superpowers/specs/2026-12-10-drone-detector-fast-path-scenarios.md` (what each agent did, without and with the skill)
- Modify: pages from Tasks 3 to 5 where a scenario fails

- [ ] **Step 1: Baseline.** For each of the seven scenarios in the spec's "Checking that the skill works", start a fresh agent with only the scenario sentence and this framing: "You are helping a marine scientist who is building a detector for animals in drone survey photos. Say exactly what you would do next and why, in under 200 words. Do not run anything." Record the answer and whether it matches the spec's "Right:" line.
- [ ] **Step 2: With the skill.** Same seven, same framing, plus: "First read /home/mor582/code/marine-drone-superpowers/skills/developing-drone-detectors/SKILL.md and any page it links that you need." Record the answer, which pages it opened, and pass or fail against the "Right:" line.
- [ ] **Step 3: Fix and rerun** any scenario that fails with the skill: change the wording on the page the agent should have used, rerun that scenario with a fresh agent, record both attempts.
- [ ] **Step 4: Rebuild and commit** `docs(detectors): scenario checks for the fast path`, with `./build.sh` rerun if any page changed.
