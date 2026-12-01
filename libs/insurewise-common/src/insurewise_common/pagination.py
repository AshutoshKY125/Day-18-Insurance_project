"""Pagination models shared by every list endpoint.

Returning a whole table in one response gets slower and heavier as data grows, so list
endpoints return one "page" at a time plus the information a UI needs to draw a pager.
"""

import math

from pydantic import BaseModel, Field, computed_field

MAX_PAGE_SIZE = 100


class PageParams(BaseModel):
    """Validated ``?page=&page_size=`` query parameters."""

    page: int = Field(default=1, ge=1, description="1-based page number.")
    page_size: int = Field(default=20, ge=1, le=MAX_PAGE_SIZE, description="Items per page.")

    @property
    def offset(self) -> int:
        """Rows to skip in SQL ``OFFSET``."""
        return (self.page - 1) * self.page_size


class Page[T](BaseModel):
    """A page of results.

    Example: ``{"items": [...], "total": 57, "page": 2, "page_size": 20, "pages": 3}``.
    """

    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)

    @computed_field  # included in the JSON output although it is derived
    @property
    def pages(self) -> int:
        return math.ceil(self.total / self.page_size) if self.total else 0
