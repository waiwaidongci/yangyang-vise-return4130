import json

from fastapi import HTTPException
from sqlalchemy import func, select

from src.constants.workflow import Decision, Role, RunStatus, TransferStatus
from src.domain.evaluation import metrics_for
from src.domain.spec import PARAMETERS
from src.models.correction import Correction
from src.models.review import Review
from src.models.run import Run
from src.models.transfer import Transfer
from src.services.audit import record, utc_stamp
from src.services.catalog import get_dataset
from src.services.queue import notify_worker


def run_info(run, review):
    fields = ('id', 'label', 'dataset_id', 'created_at', 'status', 'settings', 'provisional')
    return {**{key: getattr(run, key) for key in fields}, 'decision': review.decision if review else None}


def list_runs(session, actor):
    statement = select(Run, Review).outerjoin(Review, Run.id == Review.run_id).order_by(Run.id.desc()).limit(100)
    if actor.role == Role.VIEWER:
        statement = statement.where(Review.decision == Decision.APPROVED)
    return [run_info(run, review) for run, review in session.execute(statement)]


def get_run(session, run_id, actor):
    run = session.get(Run, run_id)
    review = session.get(Review, run_id)
    if run is None or (actor.role == Role.VIEWER and (not review or review.decision != Decision.APPROVED)):
        raise LookupError('找不到可查看的运行')
    return run, review


def create_run(session, payload, actor):
    get_dataset(session, payload.dataset_id)
    if payload.settings.keys() - PARAMETERS.keys():
        raise ValueError('存在本项目未定义的运行参数')
    json.dumps(payload.settings, allow_nan=False)
    pending = session.scalar(select(func.count()).select_from(Transfer).where(
        Transfer.dataset_id == payload.dataset_id, Transfer.status == TransferStatus.PENDING))
    run = Run(label=payload.label, dataset_id=payload.dataset_id, created_by=actor.id,
              created_at=utc_stamp(), status=RunStatus.QUEUED, settings=payload.settings,
              provisional=bool(pending))
    session.add(run)
    session.flush()
    record(session, 'run.queued', run.id, actor.id)
    session.commit()
    notify_worker()
    return run_info(run, None)


def withdrawn_families(session, run):
    """Families whose judgments from this run were superseded by later corrections."""
    if run.status != RunStatus.COMPLETED or not run.result:
        return set()
    statement = select(Correction.affected_families).where(
        Correction.dataset_id == run.dataset_id, Correction.epoch > (run.epoch or 0))
    withdrawn = set()
    for families in session.scalars(statement):
        withdrawn.update(families)
    return withdrawn


def current_result(result, withdrawn):
    """The run result with withdrawn families taken down (撤下旧判定)."""
    if not withdrawn:
        return result
    items = [item for item in result['items'] if item['family'] not in withdrawn]
    families = [family for family in result['details']['families'] if family['family'] not in withdrawn]
    return {**result, 'metrics': metrics_for(items, len(families)),
            'items': items, 'details': {**result['details'], 'families': families}}


def export_table(session, run_id, key, actor):
    run, review = get_run(session, run_id, actor)
    if review is None or review.decision != Decision.APPROVED:
        raise HTTPException(409, '复核通过后可下载正式 CSV')
    if key == 'items':
        rows = run.result['items']
        columns = list(dict.fromkeys(column for row in rows for column in row))
        return {'key': key, 'columns': columns, 'rows': rows}
    if key == 'metrics':
        rows = [{'metric': metric, 'value': value if type(value) in (int, float) else json.dumps(value, ensure_ascii=False)}
                for metric, value in run.result['metrics'].items()]
        return {'key': key, 'columns': ['metric', 'value'], 'rows': rows}
    raise LookupError('找不到结果表')
