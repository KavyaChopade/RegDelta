"""Re-shape the seeded random sample (same 50 edges) into the final annotation schema, sorted by source."""
from __future__ import annotations

import pandas as pd

from regdelta.config import load_config

OLD = {"found_in_source_text", "actual_relation", "direction_ok", "target_correct", "notes"}
NEW = ["evidence_found", "evidence_quote", "evidence_page", "relation_label", "scope_note", "direction",
       "target_identity", "source_original_date_in_pdf", "source_last_updated_in_pdf",
       "source_cutoff_in_pdf", "confidence", "annotator", "notes"]


def main() -> None:
    interim = load_config().paths.interim
    df = pd.read_csv(interim / "verify_random_50.csv", encoding="utf-8-sig")
    df = df[[c for c in df.columns if c not in OLD]].sort_values(["source", "target"]).reset_index(drop=True)
    df.insert(0, "row_id", range(1, len(df) + 1))
    for c in NEW:
        df[c] = ""
    path = interim / "annotate_random_50.csv"
    df.to_csv(path, index=False, encoding="utf-8-sig")
    print(f"Wrote {path}: {len(df)} rows from {df['source'].nunique()} sources")


if __name__ == "__main__":
    main()