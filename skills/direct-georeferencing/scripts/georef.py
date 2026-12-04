#!/usr/bin/env python3
"""Direct georeferencing: pixel positions in drone photos -> ground coordinates, for any drone.

Projects each (image, u, v) onto a flat plane (water or flat ground) using the camera pose of each photo:
position, height above the plane, heading, tilt, roll, and the camera's focal length / optical centre / distortion.
No ground control, no photogrammetry.

Pose sources (pick one):
  --source dji     DJI drone-dji XMP (Phantom 4 RTK tested; most DJI enterprise/mapping cameras write the same tags)
  --pose-csv FILE  a pose table you build for any other drone (see POSE_COLUMNS below / SKILL.md)

Commands:
  python georef.py inspect PHOTO.JPG                          # what position/orientation/calibration tags exist?
  python georef.py pose --images DIR --source dji -o pose.csv # write the pose table (check it, edit it, reuse it)
  python georef.py project detections.csv --images DIR --source dji -o positions.csv [--dh 7.0]
  python georef.py project detections.csv --pose-csv pose.csv -o positions.csv

detections.csv: columns image, u, v (pixel x right, y down, full-resolution image). Extra columns are kept.
Output adds easting, northing (metres, in --crs), crs, h (projection height used), flight, line, time,
cam_easting, cam_northing (camera position, for grouping and the height check).
Requires numpy, pandas, pyproj, Pillow.
"""
from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import CRS, Transformer

# Pose table: one row per photo. Required: image, lat, lon, h_rel (camera height above the plane, or a height that
# --dh / --ellipsoid will correct), yaw (deg clockwise from north, direction the image top faces), tilt (deg from
# straight down, + = optical axis forward/toward image top), fx, fy (focal length in pixels).
# Optional: roll (deg, + = optical axis swings toward image right; 0 for gimbals), cx, cy (optical centre px;
# default image centre), width, height (px), k1, k2, k3 (OpenCV radial distortion), time.
POSE_COLUMNS = ["image", "time", "lat", "lon", "h_rel", "yaw", "tilt", "roll", "fx", "fy", "cx", "cy",
                "width", "height", "k1", "k2", "k3"]


# ---------------------------------------------------------------- reading tags
def read_tags(path: Path) -> dict:
    """All XMP attributes/elements as 'ns:Key' -> str, plus EXIF fields (prefixed 'EXIF:') read with Pillow."""
    from PIL import Image, ExifTags
    head = path.open("rb").read(1 << 20)
    tags: dict = {}
    s, e = head.find(b"<x:xmpmeta"), head.find(b"</x:xmpmeta>")
    if s >= 0 and e > s:
        xmp = head[s:e].decode("utf-8", "replace")
        tags.update({k: v for k, v in re.findall(r'\s([\w-]+:[\w-]+)="([^"]*)"', xmp)})
        tags.update({k: v for k, v in re.findall(r"<([\w-]+:[\w-]+)>([^<]*)</\1>", xmp)})
    with Image.open(path) as im:
        tags["EXIF:ImageWidth"], tags["EXIF:ImageHeight"] = im.size
        ex = im.getexif()
        for k, v in {**ex, **ex.get_ifd(0x8769)}.items():          # IFD0 + Exif IFD
            tags["EXIF:" + ExifTags.TAGS.get(k, str(k))] = v
        for k, v in ex.get_ifd(0x8825).items():                    # GPS IFD
            tags["EXIF:" + ExifTags.GPSTAGS.get(k, str(k))] = v
    return tags


def _dms(v, ref) -> float:
    d = float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600
    return -d if str(ref).upper() in ("S", "W") else d


def exif_basics(t: dict) -> dict:
    """Vendor-neutral EXIF: GPS lat/lon/alt, capture time, image size, focal length in pixels (when derivable)."""
    out = {"width": t.get("EXIF:ImageWidth"), "height": t.get("EXIF:ImageHeight")}
    if "EXIF:GPSLatitude" in t:
        out["lat"] = _dms(t["EXIF:GPSLatitude"], t.get("EXIF:GPSLatitudeRef", "N"))
        out["lon"] = _dms(t["EXIF:GPSLongitude"], t.get("EXIF:GPSLongitudeRef", "E"))
    if "EXIF:GPSAltitude" in t:
        out["gps_alt"] = float(t["EXIF:GPSAltitude"]) * (-1 if t.get("EXIF:GPSAltitudeRef") in (1, b"\x01") else 1)
    dt = t.get("EXIF:DateTimeOriginal") or t.get("EXIF:DateTime")
    if dt:
        out["time"] = str(dt).replace(":", "-", 2)
    out["fx_exif"] = focal_px_from_exif(t)
    return out


