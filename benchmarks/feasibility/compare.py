"""Disposable, single-register study. No production commits or review bypass."""

import json
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import median
from time import perf_counter

import duckdb
from extract import ROOT, D, Frame

from paco.fca import Context, next_closure
from paco.intervals import Interval
from paco.provenance import Provenance

FIELDS = "mode identifier origin recipient amount unit year".split()
SQL = """
with events as (
select *, max(case when mode='correction' then seq else -1 end)
 over(partition by code) as revision from docs
 where domain=? and seq<=? and eligible
), grouped as (
select code,min(amount) lo,max(amount) hi from events where seq>=revision group by code
)
select sum(lo),sum(hi),
(select list(seq order by seq) from events where seq>=revision)
from grouped
"""


def sql(db, domain, end):
    a, b, ids = db.execute(SQL, [domain, end]).fetchone()
    return ([a, b] if a is not None else None, ids or [])


def active(db, domain, end):
    events = defaultdict(lambda: defaultdict(list))
    for i, k, m, v in db.execute(
        """select seq,code,mode,amount from docs where domain=?
 and seq<=? and eligible order by seq""",
        [domain, end],
    ).fetchall():
        if m == "correction":
            events[k].clear()
        events[k][v].append(i)
    return events


def conventional(db, domain, end):
    events = active(db, domain, end)
    if not events:
        return None, []
    return [sum(fn(v) for v in events.values()) for fn in (min, max)], sorted(
        i for values in events.values() for docs in values.values() for i in docs
    )


def algebra(db, domain, end):
    events = active(db, domain, end)
    if not events:
        return None, []
    total = Interval.point(0)
    dag = Provenance()
    proof = []
    for values in events.values():
        total += Interval(min(values), max(values))
        for docs in values.values():
            proof.append(dag.either(*(dag.token(str(i)) for i in docs)))
    root = dag.both(*proof)
    return [int(total.lower), int(total.upper)], sorted(map(int, dag.tokens(root)))


def normalize(x):
    return x.replace(",", "") if re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+", x) else x


def row(i, c, f, oracle):
    domain, text, *_ = c
    gold = dict(zip(FIELDS, c[2:-1], strict=True))
    if oracle:
        f = dict(gold, relation="")
    try:
        f = Frame.model_validate(f).model_dump()
    except ValueError:
        f = dict.fromkeys([*FIELDS, "relation"], "")
    missing = [k for k in FIELDS if (normalize(f[k]) if k == "amount" else f[k]) != gold[k]]
    grounded = oracle or all(not v or v in text for k, v in f.items() if k != "mode")
    n = normalize(f["amount"])
    unit, year = {"award": ("euros", "2024"), "logistics": ("crates", "2025")}[domain]
    ok = bool(
        grounded
        and f["mode"] in ("report", "correction")
        and re.fullmatch("[A-Z]+[0-9]+", f["identifier"])
        and all(f[k].strip() for k in ["origin", "recipient"])
        and f["unit"] == unit
        and f["year"] == year
        and re.fullmatch("[0-9]{1,12}", n)
    )
    return [
        i,
        domain,
        text,
        json.dumps(f),
        f["identifier"],
        f["mode"],
        int(n) if ok else None,
        ok,
    ], missing


def run(cases, frames, oracle):
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "trial.duckdb")
        with duckdb.connect(path) as db:
            db.execute("""create table docs(seq int primary key,domain varchar,source_text varchar,
   provisional json,code varchar,mode varchar,amount bigint,eligible boolean)""")
            for i, c in enumerate(cases):
                record, missing = row(i, c, frames[i], oracle)
                for _ in range(2):
                    db.execute(
                        "insert into docs values(?,?,?,?,?,?,?,?) on conflict do nothing", record
                    )
                assert db.execute("select count(*) from docs").fetchone()[0] == i + 1
                out.append(dict(id=i, domain=c[0], miss=missing, eligible=record[-1]))
        with duckdb.connect(path, read_only=True) as db:
            for i, c in enumerate(cases):
                a = algebra(db, c[0], i)
                b = sql(db, c[0], i)
                assert a == b == conventional(db, c[0], i)
                if oracle:
                    assert a[0] == c[-1]
                out[i].update(bounds=a[0], evidence=a[1], exact=a[0] == c[-1])
            times = defaultdict(list)
            for n in range(11):
                arms = [sql, algebra, conventional]
                for fn in arms[n % 3 :] + arms[: n % 3]:
                    t = perf_counter()
                    for i, c in enumerate(cases):
                        fn(db, c[0], i)
                    times[fn.__name__].append((perf_counter() - t) * 1000)
    return dict(rows=out, ms_per_sweep=times, median_ms={k: median(v) for k, v in times.items()})


def discovery(frames):
    pairs = frozenset((str(i), k) for i, x in enumerate(frames) for k, v in x.items() if v)
    context = Context(
        tuple(map(str, range(len(frames)))), tuple(sorted({k for _, k in pairs})), pairs
    )
    return [
        dict(slots=sorted(c.intent), docs=sorted(map(int, c.extent)))
        for c in next_closure(context).concepts
        if c.extent
    ]


def main():
    cases = json.loads((ROOT / "cases.json").read_text())
    folder = D if "--fresh" in sys.argv else ROOT / "captures"
    frames = []
    for i, c in enumerate(cases):
        r = json.loads((folder / f"{i}.json").read_text())
        assert r["document"] == c[1]
        frames.append(r.get("output", {}))
    oracle = run(cases, frames, True)
    actual = run(cases, frames, False)
    for x, y in zip(actual["rows"], oracle["rows"], strict=True):
        x["lineage_match"] = x["evidence"] == y["evidence"]
        print(x)
    result = dict(oracle=oracle, actual=actual, formal_groups=discovery(frames))
    print(actual["median_ms"], result["formal_groups"])
    D.mkdir(exist_ok=True, parents=True)
    (D / "results.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
