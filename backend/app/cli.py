import argparse
import getpass
import logging

from sqlalchemy import select

from .auth import EMAIL, audit, hash_password
from .db import transaction
from .models import Profile, User


def create_admin(email, name):
    email = email.strip().casefold()
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise SystemExit("Укажите корректный адрес электронной почты")
    password = getpass.getpass("Пароль администратора: ")
    if len(password) < 12 or len(password) > 128 or password != getpass.getpass("Повторите пароль: "):
        raise SystemExit("Пароли должны совпадать и содержать от 12 до 128 символов")
    with transaction() as db:
        if db.scalar(select(User).where(User.email == email)):
            raise SystemExit("Пользователь уже существует")
        user = User(email=email, name=name.strip()[:120] or "Администратор", role="admin", password_hash=hash_password(password))
        db.add(user)
        db.flush()
        db.add(Profile(user_id=user.id, details={}))
        audit(db, user, "account.admin_created")
    print("Администратор создан")


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    admin = commands.add_parser("create-admin")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", default="Администратор")
    commands.add_parser("worker")
    args = parser.parse_args()
    if args.action == "create-admin":
        create_admin(args.email, args.name)
    elif args.action == "worker":
        from .worker import local_worker
        local_worker()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()

