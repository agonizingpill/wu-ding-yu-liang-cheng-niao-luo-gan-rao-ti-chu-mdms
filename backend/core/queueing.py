import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from redis import Redis
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    DateTime,
    String,
    Table,
    case,
    select,
    update,
)

from core.config import REDIS_URL
from core.db import defer, metadata, transaction

broker = Redis.from_url(REDIS_URL, decode_responses=True)
QUEUE = 'compute_requests'
PROCESSING = f'{QUEUE}:processing'

PRELIMINARY = '两路初筛'
REVIEW = '三路复核'
QUEUED, READY, REJECTED, SUPERSEDED = 'queued', 'ready', 'rejected', 'superseded'
ACTIVE = (QUEUED, READY)
MODES = (PRELIMINARY, REVIEW)


# 计算任务先落 SQL，Redis 只作唤醒信号。排队中断后仍能按库内任务恢复投递。
compute_jobs = Table('compute_jobs', metadata,
    Column('token', String(64), primary_key=True),
    Column('owner', String(100), nullable=False),
    Column('window_code', String(160), nullable=False),
    Column('mode', String(16), nullable=False),
    Column('axes', JSON, nullable=False),
    Column('input', JSON, nullable=False),
    Column('status', String(16), nullable=False),
    Column('result', JSON, nullable=True),
    Column('detail', String(400), nullable=True),
    Column('created_at', DateTime, nullable=False),
    Column('updated_at', DateTime, nullable=False),
    CheckConstraint("mode in ('两路初筛', '三路复核')"),
    CheckConstraint("status in ('queued', 'ready', 'rejected', 'superseded')"),
)


def _now():
    return datetime.now(timezone.utc)


def submit(conn, user, *, window_code, mode, axes, payload):
    """在当前业务事务里登记计算任务；提交成功后自动唤醒 worker。"""
    token = uuid4().hex
    now = _now()
    conn.execute(compute_jobs.insert().values(
        token=token, owner=user['sub'], window_code=window_code, mode=mode,
        axes=list(axes), input=payload, status=QUEUED, result=None, detail=None,
        created_at=now, updated_at=now))
    defer(conn, lambda: dispatch(token))
    return {'token': token, 'status': QUEUED, 'mode': mode, 'window_code': window_code}


def supersede(conn, window_code, mode=None):
    """作废该窗尚未定案的分数：补录后旧两路分、旧三路分都不能再签认。"""
    query = update(compute_jobs).where(
        compute_jobs.c.window_code == window_code,
        compute_jobs.c.status.in_(ACTIVE))
    if mode is not None:
        query = query.where(compute_jobs.c.mode == mode)
    conn.execute(query.values(status=SUPERSEDED, updated_at=_now()))


def _load(conn, user, token):
    row = conn.execute(select(compute_jobs).where(compute_jobs.c.token == token)).mappings().first()
    if row is None:
        raise HTTPException(404, detail='计算任务不存在或已过期')
    row = dict(row)
    if row['owner'] != user['sub'] and user['role'] != 'reviewer':
        raise HTTPException(403, detail='仅提交人和复核员可查看计算')
    return row


def _public(row):
    return {'status': row['status'], 'mode': row['mode'], 'window_code': row['window_code'],
            'result': row['result'], 'detail': row['detail']}


def view(user, token):
    with transaction() as conn:
        return _public(_load(conn, user, token))


def load(conn, token):
    """worker 读取任务；不存在时返回 None。"""
    row = conn.execute(select(compute_jobs).where(compute_jobs.c.token == token)).mappings().first()
    return dict(row) if row else None


def result(conn, user, token):
    row = _load(conn, user, token)
    if row['status'] == SUPERSEDED:
        raise HTTPException(409, detail='该分析号已失效，请以补录后新出的三路分为准')
    if row['status'] != READY:
        raise HTTPException(409, detail='等待计算完成后再提交')
    return _public(row)


def _active_review(conn, window_code):
    return conn.execute(select(compute_jobs.c.token).where(
        compute_jobs.c.window_code == window_code,
        compute_jobs.c.mode == REVIEW,
        compute_jobs.c.status.in_(ACTIVE)).limit(1)).first() is not None


def _apply_screening(conn, job):
    """两路初筛只补巡查分数，绝不改写待判状态或已有的三路分。"""
    from domain.weight_windows_model import weight_windows

    window = conn.execute(select(weight_windows)
                          .where(weight_windows.c.code == job['window_code'])).mappings().first()
    if window is None:
        return
    window = dict(window)
    if window['state'] not in ('已登记', '待判') or window['review_token']:
        return
    if _active_review(conn, job['window_code']):
        return
    metrics = job['result'] or {}
    conn.execute(update(weight_windows)
        .where(weight_windows.c.code == job['window_code'],
               weight_windows.c.state.in_(('已登记', '待判')),
               weight_windows.c.review_token.is_(None))
        .values(screening_score=metrics.get('score'),
                screening_limit=metrics.get('cutoff'),
                screening_axes=job['axes'], screening_token=job['token']))


def _apply_review(conn, job):
    """完整三路分落窗；补录后的待判窗凭新分回到可签认状态。"""
    from domain.weight_windows_model import weight_windows

    metrics = job['result'] or {}
    conn.execute(update(weight_windows)
        .where(weight_windows.c.code == job['window_code'],
               weight_windows.c.state.in_(('已登记', '待判')))
        .values(review_score=metrics.get('score'), review_limit=metrics.get('cutoff'),
                review_token=job['token'],
                state=case((weight_windows.c.state == '待判', '已登记'),
                           else_=weight_windows.c.state)))


def _lock_window(conn, window_code):
    """与补录等业务操作统一加锁顺序：先锁窗行，再改任务。避免旧分在补录后回写。"""
    from domain.weight_windows_model import weight_windows

    conn.execute(select(weight_windows.c.code)
                 .where(weight_windows.c.code == window_code)
                 .with_for_update()).first()


def complete(conn, token, metrics):
    """仅在任务仍排队时落分；任务已被补录作废时丢弃这次迟到的结果。"""
    job = load(conn, token)
    if job is None:
        return False
    _lock_window(conn, job['window_code'])
    updated = conn.execute(update(compute_jobs)
        .where(compute_jobs.c.token == token,
               compute_jobs.c.status == QUEUED)
        .values(status=READY, result=metrics, detail=None, updated_at=_now()))
    if updated.rowcount != 1:
        return False
    job['status'] = READY
    job['result'] = metrics
    if job['mode'] == PRELIMINARY:
        _apply_screening(conn, job)
    else:
        _apply_review(conn, job)
    return True


def reject(conn, token, detail):
    detail = (detail or '计算失败')[:400]
    updated = conn.execute(update(compute_jobs)
        .where(compute_jobs.c.token == token,
               compute_jobs.c.status == QUEUED)
        .values(status=REJECTED, detail=detail, updated_at=_now()))
    return updated.rowcount == 1


def dispatch(token):
    """提交后唤醒 worker。Redis 不可用时失败无妨，库内任务会由恢复流程补投。"""
    try:
        broker.rpush(QUEUE, token)
    except Exception:
        pass


def token_of(item):
    try:
        payload = json.loads(item)
    except (TypeError, ValueError):
        return item
    return payload.get('token', item) if isinstance(payload, dict) else item


def dispatch_pending():
    """把库内仍在排队的任务补投到 Redis；worker 启动及巡检时调用。"""
    with transaction() as conn:
        pending = [r[0] for r in conn.execute(
            select(compute_jobs.c.token).where(compute_jobs.c.status == QUEUED)).all()]
        if not pending:
            return
    present = {token_of(x) for x in broker.lrange(QUEUE, 0, -1)}
    present |= {token_of(x) for x in broker.lrange(PROCESSING, 0, -1)}
    for token in pending:
        if token not in present:
            broker.rpush(QUEUE, token)
            present.add(token)
