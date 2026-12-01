from typing import List, Dict
import json
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db, SessionLocal
from app.core.security import decode_access_token
from app.models.user import User
from app.models.channel import Channel, ChannelType
from app.models.message import Message
from app.models.workspace import Workspace
from app.models.item import Item
from app.schemas.chat import ChannelCreate, ChannelResponse, MessageCreate, MessageResponse
from app.api.v1.endpoints.auth import get_current_user

router = APIRouter()

# ------------------------------------------------------------------------------
# WEBSOCKET CONNECTION MANAGER
# ------------------------------------------------------------------------------
class ConnectionManager:
    def __init__(self):
        # Maps room_id (channel_id or item_id) to list of active WebSockets
        self.active_rooms: Dict[str, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, room_id: str):
        await websocket.accept()
        if room_id not in self.active_rooms:
            self.active_rooms[room_id] = []
        self.active_rooms[room_id].append(websocket)

    def disconnect(self, websocket: WebSocket, room_id: str):
        if room_id in self.active_rooms and websocket in self.active_rooms[room_id]:
            self.active_rooms[room_id].remove(websocket)
            if not self.active_rooms[room_id]:
                del self.active_rooms[room_id]

    async def broadcast(self, room_id: str, data: dict):
        if room_id in self.active_rooms:
            message_text = json.dumps(data)
            for connection in self.active_rooms[room_id]:
                try:
                    await connection.send_text(message_text)
                except Exception as e:
                    print(f"[WS ERROR] Broadcast failed: {e}")

manager = ConnectionManager()

# ------------------------------------------------------------------------------
# WEBSOCKET ENDPOINT
# ------------------------------------------------------------------------------
@router.websocket("/ws/{room_id}")
async def websocket_chat_endpoint(websocket: WebSocket, room_id: str):
    await manager.connect(websocket, room_id)
    db = SessionLocal()
    try:
        while True:
            raw_data = await websocket.receive_text()
            payload = json.loads(raw_data)
            token = payload.get("token")
            content = payload.get("content", "").strip()

            if not content:
                continue

            # Validate user identity from token
            user = None
            if token:
                token_data = decode_access_token(token)
                if token_data and "sub" in token_data:
                    user = db.query(User).filter(User.id == token_data["sub"]).first()

            if not user:
                user = db.query(User).first()

            sender_name = user.name if user else "Team Member"
            sender_id = user.id if user else "system"
            sender_role = user.role.value if user else "USER"

            # Determine whether room_id is channel_id or item_id
            is_item = db.query(Item).filter(Item.id == room_id).first() is not None
            
            new_msg = Message(
                content=content,
                sender_id=sender_id,
                channel_id=None if is_item else room_id,
                item_id=room_id if is_item else None
            )
            db.add(new_msg)
            db.commit()
            db.refresh(new_msg)

            broadcast_payload = {
                "id": new_msg.id,
                "room_id": room_id,
                "content": content,
                "created_at": new_msg.created_at.isoformat(),
                "sender": {
                    "id": sender_id,
                    "name": sender_name,
                    "role": sender_role
                }
            }
            await manager.broadcast(room_id, broadcast_payload)

    except WebSocketDisconnect:
        manager.disconnect(websocket, room_id)
    except Exception as e:
        print(f"[WS DISCONNECT ERROR]: {e}")
        manager.disconnect(websocket, room_id)
    finally:
        db.close()

# ------------------------------------------------------------------------------
# REST ENDPOINTS: WORKSPACE CHANNELS
# ------------------------------------------------------------------------------
@router.get("/workspaces/{workspace_id}/channels", response_model=List[ChannelResponse])
def get_workspace_channels(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    channels = db.query(Channel).filter(Channel.workspace_id == workspace_id).all()
    # Seed default channels matching Figma Frame 6 if empty
    if not channels:
        ch1 = Channel(
            workspace_id=workspace_id,
            name="design-discussion",
            type=ChannelType.TEAM,
            description="General architecture and design reviews"
        )
        ch2 = Channel(
            workspace_id=workspace_id,
            name="client-deliverables",
            type=ChannelType.CLIENT,
            description="External client reviews & feedback"
        )
        db.add_all([ch1, ch2])
        db.commit()
        db.refresh(ch1)
        db.refresh(ch2)
        channels = [ch1, ch2]
    return channels

@router.post("/workspaces/{workspace_id}/channels", response_model=ChannelResponse)
def create_workspace_channel(
    workspace_id: str,
    req: ChannelCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    channel = Channel(
        workspace_id=workspace_id,
        name=req.name.strip().lower().replace(" ", "-"),
        type=req.type,
        description=req.description
    )
    db.add(channel)
    db.commit()
    db.refresh(channel)
    return channel

# ------------------------------------------------------------------------------
# REST ENDPOINTS: CHANNEL MESSAGES
# ------------------------------------------------------------------------------
@router.get("/channels/{channel_id}/messages", response_model=List[MessageResponse])
def get_channel_messages(
    channel_id: str,
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    messages = (
        db.query(Message)
        .options(joinedload(Message.sender))
        .filter(Message.channel_id == channel_id)
        .order_by(Message.created_at.asc())
        .limit(limit)
        .all()
    )
    return messages

@router.post("/channels/{channel_id}/messages", response_model=MessageResponse)
def post_channel_message(
    channel_id: str,
    req: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    msg = Message(
        channel_id=channel_id,
        sender_id=current_user.id,
        content=req.content.strip()
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg

# ------------------------------------------------------------------------------
# REST ENDPOINTS: ITEM UPDATES / THREAD (Monday.com Item Discussion)
# ------------------------------------------------------------------------------
@router.get("/items/{item_id}/updates", response_model=List[MessageResponse])
def get_item_updates(
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return (
        db.query(Message)
        .options(joinedload(Message.sender))
        .filter(Message.item_id == item_id)
        .order_by(Message.created_at.asc())
        .all()
    )

@router.post("/items/{item_id}/updates", response_model=MessageResponse)
def post_item_update(
    item_id: str,
    req: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    msg = Message(
        item_id=item_id,
        sender_id=current_user.id,
        content=req.content.strip()
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg

