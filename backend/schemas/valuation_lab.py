"""Valuation Lab request schemas.

Every financial input is required: a missing value is a 422 with the field
name, never a silent default. Zero is accepted only where it is a meaningful
value (e.g. cash, debt, tax, dilution). Bounds reject impossible or
nonsensical inputs before any arithmetic runs.
"""

from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from services.valuation_lab import SCORECARD_FACTORS

Money = Annotated[float, Field(ge=0, le=1e15)]
PositiveMoney = Annotated[float, Field(gt=0, le=1e15)]


class _Strict(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")


class DCFInputs(_Strict):
    base_revenue: PositiveMoney = Field(description="Current annual revenue (last twelve months), INR")
    projection_years: int = Field(ge=3, le=10)
    growth_start_pct: float = Field(ge=-50, le=500, description="Year-1 revenue growth %")
    growth_end_pct: float = Field(ge=-50, le=200, description="Final-year revenue growth %")
    margin_start_pct: float = Field(ge=-200, le=80, description="Year-1 operating (EBIT) margin %")
    margin_end_pct: float = Field(ge=-100, le=80, description="Final-year operating margin %")
    tax_rate_pct: float = Field(ge=0, le=60)
    reinvestment_pct: float = Field(ge=0, le=100, description="Net capex + working capital, % of revenue")
    discount_rate_pct: float = Field(ge=1, le=100)
    terminal_growth_pct: float = Field(ge=-5, le=10)
    cash: Money
    debt: Money

    @model_validator(mode="after")
    def discount_above_growth(self) -> "DCFInputs":
        if self.discount_rate_pct <= self.terminal_growth_pct:
            raise ValueError("discount_rate_pct must be greater than terminal_growth_pct")
        return self


class VCInputs(_Strict):
    exit_revenue: PositiveMoney = Field(description="Projected annual revenue in the exit year, INR")
    exit_multiple: float = Field(gt=0, le=100, description="Exit value ÷ revenue")
    years_to_exit: int = Field(ge=1, le=15)
    target_return_type: Literal["multiple", "irr"]
    target_multiple: Optional[float] = Field(None, gt=1, le=200)
    target_irr_pct: Optional[float] = Field(None, gt=0, le=300)
    investment: PositiveMoney
    future_dilution_pct: float = Field(ge=0, le=90)

    @model_validator(mode="after")
    def return_target_present(self) -> "VCInputs":
        if self.target_return_type == "multiple" and self.target_multiple is None:
            raise ValueError("target_multiple is required when target_return_type is 'multiple'")
        if self.target_return_type == "irr" and self.target_irr_pct is None:
            raise ValueError("target_irr_pct is required when target_return_type is 'irr'")
        return self


FACTOR_KEYS = [f["key"] for f in SCORECARD_FACTORS]
FACTOR_LABELS = {f["key"]: f["label"] for f in SCORECARD_FACTORS}


class ScorecardFactor(_Strict):
    key: Literal["team", "market", "product", "competition", "traction", "funding_need", "other"]
    weight_pct: float = Field(ge=0, le=100)
    rating_pct: float = Field(ge=0, le=300, description="100 = on par with comparable startups")
    label: Optional[str] = None  # ignored on input; the server sets the canonical label

    @model_validator(mode="after")
    def canonical_label(self) -> "ScorecardFactor":
        self.label = FACTOR_LABELS[self.key]
        return self


class ScorecardInputs(_Strict):
    benchmark_pre_money: PositiveMoney = Field(description="Typical pre-money of comparable startups — your figure")
    benchmark_source: str = Field("", max_length=300)
    factors: list[ScorecardFactor] = Field(min_length=len(FACTOR_KEYS), max_length=len(FACTOR_KEYS))

    @field_validator("benchmark_source")
    @classmethod
    def strip(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def complete_weights(self) -> "ScorecardInputs":
        keys = [f.key for f in self.factors]
        if sorted(keys) != sorted(FACTOR_KEYS):
            raise ValueError("factors must contain each scorecard factor exactly once")
        total = sum(f.weight_pct for f in self.factors)
        if abs(total - 100) > 0.01:
            raise ValueError(f"factor weights must add up to 100% (they add up to {total:g}%)")
        return self


class SensitivitySettings(_Strict):
    growth_delta_pct: float = Field(10, gt=0, le=50)
    margin_delta_pct: float = Field(5, gt=0, le=50)
    discount_delta_pct: float = Field(2, gt=0, le=20)
    multiple_delta_pct: float = Field(20, gt=0, le=75)
    rating_delta_pct: float = Field(25, gt=0, le=100)


class _LabRequest(_Strict):
    sensitivity: SensitivitySettings = Field(default_factory=SensitivitySettings)


class DCFRequest(_LabRequest):
    method: Literal["dcf"]
    inputs: DCFInputs


class VCRequest(_LabRequest):
    method: Literal["vc"]
    inputs: VCInputs


class ScorecardRequest(_LabRequest):
    method: Literal["scorecard"]
    inputs: ScorecardInputs


LabRequest = Annotated[Union[DCFRequest, VCRequest, ScorecardRequest], Field(discriminator="method")]


class SaveLabRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field("", max_length=120)
    analysis: LabRequest

    @field_validator("label")
    @classmethod
    def strip_label(cls, value: str) -> str:
        return " ".join(value.split())
