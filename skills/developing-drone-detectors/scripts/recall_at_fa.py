#!/usr/bin/env python3
"""Compare detector runs on a held-out survey: recall at matched false-alarm rates, per group.

    python recall_at_fa.py reference.csv dets_a.csv dets_b.csv ... [--fa 0.5 1 2 3] [--grow 8] [-o report.json]

reference.csv: image, x, y, group          one row per marked animal (point, full-res pixels);
                                           group = subgroup to report (e.g. deep/surface); optional
dets_*.csv:    image, x1, y1, x2, y2, score  one row per detection; the file stem names the run.
               Write every frame the run processed: a frame with no detections gets one row with
               empty x1..score, otherwise it can't be told apart from a frame the run never reached.

A reference point is found when an unused detection box, grown by --grow px on each side, contains it
(highest score first). Detections that find nothing are false alarms. Only images present in EVERY
detection file are scored, so runs are always compared on the same frames; the report says how many.
Requires numpy, pandas.
"""
from __future__ import annotations

import argparse
import json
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
        out[str(lvl)] = {"recall": round(best[0], 3), "threshold": None if best[1] is None else round(best[1], 3)}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("reference", type=Path)
    ap.add_argument("dets", type=Path, nargs="+")
    ap.add_argument("--fa", type=float, nargs="+", default=[0.5, 1, 2, 3], help="false alarms per frame")
    ap.add_argument("--grow", type=float, default=8.0)
    ap.add_argument("-o", "--out", type=Path)
    a = ap.parse_args(argv)

    ref = pd.read_csv(a.reference)
    if "group" not in ref:
        ref["group"] = "all"
    runs = {p.stem: pd.read_csv(p) for p in a.dets}
    common = set.intersection(*(set(d.image) for d in runs.values()))
    if not common:
        sys.exit("no image appears in every detection file")
    ref = ref[ref.image.isin(common)]
    report = {"frames_compared": len(common), "reference_points": ref.group.value_counts().to_dict(),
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
    txt = json.dumps(report, indent=2)
    if a.out:
        a.out.write_text(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
