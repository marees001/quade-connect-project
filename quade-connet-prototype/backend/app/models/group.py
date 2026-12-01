import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Float, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.core.database import Base

class Group(Base):
    __tablename__ = "groups"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    board_id = Column(String(36), ForeignKey("boards.id"), nullable=False)
    title = Column(String(255), nullable=False)
    color_hex = Column(String(7), nullable=False, default="#6366f1")
    position = Column(Float, nullable=False, default=0.0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    board = relationship("Board", back_populates="groups")
    items = relationship("Item", back_populates="group", cascade="all, delete-orphan", order_by="Item.position")

