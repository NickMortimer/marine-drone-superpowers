# Scale and altitude

Step 1 of the path in [SKILL.md](../SKILL.md): work out how big the animal is in pixels before anything else.
Tile size, box size for point marks, and which surveys can share a training set all follow from it.

## The arithmetic

- **GSD** (ground sample distance, metres per pixel) = height above the water ÷ focal length in pixels.
  Focal length in pixels = focal length (mm) × image width (px) ÷ sensor width (mm).
- **Animal size in pixels** = body length ÷ GSD.

```
python scripts/gsd.py --height 40 --dh 6 --fx 3650 --animal 0.5 1.1 --tile 640
{"gsd_cm": 1.26, "animal_px_min": 40, "animal_px_max": 87, "tile_m": 8.07, "min_overlap_px": 87}
```

`python scripts/gsd.py --pose-csv pose.csv --animal 0.5 1.1` gives GSD and animal size in pixels per flight
from the pose table that the **direct-georeferencing** skill writes, so a survey flown at mixed heights shows
up. That table's `h` column must already hold the corrected height (write it with the height correction
applied); the script refuses `--dh` when `h` is present rather than quietly ignoring it.

## Height above the water is not the recorded altitude

A drone usually records altitude relative to where it took off: a beach, a boat deck, a headland. On one
survey the true height was about 7 m more than recorded; at 30 m that makes every animal about a fifth smaller
in pixels than the metadata says. Find the correction first (**direct-georeferencing** skill: GNSS height to a
vertical datum, or the drift of the same animal between overlapping photos) and pass it as `--dh`.

## What scale decides

| Decision | Rule |
|---|---|
| Tiles | Cut at native resolution. Never shrink a whole survey photo to the model's input: a 60 px animal becomes a few pixels. |
| Tile overlap | At least the largest animal in pixels (`min_overlap_px`), so every animal is whole in at least one tile. |
| Boxes from point marks | A square of the expected body length in pixels plus a margin, centred on the mark. *(Practice, not measured: a margin of about a quarter of the body length each side allows for marks placed off-centre.)* |
| Smallest animal a survey can show | Do not quote a pixel threshold. Put animal size in pixels into the subgroups you report recall by, and let the size-group recall say where detection stops. (One training set: boxes under 16 px were about 2% of thumbnail boxes and were treated as label noise.) |
| Tilted camera | GSD changes across a tilted frame. Record tilt per photo and report it as a subgroup. |

## Pooling surveys flown at different heights or with different cameras

Tally animal size in pixels **per survey**, as you tally training targets by any other subgroup. If the test
survey's animals are 40 px and the training surveys' are 90 px, the model has not seen the test's animals.

Two remedies. Nothing has been measured yet on which is better or how far apart surveys can be before it
matters, so test the choice with two seeds and report recall by size group:

- **Resample to a common GSD** before tiling (downsample the finer surveys). Simple, and makes every survey
  look alike; throws away detail in the finer ones.
- **Train across scales** with scale augmentation covering the range of sizes you will meet.

*(Practice, not measured: consider resampling when sizes differ by more than about 2×.)*
