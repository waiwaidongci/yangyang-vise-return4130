import os
import tempfile

os.environ['DATABASE_URL'] = f"sqlite:///{tempfile.mkdtemp(prefix='vise-test-')}/test.db"
os.environ['JWT_SECRET'] = 'test-secret'
os.environ['SEED_DEMO'] = 'true'

import pytest
from fastapi.testclient import TestClient

from src.main import app

PASSWORD = 'Demo-2611!'


@pytest.fixture(scope='session')
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope='session')
def auth(client):
    def login(role):
        response = client.post('/api/auth/login', json={'email': f'{role}@demo.local', 'password': PASSWORD})
        assert response.status_code == 200, response.text
        return {'Authorization': f"Bearer {response.json()['access_token']}"}

    return {role: login(role) for role in ('analyst', 'admin', 'viewer')}


def reading(reading_id, vise, family, session, day, split, time_ms, torque, offset):
    return {
        'reading_id': reading_id, 'vise_id': vise, 'family': family, 'session_id': session,
        'session_date': day, 'split': split, 'return_time_ms': f'{time_ms:.1f}',
        'peak_torque_nm': f'{torque:.3f}', 'residual_offset_mm': f'{offset:.3f}',
    }


def family_rows(prefix, family, center, candidate_vises, candidate_day='2026-11-27',
                baseline_vise=None, calibration_vise=None):
    """Two baseline sessions, five calibration sessions and one candidate session."""
    rows = []
    base_time, base_torque, base_offset = center
    baseline_vise = baseline_vise or f'{prefix}-01'
    calibration_vise = calibration_vise or f'{prefix}-01'
    for index, day in enumerate(('2026-11-02', '2026-11-03')):
        for shot in range(6):
            rows.append(reading(
                f'{prefix}-B{index + 1}-{shot + 1:02d}', baseline_vise, family, f'{prefix}-B{index + 1}', day,
                'baseline', base_time + index * 40 + shot * 7.3, base_torque + shot * 0.021,
                base_offset + shot * 0.011))
    for index in range(5):
        for shot in range(2):
            rows.append(reading(
                f'{prefix}-K{index + 1}-{shot + 1:02d}', calibration_vise, family, f'{prefix}-K{index + 1}',
                f'2026-11-{12 + index:02d}', 'calibration',
                base_time + index * 25 + shot * 31.7, base_torque + shot * 0.045, base_offset + shot * 0.017))
    for number, vise in enumerate(candidate_vises, start=1):
        rows.append(reading(
            f'{prefix}-C1-{number:02d}', vise, family, f'{prefix}-C1', candidate_day, 'candidate',
            base_time + number * 12.5, base_torque + number * 0.013, base_offset))
    return rows


def import_dataset(client, headers, name, rows):
    columns = ['reading_id', 'vise_id', 'family', 'session_id', 'session_date', 'split',
               'return_time_ms', 'peak_torque_nm', 'residual_offset_mm']
    csv_text = ','.join(columns) + '\n' + '\n'.join(','.join(row[column] for column in columns) for row in rows)
    response = client.post('/api/datasets', json={'name': name, 'csv': csv_text}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()['id']


def create_run(client, headers, dataset_id, label):
    response = client.post('/api/runs', json={'dataset_id': dataset_id, 'label': label, 'settings': {}},
                           headers=headers)
    assert response.status_code == 202, response.text
    return response.json()


def work_off_jobs():
    from src.services.execution import claim, execute
    while (job := claim()) is not None:
        execute(job)
