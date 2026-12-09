"""
Build data/observations-gbif.json (the GBIF source) from a GBIF.org occurrence download.
File format: see scripts/source_files.py. This is a one-time build. 

Input
    A "Simple" download from GBIF.org (a zip holding one tab-separated file), saved in
    data/raw/gbif/ (gitignored). Query used: Country = Canada, State/province = British
    Columbia, Taxon = Papilionoidea (butterflies incl. skippers), Has coordinate,
    no geospatial issues, Year up to CUTOFF_YEAR.

Cleaning
    - Left out: records from the iNaturalist Research-grade Observations dataset
      (the site shows iNaturalist as its own source), fossils, absence records,
      records after CUTOFF_YEAR, records without a full date (year, month and day),
      records without coordinates or with location accuracy worse than 5 km,
      and records not identified to species.
    - Names: the name on the record's label (verbatimScientificName, author dropped),
      not GBIF's species column, which is GBIF's reinterpretation through the Catalogue of
      Life and merges some BC species (e.g. Phyciodes mylitta -> Eresia aveyrona). The label
      name goes through the shared scripts/name_map.json (scripts/names.py), which also uses
      a label's subspecies to place it (Coenonympha tullia mcisaaci -> C. california).
      Records with no usable label name (DNA barcode bins "BOLD:...", blanks) are left out.
    - Duplicates within GBIF: one specimen published twice (by the museum and again by
      another dataset) is kept once. Two records are the same specimen when they share
      an institution code + catalogue number, or the same occurrenceID. Different
      specimens from the same day and place are all kept. Turn off with DEDUPE = False.
    - Not matched against Guppy & Shepard (yet).
The record id is GBIF's gbifID, so the page can link to gbif.org/occurrence/<id>.

Needs shapely >= 2. Run from the repo root:
    python3 scripts/build_gbif.py                       # newest zip in data/raw/gbif/
    python3 scripts/build_gbif.py data/raw/gbif/0012345-241126133413365.zip
"""
import collections
import csv
import glob
import io
import json
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import source_files
from names import label_name, site_name

# The GBIF.org download this file is built from (shown in the page's About section).
DOWNLOAD = {
    "doi": "https://doi.org/10.15468/dl.vbknz2",     
    "date": "2026-12-04",       
}

RAW_DIR = "data/raw/gbif"
OUT = "data/observations-gbif.json"
SITE_SOURCES = ["data/observations-sg.json", "data/observations-inat.json"]
CUTOFF_YEAR = 2010                 # records up to and including this year
MAX_ACCURACY_M = 5000              # same as the iNaturalist source
DEDUPE = True
INAT_DATASET = "50c9509d-22c7-4a22-a47d-8c48425ef4a7"   # iNaturalist Research-grade Observations


def find_download():
    if len(sys.argv) > 1:
        return sys.argv[1]
    zips = sorted(glob.glob(os.path.join(RAW_DIR, "*.zip")), key=os.path.getmtime)
    if not zips:
        sys.exit(f"No GBIF download found in {RAW_DIR}/ (save the zip there first).")
    return zips[-1]


def read_rows(path):
    """Yield the download's rows as dicts. GBIF's Simple format is tab-separated, unquoted."""
    csv.field_size_limit(10_000_000)
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n.endswith((".csv", ".txt"))]
        if len(names) != 1:
            sys.exit(f"Expected one data file in {path}, found: {names}")
        with z.open(names[0]) as f:
            text = io.TextIOWrapper(f, encoding="utf-8", newline="")
            yield from csv.DictReader(text, delimiter="\t", quoting=csv.QUOTE_NONE)


def as_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def as_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def site_species():
    names = set()
    for path in SITE_SOURCES:
        if os.path.exists(path):
            names.update(s for s, _ in json.load(open(path, encoding="utf-8"))["species"])
    return names


