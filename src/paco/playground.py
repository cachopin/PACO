"""Local Streamlit knowledge workbench. All authoritative operations use MCP."""

import json
import math
import os
from datetime import UTC, datetime
from uuid import uuid4

import streamlit as st

from paco.playground_client import PlaygroundClient, demo_batches, parse_import

WORKSPACES = ("Learn", "Knowledge Explorer", "Identity", "Compute", "Algebra Lab", "Observatory")
DESCRIPTIONS = {
    "Learn": "Turn source information into reviewable knowledge.",
    "Knowledge Explorer": "Follow facts, relationships and the evidence behind them.",
    "Identity": "Review equivalence without erasing original identities or economic facts.",
    "Compute": "Ask precise questions. Execute deterministic mathematics.",
    "Algebra Lab": "Inspect the mathematical structures that make knowledge computable.",
    "Observatory": "Observe the local service, model worker and your requests.",
}
CSS = """<style>
:root{font-family:system-ui,sans-serif} .stApp{background:#0d1218;color:#e8edf2}
[data-testid="stSidebar"]{background:#111a23;border-right:1px solid #253242}
[data-testid="stHeader"]{background:#0d1218cc}.block-container{max-width:1450px;padding-top:4rem}
h1{letter-spacing:-.04em!important;font-weight:650!important}h2,h3{letter-spacing:-.02em}
.paco-eyebrow{color:#65dfc2;font:600 11px/1.5 monospace;letter-spacing:.18em;margin:0 0 12px}
.paco-brand{font-size:30px;font-weight:750;letter-spacing:.12em;color:#eef6fa;margin:8px 0}
.paco-sub{color:#97a9b9;font-size:12px;line-height:1.6;margin-bottom:24px}
[data-testid="stMetric"]{border:1px solid #263442;border-radius:10px;padding:14px;
background:#121c26}
[data-testid="stMetricLabel"]{color:#9eafbf}[data-testid="stMetricValue"]{font-size:26px}
[data-testid="stCaptionContainer"]{color:#a5b4c3!important}button{border-radius:8px!important}
div[data-testid="stVerticalBlockBorderWrapper"]{border-color:#293644!important}
</style>"""


def now():
    return datetime.now(UTC).isoformat()


def client():
    return st.session_state.client


def context():
    return dict(
        namespace=st.session_state.namespace,
        valid_at=st.session_state.valid_at,
        as_of=st.session_state.as_of or None,
        through_event_id=st.session_state.checkpoint or None,
    )


def rpc(name, args):
    try:
        value = client().call(name, args)
        st.session_state.last_rpc_seconds = client().last_seconds
        return value
    except ValueError as exc:
        st.error(str(exc))
        return None


def records(kinds, ids=()):
    result = rpc(
        "recall",
        dict(
            query=dict(**context(), kinds=list(kinds), ids=list(ids), limit=50, active_only=False)
        ),
    )
    return result["items"] if result else []


def submit(operation, arguments, label):
    jobs = st.session_state.jobs
    if len(jobs) >= 16:
        terminal = next(
            (i for i, j in enumerate(jobs) if j["receipt"]["state"] not in ("queued", "running")),
            None,
        )
        if terminal is None:
            st.warning("Sixteen local requests are still active. Wait or cancel queued work.")
            return
        jobs.pop(terminal)
    receipt = rpc(
        "request_submit",
        dict(
            request=dict(
                id=uuid4().hex,
                namespace=st.session_state.namespace,
                operation=operation,
                arguments=arguments,
            )
        ),
    )
    if receipt:
        jobs.append(dict(receipt=receipt, arguments=json.loads(json.dumps(arguments)), label=label))
        if receipt["state"] == "rejected":
            st.warning(receipt["error"])
        else:
            st.success("Request admitted. Progress is shown below; you can keep exploring.")


def proposal_of(job):
    r = job["receipt"]
    if r["state"] != "completed":
        return None
    if r["operation"] == "semantic_compile":
        return r["result"]["result"]["proposal"]
    if r["operation"] == "semantic_revalidate":
        return r["result"]["proposal"]
    return None


def choose_review(identifier):
    st.session_state.learn_mode = "Review proposals"
    st.session_state.review_choice = identifier


@st.fragment(run_every="2s")
def jobs_panel():
    jobs = st.session_state.jobs
    if not jobs:
        return
    st.subheader("Request activity")
    changed = False
    for job in jobs:
        receipt = job["receipt"]
        if receipt["state"] in ("queued", "running"):
            try:
                receipt = client().status(receipt)
                job["receipt"] = receipt
                changed |= receipt["state"] not in ("queued", "running")
            except ValueError as exc:
                st.warning(str(exc))
                continue
        cols = st.columns([5, 2, 2])
        cols[0].text(job["label"])
        cols[1].text(receipt["state"].upper())
        if receipt["state"] == "queued":
            if cols[2].button("Cancel", key="cancel-" + receipt["id"]):
                updated = rpc(
                    "request_cancel", dict(namespace=receipt["namespace"], identifier=receipt["id"])
                )
                if updated:
                    job["receipt"] = updated
        if proposal_of(job):
            if cols[2].button(
                "Review",
                key="review-" + receipt["id"],
                on_click=choose_review,
                args=(receipt["id"],),
            ):
                st.rerun()
        if receipt.get("error"):
            st.error(receipt["error"])
    if changed:
        st.rerun()


