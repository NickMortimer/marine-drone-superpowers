#!/usr/bin/env python3
"""Group georeferenced sightings from overlapping drone photos into unique animals.

    python group_sightings.py positions.csv -o out/ [--gate 4] [--max-gap 1] [--min-score 0.5] [--height-scale 1.08]

positions.csv: one row per sighting (a "look"), with columns
    image, easting, northing                     required (metres, projected CRS)
    time                                         capture time; orders the photos (else file order)
    cam_easting, cam_northing                    camera position; needed for line splitting and the height check
    flight, line                                 optional; computed from time and camera track when missing
    score                                        optional; filtered with --min-score
georef.py (direct-georeferencing skill) writes all of these.

Method: within each flight line, link looks photo to photo with a one-to-one assignment on ground distance
(a look may only join a track whose last look is within --gate metres, and tracks survive --max-gap photos
without a look). Each track is one animal. Two looks from the same photo are never linked.

Writes out/looks.csv (look -> animal), out/animals.csv (one row per animal), out/summary.json (counts,
settings, height check, line overlap). Prints the summary without coordinates.
Requires numpy, pandas, scipy.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment


# ------------------------------------------------------------------ photos, flights, lines
def photo_table(looks: pd.DataFrame, flight_gap_s: float = 60.0, line_gap_s: float = 8.0) -> pd.DataFrame:
    """One row per photo in capture order, with flight and line. Keeps given flight/line columns."""
    cols = [c for c in ("time", "cam_easting", "cam_northing", "flight", "line") if c in looks.columns]
    ph = looks.groupby("image", sort=False)[cols].first().reset_index() if cols else \
        pd.DataFrame({"image": looks.image.unique()})
    if "time" in ph:
        ph["time"] = pd.to_datetime(ph.time)
        ph = ph.sort_values(["time", "image"], kind="stable").reset_index(drop=True)
        dt = ph.time.diff().dt.total_seconds().fillna(0).values
    else:
        dt = np.zeros(len(ph))
    if "flight" not in ph:
        ph["flight"] = np.cumsum(dt > flight_gap_s)
    if "line" not in ph:
        if {"cam_easting", "cam_northing"} <= set(ph.columns) and len(ph) >= 3:
            line = np.zeros(len(ph), int)
            for _, g in ph.groupby("flight"):
                idx = g.index.values
                c = g[["cam_easting", "cam_northing"]].to_numpy(float)
                step = np.diff(c, axis=0)                                     # photo i-1 -> i
                if not len(step):
                    continue
                ang = np.degrees(np.arctan2(step[:, 0], step[:, 1])) % 180    # track axis, direction-free
                ax = np.radians(np.nanmedian(ang))
                along = step @ np.array([np.sin(ax), np.cos(ax)])
                # a step is "turning" if it is a time gap or mostly sideways; its photo starts a new line
                side = np.abs(step @ np.array([np.cos(ax), -np.sin(ax)]))
                gap = dt[idx][1:] > line_gap_s
                turn = gap | (side > np.abs(along))
                d = np.sign(along)
                brk = np.r_[0, turn | (np.r_[False, d[1:] != d[:-1]] & ~np.r_[False, turn[:-1]])]
                line[idx] = np.cumsum(brk)
            ph["line"] = line
        else:
            ph["line"] = 0
            print("warning: no camera positions; each flight treated as one line", file=sys.stderr)
    ph["line_key"] = ph.flight.astype(str) + "/" + ph.line.astype(str)
    ph["photo_no"] = np.arange(len(ph))
    return ph


# ------------------------------------------------------------------ linking
def link_line(xy_by_photo: list[np.ndarray], gate: float, max_gap: int) -> list[np.ndarray]:
    """xy_by_photo: per photo (in order) an (n, 2) array of look positions.
    Returns per photo the track id of each look. Hungarian assignment photo to photo on distance."""
    next_id, tracks = 0, {}             # id -> (last xy, photo index last seen)
    out = []
    for p, xy in enumerate(xy_by_photo):
        ids = np.full(len(xy), -1)
        live = [k for k, (_, last) in tracks.items() if p - last <= max_gap + 1]
        if live and len(xy):
            last_xy = np.array([tracks[k][0] for k in live])
            cost = np.linalg.norm(xy[:, None, :] - last_xy[None, :, :], axis=2)
            r, c = linear_sum_assignment(np.where(cost <= gate, cost, 1e6))
            for i, j in zip(r, c):
                if cost[i, j] <= gate:
                    ids[i] = live[j]
        for i in range(len(xy)):
            if ids[i] < 0:
                ids[i] = next_id; next_id += 1
            tracks[ids[i]] = (xy[i], p)
        out.append(ids)
    return out


def group(looks: pd.DataFrame, gate: float = 4.0, max_gap: int = 1) -> tuple[pd.DataFrame, pd.DataFrame]:
    ph = photo_table(looks)
    lk = looks.drop(columns=[c for c in ("flight", "line") if c in looks.columns]).merge(
        ph[["image", "flight", "line", "line_key", "photo_no"]], on="image", how="left")
    lk["animal"] = ""
    for key, g in lk.groupby("line_key", sort=False):
        photos = sorted(g.photo_no.unique())
        parts = [g[g.photo_no == p] for p in photos]
        ids = link_line([q[["easting", "northing"]].to_numpy(float) for q in parts], gate, max_gap)
        for q, i in zip(parts, ids):
            lk.loc[q.index, "animal"] = [f"{key}#{int(x)}" for x in i]
    agg = dict(looks=("image", "size"), first_photo=("image", "first"), last_photo=("image", "last"),
               easting=("easting", "mean"), northing=("northing", "mean"), flight=("flight", "first"),
               line=("line", "first"))
    if "score" in lk:
        agg["max_score"] = ("score", "max")
    an = lk.sort_values("photo_no").groupby("animal").agg(**agg).reset_index()
    return lk, an


# ------------------------------------------------------------------ checks
def height_check(lk: pd.DataFrame, min_looks: int = 3) -> dict:
    """Forward drift: slope of a look's along-track position against the camera's, per animal.
    0 = right height. slope s means positions move s x the drone's travel: h_used / h_true ~ 1 - s."""
    if not {"cam_easting", "cam_northing"} <= set(lk.columns):
        return {"note": "no camera positions; height check skipped"}
    slopes = []
    for _, g in lk.groupby("animal"):
        if len(g) < min_looks:
            continue
        c = g[["cam_easting", "cam_northing"]].to_numpy(float)
        d = c[-1] - c[0]
        if np.linalg.norm(d) < 1:
            continue
        u = d / np.linalg.norm(d)
        x_cam, x_look = c @ u, g[["easting", "northing"]].to_numpy(float) @ u
        slopes.append(np.polyfit(x_cam, x_look, 1)[0])
    if not slopes:
        return {"note": f"no animal with >= {min_looks} looks; height check skipped"}
    s = float(np.median(slopes))
    return {"animals_used": len(slopes), "median_forward_drift": round(s, 4),
            "height_scale_suggested": round(1 / (1 - s), 4) if s < 0.9 else None,
            "flag": bool(abs(s) > 0.03),
            "meaning": "drift > 0: projection height too low (multiply h by height_scale_suggested); "
                       "< 0: too high. Fix the height and re-run georeferencing, then group again."}


