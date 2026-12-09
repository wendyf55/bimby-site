"""
Butterfly names: any source's name -> the name used on the site, from scripts/name_map.json
(the one map every build script uses).

    import names
    names.site_name("Speyeria hydaspe rhodope")            # 'Argynnis hydaspe'
    names.site_name("Papilio machaon", lat=49.2)          # 'Papilio bairdii'
    names.is_listed("Limenitis lorquini × arthemis")       # True: a hybrid the site shows

Rules, in order:
  1. A name listed in the map gets the listed site name.
  2. Otherwise a subspecies (three or more words, not a hybrid) is cut to its species,
     which is looked up in the map in turn.
  3. Otherwise the name is used as it is.
  4. If the result has a latitude rule ("by_latitude") and a latitude is given, the rule decides.
"""
import json
import os
import re

MAP =os.path.join(os.path.dirname(os.path.abspath(__file__)), "name_map.json")

_data = json.load(open(MAP, encoding="utf-8"))
NAMES = {k: v for k, v in _data["names"].items() if not k.startswith("_")}
BY_LATITUDE = {k: v for k, v in _data.get("by_latitude", {}).items() if not k.startswith("_")}


def tidy(name):
    return " ".join((name or "").split())


NOT_EPITHETS = {"sp", "spp", "ssp", "subsp", "var", "cf", "aff", "nr", "form", "f"}


def label_name(verbatim):
    """Name on a GBIF record's label (verbatimScientificName) without the author:
    'Phyciodes mylitta (W. H. Edwards, 1861)' -> 'Phyciodes mylitta'; keeps a subspecies
    ('Hesperia comma laurentina'). None for DNA-barcode bins (BOLD:...), blanks and genus-only labels."""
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


def is_listed(name):
    """True if the map lists this exact name (e.g. a hybrid or combined name the site shows)."""
    return tidy(name) in NAMES


def site_name(name, lat=None):
    """The site's name for a source's butterfly name; None for a blank name."""
    name = tidy(name)
    if not name:
        return None
    if name in NAMES:
        site = NAMES[name]
    else:
        words = name.split()
        if len(words) >= 3 and "×" not in name:
            species = " ".join(words[:2])
            site = NAMES.get(species, species)
        else:
            site = name
    rule = BY_LATITUDE.get(site)
    if rule and lat is not None:
        site = rule["south"] if float(lat) < rule["south_of"] else rule["north"]
    return site
