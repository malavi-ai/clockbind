"""Repair-Binding: Binding / Cannot bind / Undetermined verdicts for each clock of an activity network
under interval uncertainty (Theorem 1 test, Theorem 2 branch-and-bound witness search, Corollary 1 for a
documented miss, succession analysis at point durations).

Input: a network specification in JSON (see examples/repairbind_example.json and docs/RepairBinding.md).
"""
from __future__ import annotations

import json

import pandas as pd

from ..core.io import write_tables
from ..core.plugin import Plugin
from ..core.provenance import RunLog
from ..stats import repairbind as rb
from ._common import load_json


def cmd_run(a):
    spec = load_json(a.spec)
    if a.budget:
        spec["budget"] = a.budget
    if a.documented_miss:
        spec["documented_miss"] = True
    with RunLog(a.out, "repairbind", "run", vars(a), None) as run:
        run.add_input(a.spec, "network")
        res = rb.run(spec)
        for w in res["warnings"]:
            run.warn(w)
        rows = []
        for r in res["verdicts"]:
            wt = r["witness"] or {}
            rows.append({"clock": r["clock"], "verdict": r["verdict"], "rule": r["rule"],
                         "T(a)": r["T_a"], "T(b)": r["T_b"], "T*_k(b,u)": r["T_star_bu"],
                         "C1": r["C1"], "C2": r["C2"], "boxes_searched": r["boxes"],
                         "witness_W": wt.get("W", ""), "witness_T": wt.get("T", ""),
                         "witness_T_repaired": wt.get("T_repaired", ""),
                         "witness_other_clocks": json.dumps(wt.get("x", {})) if wt else ""})
        tables = {"verdicts": pd.DataFrame(rows).set_index("clock"),
                  "settings": pd.DataFrame({"value": [str(res["window"]), res["documented_miss"], res["budget"],
                                                      "; ".join(res["warnings"]) or "none"]},
                                           index=pd.Index(["window [W_min, W_max]", "documented miss",
                                                           "box budget", "warnings"], name="setting"))}
        if "robust_after" in res:
            tables["robust_after_S"] = pd.DataFrame(res["robust_after"]).set_index("clock")
        if "succession" in res:
            s = res["succession"]
            tables["successions"] = pd.DataFrame([{"order": " > ".join(p["order"]) or "(none)", "T_end": p["T_end"]}
                                                  for p in s["paths"]]).set_index("order")
            run.note("succession", {k: v for k, v in s.items() if k != "paths"})
        write_tables(run, tables, "repairbind")
        with open(run.path("repairbind.json"), "w", encoding="utf-8") as f:
            json.dump(res, f, indent=2, default=str)
        run.add_output(run.path("repairbind.json"))
        for r in rows:
            print(f"{r['clock']}: {r['verdict']}  ({r['rule']})")
        print("Counts: " + ", ".join(f"{k} {v}" for k, v in res["counts"].items() if v))


def cmd_template(a):
    from importlib import resources
    src = resources.files("clockbind").joinpath("data/repairbind_example.json").read_text(encoding="utf-8")
    with open(a.output, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"Example network written to {a.output}")


class RepairBind(Plugin):
    name = "repairbind"
    help = "Repair-Binding verdicts (Binding / Cannot bind / Undetermined) for activity networks under interval uncertainty"

    def register(self, sub):
        p = sub.add_parser("run", help="Classify every clock of a network specification (JSON)")
        p.add_argument("--spec", required=True, help="Network specification (JSON)")
        p.add_argument("--out", default="clockbind_runs", help="Folder for run outputs (default: clockbind_runs)")
        p.add_argument("--budget", type=int, default=None, help=f"Box budget of the exact search (default {rb.DEFAULT_BUDGET})")
        p.add_argument("--documented-miss", action="store_true", help="The deadline miss is on record (Corollary 1)")
        p.set_defaults(func=cmd_run)
        t = sub.add_parser("template", help="Write an example network specification")
        t.add_argument("--output", default="repairbind_network.json")
        t.set_defaults(func=cmd_template)


PLUGIN = RepairBind()
