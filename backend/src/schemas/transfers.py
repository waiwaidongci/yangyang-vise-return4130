from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.constants.workflow import TransferStatus


class TransferCreate(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    order_no: str = Field(min_length=1, max_length=64)
    from_vise: str = Field(min_length=1, max_length=64)
    to_vise: str = Field(min_length=1, max_length=64)
    to_family: str = Field(min_length=1, max_length=64)
    effective_date: date

    @model_validator(mode='after')
    def _vise_changes(self):
        if self.from_vise == self.to_vise:
            raise ValueError('换位单换入与换出的台钳须不同')
        return self


class TransferInfo(BaseModel):
    id: int
    dataset_id: int
    order_no: str
    from_vise: str
    to_vise: str
    to_family: str
    effective_date: str
    status: TransferStatus
    created_at: str
    posted_at: str | None


class CorrectionInfo(BaseModel):
    id: int
    dataset_id: int
    order_no: str
    epoch: int
    affected_families: list[str]
    outcomes: dict[str, Any]
    options: dict[str, Any]
    created_at: str
