"""
Look up every butterfly name used by any source in iNaturalist's taxonomy (which
follows Pelham's Catalogue of the Butterflies of the United States and Canada), and
save iNaturalist's raw answers for review: data/raw/review/inat_lookup.jsonl
(one line per name).

Uses the same list of names as scripts/col_lookup.py (every source, spelled as each
source spells it, plus the species of every subspecies), plus the names on the
original labels of the GBIF records (verbatimScientificName, source "gbif_label";
GBIF's own species column is its reinterpretation). For each name it saves the
butterfly taxa iNaturalist returns for it, active or not, and for an inactive taxon
the taxa that replaced it.

This only fetches and saves; nothing on the site changes. It needs internet access to
api.inaturalist.org, so run it on the Mac, from the bimby_site folder:

    python3 scripts/inat_lookup.py      # ~10-15 min (1 request a second); resumes if stopped
"""
import csv
import glob
import io
import json
import os
import re
import time
import zipfile
import urllib.error
import urllib.parse
import urllib.request

from col_lookup import collect_names

OUT = "data/raw/review/inat_lookup.jsonl"
API = "https://api.inaturalist.org/v1"
BUTTERFLIES = 47224   # iNaturalist taxon id for butterflies (Papilionoidea)
HEADERS = {"User-Agent": "bimby-site name check (butterfliesofbc.org)"}
KEEP = ("id", "name", "rank", "is_active", "matched_term", "current_synonymous_taxon_ids",
        "parent_id", "ancestor_ids", "preferred_common_name", "observations_count")


def get(path, **params):
    url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                time.sleep(1)
                return json.load(response)["results"]
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


GBIF_ZIP = "data/raw/gbif/*.zip"
NOT_EPITHETS = {"sp", "spp", "ssp", "subsp", "var", "cf", "aff", "nr", "form", "f"}


def label_name(verbatim):
    """Name on a GBIF record's label, without author: 'Phyciodes mylitta (W. H. Edwards, 1861)'
    -> 'Phyciodes mylitta'; keeps a subspecies ('Hesperia comma laurentina'). None for BOLD
    bins, blanks and genus-only labels."""
    words = (verbatim or "").replace("ssp.", "").replace("subsp.", "").replace("sub.", "").split()
    if not words or words[0].startswith("BOLD:"):
        return None
    keep = [words[0]]
    for w in words[1:]:
        if re.fullmatch(r"[a-z][a-z\-]+", w) and w not in NOT_EPITHETS:
            keep.append(w)
        else:
            break
    return " ".join(keep[:3]) if len(keep) >= 2 else None


def gbif_label_names():
    """{label name: records} for the GBIF download's records."""
    counts = {}
    for path in glob.glob(GBIF_ZIP):
        with zipfile.ZipFile(path) as z:
            member = next(n for n in z.namelist() if n.endswith(".csv"))
            with z.open(member) as raw:
                text = io.TextIOWrapper(raw, encoding="utf-8")
                for r in csv.DictReader(text, delimiter="\t", quoting=csv.QUOTE_NONE):
                    name = label_name(r.get("verbatimScientificName"))
                    if name and r.get("species"):
                        counts[name] = counts.get(name, 0) + 1
    return counts


def trim(t):
    return {k: t.get(k) for k in KEEP}


def look_up(name):
    taxa = [trim(t) for t in get("taxa", q=name, taxon_id=BUTTERFLIES, is_active="any", per_page=30)]
    replaced_by = {}
    for t in taxa:
        exact = name.lower() in (t["name"].lower(), (t.get("matched_term") or "").lower())
        if exact and not t["is_active"]:
            for new_id in t.get("current_synonymous_taxon_ids") or []:
                if new_id not in replaced_by:
                    replaced_by[new_id] = [trim(x) for x in get(f"taxa/{new_id}")]
    return {"taxa": taxa, "replaced_by": {str(k): v for k, v in replaced_by.items()}}


def main():
    names = collect_names()
    for name, n in gbif_label_names().items():
        names[name]["gbif_label"] = n
    done = set()
    if os.path.exists(OUT):
        with open(OUT) as f:
            done = {json.loads(line)["name"] for line in f if "_error" not in json.loads(line)["response"]}
    todo = sorted(n for n in names if n not in done)
    print(f"{len(names)} names, {len(done)} already looked up, {len(todo)} to go")

    errors = 0
    with open(OUT, "a") as f:
        for i, name in enumerate(todo, 1):
            try:
                response = look_up(name)
            except Exception as e:
                response = {"_error": str(e)}
                errors += 1
            f.write(json.dumps({"name": name, "sources": names[name], "response": response}) + "\n")
            f.flush()
            if i % 25 == 0:
                print(f"  {i}/{len(todo)}")
    print(f"Done: {OUT}" + (f" ({errors} failed; run again to retry them)" if errors else ""))


if __name__ == "__main__":
    main()
