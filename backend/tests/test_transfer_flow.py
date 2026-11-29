"""End-to-end checks for the transfer-order (换位单) and correction (更正) rules."""

from tests.conftest import create_run, family_rows, import_dataset, work_off_jobs


def _dataset_rows():
    return [
        *family_rows('V-100', 'BENCH-100', (340.0, 1.2, 0.03), ['V-100-01', 'V-100-09']),
        *family_rows('V-150', 'BENCH-150', (610.0, 2.2, -0.06), ['V-150-01']),
        *family_rows('V-200', 'BENCH-200', (480.0, 1.7, 0.01), ['V-200-01']),
    ]


def _register(client, headers, dataset_id, order_no='WO-1', **overrides):
    payload = {'order_no': order_no, 'from_vise': 'V-100-09', 'to_vise': 'V-150-09',
               'to_family': 'BENCH-150', 'effective_date': '2026-11-27', **overrides}
    return client.post(f'/api/datasets/{dataset_id}/transfers', json=payload, headers=headers)


def test_transfer_correction_flow(client, auth):
    dataset_id = import_dataset(client, auth['analyst'], '换位更正流程', _dataset_rows())

    # 没有待办换位单时签发的运行不是暂定巡检
    first = create_run(client, auth['analyst'], dataset_id, '交接班前运行')
    assert first['provisional'] is False

    # 登记换位单（暂未入账），交班等不到单 → 沿用上次归属签发暂定巡检
    assert _register(client, auth['viewer'], dataset_id).status_code == 403
    transfer = _register(client, auth['analyst'], dataset_id)
    assert transfer.status_code == 201, transfer.text
    assert transfer.json()['status'] == 'pending'
    second = create_run(client, auth['analyst'], dataset_id, '交班暂定巡检')
    assert second['provisional'] is True

    work_off_jobs()
    detail = client.get(f"/api/runs/{second['id']}", headers=auth['analyst']).json()
    assert detail['status'] == 'completed'
    assert detail['provisional'] is True
    moved = next(item for item in detail['result']['items'] if item['reading_id'] == 'V-100-C1-02')
    assert (moved['vise_id'], moved['family']) == ('V-100-09', 'BENCH-100')  # 沿用上次归属

    # 负责人复核通过，签发正式报告
    review = client.post(f"/api/runs/{first['id']}/review",
                         json={'decision': 'approved', 'note': '已核对输入、计算和业务建议'},
                         headers=auth['admin'])
    assert review.status_code == 201, review.text

    # 迟到的单入账：两边系列都按更正后的读数重新拟合、校准和评分
    correction = client.post(f"/api/datasets/{dataset_id}/transfers/WO-1/post", headers=auth['admin'])
    assert correction.status_code == 201, correction.text
    posted = correction.json()
    assert posted['affected_families'] == ['BENCH-100', 'BENCH-150']
    assert posted['epoch'] == 1
    assert posted['outcomes']['BENCH-100']['state'] == 'scored'
    assert [item['reading_id'] for item in posted['outcomes']['BENCH-100']['items']] == ['V-100-C1-01']
    moved = next(item for item in posted['outcomes']['BENCH-150']['items']
                 if item['reading_id'] == 'V-100-C1-02')
    assert (moved['vise_id'], moved['family']) == ('V-150-09', 'BENCH-150')

    # 更正一入账，涉及的系列撤下旧判定；其他系列照常出分
    detail = client.get(f"/api/runs/{first['id']}", headers=auth['analyst']).json()
    assert detail['withdrawn_families'] == ['BENCH-100', 'BENCH-150']
    assert {item['family'] for item in detail['result']['items']} == {'BENCH-200'}
    assert detail['result']['metrics']['candidate_count'] == 1

    judgment = client.get(f'/api/datasets/{dataset_id}/judgment', headers=auth['viewer']).json()
    assert judgment['epoch'] == 1
    by_family = {entry['family']: entry for entry in judgment['families']}
    assert by_family['BENCH-100']['source']['kind'] == 'correction'
    assert [item['reading_id'] for item in by_family['BENCH-100']['items']] == ['V-100-C1-01']
    assert by_family['BENCH-150']['source']['kind'] == 'correction'
    assert by_family['BENCH-200']['source']['kind'] == 'run'
    assert by_family['BENCH-200']['source']['id'] == second['id']

    # 已签发的报告还能下载原件（含更正前的归属与判定）
    export = client.get(f"/api/runs/{first['id']}/export/items", headers=auth['viewer'])
    assert export.status_code == 200
    original = next(line for line in export.text.splitlines() if 'V-100-C1-02' in line)
    assert 'V-100-09' in original and 'BENCH-100' in original

    # 更正重试不重复入账；同号换内容则冲突
    replay = client.post(f"/api/datasets/{dataset_id}/transfers/WO-1/post", headers=auth['admin'])
    assert replay.status_code == 200
    assert replay.json()['id'] == posted['id']
    corrections = client.get(f'/api/datasets/{dataset_id}/corrections', headers=auth['admin']).json()
    assert len(corrections) == 1
    assert _register(client, auth['analyst'], dataset_id).status_code == 200
    assert _register(client, auth['analyst'], dataset_id, to_family='BENCH-200').status_code == 409

    transfers = client.get(f'/api/datasets/{dataset_id}/transfers', headers=auth['analyst']).json()
    assert [(item['order_no'], item['status']) for item in transfers] == [('WO-1', 'posted')]
    assert transfers[0]['posted_at'] is not None


