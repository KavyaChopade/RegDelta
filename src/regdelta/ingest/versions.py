"""Version dates: five detectors and the leak-safe version date (a lower bound).

A corpus row is one VERSION of a document. SEBI updates some documents in place (mostly master
circulars) and keeps the ORIGINAL issue date, so the recorded date can be earlier than the text.
`version_date_lb` is the earliest date the text can have been published; filtering retrieval on it
never leaks future content (it can only hide content, which is the safe direction).
"""
from __future__ import annotations

import pandas as pd

from regdelta.ingest.dates import extract_header_dates, latest_dated_ref, number_year, url_month_year

RULES = ["r_header", "r_url", "r_number", "r_dated_ref", "r_cutoff"]
_DAY = pd.Timedelta(days=1)


def build_doc_versions(corpus: pd.DataFrame) -> pd.DataFrame:
    """Return `corpus` plus parsed dates, rule flags, `suspect`, `rules`, `version_date_lb`, `version_date_source`.

    Required columns: circular_number, issue_date, source_url, text.
    """
    df = corpus.copy()
    df["issue_dt"] = pd.to_datetime(df["issue_date"], errors="coerce")
    text = df["text"].fillna("")

    hdr = text.map(extract_header_dates)
    for key, col in (("issued_on", "h_issued"), ("last_updated", "h_updated"), ("cutoff", "h_cutoff")):
        df[col] = pd.to_datetime(hdr.map(lambda h, k=key: h[k]))
    ym = df["source_url"].map(url_month_year)
    df["url_gap"] = pd.Series(
        [(t[0] * 12 + t[1]) - (d.year * 12 + d.month) if (t and pd.notna(d)) else None
         for t, d in zip(ym, df["issue_dt"])], index=df.index, dtype="float")
    df["num_year"] = pd.to_numeric(df["circular_number"].map(number_year), errors="coerce")
    df["num_gap"] = df["num_year"] - df["issue_dt"].dt.year
    df["dated_ref"] = pd.to_datetime(text.map(latest_dated_ref))

    base = df["h_issued"].fillna(df["issue_dt"])
    df["r_header"] = df["h_updated"].notna() & (df["h_updated"] > base)
    df["r_url"] = df["url_gap"] >= 2
    df["r_number"] = df["num_gap"] >= 1
    df["r_dated_ref"] = df["dated_ref"] > df["issue_dt"] + pd.Timedelta(days=7)
    df["r_cutoff"] = df["h_cutoff"] > df["issue_dt"] + pd.Timedelta(days=7)  # cannot consolidate the future
    df["suspect"] = df[RULES].any(axis=1)
    df["rules"] = df[RULES].apply(lambda r: "+".join(c[2:] for c in RULES if r[c]), axis=1)

    df["url_start"] = pd.to_datetime(pd.Series(
        [pd.Timestamp(t[0], t[1], 1) if (t and r) else pd.NaT for t, r in zip(ym, df["r_url"])], index=df.index))
    df["num_start"] = pd.to_datetime(pd.Series(
        [pd.Timestamp(int(y), 1, 1) if (pd.notna(y) and r) else pd.NaT
         for y, r in zip(df["num_year"], df["r_number"])], index=df.index))
    df["cutoff_next"] = df["h_cutoff"].where(df["r_cutoff"]) + _DAY  # published after the cutoff it consolidates

    cols = ["issue_dt", "dated_ref", "h_updated", "url_start", "num_start", "cutoff_next"]
    df["version_date_lb"] = df["issue_dt"]
    df["version_date_source"] = "dataset_issue_date"
    sus, hd = df["suspect"], df["r_header"]
    df.loc[sus, "version_date_lb"] = df.loc[sus, cols].max(axis=1)
    df.loc[sus, "version_date_source"] = "lower_bound"
    others = df[["dated_ref", "cutoff_next", "url_start", "num_start"]].max(axis=1).fillna(pd.Timestamp.min)
    exact = hd & (df["h_updated"] >= others)  # header date is exact only if nothing later is provable
    df.loc[exact, "version_date_lb"] = df.loc[exact, "h_updated"]
    df.loc[exact, "version_date_source"] = "header_last_updated"
    return df