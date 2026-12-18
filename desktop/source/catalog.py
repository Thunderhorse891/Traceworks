"""Rebuild the optional local parcel website index from OpenAddresses CC0 source metadata.

Pass the pinned GitHub source tarball as a positional argument. No archive entries
are installed, and no URL in this file or the archive is contacted by the builder.
"""

from pathlib import Path
import argparse
import hashlib
import json
import re
import tarfile
from urllib.parse import urlsplit

COMMIT = "f7a4bd7188d4a78e698a99fd75b64d9ed94f5a4c"
SHA256 = "725ea508f114e81d66693cf0a7a63892b0d49145671e29b71d4a48b091e9c2b8"
OUT = Path(__file__).resolve().parents[1] / "app" / "vendor"
NATIONAL = {"no", "nz", "nc", "pf", "vg", "fr", "gr"}


def build(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise ValueError(
            f"Expected https://codeload.github.com/openaddresses/openaddresses/tar.gz/{COMMIT}"
        )
    selected = {}
    with tarfile.open(path, "r:gz") as archive:
        prefix = f"openaddresses-{COMMIT}/sources/"
        notice = archive.extractfile(prefix + "LICENSE").read()
        for item in archive:
            if not (item.name.startswith(prefix) and item.isfile() and item.name.endswith(".json")):
                continue
            data = json.load(archive.extractfile(item))
            loc = data["coverage"]
            country = loc.get("country", "")
            for source in data.get("layers", {}).get("parcels", []):
                url = source.get("website")
                if not isinstance(url, str) or not url.startswith("https://") or source.get("skip"):
                    continue
                parts = urlsplit(url)
                if (
                    not parts.hostname
                    or parts.username
                    or parts.password
                    or parts.port
                    or not url.isascii()
                ):
                    continue
                if re.search(
                    r'[\s"<>\\]|\.(?:zip|csv|gz|json|exe)(?:$|\?)|/(?:download|rest/services)/|(?:token|redirect|key)=',
                    url,
                    re.I,
                ):
                    continue
                if country == "us" and source["name"] in ("county", "state"):
                    state = loc.get("state", "").lower()
                    place = loc.get("county", "").casefold()
                    if source["name"] == "state":
                        place = "*"
                    else:
                        place = re.sub(r" (?:county|parish|borough)$", "", place)
                    if not place or not re.fullmatch("[a-z]{2}", state):
                        continue
                    key = "US-" + state.upper() + "/" + place
                elif country in NATIONAL and (source["name"] == "country" or country in {"fr", "gr"}):
                    key = country.upper()
                else:
                    continue
                priority = (str(source.get("year", "")), url)
                selected[key] = max(priority, selected.get(key, ("", "")))
    OUT.mkdir(exist_ok=True)
    (OUT / "openaddresses.LICENSE").write_bytes(notice)
    entries = {k: v[1] for k, v in sorted(selected.items())}
    (OUT / "openaddresses.json").write_text(
        json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("Parcel catalog", len(entries), "entries")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    build(cli.parse_args().archive)
