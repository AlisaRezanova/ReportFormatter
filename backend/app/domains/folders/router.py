from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_user
from app.models import Folder, Report, Rule, RuleDraft, User
from app.schemas import FolderCreate, FolderRead, FolderUpdate

router = APIRouter(prefix='/folders', tags=['folders'])


async def lock_folder_tree(db, user):
    # Serialize topology changes and assignments for one owner to prevent cycles
    # and deletion/assignment races without locking other users' trees.
    if await db.get(User, user.id, with_for_update=True, populate_existing=True) is None:
        raise HTTPException(401, 'User not found')


async def owned_folder(db, folder_id, user):
    if folder_id is None:
        return None
    folder = await db.get(Folder, folder_id)
    if folder is None or folder.owner_id != user.id:
        raise HTTPException(404, 'Папка не найдена')
    return folder


async def validate_sibling(db, user, name, parent_id, excluding=None):
    siblings = (await db.scalars(select(Folder).where(Folder.owner_id == user.id, Folder.parent_id == parent_id))).all()
    if any(item.id != excluding and item.name.casefold() == name.casefold() for item in siblings):
        raise HTTPException(409, 'Папка с таким названием уже есть в этом разделе')


@router.get('', response_model=list[FolderRead])
async def list_folders(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return (await db.scalars(select(Folder).where(Folder.owner_id == user.id).order_by(Folder.name, Folder.id))).all()


@router.post('', response_model=FolderRead, status_code=201)
async def create_folder(data: FolderCreate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await lock_folder_tree(db, user)
    await owned_folder(db, data.parent_id, user)
    await validate_sibling(db, user, data.name, data.parent_id)
    folder = Folder(owner_id=user.id, name=data.name, parent_id=data.parent_id)
    db.add(folder)
    await db.commit()
    await db.refresh(folder)
    return folder


@router.patch('/{folder_id}', response_model=FolderRead)
async def update_folder(folder_id: int, data: FolderUpdate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await lock_folder_tree(db, user)
    folder = await owned_folder(db, folder_id, user)
    parent_id = data.parent_id if 'parent_id' in data.model_fields_set else folder.parent_id
    cursor = await owned_folder(db, parent_id, user)
    while cursor is not None:
        if cursor.id == folder.id:
            raise HTTPException(422, 'Нельзя переместить папку в себя или в свою подпапку')
        cursor = await owned_folder(db, cursor.parent_id, user)
    name = data.name if data.name is not None else folder.name
    await validate_sibling(db, user, name, parent_id, folder.id)
    folder.name, folder.parent_id = name, parent_id
    await db.commit()
    return folder


@router.delete('/{folder_id}', status_code=204)
async def delete_folder(folder_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await lock_folder_tree(db, user)
    folder = await owned_folder(db, folder_id, user)
    # Keep every report, rule, draft and subfolder. Only the selected container goes.
    children = (await db.scalars(select(Folder).where(Folder.parent_id == folder.id))).all()
    siblings = (await db.scalars(select(Folder).where(Folder.owner_id == user.id, Folder.parent_id == folder.parent_id))).all()
    reserved = {item.name.casefold() for item in siblings}
    for child in children:
        if child.name.casefold() in reserved:
            raise HTTPException(409, 'В родительской папке уже есть одноименная подпапка. Переименуйте ее перед удалением')
        child.parent_id = folder.parent_id
    for model in (Report, Rule, RuleDraft):
        await db.execute(update(model).where(model.owner_id == user.id, model.folder_id == folder.id).values(folder_id=folder.parent_id))
    await db.flush()
    await db.delete(folder)
    await db.commit()