def line_overlap(an: pd.DataFrame, radius: float) -> dict:
    """Animals with an animal from another line of the same flight within radius: possible repeats."""
    xy = an[["easting", "northing"]].to_numpy(float); keys = (an.flight.astype(str) + "/" + an.line.astype(str)).values
    near = 0
    for i in range(len(an)):
        d = np.linalg.norm(xy - xy[i], axis=1)
        other = (keys != keys[i]) & (an.flight.values == an.flight.values[i]) & (d <= radius)
        near += bool(other.any())
    return {"radius_m": radius, "animals_near_another_line": int(near),
            "max_possible_repeats": int(near // 2),
            "meaning": "each line is counted separately; an animal seen from two lines is counted twice. "
                       "The count is between total - max_possible_repeats and total."}


# ------------------------------------------------------------------ cli
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("positions", type=Path)
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--gate", type=float, default=4.0, help="max metres between consecutive looks of one animal")
    ap.add_argument("--max-gap", type=int, default=1, help="photos an animal may be missed and keep its track")
    ap.add_argument("--min-score", type=float, help="drop looks below this score")
    ap.add_argument("--height-scale", type=float, help="multiply each look's offset from the camera by this "
                    "(flat-surface height correction when georeferencing can't be re-run; see the height check)")
    ap.add_argument("--overlap-radius", type=float, default=15.0, help="metres an animal may move between neighbouring lines, for the between-line check")
    a = ap.parse_args(argv)

    looks = pd.read_csv(a.positions)
    need = {"image", "easting", "northing"}
    if not need <= set(looks.columns):
        sys.exit(f"positions need columns {sorted(need)}")
    n_in = len(looks)
    looks = looks.dropna(subset=["easting", "northing"])
    if a.min_score is not None and "score" in looks:
        looks = looks[looks.score >= a.min_score]
    if a.height_scale is not None:
        if not {"cam_easting", "cam_northing"} <= set(looks.columns):
            sys.exit("--height-scale needs cam_easting, cam_northing")
        looks = looks.copy()
        for c, cam in (("easting", "cam_easting"), ("northing", "cam_northing")):
            looks[c] = looks[cam] + a.height_scale * (looks[c] - looks[cam])
    lk, an = group(looks.reset_index(drop=True), a.gate, a.max_gap)

    per_photo_max = int(lk.groupby("image").size().max()) if len(lk) else 0
    summary = {
        "animals": int(len(an)),
        "looks": int(len(lk)), "looks_in_file": n_in,
        "by_line": {k: int(v) for k, v in (an.flight.astype(str) + "/" + an.line.astype(str)).value_counts().sort_index().items()},
        "looks_per_animal_median": float(an.looks.median()) if len(an) else 0,
        "single_look_animals": int((an.looks == 1).sum()),
        "most_looks_in_one_photo": per_photo_max,
        "settings": {"gate_m": a.gate, "max_gap_photos": a.max_gap, "min_score": a.min_score,
                     "height_scale": a.height_scale,
                     "overlap_radius_m": a.overlap_radius},
        "height_check": height_check(lk),
        "line_overlap": line_overlap(an, a.overlap_radius) if len(an) else {},
    }
    a.out.mkdir(parents=True, exist_ok=True)
    lk.to_csv(a.out / "looks.csv", index=False)
    an.to_csv(a.out / "animals.csv", index=False)
    (a.out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
