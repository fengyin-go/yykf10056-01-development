"""轮灌排班 API：排班看板、申请、取水联、实地开闸和班次改配。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services import irrigation

router = APIRouter(prefix="/api/irrigation", tags=["轮灌排班"])


class OpenPayload(BaseModel):
    slip_code: str | None = None
    field_code: str | None = None
    actual_quantity: Any = None
    operator: str | None = None


class RequestOpenPayload(BaseModel):
    request_code: str | None = None
    actual_quantity: Any = None
    operator: str | None = None


class SchedulePayload(BaseModel):
    operator: str | None = None


class DelayPayload(BaseModel):
    schedule_code: str | None = None
    reason: str | None = None
    operator: str | None = None


class CancelPayload(BaseModel):
    schedule_code: str | None = None
    reason: str | None = None
    operator: str | None = None


class ApprovePayload(BaseModel):
    round_id: int | None = None
    region_code: str | None = None
    canal_code: str | None = None
    round_label: str | None = None
    decision: str
    keep_request_code: str | None = None
    incoming_request_code: str | None = None
    operator: str | None = None


class CapacityPayload(BaseModel):
    available_quantity: Any = None
    reason: str | None = None
    operator: str | None = None


@router.get("/board")
def board(round: str | None = Query(default=None)) -> dict[str, Any]:
    """当班排班看板：按灌区 + 渠口展示可用量、已排田块和仍可受理申请。"""
    return irrigation.board(round)


@router.get("/orders")
def all_orders() -> dict[str, Any]:
    """取水联台账：所有联及其开闸/作废状态。"""
    return irrigation.field_slips("")


@router.get("/fields/{field_code}/slips")
def field_slips(field_code: str) -> dict[str, Any]:
    """田块可取水联：管水员到田块办理开闸时先查这一份。"""
    return irrigation.field_slips(field_code)


@router.get("/requests/{request_id}")
def request_trace(request_id: int) -> dict[str, Any]:
    """申请全链路：申请 → 排班（含重排）→ 取水联 → 实际开闸。"""
    result = irrigation.request_trace(request_id)
    if result is None:
        raise HTTPException(404, f"用水申请 {request_id} 不存在")
    return result


@router.post("/requests/{request_id}/open")
def open_by_request(request_id: int, payload: RequestOpenPayload) -> dict[str, Any]:
    """管水员凭乙的申请实际办理开闸。"""
    if payload.actual_quantity in (None, ""):
        raise HTTPException(422, "actual_quantity 必填")
    return irrigation.open_by_request(request_id, payload.actual_quantity, payload.operator)


@router.get("/slips/{slip_code}")
def slip_trace(slip_code: str) -> dict[str, Any]:
    result = irrigation.slip_trace(slip_code)
    if result is None:
        raise HTTPException(404, f"取水联 {slip_code} 不存在")
    return result


@router.post("/slips/{slip_code}/open")
def open_slip(slip_code: str, payload: OpenPayload) -> dict[str, Any]:
    """管水员凭甲的原取水联在田块登记实际开闸；同一联重复提交只回原开闸记录。"""
    if payload.actual_quantity in (None, ""):
        raise HTTPException(422, "actual_quantity 必填")
    return irrigation.open_slip(
        slip_code,
        payload.actual_quantity,
        payload.operator,
        payload.field_code,
    )


@router.post("/slips/{slip_code}/void")
def void_slip(slip_code: str, payload: CancelPayload) -> dict[str, Any]:
    return irrigation.void_slip(slip_code, payload.reason, payload.operator)


@router.post("/requests/{request_id}/schedule")
def schedule_request(request_id: int, payload: SchedulePayload) -> dict[str, Any]:
    """按申请排班并出取水联；水量不足时明确拒绝。"""
    return irrigation.schedule_request(request_id, payload.operator)


def _schedule_id(reference: str) -> int | None:
    """接受排班主键或排班编号，统一换出主键。"""
    text = str(reference).strip()
    for row in irrigation.store.rows(irrigation.SCHEDULE):
        if str(row.get("id")) == text or str(row.get("排班编号")) == text:
            return int(row["id"])
    return None


@router.post("/schedules/{schedule_ref}/delay")
def delay_schedule(schedule_ref: str, payload: DelayPayload) -> dict[str, Any]:
    """把尚未执行的排班延到下一班：旧联作废，原申请可查到重排和下班办理信息。"""
    schedule_id = _schedule_id(schedule_ref)
    if schedule_id is None:
        raise HTTPException(404, f"排班 {schedule_ref} 不存在")
    return irrigation.delay_schedule(schedule_id, payload.reason, payload.operator)


@router.post("/schedules/{schedule_ref}/cancel")
def cancel_schedule(schedule_ref: str, payload: CancelPayload) -> dict[str, Any]:
    """取消尚未执行的排班，同步作废取水联。"""
    schedule_id = _schedule_id(schedule_ref)
    if schedule_id is None:
        raise HTTPException(404, f"排班 {schedule_ref} 不存在")
    return irrigation.cancel_schedule(schedule_id, payload.reason, payload.operator)


@router.post("/rounds/{round_id}/approve")
def approve_round(round_id: int, payload: ApprovePayload) -> dict[str, Any]:
    """主管批准本班：保留原安排，或把未执行的取水转给待受理申请。"""
    return irrigation.approve_by_round_id(round_id, payload.decision, payload.operator)


@router.post("/rounds/approve")
def approve_round_by_codes(payload: ApprovePayload) -> dict[str, Any]:
    if payload.round_id is not None:
        return irrigation.approve_by_round_id(payload.round_id, payload.decision, payload.operator)
    if not (payload.region_code and payload.canal_code and payload.round_label):
        raise HTTPException(422, "请提供 round_id，或 region_code + canal_code + round_label")
    return irrigation.approve_round_safe(
        payload.region_code,
        payload.canal_code,
        payload.round_label,
        payload.decision,
        keep_request_code=payload.keep_request_code,
        incoming_request_code=payload.incoming_request_code,
        operator=payload.operator,
    )


@router.post("/canals/{canal_id}/capacity")
def set_capacity(canal_id: int, payload: CapacityPayload) -> dict[str, Any]:
    """渠口临时降容：只改本灌区本渠口，不涉及其他同名灌区。"""
    if payload.available_quantity in (None, ""):
        raise HTTPException(422, "available_quantity 必填")
    return irrigation.set_capacity(
        canal_id, payload.available_quantity, payload.reason, payload.operator
    )
