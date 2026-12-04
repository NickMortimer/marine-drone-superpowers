#!/usr/bin/env python3
"""Group georeferenced sightings from overlapping drone photos into unique animals.

    python group_sightings.py positions.csv -o out/ [--gate 4] [--max-gap N] [--min-score 0.5]
                                                    [--height-scale auto|1.08] [--classes prefer|strict|ignore]

positions.csv: one row per sighting (a "look"), with columns
    image, easting, northing                     required (metres, projected CRS)
    time                                         capture time; orders the photos (else file order)
    cam_easting, cam_northing                    camera position; needed for line splitting, the height check
                                                 and the in-view rule
    flight, line                                 optional; computed from time and camera track when missing
    score                                        optional; filtered with --min-score
    class                                        optional; species/category label of the look (see --classes)
georef.py (direct-georeferencing skill) writes all of these except class, which it carries through.

Method: within each flight line, link looks photo to photo with a one-to-one assignment on ground distance
(a look may only join a track whose last look is within --gate metres). A track stays open while its last
position is still inside the area the current photo covers (the in-view rule), so an animal missed in any
number of photos is still one animal, and it closes as soon as the drone has flown past it. With --max-gap N
(or without camera positions) a track instead survives N photos without a look. Each track is one animal.
Two looks from the same photo are never linked. With a class column, class is a tie-breaker, not a wall: a
look joins a track of another class only when that track is clearly closer (links across classes are flagged),
because detectors relabel the same animal from photo to photo. Each animal gets the class carrying most score.

Height: by default the forward drift is measured on the tracks and, when it exceeds 3%, every look's offset
from the camera is rescaled and the looks are grouped again (--height-scale auto). --height-scale 1 turns it off.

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

MIN_LOOKS_FOR_VIEW = 30      # looks needed to measure the photo's ground coverage from the data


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


def add_headings(ph: pd.DataFrame) -> pd.DataFrame:
    """Unit direction of travel per photo (hx, hy), from the camera track within its line. NaN when a line
    has one photo or the drone did not move."""
    ph = ph.copy()
    ph["hx"] = np.nan; ph["hy"] = np.nan
    if not {"cam_easting", "cam_northing"} <= set(ph.columns):
        return ph
    for _, g in ph.groupby("line_key", sort=False):
        if len(g) < 2:
            continue
        c = g[["cam_easting", "cam_northing"]].to_numpy(float)
        d = np.gradient(c, axis=0)
        n = np.linalg.norm(d, axis=1)
        ok = n > 0.2
        d[ok] /= n[ok][:, None]; d[~ok] = np.nan
        ph.loc[g.index, ["hx", "hy"]] = d
    return ph


def view_extent(lk: pd.DataFrame) -> tuple[float, float] | None:
    """Half-length (along track) and half-width (across track) of the ground a photo covers, measured from
    the looks themselves: their largest offsets from the camera (a look is always inside its photo, so this
    approaches the true coverage from below). None when it can't be measured."""
    if not {"cam_easting", "cam_northing", "hx", "hy"} <= set(lk.columns):
        return None
    g = lk.dropna(subset=["hx", "hy", "cam_easting", "cam_northing"])
    if len(g) < MIN_LOOKS_FOR_VIEW:
        return None
    dx, dy = (g.easting - g.cam_easting).to_numpy(float), (g.northing - g.cam_northing).to_numpy(float)
    along, across = dx * g.hx.values + dy * g.hy.values, dx * g.hy.values - dy * g.hx.values
    return float(np.abs(along).max()), float(np.abs(across).max())


