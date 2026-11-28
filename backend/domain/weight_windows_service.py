import math

from sqlalchemy import select

from core import queueing
from core.queueing import PRELIMINARY, REVIEW
from core.records import get, insert, need, scan, update
from domain.roof_gauges_model import roof_gauges
from domain.weight_windows_model import weight_windows

AXIS_INDEX = {
    0: 0, 1: 1, 2: 2, '0': 0, '1': 1, '2': 2,
    '载荷': 0, '风振': 1, '底座': 2,
    'load': 0, 'wind': 1, 'base': 2,
}

OPEN_STATES = ('已登记', '待判')
BLANK_SCORES = dict(screening_score=None, screening_limit=None, screening_axes=None,
                    screening_token=None, review_score=None, review_limit=None,
                    review_token=None)


def _reading(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and -100 <= value <= 100)


def _axis(value):
    try:
        return AXIS_INDEX[value]
    except (KeyError, TypeError):
        need(False, '路序须为 0／1／2（载荷／风振／底座）')


def _coerce_probes(raw):
    """把三路读数整理成定长三元素列表，缺报的一路保留 None。"""
    if isinstance(raw, dict):
        probes = [None, None, None]
        for key, value in raw.items():
            index = _axis(key)
            if value is None:
                continue
            need(_reading(value), '须录入三路有限读数')
            probes[index] = value
        return probes
    need(isinstance(raw, list) and len(raw) == 3, '须录入三路有限读数')
    probes = []
    for value in raw:
        if value is None:
            probes.append(None)
        else:
            need(_reading(value), '须录入三路有限读数')
            probes.append(value)
    return probes


def _complete(probes):
    return isinstance(probes, list) and len(probes) == 3 and all(_reading(x) for x in probes)


def _present(probes):
    return [i for i, value in enumerate(probes or []) if _reading(value)]


def baseline(conn, gauge, exclude, axes):
    """同秤历史中，对应路序都有读数的已登记窗。两路初筛只用这两路。"""
    rows = scan(conn, weight_windows)
    return [row for row in rows
            if row['gauge'] == gauge and row['code'] != exclude
            and row['state'] == '已登记'
            and isinstance(row['probes'], list) and len(row['probes']) == 3
            and all(_reading(row['probes'][i]) for i in axes)]


def _queue_screening(conn, user, row, axes):
    """两路初筛：用同秤历史里对应的两路另定阈值，仅供值班巡查。"""
    history = baseline(conn, row['gauge'], row['code'], axes)
    job = queueing.submit(conn, user, window_code=row['code'], mode=PRELIMINARY,
                          axes=axes, payload={'target': row, 'baseline': history, 'axes': list(axes)})
    return {**row, 'token': job['token'], 'status': job['status'],
            'mode': job['mode'], 'screening': job}


def _queue_review(conn, user, row):
    """三路复核：补录后按三路重算，签认只认这次新分。"""
    history = baseline(conn, row['gauge'], row['code'], (0, 1, 2))
    job = queueing.submit(conn, user, window_code=row['code'], mode=REVIEW, axes=[0, 1, 2],
                          payload={'target': row, 'baseline': history, 'axes': [0, 1, 2]})
    return {**row, 'token': job['token'], 'status': job['status'],
            'mode': job['mode'], 'review': job}


def _existing(conn, code):
    row = conn.execute(select(weight_windows)
                       .where(weight_windows.c.code == code).with_for_update()).mappings().first()
    return dict(row) if row else None


def note_window(conn, user, data):
    gauge = get(conn, roof_gauges, data.gauge, lock=True)
    need(gauge['tared'], '秤架尚未归零')
    need(0 <= data.rain_mm <= 150, '折算雨量超出窗口量程')
    probes = _coerce_probes(data.probes)

    existing = _existing(conn, data.code)
    if existing is not None:
        # 同一窗号复录即为补录：只填缺报的那一路，不覆盖已有读数与存档窗。
        need(existing['gauge'] == data.gauge, '该窗号已属于其他秤架')
        return _amend(conn, user, existing, probes, data.rain_mm)

    present = _present(probes)
    need(len(present) >= 2, '至少录入两路读数')
    values = data.model_dump()
    values['probes'] = probes
    # 缺一路仍可登记；初筛分只供巡查，补录晚到读数后才转入待判并等三路复核分。
    row = insert(conn, weight_windows, **values, protected=False, state='已登记', **BLANK_SCORES)
    if len(present) < 3:
        return _queue_screening(conn, user, row, present)
    return row


def protect_window(conn, user, data):
    row = get(conn, weight_windows, data.window_code, lock=True)
    need(row['state'] in OPEN_STATES, '已处理的雨窗需另开复查')
    return update(conn, weight_windows, data.window_code, protected=data.protected)


def _amend(conn, user, row, incoming, rain_mm=None):
    need(row['state'] in OPEN_STATES, '已处理的雨窗需另开复查')
    probes = _coerce_probes(row['probes'] or [None, None, None])
    missing = [i for i, value in enumerate(probes) if not _reading(value)]
    need(missing, '该窗三路已齐，无需补录')
    for index, value in enumerate(incoming):
        if value is None:
            continue
        if index not in missing:
            # 重复抄录原读数可以，改动存档读数须另开复查。
            need(_reading(probes[index]) and abs(probes[index] - value) < 1e-9,
                 '该路已有读数，如需更正请另开复查')
            continue
        probes[index] = value
    need(_complete(probes), '补录后三路读数仍不齐')

    total = row['rain_mm'] if rain_mm is None else rain_mm
    need(0 <= total <= 150, '折算雨量超出窗口量程')

    # 旧的两路初筛分/三路分一并作废；迟到的结果写入时也会被状态守卫丢弃。
    queueing.supersede(conn, row['code'])
    updated = update(conn, weight_windows, row['code'], probes=probes, rain_mm=total,
                     state='待判', **BLANK_SCORES)
    return _queue_review(conn, user, updated)


def amend_window(conn, user, data):
    """把晚到读数补进原窗：作废旧分并排队三路重算，签认等新分。"""
    row = get(conn, weight_windows, data.window_code, lock=True)
    need(row['state'] in OPEN_STATES, '已处理的雨窗需另开复查')
    probes = _coerce_probes(row['probes'] or [None, None, None])
    missing = [i for i, value in enumerate(probes) if not _reading(value)]
    need(missing, '该窗三路已齐，无需补录')

    if data.probes is not None:
        incoming = _coerce_probes(data.probes)
    else:
        incoming = [None, None, None]
    if data.axis is not None or data.value is not None:
        need(data.axis is not None and data.value is not None, '须同时给出路序和晚到读数')
        index = _axis(data.axis)
        need(_reading(data.value), '须录入三路有限读数')
        incoming[index] = data.value
    return _amend(conn, user, row, incoming, data.rain_mm)