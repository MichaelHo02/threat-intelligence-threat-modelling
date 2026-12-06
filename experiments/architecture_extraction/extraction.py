import json

from .prompts import EXTRACT, GENERIC, STRIDE
from .schema import Architecture, Asset, Boundary, DataFlow, Membership, Record


class Anchor(Record):
    span: int
    quote: str


class Anchors(Record):
    anchors: list[Anchor]


class Candidate(Record):
    source: str
    relation: str
    target: str
    evidence: list[int]


class Candidates(Record):
    assets: list[Asset]
    trust_boundaries: list[Boundary]
    memberships: list[Membership]
    flows: list[Candidate]


class Verdict(Record):
    supported_indices: list[int]


def request(client, model, schema, instructions, payload, limit):
    response = client.beta.chat.completions.parse(
        model=model,
        temperature=0,
        max_completion_tokens=limit,
        messages=[
            {"role": "system", "content": instructions},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        response_format=schema,
    )
    parsed = response.choices[0].message.parsed
    if parsed is None:
        raise ValueError("Model did not return a structured result")
    return parsed


def direct(client, model, spans):
    return request(client, model, Architecture, EXTRACT, {"document": spans}, 6500)


def aevs(client, model, spans, guided):
    guidance = STRIDE if guided else GENERIC

    def stage(schema, instruction, limit, **payload):
        return request(client, model, schema, instruction, {"document": spans, **payload}, limit)

    proposed = stage(Anchors, "Quote exact short anchors and use zero-based span indices. " + guidance, 6500)
    anchors = [
        anchor for anchor in proposed.anchors
        if 0 <= anchor.span < len(spans) and anchor.quote.strip() and anchor.quote in spans[anchor.span]
    ]
    instructions = EXTRACT + """ Use anchors to propose candidate flows. Use
asset IDs for endpoints, put the literal payload name in relation (empty for
unnamed data), and assign zero-based supporting span indices."""
    initial = stage(Candidates, instructions, 6500, anchors=[a.model_dump() for a in anchors])
    used = {index for flow in initial.flows for index in flow.evidence}
    unused = [anchor.model_dump() for anchor in anchors if anchor.span not in used]
    extra = stage(
        Candidates, instructions + " Return only additions and any assets they reference. " + guidance,
        6500, unused_anchors=unused, current=initial.model_dump(),
    )
    assets = {asset.id: asset for asset in initial.assets}
    for asset in extra.assets:
        assets.setdefault(asset.id, asset)
    candidates = { (f.source, f.target, f.relation): f for f in initial.flows }
    for flow in extra.flows:
        candidates.setdefault((flow.source, flow.target, flow.relation), flow)

    anchored = {}
    for anchor in anchors:
        anchored.setdefault(anchor.span, []).append(anchor.quote.casefold())
    accepted = []
    ambiguous = []
    for flow in candidates.values():
        if flow.source not in assets or flow.target not in assets:
            continue
        terms = [assets[flow.source].name, assets[flow.target].name, flow.relation]
        if all(
            any(term.casefold() in quote for index in flow.evidence for quote in anchored.get(index, []))
            for term in terms if term
        ):
            accepted.append(flow)
        else:
            ambiguous.append(flow)

    verdict = stage(
        Verdict, "Return the zero-based indices of the candidate flows supported by the document. "
        "Check the transfer and its direction. Asset IDs refer to the supplied asset names.",
        2000, assets=[asset.model_dump() for asset in assets.values()],
        candidates=[flow.model_dump() for flow in ambiguous],
    )
    accepted.extend(ambiguous[i] for i in sorted(set(verdict.supported_indices)) if 0 <= i < len(ambiguous))
    return Architecture(
        assets=list(assets.values()),
        data_flows=[DataFlow(source=f.source, target=f.target, data=f.relation or None) for f in accepted],
        trust_boundaries=initial.trust_boundaries + extra.trust_boundaries,
        memberships=initial.memberships + extra.memberships,
    )
