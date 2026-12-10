"""Explicit role assignment from the server console, never from registration."""

import argparse
import asyncio

from sqlalchemy import select

from app.db import SessionLocal, engine
from app.models import User


async def assign_role(email, role):
    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == email).with_for_update())
        if user is None:
            raise ValueError('Пользователь не найден. Сначала зарегистрируйте аккаунт')
        user.role = role
        await db.commit()


async def main():
    parser = argparse.ArgumentParser(description='Назначить роль существующему пользователю')
    parser.add_argument('email')
    parser.add_argument('--role', choices=['user', 'admin'], default='admin')
    args = parser.parse_args()
    try:
        await assign_role(args.email, args.role)
        print('Роль обновлена')
    except ValueError as exc:
        parser.exit(1, str(exc) + '\n')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
