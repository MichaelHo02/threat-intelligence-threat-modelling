import json

from .prompts import EXTRACT, GENERIC, STRIDE
from .schema import Architecture, Asset, Boundary, DataFlow, Membership, Record


MAP_OUTPUT_TOKENS = 26_000
VERDICT_OUTPUT_TOKENS = 2_000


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


def request(client, model, schema, instructions, payload, limit, *, label, validate=None):
    messages = [
        {"role": "system", "content": instructions},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    print(f"{label}: requesting structured output, cap={limit}", flush=True)
    with client.chat.completions.stream(
        model=model,
        temperature=0,
        max_completion_tokens=limit,
        messages=messages,
        response_format=schema,
    ) as stream:
        response = stream.get_final_completion()

    message = response.choices[0].message
    if message.parsed is None:
        raise ValueError(f"{schema.__name__}: {message.refusal or 'no structured result'}")
    if validate is not None:
        validate(message.parsed)
    return message.parsed


def direct(stage, spans):
    return stage("direct", Architecture, EXTRACT, {"document": spans}, MAP_OUTPUT_TOKENS)


def check_candidates(result, existing_assets, span_count):
    assets = dict(existing_assets)
    for asset in result.assets:
        if not asset.id or (asset.id in assets and assets[asset.id] != asset):
            raise ValueError(f"Invalid or conflicting candidate asset ID: {asset.id!r}")
        assets[asset.id] = asset
    for index, flow in enumerate(result.flows):
        missing = {flow.source, flow.target} - assets.keys()
        if missing:
            raise ValueError(f"flows[{index}] references unknown IDs {sorted(missing)!r}; available IDs: {sorted(assets)!r}")
        if any(span < 0 or span >= span_count for span in flow.evidence):
            raise ValueError(f"flows[{index}].evidence references a nonexistent span")
    for index, membership in enumerate(result.memberships):
        if membership.asset_id not in assets:
            raise ValueError(f"memberships[{index}].asset_id {membership.asset_id!r} is unknown")


def aevs(stage, spans, guided):
    guidance = STRIDE if guided else GENERIC

    def extract(name, schema, instruction, limit, *, validate=None, **payload):
        return stage(name, schema, instruction, {"document": spans, **payload}, limit, validate=validate)

    proposed = extract(
        "anchors", Anchors, "Quote exact short anchors and use zero-based span indices. " + guidance, MAP_OUTPUT_TOKENS
    )
    anchors = [
        anchor for anchor in proposed.anchors
        if 0 <= anchor.span < len(spans) and anchor.quote.strip() and anchor.quote in spans[anchor.span]
    ]
    instructions = EXTRACT + """ Use anchors to propose candidate flows. Use
asset IDs for endpoints, put the literal payload name in relation (empty for
unnamed data), and assign zero-based supporting span indices."""
    initial = extract(
        "candidates", Candidates, instructions, MAP_OUTPUT_TOKENS,
        anchors=[anchor.model_dump() for anchor in anchors],
        validate=lambda result: check_candidates(result, {}, len(spans)),
    )
    used = {index for flow in initial.flows for index in flow.evidence}
    unused = [anchor.model_dump() for anchor in anchors if anchor.span not in used]
    extra = extract(
        "supplement", Candidates,
        instructions + " Return only additions. Reuse existing asset IDs. Include only new assets. " + guidance,
        MAP_OUTPUT_TOKENS, unused_anchors=unused, current=initial.model_dump(),
        validate=lambda result: check_candidates(
            result, {asset.id: asset for asset in initial.assets}, len(spans)
        ),
    )
    assets = {asset.id: asset for asset in initial.assets + extra.assets}
    candidates = {}
    for flow in initial.flows + extra.flows:
        key = (flow.source, flow.target, flow.relation)
        if key in candidates:
            combined = candidates[key].evidence + flow.evidence
            candidates[key].evidence = sorted(set(combined))
        else:
            candidates[key] = flow.model_copy(deep=True)

    flows = list(candidates.values())
    accepted = []
    for start in range(0, len(flows), 40):
        batch = flows[start:start + 40]
        relevant_assets = {asset_id for flow in batch for asset_id in (flow.source, flow.target)}
        def check_verdict(result):
            if any(index < 0 or index >= len(batch) for index in result.supported_indices):
                raise ValueError(f"Supported indices must be between 0 and {len(batch) - 1}")
        verdict = extract(
            f"verify-{start // 40 + 1}", Verdict,
            "Return zero-based indices of flows whose complete transfer is supported by the document. "
            "Check the sender, receiver and direction together. Mere co-occurrence is insufficient.",
            VERDICT_OUTPUT_TOKENS,
            assets=[assets[key].model_dump() for key in sorted(relevant_assets)],
            candidates=[flow.model_dump() for flow in batch],
            validate=check_verdict,
        )
        indices = set(verdict.supported_indices)
        accepted.extend(batch[index] for index in sorted(indices))

    return Architecture(
        assets=list(assets.values()),
        data_flows=[DataFlow(source=f.source, target=f.target, data=f.relation or None) for f in accepted],
        trust_boundaries=initial.trust_boundaries + extra.trust_boundaries,
        memberships=initial.memberships + extra.memberships,
    )
