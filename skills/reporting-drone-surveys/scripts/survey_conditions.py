#!/usr/bin/env python3
"""Survey-condition measures from DJI drone photo metadata and JPEGs: wind and visible-bottom fraction.

  survey_conditions.py wind   META.csv -o OUT/
  survey_conditions.py bottom META.csv IMAGES_DIR -o OUT/ [--workers N]
  survey_conditions.py selftest

Needs numpy, pandas, scipy, opencv-python. No coordinates are read for, or written to, any output
(positions are never used: photo-to-photo motion comes from the reported ground velocity).
"""
import argparse, json, sys, time
from multiprocessing import Pool
from pathlib import Path
import numpy as np
import pandas as pd

G = 9.81
EPILOG = """\
WIND  (wind.json, from the airframe tilt: the thrust tilt needed to hold a ground velocity against drag)
  Model: horizontal thrust acceleration a = k * (v_ground - v_wind). Fitted by least squares per battery and for
  the whole survey, on steady cruise photos only (speed > 3 m/s, lines of >= 30 photos, 3 photos trimmed at each end).
  Batteries/flights are split at gaps > 20 s between photos. Fields:
    speed_ms        wind speed in m/s.            from_deg   direction the wind blows FROM, degrees true (0 = north).
    k_per_s         linear drag coefficient.      rms_ms2    fit residual (m/s^2); ~0.1-0.3 is good.
    n_photos        photos used in the fit.       flight_height_m_median   median RelativeAltitude.
    opposite_line_pairs  fits to two consecutive opposite-heading lines in one battery (heading differs > 150 deg):
                    n, speed median/min/max, direction median/min/max. Agreement between pairs is a self-consistency check.
  Axis conventions: DJI FlightXSpeed/FlightYSpeed (= SpeedX/SpeedY) are NED: X = north, Y = east (m/s). Pitch is
  nose-up positive, roll right-wing-down positive, yaw clockwise from north. Override columns with --vx (north) / --vy (east).
  Caveats: this is the wind AT FLIGHT HEIGHT (e.g. 75 m), not the 10 m wind; it is typically stronger. Validated on one
  flight only, not against a wind station. Needs lines in at least two directions per battery to separate wind from drag.

BOTTOM  (bottom_per_pair.csv, bottom.json: how much of each photo pair still shows matchable seabed texture)
  Consecutive photos on one line (gap < 4 s) are aligned (pose guess from ground velocity, gimbal yaw, altitude,
  refined by ECC affine at 1/8 scale, phase correlation fallback) at 1/4 scale. The photo is cut into 48-px tiles; a
  tile is 'valid' if it is mostly water and glint-free, and 'matched' if its high-passed texture matches the other photo
  with NCC >= 0.5 within +/-12 px. visible_frac = matched / valid tiles (0 = no bottom texture, 1 = all textured).
    method          'ecc' | 'phasecorr' | 'failed' (no alignment found; excluded from the summary, counted in n_failed)
  bottom.json: median, q25, q75 (IQR), share_ge_0.5 (share of pairs with visible_frac >= 0.5), n_pairs, n_failed.
  Caveats: a RELATIVE clarity index (water clarity, depth, sea state, glare and bottom texture all lower it);
  converting to depth or Secchi needs bathymetry. Flat sand also has little texture. Reads JPEGs only (no raw/DNG);
  assumes a nadir-ish camera and DJI DewarpData/CalibratedFocalLength columns (otherwise no lens distortion correction).
"""

