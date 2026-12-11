import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_user
from app.models import Issue, Report, ReportStatus, Rule, RuleDraft, User
from app.schemas import DraftRead, FolderAssignment, RuleCreate, RuleRead
from app.domains.folders.router import lock_folder_tree, owned_folder
from app.domains.reports.word_llm import DocumentModelUnavailable
from .extraction import MAX_SOURCE_BYTES, extract_method, extract_sample
from .profile import CheckOptions, ProfileReview, validate_confirmation


router = APIRouter(prefix='/rules', tags=['rules'])


def reviewed_items(data: ProfileReview, original: list[dict], *, confirm: bool):
    originals = {item['id']: item for item in original}
    submitted = {item.id: item for item in data.requirements}
    if not originals.keys() <= submitted.keys():
        raise HTTPException(422, 'Исключайте ненужные требования решением «Исключить», сохраняя их источник')
    for item in data.requirements:
        before = originals.get(item.id)
        if before is not None:
            if [ref.model_dump() for ref in item.sources] != before['sources']:
                raise HTTPException(422, 'Источник извлеченного требования нельзя подменять')
        elif not item.id.startswith('manual-') or item.sources:
            raise HTTPException(422, 'Новое ручное требование не может содержать извлеченный источник')
    if confirm:
        try:
            validate_confirmation(data.requirements)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    return [item.model_dump() for item in data.requirements]


async def invalidate_reports(db, rule_id):
    ids = select(Report.id).where(Report.rule_id == rule_id)
    await db.execute(delete(Issue).where(Issue.report_id.in_(ids), Issue.automatic.is_(True)))
    await db.execute(update(Report).where(Report.rule_id == rule_id).values(status=ReportStatus.UPLOADED, formatted_version=None, excluded_fixes=None))