def preview_json(label, value):
    with st.expander(label):
        st.json(value)


def guided_demo():
    st.markdown("### Fictional business walkthrough")
    st.caption(
        "Synthetic organizations and budgets. Every step uses real ledger events and operators."
    )
    stages = {
        "A": "1 · Budgets, hypothetical opportunity and revision",
        "B": "2 · Reviewed identity and five-hop geography",
        "C": "3 · Reviewed emerging industry classification",
        "C2": "4 · Reviewed classification version",
        "D": "5 · Contradictory alternative claim",
        "undo": "6 · Retract the identity decision",
    }
    stage = st.selectbox("Demonstration step", list(stages), format_func=stages.get)
    batches = demo_batches(st.session_state.namespace, stage)
    preview_json("Inspect fictional events and predefined review decisions", batches)
    reviewed = st.checkbox(
        "I approve this fictional step, including any identity or dimension decisions.",
        key="demo-review-" + stage,
    )
    if st.button("Apply reviewed demo step", disabled=not reviewed, type="primary"):
        inserted = 0
        for batch in batches:
            result = rpc("learn", dict(request=batch))
            if result is None:
                st.warning(
                    "This step stopped. Earlier batches may have committed; exact retry is safe."
                )
                return
            inserted += result["inserted_events"]
        st.success(f"Committed {inserted} events. Exact repeats add no duplicate events.")
    st.caption(
        "After A: asserted EUR 320,000; optional scenario EUR 320,000–400,000. "
        "After D: scenario EUR 320,000–430,000. Identity changes attribution, never fact identity."
    )


def learn():
    mode = st.segmented_control(
        "Learn mode",
        ["Raw messages", "Structured events", "Review proposals", "Guided demo"],
        default="Raw messages",
        key="learn_mode",
    )
    if mode == "Guided demo":
        guided_demo()
    elif mode == "Raw messages":
        left, right = st.columns([3, 2], gap="large")
        with left:
            st.subheader("Start with a source")
            text = st.text_area(
                "Source messages",
                height=180,
                max_chars=128000,
                placeholder="ACME has a budget of 100k euros.\n\nOrion has a budget of 200k euros.",
                key="raw_text",
            )
            upload = st.file_uploader(
                "Or import a bounded TXT sample", type=["txt"], key="raw_upload"
            )
            language = st.selectbox(
                "Source language",
                ["en", "es"],
                format_func=lambda x: {"en": "English", "es": "Spanish"}[x],
            )
            contributor = st.text_input(
                "Contributor label", value="playground-reviewer", max_chars=128
            )
            if not st.session_state.inference_allowed:
                st.info(
                    "Local inference is off. Enable it in the sidebar, or use structured "
                    "events / guided demo."
                )
            if st.button(
                "Compile proposals", type="primary", disabled=not st.session_state.inference_allowed
            ):
                try:
                    parsed = parse_import(
                        "messages.txt", upload.getvalue() if upload else text.encode()
                    )
                    for message in parsed["items"]:
                        from paco.semantic_models import Source

                        source = Source(
                            id=uuid4().hex,
                            text=message,
                            language=language,
                            namespace=st.session_state.namespace,
                            writer=dict(type="human", id=contributor),
                            observed_at=now(),
                            recorded_at=now(),
                        )
                        submit(
                            "semantic_compile",
                            dict(source=source.model_dump(mode="json")),
                            "Proposal · " + source.id[:8],
                        )
                except ValueError as exc:
                    st.error(str(exc))
        with right:
            with st.container(border=True):
                st.markdown("### Propose → review → commit")
                st.write(
                    "Compilation creates a proposal, not a fact. Inspect the original "
                    "source, exact amounts and mappings before any write."
                )
                st.markdown(
                    "**1** Preserve source evidence\n\n**2** Review entities, contracts "
                    "and uncertainty\n\n**3** Validate and commit explicitly"
                )
                st.caption("Spanish and English · local models only · no automatic identity merges")
            st.caption(
                "First visit? Choose Guided demo for a complete structured workflow "
                "without model weights."
            )
    elif mode == "Structured events":
        st.subheader("Bring already structured knowledge")
        st.caption(
            "Up to 100 events / 1 MB. Existing typed validators remain authoritative; no "
            "inference is used."
        )
        writer = st.text_input("Writer label", value="playground-reviewer", max_chars=128)
        payload = st.text_area(
            "Event array (JSON)",
            height=230,
            placeholder='[{"id":"event:example", "transaction_id":"example", '
            '"recorded_at":"2026-02-01T00:00:00Z", '
            '"payload":{"kind":"entity","id":"example","label":"Example"}}]',
        )
        upload = st.file_uploader(
            "Import JSON or JSONL", type=["json", "jsonl"], key="events_upload"
        )
        parsed = None
        if payload or upload:
            try:
                parsed = parse_import(
                    upload.name if upload else "events.json",
                    upload.getvalue() if upload else payload.encode(),
                )
                preview_json("Review structured event batch", parsed["items"])
            except ValueError as exc:
                st.error(str(exc))
        approved = st.checkbox("I reviewed this structured batch and its attribution.")
        if st.button(
            "Commit structured knowledge", type="primary", disabled=not approved or parsed is None
        ):
            result = rpc(
                "learn",
                dict(
                    request=dict(
                        namespace=st.session_state.namespace,
                        writer=dict(type="human", id=writer),
                        events=parsed["items"],
                    )
                ),
            )
            if result:
                st.success(f"Committed {result['inserted_events']} events. No inference performed.")
    elif mode == "Review proposals":
        review()
    jobs_panel()


