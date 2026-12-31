"""One-off: build site/land.json (Svalbard coastline) from GSHHG full resolution.

Usage: pip download --no-deps basemap-data-hires, unzip it, then
  python tools/build_land.py path/to/mpl_toolkits/basemap_data site/land.json
"""
import json
import sys
from pathlib import Path

import numpy as np
from shapely import make_valid, set_precision
from shapely.geometry import Polygon, box, mapping

BOX = box(0, 74, 40, 83)
src, out = Path(sys.argv[1]), Path(sys.argv[2])
data = (src / "gshhs_f.dat").read_bytes()
feats, points = [], 0
for line in (src / "gshhsmeta_f.dat").read_text().splitlines():
    level, area, n, _lat_s, _lat_n, offset, nbytes = line.split()[:7]
    if int(level) != 1 or float(area) < 0.05:  # land only, skip rocks under 0.05 km2
        continue
    pts = np.frombuffer(data, "<f4", int(nbytes) // 4, int(offset)).reshape(-1, 2)
    if not (((pts[:, 0] > 0) & (pts[:, 0] < 40) & (pts[:, 1] > 74) & (pts[:, 1] < 83)).any()):
        continue
    poly = make_valid(Polygon(pts.astype(float))).intersection(BOX)
    poly = set_precision(poly.simplify(0.0003), 0.0001)  # about 30 m north-south
    if poly.is_empty:
        continue
    g = mapping(poly)
    feats.append({"type": "Feature", "properties": {}, "geometry": g})
out.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")))
print(len(feats), "islands,", out.stat().st_size // 1024, "KB")
