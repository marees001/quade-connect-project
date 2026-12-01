from sqlalchemy import Column, String, ForeignKey, JSON
from sqlalchemy.orm import relationship
from app.core.database import Base

class ColumnValue(Base):
    __tablename__ = "column_values"

    item_id = Column(String(36), ForeignKey("items.id"), primary_key=True, nullable=False)
    column_id = Column(String(100), primary_key=True, nullable=False)
    value = Column(JSON, nullable=False, default=dict)

    item = relationship("Item", back_populates="column_values")