def focal_px_from_exif(t: dict):
    """Focal length in pixels from standard EXIF: FocalLength (mm) x FocalPlaneXResolution, else the 35 mm
    equivalent (defined on the 43.27 mm diagonal). Approximate: prefer a calibration when you have one."""
    w, h = t.get("EXIF:ImageWidth"), t.get("EXIF:ImageHeight")
    f = t.get("EXIF:FocalLength")
    res, unit = t.get("EXIF:FocalPlaneXResolution"), t.get("EXIF:FocalPlaneResolutionUnit")
    if f and res and unit in (2, 3, 4):
        per_mm = float(res) / {2: 25.4, 3: 10.0, 4: 1.0}[unit]
        return float(f) * per_mm
    f35 = t.get("EXIF:FocalLengthIn35mmFilm")
    if f35 and w and h:
        return float(f35) * math.hypot(w, h) / 43.27
    return None


def dji_pose(path: Path) -> dict:
    """DJI drone-dji XMP -> pose row. Tested on Phantom 4 RTK; other DJI cameras writing these tags work the same."""
    t = read_tags(path)
    g = lambda k: t.get("drone-dji:" + k)
    need = ["RelativeAltitude", "GimbalYawDegree", "GimbalPitchDegree"]
    if any(g(k) is None for k in need):
        raise ValueError(f"{path.name}: missing DJI XMP {[k for k in need if g(k) is None]} (try `inspect`)")
    b = exif_basics(t)
    lat = float(g("GpsLatitude") or b.get("lat"))
    lon = float(g("GpsLongitude") or g("GpsLongtitude") or b.get("lon"))   # DJI misspells it on many models
    row = dict(image=path.name, time=b.get("time"), lat=lat, lon=lon, h_rel=float(g("RelativeAltitude")),
               yaw=float(g("GimbalYawDegree")), tilt=90.0 + float(g("GimbalPitchDegree")),
               roll=float(g("GimbalRollDegree") or 0.0), width=b["width"], height=b["height"])
    f = float(g("CalibratedFocalLength") or b["fx_exif"] or "nan")
    cx = float(g("CalibratedOpticalCenterX") or b["width"] / 2)
    cy = float(g("CalibratedOpticalCenterY") or b["height"] / 2)
    fx = fy = f; k1 = k2 = k3 = 0.0
    if g("DewarpData"):
        # "<date>;fx,fy,cx_offset,cy_offset,k1,k2,p1,p2,k3": cx/cy are offsets added to the calibrated centre
        v = [float(x) for x in g("DewarpData").split(";")[-1].split(",")]
        fx, fy, cx, cy, k1, k2, k3 = v[0], v[1], cx + v[2], cy + v[3], v[4], v[5], v[8]
    row.update(fx=fx, fy=fy, cx=cx, cy=cy, k1=k1, k2=k2, k3=k3)
    return row


def pose_table(images: Path | None, source: str | None, pose_csv: Path | None, names=None) -> pd.DataFrame:
    if pose_csv is not None:
        t = pd.read_csv(pose_csv)
        missing = [c for c in ("image", "lat", "lon", "h_rel", "yaw", "tilt", "fx") if c not in t.columns]
        if missing:
            sys.exit(f"pose CSV lacks columns {missing}")
        if names is not None:
            t = t[t.image.isin(set(names))]
    else:
        if source != "dji":
            sys.exit("no pose source: use --source dji or --pose-csv (run `inspect` on a photo to see its tags)")
        paths = [images / n for n in names] if names is not None else sorted(
            p for p in images.iterdir() if p.suffix.lower() in (".jpg", ".jpeg"))
        t = pd.DataFrame([dji_pose(p) for p in paths])
    for c, d in (("roll", 0.0), ("k1", 0.0), ("k2", 0.0), ("k3", 0.0)):
        t[c] = t[c].fillna(d) if c in t else d
    if "fy" not in t:
        t["fy"] = t.fx
    for c, wc in (("cx", "width"), ("cy", "height")):
        if c not in t or t[c].isna().any():
            if wc not in t or t[wc].isna().any():
                sys.exit(f"pose needs {c} or {wc} (image size) to place the optical centre")
            t[c] = t[c].fillna(t[wc] / 2) if c in t else t[wc] / 2
    t["time"] = pd.to_datetime(t["time"], errors="coerce") if "time" in t else pd.NaT
    return t.sort_values(["time", "image"]).reset_index(drop=True)


