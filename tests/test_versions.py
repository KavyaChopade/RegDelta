import pandas as pd

from regdelta.ingest.versions import build_doc_versions


def _row(number, issue, url, text):
    return {"circular_number": number, "issue_date": issue, "source_url": url, "text": text}


def test_plain_circular_keeps_issue_date():
    df = build_doc_versions(pd.DataFrame([_row(
        "SEBI/HO/X/P/CIR/2023/50", "2023-03-31", "https://s/legal/circulars/mar-2023/a_1.html",
        "CIRCULAR\nrefers to circular dated January 5, 2023.")]))
    r = df.iloc[0]
    assert not r["suspect"]
    assert r["version_date_lb"] == pd.Timestamp("2023-03-31")
    assert r["version_date_source"] == "dataset_issue_date"


def test_updated_master_with_header_gets_exact_updated_date():
    text = ("MASTER CIRCULAR\nHO/49/2026 Issued on: July 11, 2023\nLast updated on: January 30, 2026\n"
            "issued till December 30, 2025. See circular dated April 1, 2025.")
    df = build_doc_versions(pd.DataFrame([_row(
        "HO/49/14/14(7)2025-CFD-POD2/I/3762/2026", "2023-07-11",
        "https://s/legal/master-circulars/jan-2026/m_1.html", text)]))
    r = df.iloc[0]
    assert r["suspect"] and r["r_header"] and r["r_url"] and r["r_number"]
    assert r["version_date_lb"] == pd.Timestamp("2026-01-30")
    assert r["version_date_source"] == "header_last_updated"


def test_in_place_update_without_header_uses_latest_provable_date():
    text = "Master Circular (updated). Inserted vide circular No. 2024/115 dated August 22, 2024."
    df = build_doc_versions(pd.DataFrame([_row(
        "SEBI/HO/DDHS-PoD-2/P/CIR/2024/43", "2024-05-15",
        "https://s/legal/master-circulars/may-2024/m-updated-_1.html", text)]))
    r = df.iloc[0]
    assert r["r_dated_ref"] and not r["r_header"]
    assert r["version_date_lb"] == pd.Timestamp("2024-08-22")
    assert r["version_date_source"] == "lower_bound"


def test_cutoff_after_issue_date_pushes_lower_bound_past_the_cutoff():
    text = ("Master Circular\nLast updated on: August 6, 2024\n"
            "updated to include circulars issued till November 13, 2024.")
    df = build_doc_versions(pd.DataFrame([_row(
        "SEBI/HO/DDHS-PoD-2/P/CIR/2024/43", "2024-05-15", "https://s/legal/master-circulars/may-2024/m_1.html", text)]))
    r = df.iloc[0]
    assert r["r_cutoff"]
    assert r["version_date_lb"] == pd.Timestamp("2024-11-14")
    assert r["version_date_source"] == "lower_bound"


def test_missing_text_and_url_do_not_crash():
    df = build_doc_versions(pd.DataFrame([{"circular_number": "CIR/X/1/2012", "issue_date": None,
                                           "source_url": None, "text": None}]))
    assert not df.iloc[0]["suspect"]