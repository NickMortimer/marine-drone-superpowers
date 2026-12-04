#!/usr/bin/env python3
"""Group georeferenced sightings from overlapping drone photos into unique animals.

    python group_sightings.py positions.csv -o out/ [--gate 4] [--max-gap 1] [--photos photos.csv]
                                  [--min-score 0.5] [--height-scale 1.08]
    python group_sightings.py --selftest

positions.csv: one row per sighting (a "look"), with columns
    image, easting, northing                     required (metres, projected CRS)
    time                                         capture time; orders the photos (else file order)
    cam_easting, cam_northing                    camera position; needed for line splitting and the height check
    flight, line                                 optional; computed from time and camera track when missing
    score                                        optional; filtered with --min-score
georef.py (direct-georeferencing skill) `project` writes all of these.

photos.csv (--photos, strongly advised): one row per photo of the whole survey, with or without detections:
    image, time, cam_easting, cam_northing       (or lat, lon instead of cam_*, as in georef.py's pose.csv)
Photo numbers then count every photo, so --max-gap means photos missed, detections or not. Without it the
photo table is built from the looks, max_gap counts only photos that have looks, and a warning is printed.

Method: within each flight line, link looks photo to photo with a one-to-one assignment on ground distance
(a look may only join a track whose last look is within --gate metres, and tracks survive --max-gap photos
without a look, counted over all photos). Each track is one animal. Two looks from the same photo are never linked.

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
def track_axis(step: np.ndarray) -> float:
    """Direction-free axis of the camera steps (radians clockwise from north): the axial mean
    0.5*atan2(sum sin 2t, sum cos 2t), so headings near 0 and near 180 agree (a plain median of
    angles % 180 splits north-south lines). Zero steps (hovering) carry no heading and are left out."""
    moved = np.hypot(step[:, 0], step[:, 1]) > 0
    if not moved.any():
        return 0.0
    th = np.arctan2(step[moved, 0], step[moved, 1])
    return 0.5 * float(np.arctan2(np.sin(2 * th).sum(), np.cos(2 * th).sum()))


def reversals(d: np.ndarray, turn: np.ndarray) -> np.ndarray:
    """Per step, True where the along-track sign flips against the last moving step of the same line.
    A zero step (hover) is not a reversal; a line break (turn) starts afresh."""
    rev = np.zeros(len(d), bool)
    prev = 0.0
    for i in range(len(d)):
        if turn[i]:
            prev = 0.0
        elif d[i] != 0:
            rev[i] = prev != 0 and d[i] != prev
            prev = d[i]
    return rev


def photo_table(src: pd.DataFrame, flight_gap_s: float = 60.0, line_gap_s: float = 8.0) -> pd.DataFrame:
    """One row per photo in capture order, with flight, line and photo_no. `src` should hold every photo
    of the survey (photo_no then counts photos without looks, which max_gap needs); built from the looks
    alone, photo_no counts only photos that have looks. Keeps given flight/line columns."""
    cols = [c for c in ("time", "cam_easting", "cam_northing", "flight", "line") if c in src.columns]
    ph = src.groupby("image", sort=False)[cols].first().reset_index() if cols else \
        pd.DataFrame({"image": src.image.unique()})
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
            off = 0
            for _, g in ph.groupby("flight"):
                idx = g.index.values
                c = g[["cam_easting", "cam_northing"]].to_numpy(float)
                step = np.diff(c, axis=0)                                     # photo i-1 -> i
                if not len(step):
                    line[idx] = off; off += 1
                    continue
                ax = track_axis(step)
                along = step @ np.array([np.sin(ax), np.cos(ax)])
                # a step is "turning" if it is a time gap or mostly sideways; its photo starts a new line
                side = np.abs(step @ np.array([np.cos(ax), -np.sin(ax)]))
                turn = (dt[idx][1:] > line_gap_s) | (side > np.abs(along))
                brk = np.r_[0, turn | reversals(np.sign(along), turn)].astype(int)
                line[idx] = off + np.cumsum(brk)
                off = int(line[idx][-1]) + 1
            ph["line"] = line
        else:
            ph["line"] = 0
            print("warning: no camera positions; each flight treated as one line", file=sys.stderr)
    ph["line_key"] = ph.flight.astype(str) + "/" + ph.line.astype(str)
    ph["photo_no"] = np.arange(len(ph))
    return ph


# ------------------------------------------------------------------ linking
def link_line(xy_by_photo: list[np.ndarray], photo_nos, gate: float, max_gap: int) -> list[np.ndarray]:
    """xy_by_photo: per photo with looks (in order) an (n, 2) array of look positions; photo_nos: their real
    photo numbers (photos without looks are missed photos). Returns per photo the track id of each look.
    A track stays live for at most max_gap missed photos. Hungarian assignment photo to photo on distance."""
    next_id, tracks = 0, {}             # id -> (last xy, photo number last seen)
    out = []
    for no, xy in zip(photo_nos, xy_by_photo):
        ids = np.full(len(xy), -1)
        live = [k for k, (_, last) in tracks.items() if no - last <= max_gap + 1]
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
            tracks[ids[i]] = (xy[i], no)
        out.append(ids)
    return out


def group(looks: pd.DataFrame, gate: float = 4.0, max_gap: int = 1,
          photos: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    if photos is None:
        print("warning: no --photos table; photo numbers are built from the looks only, so max_gap counts only "
              "photos that have looks (a miss over photos with no detection is not seen). Pass --photos with "
              "every photo of the survey.", file=sys.stderr)
        ph = photo_table(looks)
    else:
        ph = photo_table(photos)
        unknown = set(looks.image) - set(ph.image)
        if unknown:
            print(f"warning: {len(unknown)} images with looks are not in --photos; their looks are dropped",
                  file=sys.stderr)
            looks = looks[looks.image.isin(ph.image)]
    lk = looks.drop(columns=[c for c in ("flight", "line") if c in looks.columns]).merge(
        ph[["image", "flight", "line", "line_key", "photo_no"]], on="image", how="left")
    lk = lk.reset_index(drop=True)
    lk["animal"] = ""
    for key, g in lk.groupby("line_key", sort=False):
        nos = sorted(g.photo_no.unique())
        parts = [g[g.photo_no == p] for p in nos]
        ids = link_line([q[["easting", "northing"]].to_numpy(float) for q in parts], nos, gate, max_gap)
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
def read_photos(path: Path, looks: pd.DataFrame) -> pd.DataFrame:
    ph = pd.read_csv(path)
    if "image" not in ph:
        sys.exit("--photos needs an image column")
    if "time" not in ph:
        print("warning: --photos has no time column; photos taken in file order", file=sys.stderr)
    if not {"cam_easting", "cam_northing"} <= set(ph.columns):
        if not {"lat", "lon"} <= set(ph.columns):
            sys.exit("--photos needs cam_easting, cam_northing (or lat, lon)")
        from pyproj import CRS, Transformer
        crs = looks["crs"].dropna().iloc[0] if "crs" in looks and looks["crs"].notna().any() else None
        if crs is None:
            sys.exit("--photos with lat, lon needs a crs column in positions.csv (as georef.py writes)")
        ph["cam_easting"], ph["cam_northing"] = Transformer.from_crs(
            CRS.from_epsg(4326), CRS.from_user_input(crs), always_xy=True).transform(ph.lon.values, ph.lat.values)
    return ph


def selftest() -> int:
    """Synthetic serpentine surveys: axis wraparound, hover steps, and max_gap over photos without looks."""
    rng = np.random.default_rng(1)

    def serpentine(axis: str, n_lines: int = 3, n_per: int = 12, spacing: float = 14.0, lane: float = 40.0):
        rows, t = [], 0.0
        for ln in range(n_lines):
            for k in range(n_per):
                a_ = (k if ln % 2 == 0 else n_per - 1 - k) * spacing + rng.normal(0, 0.5)
                b_ = ln * lane + rng.normal(0, 0.5)
                e, n = (b_, a_) if axis == "NS" else (a_, b_)
                rows.append((f"{axis}_{len(rows):03d}.jpg", t, e, n)); t += 2.0
            t += 20.0                                                        # turn at the line end
        return pd.DataFrame(rows, columns=["image", "time", "cam_easting", "cam_northing"])

    ok = True

    def check(name: str, cond: bool):
        nonlocal ok
        ok &= bool(cond); print(f"{'ok  ' if cond else 'FAIL'} {name}")

    for axis in ("NS", "EW"):
        ph = photo_table(serpentine(axis))
        check(f"{axis} serpentine: 3 lines", ph.line.nunique() == 3)
        check(f"{axis} serpentine: 12 photos per line", (ph.groupby("line").size() == 12).all())
    # jitter that makes near-north headings flip between ~0 and ~180 degrees
    ph = photo_table(serpentine("NS", n_lines=1, n_per=30).assign(cam_easting=lambda d: rng.normal(0, 0.3, len(d))))
    check("N-S line with sideways jitter stays one line", ph.line.nunique() == 1)
    # hover: duplicated camera position is not a reversal
    s = serpentine("EW", n_lines=1, n_per=10)
    s = pd.concat([s.iloc[:5], s.iloc[[4]].assign(image="hover.jpg", time=s.time.iloc[4] + 1), s.iloc[5:]])
    check("hover step is not a reversal", photo_table(s).line.nunique() == 1)

    # max_gap counts photos, with or without detections: one animal seen in photo 0 and in photo 1+gap
    cam = serpentine("EW", n_lines=1, n_per=12)

    def run(seen_at: int, max_gap: int, with_photos: bool = True):
        looks = pd.DataFrame({"image": [cam.image[0], cam.image[seen_at]], "easting": 5.0, "northing": 5.0})
        looks = looks.merge(cam, on="image")
        lk, an = group(looks, gate=4, max_gap=max_gap, photos=cam if with_photos else None)
        return len(an)

    import contextlib, io
    check("1-photo miss (max_gap 1) is linked", run(2, 1) == 1)
    check("2-photo miss (max_gap 1) is not linked", run(3, 1) == 2)
    check("7-photo gap (max_gap 1) is not linked", run(8, 1) == 2)
    check("7-photo gap (max_gap 7) is linked", run(8, 7) == 1)
    with contextlib.redirect_stderr(io.StringIO()) as err:
        n = run(8, 1, with_photos=False)
    check("without --photos: warns, counts looks-only photos (documented limitation)",
          "warning" in err.getvalue() and n == 1)
    print("selftest", "passed" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("positions", type=Path, nargs="?")
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--photos", type=Path, help="CSV of every photo in the survey (image, time, cam_easting, "
                    "cam_northing or lat, lon); makes --max-gap count photos with no detection too")
    ap.add_argument("--selftest", action="store_true", help="run the built-in checks and exit")
    ap.add_argument("--gate", type=float, default=4.0, help="max metres between consecutive looks of one animal")
    ap.add_argument("--max-gap", type=int, default=1, help="photos an animal may be missed and keep its track")
    ap.add_argument("--min-score", type=float, help="drop looks below this score")
    ap.add_argument("--height-scale", type=float, help="multiply each look's offset from the camera by this "
                    "(flat-surface height correction when georeferencing can't be re-run; see the height check)")
    ap.add_argument("--overlap-radius", type=float, default=15.0, help="metres an animal may move between neighbouring lines, for the between-line check")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.positions is None or a.out is None:
        ap.error("positions and -o/--out are required")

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
    photos = read_photos(a.photos, looks) if a.photos else None
    lk, an = group(looks.reset_index(drop=True), a.gate, a.max_gap, photos)

    per_photo_max = int(lk.groupby("image").size().max()) if len(lk) else 0
    summary = {
        "animals": int(len(an)),
        "looks": int(len(lk)), "looks_in_file": n_in,
        "by_line": {k: int(v) for k, v in (an.flight.astype(str) + "/" + an.line.astype(str)).value_counts().sort_index().items()},
        "looks_per_animal_median": float(an.looks.median()) if len(an) else 0,
        "single_look_animals": int((an.looks == 1).sum()),
        "most_looks_in_one_photo": per_photo_max,
        "settings": {"gate_m": a.gate, "max_gap_photos": a.max_gap,
                     "max_gap_counts": "all photos (--photos)" if photos is not None else "photos with looks only",
                     "photos_in_table": int(len(photos)) if photos is not None else None, "min_score": a.min_score,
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
