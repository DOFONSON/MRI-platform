from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import or_


def created_in(query, column, start, end):
    if any(value is not None and value.utcoffset() is None for value in (start, end)):
        raise HTTPException(422, "Укажите часовой пояс периода")
    if start is not None and end is not None and start >= end:
        raise HTTPException(422, "Проверьте границы периода")
    if start is not None:
        query = query.where(column >= start.astimezone(timezone.utc).replace(tzinfo=None))
    if end is not None:
        query = query.where(column < end.astimezone(timezone.utc).replace(tzinfo=None))
    return query


def list_rows(db, query, model, take, before):
    if before is not None:
        try:
            moment, item_id = before.split("|", 1)
            created_at = datetime.fromisoformat(moment)
            if created_at.tzinfo is not None or str(UUID(item_id)) != item_id or take is None:
                raise ValueError
        except ValueError:
            raise HTTPException(422, "Некорректная позиция списка") from None
        query = query.where(or_(model.created_at < created_at,
                                (model.created_at == created_at) & (model.id < item_id)))
    query = query.order_by(model.created_at.desc(), model.id.desc())
    if take is None:
        return db.execute(query).all(), None
    rows = db.execute(query.limit(take + 1)).all()
    if len(rows) <= take:
        return rows, None
    last = rows[take - 1][0]
    return rows[:take], f"{last.created_at.isoformat()}|{last.id}"