# ------------------------------------------------------------------ linking
def link_line(xy_by_photo: list[np.ndarray], gate: float, max_gap: int | None = 1, cls_by_photo=None,
              cam_by_photo=None, view=None, classes: str = "prefer", class_penalty: float = 1.0) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """xy_by_photo: per photo (in order) an (n, 2) array of look positions.
    Returns per photo the track id of each look and whether it joined a track of another class.
    Hungarian assignment photo to photo on distance.

    classes: 'prefer' adds class_penalty metres to the distance to a track of another class (the gate still
    applies to the true distance); 'strict' never links across classes; 'ignore' ignores class.
    Track survival: with view = (half_length, half_width) and cam_by_photo = per photo (x, y, hx, hy), a track
    stays open while its last position is inside the current photo's coverage and closes for good once it is
    not. Otherwise it survives max_gap photos without a look."""
    next_id, tracks = 0, {}             # id -> (last xy, photo index last seen, class)
    out, crossed = [], []
    use_view = view is not None and cam_by_photo is not None

    def in_view(xy, p):
        cx, cy, hx, hy = cam_by_photo[p]
        # a position within one gate of the edge still counts as covered (position error at the photo edge)
        if not np.isfinite(hx):
            return bool(np.hypot(xy[0] - cx, xy[1] - cy) <= np.hypot(*view) + gate)
        dx, dy = xy[0] - cx, xy[1] - cy
        return bool(abs(dx * hx + dy * hy) <= view[0] + gate and abs(dx * hy - dy * hx) <= view[1] + gate)

    for p, xy in enumerate(xy_by_photo):
        ids = np.full(len(xy), -1)
        cross = np.zeros(len(xy), bool)
        cls = cls_by_photo[p] if cls_by_photo is not None else None
        if use_view:
            for k in [k for k, (last_xy, _, _) in tracks.items() if not in_view(last_xy, p)]:
                del tracks[k]
            live = list(tracks)
        if not use_view or max_gap is not None:
            live = [k for k, (_, last, _) in tracks.items() if max_gap is None or p - last <= max_gap + 1]
        if live and len(xy):
            last_xy = np.array([tracks[k][0] for k in live])
            dist = np.linalg.norm(xy[:, None, :] - last_xy[None, :, :], axis=2)

            by_class = cls is not None and classes != "ignore"
            cost = dist.copy()
            if by_class:
                other = np.asarray(cls, dtype=object)[:, None] != np.array([tracks[k][2] for k in live], dtype=object)[None, :]
                if classes == "strict":
                    cost[other] = np.inf
                else:                       # prefer: a look of another class joins only when clearly closer
                    cost[other] += class_penalty
            ok = dist <= gate if classes != "strict" or not by_class else cost <= gate
            r, c = linear_sum_assignment(np.where(ok, cost, 1e6))
            for i, j in zip(r, c):
                if ok[i, j]:
                    ids[i] = live[j]
                    cross[i] = bool(by_class and other[i, j])
        for i in range(len(xy)):
            if ids[i] < 0:
                ids[i] = next_id; next_id += 1
            tracks[ids[i]] = (xy[i], p, cls[i] if cls is not None else None)
        out.append(ids); crossed.append(cross)
    return out, crossed


def group(looks: pd.DataFrame, gate: float = 4.0, max_gap: int | None = None, classes: str = "prefer",
          view: tuple[float, float] | None = None, class_penalty: float = 1.0) -> tuple[pd.DataFrame, pd.DataFrame]:
    """max_gap None = in-view rule when camera positions allow it (else 1). view overrides the measured coverage."""
    ph = add_headings(photo_table(looks))
    extra = [c for c in ("hx", "hy") if c in ph]
    lk = looks.drop(columns=[c for c in ("flight", "line") if c in looks.columns]).merge(
        ph[["image", "flight", "line", "line_key", "photo_no"] + extra], on="image", how="left")
    lk["animal"] = ""
    lk["cross_class"] = False
    has_class = "class" in lk.columns and classes != "ignore"
    if max_gap is None:
        if not {"cam_easting", "cam_northing"} <= set(lk.columns):
            view = None
        else:
            view = view or view_extent(lk)
        if view is None:
            max_gap = 1
            print("warning: photo coverage can't be measured (need camera positions and "
                  f">= {MIN_LOOKS_FOR_VIEW} looks, or --view); using --max-gap 1", file=sys.stderr)
    else:
        view = None
    for key, g in lk.groupby("line_key", sort=False):
        photos = sorted(g.photo_no.unique())
        parts = [g[g.photo_no == p] for p in photos]
        cam = [q[["cam_easting", "cam_northing", "hx", "hy"]].iloc[0].to_numpy(float) for q in parts] if view else None
        ids, cross = link_line([q[["easting", "northing"]].to_numpy(float) for q in parts], gate, max_gap,
                               [q["class"].astype(str).to_numpy() for q in parts] if has_class else None,
                               cam, view, classes, class_penalty)
        for q, i, x in zip(parts, ids, cross):
            lk.loc[q.index, "animal"] = [f"{key}#{int(v)}" for v in i]
            lk.loc[q.index, "cross_class"] = x
    agg = dict(looks=("image", "size"), first_photo=("image", "first"), last_photo=("image", "last"),
               easting=("easting", "mean"), northing=("northing", "mean"), flight=("flight", "first"),
               line=("line", "first"))
    if "score" in lk:
        agg["max_score"] = ("score", "max")
    an = lk.sort_values("photo_no").groupby("animal").agg(**agg).reset_index()
    if has_class:
        # an animal's class: the label carrying the most score across its looks (most looks without scores)
        w = lk.assign(_w=lk.score if "score" in lk else 1.0).groupby(["animal", "class"])._w.sum().reset_index()
        top = w.sort_values(["animal", "_w"], ascending=[True, False]).drop_duplicates("animal")
        an = an.merge(top[["animal", "class"]], on="animal", how="left")
        an = an.merge(lk.groupby("animal")["class"].nunique().rename("classes_seen").reset_index(), on="animal")
    lk.attrs["view"] = view
    return lk.drop(columns=extra), an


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


