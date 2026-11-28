from contextlib import contextmanager

from sqlalchemy import MetaData, create_engine

from core.config import DATABASE_URL

metadata = MetaData()
engine = create_engine(DATABASE_URL, pool_pre_ping=True)


def defer(conn, callback):
    """在事务提交后执行副作用（如唤醒 worker）；无事务钩子时立即执行。"""
    hooks = conn.info.get('after_commit')
    if hooks is None:
        callback()
    else:
        hooks.append(callback)


@contextmanager
def transaction():
    with engine.begin() as conn:
        hooks = []
        conn.info['after_commit'] = hooks
        try:
            yield conn
        except BaseException:
            hooks.clear()
            raise
    for callback in hooks:
        try:
            callback()
        except Exception:
            # 提交已经成功，投递失败由 worker 的持久化恢复补偿。
            pass
