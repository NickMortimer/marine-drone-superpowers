#!/usr/bin/env python3
"""Compare detector runs on a held-out survey: recall at matched false-alarm rates, per group.

    python recall_at_fa.py reference.csv dets_a.csv dets_b.csv ... [--fa 0.5 1 2 3] [--grow 8] [-o report.json]

reference.csv: image, x, y, group, status, source
               one row per reviewed location (point, full-res pixels). Only image, x, y are required.
               group  = subgroup to report (e.g. deep/surface)
               status = animal (default) or not_animal (someone looked: it is not the animal)
               source = who found it (human, a model, human+model_a); kept for your records, not used
               Put every known animal in, whoever or whatever found it, ONCE: when two sources
               point at the same animal, merge them into one row (source human+model_a). The report
               counts animal points within --grow px of each other so that doubles can be found.
dets_*.csv:    image, x1, y1, x2, y2, score  one row per detection; the file stem names the run
               (folder/stem when two files share a stem). Runs named <recipe>_s1, <recipe>_s2 ...
               are seeds of one recipe: the report gives mean, min and max recall per recipe.
               Write every frame the run processed: a frame with no detections gets one row with
               empty x1..score, otherwise it can't be told apart from a frame the run never reached.

An animal is found when an unused detection box, grown by --grow px on each side, contains it (highest
score first). A detection that finds no new animal is a DUPLICATE (its box holds only animals a
higher-scoring box already found), REVIEWED FALSE (its box contains a not_animal point) or UNREVIEWED
(nobody has looked there). An unreviewed detection is never called a false alarm: it may be an animal
nobody had found. Runs are matched on all three per frame (the review load). Precision is a range:
precision_min counts every unreviewed detection as wrong, precision_max counts every one as right;
duplicates are left out of both.
To score a human the same way, pass their marks as a run: a fixed-size box around each mark, score 1,
AND one empty row for every frame they looked at and marked nothing in. Without those rows only the
frames the human marked are compared, and the human appears to have missed nothing. Only images present in EVERY
detection file are scored, so runs are always compared on the same frames; the report says how many,
and how many reference points fell outside them. Image names must be written the same way in every file.
Requires numpy, pandas.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd


UNREVIEWED, REVIEWED_FALSE, DUPLICATE = 0, 1, 2


def _inside(pts: pd.DataFrame, b, grow: float) -> np.ndarray:
    return ((pts.x >= b.x1 - grow) & (pts.x <= b.x2 + grow) & (pts.y >= b.y1 - grow) & (pts.y <= b.y2 + grow)).values


def match(ref: pd.DataFrame, det: pd.DataFrame, grow: float,
          neg: pd.DataFrame | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """ref = known animals, neg = points reviewed as not an animal.
    Returns (score that found each ref point or -inf, score of each unmatched detection,
    kind of each unmatched detection: UNREVIEWED, REVIEWED_FALSE (contains a neg point) or
    DUPLICATE (contains only animals a higher-scoring box already found))."""
    found = np.full(len(ref), -np.inf)
    fa, kind = [], []
    rpos = {img: g for img, g in ref.reset_index(drop=True).assign(_i=np.arange(len(ref))).groupby("image")}
    npos = {} if neg is None else {img: g for img, g in neg.groupby("image")}
    for img, d in det.sort_values("score", ascending=False).groupby("image", sort=False):
        r, n = rpos.get(img), npos.get(img)
        used = set()
        for _, b in d.iterrows():
            hit, on_animal = None, False
            if r is not None:
                for i in r._i[_inside(r, b, grow)]:
                    on_animal = True
                    if i not in used:
                        hit = i; break
            if hit is None:
                fa.append(b.score)
                kind.append(DUPLICATE if on_animal else
                            REVIEWED_FALSE if n is not None and _inside(n, b, grow).any() else UNREVIEWED)
            else:
                used.add(hit); found[hit] = b.score
    return found, np.asarray(fa, dtype=float), np.asarray(kind, dtype=int)


def curve(found, fa, n_frames, fa_levels, kind=None):
    """Recall at the lowest threshold whose unmatched detections per frame stay <= each level.
    With kind (one per unmatched detection) each level also gets the counts of reviewed-false, unreviewed
    and duplicate detections, and precision as a range: every unreviewed detection wrong .. every one right.
    Duplicates (a second box on an animal already found) are left out of precision."""
    thr = np.unique(np.r_[found[np.isfinite(found)], fa])[::-1]
    out = {}
    for lvl in fa_levels:
        best = (0.0, None)
        for t in thr:
            if (fa >= t).sum() / n_frames > lvl:
                break
            best = (float((found >= t).mean()) if len(found) else 0.0, float(t))
        res = {"recall": round(best[0], 3), "threshold": None if best[1] is None else round(best[1], 3)}
        if kind is not None:
            t = np.inf if best[1] is None else best[1]
            tp = int((found >= t).sum())
            rf, un, du = (int(((fa >= t) & (kind == k)).sum()) for k in (REVIEWED_FALSE, UNREVIEWED, DUPLICATE))
            n = tp + rf + un
            res.update(reviewed_false=rf, unreviewed=un, duplicates=du,
                       precision_min=round(tp / n, 3) if n else None,
                       precision_max=round((tp + un) / n, 3) if n else None)
        out[f"{lvl:g}"] = res
    return out


def close_pairs(ref: pd.DataFrame, grow: float) -> int:
    """Pairs of animal points in one image within grow px of each other in x and y: probably one animal
    entered twice (once per source). Each such pair costs every run a miss."""
    n = 0
    for _, g in ref.groupby("image"):
        x, y = g.x.values, g.y.values
        near = (np.abs(x[:, None] - x[None, :]) <= grow) & (np.abs(y[:, None] - y[None, :]) <= grow)
        n += int((near.sum() - len(g)) // 2)
    return n


SEED = re.compile(r"^(.+)[_-](?:s|seed)\d+$")


def run_names(paths: list[Path]) -> list[str]:
    """File stem names the run; runs whose files share a stem are named folder/stem instead."""
    stems = [p.stem for p in paths]
    names = [f"{p.parent.name}/{p.stem}" if stems.count(p.stem) > 1 else p.stem for p in paths]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        sys.exit(f"detection files with the same name ({', '.join(dup)}): rename them so each run is distinct")
    return names


def recipe_of(name: str) -> str:
    """poly_s1, poly_s2, poly-seed3 are seeds of recipe 'poly'; a name with no seed suffix is its own recipe."""
    m = SEED.match(name)
    return m.group(1) if m else name


def summarise_recipes(runs: dict) -> dict:
    """Mean and range of recall over the seeds of each recipe, per group and false-alarm level."""
    by = {}
    for name in runs:
        by.setdefault(recipe_of(name), []).append(name)
    out = {}
    for recipe, names in by.items():
        res = {"runs": names}
        for g in runs[names[0]]:
            res[g] = {}
            for lvl in runs[names[0]][g]:
                r = [runs[n][g][lvl]["recall"] for n in names]
                res[g][lvl] = {"mean": round(float(np.mean(r)), 3), "min": min(r), "max": max(r)}
        out[recipe] = res
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("reference", type=Path)
    ap.add_argument("dets", type=Path, nargs="+")
    ap.add_argument("--fa", type=float, nargs="+", default=[0.5, 1, 2, 3], help="unmatched detections per frame (reviewed false + unreviewed)")
    ap.add_argument("--grow", type=float, default=8.0)
    ap.add_argument("-o", "--out", type=Path)
    a = ap.parse_args(argv)

    ref = pd.read_csv(a.reference, dtype={"image": str})
    if "group" not in ref:
        ref["group"] = "all"
    status = ref["status"].fillna("animal").astype(str).str.strip().replace("", "animal") if "status" in ref \
        else pd.Series("animal", index=ref.index)
    bad = sorted(set(status) - {"animal", "not_animal"})
    if bad:
        sys.exit(f"reference status must be animal or not_animal (blank = animal); found {', '.join(map(repr, bad))}")
    ref["group"] = ref.group.fillna("ungrouped").astype(str)
    runs = {n: pd.read_csv(p, dtype={"image": str}) for n, p in zip(run_names(a.dets), a.dets)}
    common = set.intersection(*(set(d.image) for d in runs.values()))
    if not common:
        sys.exit("no image appears in every detection file")
    n_all = len(ref)
    on_common = ref.image.isin(common)
    if n_all and not on_common.any():
        sys.exit("no reference image name matches the detection files "
                 f"(reference e.g. {ref.image.iloc[0]!r}, detections e.g. {sorted(common)[0]!r}): "
                 "use the same image naming in both")
    n_animal = int((status == "animal").sum())
    neg = ref[on_common & (status == "not_animal")]
    ref = ref[on_common & (status == "animal")]
    report = {"frames_compared": len(common), "reference_points": ref.group.value_counts().to_dict(),
              "reference_points_outside_compared_frames": n_animal - len(ref),
              "not_animal_points": len(neg), "reference_points_closer_than_grow": close_pairs(ref, a.grow),
              "grow_px": a.grow, "runs": {}}
    for name, d in runs.items():
        d = d[d.image.isin(common)]
        d = d[d.x1.notna()]  # rows with empty boxes only mark a frame as processed
        found, fa, kind = match(ref, d, a.grow, neg)
        res = {"all": curve(found, fa, len(common), a.fa, kind)}
        for g in sorted(set(ref.group) - {"all"}):  # with no group column every point is in "all"
            m = (ref.group == g).values
            res[g] = curve(found[m], fa, len(common), a.fa)
        report["runs"][name] = res
    report["recipes"] = summarise_recipes(report["runs"])
    txt = json.dumps(report, indent=2)
    if a.out:
        a.out.write_text(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
