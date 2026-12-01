from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.user import User, UserRole
from app.models.workspace import Workspace
from app.models.board import Board
from app.models.group import Group
from app.models.item import Item
from app.models.column_value import ColumnValue
from app.schemas.board import (
    WorkspaceCreate, WorkspaceResponse,
    BoardCreate, BoardResponse,
    GroupCreate, GroupResponse,
    ItemCreate, ItemResponse,
    ColumnValueUpdate, ColumnValueResponse
)
from app.api.v1.endpoints.auth import get_current_user

router = APIRouter()

# ------------------------------------------------------------------------------
# WORKSPACES
# ------------------------------------------------------------------------------
@router.post("/workspaces", response_model=WorkspaceResponse)
def create_workspace(
    req: WorkspaceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    workspace = Workspace(name=req.name, owner_id=current_user.id)
    db.add(workspace)
    db.commit()
    db.refresh(workspace)
    return workspace

@router.get("/workspaces", response_model=List[WorkspaceResponse])
def get_workspaces(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if current_user.role == UserRole.ADMIN:
        return db.query(Workspace).all()
    return db.query(Workspace).filter(Workspace.owner_id == current_user.id).all()

@router.get("/workspaces/{workspace_id}/boards", response_model=List[BoardResponse])
def get_workspace_boards(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return db.query(Board).filter(Board.workspace_id == workspace_id).all()

# ------------------------------------------------------------------------------
# BOARDS
# ------------------------------------------------------------------------------
@router.post("/boards", response_model=BoardResponse)
def create_board(
    req: BoardCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    workspace = db.query(Workspace).filter(Workspace.id == req.workspace_id).first()
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")

    board = Board(
        name=req.name,
        workspace_id=req.workspace_id,
        created_by=current_user.id
    )
    db.add(board)
    db.commit()
    db.refresh(board)

    # Seed default groups and items for monday.com experience
    group1 = Group(board_id=board.id, title="This Month", color_hex="#579bfc", position=1.0)
    group2 = Group(board_id=board.id, title="Next Month", color_hex="#00c875", position=2.0)
    db.add_all([group1, group2])
    db.commit()
    db.refresh(group1)
    db.refresh(group2)

    # Seed default item with 'status' and 'text' columns
    item1 = Item(group_id=group1.id, name="Design System Tokens & Foundations", position=1.0)
    db.add(item1)
    db.commit()
    db.refresh(item1)

    # Seed default column values: status = 'Working on it'
    cv1 = ColumnValue(item_id=item1.id, column_id="status", value={"status": "working", "label": "Working on it"})
    db.add(cv1)
    db.commit()

    db.refresh(board)
    return board

@router.get("/boards/{board_id}", response_model=BoardResponse)
def get_board_details(
    board_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    board = db.query(Board).filter(Board.id == board_id).first()
    if not board:
        raise HTTPException(status_code=404, detail="Board not found")
    return board

# ------------------------------------------------------------------------------
# GROUPS
# ------------------------------------------------------------------------------
@router.post("/boards/{board_id}/groups", response_model=GroupResponse)
def create_group(
    board_id: str,
    req: GroupCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    board = db.query(Board).filter(Board.id == board_id).first()
    if not board:
        raise HTTPException(status_code=404, detail="Board not found")

    group = Group(
        board_id=board_id,
        title=req.title,
        color_hex=req.color_hex or "#6366f1",
        position=req.position or 0.0
    )
    db.add(group)
    db.commit()
    db.refresh(group)
    return group

@router.get("/boards/{board_id}/groups", response_model=List[GroupResponse])
def get_board_groups(
    board_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return db.query(Group).filter(Group.board_id == board_id).order_by(Group.position.asc()).all()

# ------------------------------------------------------------------------------
# ITEMS
# ------------------------------------------------------------------------------
@router.post("/groups/{group_id}/items", response_model=ItemResponse)
def create_item(
    group_id: str,
    req: ItemCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    group = db.query(Group).filter(Group.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    item = Item(
        group_id=group_id,
        name=req.name,
        position=req.position or 0.0
    )
    db.add(item)
    db.commit()
    db.refresh(item)

    # Initialize default status column as 'Not Started'
    default_status = ColumnValue(
        item_id=item.id,
        column_id="status",
        value={"status": "not_started", "label": "Not Started"}
    )
    db.add(default_status)
    db.commit()
    db.refresh(item)
    return item

@router.get("/groups/{group_id}/items", response_model=List[ItemResponse])
def get_group_items(
    group_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return db.query(Item).filter(Item.group_id == group_id).order_by(Item.position.asc()).all()

# ------------------------------------------------------------------------------
# HYBRID EAV CELL VALUES
# ------------------------------------------------------------------------------
@router.patch("/items/{item_id}/cells/{column_id}", response_model=ColumnValueResponse)
def update_item_cell_value(
    item_id: str,
    column_id: str,
    req: ColumnValueUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Updates or inserts a dynamic typed JSONB cell value for an item.
    Composite Primary Key: (item_id, column_id)
    """
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")

    # If updating the item's core name via 'text' or 'name' column
    if column_id in ["text", "name"] and "text" in req.value:
        item.name = req.value["text"]
        db.add(item)

    # Upsert into column_values
    cell = db.query(ColumnValue).filter(
        ColumnValue.item_id == item_id,
        ColumnValue.column_id == column_id
    ).first()

    if cell:
        cell.value = req.value
    else:
        cell = ColumnValue(item_id=item_id, column_id=column_id, value=req.value)
        db.add(cell)

    db.commit()
    db.refresh(cell)
    return cell

