import random
from datetime import datetime, timezone
from statistics import mean, median
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .access import active_grant, missing
from .auth import Current, DB, audit, require_role
from .cognitive_tasks import CATALOG, Code, condition_metrics, memory_trials, switching_trials
from .db import now, timestamp
from .lists import created_in
from .models import AccessGrant, Assignment, AssignmentTest, TestResult
from .records import read_test_result, selected_ids, test_result_data, test_result_query

router = APIRouter()
VERSION = "1.0"


def generate(code):
    rng = random.SystemRandom()
    if code == "nback":
        return memory_trials(rng)
    if code == "switching":
        return switching_trials(rng)
    if code == "reaction":
        return [{"label": "●", "delay_ms": rng.randint(650, 1900), "key": "space"} for _ in range(CATALOG[code]["count"])]
    keys = CATALOG[code]["keys"]
    pairs = [(center, side) for center in keys for side in keys]
    pairs = (pairs * (CATALOG[code]["count"] // len(pairs) + 1))[:CATALOG[code]["count"]]
    rng.shuffle(pairs)
    if code == "flanker":
        arrows = {"left": "←", "right": "→"}
        return [{"label": arrows[side]*2 + arrows[center] + arrows[side]*2, "delay_ms": 350, "key": center}
                for center, side in pairs]
    words = {"red": "КРАСНЫЙ", "blue": "СИНИЙ", "green": "ЗЕЛЁНЫЙ"}
    return [{"label": words[word], "delay_ms": 350, "color": color, "key": color} for color, word in pairs]


class AssignmentInput(BaseModel):
    codes: list[Code] = Field(min_length=1, max_length=len(CATALOG))
    due_at: datetime | None = None


class Answer(BaseModel):
    key: Literal["space", "left", "right", "red", "blue", "green", "match", "different"] | None
    reaction_ms: int = Field(ge=0, le=5000)


class Submission(BaseModel):
    answers: list[Answer] = Field(min_length=1, max_length=100)


def assignment_data(db, assignment):
    tests = db.execute(select(AssignmentTest, TestResult).outerjoin(TestResult).where(
        AssignmentTest.assignment_id == assignment.id,
    ).order_by(AssignmentTest.position)).all()
    remaining = sum(result is None for _, result in tests)
    expired = assignment.due_at is not None and assignment.due_at <= now()
    status = "completed" if not remaining else "expired" if expired else "in_progress" if remaining < len(tests) else "assigned"
    return {"id": assignment.id, "grant_id": assignment.grant_id, "status": status,
            "due_at": timestamp(assignment.due_at), "created_at": timestamp(assignment.created_at),
            "tests": [{"id": test.id, "code": test.code, "version": test.version,
                       "result": test_result_data(result, test) if result else None} for test, result in tests]}


@router.get("/tests/catalog")
def catalog(user: Current):
    require_role(user, "client", "psychologist")
    return {code: {**data, "version": VERSION} for code, data in CATALOG.items()}


@router.get("/assignments")
def assignments(user: Current, db: DB, grant_id: str | None = None,
                created_from: datetime | None = None, created_before: datetime | None = None):
    require_role(user, "client", "psychologist")
    query = select(Assignment).join(AccessGrant).order_by(Assignment.created_at.desc(), Assignment.id.desc())
    if user.role == "client":
        query = query.where(AccessGrant.client_id == user.id)
        if grant_id:
            query = query.where(AccessGrant.id == grant_id)
    else:
        active_grant(db, grant_id, user, "tests")
        query = query.where(Assignment.grant_id == grant_id)
    query = created_in(query, Assignment.created_at, created_from, created_before)
    return [assignment_data(db, item) for item in db.scalars(query)]


@router.post("/grants/{grant_id}/assignments", status_code=201)
def assign(grant_id: str, body: AssignmentInput, user: Current, db: DB):
    require_role(user, "psychologist")
    active_grant(db, grant_id, user, "tests", write=True)
    due = body.due_at
    if due:
        if due.tzinfo is None:
            raise HTTPException(422, "Укажите часовой пояс даты выполнения")
        due = due.astimezone(timezone.utc).replace(tzinfo=None)
        if due <= now():
            raise HTTPException(422, "Срок выполнения должен быть в будущем")
    assignment = Assignment(grant_id=grant_id, due_at=due)
    db.add(assignment)
    db.flush()
    for position, code in enumerate(dict.fromkeys(body.codes)):
        db.add(AssignmentTest(assignment_id=assignment.id, code=code, version=VERSION, position=position, trials=generate(code)))
    audit(db, user, "tests.assigned", assignment.id)
    db.flush()
    return assignment_data(db, assignment)


def pending_test(db, user, test_id, write=False):
    require_role(user, "client")
    test = db.get(AssignmentTest, test_id)
    if not test:
        raise missing()
    assignment = db.get(Assignment, test.assignment_id)
    grant = db.get(AccessGrant, assignment.grant_id)
    if grant.client_id != user.id:
        raise missing()
    if write:
        grant = db.scalar(select(AccessGrant).where(AccessGrant.id == grant.id).with_for_update()
                          .execution_options(populate_existing=True))
    result = db.scalar(select(TestResult).where(TestResult.test_id == test.id))
    if not result:
        if grant.revoked_at or "tests" not in grant.permissions:
            raise HTTPException(409, "Взаимодействие по заданию завершено")
        if assignment.due_at and assignment.due_at <= now():
            raise HTTPException(409, "Срок выполнения истёк")
    return test, result


@router.get("/assignment-tests/{test_id}")
def trials(test_id: str, user: Current, db: DB):
    test, result = pending_test(db, user, test_id)
    if result:
        raise HTTPException(409, "Задание уже выполнено")
    return {"id": test.id, "code": test.code, "version": test.version,
            "trials": [{key: value for key, value in row.items() if key not in {"key", "condition"}} for row in test.trials]}


@router.post("/assignment-tests/{test_id}/submit")
def submit(test_id: str, body: Submission, user: Current, db: DB):
    test, result = pending_test(db, user, test_id, write=True)
    if result:
        return test_result_data(result, test)
    keys = CATALOG[test.code]["keys"]
    if len(body.answers) != len(test.trials) or any(answer.key is not None and answer.key not in keys for answer in body.answers):
        raise HTTPException(422, "Ответы не соответствуют набору проб")
    answers = []
    scored_trials = []
    for index, (trial, answer) in enumerate(zip(test.trials, body.answers, strict=True), start=1):
        if trial.get("seed"):
            if answer.key is not None:
                raise HTTPException(422, "На первых двух буквах отвечать не нужно")
            continue
        deadline = trial.get("window_ms", 5000)
        valid_time = 0 < answer.reaction_ms < deadline
        key = None if "window_ms" in trial and not valid_time else answer.key
        scored_trials.append(trial)
        answers.append({"key": key, "reaction_ms": answer.reaction_ms,
                        "correct": valid_time and key == trial["key"], "trial": index})
    times = [row["reaction_ms"] for row in answers if row["correct"]]
    count = len(answers)
    metrics = {"trials": count, "correct": len(times), "errors": count - len(times),
               "omissions": sum(answer["key"] is None for answer in answers),
               "accuracy": round(len(times) / count, 4), "mean_reaction_ms": round(mean(times), 3) if times else None,
               "median_reaction_ms": median(times) if times else None,
               **condition_metrics(scored_trials, answers)}
    result = TestResult(test_id=test.id, answers=answers, metrics=metrics)
    try:
        with db.begin_nested():
            db.add(result)
            db.flush()
    except IntegrityError:
        result = db.scalar(select(TestResult).where(TestResult.test_id == test.id))
        if not result:
            raise
        return test_result_data(result, test)
    audit(db, user, "tests.completed", result.id)
    return test_result_data(result, test)


@router.get("/test-results")
def results(user: Current, db: DB, grant_id: str | None = None):
    require_role(user, "client", "psychologist")
    query = test_result_query().order_by(TestResult.completed_at.desc())
    if user.role == "client":
        query = query.where(AccessGrant.client_id == user.id)
    else:
        grant = active_grant(db, grant_id, user, "tests")
        from sqlalchemy import or_
        query = query.where(AccessGrant.client_id == grant.client_id,
            or_(AccessGrant.id == grant.id, TestResult.id.in_(selected_ids(grant, "test_result"))))
    return [test_result_data(result, test) for result, test, _ in db.execute(query)]


@router.get("/test-results/{result_id}")
def result_detail(result_id: str, user: Current, db: DB):
    result, test, _ = read_test_result(db, user, result_id)
    return {**test_result_data(result, test), "answers": result.answers}

