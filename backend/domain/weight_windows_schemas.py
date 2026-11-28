from typing import Annotated

from pydantic import BaseModel, ConfigDict, FiniteFloat, StringConstraints

class NoteWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    gauge: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    # 三路定长列表，缺报的一路可写 null；也可用 {"0"/"1"/"2": 读数} 指名路序。
    probes: list | dict
    rain_mm: FiniteFloat


class ProtectWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    window_code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    protected: bool


class AmendWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    window_code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    # 晚到读数二选一：整窗三路补录，或单独补某一路。
    probes: list | dict | None = None
    axis: Annotated[str, StringConstraints(strip_whitespace=True, max_length=16)] | None = None
    value: FiniteFloat | None = None
    rain_mm: FiniteFloat | None = None
