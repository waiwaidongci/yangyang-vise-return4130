"""The original one-shift acceptance flow keeps working after the refactor."""

import csv

from tests.conftest import create_run, import_dataset, work_off_jobs


def test_original_acceptance_flow(client, auth):
    demo = client.get('/api/datasets/demo.csv', headers=auth['analyst'])
    assert demo.status_code == 200
    rows = list(csv.DictReader(demo.text.removeprefix('\ufeff').splitlines()))
    dataset_id = import_dataset(client, auth['analyst'], '验收回归台账', rows)

    run = create_run(client, auth['analyst'], dataset_id, '交班试算')
    assert run['provisional'] is False
    work_off_jobs()

    detail = client.get(f"/api/runs/{run['id']}", headers=auth['analyst']).json()
    assert detail['status'] == 'completed'
    assert detail['withdrawn_families'] == []
    metrics = detail['result']['metrics']
    assert metrics['family_count'] == 2 and metrics['candidate_count'] == 7
    assert {item['family'] for item in detail['result']['items']} == {'BENCH-100', 'BENCH-150'}

    review = client.post(f"/api/runs/{run['id']}/review",
                         json={'decision': 'approved', 'note': '已核对输入、计算和业务建议'},
                         headers=auth['admin'])
    assert review.status_code == 201
    assert client.get(f"/api/runs/{run['id']}/export/items", headers=auth['viewer']).status_code == 200
    assert client.get(f"/api/runs/{run['id']}/export/metrics", headers=auth['viewer']).status_code == 200

    judgment = client.get(f'/api/datasets/{dataset_id}/judgment', headers=auth['viewer']).json()
    assert judgment['epoch'] == 0
    assert all(entry['state'] == 'scored' and entry['source']['kind'] == 'run'
               for entry in judgment['families'])

    spec = client.get('/api/spec')
    assert spec.status_code == 200 and 'transfer_fields' in spec.json()
    assert client.get('/api/openapi.json').status_code == 200
