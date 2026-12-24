"""Independent set traversal and rational summation oracle; no tensor imports."""

from paco.intervals import Interval


def reference_memberships(
    seeds, edges_by_step, equivalent, *, max_work=2000000, max_memberships=200000
):
    current = {f: {equivalent.get(e, e) for e in entities} for f, entities in seeds.items()}
    work = 0
    for edges in edges_by_step:
        adjacent = {}
        for source, target in edges:
            work += 1
            if work > max_work:
                raise ValueError("Reference path work cap exceeded")
            adjacent.setdefault(equivalent.get(source, source), set()).add(
                equivalent.get(target, target)
            )
        updated = {}
        count = 0
        for fact, members in current.items():
            targets = set()
            for source in members:
                for target in adjacent.get(source, ()):
                    work += 1
                    if work > max_work:
                        raise ValueError("Reference path work cap exceeded")
                    if target not in targets:
                        targets.add(target)
                        count += 1
                        if count > max_memberships:
                            raise ValueError("Reference path membership cap exceeded")
            updated[fact] = targets
        current = updated
    return current


def reference_sum(amounts, memberships):
    rows = {}
    total = Interval.point(0)
    for fact, amount in amounts.items():
        total += amount
        for bucket in memberships[fact]:
            rows[bucket] = rows.get(bucket, Interval.point(0)) + amount
    return rows, total


def reference_amounts(snapshot, query, selected_facts):
    """Independent numerical interpretation after shared snapshot/contract validation."""
    from fractions import Fraction

    output = {}
    for fact in selected_facts:
        claims = [
            snapshot.claims[c]
            for c in snapshot.facts[fact].active_claim_ids
            if snapshot.claims[c].modality in query.modalities
        ]
        lows, highs = [], []
        unknown = False
        for claim in claims:
            if query.operation == "COUNT":
                value = Fraction(1)
            elif claim.value is None:
                unknown = True
                continue
            else:
                value = Fraction(claim.value)
            lows.append(min(Fraction(0), value) if claim.modality == "hypothetical" else value)
            highs.append(max(Fraction(0), value) if claim.modality == "hypothetical" else value)
        if unknown or not claims:
            output[fact] = Interval(0, 1) if query.operation == "COUNT" else Interval.unknown()
        else:
            output[fact] = Interval(min(lows), max(highs))
    return output
