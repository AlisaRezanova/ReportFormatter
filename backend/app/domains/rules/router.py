from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_user
from app.models import Rule, User
from app.schemas import RuleCreate, RuleRead


router = APIRouter(prefix='/rules', tags=['rules'])


async def get_visible_rule(db: AsyncSession, rule_id: int, user: User) -> Rule:
    rule = await db.get(Rule, rule_id)
    if rule is None or rule.owner_id not in (None, user.id):
        raise HTTPException(status_code=404, detail='Rule not found')
    return rule


async def get_owned_rule(db: AsyncSession, rule_id: int, user: User) -> Rule:
    rule = await get_visible_rule(db, rule_id, user)
    if rule.owner_id != user.id:
        raise HTTPException(status_code=403, detail='Shared rules are read-only')
    return rule


@router.get('', response_model=list[RuleRead])
async def list_rules(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    query = select(Rule).where(or_(Rule.owner_id == user.id, Rule.owner_id.is_(None)))
    return (await db.scalars(query.order_by(Rule.id))).all()


@router.post('', response_model=RuleRead, status_code=201)
async def create_rule(
    data: RuleCreate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
):
    rule = Rule(owner_id=user.id, **data.model_dump())
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return rule


@router.get('/{rule_id}', response_model=RuleRead)
async def get_rule(
    rule_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
):
    return await get_visible_rule(db, rule_id, user)


@router.put('/{rule_id}', response_model=RuleRead)
async def update_rule(
    rule_id: int,
    data: RuleCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rule = await get_owned_rule(db, rule_id, user)
    for field, value in data.model_dump().items():
        setattr(rule, field, value)
    await db.commit()
    await db.refresh(rule)
    return rule


@router.delete('/{rule_id}', status_code=204)
async def delete_rule(
    rule_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
):
    rule = await get_owned_rule(db, rule_id, user)
    await db.delete(rule)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail='Rule is used by a report')