def review():
    available = {
        j["receipt"]["id"]: j
        for j in st.session_state.jobs
        if proposal_of(j) and j["receipt"]["namespace"] == st.session_state.namespace
    }
    if not available:
        st.info(
            "No completed proposals yet. Compile source messages, then return here. "
            "Nothing is committed automatically."
        )
        return
    selected = st.selectbox(
        "Proposal to review",
        list(available),
        format_func=lambda key: available[key]["label"],
        key="review_choice",
    )
    job = available[selected]
    from paco.semantic_models import Approval, Binding, Proposal

    proposal = Proposal.model_validate(proposal_of(job))
    if proposal.source.namespace != st.session_state.namespace:
        st.warning("Switch to the proposal's original namespace: " + proposal.source.namespace)
        return
    st.caption("PROPOSED · original checkpoint: " + str(proposal.checkpoint or "empty ledger"))
    st.code(proposal.source.text, language=None)
    st.info("Automatic candidates · no write until explicit approval")
    st.text("Detected entities: " + (", ".join(proposal.extraction.entities) or "none"))
    if proposal.amounts:
        st.table(
            [
                {
                    "Literal": a.text,
                    "Value": str(a.value),
                    "Unit": a.unit or "Unknown",
                    "Source span": f"{a.start}–{a.end}",
                }
                for a in proposal.amounts
            ]
        )
    if not proposal.extraction.atoms:
        st.warning("No statement extracted. Nothing can be mapped to a cell.")
    for issue in proposal.extraction.unresolved:
        st.text(issue)
    if proposal.issues:
        st.warning("; ".join(proposal.issues))
    st.caption(
        f"Route: {proposal.route} · inference calls: {proposal.inference_calls} · "
        f"input/generated tokens: {proposal.input_tokens}/{proposal.generated_tokens} · "
        f"exact-cache avoided calls: {proposal.avoided_calls}"
    )
    entities = records(["entity"])
    contracts = records(["contract"])
    contract_map = {r["record_id"]: r["payload"] for r in contracts}
    bindings = []
    rejected = []
    for index, atom in enumerate(proposal.extraction.atoms):
        with st.container(border=True):
            st.markdown(f"### Proposed statement {index + 1}")
            st.text(f"{atom.subject} · {atom.predicate} · {atom.modality.upper()}")
            if atom.object:
                st.text(f"{atom.subject} → {atom.predicate} → {atom.object}")
            st.code(atom.quote, language=None)
            start = proposal.source.text.find(atom.quote)
            st.caption(f"Quoted source span [{start}, {start + len(atom.quote)})")
            amount = proposal.amounts[atom.amount] if atom.amount is not None else None
            if amount:
                st.write(f"Exact source amount: {amount.value} {amount.unit or 'UNKNOWN UNIT'}")
            action = st.radio(
                "Review action",
                ["Reject", "Accept with explicit mapping"],
                key=f"action-{proposal.key}-{index}",
                horizontal=True,
            )
            if action == "Reject":
                rejected.append(index)
                continue
            prefix = f"binding-{proposal.key}-{index}"
            default_subject = next(
                (r["record_id"] for r in entities if r["payload"]["label"] == atom.subject), ""
            )
            subject = st.text_input(
                "Confirmed subject entity ID", value=default_subject, key=prefix + "subject"
            )
            predicate = st.text_input(
                "Confirmed predicate concept ID",
                value="budget" if amount else "",
                key=prefix + "predicate",
            )
            binding = dict(atom=index, subject_id=subject, predicate_id=predicate)
            if amount:
                if not contract_map:
                    st.warning(
                        "Import a reviewed measure contract first. The compiler cannot "
                        "approve it for you."
                    )
                    return
                contract_id = st.selectbox(
                    "Approved measure contract", list(contract_map), key=prefix + "contract"
                )
                contract = contract_map[contract_id]
                fact_id = st.text_input(
                    "Economic fact ID (reuse only for an alternative claim)",
                    value="fact:" + proposal.source.id,
                    key=prefix + "fact",
                )
                grain = {
                    key: st.text_input("Grain · " + key, key=prefix + "grain-" + key) or None
                    for key in contract["grain"]
                }
                scope = st.text_input("Reviewed fact scope", key=prefix + "scope")
                binding.update(
                    contract_id=contract_id, fact_id=fact_id, grain_key=grain, scope=scope or None
                )
            else:
                binding["object_id"] = st.text_input(
                    "Confirmed object entity ID", key=prefix + "object"
                )
            validity = st.text_input(
                "Reviewed valid-from timestamp (optional)",
                key=prefix + "validity",
                placeholder="2026-02-01T00:00:00Z",
            )
            note = st.text_input("Mapping / validity correction note", key=prefix + "note")
            binding.update(valid_from=validity or None, correction_note=note or None)
            bindings.append(binding)
    reviewer = st.text_input(
        "Reviewer label", value="playground-reviewer", key="reviewer-" + proposal.key
    )
    note = st.text_area("Review rationale", key="note-" + proposal.key)
    confirmed = st.checkbox(
        "I reviewed source spans, mappings and uncertainty.", key="approved-" + proposal.key
    )
    if confirmed and note:
        try:
            approval = Approval(
                proposal_key=proposal.key,
                proposal_digest=proposal.review_digest,
                reviewer=reviewer,
                approved=True,
                bindings=tuple(Binding.model_validate(b) for b in bindings),
                rejected_atoms=tuple(rejected),
                note=note,
            )
            args = dict(
                proposal=proposal.model_dump(mode="json"), approval=approval.model_dump(mode="json")
            )
            valid = any(
                j["receipt"]["operation"] == "semantic_validate"
                and j["receipt"]["state"] == "completed"
                and j["arguments"] == args
                for j in st.session_state.jobs
            )
            cols = st.columns(3)
            if cols[0].button("Validate proposal"):
                submit("semantic_validate", args, "Validation · " + proposal.source.id[:8])
            if cols[1].button("Revalidate stale proposal"):
                submit(
                    "semantic_revalidate", args, "New review required · " + proposal.source.id[:8]
                )
            if cols[2].button("Commit reviewed knowledge", type="primary", disabled=not valid):
                submit("semantic_commit", args, "Commit · " + proposal.source.id[:8])
            st.caption(
                "Commit enables after this exact review validates. An intervening write "
                "still rejects it; revalidation requires a new approval."
            )
        except ValueError as exc:
            st.error(str(exc))
    for j in st.session_state.jobs:
        if j["receipt"]["operation"] == "semantic_commit" and j["receipt"]["state"] == "completed":
            st.success(
                "Committed reviewed knowledge: "
                + str(j["receipt"]["result"]["inserted_events"])
                + " events."
            )


