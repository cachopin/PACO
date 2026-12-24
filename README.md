# PACO — Polynomial Algebra for Composable Ontologies

![PACO · Experimental knowledge engine · abstract geometric illustration](docs/showcase/paco.svg)

## What if AI memory was algebraic?

An agent finds two documents that agree on a budget. A third gives a different figure. Two company names turn out to refer to the same organization. **What can you add up, and which sources justify the answer?**

PACO is an experimental algebraic knowledge engine for AI. It stores claims with their evidence, records identity decisions and computes over a chosen point in history. An optional local model can propose what a document says. Once the relevant knowledge is structured, another agent can calculate an answer and trace it back to its sources without calling a model.

[Run the example](#quickstart) · [Explore the mathematics](#six-mathematical-tools) · [Inspect the architecture](#architecture) · [Read the findings](#research-findings)

## Quickstart

From the repository root, with [uv](https://docs.astral.sh/uv/) and Python 3.11 or later:

```sh
uv run --locked --no-dev paco compute-example
```

The first run installs the locked core dependencies. The example uses an in-memory database, fictional data and no model weights, server or API key. It prints a JSON report including the executed plans and evidence trace.

For a compact view, save this as `example.py` and run `uv run --locked --no-dev python example.py`.

```python
from paco.compute_example import run_compute_example

report = run_compute_example()
for stage in ("baseline", "optional_opportunity", "contradictory_alternatives"):
    bounds = report[stage]["total"]
    print(stage, bounds["lower"], bounds["upper"])

fact = report["trace"]["facts"]["fact:acme"]
print("ACME evidence", sorted(fact["evidence_ids"]))
print("Historical replay", report["historical_reproduced"])
```

```text
baseline 320000 320000
optional_opportunity 320000 400000
contradictory_alternatives 320000 430000
ACME evidence ['e:a', 'e:alt']
Historical replay True
```

## One budget, two names, three scenarios

The [example](src/paco/compute_example.py) runs several attributed contributions in one process. Follow the [fixture](src/paco/fixtures/compute.json) from the first budget to a later challenge.

**A records the budgets.** ACME has EUR 120,000 and Globex EUR 200,000. A separate opportunity could contribute another EUR 80,000. A second source supports the ACME amount. Counting documents would count the same budget twice.

![Conceptual Knowledge Cell linking ACME, project P:acme and 2026 to one fact and two sources](docs/showcase/cell.svg)

A **Knowledge Cell** is a way to read these linked records together. The fact identifies what is being measured. Its grain specifies which organization, project and period distinguish it from another budget. Claims supply values, units and validity dates. Evidence records preserve the sources. The implementation stores these parts separately so a claim can change without rewriting its evidence.

**B connects two names.** A reviewed identity decision links `acme` and `acme-sl`. Geographic relationships recorded under the second ID now apply to the first. The engine follows parent organization → headquarters → city → country → region. ACME reaches Europe along two paths but contributes once to the regional sum.

**C adds an industry classification.** The same facts can now be grouped along a new, versioned dimension. The example evaluates both versions without rewriting the original budgets.

**D disputes the amount.** A new source puts ACME at EUR 150,000. Both claims refer to the same economic fact. The two values are alternatives.

![Selected synthetic graph edges showing a reviewed identity and two claims about fact:acme](docs/showcase/graph.svg)

With the opportunity included, the calculation in thousands of euros is

$$
[120,150] + [200,200] + [0,80] = [320,430].
$$

![Executed example results in EUR. The baseline is 320000, the optional scenario reaches 400000 and the conflicting scenario reaches 430000.](docs/showcase/bounds.svg)

These bounds cover the modeled scenarios under an explicit assumption that separate facts are economically distinct. They say nothing about undisclosed budgets. The example finally retracts the identity decision and checks that the original regional result can still be reconstructed at its earlier checkpoint. The evidence printed above belongs to that earlier result.

## Architecture

![Service architecture showing the optional proposal path, structured writes through one database owner and deterministic queries](docs/showcase/architecture.svg)

PACO combines an optional neural interpretation step with a deterministic symbolic engine.

- **Write.** Structured events enter through a single `KnowledgeService` owner per DuckDB file. For text, a local model can propose statements. The production compiler requires explicit mapping, validation and approval before committing them. The provisional event experiment lives separately in [benchmarks](benchmarks/REPORT.md).
- **Read.** Queries pin the measure contract, time, identity policy and dimension versions. The engine selects a snapshot, checks compatibility, resolves membership and computes bounds. A summary can defer detailed provenance until a client requests the original checkpoint.
- **Share.** Python and MCP expose `learn`, `recall`, `resolve`, `compute`, `verify` and `trace`. The persistent service accepts independent sessions over loopback MCP Streamable HTTP. A separate worker handles local inference without owning the ledger. Standalone stdio is also available.

[Architecture](docs/ARCHITECTURE.md) · [Agent API](docs/AGENT_API.md) · [MCP](docs/MCP.md) · [Persistent service](docs/SERVICE.md) · [Local models](docs/LOCAL_MODELS.md)

### Open the Playground

Use a fresh database name. In one terminal run:

```sh
uv sync --locked --no-dev --extra playground
uv run --no-sync paco service start --database shared.duckdb
```

In another terminal at the same repository root:

```sh
uv run --no-sync paco playground --token-file shared.duckdb.service-token
```

Open [localhost:8501](http://127.0.0.1:8501). In **Learn → Guided demo**, approve steps A, B, C and D individually. Keep inference off. Open **Compute**, acknowledge distinct facts and include hypothetical opportunities to reproduce the final range. Use **Knowledge Explorer** to follow the evidence.

Stop the UI with Ctrl+C. Stop the owner with `uv run --no-sync paco service stop --token-file shared.duckdb.service-token`. The database persists. Keep the token private and use only on a trusted local machine. See the [Playground guide](docs/PLAYGROUND.md) for identity retraction, classification versions and model-assisted review.

## Six mathematical tools

![Four tools for computation and governance plus two experimental approaches to structural discovery](docs/showcase/math.svg)

PACO implements finite subsets of established mathematics. The research question is how these mechanisms work together. A single query need not use all six.

| Mechanism | Intuition and example | Implementation |
|---|---|---|
| Sparse tensor algebra | First decide whether a path exists. Then sum the amounts for each reachable region. Two paths from ACME to Europe give one membership. | [Sparse contractions and Boolean products](src/paco/tensors.py) · compute path |
| Quotient structures | Treat confirmed equivalent IDs as a class while preserving the original IDs. A name match alone cannot merge two budgets. | [Reversible identity projection](docs/IDENTITY.md) · governance |
| Provenance semirings | Either source can support the ACME claim. Joint requirements use AND. Repeating a token adds no extra support. | [Boolean evidence DAG](src/paco/provenance.py) · trace |
| Interval arithmetic | Combine alternatives into bounds and propagate them through arithmetic. An optional EUR 80,000 contributes between zero and EUR 80,000. | [Exact rational endpoints](src/paco/intervals.py) · supported calculations |
| Polynomial functors | A shape has named positions. Substituting an organization shape into a budget can expose name and country positions. | [Finite containers and composition](src/paco/polynomials.py) · experimental structural tools |
| Formal concept lattices | Find objects that share attributes and the attributes shared by those objects. Job groups can share a spending limit while differing in approval authority. | [Bounded NextClosure](src/paco/fca.py) · experimental discovery |

For example, the regional calculation separates **reachability** from **addition**. Let $M_{fr}$ be one when fact $f$ reaches region $r$ along any approved path, and zero otherwise. For point amounts $b_f$ with compatible units,

$$
R_r = \sum_f b_f M_{fr}.
$$

A fact can belong to more than one group. In that case adding all group totals may double count it. PACO computes the global total separately.

[Mathematical specification](docs/MATHEMATICS.md) · [Compute semantics](docs/COMPUTE.md) · [Structure discovery](docs/EMERGENCE.md)

## Engineering measurements

These are local observations from different workloads. Each link gives the setup and limits.

| Workload | Observation |
|---|---|
| [100,000 synthetic facts](docs/PERFORMANCE.md) | Median ingestion **17.466 s** and third warm summary query **218 ms** across three processes for the simple case. Five-hop equivalents were **20.317 s** and **241 ms**. Prepared operators were reusable. |
| [Independent clients](docs/VALIDATION_PHASE065.md) | The service exercise used 1, 4 and 8 client processes on 1,000 facts. A separate four-agent demonstration used local inference and reopened the ledger without models. |
| [Spanish public grants](docs/FIRE_TEST.md) | On 200 selected BDNS award records, the engine and an independent decimal calculation agreed on **EUR 30,895,172.18**. The mapping was reviewed. Grants are distinct from payments. |

[Benchmark index](benchmarks/README.md) · [Selected aggregate data](benchmarks/historical.json) · [Claims and scope](benchmarks/CLAIMS.md)

## Research findings

A useful boundary appeared between remembering what a source says and deciding what can safely enter a calculation. In one synthetic procurement example, the original compiler attached the same amount to two statements. A role-based frame recovered a single award. Across fourteen cumulative checkpoints, the experimental readers matched nine expected totals or ranges from automatic extraction and all fourteen from reference inputs.

A conventional DuckDB and Python implementation matched the algebraic prototype on this task. Autonomous acquisition from unrestricted text and useful ontology emergence remain unresolved. The experiments establish neither a general performance advantage nor savings in inference cost at scale.

Run `uv run --locked --no-dev python benchmarks/replay.py` to replay the frozen synthetic comparison without private datasets or model weights.

[Final research report](benchmarks/REPORT.md) · [Real-world retest](docs/RETEST.md) · [Failure gallery](docs/FIRE_TEST_FAILURES.md)

## Project status

**Completed experimental research project.** The implementation and evaluation materials are retained for inspection and reproduction. PACO has not been validated for production deployment.

## License

PACO is available under the [MIT License](LICENSE). Third-party software, model weights and external datasets retain their own terms. No model weights or source archives are bundled.
