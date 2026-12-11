"""Repair-Binding: robust counterfactual repair-binding in activity networks under interval uncertainty.

Implements the model and results of Alavi, "Robust Counterfactual Repair-Binding in Activity Networks under
Interval Uncertainty" (manuscript under review). Notation follows the paper.

Model
  Network N = (V, E, O, rho, R): clocks K = V \\ O consume time; OR nodes O wait for one input; an edge (u, v) may
  carry a dependency release rho_uv (from time rho_uv on, v no longer waits for u); R is the set of required nodes.
  Finish times are the greatest fixed point of the execution operator Phi_d (Lemma 1); T(d) = max over R.
  Repairing clock k replaces d_k by min(d_k, h_k), with h_k the ex-ante (expected) duration.
  Clock k binds in state (d, h, W) if T(d) > W and T*_k(d, h) <= W.
  Admissible set Omega = prod [a_j, b_j] x prod [l_j, u_j] x [W_min, W_max] (integers, durations >= 1).

Verdicts
  Binding        : binds in every admissible state   -- Theorem 1: (C1) T(a) > W_max and (C2) T*_k(b, u) <= W_min.
  Cannot bind    : binds in no admissible state      -- Theorem 2 witness search (Appendix B branch and bound).
  Undetermined   : otherwise (a witness state is reported).
  Not determined (computational limit): the search stopped at its box budget; never reported as Cannot bind.
  Inconsistent evidence: a documented miss is impossible under the stated bounds.
  With a documented miss (Corollary 1), Binding <=> (C2); the existence of a binding state is unchanged.

Succession (Section 6): improvement set N(S) at point durations, greedy successions and the robust
after-S binding test of Corollary 6.
"""
from __future__ import annotations

import itertools
import math

INF = math.inf
DEFAULT_BUDGET = 100_000
MAX_ROUNDS = 1_000_000


class SpecError(ValueError):
    pass


def _int(v, what, lo=None):
    if isinstance(v, bool) or v is None:
        raise SpecError(f"{what} must be an integer")
    if isinstance(v, float):
        if not v.is_integer():
            raise SpecError(f"{what} must be an integer, got {v}")
        v = int(v)
    if not isinstance(v, int):
        try:
            v = int(str(v).strip())
        except ValueError:
            raise SpecError(f"{what} must be an integer, got {v!r}") from None
    if lo is not None and v < lo:
        raise SpecError(f"{what} must be >= {lo}, got {v}")
    return v


