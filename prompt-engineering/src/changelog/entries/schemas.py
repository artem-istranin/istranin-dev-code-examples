from datetime import datetime

from pydantic import BaseModel, Field


class EntryCreate(BaseModel):
    version: str = Field(min_length=1, max_length=20)
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1)


class EntryUpdate(BaseModel):
    version: str | None = Field(
        default=None, min_length=1, max_length=20
    )
    title: str | None = Field(
        default=None, min_length=1, max_length=120
    )
    body: str | None = Field(default=None, min_length=1)


class Entry(BaseModel):
    id: int
    version: str
    title: str
    body: str
    published_at: datetime | None
    created_at: datetime
