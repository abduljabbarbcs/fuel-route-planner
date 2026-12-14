"""Build ``data/us_places.csv`` -- the offline city -> coordinate gazetteer.

One-off maintenance script (the generated file is committed). Sources:

* US Census Bureau Gazetteer "places" file (public domain) -- primary.
* GeoNames US postal codes (CC BY 4.0) -- fills in unincorporated places.

Usage:
    python scripts/build_gazetteer.py <Gaz_place_national.txt> <geonames US.txt>
"""

from __future__ import annotations

import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

OUTPUT = Path(__file__).resolve().parent.parent / "data" / "us_places.csv"

# Census appends the legal/statistical type to every place name.
_CENSUS_SUFFIX = re.compile(
    r"\s+(city and borough|consolidated government|metropolitan government|"
    r"unified government|metro government|urban county|municipality|"
    r"city|town|village|borough|CDP|comunidad|zona urbana)(\s+\(.*\))?$"
)


def census_places(path: Path):
    with path.open(encoding="utf-8") as handle:
        reader = csv.reader(handle, delimiter="\t")
        header = [column.strip() for column in next(reader)]
        for raw in reader:
            row = dict(zip(header, (value.strip() for value in raw)))
            name = _CENSUS_SUFFIX.sub("", row["NAME"])
            # "Nashville-Davidson (balance)" -> "Nashville"
            name = re.sub(r"\s*\(balance\)$", "", name).split("-Davidson")[0]
            yield name, row["USPS"], float(row["INTPTLAT"]), float(row["INTPTLONG"])


def geonames_places(path: Path):
    grouped: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    with path.open(encoding="utf-8") as handle:
        for row in csv.reader(handle, delimiter="\t"):
            if row[4] and row[9] and row[10]:
                grouped[(row[2], row[4])].append((float(row[9]), float(row[10])))
    for (name, state), points in grouped.items():
        latitude = sum(p[0] for p in points) / len(points)
        longitude = sum(p[1] for p in points) / len(points)
        yield name, state, latitude, longitude


def main(census_path: str, geonames_path: str) -> None:
    places: dict[tuple[str, str], tuple[str, str, float, float]] = {}
    sources = (census_places(Path(census_path)), geonames_places(Path(geonames_path)))
    for source in sources:
        for name, state, latitude, longitude in source:
            places.setdefault((name.lower(), state), (name, state, latitude, longitude))

    with OUTPUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["name", "state", "latitude", "longitude"])
        for name, state, latitude, longitude in sorted(places.values()):
            writer.writerow([name, state, f"{latitude:.5f}", f"{longitude:.5f}"])
    print(f"Wrote {len(places)} places to {OUTPUT}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
