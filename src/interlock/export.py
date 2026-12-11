"""Exports. Every export is recorded in the project's review log, so `project delete`
can remind you where copies were written."""

from __future__ import annotations

import csv
from pathlib import Path

from .licences import attribution_text
from .store import Store

ENTITY_FIELDS = ["id", "name", "type", "status", "added_by", "identifiers"]
CLAIM_FIELDS = ["id", "subject_id", "subject_name", "predicate", "object_id", "object_name",
                "start", "end", "source", "record_id", "url", "quote", "licence",
                "confidence", "review", "retrieved"]


def export_csv(store: Store, out_dir: Path) -> dict[str, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    entities = store.entities()
    claims = store.claims()
    with open(out_dir / "entities.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ENTITY_FIELDS)
        w.writeheader()
        for e in entities:
            ids = store.identifiers(e["id"])
            w.writerow({k: e[k] for k in ENTITY_FIELDS if k != "identifiers"}
                       | {"identifiers": ";".join(f"{k}:{v}" for k, v in sorted(ids.items()))})
    with open(out_dir / "claims.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CLAIM_FIELDS)
        w.writeheader()
        for c in claims:
            w.writerow({k: c[k] for k in CLAIM_FIELDS})
    (out_dir / "ATTRIBUTION.txt").write_text(attribution_text({c["source"] for c in claims}))
    counts = {"entities": len(entities), "claims": len(claims)}
    store.record_export("csv", str(out_dir.resolve()), counts)
    return counts
