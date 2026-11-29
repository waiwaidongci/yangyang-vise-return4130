from datetime import date

from src.domain.attribution import TransferRule, affected_families, attribute_rows


def row(reading_id, vise, family, day, split='candidate'):
    return {'reading_id': reading_id, 'vise_id': vise, 'family': family, 'session_id': 'S-1',
            'session_date': day, 'split': split, 'return_time_ms': '300.0',
            'peak_torque_nm': '1.000', 'residual_offset_mm': '0.010'}


def test_effective_date_decides_attribution():
    rows = [row('R-1', 'V-1', 'F-A', '2026-11-09'), row('R-2', 'V-1', 'F-A', '2026-11-10'),
            row('R-3', 'V-1', 'F-A', '2026-11-11')]
    rules = [TransferRule('V-1', 'V-2', 'F-B', date(2026, 11, 10))]
    corrected = attribute_rows(rows, rules)
    assert [(item['vise_id'], item['family']) for item in corrected] == [
        ('V-1', 'F-A'),  # 生效日前仍归原台钳
        ('V-2', 'F-B'),  # 生效日当天起归换入台钳
        ('V-2', 'F-B'),
    ]


def test_chained_orders_apply_in_effective_date_order():
    rows = [row('R-1', 'V-1', 'F-A', '2026-11-05'), row('R-2', 'V-1', 'F-A', '2026-11-15'),
            row('R-3', 'V-1', 'F-A', '2026-11-25')]
    rules = [TransferRule('V-2', 'V-3', 'F-C', date(2026, 11, 20), sequence=2),
             TransferRule('V-1', 'V-2', 'F-B', date(2026, 11, 10), sequence=1)]
    corrected = attribute_rows(rows, rules)
    assert [(item['vise_id'], item['family']) for item in corrected] == [
        ('V-1', 'F-A'), ('V-2', 'F-B'), ('V-3', 'F-C'),
    ]


def test_other_vises_are_untouched():
    rows = [row('R-1', 'V-9', 'F-A', '2026-11-20')]
    rules = [TransferRule('V-1', 'V-2', 'F-B', date(2026, 11, 10))]
    assert attribute_rows(rows, rules) == rows


def test_affected_families_only_when_series_changes():
    before = [row('R-1', 'V-1', 'F-A', '2026-11-20'), row('R-2', 'V-2', 'F-B', '2026-11-20')]
    same_family = attribute_rows(before, [TransferRule('V-1', 'V-1B', 'F-A', date(2026, 11, 1))])
    assert affected_families(before, same_family) == set()
    moved = attribute_rows(before, [TransferRule('V-1', 'V-1B', 'F-B', date(2026, 11, 1))])
    assert affected_families(before, moved) == {'F-A', 'F-B'}
