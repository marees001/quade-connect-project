from typing import Optional, List
from datetime import datetime
from pydantic import BaseModel, ConfigDict
from app.models.channel import ChannelType
from app.schemas.user import UserResponse

class MessageCreate(BaseModel):
    content: str
    channel_id: Optional[str] = None
    item_id: Optional[str] = None

class MessageSender(BaseModel):
    id: str
    name: str
    email: str
    role: str

    model_config = ConfigDict(from_attributes=True)

class MessageResponse(BaseModel):
    id: str
    channel_id: Optional[str] = None
    item_id: Optional[str] = None
    sender_id: str
    content: str
    created_at: datetime
    sender: Optional[MessageSender] = None

    model_config = ConfigDict(from_attributes=True)

class ChannelCreate(BaseModel):
    name: str
    type: ChannelType = ChannelType.TEAM
    description: Optional[str] = None

class ChannelResponse(BaseModel):
    id: str
    workspace_id: str
    name: str
    type: ChannelType
    description: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

