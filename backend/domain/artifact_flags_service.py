from core import queueing
from core.queueing import PRELIMINARY, REVIEW, result
from core.records import get, insert, need, scan, update
from domain.weight_windows_model import weight_windows
from domain.artifact_flags_model import artifact_flags

AXES = (0, 1, 2)
OPEN_STATES = ('已登记', '待判')


def _complete(probes):
    return isinstance(probes, list) and len(probes) == 3 and all(
        isinstance(x, (int, float)) and not isinstance(x, bool) for x in probes)


def decompose(conn, user, data):
    """三路齐全走完整复核；缺一路只按同秤历史对应两路另定阈值，出巡查初筛分。"""
    row = get(conn, weight_windows, data.window_code, lock=True)
    need(row['state'] in OPEN_STATES, '已处置的雨窗需另开复查')
    history = [x for x in scan(conn, weight_windows) if x['gauge'] == row['gauge'] and
               x['code'] != row['code'] and x['state'] == '已登记']
    present = [i for i, value in enumerate(row['probes'] or []) if value is not None]
    if _complete(row['probes']):
        axes = list(AXES)
        history = [x for x in history if _complete(x['probes'])]
        mode = REVIEW
    else:
        need(len(present) >= 2, '该窗读数不足两路，无法初筛')
        axes = present
        history = [x for x in history if _complete(x['probes'])
                   and all(x['probes'][i] is not None for i in axes)]
        mode = PRELIMINARY
    need(len(history) >= 30, '至少需要同秤架三十窗基线')
    if mode == REVIEW:
        # 三路复核排上：旧初筛分和旧三路分都作废，签认只认这次新分。
        queueing.supersede(conn, row['code'])
        update(conn, weight_windows, row['code'],
               screening_score=None, screening_limit=None, screening_axes=None,
               screening_token=None, review_score=None, review_limit=None, review_token=None)
    else:
        # 重新初筛只作废旧初筛分；已在跑的三路复核不受影响。
        queueing.supersede(conn, row['code'], PRELIMINARY)
    job = queueing.submit(conn, user, window_code=row['code'], mode=mode, axes=axes,
                          payload={'target': row, 'baseline': history, 'axes': axes})
    return job


def classify_pulse(conn, user, data):
    run = result(conn, user, data.token)
    metrics = run['result']
    need(run['mode'] == REVIEW, '两路初筛分只供巡查，签认须等三路复核分')
    target = get(conn, weight_windows, run['window_code'], lock=True)
    need(target['code'] == run['window_code'], '分析号与观测窗不一致')
    need(target['state'] == '已登记', '观测窗此前已有处置或仍在待判')
    need(data.action in ('保留', '排除'), '选择保留或排除')
    if data.action == '排除':
        need(not target['protected'], '人工保留窗口禁止剔除')
        need(metrics['score'] > metrics['cutoff'], '无足够残差证据剔除')
    row = insert(conn, artifact_flags, code=data.code, window_code=target['code'],
                 score=metrics['score'], limit_value=metrics['cutoff'],
                 action=data.action, token=data.token)
    update(conn, weight_windows, target['code'],
           state='脉冲排除' if data.action == '排除' else '人工保留',
           review_score=metrics['score'], review_limit=metrics['cutoff'],
           review_token=data.token)
    return row