# ---------------------------------------------------------------- flights, lines, plane height
def auto_crs(lat: float, lon: float) -> CRS:
    """WGS84 / UTM zone of the flight. Pass --crs (e.g. a national grid) to choose."""
    zone = int((lon + 180) // 6) + 1
    return CRS.from_epsg((32700 if lat < 0 else 32600) + zone)


def add_flights_and_lines(t: pd.DataFrame, gap_s: float = 60.0) -> pd.DataFrame:
    """flight = break where photos are > gap_s apart (or in file order without times);
    line = straight run in one direction within a flight."""
    dt = t.time.diff().dt.total_seconds().fillna(0).values if t.time.notna().all() else np.zeros(len(t))
    t["flight"] = np.cumsum(dt > gap_s)
    if len(t) < 3:
        t["line"] = 0
        return t
    v = np.c_[np.gradient(t.cam_e.values), np.gradient(t.cam_n.values)]
    # Direction-free axis = axial mean (headings near 0 and 180 agree; a plain median of angles % 180
    # splits north-south lines). Hover steps (no movement) carry no heading and keep the previous direction.
    moved = np.hypot(v[:, 0], v[:, 1]) > 0
    th = np.arctan2(v[moved, 0], v[moved, 1])
    ax = 0.5 * np.arctan2(np.sin(2 * th).sum(), np.cos(2 * th).sum()) if moved.any() else 0.0
    d = np.sign(v @ np.array([np.sin(ax), np.cos(ax)]))
    d = pd.Series(np.where(d == 0, np.nan, d)).ffill().bfill().fillna(1).values
    t["line"] = np.cumsum(np.r_[0, (d[1:] != d[:-1]) | (dt[1:] > 8)])
    return t


def dh_from_ellipsoid(t: pd.DataFrame, ell: pd.DataFrame, target_crs: str, water: float) -> pd.Series:
    """Per-flight correction from GNSS ellipsoid heights: convert to a vertical datum (target_crs, a compound CRS
    with a geoid model, e.g. EPSG:9463 GDA2020+AHD in Australia), subtract the water level in that datum,
    and average (that - h_rel) per flight. Per-photo GNSS heights are noisy; the barometric bias is ~constant."""
    from pyproj import network, transformer
    network.set_network_enabled(True)          # fetches geoid grids on first use
    tr = transformer.TransformerGroup("EPSG:4979", target_crs, always_xy=True).transformers[0]
    m = t.merge(ell[["image", "ellipsoid_h"]], on="image", how="left")
    if m.ellipsoid_h.isna().all():
        raise ValueError("no ellipsoid heights matched the images (columns: image, ellipsoid_h)")
    m["z"] = tr.transform(m.lon.values, m.lat.values, m.ellipsoid_h.values)[2]
    per = m.groupby("flight").apply(lambda g: (g.z - water).mean() - g.h_rel[g.z.notna()].mean(),
                                    include_groups=False)
    return t.flight.map(per)


# ---------------------------------------------------------------- the projection
def undistort(xd, yd, k1, k2, k3, iters=30):
    """Invert r_d = r (1 + k1 r^2 + k2 r^4 + k3 r^6) by Newton steps (normalised image coordinates)."""
    rd = np.hypot(xd, yd); r = rd.copy()
    for _ in range(iters):
        f = r * (1 + k1 * r**2 + k2 * r**4 + k3 * r**6) - rd
        df = 1 + 3 * k1 * r**2 + 5 * k2 * r**4 + 7 * k3 * r**6
        r = r - f / np.where(np.abs(df) < 1e-6, 1e-6, df)
    s = np.where(rd > 0, r / np.where(rd > 0, rd, 1), 1)
    return xd * s, yd * s


def project(u, v, p: pd.DataFrame, h):
    """Pixel (u right, v down) -> (east, north) offsets from the camera on a plane h metres below it.

    Ray in a nadir camera (forward, right, down) = (-y, x, 1); roll about the forward axis, then tilt about the
    right axis, then heading. With roll = 0 this is the plain tilt-and-yaw model."""
    x = (u - p.cx.values) / p.fx.values
    y = (v - p.cy.values) / p.fy.values
    x, y = undistort(x, y, p.k1.values, p.k2.values, p.k3.values)
    r, t = np.radians(p.roll.values), np.radians(p.tilt.values)
    F0, R0, D0 = -y, x * np.cos(r) + np.sin(r), -x * np.sin(r) + np.cos(r)      # roll: + swings axis right
    F, R, D = F0 * np.cos(t) + D0 * np.sin(t), R0, -F0 * np.sin(t) + D0 * np.cos(t)  # tilt: + swings axis forward
    if np.any(D <= 0):
        raise ValueError("some rays point at or above the horizon; check tilt/roll conventions")
    Fm, Rm = h * F / D, h * R / D
    psi = np.radians(p.yaw.values)              # heading of the image top, degrees clockwise from north
    return Fm * np.sin(psi) + Rm * np.cos(psi), Fm * np.cos(psi) - Rm * np.sin(psi)


# ---------------------------------------------------------------- CLI
def prepare(a, names=None) -> pd.DataFrame:
    t = pose_table(a.images, a.source, a.pose_csv, names)
    crs = CRS.from_user_input(a.crs) if a.crs else auto_crs(t.lat.median(), t.lon.median())
    t["cam_e"], t["cam_n"] = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(t.lon.values, t.lat.values)
    t = add_flights_and_lines(t)
    t["dh"] = (dh_from_ellipsoid(t, pd.read_csv(a.ellipsoid), a.vertical_crs, a.water_level)
               if a.ellipsoid else a.dh)
    t["h"] = t.h_rel + t.dh
    t["crs"] = crs.to_string()
    return t


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("inspect", help="list a photo's position / orientation / calibration tags")
    pi.add_argument("photo", type=Path)
    for name in ("pose", "project"):
        p = sub.add_parser(name)
        if name == "project":
            p.add_argument("detections", type=Path)
        p.add_argument("--images", type=Path)
        p.add_argument("--source", choices=["dji"])
        p.add_argument("--pose-csv", type=Path)
        p.add_argument("-o", "--out", type=Path, default=Path(f"{'positions' if name == 'project' else 'pose'}.csv"))
        p.add_argument("--crs", help="output CRS (default: WGS84 UTM zone of the flight)")
        p.add_argument("--dh", type=float, default=0.0, help="metres added to h_rel for every photo")
        p.add_argument("--ellipsoid", type=Path, help="CSV image,ellipsoid_h -> per-flight dh")
        p.add_argument("--vertical-crs", default="EPSG:9463",
                       help="compound CRS with the geoid for --ellipsoid (default EPSG:9463 = GDA2020 + AHD)")
        p.add_argument("--water-level", type=float, default=0.0, help="water/ground level in that vertical datum")
    a = ap.parse_args(argv)

    if a.cmd == "inspect":
        t = read_tags(a.photo)
        pat = re.compile(r"(lat|lon|alt|gps|yaw|pitch|roll|heading|kappa|omega|phi|gimbal|focal|optical|"
                         r"calib|dewarp|principal|distort|width|height|date|time)", re.I)
        for k in sorted(t):
            if pat.search(k):
                print(f"{k} = {t[k]}")
        b = exif_basics(t)
        print(f"\n# focal length from EXIF (approx.): {b['fx_exif']} px")
        return 0

    if a.images is None and a.pose_csv is None:
        sys.exit("give --images (with --source) or --pose-csv")
    if a.cmd == "pose":
        t = prepare(a); t.to_csv(a.out, index=False); print(f"pose for {len(t)} photos -> {a.out}"); return 0

    det = pd.read_csv(a.detections)
    if not {"image", "u", "v"} <= set(det.columns):
        sys.exit("detections need columns image, u, v")
    t = prepare(a, names=sorted(det.image.unique()) if a.pose_csv is None else None)
    m = det.merge(t, on="image", how="left")
    lost = int(m.h.isna().sum())
    if lost:
        print(f"warning: {lost} detections have no pose", file=sys.stderr)
    ok = m.h.notna().values
    m["easting"] = np.nan; m["northing"] = np.nan
    de, dn = project(m.u.values[ok].astype(float), m.v.values[ok].astype(float), m[ok], m.h.values[ok])
    m.loc[ok, "easting"], m.loc[ok, "northing"] = m.cam_e[ok] + de, m.cam_n[ok] + dn
    m = m.rename(columns={"cam_e": "cam_easting", "cam_n": "cam_northing"})
    keep = list(det.columns) + ["easting", "northing", "crs", "h", "flight", "line"]
    keep += [c for c in ("time", "cam_easting", "cam_northing") if c in m.columns and c not in keep]
    m[keep].to_csv(a.out, index=False)
    print(f"{ok.sum()} positions -> {a.out} ({t.crs.iloc[0]}); per-flight dh: "
          + ", ".join(f"{k}: {v:+.2f} m" for k, v in t.groupby('flight').dh.first().items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
