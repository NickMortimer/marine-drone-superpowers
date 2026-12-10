#!/usr/bin/env python3
"""Compare detector runs on a held-out survey: recall at matched false-alarm rates, per group.

    python recall_at_fa.py reference.csv dets_a.csv dets_b.csv ... [--fa 0.5 1 2 3] [--grow 8] [-o report.json]

reference.csv: image, x, y, group          one row per marked animal (point, full-res pixels);
                                           group = subgroup to report (e.g. deep/surface); optional
dets_*.csv:    image, x1, y1, x2, y2, score  one row per detection; the file stem names the run
               (folder/stem when two files share a stem). Runs named <recipe>_s1, <recipe>_s2 ...
               are seeds of one recipe: the report gives mean, min and max recall per recipe.
               Write every frame the run processed: a frame with no detections gets one row with
               empty x1..score, otherwise it can't be told apart from a frame the run never reached.

A reference point is found when an unused detection box, grown by --grow px on each side, contains it
(highest score first). Detections that find nothing are false alarms. Only images present in EVERY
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


def match(ref: pd.DataFrame, det: pd.DataFrame, grow: float) -> tuple[np.ndarray, np.ndarray]:
    """Returns (score that found each ref point or -inf, score of each unmatched detection)."""
    found = np.full(len(ref), -np.inf)
    fa = []
    rpos = {img: g for img, g in ref.reset_index(drop=True).assign(_i=np.arange(len(ref))).groupby("image")}
    for img, d in det.sort_values("score", ascending=False).groupby("image", sort=False):
        r = rpos.get(img)
        used = set()
        for _, b in d.iterrows():
            hit = None
            if r is not None:
                inside = ((r.x >= b.x1 - grow) & (r.x <= b.x2 + grow) & (r.y >= b.y1 - grow) & (r.y <= b.y2 + grow))
                for i in r._i[inside.values]:
                    if i not in used:
                        hit = i; break
            if hit is None:
                fa.append(b.score)
            else:
                used.add(hit); found[hit] = b.score
    return found, np.asarray(fa)


def curve(found, fa, n_frames, fa_levels):
    """Recall at the lowest threshold whose false alarms per frame stay <= each level."""
    thr = np.unique(np.r_[found[np.isfinite(found)], fa])[::-1]
    out = {}
    for lvl in fa_levels:
        best = (0.0, None)
        for t in thr:
            if (fa >= t).sum() / n_frames > lvl:
                break
            best = (float((found >= t).mean()) if len(found) else 0.0, float(t))
        out[f"{lvl:g}"] = {"recall": round(best[0], 3), "threshold": None if best[1] is None else round(best[1], 3)}
    return out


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
    ap.add_argument("--fa", type=float, nargs="+", default=[0.5, 1, 2, 3], help="false alarms per frame")
    ap.add_argument("--grow", type=float, default=8.0)
    ap.add_argument("-o", "--out", type=Path)
    a = ap.parse_args(argv)

    ref = pd.read_csv(a.reference, dtype={"image": str})
    if "group" not in ref:
        ref["group"] = "all"
    ref["group"] = ref.group.fillna("ungrouped").astype(str)
    runs = {n: pd.read_csv(p, dtype={"image": str}) for n, p in zip(run_names(a.dets), a.dets)}
    common = set.intersection(*(set(d.image) for d in runs.values()))
    if not common:
        sys.exit("no image appears in every detection file")
    n_ref = len(ref)
    ref = ref[ref.image.isin(common)]
    if n_ref and ref.empty:
        sys.exit("no reference image name matches the detection files "
                 f"(reference e.g. {pd.read_csv(a.reference, dtype={'image': str}).image.iloc[0]!r}, "
                 f"detections e.g. {sorted(common)[0]!r}): use the same image naming in both")
    report = {"frames_compared": len(common), "reference_points": ref.group.value_counts().to_dict(),
              "reference_points_outside_compared_frames": n_ref - len(ref),
              "grow_px": a.grow, "runs": {}}
    for name, d in runs.items():
        d = d[d.image.isin(common)]
        d = d[d.x1.notna()]  # rows with empty boxes only mark a frame as processed
        found, fa = match(ref, d, a.grow)
        res = {"all": curve(found, fa, len(common), a.fa)}
        for g in sorted(ref.group.unique()):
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
