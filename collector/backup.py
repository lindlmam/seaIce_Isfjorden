"""Fill days without a MET Norway shapefile with the 1 km grid version of the same chart.

The grid comes from Copernicus Marine (product SEAICE_ARC_SEAICE_L4_NRT_OBSERVATIONS_011_002,
made by MET Norway). These charts are only a stand-in: the grid counts a wide strip along the
coast as land, so much of the ice inside the fjords is missing. They live apart from the real
charts, in site/data/copernicus/, never count as collected, and are deleted as soon as the
chart itself arrives.

    python -m collector.backup --pending      # only count the days to fetch (no login needed)
    python -m collector.backup                # fetch them (needs the Copernicus Marine login)
    python -m collector.backup --file x.nc    # add files from MET Norway's own server instead
"""
import argparse
import datetime as dt
import itertools
import json
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import mapping

from collector.collect import ROOT, SVALBARD, load_index

DATASET, VERSION, PART = "cmems_obs-si_arc_phy_nrt_1km-svb_P1D-irr", "202411", "originalGrid"
# The public list of dates. Downloading needs a login, reading this list does not.
DATES_URL = ("https://stac.marine.copernicus.eu/metadata/SEAICE_ARC_SEAICE_L4_NRT_OBSERVATIONS_011_002/"
             f"{DATASET}_{VERSION}--ext--{PART}/dataset.stac.json")
FIRST_DAY = "2025-02-15"  # the day after the last thesis chart
CELL_M = 1000
SMOOTH_M = 1000  # moves an edge by about one cell at most
# The manual gives 25, 55 and 80, but files checked from 2024 and 2025 hold 20, 50 and 75.
CLASSES = {100: "Fast Ice", 95: "Very Close Drift Ice", 80: "Close Drift Ice", 75: "Close Drift Ice",
           55: "Open Drift Ice", 50: "Open Drift Ice", 25: "Very Open Drift Ice", 20: "Very Open Drift Ice",
           5: "Open Water", 0: "Ice Free"}
GRID_CRS = "+proj=stere +lat_0=90 +lat_ts=90 +lon_0=0 +R=6371000 +units=m +no_defs"

# The grid's own latitudes and longitudes are used as they are, so no datum shift is wanted here.
_LONLAT = "+proj=longlat +R=6371000 +no_defs"
_to_lonlat = Transformer.from_crs(GRID_CRS, _LONLAT, always_xy=True).transform
_to_grid = Transformer.from_crs(_LONLAT, GRID_CRS, always_xy=True).transform


def folder(root):
    return root / "site/data/copernicus"


def load_backups(root=ROOT):
    path = folder(root) / "index.json"
    return json.loads(path.read_text())["charts"] if path.exists() else []


def save_backups(charts, root):
    folder(root).mkdir(parents=True, exist_ok=True)
    charts = sorted(charts, key=lambda c: c["date"])
    (folder(root) / "index.json").write_text(json.dumps({"charts": charts}, indent=1) + "\n")


def real_dates(root):
    thesis = root / "site/data/thesis/index.json"
    archive = json.loads(thesis.read_text())["dates"] if thesis.exists() else []
    return set(archive) | {c["date"] for c in load_index(root)["charts"]}


def prune(root=ROOT):
    """Drop a backup once the real chart of that day is here."""
    charts, real = load_backups(root), real_dates(root)
    keep = [c for c in charts if c["date"] not in real]
    if len(keep) < len(charts):
        save_backups(keep, root)
        for c in charts:
            if c not in keep:
                (folder(root) / f"{c['date']}.json").unlink(missing_ok=True)


def pending(listed, now, root=ROOT):
    """Dates Copernicus has and we lack. Waits as long as the alert does, so the real chart gets its chance."""
    last = (now - dt.timedelta(hours=30)).date().isoformat()
    have = real_dates(root) | {c["date"] for c in load_backups(root)}
    return sorted(d for d in set(listed) if FIRST_DAY <= d <= last and d not in have)


def listed_dates():
    out = subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location", "--max-time", "60",
                          "--retry", "3", DATES_URL], check=True, stdout=subprocess.PIPE).stdout
    return [v[:10] for v in json.loads(out)["properties"]["cube:dimensions"]["time"]["values"]]