def graph_figure(nodes, edges):
    import plotly.graph_objects as go

    positions = {
        n["id"]: (
            math.cos(2 * math.pi * i / max(1, len(nodes))),
            math.sin(2 * math.pi * i / max(1, len(nodes))),
        )
        for i, n in enumerate(nodes)
    }
    x, y = [], []
    for edge in edges:
        if edge["source"] in positions and edge["target"] in positions:
            a, b = positions[edge["source"]], positions[edge["target"]]
            x.extend([a[0], b[0], None])
            y.extend([a[1], b[1], None])
    fig = go.Figure(
        go.Scatter(x=x, y=y, mode="lines", line=dict(color="#40566b", width=1.5), hoverinfo="skip")
    )
    fig.add_trace(
        go.Scatter(
            x=[positions[n["id"]][0] for n in nodes],
            y=[positions[n["id"]][1] for n in nodes],
            mode="markers+text",
            text=[n["label"] for n in nodes],
            customdata=[n["record_id"] for n in nodes],
            textposition="top center",
            marker=dict(color="#65dfc2", size=12, line=dict(width=2, color="#0d1218")),
            hovertemplate="%{customdata}<extra></extra>",
        )
    )
    fig.update_layout(
        height=430,
        showlegend=False,
        margin=dict(l=25, r=25, t=35, b=20),
        paper_bgcolor="#121c26",
        plot_bgcolor="#121c26",
        font_color="#dce6ef",
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
    )
    return fig


def inspect_job(view, **kwargs):
    submit("inspect", dict(query=dict(**context(), view=view, **kwargs)), "Inspection · " + view)


def latest_inspection(view):
    return next(
        (
            j["receipt"]["result"]
            for j in reversed(st.session_state.jobs)
            if j["receipt"]["operation"] == "inspect"
            and j["receipt"]["state"] == "completed"
            and j["arguments"]["query"]["view"] == view
            and all(j["arguments"]["query"].get(k) == v for k, v in context().items())
            and j["receipt"]["namespace"] == st.session_state.namespace
        ),
        None,
    )


