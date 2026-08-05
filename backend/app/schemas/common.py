"""Shared schema helpers: pagination envelope and error envelope."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings


class PaginationParams(BaseModel):
    """Query parameters for list endpoints.

    The bounds come from settings rather than literals so the configured page
    size is actually the one enforced: the defaults used to be hardcoded here
    while ``default_page_size`` / ``max_page_size`` sat in config unread, which
    meant tuning them changed nothing at all.
    """

    page: int = Field(default=1, ge=1, description="1-based page number")
    page_size: int = Field(
        default=settings.default_page_size,
        ge=1,
        le=settings.max_page_size,
        description="Items per page",
    )

    @property
    def limit(self) -> int:
        return self.page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


class PageMeta(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int
    has_next: bool

    @classmethod
    def build(cls, *, page: int, page_size: int, total: int) -> "PageMeta":
        total_pages = (total + page_size - 1) // page_size if page_size else 0
        return cls(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
            has_next=page < total_pages,
        )


class Page[T](BaseModel):
    """Envelope for paginated collections.

    Returning `{items, meta}` instead of a bare array leaves room to add
    metadata later without a breaking change for clients.
    """

    items: list[T]
    meta: PageMeta


class ErrorDetail(BaseModel):
    code: str = Field(description="Stable machine-readable error code")
    message: str = Field(description="Human-readable explanation")
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    """Every non-2xx response uses this shape, so clients parse one format."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "error": {
                    "code": "REFERRAL_CODE_NOT_FOUND",
                    "message": "This invite link is invalid or has expired.",
                    "details": {"code": "ABC123"},
                }
            }
        }
    )

    error: ErrorDetail
