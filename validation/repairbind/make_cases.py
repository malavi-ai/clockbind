"""Generate the random validation networks for the Repair-Binding engine (seed 20261211).
The verdicts are computed independently in R (reference.R) by full enumeration of the admissible set."""
import json
import math
import random
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from clockbind.stats.repairbind import Network  # used only to place the deadline window near T(a)

def rnet(rng):
    nK, nO = rng.randint(2, 4), rng.randint(0, 2)
    clocks = []
    for i in range(nK):
        a, l = rng.randint(2, 5), rng.randint(1, 2)
        clocks.append(dict(id=f"c{i}", a=a, b=a + rng.randint(0, 2), l=l, u=l + rng.randint(0, 1)))
    ors = [f"o{i}" for i in range(nO)]
    ids = [c["id"] for c in clocks] + ors
    p, edges = rng.uniform(.2, .5), []
    for u in ids:
        for v in ids:
            if u != v and rng.random() < p:
                edges.append({"from": u, "to": v, "release": rng.randint(0, 6) if rng.random() < .25 else None})
    req = [x for x in ids if rng.random() < .4] or [rng.choice(ids)]
    spec = dict(clocks=clocks, or_nodes=ors, edges=edges, required=req, window=[0, 0])
    net = Network(spec)
    t = net.T(net.a + [0] * len(ors))
    wmin = max(1, (int(t) if t != math.inf else 8) - rng.randint(0, 4))
    spec.update(window=[wmin, wmin + rng.randint(0, 2)], documented_miss=rng.random() < .3)
    return spec

rng = random.Random(20261211)
cases = [rnet(rng) for _ in range(400)]
with open("cases.json", "w") as f:
    json.dump(cases, f, indent=1)
print(len(cases), "networks")
