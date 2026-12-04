---
name: direct-georeferencing
description: Turn pixel positions of objects (animals, debris, vessels, plants, any detection or hand mark) in drone photos from any drone (DJI, Autel, Parrot, Skydio, senseFly, MicaSense, fixed-wing or multirotor) into ground coordinates using only each photo's camera pose (GNSS position, height, heading, tilt, roll, lens calibration) — no ground control points, no orthomosaic. Use it whenever someone wants to map, count, deduplicate or match detections across overlapping drone photos, asks "where is this object on the ground", needs positions for a survey report, wonders why the same animal appears to move between frames, needs to read pose from EXIF/XMP or flight logs, or has to fix projection height (barometric vs GNSS, geoid, tide). Also use for checking or debugging an existing georeferencing pipeline.
---

# Direct georeferencing of objects in drone photos

Each drone photo is a pinhole camera with a known position and pointing direction. Cast a ray from the camera
through the object's pixel and intersect it with a flat plane (the water surface, or flat ground) at a known
height below the camera. The intersection is the object's ground position. For near-nadir survey photos this is
accurate to a few metres: enough to link the same animal across overlapping frames and to count unique animals,
provided the **pose conventions** and the **height** are right. Those two are where almost all errors come from.

`scripts/georef.py` implements everything below. It has a tested reader for DJI photos and takes a **pose table**
(CSV) for any other drone, so the projection code is the same for every platform. Read it before writing new code.

## When it works, and when it doesn't

Works well: nadir or near-nadir photos (within ~10–15° of straight down), flat surface (sea, lake, beach, flat
paddock), objects on or near that surface, a known camera calibration (or a decent EXIF focal length).

Be careful or use photogrammetry instead: oblique photos (errors grow fast with tilt), terrain with relief, objects
well above the plane (trees, masts), rolling-shutter cameras on fast fixed-wing platforms, photos whose pose can't
be matched to a timestamp.

## Step 1: find the pose for each photo

You need, per photo: camera position (lat/lon), height above the plane, heading of the image top, tilt from
nadir, roll, focal length in pixels, optical centre, and ideally radial distortion. Run
`python scripts/georef.py inspect PHOTO.JPG` to list what a photo carries, then pick a route:

| Platform / source | Where the pose is | Route |
|---|---|---|
| DJI (Phantom 4 RTK tested; enterprise/mapping cameras write the same `drone-dji:` XMP) | `GimbalYawDegree`, `GimbalPitchDegree` (−90 = nadir), `GimbalRollDegree`, `RelativeAltitude`, `CalibratedFocalLength`, `CalibratedOpticalCenterX/Y`, `DewarpData` | `--source dji` |
| Cameras writing Pix4D-style `Camera:Yaw/Pitch/Roll` XMP (common on multispectral and mapping cameras) | XMP `Camera:` namespace + EXIF GPS | build a pose table; **verify the pitch and yaw conventions** (Step 3) |
| Other vendors' XMP (Autel, Parrot, Skydio, …) | vendor namespace (look for yaw/pitch/roll, relative altitude, calibration) | build a pose table; verify conventions |
| Flight log / autopilot (ArduPilot/PX4 camera-trigger messages, vendor CSV logs) | per-trigger position, altitude, attitude; match to photos by time or trigger count | build a pose table; check the time offset |
| Photogrammetry export (Metashape, Pix4D, ODM camera positions) | per-photo position and orientation (often omega/phi/kappa) | convert to yaw/tilt/roll, build a pose table |

### The pose table (any drone)

CSV, one row per photo. `python scripts/georef.py pose --images DIR --source dji -o pose.csv` writes one for DJI so
you can see a filled example.

| column | meaning |
|---|---|
| `image` | file name, as in the detections |
| `lat`, `lon` | camera position, decimal degrees (WGS84/ITRF-aligned) |
| `h_rel` | camera height above the plane, or a height that `--dh`/`--ellipsoid` will correct (e.g. barometric height above take-off) |
| `yaw` | degrees clockwise from north that the **top of the image** faces (camera/gimbal heading, not airframe heading on a gimbal) |
| `tilt` | degrees from straight down; + = optical axis tilted toward the image top. DJI: 90 + GimbalPitchDegree |
| `roll` | optional; degrees, + = optical axis swings toward the image right. ~0 on a gimbal; matters on fixed cameras (fixed-wing) |
| `fx`, `fy` | focal length in pixels (`fy` defaults to `fx`) |
| `cx`, `cy` | optional optical centre in pixels (default: image centre from `width`, `height`) |
| `width`, `height` | image size in pixels (needed if `cx`/`cy` missing) |
| `k1`, `k2`, `k3` | optional OpenCV radial distortion; omit for none (errors grow toward the corners) |
| `time` | optional capture time; used to split flights and lines |

Focal length, best first: a calibration (vendor XMP, a photogrammetry camera report, an OpenCV calibration);
else EXIF — `FocalLengthIn35mmFilm × image diagonal(px) / 43.27`, or `FocalLength(mm) × FocalPlaneXResolution`
(converted to px/mm). `inspect` prints the EXIF estimate; on the tested DJI camera it was within 0.4% of the
calibrated value. Make sure focal length and cx/cy refer to the same image size as the pixel coordinates.

## Step 2: the projection

For pixel (u right, v down):

