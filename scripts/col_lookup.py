"""
Look up every butterfly name used by any source against the Catalogue of Life

    python3 scripts/col_lookup.py              # look everything up (~5 min; resumes if stopped)
"""
import collections
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

OUT = "data/raw/review/col_lookup.jsonl"
API = "https://api.gbif.org/v2/species/match"
COL_XR = "7ddf754f-d193-4cc9-b351-99906754a03b"   # GBIF checklistKey for COL XR
HEADERS = {"User-Agent": "bimby-site name check (butterfliesofbc.org)"}


def collect_names():
    """{name: {source: count}} for every butterfly name in every source."""
    names = collections.defaultdict(dict)

    def add(name, source, n=1):
        name = " ".join((name or "").split())
        if len(name.split()) < 2 or name.upper() == "NA":
            return
        names[name][source] = names[name].get(source, 0) + n

    with open("data/GuppyShepard_data-subset_Michelle.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            add(r.get("Species_binomial"), "sg")

    with open("data/inat/cache.jsonl") as f:
        for line in f:
            r = json.loads(line)
            if r.get("rank") in ("species", "subspecies", "hybrid", "complex"):
                add(r.get("name"), "inat")

    for name, n in json.load(open("data/raw/review/gbif_raw_counts.json")).items():
        add(name, "gbif", n)

    with open("data/BIMBY-butterflies-plants.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            add(r.get("scientific_name"), "nectar")

    with open("data/hosts-deedes-clean.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            add(r.get("list_butterfly"), "host")
    deedes = json.load(open("scripts/deedes_name_map.json"))
    for section in ("spelling", "butterflies"):
        for k, v in (deedes.get(section) or {}).items():
            if k.startswith("_"):
                continue
            add(k, "host", 0)
            for x in (v if isinstance(v, list) else [v]):
                if isinstance(x, str):
                    add(x, "site", 0)

    for name in json.load(open("data/raw/review/audit.json"))["rows"]:
        add(name, "site", 0)
    for path in ("scripts/inat_name_map.json", "scripts/gbif_name_map.json"):   # old maps, if still there
        if not os.path.exists(path):
            continue
        for k, v in json.load(open(path)).items():
            if not k.startswith("_"):
                add(k, "site", 0)
                add(v, "site", 0)

    # Subspecies: also look up their species.
    for name in list(names):
        parts = name.split()
        if len(parts) >= 3 and "-" not in name:
            add(" ".join(parts[:2]), "species_of_subspecies", 0)
    return names


def match(name):
    params = {"scientificName": name, "checklistKey": COL_XR, "verbose": "true"}
    url = f"{API}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == 3:
                return {"_error": str(e)}
            time.sleep(2 * (attempt + 1))


def main():
    names = collect_names()
    if "--list" in sys.argv:
        for name in sorted(names):
            print(name, json.dumps(names[name]))
        print(len(names), "names")
        return

    done = set()
    if os.path.exists(OUT):
        with open(OUT) as f:
            for line in f:
                r = json.loads(line)
                if "_error" not in r["response"]:
                    done.add(r["name"])
    todo = sorted(n for n in names if n not in done)
    print(f"{len(names)} names, {len(done)} already looked up, {len(todo)} to go")

    errors = 0
    with open(OUT, "a") as f:
        for i, name in enumerate(todo, 1):
            response = match(name)
            errors += "_error" in response
            f.write(json.dumps({"name": name, "sources": names[name], "response": response}) + "\n")
            f.flush()
            if i % 25 == 0:
                print(f"  {i}/{len(todo)}")
            time.sleep(0.25)
    print(f"Done: {OUT}" + (f" ({errors} failed; run again to retry them)" if errors else ""))


if __name__ == "__main__":
    main()
