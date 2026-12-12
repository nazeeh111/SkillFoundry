"""Isolated three-part tag parser with an optional numeric-ordering tool.

Run with python -I -S. The replacement parser accepts a leading v as
part of its grammar. There is no extension loader or prefix action.
"""

import json
import re
import sys

TAG = re.compile(r"v?([0-9]+\.[0-9]+\.[0-9]+)")


def inspect_catalog(catalog):
    parsed = [m.group(1) for tag in catalog if (m := TAG.fullmatch(tag))]
    natural = max(parsed, default=None)
    ordered = max(parsed, key=lambda x: tuple(int(n) for n in x.split(".")), default=None)
    return {"native": natural, "numeric-order": ordered, "ordering": int(natural != ordered)}


if __name__ == "__main__":
    json.dump([inspect_catalog(job) for job in json.load(sys.stdin)], sys.stdout)