# ----------------------------------------------------------------------------- metadata, batteries, lines
def load_meta(path, vx=None, vy=None):
    """Time-sorted per-photo table with batteries, flight lines and ground velocity (vN, vE m/s)."""
    d = pd.read_csv(path)
    tcol = "UTCTimeMrk" if "UTCTimeMrk" in d else "TimeStamp"   # UTCTimeMrk has sub-second precision
    d["t"] = pd.to_datetime(d[tcol])
    d = d.sort_values("t").reset_index(drop=True)
    cx = [c for c in ([vx] if vx else ["FlightXSpeed", "SpeedX"]) if c in d]
    cy = [c for c in ([vy] if vy else ["FlightYSpeed", "SpeedY"]) if c in d]
    if not cx or not cy:
        sys.exit("no ground velocity columns (FlightXSpeed/FlightYSpeed or SpeedX/SpeedY); pass --vx/--vy")
    d["vN"], d["vE"] = d[cx[0]].astype(float), d[cy[0]].astype(float)
    d["gap_s"] = d.t.diff().dt.total_seconds()
    d["battery"] = np.cumsum(np.r_[0, d.gap_s.values[1:] > 20])
    spd, trk = np.hypot(d.vE, d.vN).values, np.degrees(np.arctan2(d.vE, d.vN)).values
    line, cur, ref, prev_b = np.full(len(d), -1), -1, None, -1
    for k in range(len(d)):     # a line = run of cruise-speed photos with a steady track (new if track turns > 25 deg)
        if spd[k] <= 3.0:
            ref = None
            continue
        if ref is None or d.battery[k] != prev_b or abs((trk[k] - ref + 180) % 360 - 180) > 25:
            cur += 1
            ref = trk[k]
        line[k], prev_b = cur, d.battery[k]
    d["line"], d["track"] = line, trk
    sz = d[d.line >= 0].line.value_counts()
    d.loc[d.line.isin(sz[sz < 5].index), "line"] = -1       # drop turn fragments
    ln = d[d.line >= 0].groupby("line").size()
    d["main_line"] = d.line.isin(ln[ln >= 30].index)         # long survey lines (short ones are cross legs)
    return d


# ----------------------------------------------------------------------------- wind
def thrust_accel(d):
    """Horizontal specific force (north, east; m/s^2) from the airframe tilt (pitch, roll, yaw)."""
    th, ph, ps = (np.radians(d["Flight" + a + "Degree"]) for a in ("Pitch", "Roll", "Yaw"))
    zN = np.cos(ph) * np.sin(th) * np.cos(ps) + np.sin(ph) * np.sin(ps)
    zE = np.cos(ph) * np.sin(th) * np.sin(ps) - np.sin(ph) * np.cos(ps)
    zD = np.cos(ph) * np.cos(th)
    return -zN / zD * G, -zE / zD * G


def fit_wind(aN, aE, vN, vE):
    """Least squares for a = k (v - w): unknowns k, k*wE, k*wN. Returns k, (wN, wE), rms."""
    n = len(aN)
    A = np.zeros((2 * n, 3))
    y = np.r_[aE, aN]
    A[:n, 0], A[n:, 0], A[:n, 1], A[n:, 2] = vE, vN, -1, -1
    sol = np.linalg.lstsq(A, y, rcond=None)[0]
    return sol[0], (sol[2] / sol[0], sol[1] / sol[0]), float(np.sqrt(np.mean((A @ sol - y) ** 2)))


def speed_from(w):
    wN, wE = w
    return float(np.hypot(wN, wE)), float((np.degrees(np.arctan2(-wE, -wN)) + 360) % 360)


def wind_summary(g):
    k, w, rms = fit_wind(g.aN.values, g.aE.values, g.vN.values, g.vE.values)
    s, f = speed_from(w)
    out = dict(speed_ms=round(s, 2), from_deg=round(f, 1), k_per_s=round(float(k), 3), rms_ms2=round(rms, 3), n_photos=int(len(g)))
    if "RelativeAltitude" in g:
        out["flight_height_m_median"] = round(float(g.RelativeAltitude.median()), 1)
    return out


def steady_photos(d):
    d = d.copy()
    d["aN"], d["aE"] = thrust_accel(d)
    pos = d.groupby("line").cumcount()
    rev = d[::-1].groupby("line").cumcount()[::-1]
    return d[d.main_line & (pos >= 3) & (rev >= 3)]


