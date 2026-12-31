"""Convert the 1967-2025 Isfjorden chart archive (one big shapefile) to small map files.

    python tools/build_thesis.py icecharts_isfjorden_epsg3996_edited.shp

Run once on 2026-12-31. The archive comes from MET Norway's Norwegian Ice Service and
is published at https://doi.org/10.5281/zenodo.19678997. Per chart day:
- exact copies of a polygon are dropped
- where polygons of different classes overlap, the class with more ice wins
- "Unknown" polygons are left out, and a day with nothing else is skipped
- the chart is cropped to Isfjorden and simplified to 100 m
The files are for looking at. Measure ice areas on the original shapefile.
"""
import collections
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import mapping

OUT = Path(__file__).resolve().parent.parent / "site/data/thesis"
CLASSES = ["Fast Ice", "Very Close Drift Ice", "Close Drift Ice", "Open Drift Ice",
           "Very Open Drift Ice", "Open Water", "Ice Free"]  # most ice first
SIMPLIFY_M = 100
GRID_M = 0.1

_to_polar = Transformer.from_crs(4326, 3996, always_xy=True).transform
_to_lonlat = Transformer.from_crs(3996, 4326, always_xy=True).transform
AREA = shapely.transform(shapely.segmentize(shapely.box(12.7, 77.92, 17.9, 78.92), 0.05),
                         _to_polar, interleaved=False)


def only_polygons(geom):
    parts = [p for p in shapely.get_parts(shapely.get_parts(geom)) if p.geom_type == "Polygon"]
    return shapely.union_all(parts) if parts else shapely.Polygon()


def polygon(rings):
    parts = [only_polygons(shapely.make_valid(shapely.Polygon(r))) for r in rings if len(r) > 3]
    return shapely.symmetric_difference_all(parts) if parts else shapely.Polygon()


def to_geojson(records):
    """records: (class, [ring, ...]) with rings in EPSG:3996. None if no class is known."""
    by_class, seen = collections.defaultdict(list), set()
    for cls, rings in records:
        key = (cls, b"".join(r.tobytes() for r in rings))
        if key not in seen:
            seen.add(key)
            by_class[cls].append(polygon(rings))
    if not by_class.keys() & set(CLASSES):
        return None
    taken, geoms, names = shapely.Polygon(), [], []
    for cls in CLASSES:
        if cls not in by_class:
            continue
        whole = shapely.union_all(by_class[cls], grid_size=GRID_M)
        whole = only_polygons(shapely.intersection(whole, AREA, grid_size=GRID_M))
        g = only_polygons(shapely.difference(whole, taken, grid_size=GRID_M))
        taken = only_polygons(shapely.union(taken, whole, grid_size=GRID_M))
        if not g.is_empty:
            geoms.append(g)
            names.append(cls)
    features = []
    for cls, g in zip(names, shapely.coverage_simplify(geoms, SIMPLIFY_M) if geoms else []):
        g = shapely.transform(g, _to_lonlat, interleaved=False)
        if not g.is_valid:
            g = only_polygons(shapely.make_valid(g))
        g = shapely.set_precision(g, 0.0001)
        if not g.is_empty:
            features.append({"type": "Feature", "properties": {"class": cls}, "geometry": mapping(g)})
    return {"type": "FeatureCollection", "features": features}


def write(date, records, out=OUT):
    data = to_geojson(records)
    if data:
        (out / f"{date}.json").write_text(json.dumps(data, separators=(",", ":")))


def write_index(out=OUT):
    dates = sorted(p.stem for p in out.glob("????-??-??.json"))
    (out / "index.json").write_text(json.dumps({"dates": dates}, separators=(",", ":")) + "\n")


def main(path):
    import shapefile
    reader = shapefile.Reader(path)
    days = collections.defaultdict(list)  # the archive is not sorted by date
    for i, r in enumerate(reader.iterRecords(fields=["datetime"])):
        days[r[0][:10].replace("/", "-")].append(i)
    OUT.mkdir(parents=True, exist_ok=True)
    for date, rows in sorted(days.items()):
        records = []
        for i in rows:
            s = reader.shape(i)
            xy = np.round(np.array(s.points)[:, :2], 1)
            records.append((reader.record(i)["norway_ice"].strip(), np.split(xy, list(s.parts)[1:])))
        write(date, records)
    write_index()


if __name__ == "__main__":
    main(sys.argv[1])
