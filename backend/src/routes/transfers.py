from fastapi import APIRouter, Response

from src.controllers.dependencies import Actor, Admin, Db, Writer
from src.schemas.transfers import CorrectionInfo, TransferCreate, TransferInfo
from src.services import judgment, transfers

router = APIRouter(prefix='/datasets/{dataset_id}')


@router.get('/transfers', response_model=list[TransferInfo])
def list_all(dataset_id: int, session: Db, actor: Actor):
    return transfers.list_transfers(session, dataset_id)


@router.post('/transfers', response_model=TransferInfo, status_code=201)
def register(dataset_id: int, payload: TransferCreate, session: Db, actor: Writer, response: Response):
    info, created = transfers.register(session, dataset_id, payload, actor)
    if not created:
        response.status_code = 200
    return info


@router.post('/transfers/{order_no}/post', response_model=CorrectionInfo, status_code=201)
def post(dataset_id: int, order_no: str, session: Db, actor: Admin, response: Response):
    info, created = transfers.post(session, dataset_id, order_no, actor)
    if not created:
        response.status_code = 200
    return info


@router.get('/corrections', response_model=list[CorrectionInfo])
def corrections(dataset_id: int, session: Db, actor: Actor):
    return transfers.list_corrections(session, dataset_id)


@router.get('/judgment')
def current(dataset_id: int, session: Db, actor: Actor):
    return judgment.dataset_judgment(session, dataset_id)
