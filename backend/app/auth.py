import hashlib
import hmac
import re
import secrets
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import SECURE_COOKIES, SESSION_TTL
from .db import database, now, timestamp
from .models import AuditEvent, Membership, Organization, Profile, SessionToken, User

router = APIRouter()
COOKIE = "mri_session"
DB = Annotated[Session, Depends(database, scope="function")]
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def audit(db, user, action, target=None):
    db.add(AuditEvent(actor_id=user.id if user else None, action=action, target_id=target))


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=64*1024**2)
    return f"{salt}:{key.hex()}"


def check_password(password, stored):
    return hmac.compare_digest(hash_password(password, stored.split(":")[0]), stored)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def by_session(db, token):
    if not token or len(token) > 128:
        return None
    session = db.get(SessionToken, token_hash(token))
    if not session or session.expires_at <= now():
        return None
    user = db.get(User, session.user_id)
    return user if user and user.active else None


def current_user(request: Request, db: DB):
    user = by_session(db, request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(401, "Войдите в систему")
    return user


Current = Annotated[User, Depends(current_user)]


def require_role(user, *roles):
    if user.role not in roles:
        raise HTTPException(403, "Действие недоступно для вашей роли")


def public(user, *, email=False):
    data = {"id": user.id, "name": user.name, "role": user.role}
    return {**data, "email": user.email, "active": user.active, "created_at": timestamp(user.created_at)} if email else data


def profile(db, user):
    row = db.get(Profile, user.id)
    affiliations = db.scalars(select(Organization.name).join(Membership).where(Membership.psychologist_id == user.id)).all()
    return {**public(user, email=True), "details": row.details if row else {}, "organizations": affiliations}


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        value = value.strip().casefold()
        if not EMAIL.fullmatch(value):
            raise ValueError("Введите корректную электронную почту")
        return value


class Register(Credentials):
    name: str = Field(min_length=1, max_length=120)
    role: Literal["client", "psychologist"]

    @field_validator("name")
    @classmethod
    def clean_name(cls, value):
        if not value.strip():
            raise ValueError("Введите имя")
        return value.strip()


class ProfileInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    surname: str | None = Field(default=None, max_length=120)
    patronymic: str | None = Field(default=None, max_length=120)
    birth_date: str = Field(default="", max_length=10)
    sex: Literal["", "female", "male", "other"] = ""
    specialization: str = Field(default="", max_length=255)
    description: str = Field(default="", max_length=2000)
    organizations: list[Annotated[str, Field(min_length=1, max_length=150)]] = Field(default_factory=list, max_length=10)

    @field_validator("birth_date")
    @classmethod
    def valid_birth_date(cls, value):
        from datetime import date
        if value:
            parsed = date.fromisoformat(value)
            if parsed > now().date():
                raise ValueError("Дата рождения должна быть в прошлом")
            return parsed.isoformat()
        return ""


def start_session(db, user, request, response):
    old_token = request.cookies.get(COOKIE)
    if old_token:
        db.execute(delete(SessionToken).where(SessionToken.token_hash == token_hash(old_token)))
    db.execute(delete(SessionToken).where(SessionToken.expires_at <= now()))
    token = secrets.token_urlsafe(32)
    db.add(SessionToken(token_hash=token_hash(token), user_id=user.id, expires_at=now() + timedelta(seconds=SESSION_TTL)))
    response.set_cookie(COOKIE, token, max_age=SESSION_TTL, httponly=True, secure=SECURE_COOKIES, samesite="strict")
    return profile(db, user)


@router.post("/auth/register", status_code=201)
def register(body: Register, request: Request, response: Response, db: DB):
    if len(body.password) < 12:
        raise HTTPException(422, "Пароль должен содержать не менее 12 символов")
    user = User(email=body.email, name=body.name, role=body.role, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Аккаунт с такой почтой уже существует") from exc
    db.add(Profile(user_id=user.id, details={}))
    audit(db, user, "account.registered")
    return start_session(db, user, request, response)


@router.post("/auth/login")
def login(body: Credentials, request: Request, response: Response, db: DB):
    user = db.scalar(select(User).where(User.email == body.email))
    valid = check_password(body.password, user.password_hash if user else "0"*32 + ":" + "0"*128)
    if not user or not valid or not user.active:
        raise HTTPException(401, "Неверная почта или пароль")
    audit(db, user, "account.login")
    return start_session(db, user, request, response)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: DB):
    token = request.cookies.get(COOKIE)
    if token:
        db.execute(delete(SessionToken).where(SessionToken.token_hash == token_hash(token)))
    response.delete_cookie(COOKIE, secure=SECURE_COOKIES, httponly=True, samesite="strict")


@router.get("/me")
def me(user: Current, db: DB):
    return profile(db, user)


@router.patch("/me")
def update_profile(body: ProfileInput, user: Current, db: DB):
    require_role(user, "client", "psychologist")
    if not body.name.strip():
        raise HTTPException(422, "Введите имя")
    user.name = body.name.strip()
    row = db.get(Profile, user.id)
    fields = {"surname", "patronymic"} | ({"birth_date", "sex"} if user.role == "client" else {"specialization", "description"})
    row.details = {**row.details, **{key: value.strip() for key, value in body.model_dump(include=fields, exclude_none=True).items()}}
    if user.role == "psychologist":
        db.execute(delete(Membership).where(Membership.psychologist_id == user.id))
        for name in sorted({name.strip() for name in body.organizations if name.strip()}):
            org = db.scalar(select(Organization).where(Organization.name == name))
            if not org:
                try:
                    with db.begin_nested():
                        org = Organization(name=name)
                        db.add(org)
                        db.flush()
                except IntegrityError:
                    org = db.scalar(select(Organization).where(Organization.name == name))
            db.add(Membership(psychologist_id=user.id, organization_id=org.id))
    db.flush()
    return profile(db, user)

