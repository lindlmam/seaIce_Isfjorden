# Sea ice Isfjorden: daily ice chart collector

Saves every Arctic ice chart that MET Norway's Norwegian Ice Service publishes as a shapefile, and shows them on a map of Svalbard: https://lindlmam.github.io/seaIce_Isfjorden/

| Folder | Content |
|---|---|
| `raw/<year>/` | original zips that could not be moved to Nextcloud yet. Normally empty. |
| `site/data/` | one GeoJSON per chart for the map: cropped to 0–40°E, 74–83°N and simplified to 100 m |
| `site/data/thesis/` | charts from 7 January 1967 to 14 February 2025, Isfjorden only, made once with `tools/build_thesis.py` |
| `collector/` | the script |

## How it runs

`.github/workflows/collect.yml` looks for a new chart several times each weekday after 15:00 UTC and twice every morning. GitHub often starts these runs late or skips one. MET Norway publishes Monday to Friday.

- A chart is identified by the date in its file names and a checksum of its contents.
- If MET Norway reissues a chart, both versions are kept (`_r2`), and the map shows the newer one.
- If a weekday passes without a chart, the next morning's run opens an issue, which GitHub emails to the repository owner. Weekends, Norwegian public holidays, 24 and 31 December don't count, because MET Norway publishes nothing then.

The original zips (whole Arctic, unchanged) go to Nextcloud, in `3_data/seaIceCharts/<year>/`. A zip leaves `raw/` only after the copy on Nextcloud was read back and matched. If that fails, the zip is committed here, the run fails so that GitHub sends an email, and the next run tries again. Nothing on Nextcloud is ever overwritten or deleted.

This needs three repository secrets: `NEXTCLOUD_URL` (only the server, such as `https://cloud.example.org`), `NEXTCLOUD_USERNAME` and `NEXTCLOUD_APP_PASSWORD`. Without them, zips stay in `raw/`.

Run it yourself:

```
pip install -r requirements.txt pytest
python -m collector.collect                      # fetch today's chart
python -m collector.collect --file old_chart.zip # add an older chart in the same format
python -m pytest
```

## Archive charts, 1967 to 2025

These come from the archive that MET Norway's ice service provided for a master's thesis, published at https://doi.org/10.5281/zenodo.19678997. For the map, repeated polygons were removed, the class with more ice wins where classes overlap, and two days with only "Unknown" ice (1990-01-22 and 2004-05-14) were left out. There are no charts between 15 February 2025 and the first collected one. Before about 2015, open water was often not drawn.

## Before you measure ice areas

Ice polygons run over land, including fast ice, so clip them with a coastline first. Use the original zips on Nextcloud, not the simplified map files.

## Credits

- Ice charts: based on data from MET Norway, Norwegian Ice Service, https://cryo.met.no/en/latest-ice-charts, under [CC BY 4.0 / NLOD](https://www.met.no/en/free-meteorological-data/Licensing-and-crediting). The map files are cropped and simplified.
- Coastline: GSHHG (LGPL), prepared with `tools/build_land.py`
- Map library: Leaflet (BSD 2-Clause)