def explorer():
    kinds = {
        "Facts": "fact",
        "Entities": "entity",
        "Concepts": "concept",
        "Dimensions": "definition",
        "Relationships": "relation",
        "Claims": "claim",
        "Evidence": "evidence",
        "Revisions": "revision",
    }
    tab = st.selectbox("Record family", list(kinds))
    exact = st.text_input("Exact record ID (optional)", max_chars=128)
    active = st.checkbox("Active knowledge only", value=True)
    key = json.dumps([context(), tab, exact, active], sort_keys=True)
    if st.session_state.get("explorer_key") != key:
        st.session_state.explorer_key = key
        st.session_state.page_offset = 0
        st.session_state.page_checkpoint = st.session_state.checkpoint or None
        st.session_state.pop("explorer_page", None)
    if st.button("Refresh from selected checkpoint"):
        st.session_state.page_offset = 0
        st.session_state.page_checkpoint = st.session_state.checkpoint or None
        st.session_state.pop("explorer_page", None)
    if "explorer_page" not in st.session_state:
        q = dict(
            **context(),
            kinds=[kinds[tab]],
            limit=50,
            ids=[exact] if exact else [],
            active_only=active,
            offset=st.session_state.page_offset,
        )
        q["through_event_id"] = st.session_state.page_checkpoint
        page = rpc("recall", dict(query=q))
        if page:
            st.session_state.explorer_page = page
            st.session_state.page_checkpoint = page["checkpoint"]
    page = st.session_state.get("explorer_page")
    if page:
        st.caption("Historical page checkpoint: " + str(page["checkpoint"] or "empty"))
        search = st.text_input("Search within this page", max_chars=160)
        items = [
            r
            for r in page["items"]
            if search.casefold() in json.dumps(r, ensure_ascii=False).casefold()
        ]
        rows = [
            dict(
                ID=r["record_id"],
                Kind=r["kind"],
                Label=r["payload"].get("label", ""),
                State=r["payload"].get("modality", r["payload"].get("status", "recorded")),
                Uncertainty="; ".join(r["unresolved"]),
                Evidence=len(r["evidence_ids"]),
            )
            for r in items
        ]
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch")
            selected = st.selectbox("Inspect a record", [r["record_id"] for r in items])
            record = next(r for r in items if r["record_id"] == selected)
            preview_json("Original record and uncertainty", record)
            if record["evidence_ids"] and st.button("Follow source evidence"):
                evidence = rpc(
                    "recall",
                    dict(
                        query=dict(
                            **{**context(), "through_event_id": page["checkpoint"]},
                            kinds=["evidence"],
                            ids=record["evidence_ids"][:50],
                            limit=50,
                        )
                    ),
                )
                if evidence:
                    for e in evidence["items"]:
                        st.text(e["record_id"])
                        st.code(e["payload"]["source_text"], language=None)
        else:
            st.info(
                "No matching records on this page. Missing information is not a negative assertion."
            )
        a, b = st.columns(2)
        if a.button("Previous page", disabled=st.session_state.page_offset == 0):
            st.session_state.page_offset = max(0, st.session_state.page_offset - 50)
            del st.session_state.explorer_page
            st.rerun()
        if b.button("Next page", disabled=page["next_offset"] is None):
            st.session_state.page_offset = page["next_offset"]
            del st.session_state.explorer_page
            st.rerun()
    st.divider()
    st.subheader("Relationship neighborhood")
    root = st.text_input("Expand one hop around entity ID", max_chars=128)
    if st.button("Load bounded graph"):
        inspect_job("graph", root=root or None)
    graph = latest_inspection("graph")
    if graph:
        st.caption(
            f"{len(graph['nodes'])} nodes · {len(graph['edges'])} relations · "
            f"{graph['omitted_edges']} omitted · checkpoint {graph['checkpoint']}"
        )
        if graph["nodes"]:
            st.plotly_chart(
                graph_figure(graph["nodes"], graph["edges"]),
                config={"displaylogo": False},
                key="knowledge-graph",
            )
            preview_json("Exact relation IDs and evidence", graph["edges"])
        else:
            st.info("No explicit relationships in this bounded neighborhood.")
    jobs_panel()


def identity():
    left, right = st.columns([3, 2], gap="large")
    with left:
        reference = st.text_input("Entity ID to resolve", value="acme")
        if st.button("Inspect identity and candidates", type="primary"):
            result = rpc(
                "resolve",
                dict(query=dict(**context(), reference={"id": reference}, include_candidates=True)),
            )
            if result:
                st.session_state.identity_result = result
        result = st.session_state.get("identity_result")
        if result:
            st.write("Resolution status: " + result["status"])
            st.write("Confirmed class members: " + ", ".join(result["members"]))
            st.caption(
                "Canonical representative: "
                + str(min(result["members"]) if result["members"] else "unresolved")
            )
            st.dataframe(result["candidates"], hide_index=True)
            st.caption("Candidate scores are compatibility signals, not probabilities or approval.")
            preview_json("Identity evidence and historical checkpoint", result)
    with right:
        with st.container(border=True):
            st.subheader("Explicit review")
            st.write(
                "Confirming two entity names does not collapse separate budgets, projects "
                "or economic facts."
            )
            decision = st.selectbox("Decision", ["same_as", "cannot_link", "alias", "retract"])
            other = st.text_input("Other entity ID", value="acme-sl")
            scope = st.text_input("Alias scope / identity decision ID to retract")
            evidence = st.text_input("Evidence IDs (comma-separated)", value="e:contract")
            note = st.text_area("Review note")
            approved = st.checkbox("I reviewed these identities and supporting evidence.")
            if st.button("Record reviewed decision", disabled=not approved or not note):
                identifier = "ui:identity:" + uuid4().hex
                review_id = identifier + ":evidence"
                refs = [s.strip() for s in evidence.split(",") if s.strip()] + [review_id]
                payload = (
                    dict(
                        kind="retraction",
                        id=identifier,
                        target_kind="identity",
                        target_id=scope,
                        evidence_refs=refs,
                    )
                    if decision == "retract"
                    else dict(
                        kind="identity",
                        id=identifier,
                        left=reference,
                        right=other,
                        relation=decision,
                        scope=scope if decision == "alias" else None,
                        evidence_refs=refs,
                    )
                )
                from paco.models import Event

                try:
                    event = Event.model_validate(
                        dict(
                            id="event:" + identifier,
                            transaction_id="review:" + identifier,
                            namespace=st.session_state.namespace,
                            writer=dict(type="human", id="playground-reviewer"),
                            recorded_at=now(),
                            payload=payload,
                        )
                    )
                    preview_json("Reviewed event", event.model_dump(mode="json"))
                    result = rpc(
                        "learn",
                        dict(
                            request=dict(
                                namespace=st.session_state.namespace,
                                writer=event.writer.model_dump(mode="json"),
                                events=[
                                    dict(
                                        id="event:" + review_id,
                                        transaction_id=event.transaction_id,
                                        recorded_at=event.recorded_at.isoformat(),
                                        payload=dict(
                                            kind="evidence",
                                            id=review_id,
                                            source_id=review_id,
                                            source_text=note,
                                            observed_at=event.recorded_at.isoformat(),
                                            author_label="playground-reviewer",
                                        ),
                                    ),
                                    event.model_dump(mode="json"),
                                ],
                            )
                        ),
                    )
                    if result:
                        st.success(
                            "Identity decision committed; original entities and facts "
                            "remain immutable."
                        )
                except ValueError as exc:
                    st.error(str(exc))
    if st.button("Inspect historical decisions and retractions"):
        result = records(["identity", "retraction", "identifier"])
        st.json(result)