def scale_height(looks: pd.DataFrame, scale: float) -> pd.DataFrame:
    """Multiply each look's offset from the camera by scale (exact for a flat surface)."""
    out = looks.copy()
    for c, cam in (("easting", "cam_easting"), ("northing", "cam_northing")):
        out[c] = out[cam] + scale * (out[c] - out[cam])
    return out


def group_auto_height(looks: pd.DataFrame, rounds: int = 3, **kw) -> tuple[pd.DataFrame, pd.DataFrame, float, dict]:
    """Group, measure the forward drift on the tracks, rescale the height, and repeat until the drift is
    within 3%. Returns looks, animals, the total scale applied, and the height check before any rescale."""
    scale, first = 1.0, None
    for _ in range(rounds + 1):
        lk, an = group(scale_height(looks, scale) if scale != 1.0 else looks, **kw)
        hc = height_check(lk)
        first = first or hc
        s = hc.get("height_scale_suggested")
        if not hc.get("flag") or not s or not 0.5 < scale * s < 2.0:
            break
        scale *= s
    return lk, an, scale, first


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
    ap.add_argument("--max-gap", type=int, help="photos (with looks) an animal may be missed and keep its track. "
                    "Default: the in-view rule (a track stays open while its last position is still inside the "
                    "photo's coverage); 1 when camera positions are missing")
    ap.add_argument("--view", type=float, nargs=2, metavar=("HALF_LENGTH", "HALF_WIDTH"),
                    help="metres of ground a photo covers from the camera, along and across track, for the "
                    "in-view rule (default: measured from the looks)")
    ap.add_argument("--classes", choices=["prefer", "strict", "ignore"], default="prefer",
                    help="with a class column: prefer = class breaks ties (a track of another class counts as "
                    "--class-penalty metres further; such links are flagged cross_class); strict = never link "
                    "across classes; ignore = ignore the column")
    ap.add_argument("--class-penalty", type=float, default=1.0, help="metres added for a track of another class")
    ap.add_argument("--min-score", type=float, help="drop looks below this score")
    ap.add_argument("--height-scale", default="auto", help="'auto' (default), or a number: multiply each look's "
                    "offset from the camera by this (flat-surface height correction when georeferencing can't be "
                    "re-run). auto measures the forward drift on the tracks and rescales until it is within 3%% "
                    "(see the height check); 1 leaves positions as they are")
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
    looks = looks.reset_index(drop=True)
    kw = dict(gate=a.gate, max_gap=a.max_gap, classes=a.classes, class_penalty=a.class_penalty,
              view=tuple(a.view) if a.view else None)
    scale, before = 1.0, None
    has_cam = {"cam_easting", "cam_northing"} <= set(looks.columns)
    if a.height_scale == "auto" and has_cam:
        lk, an, scale, before = group_auto_height(looks, **kw)
    elif a.height_scale != "auto" and float(a.height_scale) != 1.0:
        if not has_cam:
            sys.exit("--height-scale needs cam_easting, cam_northing")
        scale = float(a.height_scale)
        lk, an = group(scale_height(looks, scale), **kw)
    else:
        lk, an = group(looks, **kw)

    view = lk.attrs.get("view")
    per_photo_max = int(lk.groupby("image").size().max()) if len(lk) else 0
    summary = {
        "animals": int(len(an)),
        "looks": int(len(lk)), "looks_in_file": n_in,
        "by_line": {k: int(v) for k, v in (an.flight.astype(str) + "/" + an.line.astype(str)).value_counts().sort_index().items()},
        "looks_per_animal_median": float(an.looks.median()) if len(an) else 0,
        "single_look_animals": int((an.looks == 1).sum()),
        "most_looks_in_one_photo": per_photo_max,
        "settings": {"gate_m": a.gate, "max_gap_photos": a.max_gap, "min_score": a.min_score,
                     "track_survival": "in view" if view else "max_gap",
                     "view_half_length_m": round(view[0], 1) if view else None,
                     "view_half_width_m": round(view[1], 1) if view else None,
                     "classes": a.classes if "class" in lk.columns else None,
                     "height_scale": a.height_scale, "height_scale_applied": round(scale, 4),
                     "overlap_radius_m": a.overlap_radius},
        "height_check": height_check(lk),
        "line_overlap": line_overlap(an, a.overlap_radius) if len(an) else {},
    }
    if before is not None:
        summary["height_check_before_auto_scale"] = before
    if "class" in an.columns:
        summary["by_class"] = {str(k): int(v) for k, v in an["class"].value_counts().items()}
        summary["animals_with_mixed_class_looks"] = int((an.classes_seen > 1).sum())
        summary["looks_linked_across_classes"] = int(lk.cross_class.sum())
    a.out.mkdir(parents=True, exist_ok=True)
    lk.to_csv(a.out / "looks.csv", index=False)
    an.to_csv(a.out / "animals.csv", index=False)
    (a.out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
