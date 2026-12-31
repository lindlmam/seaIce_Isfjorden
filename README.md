# Sea ice Isfjorden: daily ice chart collector

Saves every Arctic ice chart that MET Norway's Norwegian Ice Service publishes as a shapefile, and shows them on a map of Svalbard: https://lindlmam.github.io/seaIce_Isfjorden/

| Folder | Content |
|---|---|
| `raw/<year>/` | the original zips, unchanged, whole Arctic. Use these for analysis. |
| `site/data/` | one GeoJSON per chart for the map: cropped to 0–40°E, 74–83°N and simplified to 100 m |
| `collector/` | the script |

## How it runs

`.github/workflows/collect.yml` looks for a new chart several times each weekday after 15:00 UTC and once every morning. MET Norway publishes Monday to Friday.

- A chart is identified by the date in its file names and a checksum of its contents.
- If MET Norway reissues a chart, both versions are kept (`_r2`), and the map shows the newer one.
- If the newest chart is more than 6 days old, the morning run fails and GitHub emails the repository owner.

Each run also copies zips that are missing on Nextcloud to `3_data/seaIceCharts/<year>/`. It never overwrites or deletes anything there. It needs three repository secrets: `NEXTCLOUD_URL` (only the server, such as `https://cloud.example.org`), `NEXTCLOUD_USERNAME` and `NEXTCLOUD_APP_PASSWORD`. Without them this step is skipped.

Run it yourself:

```
pip install -r requirements.txt pytest
python -m collector.collect                      # fetch today's chart
python -m collector.collect --file old_chart.zip # add an older chart in the same format
python -m pytest
```

## Before you measure ice areas

Ice polygons run over land, including fast ice, so clip them with a coastline first. Use the zips in `raw/`, not the simplified map files.

## Credits

- Ice charts: MET Norway, Norwegian Ice Service, https://cryo.met.no/en/latest-ice-charts
- Coastline: GSHHG (LGPL), prepared with `tools/build_land.py`
- Map library: Leaflet (BSD 2-Clause)
