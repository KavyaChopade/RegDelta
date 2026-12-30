from datetime import date

from regdelta.ingest.dates import (extract_header_dates, latest_dated_ref, number_year, parse_date,
                                   url_month_year, work_key_from_url)


def test_parse_date_formats():
    assert parse_date("on July 11, 2023 by") == date(2023, 7, 11)
    assert parse_date("30 January 2026") == date(2026, 1, 30)
    assert parse_date("Sept 4th, 2023") == date(2023, 9, 4)
    assert parse_date("no date here") is None


def test_parse_date_no_space_after_comma():
    assert parse_date("June 23,2023") == date(2023, 6, 23)
    assert parse_date("8 March,2022") == date(2022, 3, 8)


def test_header_dates_synthetic():
    t = ("MASTER CIRCULAR\nHO/00/2026 Issued on: July 11, 2023\nLast updated on: January 30, 2026\n"
         "consolidating all relevant circulars issued till June 30, 2023. "
         "updated to include all relevant circulars that were issued till December 30, 2025.")
    h = extract_header_dates(t)
    assert h == {"issued_on": date(2023, 7, 11), "last_updated": date(2026, 1, 30), "cutoff": date(2025, 12, 30)}


def test_issued_on_in_body_text_is_not_a_header():
    t = "MASTER CIRCULAR\nThe earlier circular was issued on October 6, 2023 and is rescinded."
    assert extract_header_dates(t)["issued_on"] is None


def test_adjacent_labels_are_not_swallowed():
    t = "issued till May 1, 2020 and issued till June 2, 2021"
    assert extract_header_dates(t)["cutoff"] == date(2021, 6, 2)


def test_header_missing():
    assert extract_header_dates("plain circular text") == {"issued_on": None, "last_updated": None, "cutoff": None}


def test_latest_dated_ref_ignores_effective_from():
    t = "vide circular X dated March 8, 2022 and Y dated Aug 22, 2024; effective from January 1, 2030"
    assert latest_dated_ref(t) == date(2024, 8, 22)


def test_number_year():
    assert number_year("SEBI/HO/DDHS/PoD1/P/CIR/2023/119") == 2023
    assert number_year("HO/49/14/14(7)2025-CFD-POD2/I/3762/2026") == 2026
    assert number_year("SEBI/HO/OIAE/OIAE_IAD-3/P/CIR/2026/12676") == 2026
    assert number_year("no year") is None


def test_url_helpers():
    u = "https://www.sebi.gov.in/legal/master-circulars/jan-2026/master-circular-for-mutual-funds_100491.html"
    assert url_month_year(u) == (2026, 1)
    assert work_key_from_url(u) == "master-circular-for-mutual-funds"
    u2 = "https://x/legal/master-circulars/may-2024/master-circular-for-reits-updated-_88507.html"
    assert work_key_from_url(u2) == "master-circular-for-reits"