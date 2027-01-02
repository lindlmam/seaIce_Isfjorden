# Sea ice Isfjorden: daily ice chart collector

Saves every Arctic ice chart that MET Norway's Norwegian Ice Service publishes as a shapefile, and shows them on a map of Svalbard: https://lindlmam.github.io/seaIce_Isfjorden/

| Folder | Content |
|---|---|
| `raw/<year>/` | original zips that could not be moved to Nextcloud yet. Normally empty. |
| `site/data/` | one GeoJSON per chart for the map: cropped to 0–40°E, 74–83°N and simplified to 100 m |
| `site/data/thesis/` | charts from 7 January 1967 to 14 February 2025, Isfjorden only, made once with `tools/build_thesis.py` |
| `site/data/copernicus/` | backup charts: a 1 km grid version, for days without a MET Norway shapefile. Each is deleted when the real chart arrives. |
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

These come from the archive that MET Norway's ice service provided for a master's thesis, published at https://doi.org/10.5281/zenodo.19678997. For the map, repeated polygons were removed, the class with more ice wins where classes overlap, and two days with only "Unknown" ice (1990-01-22 and 2004-05-14) were left out. Between 15 February 2025 and the first collected chart there are only backup charts. Before about 2015, open water was often not drawn.

## Backup charts

Days from 15 February 2025 on without a MET Norway shapefile are filled with the gridded version of the same chart from [Copernicus Marine](https://doi.org/10.48670/moi-00128) (`collector/backup.py`). The map marks them as backups, and the alert about the missing chart stays open.

The grid has 1 km cells and counts a wide strip along the coast as land. In four charts from 2024 and 2025, about 31% of Isfjorden's water and 65 to 78% of its fast ice were missing, so don't use backups to measure fjord ice. Charts with `"source": "met"` in the index come from [MET Norway's server](https://thredds.met.no/thredds/catalog/myocean/siw-tac/siw-metno-svalbard/catalog.html), which has the same grid without a login but ends on 10 March 2025.

Downloading from Copernicus Marine needs a free account, stored as the repository secrets `COPERNICUSMARINE_SERVICE_USERNAME` and `COPERNICUSMARINE_SERVICE_PASSWORD`. Without them, no new backups are fetched.

## Before you measure ice areas

Ice polygons run over land, including fast ice, so clip them with a coastline first. Use the original zips on Nextcloud, not the simplified map files.

## Credits

- Ice charts: based on data from MET Norway, Norwegian Ice Service, https://cryo.met.no/en/latest-ice-charts, under [CC BY 4.0 / NLOD](https://www.met.no/en/free-meteorological-data/Licensing-and-crediting). The map files are cropped and simplified.
- Backup charts: based on data from MET Norway, as above. Those with source `copernicus` are generated using E.U. Copernicus Marine Service Information; https://doi.org/10.48670/moi-00128
- Coastline: GSHHG (LGPL), prepared with `tools/build_land.py`
- Map library: Leaflet (BSD 2-Clause)