class Network:
    """Compiled network: node order, clock index, inputs with releases, required nodes and intervals."""

    def __init__(self, spec: dict):
        clocks = spec.get("clocks") or []
        if not clocks:
            raise SpecError("spec needs at least one clock in 'clocks'")
        self.clock_ids = [str(c["id"]) for c in clocks]
        self.or_ids = [str(x) for x in spec.get("or_nodes", [])]
        ids = self.clock_ids + self.or_ids
        if len(set(ids)) != len(ids):
            raise SpecError("node ids must be unique across clocks and OR nodes")
        self.ids = ids
        self.pos = {v: i for i, v in enumerate(ids)}
        self.K = len(self.clock_ids)
        self.is_or = [False] * self.K + [True] * len(self.or_ids)
        self.a, self.b, self.l, self.u = [], [], [], []
        for c in clocks:
            cid = c["id"]
            a = _int(c.get("a"), f"clock {cid}: a", 1)
            b = _int(c.get("b", a), f"clock {cid}: b", 1)
            l_ = _int(c.get("l"), f"clock {cid}: l", 1)
            u = _int(c.get("u", l_), f"clock {cid}: u", 1)
            if a > b:
                raise SpecError(f"clock {cid}: a > b")
            if l_ > u:
                raise SpecError(f"clock {cid}: l > u")
            self.a.append(a); self.b.append(b); self.l.append(l_); self.u.append(u)
        self.inputs = [[] for _ in ids]  # list of (u_index, release or None)
        for e in spec.get("edges", []):
            fu, tv = str(e["from"]), str(e["to"])
            if fu not in self.pos or tv not in self.pos:
                raise SpecError(f"edge {fu}->{tv} uses an unknown node")
            rel = e.get("release")
            rel = None if rel in (None, "") else _int(rel, f"edge {fu}->{tv}: release", 0)
            self.inputs[self.pos[tv]].append((self.pos[fu], rel))
        req = [str(x) for x in spec.get("required", [])]
        if not req:
            raise SpecError("'required' must list at least one node")
        for r in req:
            if r not in self.pos:
                raise SpecError(f"required node {r} is unknown")
        self.R = [self.pos[r] for r in req]
        if "window" in spec:
            w = spec["window"]
            wmin, wmax = (w, w) if not isinstance(w, (list, tuple)) else (w[0], w[-1])
        elif "deadline" in spec:
            wmin = wmax = spec["deadline"]
        else:
            raise SpecError("spec needs 'window' [W_min, W_max] or 'deadline'")
        self.wmin = _int(wmin, "W_min")
        self.wmax = _int(wmax, "W_max")
        if self.wmin > self.wmax:
            raise SpecError("W_min > W_max")
        self.warnings = []
        for i, v in enumerate(ids):
            if self.is_or[i] and not self.inputs[i]:
                self.warnings.append(f"OR node {v} has no input and never finishes")
        if self._or_only_cycle():
            self.warnings.append("a cycle made of OR nodes only: T is the greatest fixed point (Lemma 1); "
                                 "Proposition 1 (uniqueness, polynomial time) does not apply")

    def _or_only_cycle(self) -> bool:
        ors = [i for i in range(len(self.ids)) if self.is_or[i]]
        succ = {i: [] for i in ors}
        for v in ors:
            for u, _ in self.inputs[v]:
                if self.is_or[u]:
                    succ[u].append(v)
        state = {}

        def dfs(n):
            state[n] = 1
            for m in succ[n]:
                if state.get(m) == 1 or (m not in state and dfs(m)):
                    return True
            state[n] = 2
            return False

        return any(n not in state and dfs(n) for n in ors)

    # --- execution operator -------------------------------------------------------------------------------------
    def finish(self, d) -> list:
        """Greatest fixed point of Phi_d by iteration from infinity (Lemma 1)."""
        n = len(self.ids)
        F = [INF] * n
        for _ in range(MAX_ROUNDS):
            G = F[:]
            changed = False
            for v in range(n):
                taus = [F[u] if r is None else min(F[u], r) for u, r in self.inputs[v]]
                if self.is_or[v]:
                    val = min(taus) if taus else INF
                else:
                    val = max([0] + taus) + d[v]
                if val != G[v]:
                    G[v] = val
                    changed = True
            F = G
            if not changed:
                return F
        raise RuntimeError("fixed-point iteration did not converge")

    def T(self, d) -> float:
        F = self.finish(d)
        return max(F[r] for r in self.R)

    def T_star(self, d, k, h) -> float:
        dr = list(d)
        dr[k] = min(d[k], h)
        return self.T(dr)


def _witness_ok(Tb, Tl, wmin, wmax) -> bool:
    return Tb >= wmin + 1 and Tl <= wmax and Tb >= Tl + 1


