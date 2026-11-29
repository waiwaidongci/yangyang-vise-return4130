import json
import logging

from sqlalchemy import select, update

from src.config.database import Session
from src.constants.workflow import RunStatus
from src.domain.attribution import attribute_rows
from src.domain.evaluation import analyze
from src.domain.records import parse_rows
from src.models.dataset import Dataset
from src.models.run import Run
from src.services.audit import record
from src.services.transfers import posted_rules


def recover_jobs():
    with Session.begin() as session:
        session.execute(update(Run).where(Run.status == RunStatus.RUNNING).values(status=RunStatus.QUEUED))


def claim():
    with Session.begin() as session:
        run = session.scalar(select(Run).where(Run.status == RunStatus.QUEUED)
                             .order_by(Run.id).limit(1).with_for_update(skip_locked=True))
        if run is None:
            return None
        run.status = RunStatus.RUNNING
        dataset = session.get(Dataset, run.dataset_id)
        # Pin the attribution epoch and the corrected rows in one transaction:
        # a correction posted afterwards supersedes this run's judgments.
        run.epoch = dataset.epoch
        rows = attribute_rows(dataset.rows, posted_rules(session, dataset.id))
        record(session, 'run.started', run.id)
        return run.id, rows, run.settings


def execute(job):
    run_id, rows, settings = job
    result = None
    error_message = None
    try:
        result = analyze(parse_rows(rows), settings)
        if not result['items']:
            raise ValueError('输入台账未生成可复核条目')
        json.dumps(result, ensure_ascii=False, allow_nan=False)
    except ValueError as error:
        result = None
        error_message = str(error)
    except Exception:
        logging.getLogger(__name__).exception('计算运行 %s 失败', run_id)
        result = None
        error_message = '计算遇到内部错误，请检查台账后重试。'
    with Session.begin() as session:
        run = session.get(Run, run_id)
        run.status = RunStatus.FAILED if error_message is not None else RunStatus.COMPLETED
        run.result = result
        run.error = error_message
        record(session, 'run.' + run.status, run.id)
