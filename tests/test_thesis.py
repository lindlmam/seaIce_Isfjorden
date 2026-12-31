import json
from pathlib import Path

import numpy as np
from shapely.geometry import shape

from tools import build_thesis

THESIS = Path(__file__).resolve().parent.parent / "site/data/thesis"
# A 10 km square in Isfjorden, in EPSG:3996.
X, Y = build_thesis._to_polar(15.0, 78.3)


def square(dx=0):
    return np.array([[0, 0], [0, 1e4], [1e4, 1e4], [1e4, 0], [0, 0]]) + [X + dx, Y]


def area(f):
    import shapely
    return shapely.transform(shape(f["geometry"]), build_thesis._to_polar, interleaved=False).area / 1e6


def test_copies_count_once_and_more_ice_wins():
    data = build_thesis.to_geojson([("Open Water", [square()]), ("Fast Ice", [square(5e3)]), ("Fast Ice", [square(5e3)])])
    got = {f["properties"]["class"]: round(area(f)) for f in data["features"]}
    assert got == {"Fast Ice": 100, "Open Water": 50}


def test_unknown_only_is_no_chart():
    assert build_thesis.to_geojson([("Unknown", [square()])]) is None


def test_index_lists_exactly_the_files():
    dates = json.loads((THESIS / "index.json").read_text())["dates"]
    assert dates == sorted(p.stem for p in THESIS.glob("????-??-??.json"))
    assert (dates[0], dates[-1], len(dates)) == ("1967-01-07", "2025-02-14", 7911)
