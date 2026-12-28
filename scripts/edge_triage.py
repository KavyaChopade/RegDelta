"""Step 4: edge triage, master series, missing-target census, verification sheets.

Writes to data/interim: edge_triage.txt, reversed_edges_all.csv,
verify_random_50.csv, verify_reversed_20.csv  (all contain SEBI text: keep local).
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict

import pandas as pd

from regdelta.config import load_config
from regdelta.ingest.graph import components
from regdelta.ingest.ids import build_dept_regex, dept_from_number, norm_id

LINES: list[str] = []
RECENT_FROM = "2025-01-01"
MASTER = "MASTER_CIRCULAR"
EFF = {
    "immediate effect": r"immediate effect|effective immediately|into force immediately",
    "with effect from / w.e.f": r"with effect from|w\.e\.f",
    "come into force/effect": r"comes? into (?:force|effect)",
    "effective from/on/date": r"effective (?:from|date|on)",
    "applicable/apply from": r"applicable (?:from|with effect)|shall apply from",
}


def out(msg: str = "") -> None:
    """Print a line and keep it for the saved report."""
    print(msg)
    LINES.append(msg)


def year_of(nid: str) -> int | None:
    """Approximate year of a circular: the last 4-digit 19xx/20xx token in its number."""
    years = re.findall(r"(?:19|20)\d{2}", nid)
    return int(years[-1]) if years else None


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    pd.set_option("display.width", 200)
    cfg = load_config()
    raw, interim = cfg.paths.raw, cfg.paths.interim
    corpus = pd.read_parquet(raw / "corpus" / "corpus.parquet")
    lin = pd.read_parquet(raw / "lineage" / "lineage.parquet")
    cit = pd.read_parquet(raw / "citation-normalization" / "citation-normalization.parquet")

    # ---- A. identifiers and departments ----
    corpus["nid"] = corpus["circular_number"].map(norm_id)
    corpus["issue_dt"] = pd.to_datetime(corpus["issue_date"], errors="coerce")
    given = corpus["issuing_department"].str.strip().str.upper()
    pat = build_dept_regex(set(given.dropna()))
    corpus["dept_num"] = corpus["circular_number"].map(lambda n: dept_from_number(n, pat))
    both = given.notna() & corpus["dept_num"].notna()
    out("=== A. DEPARTMENT FROM CIRCULAR NUMBER ===")
    out(f"parsed from number: {int(corpus['dept_num'].notna().sum())}/{len(corpus)}; "
        f"agrees with given where both exist: {(given[both] == corpus['dept_num'][both]).mean():.3f}")
    out(f"given missing={int(given.isna().sum())}; recovered from number="
        f"{int((given.isna() & corpus['dept_num'].notna()).sum())}")
    corpus["dept"] = given.fillna(corpus["dept_num"])
    out("department after recovery:\n" + corpus["dept"].fillna("UNKNOWN").value_counts().head(15).to_string())

    uniq = corpus.drop_duplicates("nid").set_index("nid")
    ids = set(uniq.index)

    lin["snid"] = lin["source_circular"].map(norm_id)
    lin["tnid"] = lin["target_circular"].map(norm_id)
    lin = lin.drop_duplicates(["snid", "relation", "tnid"]).copy()
    lin["s_dt"] = lin["snid"].map(uniq["issue_dt"])
    lin["t_dt"] = lin["tnid"].map(uniq["issue_dt"])
    lin["in_corpus"] = lin["tnid"].isin(ids)
    usable = lin[lin["in_corpus"]].copy()
    usable["s_type"] = usable["snid"].map(uniq["circular_type"])
    usable["t_type"] = usable["tnid"].map(uniq["circular_type"])
    usable["t_status"] = usable["tnid"].map(uniq["supersession_status"])
    usable["rev"] = usable["s_dt"] < usable["t_dt"]
    out(f"\nunique edges={len(lin)}; usable (target in corpus)={len(usable)}")

    # ---- B. reversed-date edges ----
    rev = usable[usable["rev"]].copy()
    rev["gap_days"] = (rev["t_dt"] - rev["s_dt"]).dt.days
    out("\n=== B. REVERSED-DATE EDGES (source issued before target) ===")
    out(f"count={len(rev)} of {len(usable)}; unique sources={rev['snid'].nunique()}")
    out("source type x target type:\n" + pd.crosstab(rev["s_type"], rev["t_type"]).to_string())
    out("relation:\n" + rev["relation"].value_counts().to_string())
    out("gap in days:\n" + rev["gap_days"].describe().round(0).to_string())
    out("sources with most reversed edges:\n" + rev["snid"].value_counts().head(5).to_string())

    # ---- C. sources on chronologically clean edges ----
    clean = usable[usable["s_dt"].notna() & usable["t_dt"].notna() & (usable["s_dt"] > usable["t_dt"])]
    src = clean.groupby("snid").agg(n_edges=("tnid", "size"), s_type=("s_type", "first"), s_dt=("s_dt", "first"))
    src["year"] = src["s_dt"].dt.year
    src["kind"] = src["s_type"].eq(MASTER).map({True: "master", False: "non-master"})
    out("\n=== C. SOURCES WITH >=1 CHRONOLOGICALLY CLEAN USABLE EDGE ===")
    out(f"clean edges={len(clean)}; unique sources={len(src)}")
    out("by type:\n" + src["s_type"].value_counts().to_string())
    out("year x kind:\n" + pd.crosstab(src["year"], src["kind"]).to_string())
    out("edges per source:\n" + src["n_edges"].describe().round(1).to_string())

    # ---- D. master series ----
    mm = clean[(clean["s_type"] == MASTER) & (clean["t_type"] == MASTER)]
    rows = []
    for c in components(zip(mm["snid"], mm["tnid"])):
        sdf = uniq.loc[list(c), ["issue_dt", "subject", "dept"]].sort_values("issue_dt", na_position="first")
        non_master = clean[clean["snid"].isin(c) & (clean["t_type"] != MASTER)]["tnid"].nunique()
        rows.append({"versions": len(c), "first": str(sdf["issue_dt"].min())[:10],
                     "last": str(sdf["issue_dt"].max())[:10], "dept": sdf["dept"].mode().iloc[0]
                     if sdf["dept"].notna().any() else "?", "non_master_targets": non_master,
                     "latest_subject": str(sdf.iloc[-1]["subject"])[:60]})
    out("\n=== D. MASTER SERIES (components of master->master clean edges) ===")
    if rows:
        sdf_all = pd.DataFrame(rows).sort_values(["versions", "non_master_targets"], ascending=False)
        out(f"series={len(sdf_all)}; with >=3 versions={int((sdf_all['versions'] >= 3).sum())}")
        out(sdf_all.head(20).to_string(index=False))
    else:
        out("no master->master clean edges")

    # ---- E. missing targets ----
    miss = lin[~lin["in_corpus"]]
    out("\n=== E. MISSING TARGETS ===")
    out(f"edges to missing targets={len(miss)}; distinct missing targets={miss['tnid'].nunique()}")
    yrs = miss.drop_duplicates("tnid")["tnid"].map(year_of)
    out("distinct missing targets by approx year:\n" + yrs.value_counts(dropna=False).sort_index().to_string())
    recent = lin[lin["s_dt"] >= RECENT_FROM]
    g = recent.groupby("snid").agg(n_edges=("tnid", "size"), n_usable=("in_corpus", "sum"))
    out(f"recent sources (>= {RECENT_FROM}) with any edge={len(g)}; with >=1 usable={int((g['n_usable'] > 0).sum())}; "
        f"none usable={int((g['n_usable'] == 0).sum())}")
    none = recent[recent["snid"].isin(g.index[g["n_usable"] == 0])]
    out("missing targets per recent source with no usable edge:\n"
        + none.groupby("snid")["tnid"].nunique().describe().round(1).to_string())
    out("missing targets cited by most recent sources:\n"
        + miss[miss["s_dt"] >= RECENT_FROM].groupby("tnid")["snid"].nunique().sort_values(ascending=False).head(10).to_string())

    # ---- F. explicit references ----
    cit["snid"] = cit["source_doc_id"].map(norm_id)
    cit["tnid"] = cit["normalized_circular_number"].map(norm_id)
    cited = set(zip(cit["snid"], cit["tnid"]))
    edge_pairs = set(zip(lin["snid"], lin["tnid"]))
    both_n = len(cited & edge_pairs)
    out("\n=== F. EXPLICIT REFERENCES ===")
    out(f"distinct cited pairs={len(cited)}; edges={len(edge_pairs)}; "
        f"edges whose target is cited in the source={both_n / len(edge_pairs):.3f}; "
        f"cited pairs that became edges={both_n / len(cited):.3f}")
    usable["explicit"] = [(s, t) in cited for s, t in zip(usable["snid"], usable["tnid"])]
    out("explicit share of usable edges by source type:\n" + usable.groupby("s_type")["explicit"].mean().round(3).to_string())

    # ---- G. effective-date phrases ----
    text = corpus["text"].fillna("")
    flags = pd.DataFrame({k: text.str.contains(v, case=False, regex=True) for k, v in EFF.items()})
    none_any = ~flags.any(axis=1)
    out("\n=== G. EFFECTIVE-DATE PHRASES (document level) ===")
    out("circulars containing each phrase family:\n" + flags.sum().to_string())
    out(f"circulars with NONE of them={int(none_any.sum())} of {len(corpus)}")
    out("share with none, by type:\n" + none_any.groupby(corpus["circular_type"]).mean().round(2).to_string())

    # ---- H. label contradictions ----
    odd = corpus[(corpus["supersession_status"] == "superseded") & (corpus["validity_status"] == "current")]
    out("\n=== H. LABEL CONTRADICTIONS ===")
    out(f"superseded-but-current={len(odd)}; by type:\n" + odd["circular_type"].value_counts().to_string())
    out(odd[["circular_number", "issue_date", "circular_type"]].head(15).to_string(index=False))
    bad_t = usable[usable["t_status"] != "superseded"]
    out("targets of usable edges not marked superseded:\n"
        + bad_t[["source_circular", "relation", "target_circular", "t_status"]].to_string(index=False))

    # ---- I. near-miss matching ----
    def digits(n: str) -> tuple[str, ...]:
        return tuple(re.findall(r"\d+", n))

    keys: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for n in ids:
        keys[digits(n)].append(n)
    out("\n=== I. NEAR-MISS ID MATCHES (same digits and department, different text) ===")
    shown = 0
    for t in miss["tnid"].drop_duplicates():
        for c in keys.get(digits(t), []):
            if c != t and dept_from_number(c, pat) == dept_from_number(t, pat):
                out(f"  {t}  ~  {c}")
                shown += 1
        if shown >= 20:
            break
    if shown == 0:
        out("  none found")

    # ---- K. known-truth probe from Step 1 ----
    probe = norm_id("SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2025/81")
    out("\n=== K. KNOWN-TRUTH PROBE: RA Investor Charter 2025/81 ===")
    out("(we verified in Step 1: rescinds the 2021 circular, amends Clause 5 of the 2024 master)")
    out(f"in corpus: {probe in ids}")
    out(lin[lin["snid"] == probe][["relation", "target_circular", "in_corpus"]].to_string(index=False))

    # ---- J. verification sheets ----
    ctx = dict(zip(zip(cit["snid"], cit["tnid"]), cit["context_window"]))

    def make_sheet(df: pd.DataFrame) -> pd.DataFrame:
        sh = pd.DataFrame({
            "source": df["source_circular"], "source_date": df["s_dt"].dt.strftime("%Y-%m-%d"),
            "source_url": df["snid"].map(uniq["source_url"]), "relation_in_dataset": df["relation"],
            "target": df["target_circular"], "target_date": df["t_dt"].dt.strftime("%Y-%m-%d"),
            "target_url": df["tnid"].map(uniq["source_url"]),
            "context_in_source": [ctx.get((s, t), "") for s, t in zip(df["snid"], df["tnid"])],
        })
        for col in ("found_in_source_text", "actual_relation", "direction_ok", "target_correct", "notes"):
            sh[col] = ""
        return sh.reset_index(drop=True)

    is_master = usable["s_type"] == MASTER
    m, o = usable[is_master], usable[~is_master]
    random50 = pd.concat([m.sample(min(25, len(m)), random_state=cfg.seed),
                          o.sample(min(25, len(o)), random_state=cfg.seed)])
    rest = rev[~rev.index.isin(random50.index)]
    rev20 = rest.sample(min(20, len(rest)), random_state=cfg.seed)
    interim.mkdir(parents=True, exist_ok=True)
    make_sheet(random50).to_csv(interim / "verify_random_50.csv", index=False, encoding="utf-8-sig")
    make_sheet(rev20).to_csv(interim / "verify_reversed_20.csv", index=False, encoding="utf-8-sig")
    make_sheet(rev).to_csv(interim / "reversed_edges_all.csv", index=False, encoding="utf-8-sig")
    out(f"\nSheets written: random50={len(random50)} (master {min(25, len(m))} + other {min(25, len(o))}), "
        f"reversed20={len(rev20)}")
    (interim / "edge_triage.txt").write_text("\n".join(LINES), encoding="utf-8")
    print(f"Saved report to {interim / 'edge_triage.txt'}")


if __name__ == "__main__":
    main()