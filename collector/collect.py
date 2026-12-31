"""Fetch MET Norway's current Arctic ice chart and archive it if it is new.

raw/<year>/   the original zips, byte for byte, waiting for collector.nextcloud to move them
site/data/    one simplified Svalbard GeoJSON per chart, plus index.json
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import shapefile
import shapely
from pyproj import Transformer
from shapely.geometry import box, mapping, shape

URL = "https://cryo.met.no/sites/cryo/files/latest/NIS_arctic_latest_pl_a.zip"
ROOT = Path(__file__).resolve().parent.parent
CHART_NAME = re.compile(r"^NIS_arctic_(\d{8})_pl_a\.(shp|shx|dbf|prj|xml|cpg)$")
MAX_BYTES = 50_000_000
SVALBARD = box(0, 74, 40, 83)  # lon/lat; the raw zip always keeps the whole Arctic
SIMPLIFY_M = 100

_to_polar = Transformer.from_crs(4326, 3996, always_xy=True).transform
_to_lonlat = Transformer.from_crs(3996, 4326, always_xy=True).transform


def download(url=URL):
    """Download with curl, which fails on a cut-off transfer instead of returning half a file.

    MET Norway's server repeatedly stalled partway for Python's urllib and for
    custom User-Agents (tested 2026-12-31), but not for plain curl.
    """
    cmd = ["curl", "--fail", "--silent", "--show-error", "--location",
           "--max-time", "90", "--max-filesize", str(MAX_BYTES),
           "--retry", "4", "--retry-delay", "20", "--retry-all-errors", url]
    return subprocess.run(cmd, check=True, stdout=subprocess.PIPE).stdout


def inspect(blob):
    """Return (chart date, content hash, members) after checking the zip.

    The date comes from the names inside the zip, because the server's
    Last-Modified changes even when the chart does not. The hash covers the
    files' contents, so the same chart zipped again is not seen as a new one.
    """
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if z.testzip():
            raise ValueError("zip is damaged")
        if sum(i.file_size for i in z.infolist()) > 4 * MAX_BYTES:
            raise ValueError("zip contents are larger than expected")
        members = {}
        dates = set()
        for name in sorted(z.namelist()):
            m = CHART_NAME.match(name)
            if m:
                dates.add(m[1])
                members[m[2]] = z.read(name)
    if len(dates) != 1 or not {"shp", "shx", "dbf"} <= members.keys():
        raise ValueError("zip does not hold exactly one Arctic chart; has the format changed?")
    date = dt.datetime.strptime(dates.pop(), "%Y%m%d").date()
    h = hashlib.sha256()
    for ext, content in members.items():
        h.update(f"{ext}:{len(content)}:".encode())
        h.update(content)
    return date, h.hexdigest(), members


def _polygons(geom):
    """Drop stray lines and points that clipping can leave behind."""
    parts = [p for p in shapely.get_parts(geom, return_index=False) if p.geom_type == "Polygon"]
    return shapely.union_all(parts) if parts else shapely.Polygon()


def to_geojson(members):
    reader = shapefile.Reader(**{k: io.BytesIO(members[k]) for k in ("shp", "shx", "dbf")})
    geoms, classes = [], []
    for sr in reader.iterShapeRecords():
        g = shape(sr.shape.__geo_interface__)
        if not g.intersects(SVALBARD):
            continue
        g = _polygons(shapely.make_valid(g).intersection(SVALBARD))
        if not g.is_empty:
            geoms.append(shapely.transform(g, _to_polar, interleaved=False))
            classes.append(sr.record["NIS_CLASS"].strip())
    if not geoms:
        raise ValueError("chart has no polygons around Svalbard")
    # Neighbouring polygons share edges. Simplify them together so no gaps open up.
    # Where a chart's own polygons do not fit exactly (a few edges do not), those
    # edges are simplified separately.
    geoms = shapely.coverage_simplify(geoms, SIMPLIFY_M)
    features = []
    for g, cls in zip(geoms, classes):
        g = shapely.set_precision(shapely.transform(g, _to_lonlat, interleaved=False), 0.0001)
        if not g.is_empty:
            features.append({"type": "Feature", "properties": {"class": cls}, "geometry": mapping(g)})
    return {"type": "FeatureCollection", "features": features}


def load_index(root):
    path = root / "site/data/index.json"
    return json.loads(path.read_text()) if path.exists() else {"charts": []}


def store(blob, root=ROOT):
    """Archive a chart. Returns the new index entry, or None if we have it already."""
    date, digest, members = inspect(blob)
    index = load_index(root)
    same_day = [c for c in index["charts"] if c["date"] == date.isoformat()]
    if any(digest == h for c in same_day for h in c["sha256"]):
        return None
    # MET Norway reissued a chart: keep every version, show the newest on the map.
    revision = len(same_day[0]["sha256"]) + 1 if same_day else 1
    suffix = f"_r{revision}" if revision > 1 else ""
    geojson = to_geojson(members)  # before writing, so a bad chart leaves nothing behind

    raw = root / f"raw/{date.year}/NIS_arctic_{date:%Y%m%d}_pl_a{suffix}.zip"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(blob)
    data = root / "site/data"
    data.mkdir(parents=True, exist_ok=True)
    (data / f"{date}.json").write_text(json.dumps(geojson, separators=(",", ":")))

    entry = same_day[0] if same_day else {"date": date.isoformat(), "sha256": []}
    entry["sha256"].append(digest)
    entry["zip"] = raw.relative_to(root / "raw").as_posix()  # same path inside the Nextcloud folder
    if not same_day:
        index["charts"].append(entry)
    index["charts"].sort(key=lambda c: c["date"])
    (data / "index.json").write_text(json.dumps(index, indent=1) + "\n")
    return entry


def days_since_last(root, today):
    charts = load_index(root)["charts"]
    return (today - dt.date.fromisoformat(charts[-1]["date"])).days if charts else None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check-stale", type=int, metavar="DAYS",
                   help="only check the archive: fail if the newest chart is older than DAYS")
    p.add_argument("--file", type=Path, action="append",
                   help="archive this zip instead of downloading (repeatable, for old charts)")
    a = p.parse_args()
    if a.check_stale is not None:
        age = days_since_last(ROOT, dt.datetime.now(dt.timezone.utc).date())
        print(f"newest chart is {age} days old")
        if age is None or age > a.check_stale:
            sys.exit(f"No new ice chart for more than {a.check_stale} days. Check {URL}")
        return
    for blob in ([f.read_bytes() for f in a.file] if a.file else [download()]):
        entry = store(blob)
        print(f"stored {entry['zip']}" if entry else f"already have the chart of {inspect(blob)[0]}")


if __name__ == "__main__":
    main()
