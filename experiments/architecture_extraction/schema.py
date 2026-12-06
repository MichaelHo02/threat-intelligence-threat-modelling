from pydantic import BaseModel, ConfigDict, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Asset(Record):
    id: str
    name: str


class DataFlow(Record):
    source: str
    target: str
    data: str | None


class Boundary(Record):
    name: str
    zones: list[str]


class Membership(Record):
    asset_id: str
    zone: str


class Architecture(Record):
    assets: list[Asset]
    data_flows: list[DataFlow]
    trust_boundaries: list[Boundary]
    memberships: list[Membership]

    @model_validator(mode="after")
    def check_references(self):
        assets = {asset.id for asset in self.assets}
        if len(assets) != len(self.assets) or "" in assets:
            raise ValueError("Asset IDs must be unique and nonempty")
        for index, flow in enumerate(self.data_flows):
            if not {flow.source, flow.target} <= assets:
                missing = sorted({flow.source, flow.target} - assets)
                raise ValueError(f"data_flows[{index}] references unknown IDs {missing!r}; available IDs: {sorted(assets)!r}")
        for index, membership in enumerate(self.memberships):
            if membership.asset_id not in assets:
                raise ValueError(f"memberships[{index}].asset_id {membership.asset_id!r} is unknown; available IDs: {sorted(assets)!r}")
        return self
