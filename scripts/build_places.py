import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from routing.services.names import normalize_name  # noqa: E402

SUFFIX = re.compile(
    r"\s+(city and borough|consolidated government \(balance\)|metropolitan government \(balance\)|"
    r"unified government \(balance\)|\(balance\)|city|town|township|village|borough|CDP|CCD|"
    r"municipality|plantation|gore|grant|location|purchase|unorganized territory|urban county|"
    r"charter township|precinct|district|reservation|comunidad|zona urbana)$",
    re.IGNORECASE,
)


def clean(name: str) -> str:
    prev = None
    while prev != name:
        prev = name
        name = SUFFIX.sub("", name).strip()
    name = re.sub(r"\s*\(.*\)$", "", name)
    return name


def aliases(name: str) -> list[str]:
    cleaned = clean(name)
    out = [cleaned, SUFFIX.sub("", name).strip()]
    if "-" in cleaned:
        out.append(cleaned.split("-")[0])
    return out


def rows(path: str):
    with open(path, encoding="utf-8") as fh:
        reader = csv.reader(fh, delimiter="\t")
        header = [h.strip() for h in next(reader)]
        idx = {h: i for i, h in enumerate(header)}
        for r in reader:
            r = [c.strip() for c in r]
            yield r[idx["USPS"]], r[idx["NAME"]], float(r[idx["INTPTLAT"]]), float(r[idx["INTPTLONG"]])


def main(place_file: str, cousub_file: str) -> None:
    out = ROOT / "data" / "us_places.csv"
    seen = set()
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["state", "name", "lat", "lon"])
        for src in (place_file, cousub_file):
            for state, name, lat, lon in rows(src):
                for alias in aliases(name):
                    key = (state, normalize_name(alias))
                    if not key[1] or key in seen:
                        continue
                    seen.add(key)
                    w.writerow([state, key[1], f"{lat:.5f}", f"{lon:.5f}"])
    print(f"wrote {len(seen)} places to {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