def show_result(response):
    result = response["result"]
    bounds = result.get("total") or {"lower": None, "upper": None}
    a, b, c = st.columns(3)
    a.metric("Lower bound", bounds["lower"] or "Unknown")
    b.metric("Upper bound", bounds["upper"] or "Unknown")
    c.metric("Unit", result.get("unit") or "Unresolved")
    st.caption("DETERMINISTIC EXECUTION · no inference · checkpoint " + str(result["checkpoint"]))
    if result["issues"]:
        st.warning("; ".join(result["issues"]))
    st.dataframe(
        [
            dict(**row["coordinates"], lower=row["bounds"]["lower"], upper=row["bounds"]["upper"])
            for row in result["rows"]
        ],
        hide_index=True,
    )
    preview_json("Measure, grain, temporal filters and identity policies", result["query"])
    preview_json(
        "Assumptions and actual executed plans",
        dict(
            assumptions=result["assumptions"],
            logical=result["logical_plan"],
            physical=result["physical_plan"],
            context=result["context"],
            timings=result["timings"],
        ),
    )
    if response.get("reference") and st.button("Reconstruct original provenance"):
        trace = rpc("trace", dict(request=dict(reference=response["reference"])))
        if trace:
            st.session_state.trace = trace
    if st.session_state.get("trace"):
        preview_json("Historical evidence and proof expressions", st.session_state.trace)


