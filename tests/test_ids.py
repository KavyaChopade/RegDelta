from regdelta.ingest.graph import components
from regdelta.ingest.ids import build_dept_regex, dept_from_number, norm_id


def test_norm_id_strips_prefix_case_and_spaces():
    assert norm_id(" SEBI/HO/CFD/PoD2/CIR/P/2023/120 ") == "ho/cfd/pod2/cir/p/2023/120"
    assert norm_id("CIR/CFD/CMD/4/2015") == "cir/cfd/cmd/4/2015"


def test_dept_from_number():
    pat = build_dept_regex({"MRD", "MRD2", "CFD", "MIRSD"})
    assert dept_from_number("SEBI/HO/MRD2/PoD-2/CIR/P/2023/171", pat) == "MRD2"
    assert dept_from_number("SEBI/HO/MRD/MRD-PoD-1/P/CIR/2024/168", pat) == "MRD"
    assert dept_from_number("CIR/CFD/CMD/4/2015", pat) == "CFD"
    assert dept_from_number("12345", pat) is None


def test_components_groups_connected_nodes():
    comps = components([("a", "b"), ("b", "c"), ("x", "y")])
    assert sorted(sorted(c) for c in comps) == [["a", "b", "c"], ["x", "y"]]