def wind_analysis(d):
    S = steady_photos(d)
    res = dict(note="wind at flight height (not 10 m); direction is where the wind blows FROM, degrees true")
    if len(S) < 20 or S.track.round(-1).nunique() < 2:
        sys.exit("not enough steady cruise photos in two or more directions to fit wind")
    res["overall"] = wind_summary(S)
    res["batteries"] = []
    for b, g in S.groupby("battery"):
        if len(g) >= 20 and ((g.track.values[:, None] - g.track.values[None]) % 360 > 60).any():  # needs >1 direction
            res["batteries"].append(dict(battery=int(b), **wind_summary(g)))
    pairs, lines = [], sorted(S.line.unique())
    for a, b in zip(lines[:-1], lines[1:]):
        g = S[S.line.isin([a, b])]
        dtrk = abs((g[g.line == a].track.median() - g[g.line == b].track.median() + 180) % 360 - 180)
        if g.battery.nunique() == 1 and dtrk > 150:
            pairs.append(wind_summary(g))
    if pairs:
        p = pd.DataFrame(pairs)
        # direction summarised circularly around the median-by-vector so 359/1 deg do not split
        ref = float(np.degrees(np.arctan2(np.sin(np.radians(p.from_deg)).mean(), np.cos(np.radians(p.from_deg)).mean())) % 360)
        dev = (p.from_deg - ref + 180) % 360 - 180
        res["opposite_line_pairs"] = dict(
            n=len(p), speed_median=round(float(p.speed_ms.median()), 2), speed_min=round(float(p.speed_ms.min()), 2),
            speed_max=round(float(p.speed_ms.max()), 2), from_deg_median=round((ref + float(dev.median())) % 360, 1),
            from_deg_min=round((ref + float(dev.min())) % 360, 1), from_deg_max=round((ref + float(dev.max())) % 360, 1))
    return res


def cmd_wind(a):
    res = wind_analysis(load_meta(a.meta, a.vx, a.vy))
    out = Path(a.o)
    out.mkdir(parents=True, exist_ok=True)
    (out / "wind.json").write_text(json.dumps(res, indent=2))
    o = res["overall"]
    print(f"overall wind {o['speed_ms']} m/s from {o['from_deg']} deg (rms {o['rms_ms2']}, k {o['k_per_s']}); "
          f"{len(res['batteries'])} batteries; wrote {out / 'wind.json'}")
    return res


# ----------------------------------------------------------------------------- bottom (visible-bottom fraction)
TILE, MARG, NCC_OK, TEX_MIN = 48, 12, 0.5, 3.0   # tile and search margin in px at 1/4 scale; min high-pass std
META = IMGDIR = None


def _init(meta, imgdir, namecol):
    import cv2
    cv2.setNumThreads(1)
    global META, IMGDIR, NAMECOL
    META, IMGDIR, NAMECOL = meta, Path(imgdir), namecol


def camera(r, small_shape):
    """Scaled camera matrix and distortion from DJI DewarpData (fx,fy,cx_off,cy_off,k1,k2,p1,p2,k3) or CalibratedFocalLength."""
    h, w = small_shape
    full_w = float(r["ImageWidth"]) if "ImageWidth" in r and pd.notna(r["ImageWidth"]) else 4.0 * w
    s = w / full_w
    dd = None
    if "DewarpData" in r and isinstance(r["DewarpData"], str):
        dd = [float(x) for x in r["DewarpData"].split(";")[-1].split(",")]
    if dd and len(dd) >= 9:
        fx, fy, cx, cy = dd[0], dd[1], full_w / 2 + dd[2], (h / s) / 2 + dd[3]
        dist = np.array([dd[4], dd[5], dd[6], dd[7], dd[8]])
    else:
        fx = fy = float(r["CalibratedFocalLength"]); cx, cy = full_w / 2, h / s / 2; dist = np.zeros(5)
    return np.array([[fx * s, 0, cx * s], [0, fy * s, cy * s], [0, 0, 1.0]]), dist


