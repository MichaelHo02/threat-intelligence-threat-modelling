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
        for flow in self.data_flows:
            if not {flow.source, flow.target} <= assets:
                raise ValueError("Flow endpoints must reference asset IDs")
        for membership in self.memberships:
            if membership.asset_id not in assets:
                raise ValueError("Boundary members must reference asset IDs")
        return self
