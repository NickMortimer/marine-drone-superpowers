"""Tests for skills/developing-drone-detectors/scripts/recall_at_fa.py (synthetic data only)."""
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "skills/developing-drone-detectors/scripts/recall_at_fa.py"
spec = importlib.util.spec_from_file_location("recall_at_fa", SCRIPT)
raf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(raf)

HEAD = "image,x1,y1,x2,y2,score\n"
HIT = "{},5,5,15,15,{}\n"       # box that contains the point (10, 10)
MISS = "{},100,100,110,110,{}\n"  # box that contains nothing
EMPTY = "{},,,,,\n"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def run(tmp_path, capsys, ref, dets, *extra):
    out = tmp_path / "report.json"
    raf.main([str(ref), *map(str, dets), "-o", str(out), *extra])
    capsys.readouterr()
    return json.loads(out.read_text())


@pytest.fixture
def ref(tmp_path):
    return write(tmp_path / "ref.csv", "image,x,y,group\nf1,10,10,deep\nf2,10,10,surface\nf3,10,10,deep\n")


def test_recall_at_matched_false_alarms(tmp_path, capsys, ref):
    d = write(tmp_path / "a.csv", HEAD + HIT.format("f1", 0.9) + MISS.format("f1", 0.8)
              + HIT.format("f2", 0.7) + MISS.format("f2", 0.6) + HIT.format("f3", 0.5))
    r = run(tmp_path, capsys, ref, [d], "--fa", "0", "0.4", "1")
    a = r["runs"]["a"]
    assert r["frames_compared"] == 3
    assert a["all"]["0"]["recall"] == pytest.approx(0.333, abs=1e-3)   # only the 0.9 hit before any false alarm
    assert a["all"]["0.4"]["recall"] == pytest.approx(0.667, abs=1e-3)   # one false alarm in 3 frames allowed
    assert a["all"]["1"]["recall"] == 1.0
    assert a["deep"]["1"]["recall"] == 1.0 and a["surface"]["0"]["recall"] == 0.0


def test_only_common_frames_are_scored(tmp_path, capsys, ref):
    a = write(tmp_path / "a.csv", HEAD + HIT.format("f1", 0.9) + HIT.format("f2", 0.9) + HIT.format("f3", 0.9))
    b = write(tmp_path / "b.csv", HEAD + HIT.format("f1", 0.9) + EMPTY.format("f2"))  # never reached f3
    r = run(tmp_path, capsys, ref, [a, b])
    assert r["frames_compared"] == 2
    assert r["reference_points_outside_compared_frames"] == 1
    assert r["runs"]["a"]["all"]["1"]["recall"] == 1.0
    assert r["runs"]["b"]["all"]["1"]["recall"] == 0.5


def test_runs_with_the_same_file_name_stay_separate(tmp_path, capsys, ref):
    a = write(tmp_path / "runA/dets.csv", HEAD + HIT.format("f1", 0.9) + EMPTY.format("f2") + EMPTY.format("f3"))
    b = write(tmp_path / "runB/dets.csv", HEAD + HIT.format("f1", 0.9) + HIT.format("f2", 0.9) + HIT.format("f3", 0.9))
    r = run(tmp_path, capsys, ref, [a, b])
    assert set(r["runs"]) == {"runA/dets", "runB/dets"}
    assert r["runs"]["runB/dets"]["all"]["1"]["recall"] == 1.0


def test_identical_run_names_are_refused(tmp_path, capsys, ref):
    a = write(tmp_path / "x/run/dets.csv", HEAD + EMPTY.format("f1"))
    b = write(tmp_path / "y/run/dets.csv", HEAD + EMPTY.format("f1"))
    with pytest.raises(SystemExit, match="same name"):
        run(tmp_path, capsys, ref, [a, b])


def test_blank_group_is_reported_as_ungrouped(tmp_path, capsys):
    ref = write(tmp_path / "ref.csv", "image,x,y,group\nf1,10,10,deep\nf2,10,10,\n")
    d = write(tmp_path / "a.csv", HEAD + HIT.format("f1", 0.9) + HIT.format("f2", 0.9))
    r = run(tmp_path, capsys, ref, [d])
    assert r["reference_points"] == {"deep": 1, "ungrouped": 1}
    assert r["runs"]["a"]["ungrouped"]["1"]["recall"] == 1.0


def test_image_names_that_never_match_stop_the_run(tmp_path, capsys, ref):
    d = write(tmp_path / "a.csv", HEAD + HIT.format("f1.JPG", 0.9) + EMPTY.format("f2.JPG"))
    with pytest.raises(SystemExit, match="image name"):
        run(tmp_path, capsys, ref, [d])


def test_seeds_of_one_recipe_are_summarised(tmp_path, capsys, ref):
    s1 = write(tmp_path / "poly_s1.csv", HEAD + HIT.format("f1", 0.9) + HIT.format("f2", 0.9) + HIT.format("f3", 0.9))
    s2 = write(tmp_path / "poly_s2.csv", HEAD + HIT.format("f1", 0.9) + EMPTY.format("f2") + EMPTY.format("f3"))
    box = write(tmp_path / "box.csv", HEAD + HIT.format("f1", 0.9) + HIT.format("f2", 0.9) + EMPTY.format("f3"))
    r = run(tmp_path, capsys, ref, [s1, s2, box])
    poly = r["recipes"]["poly"]
    assert poly["runs"] == ["poly_s1", "poly_s2"]
    assert poly["all"]["1"] == {"mean": pytest.approx(0.667, abs=2e-3), "min": 0.333, "max": 1.0}
    assert r["recipes"]["box"]["runs"] == ["box"]
