"""Print a schema-agnostic summary of every data file under data/raw."""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from regdelta.config import load_config

log = logging.getLogger("inspect_data")
MAX_CELL = 80  # truncate long text so the terminal stays readable

READERS = {
    ".parquet": pd.read_parquet,
    ".csv": pd.read_csv,
    ".jsonl": lambda p: pd.read_json(p, lines=True),
    ".json": pd.read_json,
}


def summarise(path: Path) -> None:
    """Show shape, dtypes, null counts and 3 truncated sample rows for one file."""
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        log.info("SKIP (unknown type): %s", path.name)
        return
    try:
        df = reader(path)
    except Exception as exc:  # noqa: BLE001 - report and keep going
        log.error("Could not read %s: %s", path.name, exc)
        return
    print(f"\n=== {path.relative_to(path.parents[1])} | rows={len(df)} cols={df.shape[1]}")
    nulls = df.isna().sum()
    for col in df.columns:
        print(f"  {col:<32} {str(df[col].dtype):<10} nulls={int(nulls[col])}")
    print("  --- sample rows ---")
    for i in range(min(3, len(df))):
        print(f"  [row {i}]")
        for col in df.columns:
            print(f"    {col}: {str(df.iloc[i][col])[:MAX_CELL]!r}")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(message)s"
    )

    raw = load_config().paths.raw

    # Inspect only Parquet data files.
    # Ignore Hugging Face internal cache files.
    files = sorted(
        p for p in raw.rglob("*.parquet")
        if p.is_file() and ".cache" not in p.parts
    )

    if not files:
        log.warning("No Parquet files found in %s", raw)
        return

    print(f"Found {len(files)} Parquet files.")

    for file in files:
        summarise(file)


if __name__ == "__main__":
    main()