"""Tests for skills/developing-drone-detectors/scripts/gsd.py (synthetic numbers only)."""
import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

SCRIPT = Path(__file__).parents[1] / "skills/developing-drone-detectors/scripts/gsd.py"
spec = importlib.util.spec_from_file_location("gsd", SCRIPT)
gsd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gsd)


def test_fx_from_sensor():
    assert gsd.fx_from_sensor(8.8, 13.2, 5472) == pytest.approx(3648.0)


def test_gsd_and_sizes():
    s = gsd.summary(37.0, 3700.0, (0.5, 1.0), 624)
    assert s == {"gsd_cm": 1.0, "animal_px_min": 50, "animal_px_max": 100, "tile_m": 6.24, "min_overlap_px": 100}


def test_height_correction_changes_size():  # 30 m recorded, +7 m true: the animal is smaller than metadata says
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


def test_pose_summary_uses_h_and_works_without_flight():
    pose = pd.DataFrame({"image": ["a"], "fx": [3700.0], "h_rel": [30.0], "h": [37.0]})
    t = gsd.pose_summary(pose)  # h already holds the corrected height
    assert t.gsd_cm_median.tolist() == pytest.approx([1.0]) and t.flight.tolist() == [0]


def test_dh_with_a_pose_table_that_already_has_h_is_refused():
    pose = pd.DataFrame({"image": ["a"], "fx": [3700.0], "h_rel": [30.0], "h": [30.0]})
    with pytest.raises(ValueError, match="--dh"):
        gsd.pose_summary(pose, dh=7.0)


def test_pose_with_bad_height_is_refused():
    pose = pd.DataFrame({"image": ["a"], "fx": [3700.0], "h_rel": [-2.0]})
    with pytest.raises(ValueError):
        gsd.pose_summary(pose)


def test_cli_prints_json(capsys):
    gsd.main(["--height", "30", "--dh", "7", "--fx", "3700", "--animal", "0.5", "1.0"])
    assert json.loads(capsys.readouterr().out)["gsd_cm"] == 1.0


def test_cli_pose_csv(tmp_path, capsys):
    p = tmp_path / "pose.csv"
    pd.DataFrame({"image": list("ab"), "fx": 3700.0, "h_rel": [30.0, 67.0], "flight": [0, 1]}).to_csv(p, index=False)
    gsd.main(["--pose-csv", str(p), "--dh", "7", "--animal", "1.0"])
    out = json.loads(capsys.readouterr().out)
    assert [f["gsd_cm_median"] for f in out["flights"]] == [1.0, 2.0]
    assert out["animal_px"] == {"0": [100, 100], "1": [50, 50]}
