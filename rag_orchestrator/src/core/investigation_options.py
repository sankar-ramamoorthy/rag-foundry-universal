"""Spec 023 T504–506. Project only known public fields of the 0.12 contract."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

Kind = Literal["ollama", "hosted"]
# Spec 030: the two contracts accepted during the transition. The second is
# PA-10's draft and is not yet pinned (tests/contracts/investigation_consumer.json).
LISTED_CONTRACT = "0.12.0-draft"
UNLISTED_CONTRACT = "0.13.0-draft"
Value = int | float | str
Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.:+/-]{0,255}$")]
Money = Annotated[str, Field(pattern=r"^-?[0-9]{1,24}(\.[0-9]{1,20})?$")]
LIMITS = {
    "model_calls",
    "tool_calls",
    "model_bytes",
    "max_total_tokens",
    "planning_context_tokens",
    "max_refusals",
    "wall_seconds",
    "action_mode",
}
SETTINGS = {
    "max_tokens",
    "timeout_seconds",
    "temperature",
    "top_p",
    "seed",
    "reasoning",
    "provider_context_tokens",
}


class Control(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, strict=True)
    group: Literal["limits", "model_settings"]
    type: Literal["int", "number", "category"]
    available: bool
    default: Value | None = None
    minimum: float | None = None
    maximum: float | None = None
    ceiling: float | None = None
    values: list[Name] = Field(default_factory=list)
    restriction: Literal["only the default value is accepted"] | None = None


class BudgetOffer(BaseModel):
    currency: Literal["USD"]
    minimum: Money
    maximum: Money
    ceiling: Money | None = None


class Target(BaseModel):
    connection: Name
    model: Name
    kind: Kind


class InvestigationOptions(BaseModel):
    permitted_repo_ids: list[UUID] | None = None
    targets: list[Target] = Field(default_factory=list)
    settings_by_kind: dict[Kind, dict[str, Control]] = Field(default_factory=dict)
    cost_budget: BudgetOffer | None = None
    fixture: bool = False


class RuntimeEndpoint(BaseModel):
    available: bool
    connections: list[dict]
    settings_by_kind: dict[str, dict[str, dict]]
    cost_budget: BudgetOffer | None = None


class RuntimeCapabilities(BaseModel):
    contract_version: Literal["0.12.0-draft", "0.13.0-draft"]
    permitted_repo_ids: list[UUID] | None = None
    llm_endpoints: dict[str, dict]
    features: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def _repository_rule(self):
        present = "permitted_repo_ids" in self.model_fields_set
        if present and self.permitted_repo_ids is None:
            raise ValueError("permitted_repo_ids must not be null")
        if self.contract_version == LISTED_CONTRACT:
            if not present:
                raise ValueError("permitted_repo_ids is required")
        elif present and not self.permitted_repo_ids:
            raise ValueError("permitted_repo_ids must not be empty")
        elif not present and self.features.get("evidence_pass") is not True:
            # "Every repository" is only safe with a runtime that sends the pass.
            raise ValueError("an unrestricted runtime must support the pass")
        return self

    def public(self, inventory: dict[str, list[str]]) -> InvestigationOptions:
        endpoint = RuntimeEndpoint.model_validate(self.llm_endpoints["foundry"])
        if not endpoint.available:
            raise ValueError("gateway unavailable")
        result = InvestigationOptions(
            permitted_repo_ids=self.permitted_repo_ids, cost_budget=endpoint.cost_budget
        )
        for entry in endpoint.connections:
            name, _, model = entry["name"].partition("/")
            kind = entry["kind"]
            if model not in inventory.get(name, []) or not model:
                continue
            if (kind == "hosted" and name != "near") or kind not in (
                "ollama",
                "hosted",
            ):
                continue
            if kind not in result.settings_by_kind:
                controls = {}
                for key, raw in endpoint.settings_by_kind[kind].items():
                    if key not in LIMITS | SETTINGS or raw.get("available") is not True:
                        continue
                    control = Control.model_validate(raw)
                    if (control.group == "limits") != (key in LIMITS):
                        raise ValueError("unexpected setting group")
                    controls[key] = control
                result.settings_by_kind[kind] = controls
            result.targets.append(Target(connection=name, model=model, kind=kind))
        return result


def _check_budget(options: InvestigationOptions, value: Value) -> None:
    import re

    budget = options.cost_budget
    if (
        budget is None
        or not isinstance(value, str)
        or not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,6})?", value)
        or not Decimal(budget.minimum)
        <= Decimal(value)
        <= min(
            Decimal(budget.maximum),
            Decimal(budget.ceiling or budget.maximum),
        )
    ):
        raise ValueError("USD budget is unavailable or out of range.")


def _validate_control(
    options: InvestigationOptions, target: Target, group: str, key: str, value: Value
) -> None:
    control = options.settings_by_kind[target.kind].get(key)
    if (
        not control
        or group != control.group
        or (control.restriction and control.default != value)
    ):
        raise ValueError("Unsupported investigation setting.")
    if control.type == "category":
        if value not in control.values:
            raise ValueError("Unsupported choice.")
    elif (
        isinstance(value, str)
        or (control.type == "int" and not isinstance(value, int))
        or (control.minimum is not None and value < control.minimum)
        or any(
            bound is not None and value > bound
            for bound in [control.maximum, control.ceiling]
        )
        or (key == "top_p" and value == 0)
    ):
        raise ValueError("Setting outside the permitted range.")


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    connection: Name
    model: Name
    limits: dict[str, Value] = Field(default_factory=dict)
    model_settings: dict[str, Value] = Field(default_factory=dict)

    def payload(self, repo_id: str, options: InvestigationOptions) -> dict:
        permitted = options.permitted_repo_ids
        if permitted is not None and UUID(repo_id) not in permitted:
            raise ValueError("Repository not permitted for Investigate.")
        target = next(
            (
                t
                for t in options.targets
                if t.connection == self.connection and t.model == self.model
            ),
            None,
        )
        if not target:
            raise ValueError("Model unavailable for this connection. Refresh models.")
        out: dict = {"model_alias": f"{target.connection}/{target.model}"}
        for group, values in (
            ("limits", self.limits),
            ("model_settings", self.model_settings),
        ):
            for key, value in values.items():
                if group == "limits" and key == "max_cost_usd":
                    _check_budget(options, value)
                    continue
                _validate_control(options, target, group, key, value)
            if values:
                out[group] = values
        return out


class Effective(BaseModel):
    limits: dict[str, Value | None] = Field(default_factory=dict)
    model_settings: dict[str, Value | None] = Field(default_factory=dict)
    ceilings_version: int | None = None

    @field_validator("limits", "model_settings", mode="before")
    @classmethod
    def known(cls, v, info):
        keys = LIMITS | {"max_cost_usd"} if info.field_name == "limits" else SETTINGS
        if not isinstance(v, dict):
            raise ValueError("invalid configuration")
        return {k: x for k, x in v.items() if k in keys}


class ReportedTokens(BaseModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class Usage(BaseModel):
    budget: int | None = None
    charged: int | None = None
    remaining: int | None = None
    reported: ReportedTokens | None = None
    estimated: ReportedTokens | None = None
    unknown_calls: int | None = None
    complete: bool | None = None


class Rates(BaseModel):
    input_per_million: Money | None = None
    output_per_million: Money | None = None
    valid_until: datetime | None = None


class Cost(BaseModel):
    currency: Literal["USD"] | None = None
    budget: Money | None = None
    charged: Money | None = None
    remaining: Money | None = None
    charged_from_reported_usage: Money | None = None
    exceeded: bool | None = None
    complete: bool | None = None
    price: Rates | None = None


class Execution(BaseModel):
    gateway: Target | None = None
    effective: Effective | None = None
    token_usage: Usage | None = None
    cost: Cost | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