def main():
    path = find_download()
    if not (DOWNLOAD["doi"] and DOWNLOAD["date"]):
        print("Note: DOWNLOAD (doi, date) at the top of this script is not filled in yet; "
              "the page's citation needs it.")
    site_names = source_files.known_common_names()

    rows, dropped, seen = [], collections.Counter(), {}
    datasets, basis = collections.Counter(), collections.Counter()
    total = 0
    for r in read_rows(path):
        total += 1
        if r.get("datasetKey") == INAT_DATASET:
            dropped["iNaturalist dataset (shown as its own source)"] += 1; continue
        if r.get("basisOfRecord") == "FOSSIL_SPECIMEN":
            dropped["fossil"] += 1; continue
        if r.get("occurrenceStatus") == "ABSENT":
            dropped["absence record"] += 1; continue
        y, m, d = as_int(r.get("year")), as_int(r.get("month")), as_int(r.get("day"))
        if y is not None and y > CUTOFF_YEAR:
            dropped[f"after {CUTOFF_YEAR}"] += 1; continue
        if None in (y, m, d):
            dropped["no full date (year, month and day)"] += 1; continue
        lat, lng = as_float(r.get("decimalLatitude")), as_float(r.get("decimalLongitude"))
        if lat is None or lng is None:
            dropped["no coordinates"] += 1; continue
        acc = as_float(r.get("coordinateUncertaintyInMeters"))
        if acc is not None and acc > MAX_ACCURACY_M:
            dropped[f"location accuracy > {MAX_ACCURACY_M // 1000} km"] += 1; continue
        species = (r.get("species") or "").strip()
        if not species:
            dropped["not identified to species"] += 1; continue
        label = label_name(r.get("verbatimScientificName"))
        if not label:
            dropped["no usable name on the label (DNA barcode bin or blank)"] += 1; continue
        if DEDUPE:
            inst = (r.get("institutionCode") or "").strip().lower()
            cat = "".join((r.get("catalogNumber") or "").split()).lower()
            occ = (r.get("occurrenceID") or "").strip().lower()
            keys = ([("cat", inst, cat)] if inst and cat else []) + ([("occ", occ)] if occ else [])
            if any(k in seen for k in keys):
                dropped["duplicate within GBIF (same specimen published twice)"] += 1; continue
            gid = as_int(r.get("gbifID"))
            for k in keys:
                seen[k] = gid
        sci = site_name(label, lat)
        datasets[r.get("datasetKey")] += 1
        basis[r.get("basisOfRecord") or "(blank)"] += 1
        rows.append({"id": as_int(r.get("gbifID")), "sci": sci, "common": site_names.get(sci, ""),
                     "lat": lat, "lng": lng, "date": f"{y:04d}-{m:02d}-{d:02d}"})

    print(f"Read {total} rows from {path}")
    extra = {"cutoffYear": CUTOFF_YEAR}
    if DOWNLOAD["doi"]:
        extra["doi"] = DOWNLOAD["doi"]
    source_files.write_source(OUT, "gbif", "GBIF", rows, as_of=DOWNLOAD["date"] or None, extra=extra)
    for why, n in dropped.most_common():
        print(f"Left out, {why}: {n}")
    print("Kind of record:", ", ".join(f"{k} {n}" for k, n in basis.most_common()))
    print(f"From {len(datasets)} datasets; largest:",
          ", ".join(f"{k} ({n})" for k, n in datasets.most_common(5)))
    on_site = site_species()
    new = collections.Counter(r["sci"] for r in rows if r["sci"] not in on_site)
    if new:
        print(f"{len(new)} species not on the site yet (check for name differences; "
              "add to scripts/name_map.json if one is another name for a site species):")
        for sci, n in new.most_common():
            print(f"    {sci}: {n}")
    no_common = sorted({r["sci"] for r in rows if not r["common"]})
    if no_common:
        print("No common name for:", ", ".join(no_common))


if __name__ == "__main__":
    main()
