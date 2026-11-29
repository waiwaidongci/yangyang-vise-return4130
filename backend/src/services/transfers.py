from datetime import date

from fastapi import HTTPException
from sqlalchemy import select

from src.constants.workflow import TransferStatus
from src.domain.attribution import TransferRule, affected_families, attribute_rows
from src.domain.evaluation import correction_outcomes
from src.models.correction import Correction
from src.models.dataset import Dataset
from src.models.transfer import Transfer
from src.services.audit import record, utc_stamp
from src.services.catalog import get_dataset


def transfer_info(transfer):
    fields = ('id', 'dataset_id', 'order_no', 'from_vise', 'to_vise', 'to_family',
              'effective_date', 'status', 'created_at', 'posted_at')
    return {key: getattr(transfer, key) for key in fields}


def correction_info(correction, order_no):
    return {
        'id': correction.id,
        'dataset_id': correction.dataset_id,
        'order_no': order_no,
        'epoch': correction.epoch,
        'affected_families': correction.affected_families,
        'outcomes': correction.result['families'],
        'options': correction.result['options'],
        'created_at': correction.created_at,
    }


def _rule(transfer):
    return TransferRule(transfer.from_vise, transfer.to_vise, transfer.to_family,
                        date.fromisoformat(transfer.effective_date), transfer.id)


def posted_rules(session, dataset_id):
    statement = (select(Transfer)
                 .where(Transfer.dataset_id == dataset_id, Transfer.status == TransferStatus.POSTED)
                 .order_by(Transfer.effective_date, Transfer.id))
    return [_rule(transfer) for transfer in session.scalars(statement)]


def list_transfers(session, dataset_id):
    get_dataset(session, dataset_id)
    statement = select(Transfer).where(Transfer.dataset_id == dataset_id).order_by(Transfer.id)
    return [transfer_info(transfer) for transfer in session.scalars(statement)]


def list_corrections(session, dataset_id):
    get_dataset(session, dataset_id)
    statement = (select(Correction, Transfer.order_no)
                 .join(Transfer, Correction.transfer_id == Transfer.id)
                 .where(Correction.dataset_id == dataset_id).order_by(Correction.id))
    return [correction_info(correction, order_no) for correction, order_no in session.execute(statement)]


def register(session, dataset_id, payload, actor):
    """Register a pending transfer order. Replays of the same order return the existing one."""
    get_dataset(session, dataset_id)
    statement = select(Transfer).where(Transfer.dataset_id == dataset_id, Transfer.order_no == payload.order_no)
    existing = session.scalar(statement)
    if existing is not None:
        same = (existing.from_vise == payload.from_vise and existing.to_vise == payload.to_vise
                and existing.to_family == payload.to_family
                and existing.effective_date == payload.effective_date.isoformat())
        if not same:
            raise HTTPException(409, '换位单号已登记且内容不一致')
        return transfer_info(existing), False
    transfer = Transfer(dataset_id=dataset_id, order_no=payload.order_no, from_vise=payload.from_vise,
                        to_vise=payload.to_vise, to_family=payload.to_family,
                        effective_date=payload.effective_date.isoformat(), status=TransferStatus.PENDING,
                        created_by=actor.id, created_at=utc_stamp(), posted_at=None)
    session.add(transfer)
    session.flush()
    record(session, 'transfer.registered', transfer.id, actor.id)
    session.commit()
    return transfer_info(transfer), True


def post(session, dataset_id, order_no, actor):
    """Post a transfer order as a correction (更正入账), exactly once per order.

    Locks the dataset and the order, re-attributes readings, recomputes the
    affected families and bumps the dataset epoch so older judgments are
    withdrawn. Retrying a posted order returns the original correction.
    """
    dataset = session.scalar(select(Dataset).where(Dataset.id == dataset_id).with_for_update())
    if dataset is None:
        raise LookupError('找不到来源台账')
    transfer = session.scalar(select(Transfer).where(Transfer.dataset_id == dataset_id,
                                                     Transfer.order_no == order_no).with_for_update())
    if transfer is None:
        raise LookupError('找不到换位单')
    if transfer.status == TransferStatus.POSTED:
        correction = session.scalar(select(Correction).where(Correction.transfer_id == transfer.id))
        return correction_info(correction, transfer.order_no), False

    rules = posted_rules(session, dataset_id)
    before_rows = attribute_rows(dataset.rows, rules)
    after_rows = attribute_rows(dataset.rows, [*rules, _rule(transfer)])
    families = affected_families(before_rows, after_rows)
    outcomes = correction_outcomes(after_rows, families, {})

    dataset.epoch += 1
    transfer.status = TransferStatus.POSTED
    transfer.posted_at = utc_stamp()
    correction = Correction(dataset_id=dataset_id, transfer_id=transfer.id, epoch=dataset.epoch,
                            affected_families=sorted(families), result=outcomes,
                            created_by=actor.id, created_at=utc_stamp())
    session.add(correction)
    session.flush()
    record(session, 'correction.posted', correction.id, actor.id)
    session.commit()
    return correction_info(correction, transfer.order_no), True
