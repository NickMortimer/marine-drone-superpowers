#!/usr/bin/env python3
"""Ground sample distance (GSD) and the size of an animal in pixels, for nadir drone survey photos.

    python gsd.py --height 30 --dh 7 --fx 3700 --animal 0.5 1.0 [--tile 624]
    python gsd.py --height 30 --focal-mm 8.8 --sensor-mm 13.2 --image-width 5472 --animal 0.8
    python gsd.py --pose-csv pose.csv --animal 0.5 1.0               # GSD and animal size per flight

GSD (metres per pixel) = height above the water / focal length in pixels.
Animal size in pixels  = body length / GSD.

--height is the camera's height ABOVE THE WATER. The altitude a drone records is usually relative to
its take-off point; add the correction with --dh (the direct-georeferencing skill shows how to find it).
--animal is body length in metres: one value, or smallest and largest.
--pose-csv is the table `georef.py pose` writes (columns image, fx, and h or h_rel; flight if present).
If the table has a column h (georef.py writes h = h_rel + its own --dh) it is used as it is and --dh here is
refused; check that h already holds the corrected height. Without h, height is h_rel + --dh.

Prints JSON: gsd_cm, animal_px_min/max, tile_m (ground width of one tile) and min_overlap_px (tiles must
overlap by at least the largest animal, so every animal is whole in at least one tile).
A tilted camera has a GSD that changes across the frame; this script assumes the camera looks straight down.
Requires numpy, pandas.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def fx_from_sensor(focal_mm: float, sensor_width_mm: float, image_width_px: int) -> float:
    """Focal length in pixels from lens focal length, sensor width and image width."""
    if min(focal_mm, sensor_width_mm, image_width_px) <= 0:
        raise ValueError("focal length, sensor width and image width must be greater than zero")
    return focal_mm * image_width_px / sensor_width_mm


def gsd_m(height_m: float, fx_px: float) -> float:
    """Metres on the water per pixel, straight below the camera."""
    if not height_m > 0:
        raise ValueError(f"height above the water must be greater than zero (got {height_m})")
    if not fx_px > 0:
        raise ValueError(f"focal length in pixels must be greater than zero (got {fx_px})")
    return height_m / fx_px


def summary(height_m: float, fx_px: float, animal_m: tuple[float, float], tile_px: int) -> dict:
    g = gsd_m(height_m, fx_px)
    lo, hi = sorted(animal_m)
    px_max = int(round(hi / g))
    return {"gsd_cm": round(g * 100, 2), "animal_px_min": int(round(lo / g)), "animal_px_max": px_max,
            "tile_m": round(tile_px * g, 2), "min_overlap_px": px_max}


def pose_summary(pose: pd.DataFrame, dh: float = 0.0) -> pd.DataFrame:
    """GSD per flight: photos, median height, median / smallest / largest GSD in cm."""
    if "fx" not in pose or not ({"h", "h_rel"} & set(pose.columns)):
        raise ValueError("pose table needs columns fx and h (or h_rel)")
    if "h" in pose and dh:
        raise ValueError("the pose table already has a column h (height used for projection), so --dh would be "
                         "ignored: drop --dh if h is already corrected, or remove the h column to use h_rel + --dh")
    h = pose["h"] if "h" in pose else pose["h_rel"] + dh
    if not ((h > 0).all() and (pose["fx"] > 0).all()):
        raise ValueError("pose table has a height or focal length that is not greater than zero")
    t = pd.DataFrame({"flight": pose["flight"] if "flight" in pose else 0, "h": h, "gsd_cm": h / pose["fx"] * 100})
    out = t.groupby("flight").agg(photos=("h", "size"), h_median=("h", "median"), gsd_cm_median=("gsd_cm", "median"),
                                  gsd_cm_min=("gsd_cm", "min"), gsd_cm_max=("gsd_cm", "max")).reset_index()
    return out.round({"h_median": 2, "gsd_cm_median": 3, "gsd_cm_min": 3, "gsd_cm_max": 3})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--height", type=float, help="recorded height in metres (add --dh to get height above the water)")
    ap.add_argument("--dh", type=float, default=0.0, help="metres added to the recorded height")
    ap.add_argument("--fx", type=float, help="focal length in pixels")
    ap.add_argument("--focal-mm", type=float)
    ap.add_argument("--sensor-mm", type=float, help="sensor width in mm")
    ap.add_argument("--image-width", type=int, help="image width in pixels")
    ap.add_argument("--pose-csv", type=Path)
    ap.add_argument("--animal", type=float, nargs="+", required=True, help="body length in metres: one value or min max")
    ap.add_argument("--tile", type=int, default=624, help="tile size in pixels")
    a = ap.parse_args(argv)
    if len(a.animal) > 2:
        ap.error("--animal takes one or two values")
    animal = (min(a.animal), max(a.animal))
    try:
        if a.pose_csv is not None:
            t = pose_summary(pd.read_csv(a.pose_csv), a.dh)
            out = {"flights": json.loads(t.to_json(orient="records")),
                   "animal_px": {str(r.flight): [int(round(animal[0] / (r.gsd_cm_max / 100))),
                                                 int(round(animal[1] / (r.gsd_cm_min / 100)))]
                                 for r in t.itertuples()}}
        else:
            if a.height is None:
                ap.error("give --height or --pose-csv")
            if a.fx is None:
                if None in (a.focal_mm, a.sensor_mm, a.image_width):
                    ap.error("give --fx, or all of --focal-mm --sensor-mm --image-width")
                a.fx = fx_from_sensor(a.focal_mm, a.sensor_mm, a.image_width)
            out = summary(a.height + a.dh, a.fx, animal, a.tile)
    except ValueError as e:
        sys.exit(str(e))
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
