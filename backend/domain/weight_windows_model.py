from sqlalchemy import Boolean, CheckConstraint, Column, Float, ForeignKey, Integer, JSON, String, Table

from core.db import metadata


weight_windows = Table('weight_windows', metadata,
    Column('code', String(64), primary_key=True),
    Column('gauge', String(160), ForeignKey('roof_gauges.code'), nullable=False),
    Column('probes', JSON, nullable=False),
    Column('rain_mm', Float, nullable=False),
    Column('protected', Boolean, nullable=False),
    Column('state', String(160), nullable=False),
    # 两路初筛只供值班巡查，不参与签认。
    Column('screening_score', Float, nullable=True),
    Column('screening_limit', Float, nullable=True),
    Column('screening_axes', JSON, nullable=True),
    Column('screening_token', String(64), nullable=True),
    # 最近一次完整三路复核分，签认以分析号为准。
    Column('review_score', Float, nullable=True),
    Column('review_limit', Float, nullable=True),
    Column('review_token', String(64), nullable=True),
    CheckConstraint('rain_mm >= 0'),
)
