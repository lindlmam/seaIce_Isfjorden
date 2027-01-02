import datetime as dt
import json

import numpy as np
import pytest
import shapely
from shapely.geometry import shape

from collector import backup

NOW = dt.datetime(2027, 1, 8, 5, tzinfo=dt.timezone.utc)
# 40 x 40 cells northwest of Svalbard, in the grid's own coordinates
X0, Y0 = backup._to_grid(5.0, 80.0)
X, Y = np.round(X0) + 1000 * np.arange(40), np.round(Y0) + 1000 * np.arange(40)


@pytest.fixture
def root(tmp_path):
    (tmp_path / "site/data/thesis").mkdir(parents=True)
    (tmp_path / "site/data/thesis/index.json").write_text(json.dumps({"dates": ["2025-02-14"]}))
    (tmp_path / "site/data/index.json").write_text(json.dumps({"charts": [{"date": "2027-01-04"}]}))
    return tmp_path


def test_cells_become_classes_and_land_stays_empty():
    values = np.full((40, 40), 5.0)
    values[:, 20:] = 100
    values[:10, :] = np.nan
    got = {f["properties"]["class"]: shapely.transform(shape(f["geometry"]), backup._to_grid, interleaved=False).area / 1e6
           for f in backup.to_geojson(X, Y, values)["features"]}
    assert got == pytest.approx({"Open Water": 600, "Fast Ice": 600}, rel=0.01)


def test_unknown_code_is_refused():
    with pytest.raises(ValueError, match="42"):
        backup.to_geojson(X, Y, np.full((40, 40), 42))


def test_pending_skips_real_charts_backups_and_days_too_new(root):
    backup.save_backups([{"date": "2027-01-05", "source": "copernicus"}], root)
    listed = ["2025-02-13", "2025-02-14", "2025-02-17", "2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07"]
    assert backup.pending(listed, NOW, root) == ["2025-02-17", "2027-01-06"]


def test_real_chart_replaces_backup(root):
    backup.save_backups([{"date": d, "source": "copernicus"} for d in ("2027-01-04", "2027-01-05")], root)
    for d in ("2027-01-04", "2027-01-05"):
        (backup.folder(root) / f"{d}.json").write_text("{}")
    backup.prune(root)
    assert [c["date"] for c in backup.load_backups(root)] == ["2027-01-05"]
    assert not (backup.folder(root) / "2027-01-04.json").exists()


def test_index_lists_exactly_the_files():
    dates = [c["date"] for c in backup.load_backups()]
    assert dates == sorted(p.stem for p in backup.folder(backup.ROOT).glob("????-??-??.json"))
    assert not set(dates) & backup.real_dates(backup.ROOT)
