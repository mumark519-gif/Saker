"""Shared validated company-analysis inputs for Finance and canonical Work."""
from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class FcffComponents(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    ebit: float
    tax_rate: float = Field(ge=0, le=1)
    depreciation_and_amortization: float = Field(ge=0)
    capital_expenditures: float = Field(ge=0)
    change_in_net_working_capital: float
    currency: str = Field(min_length=3, max_length=3)
    period_end: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    source_reference: str = Field(min_length=1, max_length=500)

    @field_validator("currency")
    @classmethod
    def valid_currency(cls, value: str) -> str:
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("currency must be a three-letter code")
        return normalized

    @field_validator("period_end")
    @classmethod
    def valid_period_end(cls, value: str) -> str:
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("period_end must be a valid ISO date") from exc
        return value

    @field_validator("source_reference")
    @classmethod
    def valid_source_reference(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("source_reference must describe the analyst source")
        return normalized


class FinanceAssumptions(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    discount_rate: float | None = Field(default=None, gt=0, le=0.75)
    terminal_growth_rate: float | None = Field(default=None, gt=-0.5, lt=0.25)
    forecast_growth_rates: list[float] | None = Field(default=None, min_length=1, max_length=10)
    base_free_cash_flow: float | None = None
    fcff_components: FcffComponents | None = None
    net_debt: float | None = None
    shares_outstanding: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def one_cash_flow_basis(self):
        if self.base_free_cash_flow is not None and self.fcff_components is not None:
            raise ValueError("Supply either base_free_cash_flow or fcff_components, not both")
        return self


class FinanceArtifactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spreadsheet: bool = True
    memo: bool = True


class FinanceAnalysisSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_symbol: str = Field(min_length=1, max_length=32)
    comparison_symbols: list[str] = Field(default_factory=list, max_length=8)
    assumptions: FinanceAssumptions = Field(default_factory=FinanceAssumptions)
    artifacts: FinanceArtifactRequest = Field(default_factory=FinanceArtifactRequest)


class CompanyAnalysisRequest(FinanceAnalysisSpec):
    goal: str | None = Field(default=None, max_length=4000)
    project_id: str | None = None
    revision_of: str | None = None
