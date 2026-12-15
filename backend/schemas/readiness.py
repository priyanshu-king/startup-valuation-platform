"""Investor Readiness Center request schemas."""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from services.readiness import MAX_NOTES

Status = Literal["not_started", "in_progress", "done", "not_applicable"]
LegacyStatus = Literal["not_started", "in_progress", "done"]


def _clean_notes(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    return value.replace("\x00", "").strip()


class ItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Optional[Status] = None
    notes: Optional[str] = Field(None, max_length=MAX_NOTES)

    _notes = field_validator("notes")(classmethod(lambda cls, v: _clean_notes(v)))

    @model_validator(mode="after")
    def something_to_change(self) -> "ItemUpdate":
        if self.status is None and self.notes is None:
            raise ValueError("Provide a status, notes, or both.")
        return self


class LegacyItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(max_length=60)
    status: LegacyStatus
    notes: str = Field("", max_length=MAX_NOTES)

    _notes = field_validator("notes")(classmethod(lambda cls, v: _clean_notes(v) or ""))


class LegacyImport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[LegacyItem] = Field(max_length=50)


class SnapshotCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field("", max_length=200)

    _note = field_validator("note")(classmethod(lambda cls, v: _clean_notes(v) or ""))
