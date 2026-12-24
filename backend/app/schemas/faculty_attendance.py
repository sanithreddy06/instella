from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AttendanceItem(BaseModel):
    student_id: int = Field(gt=0)
    status: Literal["PRESENT", "ABSENT"]


class AttendanceSubmission(BaseModel):
    class_date: date
    slot: str = Field(min_length=1, max_length=32)
    version: int = Field(default=0, ge=0)
    reason: str = Field(default="", max_length=500)
    marks: list[AttendanceItem] = Field(min_length=1, max_length=2000)

    @field_validator("slot")
    @classmethod
    def normalize_slot(cls, value):
        value = value.strip().upper()
        if not value or not all(character.isalnum() or character in " -_" for character in value):
            raise ValueError("Use a session label containing letters, numbers, spaces, hyphens or underscores.")
        return value
