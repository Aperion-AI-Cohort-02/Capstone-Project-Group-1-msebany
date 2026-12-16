"""Request and response bodies of the HTTP API (the contract the frontend is generated from).

Bodies forbid unknown fields, so a typo in the frontend fails loudly with 422 instead of
being ignored.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field, model_validator


class UploadedFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(max_length=2048, description="Vercel Blob URL from the client upload")
    name: str = Field(max_length=255, description="The file's original name (display only)")


class CreateCaseRequest(BaseModel):
    """Either files (1-10 uploads) or sample_case (e.g. "case_026"), not both."""

    model_config = ConfigDict(extra="forbid")

    files: list[UploadedFile] | None = None
    sample_case: str | None = Field(None, max_length=64)
    as_of: date | None = None

    @model_validator(mode="after")
    def _exactly_one_source(self) -> CreateCaseRequest:
        if (self.files is None) == (self.sample_case is None):
            raise ValueError("give either files or sample_case")
        return self


class CreateCaseResponse(BaseModel):
    case_id: str
