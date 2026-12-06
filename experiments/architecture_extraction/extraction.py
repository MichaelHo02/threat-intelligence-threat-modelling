import json
from time import monotonic

from openai import LengthFinishReasonError
from pydantic import ValidationError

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
    messages = [
        {"role": "system", "content": instructions},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    token_cap = limit
    for attempt in range(3):
        try:
            heartbeat = monotonic()
            with client.chat.completions.stream(
                model=model,
                temperature=0,
                max_completion_tokens=token_cap,
                messages=messages,
                response_format=schema,
            ) as stream:
                for event in stream:
                    if event.type == "content.delta" and monotonic() - heartbeat >= 45:
                        print(f"Receiving {schema.__name__} output", flush=True)
                        heartbeat = monotonic()
                response = stream.get_final_completion()
            parsed = response.choices[0].message.parsed
            if parsed is None:
                raise ValueError(f"{schema.__name__}: no structured result")
            return parsed
        except LengthFinishReasonError:
            if attempt == 2:
                raise
            token_cap = min(token_cap * 2, 26000)
            if schema is Anchors and not any(
                message["content"].startswith("The anchor list exceeded") for message in messages[2:]
            ):
                messages.append({
                    "role": "user",
                    "content": "The anchor list exceeded the output limit. Return at most "
                               "160 distinct anchors, each at most 12 words. Prefer short, "
                               "exact quotes that support different architecture facts. "
                               "Include the full document in your search and follow the same guidance.",
                })
            print(f"Retry {schema.__name__}: truncated output, cap={token_cap}", flush=True)
        except ValidationError as error:
            if attempt == 2:
                raise
            details = error.errors(include_input=False, include_context=False, include_url=False)
            messages = messages[:2] + [{
                "role": "user",
                "content": "Correct these validation errors. Preserve the original task, "
                           "use only the source text and return the same schema. "
                           + json.dumps(details),
            }]
            print(f"Retry {schema.__name__}: {json.dumps(details)}", flush=True)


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
    graph = {
        "assets": [asset.model_dump() for asset in assets.values()],
        "data_flows": [
            DataFlow(source=f.source, target=f.target, data=f.relation or None).model_dump()
            for f in accepted
        ],
        "trust_boundaries": [b.model_dump() for b in initial.trust_boundaries + extra.trust_boundaries],
        "memberships": [m.model_dump() for m in initial.memberships + extra.memberships],
    }
    try:
        return Architecture.model_validate(graph)
    except ValidationError as error:
        details = error.errors(include_input=False, include_context=False, include_url=False)
        print(f"Repair assembled graph references: {json.dumps(details)}", flush=True)
        return stage(
            Architecture,
            "Repair invalid asset references in this graph using the supplied document. "
            "Preserve valid nodes and edges. Do not add new flows, memberships, or boundaries.",
            6500, graph=graph, validation_errors=details,
        )
