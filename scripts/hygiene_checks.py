"""Step 5b: data-hygiene checks before ingestion.

Rebuilds version dates with the fixed rules, re-counts chronology, checks that corpus text is complete,
that dataset dates/ids agree with each document's own header, and probes consolidation-cutoff wording.
Writes data/interim/hygiene_report.txt and a new doc_versions.csv (the old one is kept as doc_versions_v1.csv).
"""
from __future__ import annotations

import re
import shutil
import sys

import pandas as pd

from regdelta.config import load_config
from regdelta.ingest.dates import parse_date, work_key_from_url
from regdelta.ingest.ids import norm_id
from regdelta.ingest.versions import RULES, build_doc_versions

LINES: list[str] = []
RECENT_FROM = pd.Timestamp("2025-01-01")
MASTER = "MASTER_CIRCULAR"


def out(msg: str = "") -> None:
    """Print a line and keep it for the saved report."""
    print(msg)
    LINES.append(msg)


def id_tail(number: str) -> str:
    """Last two path segments of a circular number, lower-case, no spaces (e.g. '2023/99', 'p/0155')."""
    return re.sub(r"\s+", "", "/".join(str(number).strip().split("/")[-2:])).lower()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    pd.set_option("display.width", 200)
    cfg = load_config()
    raw, interim = cfg.paths.raw, cfg.paths.interim
    corpus = pd.read_parquet(raw / "corpus" / "corpus.parquet")
    lin = pd.read_parquet(raw / "lineage" / "lineage.parquet")
    v = build_doc_versions(corpus)
    v["nid"] = v["circular_number"].map(norm_id)
    v["work_key"] = v["source_url"].map(work_key_from_url)

    # ---- 1. versions: what changed since v1 ----
    out("=== 1. VERSION RULES (v2) ===")
    out(f"suspect={int(v['suspect'].sum())} of {len(v)}; rule hits:\n{v[RULES].sum().to_string()}")
    out("version_date_source:\n" + v["version_date_source"].value_counts().to_string())
    old_path = interim / "doc_versions.csv"
    if old_path.exists():
        backup = interim / "doc_versions_v1.csv"
        if not backup.exists():
            shutil.copy(old_path, backup)
        old = pd.read_csv(backup, usecols=["circular_number", "suspect", "version_date_lb"])
        mg = v[["circular_number", "suspect", "rules", "version_date_lb"]].merge(old, on="circular_number", suffixes=("", "_v1"))
        diff = mg[(mg["suspect"] != mg["suspect_v1"].astype(bool))
                  | (mg["version_date_lb"].astype(str).str[:10] != mg["version_date_lb_v1"].astype(str).str[:10])]
        out(f"documents whose suspect flag or version_date_lb changed vs v1: {len(diff)}")
        out(diff.to_string(index=False))

    # ---- 2. chronology ----
    uniq = v.drop_duplicates("nid").set_index("nid")
    lin["snid"] = lin["source_circular"].map(norm_id)
    lin["tnid"] = lin["target_circular"].map(norm_id)
    lin = lin.drop_duplicates(["snid", "relation", "tnid"])
    usable = lin[lin["tnid"].isin(uniq.index)].copy()
    usable["s_issue"] = usable["snid"].map(uniq["issue_dt"])
    usable["s_ver"] = usable["snid"].map(uniq["version_date_lb"])
    usable["t_issue"] = usable["tnid"].map(uniq["issue_dt"])
    before, after = usable["s_issue"] < usable["t_issue"], usable["s_ver"] < usable["t_issue"]
    ok_b, ok_a = usable[usable["s_issue"] > usable["t_issue"]], usable[usable["s_ver"] > usable["t_issue"]]
    out("\n=== 2. CHRONOLOGY WITH VERSION DATES (v2) ===")
    out(f"usable edges={len(usable)}; reversed: dataset dates={int(before.sum())} -> version dates={int(after.sum())}")
    out(f"consistent edges: {len(ok_b)} -> {len(ok_a)}; sources: {ok_b['snid'].nunique()} -> {ok_a['snid'].nunique()}")
    out(f"recent sources (>= {RECENT_FROM.date()}): dataset dates={ok_b[ok_b['s_issue'] >= RECENT_FROM]['snid'].nunique()} "
        f"-> version dates={ok_a[ok_a['s_ver'] >= RECENT_FROM]['snid'].nunique()}")
    left = usable[after]
    out("still reversed:")
    out(left.assign(snid=left["snid"].str[-34:], tnid=left["tnid"].str[-34:])[["snid", "s_ver", "tnid", "t_issue"]]
        .head(25).to_string(index=False))

    # ---- 3. is the corpus text complete? ----
    out("\n=== 3. TEXT COMPLETENESS ===")
    v["text_chars"] = v["text"].fillna("").str.len()
    out("excerpt flag by type (size, excerpt=True):\n"
        + v.groupby("circular_type")["excerpt"].agg(size="size", excerpt="sum").to_string())
    out("text length (chars) by type:\n"
        + v.groupby("circular_type")["text_chars"].describe()[["min", "50%", "max"]].round(0).to_string())
    probe = v[v["nid"] == norm_id("SEBI/HO/DDHS-PoD-2/P/CIR/2024/43")]
    for _, r in probe.iterrows():
        t = str(r["text"])
        out(f"probe REIT master 2024/43: chars={len(t)} excerpt={r['excerpt']} "
            f"has 'August 22, 2024'={'August 22, 2024' in t} has 'November 13, 2024'={'November 13, 2024' in t}")
    chunks = pd.read_parquet(raw / "chunks" / "chunks.parquet", columns=["doc_id", "text"])
    ids_exact, ids_norm = set(v["circular_number"]), set(v["nid"])
    out(f"chunks={len(chunks)}; doc_id found in corpus circular_number: {chunks['doc_id'].isin(ids_exact).mean():.3f}; "
        f"after normalising: {chunks['doc_id'].map(norm_id).isin(ids_norm).mean():.3f}")
    bad = chunks.loc[~chunks["doc_id"].isin(ids_exact), "doc_id"].drop_duplicates().head(3).tolist()
    if bad:
        out(f"example doc_ids not in corpus: {bad}")
    chunks["n"] = chunks["text"].str.len()
    clen = chunks.groupby("doc_id")["n"].sum()
    v["chunk_chars"] = v["circular_number"].map(clen)
    ratio = v["chunk_chars"] / v["text_chars"].where(v["text_chars"] > 0)
    out(f"documents with no chunks: {int(v['chunk_chars'].isna().sum())}")
    out("chunk chars / corpus text chars:\n" + ratio.describe().round(2).to_string())
    out("excerpt flag vs ratio > 1.5 (chunks hold much more text than corpus):\n"
        + pd.crosstab(v["excerpt"], (ratio > 1.5).rename("ratio>1.5")).to_string())

    # ---- 4. dataset issue_date vs the first date in the document's own header ----
    first = pd.to_datetime(v["text"].fillna("").map(lambda t: parse_date(t[:400])))
    has = first.notna() & v["issue_dt"].notna()
    mism = has & (first != v["issue_dt"])
    out("\n=== 4. ISSUE DATE VS HEADER DATE (first date in first 400 chars) ===")
    out(f"header date found={int(first.notna().sum())}; equals dataset issue_date={int((has & ~mism).sum())}; "
        f"differs={int(mism.sum())}; no header date={int(first.isna().sum())}; dataset date missing={int(v['issue_dt'].isna().sum())}")
    shown = v.loc[mism, ["circular_number", "issue_date", "circular_type"]].assign(header_date=first[mism].dt.date)
    out(shown.head(20).to_string(index=False))

    # ---- 5. does the document's own header contain the id we gave it? ----
    heads = v["text"].fillna("").str[:800].map(lambda t: re.sub(r"\s+", "", t).lower())
    missing = [id_tail(n) not in h for n, h in zip(v["circular_number"], heads)]
    v["id_in_header"] = [not m for m in missing]
    out("\n=== 5. ID IN OWN HEADER (last two path segments) ===")
    out(f"id not found in first 800 chars: {sum(missing)} of {len(v)}")
    bad = v[~v["id_in_header"]]
    for _, r in bad.head(25).iterrows():
        out(f"  {r['circular_number']}  |  {' '.join(str(r['text'])[:90].split())!r}")

    # ---- 6. consolidation-cutoff wording on masters ----
    masters = v[v["circular_type"] == MASTER].copy()
    masters["lag"] = (masters["version_date_lb"] - masters["h_cutoff"]).dt.days
    stale, none = masters[masters["lag"] >= 300], masters[masters["h_cutoff"].isna()]
    out("\n=== 6. CUTOFF PROBE ===")
    out(f"masters={len(masters)}; no cutoff found={len(none)}; stale cutoff (>=300 days before version)={len(stale)}")
    for _, r in pd.concat([stale, none.sample(min(8, len(none)), random_state=cfg.seed)]).iterrows():
        sents = re.findall(r"[^.]*consolidat[^.]*\.", str(r["text"])[:4000], flags=re.I | re.S)
        out(f"-- {r['circular_number']} issued {str(r['issue_dt'])[:10]} cutoff_found={str(r['h_cutoff'])[:10]}")
        for s in sents[:3]:
            out("   " + " ".join(s.split())[:300])
        if not sents:
            out("   (no sentence containing 'consolidat' in the first 4000 chars)")

    keep = ["circular_number", "circular_type", "issue_date", "h_issued", "h_updated", "h_cutoff", "url_gap", "num_year",
            "num_gap", "dated_ref", *RULES, "suspect", "rules", "version_date_lb", "version_date_source", "work_key",
            "id_in_header"]
    interim.mkdir(parents=True, exist_ok=True)
    v[keep].to_csv(interim / "doc_versions.csv", index=False, encoding="utf-8-sig")
    (interim / "hygiene_report.txt").write_text("\n".join(LINES), encoding="utf-8")
    print(f"\nSaved report and doc_versions.csv to {interim}")


if __name__ == "__main__":
    main()