def compute():
    from paco.compute_example import query as demo_query
    from paco.compute_models import ComputeQuery

    method = st.segmented_control(
        "Query input",
        ["Structured configuration", "Natural language"],
        default="Structured configuration",
    )
    measure = st.text_input("Measure version ID", value="budget:1")
    contract = st.text_input("Approved contract ID", value="budget:contract")
    grain = st.text_input("Measure grain (comma-separated)", value="organization,project,period")
    dimensions = st.text_input(
        "Approved dimension versions (comma-separated)", placeholder="region:definition:1"
    )
    scenario = st.checkbox("Include hypothetical amounts as optional scenarios")
    independent = st.checkbox(
        "Assume distinct fact IDs represent independent economic events.", value=False
    )
    q = demo_query(namespace=st.session_state.namespace, provenance_mode="summary").model_dump(
        mode="json"
    )
    q.update(
        context(),
        measure={"id": measure},
        contract_id=contract,
        grain=[x.strip() for x in grain.split(",") if x.strip()],
        dimensions=[x.strip() for x in dimensions.split(",") if x.strip()],
        economic_assumption="distinct_facts" if independent else None,
        modalities=["asserted", "verified", "hypothetical"]
        if scenario
        else ["asserted", "verified"],
        hypothetical_policy="optional" if scenario else "exclude",
    )
    with st.expander("Advanced typed filters (JSON array)"):
        filters = st.text_area("Filters", value="[]")
    try:
        q["filters"] = json.loads(filters)
        typed = ComputeQuery.model_validate(q).model_dump(mode="json")
    except ValueError as exc:
        st.error(str(exc))
        return
    preview_json("Review typed computation plan", typed)
    if method == "Natural language":
        st.info(
            "Finite catalog selection uses local inference. The selected typed plan needs "
            "approval; numerical execution never uses a model."
        )
        question = st.text_input("Question", placeholder="What is the total budget?")
        if st.button(
            "Compile analytical question",
            disabled=not st.session_state.inference_allowed or not question,
        ):
            submit(
                "query_compile",
                dict(
                    text=question,
                    options=[
                        dict(
                            id="reviewed-budget",
                            description="The budget query configured above, with its exact "
                            "dimensions, time and scenario policy.",
                            operation="compute",
                            arguments=typed,
                            terms=["budget", "presupuesto"],
                        )
                    ],
                ),
                "Analytical plan",
            )
        plan = next(
            (
                j["receipt"]["result"]["result"]
                for j in reversed(st.session_state.jobs)
                if j["receipt"]["operation"] == "query_compile"
                and j["arguments"]["text"] == question
                and j["arguments"]["options"][0]["arguments"] == typed
                and j["receipt"]["state"] == "completed"
                and j["receipt"]["namespace"] == st.session_state.namespace
            ),
            None,
        )
        if plan:
            st.json(plan)
            if plan["status"] == "proposed":
                if st.checkbox("I approve this selected analytical plan.") and st.button(
                    "Execute approved plan", type="primary"
                ):
                    result = rpc("compute", dict(query=plan["plan"]["arguments"]))
                    if result:
                        st.session_state.computed = result
                        st.session_state.pop("trace", None)
                        st.session_state.pop("verification", None)
            else:
                st.warning(plan.get("clarification", "Unsupported analytical request"))
        jobs_panel()
    elif st.button("Execute deterministic query", type="primary"):
        result = rpc("compute", dict(query=typed))
        if result:
            st.session_state.computed = result
            st.session_state.pop("trace", None)
            st.session_state.pop("verification", None)
    response = st.session_state.get("computed")
    if response:
        show_result(response)
        st.divider()
        st.subheader("Verify a modeled constraint")
        cols = st.columns(3)
        comparator = cols[0].selectbox("Comparator", ["le", "lt", "ge", "gt", "eq"])
        threshold = cols[1].text_input("Exact threshold", value="400000")
        unit = cols[2].text_input("Constraint unit", value=response["result"].get("unit") or "EUR")
        if st.button("Verify constraint"):
            ref = response.get("reference")
            result = rpc(
                "verify",
                dict(
                    query=dict(
                        query=ref["query"] if ref else response["result"]["query"],
                        comparator=comparator,
                        threshold=threshold,
                        unit=unit,
                    )
                ),
            )
            if result:
                st.session_state.verification = result
        if st.session_state.get("verification"):
            verification = st.session_state.verification
            st.subheader(verification["status"].upper())
            st.caption(
                "Satisfied, violated, indeterminate and unsupported describe modeled "
                "evidence, not real-world truth."
            )
            preview_json("Verification detail", verification)


def algebra():
    st.caption(
        "Two distinct views: your executed query, and explicitly labeled educational "
        "kernel examples."
    )
    if st.session_state.get("computed"):
        result = st.session_state.computed["result"]
        with st.container(border=True):
            st.subheader("Your executed mathematical plan")
            st.write(
                "Boolean reachability determines membership before numeric contraction; "
                "multiple paths do not multiply a fact."
            )
            st.json(
                dict(
                    checkpoint=result["checkpoint"],
                    physical_plan=result["physical_plan"],
                    assumptions=result["assumptions"],
                    bounds=result["total"],
                )
            )
    cols = st.columns(2)
    if cols[0].button("Run educational sparse operators", type="primary"):
        inspect_job("education")
    if cols[1].button("Discover current formal concepts"):
        inspect_job("discovery")
    educational = latest_inspection("education")
    if educational:
        st.subheader("Budget × sector membership")
        st.info(educational["label"])
        st.write(educational["interpretation"])
        st.code(educational["expression"], language=None)
        left, right = st.columns(2)
        with left:
            st.caption("Sparse coordinates · exact integer coefficients")
            st.dataframe(educational["membership"]["coordinates"], hide_index=True)
            st.caption(
                f"Shape {educational['membership']['shape']} · "
                f"{educational['membership']['nonzero']} nonzero entries"
            )
        with right:
            import plotly.graph_objects as go

            coords = educational["membership"]["coordinates"]
            fig = go.Figure(
                go.Scatter(
                    x=[c["coordinate"][1] for c in coords],
                    y=[c["coordinate"][0] for c in coords],
                    mode="markers",
                    marker=dict(size=23, color="#65dfc2", symbol="square"),
                )
            )
            fig.update_layout(
                height=260,
                xaxis_title="Sector coordinate",
                yaxis_title="Fact coordinate",
                paper_bgcolor="#121c26",
                plot_bgcolor="#121c26",
                font_color="#dce6ef",
                margin=dict(t=10, b=35, l=50, r=10),
            )
            st.plotly_chart(fig, key="sparse-coordinates", config={"displaylogo": False})
        preview_json(
            "Executed result and finite polynomial composition",
            dict(result=educational["result"], polynomial=educational["polynomial"]),
        )
    discovery = latest_inspection("discovery")
    if discovery:
        st.subheader("Emergent formal concepts")
        st.caption(
            f"{discovery['object_count']} observed facts · complete enumeration: "
            f"{discovery['complete']} · checkpoint {discovery['checkpoint']}"
        )
        st.warning(
            "These are structural candidates. Discovery does not approve business meanings "
            "or dimensions."
        )
        nodes = [
            dict(id=str(i), record_id=str(i), label=f"C{i} · {c['support']} facts")
            for i, c in enumerate(discovery["concepts"])
        ]
        edges = [dict(source=str(a), target=str(b)) for a, b in discovery["inclusion_order"]]
        st.plotly_chart(
            graph_figure(nodes, edges), key="concept-order", config={"displaylogo": False}
        )
        st.caption("Edges are actual strict extent inclusion, not a claimed Hasse reduction.")
        preview_json("Observed incidence, candidate shapes and dimension memberships", discovery)
    jobs_panel()


