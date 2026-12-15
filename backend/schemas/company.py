"""Company (startup) request schemas.

Creating a company uses exactly the validation of the valuation wizard's
profile step, so a company can always be valued without re-entering data.
"""

import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from schemas.valuation import VALID_BUSINESS_MODELS, VALID_STAGES, StartupProfileInput


class CompanyCreate(StartupProfileInput):
    """Same fields and rules as the wizard's profile step."""


class CompanyUpdate(BaseModel):
    """Partial update; send only the fields that change. ``name`` renames."""

    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")

    name: str | None = Field(None, min_length=1, max_length=200)
    industry: str | None = Field(None, min_length=1, max_length=100)
    country: str | None = Field(None, min_length=1, max_length=100)
    founded_year: int | None = Field(None, ge=1980, le=datetime.date.today().year)
    business_model: str | None = None
    stage: str | None = None

    @field_validator("name", "industry", "country")
    @classmethod
    def non_blank(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("stage")
    @classmethod
    def valid_stage(cls, value: str | None) -> str | None:
        if value is not None and value not in VALID_STAGES:
            raise ValueError(f"stage must be one of: {', '.join(VALID_STAGES)}")
        return value

    @field_validator("business_model")
    @classmethod
    def valid_model(cls, value: str | None) -> str | None:
        if value is not None and value not in VALID_BUSINESS_MODELS:
            raise ValueError(f"business_model must be one of: {', '.join(VALID_BUSINESS_MODELS)}")
        return value

    @model_validator(mode="after")
    def something_to_change(self) -> "CompanyUpdate":
        if not self.model_dump(exclude_none=True):
            raise ValueError("Provide at least one field to update.")
        return self
