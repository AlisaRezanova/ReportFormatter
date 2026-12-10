import asyncio

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_user
from app.domains.reports.service import delete_upload
from app.models import Folder, Issue, MCPToken, Report, Rule, RuleDraft, User
from app.schemas import TokenRead, UserCreate, UserCredentials, UserRead, UserUpdate
from app.security import create_access_token, hash_password, verify_password


router = APIRouter(prefix='/auth', tags=['auth'])


async def commit_user(db: AsyncSession):
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail='Email already registered')


@router.post('/register', response_model=UserRead, status_code=201)
async def register(data: UserCreate, db: AsyncSession = Depends(get_db)):
    password_hash = await asyncio.to_thread(hash_password, data.password.get_secret_value())
    user = User(email=data.email, password_hash=password_hash)
    db.add(user)
    await commit_user(db)
    await db.refresh(user)
    return user


@router.post('/login', response_model=TokenRead)
async def login(data: UserCredentials, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.email == data.email))
    if user is None or not await asyncio.to_thread(
        verify_password, data.password.get_secret_value(), user.password_hash
    ):
        raise HTTPException(status_code=401, detail='Invalid email or password')
    return TokenRead(access_token=create_access_token(user.id), user=user)


@router.get('/me', response_model=UserRead)
async def me(user: User = Depends(get_current_user)):
    return user


async def lock_user(db: AsyncSession, user: User) -> User:
    locked = await db.get(User, user.id, with_for_update=True, populate_existing=True)
    if locked is None:
        raise HTTPException(status_code=401, detail='User not found')
    return locked


@router.patch('/me', response_model=UserRead)
async def update_me(
    data: UserUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    user = await lock_user(db, user)
    if not await asyncio.to_thread(
        verify_password, data.current_password.get_secret_value(), user.password_hash
    ):
        raise HTTPException(status_code=403, detail='Incorrect current password')
    if data.email is not None:
        user.email = data.email
    if data.password is not None:
        user.password_hash = await asyncio.to_thread(hash_password, data.password.get_secret_value())
    await commit_user(db)
    return user


@router.delete('/me', status_code=204)
async def delete_me(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    user = await lock_user(db, user)
    try:
        reports = select(Report.id).where(Report.owner_id == user.id).with_for_update()
        report_ids = (await db.scalars(reports)).all()
        await db.execute(delete(Issue).where(Issue.report_id.in_(report_ids)))
        await db.execute(delete(Report).where(Report.id.in_(report_ids)))
        await db.execute(delete(Rule).where(Rule.owner_id == user.id))
        await db.execute(delete(RuleDraft).where(RuleDraft.owner_id == user.id))
        await db.execute(delete(Folder).where(Folder.owner_id == user.id))
        await db.execute(delete(MCPToken).where(MCPToken.owner_id == user.id))
        await db.execute(delete(User).where(User.id == user.id))
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail='Account data is still in use')
    for report_id in report_ids:
        delete_upload(report_id)
