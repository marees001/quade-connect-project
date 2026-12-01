from typing import List, Dict, Any, Optional
from datetime import datetime
from pydantic import BaseModel, ConfigDict

# Column Value
class ColumnValueUpdate(BaseModel):
    value: Dict[str, Any]

class ColumnValueResponse(BaseModel):
    column_id: str
    value: Dict[str, Any]

    model_config = ConfigDict(from_attributes=True)

# Item
class ItemCreate(BaseModel):
    name: str
    position: Optional[float] = 0.0

class ItemResponse(BaseModel):
    id: str
    group_id: str
    name: str
    position: float
    created_at: Optional[datetime] = None
    column_values: List[ColumnValueResponse] = []

    model_config = ConfigDict(from_attributes=True)

# Group
class GroupCreate(BaseModel):
    title: str
    color_hex: Optional[str] = "#6366f1"
    position: Optional[float] = 0.0

class GroupResponse(BaseModel):
    id: str
    board_id: str
    title: str
    color_hex: str
    position: float
    created_at: Optional[datetime] = None
    items: List[ItemResponse] = []

    model_config = ConfigDict(from_attributes=True)

# Board
class BoardCreate(BaseModel):
    name: str
    workspace_id: str

class BoardResponse(BaseModel):
    id: str
    workspace_id: str
    name: str
    created_by: str
    created_at: Optional[datetime] = None
    groups: List[GroupResponse] = []

    model_config = ConfigDict(from_attributes=True)

# Workspace
class WorkspaceCreate(BaseModel):
    name: str

class WorkspaceResponse(BaseModel):
    id: str
    name: str
    owner_id: str
    created_at: Optional[datetime] = None
    boards: List[BoardResponse] = []

    model_config = ConfigDict(from_attributes=True)