def test_correction_supersedes_run_claimed_before_posting(client, auth):
    """旧计算和更正同时提交时，巡检接口不能再给旧判定。"""
    from src.services.execution import claim, execute

    rows = [
        *family_rows('V-500', 'BENCH-500', (350.0, 1.3, 0.02), ['V-500-01', 'V-500-07']),
        *family_rows('V-600', 'BENCH-600', (620.0, 2.1, -0.05), ['V-600-01']),
    ]
    dataset_id = import_dataset(client, auth['analyst'], '并发更正流程', rows)
    run = create_run(client, auth['analyst'], dataset_id, '旧归属计算')

    job = claim()  # 运行已按旧归属开始计算（epoch 0）
    assert job[0] == run['id']
    payload = {'order_no': 'WO-R', 'from_vise': 'V-500-07', 'to_vise': 'V-600-07',
               'to_family': 'BENCH-600', 'effective_date': '2026-11-27'}
    assert client.post(f'/api/datasets/{dataset_id}/transfers', json=payload,
                       headers=auth['analyst']).status_code == 201
    assert client.post(f"/api/datasets/{dataset_id}/transfers/WO-R/post",
                       headers=auth['admin']).status_code == 201
    execute(job)  # 更正入账后旧计算才完成

    detail = client.get(f"/api/runs/{run['id']}", headers=auth['analyst']).json()
    assert detail['status'] == 'completed'
    assert detail['withdrawn_families'] == ['BENCH-500', 'BENCH-600']
    assert detail['result']['items'] == []  # 不再给出旧判定

    judgment = client.get(f'/api/datasets/{dataset_id}/judgment', headers=auth['analyst']).json()
    assert all(entry['source']['kind'] == 'correction' for entry in judgment['families'])


def test_correction_suspends_family_with_insufficient_sessions(client, auth):
    """更正后样本场次不够的系列挂起，其他系列照常出分。"""
    rows = [
        *family_rows('V-300', 'BENCH-300', (360.0, 1.4, 0.02), ['V-300-02'],
                     baseline_vise='V-300-02', calibration_vise='V-300-01'),
        *family_rows('V-400', 'BENCH-400', (700.0, 2.4, -0.04), ['V-400-01']),
    ]
    dataset_id = import_dataset(client, auth['analyst'], '挂起流程', rows)
    run = create_run(client, auth['analyst'], dataset_id, '换位前运行')
    work_off_jobs()

    payload = {'order_no': 'WO-S', 'from_vise': 'V-300-01', 'to_vise': 'V-900-01',
               'to_family': 'BENCH-900', 'effective_date': '2026-11-10'}
    assert client.post(f'/api/datasets/{dataset_id}/transfers', json=payload,
                       headers=auth['analyst']).status_code == 201
    correction = client.post(f"/api/datasets/{dataset_id}/transfers/WO-S/post", headers=auth['admin'])
    assert correction.status_code == 201, correction.text
    outcomes = correction.json()['outcomes']
    assert outcomes['BENCH-300']['state'] == 'suspended'
    assert '校准场次' in outcomes['BENCH-300']['reason']
    assert outcomes['BENCH-900']['state'] == 'scored'
    assert outcomes['BENCH-900']['items'] == []

    judgment = client.get(f'/api/datasets/{dataset_id}/judgment', headers=auth['analyst']).json()
    by_family = {entry['family']: entry for entry in judgment['families']}
    assert by_family['BENCH-300']['state'] == 'suspended'
    assert by_family['BENCH-400']['state'] == 'scored'
    assert by_family['BENCH-400']['source'] == {'kind': 'run', 'id': run['id'], 'epoch': 0}

    detail = client.get(f"/api/runs/{run['id']}", headers=auth['analyst']).json()
    assert detail['withdrawn_families'] == ['BENCH-300', 'BENCH-900']
    assert {item['family'] for item in detail['result']['items']} == {'BENCH-400'}
