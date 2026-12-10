from fastapi import APIRouter, Depends

from app.deps import require_admin
from app.models import User

router = APIRouter(prefix='/admin', tags=['admin'])

SECTIONS = [
    {'id': 'users', 'title': 'Пользователи и роли', 'description': 'Здесь можно будет управлять пользователями и их доступом.'},
    {'id': 'profiles', 'title': 'Общие профили', 'description': 'Здесь можно будет проверять и публиковать общие профили требований.'},
    {'id': 'reports', 'title': 'Проверки документов', 'description': 'Здесь можно будет разбирать сбои обработки и следить за проверками.'},
    {'id': 'services', 'title': 'Состояние сервисов', 'description': 'Здесь можно будет видеть доступность обработки документов и модели.'},
]


@router.get('')
async def admin_overview(user: User = Depends(require_admin)):
    return {'sections': [{**item, 'status': 'planned'} for item in SECTIONS]}
