from sqlalchemy import select

from src.constants.workflow import JudgmentState, RunStatus
from src.domain.attribution import attribute_rows
from src.domain.records import parse_rows
from src.models.correction import Correction
from src.models.run import Run
from src.services.catalog import get_dataset
from src.services.transfers import posted_rules


def _run_entry(family, run):
    items = [item for item in run.result['items'] if item['family'] == family]
    detail = next(family_detail for family_detail in run.result['details']['families']
                  if family_detail['family'] == family)
    return {'family': family, 'state': JudgmentState.SCORED,
            'source': {'kind': 'run', 'id': run.id, 'epoch': run.epoch},
            'items': items, 'detail': detail}


def _correction_entry(family, correction):
    outcome = correction.result['families'][family]
    entry = {'family': family, 'state': outcome['state'],
             'source': {'kind': 'correction', 'id': correction.id, 'epoch': correction.epoch}}
    if outcome['state'] == JudgmentState.SCORED:
        entry.update({'items': outcome['items'], 'detail': outcome['detail']})
    else:
        entry['reason'] = outcome['reason']
    return entry


def dataset_judgment(session, dataset_id):
    """Current per-family judgments for a dataset (巡检接口).

    A correction supersedes older judgments for the families it touches;
    other families keep the scores of their latest completed run.
    """
    dataset = get_dataset(session, dataset_id)
    rows = attribute_rows(dataset.rows, posted_rules(session, dataset_id))
    ledger = parse_rows(rows)
    families = sorted({reading.family for reading in ledger.readings if reading.split == 'candidate'})

    corrections = session.scalars(
        select(Correction).where(Correction.dataset_id == dataset_id).order_by(Correction.epoch)).all()
    latest = {}
    for correction in corrections:
        for family in correction.affected_families:
            latest[family] = correction

    runs = session.scalars(select(Run).where(Run.dataset_id == dataset_id, Run.status == RunStatus.COMPLETED)
                           .order_by(Run.id.desc())).all()

    view = []
    for family in families:
        correction = latest.get(family)
        floor = correction.epoch if correction is not None else 0
        run = next((run for run in runs
                    if (run.epoch or 0) >= floor and run.result
                    and any(detail['family'] == family for detail in run.result['details']['families'])), None)
        if run is not None:
            view.append(_run_entry(family, run))
        elif correction is not None:
            view.append(_correction_entry(family, correction))
        else:
            view.append({'family': family, 'state': JudgmentState.PENDING, 'source': None})
    return {'dataset_id': dataset_id, 'epoch': dataset.epoch, 'families': view}
