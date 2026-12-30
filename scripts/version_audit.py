"""Step 5: corpus-wide version-date audit. Writes data/interim/version_audit.txt and doc_versions.csv."""
from __future__ import annotations

import sys

import pandas as pd

from regdelta.config import load_config
from regdelta.ingest.dates import (extract_header_dates, latest_dated_ref, number_year,
                                   url_month_year, work_key_from_url)
from regdelta.ingest.ids import norm_id

LINES: list[str] = []
MASTER = "MASTER_CIRCULAR"
RECENT_FROM = pd.Timestamp("2025-01-01")
RULES = ["r_header", "r_url", "r_number", "r_dated_ref"]


def out(msg: str = "") -> None:
    """Print a line and keep it for the saved report."""
    print(msg)
    LINES.append(msg)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    pd.set_option("display.width", 200)
    cfg = load_config()
    raw, interim = cfg.paths.raw, cfg.paths.interim
    corpus = pd.read_parquet(raw / "corpus" / "corpus.parquet")
    lin = pd.read_parquet(raw / "lineage" / "lineage.parquet")
    cit = pd.read_parquet(raw / "citation-normalization" / "citation-normalization.parquet")
    corpus["nid"] = corpus["circular_number"].map(norm_id)
    corpus["issue_dt"] = pd.to_datetime(corpus["issue_date"], errors="coerce")
    text = corpus["text"].fillna("")

    # ---- 1. parse every document ----
    hdr = text.map(extract_header_dates)
    for key, col in (("issued_on", "h_issued"), ("last_updated", "h_updated"), ("cutoff", "h_cutoff")):
        corpus[col] = pd.to_datetime(hdr.map(lambda h, k=key: h[k]))
    ym = corpus["source_url"].map(url_month_year)
    corpus["url_gap"] = pd.Series(
        [(t[0] * 12 + t[1]) - (d.year * 12 + d.month) if (t and pd.notna(d)) else None
         for t, d in zip(ym, corpus["issue_dt"])], index=corpus.index, dtype="float")
    corpus["num_year"] = pd.to_numeric(corpus["circular_number"].map(number_year), errors="coerce")
    corpus["num_gap"] = corpus["num_year"] - corpus["issue_dt"].dt.year
    corpus["dated_ref"] = pd.to_datetime(text.map(latest_dated_ref))

    base = corpus["h_issued"].fillna(corpus["issue_dt"])
    corpus["r_header"] = corpus["h_updated"].notna() & (corpus["h_updated"] > base + pd.Timedelta(days=31))
    corpus["r_url"] = corpus["url_gap"] >= 2
    corpus["r_number"] = corpus["num_gap"] >= 1
    corpus["r_dated_ref"] = corpus["dated_ref"] > corpus["issue_dt"] + pd.Timedelta(days=7)
    corpus["suspect"] = corpus[RULES].any(axis=1)
    corpus["rules"] = corpus[RULES].apply(lambda r: "+".join(c[2:] for c in RULES if r[c]), axis=1)

    corpus["url_start"] = pd.to_datetime(pd.Series(
        [pd.Timestamp(t[0], t[1], 1) if (t and r) else pd.NaT for t, r in zip(ym, corpus["r_url"])],
        index=corpus.index))
    corpus["num_start"] = pd.to_datetime(pd.Series(
        [pd.Timestamp(int(y), 1, 1) if (pd.notna(y) and r) else pd.NaT
         for y, r in zip(corpus["num_year"], corpus["r_number"])], index=corpus.index))
    cols = ["issue_dt", "dated_ref", "h_updated", "url_start", "num_start"]
    corpus["version_date_lb"] = corpus["issue_dt"]
    corpus["version_date_source"] = "dataset_issue_date"
    sus, hd = corpus["suspect"], corpus["r_header"]
    corpus.loc[sus, "version_date_lb"] = corpus.loc[sus, cols].max(axis=1)
    corpus.loc[sus, "version_date_source"] = "lower_bound"
    corpus.loc[hd, "version_date_lb"] = corpus.loc[hd, "h_updated"]
    corpus.loc[hd, "version_date_source"] = "header_last_updated"

    # ---- 2. report ----
    masters = corpus["circular_type"] == MASTER
    both = corpus["h_issued"].notna() & corpus["issue_dt"].notna()
    out("=== 1. VERSION SUSPECTS ===")
    out(f"documents={len(corpus)}; suspect={int(sus.sum())} ({sus.mean():.1%})")
    out("rule hits:\n" + corpus[RULES].sum().to_string())
    out("rule combinations among suspects:\n" + corpus.loc[sus, "rules"].value_counts().to_string())
    out("suspect by type:\n" + pd.crosstab(corpus["circular_type"], sus).to_string())
    out(f"header found: issued_on={int(corpus['h_issued'].notna().sum())} "
        f"last_updated={int(corpus['h_updated'].notna().sum())} cutoff={int(corpus['h_cutoff'].notna().sum())}; "
        f"masters with a cutoff={int((masters & corpus['h_cutoff'].notna()).sum())}/{int(masters.sum())}")
    out(f"where header 'Issued on' exists ({int(both.sum())}): dataset issue_date equals it in "
        f"{(corpus.loc[both, 'h_issued'] == corpus.loc[both, 'issue_dt']).mean():.3f}")
    out("version_date_source:\n" + corpus["version_date_source"].value_counts().to_string())

    known = [norm_id(x) for x in ["HO/49/14/14(7)2025-CFD-POD2/I/3762/2026", "SEBI/HO/DDHS/PoD1/P/CIR/2023/119",
                                  "HO/49/14/14(2)2026-CFD-POD2/I/4518/2026", "SEBI/HO/CFD/PoD2/CIR/P/0155"]]
    out("\nparser check on documents we examined:")
    out(corpus[corpus["nid"].isin(known)][["circular_number", "issue_date", "h_issued", "h_updated", "h_cutoff",
                                           "version_date_lb", "rules"]].to_string(index=False))

    jan1 = (corpus["issue_dt"].dt.month == 1) & (corpus["issue_dt"].dt.day == 1)
    out(f"\n=== 2. DATE/ID CONFLICTS ===\nissue_date on Jan 1: {int(jan1.sum())}")
    out(corpus.loc[jan1, ["circular_number", "issue_date", "circular_type"]].head(15).to_string(index=False))
    conf = corpus[corpus["num_gap"] <= -2]
    out(f"number year >=2 years before issue year: {len(conf)}")
    out(conf[["circular_number", "issue_date", "num_year"]].head(15).to_string(index=False))
    ys = corpus["circular_number"].str.extract(r"/((?:19|20)\d{2})/0*(\d+)\s*$").dropna()
    dup = ys.duplicated(keep=False)
    out(f"numbers ending /YEAR/SERIAL: {len(ys)}; with a duplicate (year,serial): {int(dup.sum())}")
    out(corpus.loc[ys[dup].index, ["circular_number", "issue_date"]].sort_values("circular_number").head(10).to_string(index=False))

    # ---- 3. edges with corrected source dates ----
    uniq = corpus.drop_duplicates("nid").set_index("nid")
    lin["snid"] = lin["source_circular"].map(norm_id)
    lin["tnid"] = lin["target_circular"].map(norm_id)
    lin = lin.drop_duplicates(["snid", "relation", "tnid"])
    usable = lin[lin["tnid"].isin(uniq.index)].copy()
    usable["s_issue"] = usable["snid"].map(uniq["issue_dt"])
    usable["s_ver"] = usable["snid"].map(uniq["version_date_lb"])
    usable["t_issue"] = usable["tnid"].map(uniq["issue_dt"])
    before, after = usable["s_issue"] < usable["t_issue"], usable["s_ver"] < usable["t_issue"]
    out("\n=== 3. CHRONOLOGY WITH SOURCE VERSION DATES ===")
    out(f"usable edges={len(usable)}; reversed before={int(before.sum())}; after={int(after.sum())}; "
        f"fixed={int((before & ~after).sum())}")
    left = usable[after]
    out("still reversed (target date wrong or version undetected):")
    out(left.assign(snid=left["snid"].str[-34:], tnid=left["tnid"].str[-34:])[["snid", "s_ver", "tnid", "t_issue"]]
        .head(25).to_string(index=False))
    ok_b = usable[usable["s_issue"] > usable["t_issue"]]
    ok_a = usable[usable["s_ver"] > usable["t_issue"]]
    out(f"consistent edges: before={len(ok_b)} after={len(ok_a)}; sources: before={ok_b['snid'].nunique()} "
        f"after={ok_a['snid'].nunique()}")
    out(f"recent sources (>= {RECENT_FROM.date()}): by dataset issue date={ok_b[ok_b['s_issue'] >= RECENT_FROM]['snid'].nunique()} "
        f"| by version date={ok_a[ok_a['s_ver'] >= RECENT_FROM]['snid'].nunique()}")

    # ---- 4. master families ----
    corpus["work_key"] = corpus["source_url"].map(work_key_from_url)
    m = corpus[masters].copy()
    m["work_key"] = m["work_key"].fillna("NO_URL:" + m["subject"].fillna("").str[:50].str.lower())
    fam = m.groupby("work_key").agg(versions=("nid", "size"), first=("issue_dt", "min"),
                                    last_version=("version_date_lb", "max"),
                                    suspect=("suspect", "sum")).sort_values("versions", ascending=False)
    out(f"\n=== 4. MASTER FAMILIES (by URL slug) ===\nfamilies={len(fam)}; >=2 versions={int((fam['versions'] >= 2).sum())}; "
        f">=3 versions={int((fam['versions'] >= 3).sum())}")
    out(fam.rename(index=lambda k: k[:58]).head(25).to_string())
    for k in fam.index[:3]:
        out(f"versions of {k[:58]}:")
        out(m[m["work_key"] == k].sort_values("issue_dt")[["circular_number", "issue_date", "version_date_lb", "h_cutoff"]]
            .to_string(index=False))

    # ---- 5. citation -> edge conversion by source type ----
    cit["snid"] = cit["source_doc_id"].map(norm_id)
    cit["tnid"] = cit["normalized_circular_number"].map(norm_id)
    pairs = cit.drop_duplicates(["snid", "tnid"]).copy()
    edge_pairs = set(zip(lin["snid"], lin["tnid"]))
    pairs["is_edge"] = [(s, t) in edge_pairs for s, t in zip(pairs["snid"], pairs["tnid"])]
    pairs["s_type"] = pairs["snid"].map(uniq["circular_type"])
    out("\n=== 5. CITED PAIRS THAT BECAME EDGES, BY SOURCE TYPE ===")
    out(pairs.groupby("s_type")["is_edge"].agg(pairs="size", share="mean").round(3).to_string())

    # ---- 6. targeted lookups for causes B and C ----
    out("\n=== 6. TARGETED LOOKUPS ===")
    for num in ["CIR/IMD/DF/19/2011", "SEBI/HO/MRD/MRD-PoD-2/P/CIR/2023/99"]:
        r = corpus[corpus["nid"] == norm_id(num)]
        out(f"-- {num}: rows found={len(r)}")
        for _, row in r.iterrows():
            out(f"   issue_date={row['issue_date']} type={row['circular_type']} subject={str(row['subject'])[:90]!r}")
            out(f"   url={row['source_url']}")
            out(f"   text starts: {str(row['text'])[:160]!r}")

    keep = ["circular_number", "circular_type", "issue_date", "h_issued", "h_updated", "h_cutoff", "url_gap",
            "num_year", "num_gap", "dated_ref", *RULES, "suspect", "rules", "version_date_lb",
            "version_date_source", "work_key"]
    interim.mkdir(parents=True, exist_ok=True)
    corpus[keep].to_csv(interim / "doc_versions.csv", index=False, encoding="utf-8-sig")
    (interim / "version_audit.txt").write_text("\n".join(LINES), encoding="utf-8")
    print(f"\nSaved report and doc_versions.csv to {interim}")


if __name__ == "__main__":
    main()