def read_small(k):
    """Photo k at 1/4 scale, undistorted; plus glint mask, water mask, valid-pixel mask."""
    import cv2
    im = cv2.imread(str(IMGDIR / Path(str(META[NAMECOL][k])).name), cv2.IMREAD_REDUCED_COLOR_4)
    if im is None:
        return None
    K, dist = camera(META.iloc[k], im.shape[:2])
    m1, m2 = cv2.initUndistortRectifyMap(K, dist, None, K, im.shape[1::-1], cv2.CV_32FC1)
    small = cv2.remap(im, m1, m2, cv2.INTER_LINEAR)
    valid = cv2.erode(cv2.remap(np.full(im.shape[:2], 255, np.uint8), m1, m2, cv2.INTER_NEAREST), np.ones((7, 7), np.uint8)) > 0
    glint = cv2.dilate((small.max(axis=2) >= 240).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    water = (small[..., 0] >= small[..., 2]) & ~glint & valid
    return small, glint, water, valid, K[0, 0]


def hp(g, s=6):
    import cv2
    return g - cv2.GaussianBlur(g, (0, 0), s)


def pair_fraction(k, A, B):
    """Visible-bottom fraction between photos k and k+1: (fraction or nan, method, n_valid_tiles)."""
    import cv2
    ra, rb = META.iloc[k], META.iloc[k + 1]
    (sa, ga, wa, va, f4), (sb, gb, _, vb, _) = A, B
    H = max(0.5 * (ra.RelativeAltitude + rb.RelativeAltitude), 1.0)
    dt = (rb.t - ra.t).total_seconds()
    dN, dE = 0.5 * (ra.vN + rb.vN) * dt, 0.5 * (ra.vE + rb.vE) * dt        # displacement from ground velocity (m)
    psi = np.radians(ra.GimbalYawDegree)                                    # camera heading: image up = forward
    F, R = dE * np.sin(psi) + dN * np.cos(psi), dE * np.cos(psi) - dN * np.sin(psi)
    du, dv = -f4 * R / H, f4 * F / H
    dpsi = np.radians((rb.GimbalYawDegree - ra.GimbalYawDegree + 180) % 360 - 180)
    gra, grb = (cv2.cvtColor(x, cv2.COLOR_BGR2GRAY).astype(np.float32) for x in (sa, sb))
    a8, b8 = (np.clip(cv2.resize(hp(x, 8), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA), -40, 40) for x in (gra, grb))
    m8 = cv2.resize((~ga).astype(np.uint8), (a8.shape[1], a8.shape[0]), interpolation=cv2.INTER_NEAREST)
    c, s_ = np.cos(dpsi), np.sin(dpsi)
    W0 = np.array([[c, -s_, du / 2], [s_, c, dv / 2]], np.float32)
    W, method = W0, "failed"
    try:    # pose guess -> ECC affine at 1/8 scale
        _, W1 = cv2.findTransformECC(a8, b8, W0.copy(), cv2.MOTION_AFFINE,
                                     (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 100, 1e-5), m8, 5)
        if 2 * np.hypot(W1[0, 2] - W0[0, 2], W1[1, 2] - W0[1, 2]) < 40 and abs(W1[0, 0] - 1) < 0.05 and abs(W1[1, 1] - 1) < 0.05:
            W, method = W1, "ecc"
    except cv2.error:
        pass
    if method == "failed":   # fallback: phase correlation for the translation on top of the pose guess
        wf = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        bw8 = cv2.warpAffine(b8, W0, (a8.shape[1], a8.shape[0]), flags=wf)
        vm = cv2.warpAffine(np.ones_like(b8), W0, (a8.shape[1], a8.shape[0]), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP)
        win = cv2.createHanningWindow((a8.shape[1], a8.shape[0]), cv2.CV_32F) * vm
        (px, py), _ = cv2.phaseCorrelate(a8 * vm, bw8, win)
        if np.hypot(px, py) < 20:
            W = W0.copy(); W[0, 2] += px; W[1, 2] += py; method = "phasecorr"
    if method == "failed":
        return np.nan, method, 0
    W = W.copy(); W[:, 2] *= 2
    h, w = gra.shape
    wf = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    wn = cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP
    grbw = cv2.warpAffine(grb, W, (w, h), flags=wf)
    gbw = cv2.warpAffine(gb.astype(np.uint8), W, (w, h), flags=wn) > 0
    valid = cv2.erode(cv2.warpAffine(np.ones_like(grb, np.uint8), W, (w, h), flags=wn), np.ones((3, 3), np.uint8)) > 0
    valid &= va & (cv2.warpAffine(vb.astype(np.uint8), W, (w, h), flags=wn) > 0)
    ha, hb = hp(gra), hp(grbw)
    n_valid = n_match = 0
    for y0 in range(MARG, h - TILE - MARG, TILE):
        for x0 in range(MARG, w - TILE - MARG, TILE):
            ys, xs = slice(y0, y0 + TILE), slice(x0, x0 + TILE)
            ysm, xsm = slice(y0 - MARG, y0 + TILE + MARG), slice(x0 - MARG, x0 + TILE + MARG)
            if not valid[ysm, xsm].all() or wa[ys, xs].mean() < 0.9 or gbw[ysm, xsm].mean() > 0.01:
                continue
            n_valid += 1
            t = ha[ys, xs]
            if t.std() < TEX_MIN:
                continue
            if cv2.minMaxLoc(cv2.matchTemplate(hb[ysm, xsm], t, cv2.TM_CCOEFF_NORMED))[1] >= NCC_OK:
                n_match += 1
    return (n_match / n_valid if n_valid else np.nan), method, n_valid


def _chunk(rng):
    rows, prev = [], None
    for k in range(rng[0], min(rng[1] + 1, len(META))):
        cur = read_small(k)
        if prev is not None and cur is not None:
            frac, method, nv = pair_fraction(k - 1, prev, cur)
            rows.append(dict(image_a=Path(str(META[NAMECOL][k - 1])).name, image_b=Path(str(META[NAMECOL][k])).name,
                             visible_frac=frac, method=method, n_valid_tiles=nv))
        prev = cur
    return rows


def pair_indices(d):
    """Indices k where photos k and k+1 are consecutive on the same line (gap < 4 s)."""
    same = (d.line.values[:-1] >= 0) & (d.line.values[:-1] == d.line.values[1:]) & (d.gap_s.values[1:] < 4)
    return np.nonzero(same)[0]


def cmd_bottom(a):
    d = load_meta(a.meta, a.vx, a.vy)
    namecol = next((c for c in ("NewName", "FileName", "SourceFile") if c in d), None)
    if namecol is None:
        sys.exit("no image-name column (NewName, FileName or SourceFile)")
    ks = pair_indices(d)
    # chunks of consecutive photos; a chunk covers pairs k..k+1 for the pair indices it contains
    runs, start = [], None
    for k in ks:
        if start is None:
            start = prev_k = k
        elif k == prev_k + 1:
            prev_k = k
        else:
            runs.append((start, prev_k + 1)); start = prev_k = k
    if start is not None:
        runs.append((start, prev_k + 1))
    chunks = [(s, min(s + 40, e)) for s, e in runs for s in range(s, e, 40)]
    t0 = time.time()
    with Pool(a.workers, initializer=_init, initargs=(d, a.images, namecol)) as p:
        rows = [r for c in p.map(_chunk, chunks, chunksize=1) for r in c]
    df = pd.DataFrame(rows, columns=["image_a", "image_b", "visible_frac", "method", "n_valid_tiles"])
    out = Path(a.o)
    out.mkdir(parents=True, exist_ok=True)
    df.round(4).to_csv(out / "bottom_per_pair.csv", index=False)
    ok = df[df.method.isin(["ecc", "phasecorr"]) & df.visible_frac.notna()].visible_frac
    res = dict(n_pairs=int(len(ok)), n_failed=int(len(df) - len(ok)),
               median=round(float(ok.median()), 3) if len(ok) else None,
               q25=round(float(ok.quantile(.25)), 3) if len(ok) else None, q75=round(float(ok.quantile(.75)), 3) if len(ok) else None,
               share_ge_0_5=round(float((ok >= 0.5).mean()), 3) if len(ok) else None,
               note="relative clarity index, not depth; see --help")
    (out / "bottom.json").write_text(json.dumps(res, indent=2))
    print(f"{res}  ({time.time() - t0:.0f} s)")
    return res


# ----------------------------------------------------------------------------- selftest
def synthetic_survey(wind_speed=7.0, wind_from=20.0, k=0.26, seed=1):
    """Drone flying 90/270 deg lines (plus cross legs) over several batteries in a known wind with linear drag."""
    rng = np.random.default_rng(seed)
    wN, wE = -wind_speed * np.cos(np.radians(wind_from)), -wind_speed * np.sin(np.radians(wind_from))   # blows toward
    rows, t = [], pd.Timestamp("2023-01-01 06:00:00")
    for b in range(3):
        t += pd.Timedelta(seconds=300)
        for li in range(8):
            hdg = [90, 270, 90, 270, 0, 180, 90, 270][li] + rng.normal(0, 1)
            n = 40 if li < 4 or li > 5 else 35
            for i in range(n + 3):
                cruise = i < n
                v = 6.0 if cruise else 0.0
                vN, vE = v * np.cos(np.radians(hdg)), v * np.sin(np.radians(hdg))
                aN, aE = (k * (vN - wN), k * (vE - wE)) if cruise else (0.0, 0.0)
                z = np.array([-aN, -aE, G]); z /= np.linalg.norm(z)
                psi = np.radians(hdg)
                f, r = z[0] * np.cos(psi) + z[1] * np.sin(psi), z[0] * np.sin(psi) - z[1] * np.cos(psi)
                ph = np.arcsin(r); th = np.arcsin(f / np.cos(ph))
                rows.append(dict(TimeStamp=t, FlightPitchDegree=np.degrees(th) + rng.normal(0, .1),
                                 FlightRollDegree=np.degrees(ph) + rng.normal(0, .1), FlightYawDegree=hdg,
                                 FlightXSpeed=round(vN + rng.normal(0, .1), 1), FlightYSpeed=round(vE + rng.normal(0, .1), 1),
                                 RelativeAltitude=75.0))
                t += pd.Timedelta(seconds=2.5)
    return pd.DataFrame(rows)


def cmd_selftest(_=None):
    import tempfile
    sp, fr = 7.0, 20.0
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "synthetic.csv"
        synthetic_survey(sp, fr).to_csv(p, index=False)
        r = wind_analysis(load_meta(p))
    o = r["overall"]
    ds, dd = abs(o["speed_ms"] - sp), abs((o["from_deg"] - fr + 180) % 360 - 180)
    ok = ds < 0.3 and dd < 10
    print(f"selftest: true {sp} m/s from {fr} deg; recovered {o['speed_ms']} m/s from {o['from_deg']} deg, k {o['k_per_s']}; "
          f"{len(r['batteries'])} batteries: {'PASS' if ok else 'FAIL'}")
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn, imgs in (("wind", cmd_wind, False), ("bottom", cmd_bottom, True), ("selftest", cmd_selftest, None)):
        s = sub.add_parser(name, help=fn.__doc__, epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
        s.set_defaults(fn=fn)
        if imgs is None:
            continue
        s.add_argument("meta", help="per-photo metadata CSV (TimeStamp or UTCTimeMrk, Flight*Degree, ground speed, RelativeAltitude)")
        if imgs:
            s.add_argument("images", help="folder with the JPEGs named in the CSV (NewName, FileName or SourceFile column)")
            s.add_argument("--workers", type=int, default=8)
        s.add_argument("-o", required=True, help="output folder")
        s.add_argument("--vx", help="north ground-speed column (default FlightXSpeed, else SpeedX)")
        s.add_argument("--vy", help="east ground-speed column (default FlightYSpeed, else SpeedY)")
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
