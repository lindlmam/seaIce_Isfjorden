import datetime as dt
import io
import json
import zipfile

import pytest
import shapefile

from collector import collect


def chart(date="20270104", cls="Fast Ice", zip_time=(2027, 1, 4, 16, 0, 0), names=None):
    parts = {k: io.BytesIO() for k in ("shp", "shx", "dbf")}
    w = shapefile.Writer(**parts, shapeType=shapefile.POLYGON)
    w.field("NIS_CLASS", "C", 20)
    w.poly([[[14, 78], [14, 79], [16, 79], [16, 78], [14, 78]]])
    w.record(cls)
    w.poly([[[16, 78], [16, 79], [50, 79], [50, 78], [16, 78]]])
    w.record("Open Water")
    w.close()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for ext, buf in parts.items():
            z.writestr(zipfile.ZipInfo(f"{names or 'NIS_arctic_' + date + '_pl_a'}.{ext}", zip_time), buf.getvalue())
    return out.getvalue()


def index(root):
    return json.loads((root / "site/data/index.json").read_text())["charts"]


def test_stores_original_bytes_and_cropped_map(tmp_path):
    blob = chart()
    collect.store(blob, tmp_path)
    assert (tmp_path / "raw/2027/NIS_arctic_20270104_pl_a.zip").read_bytes() == blob
    features = json.loads((tmp_path / "site/data/2027-01-04.json").read_text())["features"]
    assert [f["properties"]["class"] for f in features] == ["Fast Ice", "Open Water"]
    assert max(x for f in features for x, _ in f["geometry"]["coordinates"][0]) == 40


def test_same_chart_zipped_again_is_not_stored(tmp_path):
    collect.store(chart(), tmp_path)
    assert collect.store(chart(zip_time=(2027, 1, 5, 9, 0, 0)), tmp_path) is None
    assert len(list(tmp_path.glob("raw/*/*"))) == 1


def test_reissued_chart_keeps_both(tmp_path):
    collect.store(chart(), tmp_path)
    collect.store(chart(cls="Close Drift Ice"), tmp_path)
    assert len(list(tmp_path.glob("raw/*/*"))) == 2
    [entry] = index(tmp_path)
    assert entry["zip"].endswith("_r2.zip")
    assert collect.store(chart(), tmp_path) is None
    assert "Close Drift Ice" in (tmp_path / "site/data/2027-01-04.json").read_text()


def test_old_chart_is_put_in_date_order(tmp_path):
    collect.store(chart("20270104"), tmp_path)
    collect.store(chart("20250310"), tmp_path)
    assert [c["date"] for c in index(tmp_path)] == ["2025-03-10", "2027-01-04"]
    assert collect.days_since_last(tmp_path, dt.date(2027, 1, 8)) == 4


@pytest.mark.parametrize("blob", [chart(names="../NIS_arctic_20270104_pl_a"), chart(names="other")])
def test_unexpected_zip_is_refused(tmp_path, blob):
    with pytest.raises(ValueError):
        collect.store(blob, tmp_path)
    assert not list(tmp_path.iterdir())
