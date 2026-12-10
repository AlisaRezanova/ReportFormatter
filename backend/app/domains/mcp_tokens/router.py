import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_user
from app.models import MCPToken, User
from app.schemas import MCPTokenCreate, MCPTokenCreated, MCPTokenRead

router = APIRouter(prefix='/mcp-tokens', tags=['mcp tokens'])


async def token_owner(db, token):
    if not token.startswith('rf_mcp_') or len(token) != 50:
        raise HTTPException(401, 'Недействительный MCP-токен')
    digest = hashlib.sha256(token.encode()).hexdigest()
    record = await db.scalar(select(MCPToken).where(MCPToken.token_hash == digest, MCPToken.expires_at > datetime.now(timezone.utc).replace(tzinfo=None)))
    user = await db.get(User, record.owner_id) if record is not None else None
    if user is None:
        raise HTTPException(401, 'MCP-токен истек или отозван')
    return user


@router.get('', response_model=list[MCPTokenRead])
async def list_tokens(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return (await db.scalars(select(MCPToken).where(MCPToken.owner_id == user.id).order_by(MCPToken.id.desc()))).all()


@router.post('', response_model=MCPTokenCreated, status_code=201)
async def create_token(data: MCPTokenCreate, response: Response, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    raw = 'rf_mcp_' + secrets.token_urlsafe(32)
    token = MCPToken(owner_id=user.id, name=data.name, token_hash=hashlib.sha256(raw.encode()).hexdigest(),
                     prefix=raw[:15], expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=90))
    db.add(token)
    await db.commit()
    await db.refresh(token)
    response.headers['Cache-Control'] = 'no-store'
    return MCPTokenCreated(**MCPTokenRead.model_validate(token).model_dump(), token=raw)


@router.delete('/{token_id}', status_code=204)
async def revoke_token(token_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    record = await db.get(MCPToken, token_id)
    if record is None or record.owner_id != user.id:
        raise HTTPException(404, 'MCP-токен не найден')
    await db.delete(record)
    await db.commit()
