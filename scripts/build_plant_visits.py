"""
Build data/plant-visits.json (the flowers butterflies were seen on) from
data/plant-visits-clean.csv, which scripts/clean_plant_visits.py makes.

The page adds these up itself, so the file keeps one row per record:

    {
      "built": "2026-10-30", "years": [2024, 2026],
      "butterflies": [["Ochlodes sylvanoides", "Woodland Skipper"], ...],
      "plants": [["Medicago sativa", "Alfalfa", "Fabaceae", "introduced"], ...],
      "fields": ["butterfly", "plant", "month", "person", "lat", "lng", "region", "flags"],
      "rows": [[0, 12, 7, 3, 49.1234, -123.1234, 209, 0], ...]
    }

'butterfly' and 'plant' index into their lists; 'month' is 1-12; 'person' is a
number that only tells observers apart (used for "seen by N people"). No names
or iNaturalist user ids are published. Plant status is from VASCAN ('' = unknown).
'lat'/'lng' are rounded to 4 decimals (~10 m), like the butterfly records; 'region' is
the ecoregion id (data/ecoregions.geojson) or null; 'flags' bit 1 = location obscured
by the observer. The page uses them to show the flowers for a chosen area.

Needs shapely >= 2 (ecoregion tagging). Usage (from the repo root):
    python3 scripts/build_plant_visits.py
"""
import csv
import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import source_files

SRC = "data/plant-visits-clean.csv"
OUT = "data/plant-visits.json"


def index_of(lookup, key, values):
    """Adds 'key' to 'lookup' the first time it is seen; returns its position."""
    if key not in lookup:
        lookup[key] = len(lookup)
        values.append(None)
    return lookup[key]


def main():
    records = list(csv.DictReader(open(SRC, encoding="utf-8")))
    records.sort(key=lambda r: (r["butterfly"], r["plant"], r["date"]))

    butterfly_index, butterflies = {}, []
    plant_index, plants = {}, []
    person_index, people = {}, []
    rows = []
    regions = source_files.tag_ecoregions([(float(r["latitude"]), float(r["longitude"])) for r in records])
    for r, region in zip(records, regions):
        b = index_of(butterfly_index, r["butterfly"], butterflies)
        butterflies[b] = [r["butterfly"], r["butterfly_common"]]
        p = index_of(plant_index, r["plant"], plants)
        plants[p] = [r["plant"], r["plant_common"], r["plant_family"], r.get("bc_status", "")]
        person = index_of(person_index, r["user_id"], people)
        month = int(r["date"][5:7])
        rows.append([b, p, month, person, round(float(r["latitude"]), 4), round(float(r["longitude"]), 4),
                     region, 1 if r.get("obscured") == "1" else 0])

    years = sorted(int(r["date"][:4]) for r in records)
    out = {
        "built": date.today().isoformat(),
        "years": [years[0], years[-1]],
        "butterflies": butterflies,
        "plants": plants,
        "fields": ["butterfly", "plant", "month", "person", "lat", "lng", "region", "flags"],
        "rows": rows,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("{\n")
        for key in ["built", "years", "butterflies", "plants", "fields"]:
            f.write(f'  "{key}": {json.dumps(out[key], ensure_ascii=False)},\n')
        f.write('  "rows": [\n')
        f.write(",\n".join("    " + json.dumps(row) for row in rows))
        f.write("\n  ]\n}\n")

    print(f"Wrote {len(rows)} records to {OUT}: {len(butterflies)} butterflies, "
          f"{len(plants)} plants, {len(people)} observers; "
          f"{sum(1 for g in regions if g is None)} outside the mapped ecoregions")


if __name__ == "__main__":
    main()