def search_witness(net: Network, k: int, wmin: int, wmax: int, budget: int = DEFAULT_BUDGET):
    """Appendix B: branch and bound over prod_{j != k} [a_j, b_j] for a witness of Theorem 2.
    Returns (status, witness, boxes) with status 'found' | 'none' | 'budget'."""
    if net.b[k] <= net.l[k]:
        return "none", None, 0
    others = [j for j in range(net.K) if j != k]

    def full(x, dk):
        d = list(net.a)
        for j, xv in zip(others, x):
            d[j] = xv
        d[k] = dk
        return d + [0] * (len(net.ids) - net.K)

    Tb = lambda x: net.T(full(x, net.b[k]))  # noqa: E731
    Tl = lambda x: net.T(full(x, net.l[k]))  # noqa: E731
    stack = [([net.a[j] for j in others], [net.b[j] for j in others])]
    boxes = 0
    while stack:
        if boxes >= budget:
            return "budget", None, boxes
        lo, hi = stack.pop()
        boxes += 1
        tl_lo, tb_hi = Tl(lo), Tb(hi)
        if tl_lo > wmax or tb_hi < wmin + 1 or tb_hi - tl_lo < 1:
            continue
        for corner in (lo, hi) if lo != hi else (lo,):
            tb, tl = Tb(corner), Tl(corner)
            if _witness_ok(tb, tl, wmin, wmax):
                W = max(tl, wmin)
                return "found", {"x": dict(zip([net.clock_ids[j] for j in others], corner)),
                                 "d_k": net.b[k], "h_k": net.l[k], "W": int(W),
                                 "T": tb, "T_repaired": tl}, boxes
        if lo == hi:
            continue
        widths = [h - l_ for l_, h in zip(lo, hi)]
        i = max(range(len(widths)), key=lambda t: widths[t])
        mid = (lo[i] + hi[i]) // 2
        left_hi = hi[:]; left_hi[i] = mid
        right_lo = lo[:]; right_lo[i] = mid + 1
        stack.append((right_lo, hi[:]))
        stack.append((lo[:], left_hi))
    return "none", None, boxes


def classify(net: Network, k: int, documented_miss: bool = False, budget: int = DEFAULT_BUDGET) -> dict:
    """Verdict for clock k (index into net.clock_ids)."""
    pad = [0] * (len(net.ids) - net.K)
    T_a = net.T(net.a + pad)
    T_b = net.T(net.b + pad)
    T_star_bu = net.T_star(net.b + pad, k, net.u[k])
    C1 = T_a > net.wmax
    C2 = T_star_bu <= net.wmin
    out = {"clock": net.clock_ids[k], "T_a": T_a, "T_b": T_b, "T_star_bu": T_star_bu, "C1": C1, "C2": C2,
           "documented_miss": documented_miss, "witness": None, "boxes": 0, "rule": ""}
    if documented_miss and not (T_b > net.wmin):
        out.update(verdict="Inconsistent evidence",
                   rule="documented miss impossible: T(b) <= W_min, so no admissible state misses the deadline")
        return out
    if (C2 if documented_miss else (C1 and C2)):
        out.update(verdict="Binding", rule="Corollary 1: (C2)" if documented_miss else "Theorem 1: (C1) and (C2)")
        return out
    status, wit, boxes = search_witness(net, k, net.wmin, net.wmax, budget)
    out["boxes"] = boxes
    if status == "found":
        out.update(verdict="Undetermined", witness=wit,
                   rule="Theorem 2 witness found" + (" (Corollary 1: same as on Omega)" if documented_miss else ""))
    elif status == "none":
        why = "b_k <= l_k" if net.b[k] <= net.l[k] else "search exhausted, no witness"
        out.update(verdict="Cannot bind", rule=f"Theorem 2: {why}")
    else:
        out.update(verdict="Not determined (computational limit)",
                   rule=f"search stopped at the budget of {budget} boxes")
    return out


def classify_bruteforce(net: Network, k: int, documented_miss: bool = False) -> str:
    """Reference verdict by full enumeration of Omega from the definitions (small networks only)."""
    pad = [0] * (len(net.ids) - net.K)
    grids = [range(a, b + 1) for a, b in zip(net.a, net.b)]
    all_b, any_b, any_state = True, False, False
    for d in itertools.product(*grids):
        d = list(d) + pad
        Td = net.T(d)
        for h in range(net.l[k], net.u[k] + 1):
            Ts = net.T_star(d, k, h)
            for W in range(net.wmin, net.wmax + 1):
                if documented_miss and not Td > W:
                    continue
                any_state = True
                bind = Td > W and Ts <= W
                all_b &= bind
                any_b |= bind
    if not any_state:
        return "Inconsistent evidence"
    return "Binding" if all_b else ("Undetermined" if any_b else "Cannot bind")


# --- succession (Section 6) ---------------------------------------------------------------------------------------
def _relieved(net: Network, d, h, S):
    dd = list(d)
    for j in S:
        dd[j] = min(d[j], h[j])
    return dd


