"""Pydantic models: validate incoming JSON and define the response shape."""
from datetime import date, datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, Field, HttpUrl, StringConstraints, field_validator

# Reusable string type: trims whitespace, then enforces 1-100 characters.
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
OptionalText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]


class Status(str, Enum):
    wishlist = "wishlist"
    applied = "applied"
    interview = "interview"
    offer = "offer"
    rejected = "rejected"
    withdrawn = "withdrawn"


class ApplicationCreate(BaseModel):
    """Body of POST /api/applications."""

    company: ShortText
    role: ShortText
    status: Status = Status.wishlist
    deadline: date | None = None  # parsed from "YYYY-MM-DD"; invalid dates -> 422
    location: OptionalText | None = None
    job_url: HttpUrl | None = None  # must be a valid http/https URL
    notes: str | None = Field(default=None, max_length=2000)


class ApplicationUpdate(BaseModel):
    """Body of PATCH /api/applications/{id}. Every field is optional."""

    company: ShortText | None = None
    role: ShortText | None = None
    status: Status | None = None
    deadline: date | None = None
    location: OptionalText | None = None
    job_url: HttpUrl | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("company", "role", "status", mode="before")
    @classmethod
    def required_fields_cannot_be_null(cls, value):
        # These columns are NOT NULL. Omitting them is fine; sending null is not.
        # (Validators only run for fields the client actually sent.)
        if value is None:
            raise ValueError("this field cannot be null")
        return value


class ApplicationOut(BaseModel):
    """Shape of every application returned by the API."""

    id: int
    company: str
    role: str
    status: Status
    deadline: date | None
    location: str | None
    job_url: str | None
    notes: str | None
    days_until_deadline: int | None  # negative = overdue, null = no deadline
    created_at: datetime
    updated_at: datetime
