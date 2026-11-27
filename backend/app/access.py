from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from .auth import Current, DB, audit, public, require_role
from .db import now, timestamp
from .models import AccessGrant, AuditEvent, Profile, Transfer, TransferItem, User

router = APIRouter()
Permission = Literal["profile", "mri", "tests", "reports", "chat"]
Material = Literal["study", "processing_result", "test_result", "report"]
MATERIAL_SCOPES = {"study": "mri", "processing_result": "mri", "test_result": "tests", "report": "reports"}


def missing():
    return HTTPException(404, "Запись недоступна")


def active_grant(db, grant_id, user, scope=None, *, write=False):
    query = select(AccessGrant).where(AccessGrant.id == grant_id)
    grant = db.scalar(query.with_for_update() if write else query)
    if not grant or user.id not in (grant.client_id, grant.psychologist_id):
        raise missing()
    if grant.revoked_at or (scope and scope not in grant.permissions):
        raise missing()
    return grant


def client_grant(db, client_id, psychologist, scope):
    if psychologist.role != "psychologist":
        return None
    grant = db.scalar(select(AccessGrant).where(
        AccessGrant.client_id == client_id, AccessGrant.psychologist_id == psychologist.id,
        AccessGrant.revoked_at.is_(None),
    ))
    return grant if grant and scope in grant.permissions else None


def transferred(db, grant, kind, resource_id):
    column = getattr(TransferItem, f"{kind}_id")
    return db.scalar(select(TransferItem.id).join(Transfer).where(
        Transfer.target_grant_id == grant.id, column == resource_id,
    ).limit(1)) is not None


def serialize_grant(db, grant, user):
    other = db.get(User, grant.psychologist_id if user.id == grant.client_id else grant.client_id)
    # The consent record identifies the parties. Extra profile fields require consent.
    return {"id": grant.id, "person": public(other), "client_id": grant.client_id,
            "permissions": grant.permissions, "created_at": timestamp(grant.created_at),
            "revoked_at": timestamp(grant.revoked_at)}


class Permissions(BaseModel):
    permissions: set[Permission] = Field(min_length=1, max_length=5)


class GrantInput(Permissions):
    psychologist_id: str = Field(min_length=36, max_length=36)


class TransferSelection(BaseModel):
    kind: Material
    id: str = Field(min_length=36, max_length=36)


class TransferInput(BaseModel):
    items: list[TransferSelection] = Field(min_length=1, max_length=100)


@router.get("/psychologists")
def psychologists(user: Current, db: DB, q: str = ""):
    require_role(user, "client")
    if len(q.strip()) < 2:
        return []
    pattern = "%" + q.strip()[:120] + "%"
    rows = db.execute(select(User, Profile).outerjoin(Profile).where(
        User.role == "psychologist", User.active.is_(True),
        or_(User.name.ilike(pattern), User.email == q.strip().casefold()),
    ).order_by(User.name, User.id).limit(30))
    return [{**public(person), "specialization": profile.details.get("specialization", "") if profile else ""} for person, profile in rows]


@router.get("/grants")
def grants(user: Current, db: DB):
    require_role(user, "client", "psychologist")
    column = AccessGrant.client_id if user.role == "client" else AccessGrant.psychologist_id
    rows = db.scalars(select(AccessGrant).where(column == user.id).order_by(AccessGrant.created_at.desc()))
    return [serialize_grant(db, grant, user) for grant in rows if user.role == "client" or not grant.revoked_at]


@router.post("/grants", status_code=201)
def create_grant(body: GrantInput, user: Current, db: DB):
    require_role(user, "client")
    person = db.get(User, body.psychologist_id)
    if not person or not person.active or person.role != "psychologist":
        raise missing()
    grant = AccessGrant(client_id=user.id, psychologist_id=person.id, permissions=sorted(body.permissions))
    db.add(grant)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Для этого психолога уже есть активное разрешение") from exc
    audit(db, user, "grant.created", grant.id)
    return serialize_grant(db, grant, user)


@router.patch("/grants/{grant_id}")
def update_grant(grant_id: str, body: Permissions, user: Current, db: DB):
    require_role(user, "client")
    grant = active_grant(db, grant_id, user, write=True)
    grant.permissions = sorted(body.permissions)
    audit(db, user, "grant.updated", grant.id)
    return serialize_grant(db, grant, user)


@router.delete("/grants/{grant_id}", status_code=204)
def revoke_grant(grant_id: str, user: Current, db: DB):
    grant = active_grant(db, grant_id, user, write=True)
    grant.revoked_at = now()
    audit(db, user, "grant.ended", grant.id)


@router.get("/grants/{grant_id}/client")
def client_profile(grant_id: str, user: Current, db: DB):
    require_role(user, "psychologist")
    grant = active_grant(db, grant_id, user, "profile")
    person = db.get(User, grant.client_id)
    profile = db.get(Profile, person.id)
    return {**public(person), "details": profile.details if profile else {}}


@router.post("/grants/{grant_id}/transfers", status_code=201)
def create_transfer(grant_id: str, body: TransferInput, user: Current, db: DB):
    from .records import material_owner

    require_role(user, "client")
    grant = active_grant(db, grant_id, user, write=True)
    selections = {(item.kind, item.id) for item in body.items}
    for kind, item_id in selections:
        if material_owner(db, kind, item_id) != user.id:
            raise missing()
        if MATERIAL_SCOPES[kind] not in grant.permissions:
            raise HTTPException(422, "Разрешите доступ к соответствующей категории данных")
    transfer = Transfer(target_grant_id=grant.id)
    db.add(transfer)
    db.flush()
    for kind, item_id in sorted(selections):
        db.add(TransferItem(transfer_id=transfer.id, **{f"{kind}_id": item_id}))
    audit(db, user, "transfer.created", grant.id)
    return {"id": transfer.id, "count": len(selections)}


@router.get("/history")
def history(user: Current, db: DB):
    require_role(user, "client", "psychologist")
    rows = db.scalars(select(AuditEvent).where(AuditEvent.actor_id == user.id)
                     .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(200))
    return [{"action": row.action, "created_at": timestamp(row.created_at)} for row in rows]