def improvement_set(net: Network, d, h, S) -> list:
    """N(S) = {k not in S : T(S + k) < T(S)} at point durations d and ex-ante values h."""
    base = net.T(_relieved(net, d, h, S))
    return [k for k in range(net.K) if k not in S and net.T(_relieved(net, d, h, set(S) | {k})) < base]


def successions(net: Network, d, h, limit: int = 2000) -> list:
    """All greedy successions from the empty set (each step relieves one clock of N(S)) up to `limit` paths."""
    out = []

    def go(S, path):
        if len(out) >= limit:
            return
        Nk = improvement_set(net, d, h, S)
        if not Nk:
            out.append({"order": [net.clock_ids[j] for j in path],
                        "T_end": net.T(_relieved(net, d, h, S))})
            return
        for k in Nk:
            go(S | {k}, path + [k])

    go(frozenset(), [])
    return out


def robust_after(net: Network, k: int, S) -> dict:
    """Corollary 6: k binds after S in every admissible state iff T(x_low) > W_max and T(x_up) <= W_min."""
    pad = [0] * (len(net.ids) - net.K)
    lo = list(net.a); up = list(net.b)
    for j in S:
        lo[j] = min(net.a[j], net.l[j]); up[j] = min(net.b[j], net.u[j])
    up[k] = min(net.b[k], net.u[k])
    t_lo, t_up = net.T(lo + pad), net.T(up + pad)
    return {"clock": net.clock_ids[k], "after": [net.clock_ids[j] for j in S], "T_low": t_lo, "T_up": t_up,
            "binds_after_S": bool(t_lo > net.wmax and t_up <= net.wmin)}


def _num(x):
    return "inf" if x == INF else int(x)


def run(spec: dict) -> dict:
    """Classify every clock (or spec['clocks_to_test']) and, if point durations are given, report successions."""
    net = Network(spec)
    budget = int(spec.get("budget", DEFAULT_BUDGET))
    miss = bool(spec.get("documented_miss", False))
    test = spec.get("clocks_to_test") or net.clock_ids
    rows = []
    for cid in test:
        if cid not in net.clock_ids:
            raise SpecError(f"clocks_to_test: {cid} is not a clock")
        r = classify(net, net.clock_ids.index(cid), miss, budget)
        for key in ("T_a", "T_b", "T_star_bu"):
            r[key] = _num(r[key])
        if r["witness"]:
            r["witness"]["T"] = _num(r["witness"]["T"]); r["witness"]["T_repaired"] = _num(r["witness"]["T_repaired"])
        rows.append(r)
    res = {"engine": "ClockBind repairbind", "window": [net.wmin, net.wmax], "documented_miss": miss,
           "budget": budget, "verdicts": rows, "warnings": net.warnings,
           "counts": {v: sum(r["verdict"] == v for r in rows) for v in
                      ["Binding", "Undetermined", "Cannot bind", "Not determined (computational limit)",
                       "Inconsistent evidence"]}}
    S = [net.clock_ids.index(x) for x in spec.get("relieved", [])]
    if S:
        res["robust_after"] = [robust_after(net, k, S) for k in range(net.K) if k not in S]
        for r in res["robust_after"]:
            r["T_low"], r["T_up"] = _num(r["T_low"]), _num(r["T_up"])
    if "durations" in spec:
        pad = [0] * (len(net.ids) - net.K)
        d = [_int(spec["durations"][c], f"durations[{c}]", 1) for c in net.clock_ids] + pad
        h = [_int(spec["ex_ante"][c], f"ex_ante[{c}]", 1) for c in net.clock_ids] + pad
        succ = successions(net, d, h)
        ends = sorted({s["T_end"] for s in succ})
        res["succession"] = {"T_start": _num(net.T(d)),
                             "N_empty": [net.clock_ids[j] for j in improvement_set(net, d, h, frozenset())],
                             "paths": [{**s, "T_end": _num(s["T_end"])} for s in succ],
                             "distinct_end_times": [_num(t) for t in ends],
                             "outcome_path_dependent": len(ends) > 1}
    return res
