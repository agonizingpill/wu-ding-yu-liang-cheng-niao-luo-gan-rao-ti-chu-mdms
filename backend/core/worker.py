from pathlib import Path
from time import monotonic
from traceback import print_exc

from core.db import transaction
from core.queueing import (PROCESSING, QUEUE, broker, complete, dispatch_pending,
                           load, reject)
from domain.learning import calculate

pulse = Path('/tmp/compute-heartbeat')
SWEEP_SECONDS = 15


def recover():
    """启动时：先把中断遗留的 in-flight 任务放回队列，再按库内 queued 记录补投。"""
    for raw in broker.lrange(PROCESSING, 0, -1):
        with broker.pipeline() as pipe:
            pipe.lpush(QUEUE, raw)
            pipe.lrem(PROCESSING, 1, raw)
            pipe.execute()
    dispatch_pending()


def run(token):
    # 读完任务即提交事务；耗时的分解计算放在事务外，避免长时间持锁。
    with transaction() as conn:
        job = load(conn, token)
        if job is None or job['status'] != 'queued':
            return
        payload = job['input']
    try:
        metrics = calculate(payload)
    except ValueError as exc:
        with transaction() as conn:
            reject(conn, token, str(exc))
    except Exception:
        print_exc()
        with transaction() as conn:
            reject(conn, token, '计算失败，请检查输入和 worker 日志')
    else:
        with transaction() as conn:
            complete(conn, token, metrics)


def serve():
    recover()
    last_sweep = monotonic()
    while True:
        broker.ping()
        pulse.touch()
        item = broker.blmove(QUEUE, PROCESSING, timeout=2, src='LEFT', dest='RIGHT')
        if item is not None:
            try:
                run(item)
            finally:
                with broker.pipeline() as pipe:
                    pipe.lrem(PROCESSING, 1, item)
                    pipe.execute()
            pulse.touch()
        if monotonic() - last_sweep >= SWEEP_SECONDS:
            # 周期巡检：补录已落库但投递失败、或 Redis 丢过消息的任务。
            dispatch_pending()
            last_sweep = monotonic()


if __name__ == '__main__':
    serve()