@router.post('/extract', response_model=DraftRead, status_code=201)
async def extract_profile(file: UploadFile, source_kind: str = Form(...), folder_id: int | None = Form(None),
                          db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    filename = (file.filename or '').replace(chr(92), '/').rsplit('/', 1)[-1][:200]
    suffix = Path(filename).suffix.lower()
    if source_kind not in {'method', 'sample'} or suffix not in {'.docx', '.pdf'} or (source_kind == 'sample' and suffix != '.docx'):
        raise HTTPException(422, 'Методичка должна быть DOCX или PDF, образец должен быть DOCX')
    try:
        with TemporaryDirectory(prefix='profile-source-') as directory:
            path = Path(directory) / ('source' + suffix)
            written = 0
            with path.open('wb') as output:
                while chunk := await file.read(1024 * 1024):
                    written += len(chunk)
                    if written > MAX_SOURCE_BYTES:
                        raise HTTPException(413, 'Размер источника не должен превышать 32 МБ')
                    output.write(chunk)
            proposals, fragments, warnings = await asyncio.to_thread(
                extract_sample if source_kind == 'sample' else extract_method, path)
    except DocumentModelUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    draft = RuleDraft(owner_id=user.id, name=Path(filename).stem, source_name=filename,
                      source_kind=source_kind, requirements=proposals, fragments=fragments,
                      warnings=warnings, checks=CheckOptions().model_dump())
    await lock_folder_tree(db, user)
    await owned_folder(db, folder_id, user)
    draft.folder_id = folder_id
    db.add(draft)
    await db.commit()
    await db.refresh(draft)
    return draft


@router.get('/drafts', response_model=list[DraftRead])
async def list_drafts(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return (await db.scalars(select(RuleDraft).where(RuleDraft.owner_id == user.id).order_by(RuleDraft.id.desc()))).all()


async def owned_draft(db, draft_id, user, *, lock=False):
    query = select(RuleDraft).where(RuleDraft.id == draft_id, RuleDraft.owner_id == user.id)
    if lock:
        query = query.with_for_update()
    draft = await db.scalar(query)
    if draft is None:
        raise HTTPException(404, 'Черновик не найден')
    return draft


@router.get('/drafts/{draft_id}', response_model=DraftRead)
async def get_draft(draft_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return await owned_draft(db, draft_id, user)


@router.put('/drafts/{draft_id}', response_model=DraftRead)
async def save_draft(draft_id: int, data: ProfileReview, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    draft = await owned_draft(db, draft_id, user, lock=True)
    draft.requirements = reviewed_items(data, draft.requirements, confirm=False)
    draft.name, draft.checks = data.name.strip(), data.checks.model_dump()
    await db.commit()
    return draft


@router.delete('/drafts/{draft_id}', status_code=204)
async def delete_draft(draft_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await lock_folder_tree(db, user)
    await db.delete(await owned_draft(db, draft_id, user, lock=True))
    await db.commit()


@router.post('/drafts/{draft_id}/confirm', response_model=RuleRead, status_code=201)
async def confirm_draft(draft_id: int, data: ProfileReview, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await lock_folder_tree(db, user)
    draft = await owned_draft(db, draft_id, user, lock=True)
    items = reviewed_items(data, draft.requirements, confirm=True)
    rule = Rule(owner_id=user.id, name=data.name.strip(), requirements=items,
                source_name=draft.source_name, checks=data.checks.model_dump(), folder_id=draft.folder_id)
    db.add(rule)
    await db.delete(draft)
    await db.commit()
    await db.refresh(rule)
    return rule


@router.put('/{rule_id}/review', response_model=RuleRead)
async def update_profile(rule_id: int, data: ProfileReview, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    rule = await get_owned_rule(db, rule_id, user)
    if rule.requirements is None:
        raise HTTPException(422, 'Этот профиль редактируется в обычной форме')
    rule.requirements = reviewed_items(data, rule.requirements, confirm=True)
    rule.name, rule.checks = data.name.strip(), data.checks.model_dump()
    await invalidate_reports(db, rule_id)
    await db.commit()
    return rule


def visible_rules(user):
    shared = Rule.owner_id.is_(None) & or_(Rule.organization_id.is_(None), Rule.organization_id == user.organization_id)
    return select(Rule).where(~Rule.archived, or_(Rule.owner_id == user.id, shared))


async def get_visible_rule(db: AsyncSession, rule_id: int, user: User) -> Rule:
    rule = await db.scalar(visible_rules(user).where(Rule.id == rule_id))
    if rule is None:
        raise HTTPException(status_code=404, detail='Rule not found')
    return rule


async def get_owned_rule(db: AsyncSession, rule_id: int, user: User) -> Rule:
    rule = await get_visible_rule(db, rule_id, user)
    if rule.owner_id != user.id:
        raise HTTPException(status_code=403, detail='Shared rules are read-only')
    return rule


@router.get('', response_model=list[RuleRead])
async def list_rules(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    query = visible_rules(user)
    return (await db.scalars(query.order_by(Rule.id))).all()


@router.post('', response_model=RuleRead, status_code=201)
async def create_rule(
    data: RuleCreate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
):
    await lock_folder_tree(db, user)
    await owned_folder(db, data.folder_id, user)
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
    await lock_folder_tree(db, user)
    if 'folder_id' in data.model_fields_set:
        await owned_folder(db, data.folder_id, user)
    rule = await get_owned_rule(db, rule_id, user)
    if rule.requirements is not None:
        raise HTTPException(422, 'Используйте страницу проверки извлеченных требований')
    for field, value in data.model_dump(exclude={'folder_id'} if 'folder_id' not in data.model_fields_set else set()).items():
        setattr(rule, field, value)
    await invalidate_reports(db, rule_id)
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


@router.patch('/{rule_id}/folder', response_model=RuleRead)
async def move_rule(rule_id: int, data: FolderAssignment, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await lock_folder_tree(db, user)
    await owned_folder(db, data.folder_id, user)
    rule = await get_owned_rule(db, rule_id, user)
    rule.folder_id = data.folder_id
    await db.commit()
    return rule


@router.patch('/drafts/{draft_id}/folder', response_model=DraftRead)
async def move_draft(draft_id: int, data: FolderAssignment, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await lock_folder_tree(db, user)
    await owned_folder(db, data.folder_id, user)
    draft = await owned_draft(db, draft_id, user, lock=True)
    draft.folder_id = data.folder_id
    await db.commit()
    return draft