def to_geojson(x, y, values):
    """Join the cells of each class into polygons and round off the 1 km steps, which keeps the files small."""
    lon, lat = _to_lonlat(*np.meshgrid(x, y))
    west, south, east, north = SVALBARD.bounds
    values = np.where(np.isfinite(values), values, -99).round().astype(int)
    values[(lon < west) | (lon > east) | (lat < south) | (lat > north)] = -99
    unknown = set(np.unique(values).tolist()) - CLASSES.keys() - {-99}
    if unknown:
        raise ValueError(f"unknown ice codes {sorted(unknown)}; has the format changed?")
    boxes = {}
    half = CELL_M / 2
    for row, yc in zip(values, y):
        cuts = np.flatnonzero(np.diff(row)) + 1
        for a, b in zip([0, *cuts], [*cuts, len(row)]):  # one box for each run of equal cells
            if row[a] != -99:
                left, right = sorted((x[a], x[b - 1]))
                boxes.setdefault(CLASSES[row[a]], []).append((left - half, yc - half, right + half, yc + half))
    if not boxes:
        raise ValueError("no ice classes around Svalbard")
    names = [c for c in dict.fromkeys(CLASSES.values()) if c in boxes]
    shapes = [shapely.union_all(shapely.box(*np.array(boxes[c]).T)) for c in names]
    features = []
    for cls, g in zip(names, shapely.coverage_simplify(shapes, SMOOTH_M)):
        g = shapely.set_precision(shapely.transform(g, _to_lonlat, interleaved=False), 0.0001)
        if not g.is_empty:
            features.append({"type": "Feature", "properties": {"class": cls}, "geometry": mapping(g)})
    return {"type": "FeatureCollection", "features": features}


def store(path, source, wanted=None, root=ROOT):
    """Add the charts of one NetCDF file. Returns their dates."""
    import xarray as xr
    west, south, east, north = shapely.transform(
        shapely.segmentize(SVALBARD, 0.5), _to_grid, interleaved=False).bounds
    added = []
    with xr.open_dataset(path) as ds:
        for when in ds.time.values:
            date = str(when)[:10]
            if date in real_dates(root) or (wanted is not None and date not in wanted):
                continue
            grid = ds.ice_concentration.sel(time=when)
            grid = grid[((ds.yc >= south) & (ds.yc <= north)).values, ((ds.xc >= west) & (ds.xc <= east)).values]
            data = to_geojson(grid.xc.values.astype(float), grid.yc.values.astype(float), grid.values)
            folder(root).mkdir(parents=True, exist_ok=True)
            (folder(root) / f"{date}.json").write_text(json.dumps(data, separators=(",", ":")))
            save_backups([c for c in load_backups(root) if c["date"] != date] + [{"date": date, "source": source}], root)
            added.append(date)
    return added


def fetch(dates, root=ROOT):
    """Download month by month, so a failure keeps what came before it."""
    import copernicusmarine
    west, south, east, north = shapely.transform(
        shapely.segmentize(SVALBARD, 0.5), _to_grid, interleaved=False).bounds
    for month, days in itertools.groupby(dates, key=lambda d: d[:7]):
        days = list(days)
        with tempfile.TemporaryDirectory() as tmp:
            copernicusmarine.subset(
                dataset_id=DATASET, dataset_version=VERSION, dataset_part=PART, variables=["ice_concentration"],
                minimum_x=west, maximum_x=east, minimum_y=south, maximum_y=north,
                start_datetime=f"{days[0]}T00:00:00", end_datetime=f"{days[-1]}T23:59:59",
                output_directory=tmp, output_filename="charts.nc", disable_progress_bar=True)
            added = store(Path(tmp) / "charts.nc", "copernicus", set(days), root)
        print(f"{month}: added {len(added)} of {len(days)} backup charts", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pending", action="store_true")
    p.add_argument("--file", type=Path, nargs="+")
    a = p.parse_args()
    if a.file:
        for f in a.file:
            print("added", *store(f, "met"))
        return
    prune()
    dates = pending(listed_dates(), dt.datetime.now(dt.timezone.utc))
    print(len(dates), "days need a backup chart")
    if a.pending:
        if "GITHUB_OUTPUT" in os.environ:
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(f"pending={len(dates)}\n")
    elif dates:
        fetch(dates)


if __name__ == "__main__":
    main()