1. Normalise: x = (u − cx)/fx, y = (v − cy)/fy; undistort with k1–k3 (Newton steps on r).
2. Ray of a nadir camera in (forward, right, down) = (−y, x, 1).
3. Roll about the forward axis, then tilt about the right axis.
4. Hit the plane h metres below: F = h·forward/down, R = h·right/down.
5. Heading ψ: E = E_cam + F·sin ψ + R·cos ψ, N = N_cam + F·cos ψ − R·sin ψ, in a metric CRS (default WGS84/UTM of
   the flight; use `--crs` for a national grid).

Small angles matter: at 75 m, 2° of tilt or roll moves the image centre ~2.6 m.

## Step 3: verify the conventions (do this for every new platform)

Vendors disagree on signs and zero points: pitch 0 vs −90 for nadir, yaw of the airframe vs the camera, roll signs,
degrees vs radians, image rotated 180° on some mounts. Don't trust a convention you haven't tested:

- **Footprints overlap along track.** Project the four corners of consecutive photos. Footprints should follow the
  flight path and overlap as planned. A footprint flipped behind the drone means yaw is off by 180° or tilt has the
  wrong sign; a footprint rotated 90° means yaw is the airframe's on a camera mounted sideways, or the image axes
  are swapped.
- **Stationary objects stay put.** Something seen in consecutive frames (rock, buoy, slow animal, a corner of a
  structure) should map to the same place within a few metres, with no trend. A trend across track points to roll;
  a trend along track points to tilt or height.
- **Known points**, if any (surveyed markers, a feature visible in satellite imagery): expect a few metres.

## Step 4: height — the part that goes wrong

The plane height h must be the camera's height **above the surface the objects are on**. Barometric "relative
altitude" is height above the take-off point, and it is off by the take-off height above the water (boat, dune,
cliff, hand launch) plus barometric drift (temperature, pressure change during a flight).

On a 75 m test survey over shallow water, relative altitude was **about 7 m too low**. Two independent methods
agreed: the height that keeps tracked turtles stationary (+7.0 m) and GNSS ellipsoid height converted to the local
height datum (+6.98 m). With h too low, every offset from the image centre shrinks by h_used/h_true, so positions
**drift forward with the drone**: a stationary animal seen in five consecutive frames appears to move ~8% of the
drone's travel, about 5 m across its track. That splits one animal into two when counting, or merges neighbours.

Fix it, best first:

1. **GNSS ellipsoid height → vertical datum → minus surface level.** Convert ellipsoidal heights (EPSG:4979) with a
   geoid to the datum your water/ground level is given in, subtract that level (tide gauge or prediction for water),
   and average the offset (that − h_rel) **per flight** — single-photo GNSS heights are noisy (often 1–3 m), the
   barometric bias is nearly constant within a flight. Script: `--ellipsoid heights.csv --vertical-crs <compound CRS>
   --water-level <m>`. Examples: Australia GDA2020 + AHD (AUSGeoid2020) = EPSG:9463 (the default); worldwide
   WGS 84 + EGM2008 height = EPSG:9518. Check what your GNSS heights are actually referenced to: some drones write
   ellipsoidal height, some write geoid (MSL) height into EXIF `GPSAltitude`, and RTK/PPK reports usually give
   ellipsoidal.
2. **Fit it from tracks.** Link the same objects across consecutive frames (mutual nearest neighbour within a few
   metres), sweep a height offset (e.g. −5 to +20 m in 0.5 m steps), keep the one that minimises track spread.
   Needs ≥ 5 good tracks per flight. Use it to confirm method 1, or when there's no GNSS height.
3. **Known offset** (`--dh`), e.g. a laser altimeter, or a previous fit for the same drone and launch routine.
   Weakest; check it with Step 3.

## Using positions to count unique animals

- Group photos into flights (gaps > 60 s) and flight lines (straight runs; break on a direction reversal or a gap
  > 8 s). The script adds `flight` and `line` columns.
- Link or cluster positions **within a flight line** (e.g. MeanShift with a ~10 m bandwidth). A different line
  passes over the same spot minutes later; the animal may have moved, so don't merge across lines without care.
- **Looks in the same photo are always different animals**, however close. A cluster containing two looks from one
  frame holds at least two animals.
- Count clusters, not time groups: averaging all cluster centres in a time window into one point undercounts badly
  (one past pipeline reported 710 turtles where its own clusters held 1,234).

## Using the script

```bash
pip install numpy pandas pyproj pillow
python scripts/georef.py inspect PHOTO.JPG                                   # what does this camera write?
python scripts/georef.py pose --images DIR --source dji -o pose.csv          # DJI: pose table to check/edit
python scripts/georef.py project detections.csv --images DIR --source dji -o positions.csv
python scripts/georef.py project detections.csv --pose-csv pose.csv -o positions.csv --dh 7.0
python scripts/georef.py project detections.csv --pose-csv pose.csv --ellipsoid heights.csv \
       --vertical-crs EPSG:9518 --water-level 0.3 --crs EPSG:32755 -o positions.csv
```

- `detections.csv`: `image`, `u`, `v` (full-resolution pixels; use box centres for detectors). Extra columns are
  carried through.
- `heights.csv`: `image`, `ellipsoid_h`.
- Output adds `easting`, `northing`, `crs`, `h` (projection height used), `flight`, `line`, and prints the
  per-flight height correction. Sanity-check it against Step 3 before using the positions.
- For a new platform, write a small converter from its tags or log to the pose table, then verify (Step 3). Add a
  reader to the script only once its conventions are confirmed.

## Care with locations

Positions of animals can be sensitive (nesting beaches, threatened species, embargoed survey data). Keep
coordinates in files with the right access; when reporting, summarise distances, counts and errors rather than
pasting coordinates into chats or documents that travel further than the data should.
