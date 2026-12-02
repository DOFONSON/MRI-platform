from sqlalchemy import or_, select

from .access import client_grant, missing, transferred
from .db import timestamp
from .models import (
    AccessGrant, Assignment, AssignmentTest, Job, ProcessingResult, Report, Step,
    Study, TestResult, Transfer, TransferItem,
)


def study_filter(grant):
    return or_(Study.created_at >= grant.created_at, Study.id.in_(
        select(TransferItem.study_id).join(Transfer).where(Transfer.target_grant_id == grant.id)
    ))


def read_study(db, user, study_id, *, write=False):
    study = db.get(Study, study_id)
    if not study:
        raise missing()
    if user.id == study.client_id and not write:
        return study, None
    grant = client_grant(db, study.client_id, user, "mri")
    if not grant or (study.created_at < grant.created_at and not transferred(db, grant, "study", study.id)):
        raise missing()
    return study, grant


def processing_query():
    return (select(ProcessingResult, Step, Job, Study).select_from(ProcessingResult)
            .join(Step, ProcessingResult.step_id == Step.id)
            .join(Job, Step.job_id == Job.id).join(Study, Job.study_id == Study.id))


def test_result_query():
    return (select(TestResult, AssignmentTest, AccessGrant).select_from(TestResult)
            .join(AssignmentTest, TestResult.test_id == AssignmentTest.id)
            .join(Assignment, AssignmentTest.assignment_id == Assignment.id)
            .join(AccessGrant, Assignment.grant_id == AccessGrant.id))


def material_owner(db, kind, item_id):
    if kind == "study":
        row = db.get(Study, item_id)
        return row.client_id if row else None
    if kind == "processing_result":
        row = db.execute(processing_query().where(ProcessingResult.id == item_id)).first()
        return row[3].client_id if row else None
    if kind == "test_result":
        row = db.execute(test_result_query().where(TestResult.id == item_id)).first()
        return row[2].client_id if row else None
    row = db.get(Report, item_id)
    return db.get(AccessGrant, row.grant_id).client_id if row and row.published_at else None


def read_processing(db, user, result_id):
    row = db.execute(processing_query().where(ProcessingResult.id == result_id)).first()
    if not row:
        raise missing()
    result, step, job, study = row
    if user.id != study.client_id:
        grant = client_grant(db, study.client_id, user, "mri")
        if not grant or (grant.id != job.grant_id and not transferred(db, grant, "processing_result", result.id)):
            raise missing()
    return result, step, job, study


def read_test_result(db, user, result_id):
    row = db.execute(test_result_query().where(TestResult.id == result_id)).first()
    if not row:
        raise missing()
    result, test, source_grant = row
    if user.id != source_grant.client_id:
        grant = client_grant(db, source_grant.client_id, user, "tests")
        if not grant or (grant.id != source_grant.id and not transferred(db, grant, "test_result", result.id)):
            raise missing()
    return result, test, source_grant


def processing_data(result, step, job, study):
    return {"id": result.id, "job_id": job.id, "study_id": study.id, "study_name": study.name, "method": step.method,
            "metrics": result.metrics, "files": sorted(result.files), "created_at": timestamp(result.created_at)}


def test_result_data(result, test):
    return {"id": result.id, "code": test.code, "version": test.version,
            "metrics": result.metrics, "completed_at": timestamp(result.completed_at)}


def selected_ids(grant, kind):
    return select(getattr(TransferItem, f"{kind}_id")).join(Transfer).where(Transfer.target_grant_id == grant.id)

