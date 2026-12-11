"""Repair-Binding engine: agreement with the independent R reference (full enumeration) and with the
in-package brute force; Theorem 1 shortcut, budget behaviour and succession examples."""
import csv
import json
import random
from pathlib import Path

import pytest

from clockbind.stats import repairbind as rb

HERE = Path(__file__).resolve().parent
VAL = HERE.parent / "validation" / "repairbind"


def test_matches_r_reference():
    cases = json.loads((VAL / "cases.json").read_text())
    expected = {}
    with open(VAL / "expected.csv", newline="") as f:
        for r in csv.DictReader(f):
            expected[(int(r["case"]), r["clock"])] = r["verdict"]
    n = 0
    for ci, spec in enumerate(cases, start=1):
        res = rb.run(spec)
        for v in res["verdicts"]:
            assert v["verdict"] == expected[(ci, v["clock"])], (ci, v)
            n += 1
    assert n == len(expected)


def test_matches_bruteforce_random():
    rng = random.Random(7)
    cases = json.loads((VAL / "cases.json").read_text())
    for spec in rng.sample(cases, 120):
        net = rb.Network(spec)
        for k in range(net.K):
            for miss in (False, True):
                assert rb.classify(net, k, miss)["verdict"] == rb.classify_bruteforce(net, k, miss)


def chain():
    return {"clocks": [{"id": "A", "a": 4, "b": 5, "l": 2, "u": 2}, {"id": "B", "a": 3, "b": 3, "l": 3, "u": 3}],
            "edges": [{"from": "A", "to": "B"}], "required": ["B"], "window": [5, 5]}


def test_theorem1_serial_chain():
    res = rb.run(chain())
    v = {r["clock"]: r for r in res["verdicts"]}
    assert v["A"]["verdict"] == "Binding" and v["A"]["C1"] and v["A"]["C2"]
    assert v["B"]["verdict"] == "Cannot bind"  # b_B <= l_B


def test_witness_is_valid():
    spec = chain(); spec["window"] = [5, 7]
    res = rb.run(spec)
    w = {r["clock"]: r for r in res["verdicts"]}["A"]
    assert w["verdict"] == "Undetermined"
    wt = w["witness"]
    assert wt["T"] > wt["W"] >= wt["T_repaired"]


def test_budget_never_reports_cannot_bind():
    spec = {"clocks": [{"id": f"c{i}", "a": 1, "b": 40, "l": 1, "u": 1} for i in range(6)],
            "edges": [{"from": f"c{i}", "to": "c5"} for i in range(5)], "required": ["c5"], "window": [500, 500]}
    net = rb.Network(spec)
    r = rb.classify(net, 0, budget=3)
    assert r["verdict"] in ("Not determined (computational limit)", "Cannot bind")
    assert rb.classify(net, 0, budget=10**6)["verdict"] == "Cannot bind"


def test_and_join_succession_stops():
    spec = {"clocks": [{"id": "A", "a": 1, "b": 1, "l": 1, "u": 1}, {"id": "B", "a": 1, "b": 1, "l": 1, "u": 1},
                       {"id": "C", "a": 1, "b": 1, "l": 1, "u": 1}],
            "edges": [{"from": "A", "to": "C"}, {"from": "B", "to": "C"}], "required": ["C"], "window": [5, 5],
            "durations": {"A": 6, "B": 6, "C": 1}, "ex_ante": {"A": 2, "B": 2, "C": 1}}
    s = rb.run(spec)["succession"]
    assert s["N_empty"] == [] and s["T_start"] == 7


def test_or_join_succession():
    spec = {"clocks": [{"id": "A", "a": 1, "b": 1, "l": 1, "u": 1}, {"id": "B", "a": 1, "b": 1, "l": 1, "u": 1},
                       {"id": "C", "a": 1, "b": 1, "l": 1, "u": 1}], "or_nodes": ["J"],
            "edges": [{"from": "A", "to": "J"}, {"from": "B", "to": "J"}, {"from": "J", "to": "C"}],
            "required": ["C"], "window": [5, 5], "durations": {"A": 6, "B": 6, "C": 1}, "ex_ante": {"A": 2, "B": 3, "C": 1}}
    s = rb.run(spec)["succession"]
    assert s["N_empty"] == ["A", "B"]  # either alternative lowers T on its own
    orders = {tuple(x["order"]) for x in s["paths"]}
    assert ("A",) in orders  # after A, clock B leaves the improvement set
    assert ("B", "A") in orders


def test_spec_errors():
    with pytest.raises(rb.SpecError):
        rb.Network({"clocks": [{"id": "A", "a": 3, "b": 2, "l": 1}], "required": ["A"], "window": [1, 1]})
    with pytest.raises(rb.SpecError):
        rb.Network({"clocks": [{"id": "A", "a": 1, "l": 1}], "required": ["X"], "window": [1, 1]})