def observatory():
    if st.button("Refresh runtime diagnostics", type="primary"):
        value = rpc("service_diagnostics", {})
        if value:
            st.session_state.diagnostics = value
    diag = st.session_state.get("diagnostics")
    if not diag:
        st.info("Connect to the local service to observe runtime state.")
        return
    worker = diag["worker"]
    cols = st.columns(4)
    cols[0].metric("Service", "Ready" if diag["ready"] else "Stopping")
    cols[1].metric("Single owner PID", str(diag.get("owner_pid", "Unavailable")))
    cols[2].metric("Inference worker", "Running" if worker["alive"] else "Not loaded")
    cols[3].metric("Queued inference", diag["jobs"]["queued"]["inference"])
    st.caption("Diagnostics are observed locally at refresh. No estimated token or energy savings.")
    completed = [j for j in st.session_state.jobs if j["receipt"]["state"] == "completed"]
    proposals = [
        proposal_of(j) for j in completed if j["receipt"]["operation"] == "semantic_compile"
    ]
    cols = st.columns(3)
    cols[0].metric("Observed compilation calls", sum(p["inference_calls"] for p in proposals))
    cols[1].metric("Observed input tokens", sum(p["input_tokens"] for p in proposals))
    cols[2].metric("Observed generated tokens", sum(p["generated_tokens"] for p in proposals))
    st.caption(
        "Counters cover completed source proposals retained in this UI session, not all "
        "service clients. Query-selection metrics are in their job results."
    )
    preview_json("Actual queues, process memory and loaded provider identities", diag)
    st.write(
        "Client session totals: not exposed by this service version. Avoided-token "
        "counterfactual: not measured."
    )
    if st.button("Warm configured local models", disabled=not st.session_state.inference_allowed):
        submit("model_warmup", {}, "Explicit model warmup")
    jobs_panel()
    for job in st.session_state.jobs:
        preview_json(job["label"] + " · details", job["receipt"])


def run(tour=None):
    st.set_page_config(page_title="PACO · Knowledge Playground", page_icon="◈", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    defaults = dict(
        namespace="golden",
        valid_at="2026-02-01T00:00:00Z",
        as_of="",
        checkpoint="",
        jobs=[],
        inference_allowed=False,
        last_rpc_seconds=0,
    )
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
    if "client" not in st.session_state:
        st.session_state.client = PlaygroundClient(
            os.environ.get("PACO_SERVICE_URL", "http://127.0.0.1:8766"),
            os.environ.get("PACO_TOKEN_FILE", "shared.duckdb.service-token"),
        )
    with st.sidebar:
        st.markdown(
            '<div class="paco-brand">PACO</div><div class="paco-sub">COMPUTABLE '
            "MEMORY<br>Knowledge Playground</div>",
            unsafe_allow_html=True,
        )
        choices = ("Guided visit", *WORKSPACES) if tour else WORKSPACES
        workspace = st.radio("Workspace", choices, label_visibility="collapsed")
        st.divider()
        st.text_input("Namespace", key="namespace", max_chars=128)
        with st.expander("Temporal context"):
            st.text_input("Valid at (ISO timestamp)", key="valid_at")
            st.text_input("Known as of (optional ISO)", key="as_of")
            st.text_input("Checkpoint event ID (blank = latest)", key="checkpoint")
        st.toggle("Allow local inference", key="inference_allowed")
        st.caption("Mathematical reads never require inference.")
        st.divider()
        st.caption("LOCAL SERVICE")
        st.code(client().url, language=None)
        if st.button("Check connection") or "diagnostics" not in st.session_state:
            st.session_state.pop("diagnostics", None)
            result = rpc("service_diagnostics", {})
            if result:
                st.session_state.diagnostics = result
        if st.session_state.get("diagnostics"):
            st.caption("● Last check connected · one database owner")
        st.caption("Any model. Any agent. Any harness.")
    signature = json.dumps(context(), sort_keys=True)
    if st.session_state.get("context_signature") != signature:
        for key in ("computed", "trace", "verification", "identity_result"):
            st.session_state.pop(key, None)
        st.session_state.context_signature = signature
    st.markdown(
        '<div class="paco-eyebrow">PERSISTENT KNOWLEDGE / LOCAL-FIRST</div>', unsafe_allow_html=True
    )
    st.title(workspace)
    if workspace == "Guided visit":
        tour()
        return
    st.write(DESCRIPTIONS[workspace])
    st.divider()
    {
        "Learn": learn,
        "Knowledge Explorer": explorer,
        "Identity": identity,
        "Compute": compute,
        "Algebra Lab": algebra,
        "Observatory": observatory,
    }[workspace]()


if __name__ == "__main__":
    run()
