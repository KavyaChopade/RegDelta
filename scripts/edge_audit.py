"""Step 3: audit lineage edges. Prints a report and saves it as UTF-8 to data/interim/edge_audit.txt."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

import pandas as pd

from regdelta.config import load_config

LINES: list[str] = []
HELDOUT_FROM = "2025-01-01"  # provisional "recent" cutoff; the real held-out split is decided later

AREAS = {
    "research analyst": r"research analyst",
    "mutual fund": r"mutual fund",
    "investment adviser": r"investment advis",
    "stock broker": r"stock ?broker",
    "portfolio manager": r"portfolio manager",
    "listed entity": r"listed entit",
    "depository": r"depositor",
    "alternative investment fund": r"alternative investment fund",
    "reit/invit": r"real estate investment trust|infrastructure investment trust",
}


def out(msg: str = "") -> None:
    """Print a line and remember it for the saved report."""
    print(msg)
    LINES.append(msg)


def norm_id(s: str) -> str:
    """Lowercase, strip whitespace and a leading 'sebi/' so different formats compare equal."""
    s = re.sub(r"\s+", "", str(s)).lower()
    return s[5:] if s.startswith("sebi/") else s


def components(edges: pd.DataFrame) -> list[set[str]]:
    """Group circulars into connected lineages (union-find over source/target ids)."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for s, t in zip(edges["snid"], edges["tnid"]):
        parent[find(s)] = find(t)
    groups: dict[str, set[str]] = defaultdict(set)
    for node in list(parent):
        groups[find(node)].add(node)
    return list(groups.values())


def lineage_report(edges: pd.DataFrame, dt: pd.Series, label: str) -> None:
    """Summarise lineage sizes and held-out candidates for one set of usable edges."""
    comps = components(edges)
    sizes = Counter(len(c) for c in comps)
    good = [c for c in comps if len(c) >= 3 and len({dt.get(n) for n in c if pd.notna(dt.get(n))}) >= 2]
    heldout = edges[pd.to_datetime(edges["s_dt"]) >= HELDOUT_FROM]["snid"].nunique()
    out(f"[{label}] usable edges={len(edges)} components={len(comps)} "
        f"size>=3 with >=2 dates={len(good)} largest={max(sizes) if sizes else 0} "
        f"held-out candidate sources (issued >= {HELDOUT_FROM})={heldout}")
    out(f"    component size histogram: {dict(sorted(sizes.items()))}")


def main() -> None:
    cfg = load_config()
    raw, interim = cfg.paths.raw, cfg.paths.interim
    corpus = pd.read_parquet(raw / "corpus" / "corpus.parquet")
    lin = pd.read_parquet(raw / "lineage" / "lineage.parquet")

    corpus["nid"] = corpus["circular_number"].map(norm_id)
    corpus["issue_dt"] = pd.to_datetime(corpus["issue_date"], errors="coerce")

    out("=== CORPUS ===")
    out(f"rows={len(corpus)} unique circular_number={corpus['circular_number'].nunique()} "
        f"unique normalised={corpus['nid'].nunique()}")
    out("circular_type:\n" + corpus["circular_type"].value_counts().to_string())
    out("status x validity:\n" + pd.crosstab(corpus["supersession_status"], corpus["validity_status"]).to_string())
    out("issue year:\n" + corpus["issue_dt"].dt.year.value_counts().sort_index().to_string())
    out("issuing_department (top 12):\n" + corpus["issuing_department"].fillna("MISSING").value_counts().head(12).to_string())

    uniq = corpus.drop_duplicates("nid").set_index("nid")
    dt, ctype, status = uniq["issue_dt"], uniq["circular_type"], uniq["supersession_status"]
    ids = set(uniq.index)

    lin["snid"] = lin["source_circular"].map(norm_id)
    lin["tnid"] = lin["target_circular"].map(norm_id)
    lin["target_in_corpus_mine"] = lin["tnid"].isin(ids)
    lin["source_in_corpus"] = lin["snid"].isin(ids)
    lin["s_dt"] = lin["snid"].map(dt)
    lin["t_dt"] = lin["tnid"].map(dt)

    out("\n=== LINEAGE (all edges) ===")
    out(f"edges={len(lin)} relations={dict(lin['relation'].value_counts())}")
    out(f"exact duplicate edges={int(lin.duplicated(['snid', 'relation', 'tnid']).sum())} "
        f"self-loops={int((lin['snid'] == lin['tnid']).sum())} "
        f"sources not in corpus={int((~lin['source_in_corpus']).sum())}")
    out("pipeline target_in_corpus (rows) vs mine (cols):\n"
        + pd.crosstab(lin["target_in_corpus"], lin["target_in_corpus_mine"]).to_string())
    out("source type x target_in_corpus(mine):\n"
        + pd.crosstab(lin["snid"].map(ctype).fillna("SOURCE_MISSING"), lin["target_in_corpus_mine"]).to_string())

    usable = lin[lin["target_in_corpus_mine"] & lin["source_in_corpus"]].drop_duplicates(["snid", "relation", "tnid"])
    out("\n=== USABLE EDGES (both endpoints in corpus) ===")
    out(f"usable={len(usable)} by relation={dict(usable['relation'].value_counts())} "
        f"unique sources={usable['snid'].nunique()} unique targets={usable['tnid'].nunique()}")
    out("source type x relation:\n"
        + pd.crosstab(usable["snid"].map(ctype), usable["relation"]).to_string())
    out(f"source issued strictly BEFORE target (impossible)={int((usable['s_dt'] < usable['t_dt']).sum())} "
        f"same day={int((usable['s_dt'] == usable['t_dt']).sum())} "
        f"missing a date={int((usable['s_dt'].isna() | usable['t_dt'].isna()).sum())}")
    out("status of targets of usable edges:\n" + usable["tnid"].map(status).value_counts(dropna=False).to_string())
    has_incoming = set(lin["tnid"])
    stale = uniq[(uniq["supersession_status"] != "in_force") & (~uniq.index.isin(has_incoming))]
    out(f"circulars marked superseded/amended with NO incoming edge at all={len(stale)}")

    out("\n=== LINEAGES ===")
    lineage_report(usable, dt, "ALL AREAS")

    out("\n=== CANDIDATE SUBJECT AREAS (keyword match on subject or first 600 chars of text) ===")
    haystack = corpus["subject"].fillna("") + " " + corpus["text"].str[:600]
    for name, pat in AREAS.items():
        flag = haystack.str.contains(pat, case=False, regex=True)
        area_ids = set(corpus.loc[flag, "nid"])
        e = usable[usable["snid"].isin(area_ids) & usable["tnid"].isin(area_ids)]
        out(f"--- {name}: matching circulars={len(area_ids)}")
        lineage_report(e, dt, name)

    interim.mkdir(parents=True, exist_ok=True)
    (interim / "edge_audit.txt").write_text("\n".join(LINES), encoding="utf-8")
    print(f"\nSaved to {interim / 'edge_audit.txt'}")


if __name__ == "__main__":
    main()