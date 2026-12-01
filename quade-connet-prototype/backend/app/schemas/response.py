"""Standardized generic API response schema."""
from typing import Generic, Optional, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class APIResponse(BaseModel, Generic[T]):
    success: bool = True
    data: Optional[T] = None
    message: str = "OK"


def api_response(data: Optional[T] = None, message: str = "OK", success: bool = True) -> dict:
    return APIResponse[T](success=success, data=data, message=message).model_dump()
