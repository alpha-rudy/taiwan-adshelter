# Air Defense Shelters

This project converts the air defense shelters of the NPA from KML files (https://adr.npa.gov.tw/) to OSM and Mapsforge files.

## OSM tags

* amenity=air_defense_shelter
* name={from name or 電腦編號 with capacity}
* capacity={from 可容納人數}
* floor={from 地下樓層數}
* cap={from rough 可容納人數}
* addr:housenumber={from 地址}
* desc:*={from parts of description}
* ads16in=yes, on the shelters a Z16 capsule stands for (map only)

Capsule nodes (map only), one set per zoom level, made by `tools/group_ads_capsules.py`:

* ads13, ads14, ads15, ads16={how many people the shelters around hold together, at least: 0, 100, 1000, 5000, 10000, 20000, 50000, 100000}

The styles of [taiwan-topo](https://github.com/alpha-rudy/taiwan-topo) draw them. Its `osm_scripts/poi_groups.py` holds the same rules for the main map; change both together.

## Migration steps for new KML files

1. Download the KML files from https://adr.npa.gov.tw/
2. Replace the old KML files in `srcs/` with the new ones.
3. Use `git diff` to revise the changes.
4. Run `make` to generate the new OSM and Mapsforge files.

## 資料來源

* 內政部警政署防空避難專區 (https://adr.npa.gov.tw/)
