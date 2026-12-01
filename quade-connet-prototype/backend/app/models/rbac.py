import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, String, Text
from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Role(Base):
    """Master Spec Section 11 RBAC Role definition."""

    __tablename__ = "roles"

    id = Column(String(36), primary_key=True, default=_uuid)
    name = Column(String(64), unique=True, nullable=False, index=True)
    description = Column(Text, nullable=True)
    is_system = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


class Permission(Base):
    """Master Spec Section 11 fine-grained permission catalog entry."""

    __tablename__ = "permissions"

    id = Column(String(36), primary_key=True, default=_uuid)
    code = Column(String(120), unique=True, nullable=False, index=True)
    description = Column(Text, nullable=True)


class RolePermission(Base):
    """Many-to-many join between roles and permissions."""

    __tablename__ = "role_permissions"

    role_id = Column(String(36), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True, nullable=False)
    permission_id = Column(
        String(36), ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True, nullable=False
    )


class UserRoleAssignment(Base):
    """Explicit multi-role binding per user (Master Spec Section 11: user_roles)."""

    __tablename__ = "user_roles"

    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, nullable=False)
    role_id = Column(String(36), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True, nullable=False)
    assigned_at = Column(DateTime, default=_now, nullable=False)
