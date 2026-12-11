from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_user, require_admin
from app.models import Organization, Rule, User
from app.schemas import Email, OrganizationRead, RuleBase

router = APIRouter(prefix='/admin', tags=['admin'])
Database = Annotated[AsyncSession, Depends(get_db)]
Admin = Annotated[User, Depends(require_admin)]


class OrganizationCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Membership(BaseModel):
    email: Email
    organization_admin: bool = False


async def manager(user: User = Depends(get_current_user)):
    if user.role != 'admin' and not user.organization_admin:
        raise HTTPException(403, 'Нет доступа к управлению организацией')
    return user


Manager = Annotated[User, Depends(manager)]


async def managed_organization(organization_id: int, db: Database, user: Manager):
    if user.role != 'admin' and user.organization_id != organization_id:
        raise HTTPException(403, 'Нет доступа к этой организации')
    organization = await db.get(Organization, organization_id, with_for_update=True)
    if not organization:
        raise HTTPException(404, 'Организация не найдена')
    # A membership change can commit while this request waits for the organization.
    if user.role != 'admin':
        allowed = await db.scalar(select(User.id).where(
            User.id == user.id, User.organization_id == organization_id, User.organization_admin))
        if not allowed:
            raise HTTPException(403, 'Права администратора организации отозваны')
    return organization


Managed = Annotated[Organization, Depends(managed_organization)]


@router.get('')
async def overview(db: Database, user: Manager):
    global_admin = user.role == 'admin'
    query = select(Organization).order_by(Organization.name)
    if not global_admin:
        query = query.where(Organization.id == user.organization_id)
    organizations = (await db.scalars(query)).all()
    return {'global_admin': global_admin, 'organizations': organizations}


@router.post('/organizations', response_model=OrganizationRead, status_code=201)
async def create_organization(data: OrganizationCreate, db: Database, user: Admin):
    organization = Organization(name=data.name)
    db.add(organization)
    try:
        await db.commit()
    except IntegrityError:
        raise HTTPException(409, 'Организация с таким названием уже есть')
    return organization


@router.get('/organizations/{organization_id}')
async def details(db: Database, user: Manager, organization: Managed):
    members = []
    if user.role == 'admin':
        query = select(User.id, User.email, User.organization_admin).where(
            User.organization_id == organization.id).order_by(User.email)
        members = (await db.execute(query)).mappings().all()
    rules = (await db.scalars(select(Rule).where(
        Rule.organization_id == organization.id, ~Rule.archived).order_by(Rule.name))).all()
    personal = (await db.execute(select(Rule.id, Rule.name).where(
        Rule.owner_id == user.id).order_by(Rule.name))).mappings().all()
    owned = {row.id for row in personal}
    return {'members': members, 'personal': personal, 'rules': [
        {'id': rule.id, 'name': rule.name,
         'source_id': rule.source_rule_id if rule.source_rule_id in owned else None}
        for rule in rules]}


@router.put('/organizations/{organization_id}/members', status_code=204)
async def assign(data: Membership, db: Database, user: Admin, organization: Managed):
    member = await db.scalar(select(User).where(User.email == data.email).with_for_update())
    if not member:
        raise HTTPException(404, 'Аккаунт с такой почтой не найден')
    if member.organization_id not in (None, organization.id):
        raise HTTPException(409, 'Пользователь уже состоит в другой организации')
    member.organization_id = organization.id
    member.organization_admin = data.organization_admin
    await db.commit()


@router.delete('/organizations/{organization_id}/members/{member_id}', status_code=204)
async def remove_member(member_id: int, db: Database, user: Admin, organization: Managed):
    member = await db.get(User, member_id, with_for_update=True)
    if not member or member.organization_id != organization.id:
        raise HTTPException(404, 'Участник не найден')
    member.organization_admin = False
    member.organization_id = None
    await db.commit()


@router.post('/organizations/{organization_id}/rules/{source_id}', status_code=201)
async def publish(source_id: int, db: Database, user: Manager, organization: Managed):
    source = await db.scalar(select(Rule).where(Rule.owner_id == user.id, Rule.id == source_id))
    if not source:
        raise HTTPException(404, 'Личное правило не найдено')
    previous = await db.scalar(select(Rule).where(
        Rule.organization_id == organization.id, Rule.source_rule_id == source_id, ~Rule.archived))
    if previous:
        previous.archived = True
        await db.flush()
    # Existing reports keep their immutable version. Never copy a personal folder.
    values = RuleBase.model_validate(source, from_attributes=True).model_dump()
    copy = Rule(**values, organization_id=organization.id, source_rule_id=source_id,
                requirements=source.requirements, checks=source.checks, source_name=source.source_name)
    db.add(copy)
    await db.commit()
    return {'id': copy.id}


@router.delete('/organizations/{organization_id}/rules/{rule_id}', status_code=204)
async def withdraw(rule_id: int, db: Database, organization: Managed):
    rule = await db.scalar(select(Rule).where(
        Rule.id == rule_id, Rule.organization_id == organization.id, ~Rule.archived))
    if not rule:
        raise HTTPException(404, 'Публикация не найдена')
    rule.archived = True
    await db.commit()
