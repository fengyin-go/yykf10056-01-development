"""轮灌排班领域逻辑：渠口当班余量、申请排班、取水联、实地开闸与班次改配。

数据分六个模块存放，所有跨模块写入共用 ``store.edit_many`` 的同一个事务：

* ``irrigationcanal``    渠口（按 灌区编号 + 渠口编号 唯一识别当班可用水量）
* ``irrigationround``    轮灌班次（一个渠口一个班次一行）
* ``irrigationrequest``  田块用水申请
* ``irrigationschedule`` 已排下的轮灌安排
* ``irrigationslip``     轮灌取水联
* ``irrigationgate``     实地开闸记录（实放量挂回原排班/申请）

关键约束：

1. 余量只按 ``灌区编号 + 渠口编号`` 核算；另一个灌区即使也叫“东渠”，
   也不能拿它的余量来凑数。
2. 排班和开闸都会校验当班已承诺水量，同一渠口当班不会同时放出两笔冲突取水。
3. 开闸按取水联号幂等：答复丢失后重新提交同一张联，只会拿回原开闸记录。
4. 取水联作废后不能再开闸；已开闸的联不能被改配或作废。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from app.store import store

CANAL = "irrigationcanal"
ROUND = "irrigationround"
REQUEST = "irrigationrequest"
SCHEDULE = "irrigationschedule"
SLIP = "irrigationslip"
GATE = "irrigationgate"

ALL_MODULES = [CANAL, ROUND, REQUEST, SCHEDULE, SLIP, GATE]

ACTIVE_SCHEDULE = {"已排定", "已出联", "已开闸"}
OPENABLE_SLIP = {"待开闸"}
EPSILON = 1e-6


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def number(value: Any, default: float = 0.0) -> float:
    try:
        text = str(value).strip().replace("方", "")
        return float(text) if text else default
    except (TypeError, ValueError):
        return default


def quantity(value: float) -> str:
    """把水量写回记录时保持简洁：整数不带小数点。"""
    rounded = round(float(value), 3)
    return str(int(rounded)) if abs(rounded - int(rounded)) < EPSILON else f"{rounded:g}"


def now_text() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def pick(values: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in values and values[key] not in (None, ""):
            return values[key]
    return default


def next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def next_code(rows: list[dict[str, Any]], field: str, prefix: str) -> str:
    today = datetime.now().strftime("%Y%m%d")
    head = f"{prefix}-{today}-"
    used = []
    for row in rows:
        text = str(row.get(field, ""))
        if text.startswith(head) and text[len(head):].isdigit():
            used.append(int(text[len(head):]))
    return f"{head}{max(used, default=0) + 1:04d}"


def sort_key(row: dict[str, Any]) -> tuple[str, int]:
    return (str(row.get("班次日期", "")), int(number(row.get("班次序号"), 0)))


def find_canal(rows: Iterable[dict[str, Any]], region_code: Any, canal_code: Any):
    return next(
        (
            row for row in rows
            if str(row.get("灌区编号", "")) == str(region_code)
            and str(row.get("渠口编号", "")) == str(canal_code)
        ),
        None,
    )


def find_round(rows: Iterable[dict[str, Any]], region_code: Any, canal_code: Any, label: Any):
    return next(
        (
            row for row in rows
            if str(row.get("灌区编号", "")) == str(region_code)
            and str(row.get("渠口编号", "")) == str(canal_code)
            and str(row.get("轮灌班次", "")) == str(label)
        ),
        None,
    )


def find_schedule(rows: Iterable[dict[str, Any]], schedule_code: Any):
    return next((row for row in rows if str(row.get("排班编号", "")) == str(schedule_code)), None)


def find_slip(rows: Iterable[dict[str, Any]], slip_code: Any):
    return next((row for row in rows if str(row.get("取水联号", "")) == str(slip_code)), None)


def find_request(rows: Iterable[dict[str, Any]], request_code: Any):
    return next((row for row in rows if str(row.get("申请编号", "")) == str(request_code)), None)


def find_gate_for_slip(rows: Iterable[dict[str, Any]], slip_code: Any):
    return next(
        (
            row for row in rows
            if str(row.get("取水联号", "")) == str(slip_code)
            and row.get("status") == "已登记"
        ),
        None,
    )


def active_schedules(
    rows: Iterable[dict[str, Any]],
    region_code: Any,
    canal_code: Any,
    label: Any,
    exclude: Iterable[str] = (),
) -> list[dict[str, Any]]:
    excluded = {str(item) for item in exclude}
    return [
        row for row in rows
        if str(row.get("灌区编号", "")) == str(region_code)
        and str(row.get("渠口编号", "")) == str(canal_code)
        and str(row.get("轮灌班次", "")) == str(label)
        and row.get("status") in ACTIVE_SCHEDULE
        and str(row.get("排班编号", "")) not in excluded
    ]


def committed_amount(
    schedules: Iterable[dict[str, Any]],
    region_code: Any,
    canal_code: Any,
    label: Any,
    exclude: Iterable[str] = (),
) -> float:
    return sum(
        number(row.get("配水量方"))
        for row in active_schedules(schedules, region_code, canal_code, label, exclude)
    )


def next_round_of(rows: list[dict[str, Any]], current: dict[str, Any] | None) -> dict[str, Any] | None:
    if not current:
        return None
    same_canal = [
        row for row in rows
        if str(row.get("灌区编号", "")) == str(current.get("灌区编号", ""))
        and str(row.get("渠口编号", "")) == str(current.get("渠口编号", ""))
    ]
    same_canal.sort(key=sort_key)
    current_key = sort_key(current)
    return next((row for row in same_canal if sort_key(row) > current_key), None)


def schedule_summary(row: dict[str, Any] | None) -> dict[str, Any] | None:
    return dict(row) if row else None


def request_summary(row: dict[str, Any] | None) -> dict[str, Any] | None:
    return dict(row) if row else None


def _request_id_by_code(rows: Iterable[dict[str, Any]], code: Any) -> int | None:
    row = find_request(rows, code)
    return int(row.get("id")) if row else None


# ---------------------------------------------------------------------------
# 排班看板
# ---------------------------------------------------------------------------
def board(round_label: str | None = None) -> dict[str, Any]:
    rounds = store.rows(ROUND)
    canals = store.rows(CANAL)
    schedules = store.rows(SCHEDULE)
    slips = store.rows(SLIP)
    requests = store.rows(REQUEST)
    gates = store.rows(GATE)

    labels: list[str] = []
    for row in sorted(rounds, key=sort_key):
        label = str(row.get("轮灌班次", ""))
        if label and label not in labels:
            labels.append(label)
    chosen = round_label or next(
        (str(row.get("轮灌班次")) for row in sorted(rounds, key=sort_key)
         if row.get("status") == "当班"),
        labels[0] if labels else "",
    )

    boards: list[dict[str, Any]] = []
    for canal in canals:
        region_code = canal.get("灌区编号")
        canal_code = canal.get("渠口编号")
        round_row = find_round(rounds, region_code, canal_code, chosen)
        if round_row is None:
            continue
        available = number(canal.get("可用水量方"))
        scheduled = active_schedules(schedules, region_code, canal_code, chosen)
        committed = sum(number(row.get("配水量方")) for row in scheduled)
        remaining = max(0.0, available - committed)

        field_rows = []
        issued = 0.0
        for item in sorted(scheduled, key=lambda row: str(row.get("排班时间", ""))):
            slip = find_slip(slips, item.get("取水联号"))
            gate = find_gate_for_slip(gates, item.get("取水联号")) if slip else None
            if slip and slip.get("status") in ("待开闸", "已开闸"):
                issued += number(slip.get("核定水量方"))
            field_rows.append({
                "排班ID": item.get("id"),
                "排班编号": item.get("排班编号"),
                "田块编号": item.get("田块编号"),
                "田块名称": item.get("田块名称"),
                "申请ID": item.get("申请ID") or _request_id_by_code(requests, item.get("申请编号")),
                "申请编号": item.get("申请编号"),
                "配水量方": number(item.get("配水量方")),
                "排班状态": item.get("status"),
                "取水联号": item.get("取水联号"),
                "取水联状态": slip.get("status") if slip else "",
                "开闸时间": slip.get("开闸时间") if slip else "",
                "实放水量方": (
                    number(slip.get("实放水量方")) if slip and slip.get("实放水量方") not in ("", None)
                    else (number(gate.get("实放量方")) if gate else None)
                ),
            })

        pending = [
            row for row in requests
            if str(row.get("灌区编号", "")) == str(region_code)
            and str(row.get("渠口编号", "")) == str(canal_code)
            and str(row.get("轮灌班次", "")) == str(chosen)
            and row.get("status") == "待排班"
        ]
        pending.sort(key=lambda row: str(row.get("申请时间", "")))
        running = remaining
        acceptable = []
        for item in pending:
            amount = number(item.get("申请水量方"))
            fits = amount <= running + EPSILON and canal.get("status") != "停用"
            acceptable.append({
                "申请ID": item.get("id"),
                "申请编号": item.get("申请编号"),
                "田块编号": item.get("田块编号"),
                "田块名称": item.get("田块名称"),
                "申请水量方": amount,
                "申请人": item.get("申请人"),
                "申请时间": item.get("申请时间"),
                "可受理": fits,
                "说明": (
                    f"可受理，排入后本班剩余 {quantity(max(0, running - amount))} 方"
                    if fits else
                    f"本班已经不能取水：剩余可受理 {quantity(max(0, running))} 方，"
                    f"不足申请 {quantity(amount)} 方，请重新申请下一班"
                ),
            })
            if fits:
                running -= amount

        opened = 0.0
        for gate in gates:
            if (
                str(gate.get("灌区编号", "")) == str(region_code)
                and str(gate.get("渠口编号", "")) == str(canal_code)
                and str(gate.get("轮灌班次", "")) == str(chosen)
                and gate.get("status") == "已登记"
            ):
                opened += number(gate.get("实放量方"))

        boards.append({
            "渠口ID": canal.get("id"),
            "灌区编号": region_code,
            "灌区名称": canal.get("灌区名称"),
            "渠口编号": canal_code,
            "渠口名称": canal.get("渠口名称"),
            "渠口状态": canal.get("status"),
            "轮灌班次": chosen,
            "班次状态": round_row.get("status"),
            "班次ID": round_row.get("id"),
            "设计流量": number(canal.get("设计流量")),
            "可用水量方": available,
            "已排定水量方": committed,
            "已出联水量方": issued,
            "已开闸水量方": opened,
            "剩余可受理水量方": remaining,
            "已排田块": field_rows,
            "仍可受理申请": acceptable,
            "待排申请数": len(pending),
            "审批决定": round_row.get("审批决定", ""),
            "审批时间": round_row.get("审批时间", ""),
            "审批说明": round_row.get("审批说明", ""),
        })

    return {
        "ok": True,
        "round": chosen,
        "rounds": [
            {
                "id": row.get("id"),
                "班次编号": row.get("班次编号"),
                "轮灌班次": row.get("轮灌班次"),
                "灌区编号": row.get("灌区编号"),
                "渠口编号": row.get("渠口编号"),
                "班次日期": row.get("班次日期"),
                "起止时刻": row.get("起止时刻"),
                "status": row.get("status"),
            }
            for row in sorted(rounds, key=sort_key)
        ],
        "boards": boards,
        "message": (
            "同一渠口按灌区编号与渠口编号核算余量，其他同名灌区不参与。"
        ),
    }


# ---------------------------------------------------------------------------
# 取水联 / 开闸
# ---------------------------------------------------------------------------
def _open_locked(
    records: dict[str, list[dict[str, Any]]],
    slip_code: str,
    actual: Any,
    operator: str | None = None,
    field_code: str | None = None,
) -> dict[str, Any]:
    slips = records[SLIP]
    schedules = records[SCHEDULE]
    gates = records[GATE]
    requests = records[REQUEST]
    canals = records[CANAL]

    slip = find_slip(slips, slip_code)
    if slip is None:
        return {"ok": False, "message": f"取水联 {slip_code} 不存在"}
    if field_code and str(slip.get("田块编号", "")) != str(field_code):
        return {
            "ok": False,
            "message": f"取水联 {slip_code} 不属于田块 {field_code}，不能在该田块开闸",
        }

    existing_gate = find_gate_for_slip(gates, slip_code)
    if slip.get("status") == "已开闸" or existing_gate:
        gate = existing_gate or {}
        return {
            "ok": True,
            "duplicate": True,
            "message": (
                f"取水联 {slip_code} 已于 {slip.get('开闸时间')} 开闸，"
                f"实放 {slip.get('实放水量方')} 方，返回原开闸记录，不重复放水"
            ),
            "gate": schedule_summary(gate),
            "slip": schedule_summary(slip),
        }
    if slip.get("status") == "已作废":
        return {
            "ok": False,
            "message": f"取水联 {slip_code} 已作废（{slip.get('作废原因') or '不可用'}），不能开闸",
        }
    if slip.get("status") != "待开闸":
        return {"ok": False, "message": f"取水联 {slip_code} 当前状态为 {slip.get('status')}，不能开闸"}

    schedule = find_schedule(schedules, slip.get("关联排班"))
    if schedule is None:
        return {"ok": False, "message": f"取水联 {slip_code} 关联的排班不存在"}
    if schedule.get("status") not in ("已排定", "已出联"):
        return {
            "ok": False,
            "message": (
                f"原排班 {schedule.get('排班编号')} 当前为 {schedule.get('status')}，"
                "该取水联已不能办理"
            ),
        }

    amount = number(actual)
    if amount <= EPSILON:
        return {"ok": False, "message": "实放量必须大于 0 方"}
    allowed = number(slip.get("核定水量方"))
    if amount - allowed > EPSILON:
        return {
            "ok": False,
            "message": f"实放量 {quantity(amount)} 方超过核定水量 {quantity(allowed)} 方",
        }

    canal = find_canal(canals, slip.get("灌区编号"), slip.get("渠口编号"))
    if canal is None:
        return {"ok": False, "message": "取水联所属渠口不存在，不能开闸"}
    if canal.get("status") == "停用":
        return {"ok": False, "message": f"渠口 {slip.get('渠口编号')} 已停用，不能开闸"}

    others = committed_amount(
        schedules,
        slip.get("灌区编号"),
        slip.get("渠口编号"),
        slip.get("轮灌班次"),
        exclude=[str(slip.get("关联排班", ""))],
    )
    available = number(canal.get("可用水量方"))
    if others + amount - available > EPSILON:
        return {
            "ok": False,
            "message": (
                f"同一渠口当班不能超量放水：可用 {quantity(available)} 方，"
                f"其他已排 {quantity(others)} 方，本次申请放 {quantity(amount)} 方"
            ),
        }

    gate = {
        "id": next_id(gates),
        "status": "已登记",
        "pending": False,
        "abnormal": False,
        "开闸登记编号": next_code(gates, "开闸登记编号", "GATE"),
        "取水联号": slip_code,
        "关联排班": slip.get("关联排班"),
        "关联申请": slip.get("关联申请"),
        "灌区编号": slip.get("灌区编号"),
        "渠口编号": slip.get("渠口编号"),
        "轮灌班次": slip.get("轮灌班次"),
        "田块编号": slip.get("田块编号"),
        "田块名称": slip.get("田块名称"),
        "开闸时间": now_text(),
        "实放量方": quantity(amount),
        "登记人": operator or "管水员",
        "核对结果": "首次开闸",
        "备注说明": "实放量关联原轮灌安排与取水联",
    }
    gates.append(gate)

    slip["status"] = "已开闸"
    slip["pending"] = False
    slip["异常标记"] = False
    slip["开闸时间"] = gate["开闸时间"]
    slip["实放水量方"] = gate["实放量方"]
    slip["开闸登记编号"] = gate["开闸登记编号"]
    slip["登记人"] = gate["登记人"]

    schedule["status"] = "已开闸"
    schedule["pending"] = False
    schedule["异常标记"] = False
    schedule["开闸时间"] = gate["开闸时间"]
    schedule["实放水量方"] = gate["实放量方"]
    schedule["开闸登记编号"] = gate["开闸登记编号"]

    request = find_request(requests, slip.get("关联申请"))
    if request is not None:
        request["status"] = "已办理"
        request["pending"] = False
        request["办理时间"] = gate["开闸时间"]
        request["实放水量方"] = gate["实放量方"]

    return {
        "ok": True,
        "duplicate": False,
        "message": (
            f"取水联 {slip_code} 已开闸，田块 {slip.get('田块编号')} "
            f"实放 {quantity(amount)} 方，登记号 {gate['开闸登记编号']}"
        ),
        "gate": schedule_summary(gate),
        "slip": schedule_summary(slip),
        "schedule": schedule_summary(schedule),
    }


def open_slip(
    slip_code: str,
    actual: Any,
    operator: str | None = None,
    field_code: str | None = None,
) -> dict[str, Any]:
    with store.edit_many(ALL_MODULES) as records:
        return _open_locked(records, slip_code, actual, operator, field_code)


def open_by_request(
    request_id: int,
    actual: Any,
    operator: str | None = None,
) -> dict[str, Any]:
    with store.edit_many(ALL_MODULES) as records:
        request = next((row for row in records[REQUEST] if int(row.get("id", 0)) == int(request_id)), None)
        if request is None:
            return {"ok": False, "message": f"用水申请 {request_id} 不存在"}
        status = request.get("status")
        if status == "已驳回":
            return {
                "ok": False,
                "message": (
                    request.get("驳回原因")
                    or "本班已经不能取水，请重新申请下一班"
                ),
                "request": request_summary(request),
            }
        if status == "待排班":
            canal = find_canal(
                records[CANAL], request.get("灌区编号"), request.get("渠口编号")
            )
            committed = committed_amount(
                records[SCHEDULE],
                request.get("灌区编号"),
                request.get("渠口编号"),
                request.get("轮灌班次"),
            )
            available = number(canal.get("可用水量方")) if canal else 0.0
            amount = number(request.get("申请水量方"))
            if canal is None or amount - max(0.0, available - committed) > EPSILON:
                return {
                    "ok": False,
                    "message": (
                        f"本班已经不能取水：申请 {request.get('申请编号')} 还未排班，"
                        f"渠口当班可用 {quantity(available)} 方、已排定 {quantity(committed)} 方，"
                        f"不足申请 {quantity(amount)} 方，请重新申请下一班"
                    ),
                    "request": request_summary(request),
                }
            return {
                "ok": False,
                "message": f"申请 {request.get('申请编号')} 尚未排班，没有可取水的轮灌取水联",
                "request": request_summary(request),
            }
        if status == "已撤回":
            return {
                "ok": False,
                "message": f"申请 {request.get('申请编号')} 已撤回，不能取水",
                "request": request_summary(request),
            }
        slip_code = request.get("取水联号")
        if not slip_code:
            return {"ok": False, "message": "申请没有关联取水联，不能办理"}
        result = _open_locked(records, str(slip_code), actual, operator, None)
        result["request"] = request_summary(request)
        return result


def void_slip(slip_code: str, reason: str | None = None, operator: str | None = None) -> dict[str, Any]:
    with store.edit_many(ALL_MODULES) as records:
        slip = find_slip(records[SLIP], slip_code)
        if slip is None:
            return {"ok": False, "message": f"取水联 {slip_code} 不存在"}
        if slip.get("status") == "已开闸":
            return {
                "ok": False,
                "message": f"取水联 {slip_code} 已实际开闸放水，不能作废",
            }
        if slip.get("status") == "已作废":
            return {"ok": False, "message": f"取水联 {slip_code} 已经作废"}
        slip["status"] = "已作废"
        slip["pending"] = False
        slip["异常标记"] = True
        slip["作废原因"] = reason or "班次改配"
        slip["作废时间"] = now_text()
        slip["作废人"] = operator or "主管"
        schedule = find_schedule(records[SCHEDULE], slip.get("关联排班"))
        if schedule is not None and schedule.get("status") in ("已排定", "已出联"):
            schedule["status"] = "已取消"
            schedule["pending"] = False
            schedule["异常标记"] = True
            schedule["作废原因"] = slip["作废原因"]
            schedule["作废时间"] = slip["作废时间"]
        return {
            "ok": True,
            "message": f"取水联 {slip_code} 已作废，不能再开闸",
            "slip": schedule_summary(slip),
        }


# ---------------------------------------------------------------------------
# 排班
# ---------------------------------------------------------------------------
def _make_schedule(
    records: dict[str, list[dict[str, Any]]],
    request: dict[str, Any],
    amount: float,
    status: str,
    note: str,
    original_code: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    schedules = records[SCHEDULE]
    slips = records[SLIP]
    schedule_code = next_code(schedules, "排班编号", "SCH")
    slip_code = next_code(slips, "取水联号", "SLIP")
    schedule = {
        "id": next_id(schedules),
        "status": status,
        "pending": status != "已开闸",
        "abnormal": False,
        "排班编号": schedule_code,
        "灌区编号": request.get("灌区编号"),
        "渠口编号": request.get("渠口编号"),
        "轮灌班次": request.get("轮灌班次"),
        "田块编号": request.get("田块编号"),
        "田块名称": request.get("田块名称"),
        "申请编号": request.get("申请编号"),
        "配水量方": quantity(amount),
        "排班时间": now_text(),
        "取水联号": slip_code,
        "原排班编号": original_code,
        "备注说明": note,
    }
    schedules.append(schedule)
    slip = {
        "id": next_id(slips),
        "status": "待开闸",
        "pending": True,
        "abnormal": False,
        "取水联号": slip_code,
        "关联申请": request.get("申请编号"),
        "关联排班": schedule_code,
        "灌区编号": request.get("灌区编号"),
        "渠口编号": request.get("渠口编号"),
        "轮灌班次": request.get("轮灌班次"),
        "田块编号": request.get("田块编号"),
        "田块名称": request.get("田块名称"),
        "核定水量方": quantity(amount),
        "开闸时间": "",
        "实放水量方": "",
        "开闸登记编号": "",
        "作废原因": "",
        "作废时间": "",
        "备注说明": note,
    }
    slips.append(slip)
    return schedule, slip


def _schedule_request_locked(
    records: dict[str, list[dict[str, Any]]],
    request: dict[str, Any],
    operator: str | None = None,
) -> dict[str, Any]:
    canals = records[CANAL]
    schedules = records[SCHEDULE]
    canal = find_canal(canals, request.get("灌区编号"), request.get("渠口编号"))
    if canal is None:
        return {"ok": False, "message": "申请所属渠口不存在，不能排班"}
    if canal.get("status") == "停用":
        return {"ok": False, "message": f"渠口 {request.get('渠口编号')} 已停用，不能排班"}
    available = number(canal.get("可用水量方"))
    committed = committed_amount(
        schedules, request.get("灌区编号"), request.get("渠口编号"), request.get("轮灌班次")
    )
    amount = number(request.get("申请水量方"))
    if committed + amount - available > EPSILON:
        return {
            "ok": False,
            "message": (
                f"本班剩余可受理水量不足：渠口可用 {quantity(available)} 方，"
                f"已排定 {quantity(committed)} 方，申请 {quantity(amount)} 方"
            ),
            "remaining": max(0.0, available - committed),
        }

    schedule, slip = _make_schedule(
        records,
        request,
        amount,
        "已出联",
        f"{operator or '主管'}排班出联",
    )
    request["status"] = "已排班"
    request["pending"] = True
    request["排班编号"] = schedule["排班编号"]
    request["取水联号"] = slip["取水联号"]
    request["排班时间"] = schedule["排班时间"]
    request["驳回原因"] = ""
    return {
        "ok": True,
        "message": (
            f"申请 {request.get('申请编号')} 已排入 {request.get('轮灌班次')}，"
            f"配水 {quantity(amount)} 方，取水联 {slip['取水联号']}"
        ),
        "request": request_summary(request),
        "schedule": schedule_summary(schedule),
        "slip": schedule_summary(slip),
    }


def schedule_request(request_id: int, operator: str | None = None) -> dict[str, Any]:
    with store.edit_many(ALL_MODULES) as records:
        request = next((row for row in records[REQUEST] if int(row.get("id", 0)) == int(request_id)), None)
        if request is None:
            return {"ok": False, "message": f"用水申请 {request_id} 不存在"}
        if request.get("status") != "待排班":
            return {
                "ok": False,
                "message": (
                    f"申请 {request.get('申请编号')} 当前为 {request.get('status')}，不能排班"
                ),
                "request": request_summary(request),
            }
        result = _schedule_request_locked(records, request, operator)
        if result.get("ok"):
            result["board"] = None
        return result


# ---------------------------------------------------------------------------
# 延期 / 班次改配
# ---------------------------------------------------------------------------
def _prepare_next_round(
    records: dict[str, list[dict[str, Any]]],
    request: dict[str, Any],
    amount: float,
) -> tuple[dict[str, Any] | None, str]:
    """校验下一班余量，返回下一班次行。"""
    canal = find_canal(records[CANAL], request.get("灌区编号"), request.get("渠口编号"))
    if canal is None:
        return None, "申请所属渠口不存在，不能重排"
    current = find_round(
        records[ROUND], request.get("灌区编号"), request.get("渠口编号"), request.get("轮灌班次")
    )
    following = next_round_of(records[ROUND], current)
    if following is None:
        return None, f"渠口 {request.get('渠口编号')} 没有下一班，无法重排"
    committed = committed_amount(
        records[SCHEDULE],
        request.get("灌区编号"),
        request.get("渠口编号"),
        following.get("轮灌班次"),
    )
    available = number(canal.get("可用水量方"))
    if committed + amount - available > EPSILON:
        return None, (
            f"下一班 {following.get('轮灌班次')} 余量不足：可用 {quantity(available)} 方，"
            f"已排 {quantity(committed)} 方，需重排 {quantity(amount)} 方"
        )
    return following, ""


def delay_schedule(schedule_id: int, reason: str | None = None, operator: str | None = None) -> dict[str, Any]:
    with store.edit_many(ALL_MODULES) as records:
        schedule = next((row for row in records[SCHEDULE] if int(row.get("id", 0)) == int(schedule_id)), None)
        if schedule is None:
            return {"ok": False, "message": f"排班 {schedule_id} 不存在"}
        if schedule.get("status") == "已开闸":
            return {"ok": False, "message": "该排班已实际开闸放水，不能延期"}
        if schedule.get("status") not in ("已排定", "已出联"):
            return {"ok": False, "message": f"排班当前为 {schedule.get('status')}，不能延期"}
        request = find_request(records[REQUEST], schedule.get("申请编号"))
        if request is None:
            return {"ok": False, "message": "排班关联的申请不存在"}
        amount = number(schedule.get("配水量方"))
        following, error = _prepare_next_round(records, request, amount)
        if following is None:
            return {"ok": False, "message": error}

        slip = find_slip(records[SLIP], schedule.get("取水联号"))
        if slip is not None and slip.get("status") == "待开闸":
            slip["status"] = "已作废"
            slip["pending"] = False
            slip["异常标记"] = True
            slip["作废原因"] = reason or "延期至下一班"
            slip["作废时间"] = now_text()
            slip["作废人"] = operator or "主管"
        schedule["status"] = "已转下轮"
        schedule["pending"] = False
        schedule["延期原因"] = reason or "渠口降容，延期至下一班"
        schedule["转下轮班次"] = following.get("轮灌班次")

        request["轮灌班次"] = following.get("轮灌班次")
        request["原排班编号"] = schedule.get("排班编号")
        request["原取水联号"] = schedule.get("取水联号")
        request["status"] = "已转下轮"
        request["pending"] = True
        request["转下轮班次"] = following.get("轮灌班次")
        request["重排说明"] = (
            f"原 {schedule.get('轮灌班次')} 排班 {schedule.get('排班编号')} 已延期，"
            f"改到 {following.get('轮灌班次')} 办理"
        )
        new_schedule, new_slip = _make_schedule(
            records,
            request,
            amount,
            "已出联",
            f"由 {schedule.get('排班编号')} 延期重排",
            original_code=str(schedule.get("排班编号", "")),
        )
        request["排班编号"] = new_schedule["排班编号"]
        request["取水联号"] = new_slip["取水联号"]
        request["转下轮排班"] = new_schedule["排班编号"]
        request["转下轮取水联"] = new_slip["取水联号"]
        return {
            "ok": True,
            "message": (
                f"排班 {schedule.get('排班编号')} 已延期至 {following.get('轮灌班次')}，"
                f"新取水联 {new_slip['取水联号']}（旧联已作废）"
            ),
            "request": request_summary(request),
            "old_schedule": schedule_summary(schedule),
            "next_schedule": schedule_summary(new_schedule),
            "next_slip": schedule_summary(new_slip),
        }


def cancel_schedule(schedule_id: int, reason: str | None = None, operator: str | None = None) -> dict[str, Any]:
    with store.edit_many(ALL_MODULES) as records:
        schedule = next((row for row in records[SCHEDULE] if int(row.get("id", 0)) == int(schedule_id)), None)
        if schedule is None:
            return {"ok": False, "message": f"排班 {schedule_id} 不存在"}
        if schedule.get("status") == "已开闸":
            return {"ok": False, "message": "该排班已实际开闸放水，不能取消"}
        if schedule.get("status") not in ("已排定", "已出联"):
            return {"ok": False, "message": f"排班当前为 {schedule.get('status')}，不能取消"}
        slip = find_slip(records[SLIP], schedule.get("取水联号"))
        if slip is not None and slip.get("status") == "待开闸":
            slip["status"] = "已作废"
            slip["pending"] = False
            slip["异常标记"] = True
            slip["作废原因"] = reason or "排班取消"
            slip["作废时间"] = now_text()
            slip["作废人"] = operator or "主管"
        schedule["status"] = "已取消"
        schedule["pending"] = False
        schedule["异常标记"] = True
        schedule["取消原因"] = reason or "主管取消"
        request = find_request(records[REQUEST], schedule.get("申请编号"))
        if request is not None:
            request["status"] = "已撤回"
            request["pending"] = False
        return {
            "ok": True,
            "message": f"排班 {schedule.get('排班编号')} 已取消，取水联同步作废",
            "schedule": schedule_summary(schedule),
            "slip": schedule_summary(slip),
        }


# ---------------------------------------------------------------------------
# 班次审批：保留原安排 / 转给待受理申请
# ---------------------------------------------------------------------------
def approve_round(
    region_code: Any,
    canal_code: Any,
    round_label: Any,
    decision: str,
    keep_request_code: str | None = None,
    incoming_request_code: str | None = None,
    operator: str | None = None,
) -> dict[str, Any]:
    normalized = str(decision or "").strip()
    if normalized in ("保留", "保留原安排", "keep"):
        mode = "keep"
    elif normalized in ("转给乙", "转给待受理申请", "转给", "transfer"):
        mode = "transfer"
    else:
        return {"ok": False, "message": f"未知审批决定：{decision}"}

    with store.edit_many(ALL_MODULES) as records:
        canals = records[CANAL]
        rounds = records[ROUND]
        requests = records[REQUEST]
        schedules = records[SCHEDULE]
        slips = records[SLIP]

        canal = find_canal(canals, region_code, canal_code)
        if canal is None:
            return {"ok": False, "message": f"渠口 {region_code}/{canal_code} 不存在"}
        round_row = find_round(rounds, region_code, canal_code, round_label)
        if round_row is None:
            return {"ok": False, "message": f"渠口 {canal_code} 没有班次 {round_label}"}

        active_requests = [
            row for row in requests
            if str(row.get("灌区编号", "")) == str(region_code)
            and str(row.get("渠口编号", "")) == str(canal_code)
            and str(row.get("轮灌班次", "")) == str(round_label)
            and row.get("status") == "已排班"
        ]
        active_requests.sort(key=lambda row: str(row.get("排班时间", "")))
        pending_requests = [
            row for row in requests
            if str(row.get("灌区编号", "")) == str(region_code)
            and str(row.get("渠口编号", "")) == str(canal_code)
            and str(row.get("轮灌班次", "")) == str(round_label)
            and row.get("status") == "待排班"
        ]
        pending_requests.sort(key=lambda row: str(row.get("申请时间", "")))

        available = number(canal.get("可用水量方"))
        committed = committed_amount(schedules, region_code, canal_code, round_label)
        remaining = max(0.0, available - committed)

        if mode == "keep":
            rejected: list[dict[str, Any]] = []
            running = remaining
            for item in pending_requests:
                amount = number(item.get("申请水量方"))
                if amount > running + EPSILON:
                    item["status"] = "已驳回"
                    item["pending"] = False
                    item["异常标记"] = False
                    item["驳回原因"] = (
                        f"本班已经不能取水：渠口当班可用 {quantity(available)} 方，"
                        f"已排定 {quantity(committed)} 方，剩余 {quantity(running)} 方，"
                        f"不足申请 {quantity(amount)} 方，请重新申请下一班"
                    )
                    item["驳回时间"] = now_text()
                    rejected.append(request_summary(item))
                else:
                    running -= amount
            round_row["审批决定"] = "保留原安排"
            round_row["审批时间"] = now_text()
            round_row["审批人"] = operator or "主管"
            round_row["审批说明"] = (
                f"保留已排定的 {len(active_requests)} 笔取水；"
                f"{len(rejected)} 笔本班无法受理的申请已驳回"
            )
            return {
                "ok": True,
                "decision": "保留原安排",
                "message": round_row["审批说明"],
                "round": schedule_summary(round_row),
                "kept_requests": [request_summary(row) for row in active_requests],
                "rejected_requests": rejected,
                "remaining": remaining,
            }

        # 转给待受理申请：先确定原安排与转入申请
        keep_request = find_request(requests, keep_request_code) if keep_request_code else None
        if keep_request is None and active_requests:
            keep_request = active_requests[0]
        if keep_request is None:
            return {"ok": False, "message": "本班没有可取消的已排定取水，无法转给其他申请"}
        if keep_request.get("status") != "已排班":
            return {
                "ok": False,
                "message": f"原申请 {keep_request.get('申请编号')} 当前为 {keep_request.get('status')}，不能取消",
            }

        incoming = find_request(requests, incoming_request_code) if incoming_request_code else None
        if incoming is None and pending_requests:
            incoming = pending_requests[0]
        if incoming is None:
            return {"ok": False, "message": "本班没有待受理的申请，无法转入"}
        if incoming.get("status") != "待排班":
            return {
                "ok": False,
                "message": f"转入申请 {incoming.get('申请编号')} 当前为 {incoming.get('status')}，不能排班",
            }
        if (
            str(incoming.get("灌区编号", "")) != str(region_code)
            or str(incoming.get("渠口编号", "")) != str(canal_code)
            or str(incoming.get("轮灌班次", "")) != str(round_label)
        ):
            return {"ok": False, "message": "转入申请不属于本渠口本班次"}

        old_schedule = find_schedule(schedules, keep_request.get("排班编号"))
        if old_schedule is None:
            return {"ok": False, "message": f"原申请 {keep_request.get('申请编号')} 没有已排班记录"}
        old_slip = find_slip(slips, keep_request.get("取水联号"))
        if old_slip is not None and old_slip.get("status") == "已开闸":
            return {
                "ok": False,
                "message": (
                    f"原取水联 {old_slip.get('取水联号')} 已于 {old_slip.get('开闸时间')} "
                    f"实放 {old_slip.get('实放水量方')} 方，不能取消已执行的取水"
                ),
            }
        if old_schedule.get("status") not in ("已排定", "已出联"):
            return {
                "ok": False,
                "message": f"原排班 {old_schedule.get('排班编号')} 当前为 {old_schedule.get('status')}，不能改配",
            }

        keep_amount = number(old_schedule.get("配水量方"))
        incoming_amount = number(incoming.get("申请水量方"))
        remaining_after_release = available - (committed - keep_amount)
        if incoming_amount - remaining_after_release > EPSILON:
            return {
                "ok": False,
                "message": (
                    f"取消原安排后本班仍不足：剩余 {quantity(max(0, remaining_after_release))} 方，"
                    f"转入申请需 {quantity(incoming_amount)} 方"
                ),
            }
        following, error = _prepare_next_round(records, keep_request, keep_amount)
        if following is None:
            return {"ok": False, "message": error}

        # 先作废旧联（未实际执行），再在下一班重排原申请
        if old_slip is not None:
            old_slip["status"] = "已作废"
            old_slip["pending"] = False
            old_slip["异常标记"] = True
            old_slip["作废原因"] = f"班次改配给申请 {incoming.get('申请编号')}"
            old_slip["作废时间"] = now_text()
            old_slip["作废人"] = operator or "主管"
        old_schedule["status"] = "已转下轮"
        old_schedule["pending"] = False
        old_schedule["转下轮班次"] = following.get("轮灌班次")
        old_schedule["改配原因"] = f"本班转给申请 {incoming.get('申请编号')}"

        keep_request["原排班编号"] = old_schedule.get("排班编号")
        keep_request["原取水联号"] = old_schedule.get("取水联号")
        keep_request["轮灌班次"] = following.get("轮灌班次")
        keep_request["status"] = "已转下轮"
        keep_request["pending"] = True
        keep_request["转下轮班次"] = following.get("轮灌班次")
        keep_request["重排说明"] = (
            f"原 {round_label} 的排班 {old_schedule.get('排班编号')} 已作废，"
            f"重排到 {following.get('轮灌班次')}，届时凭新取水联办理"
        )
        new_schedule, new_slip = _make_schedule(
            records,
            keep_request,
            keep_amount,
            "已出联",
            f"班次改配重排，原排班 {old_schedule.get('排班编号')}",
            original_code=str(old_schedule.get("排班编号", "")),
        )
        keep_request["排班编号"] = new_schedule["排班编号"]
        keep_request["取水联号"] = new_slip["取水联号"]
        keep_request["转下轮排班"] = new_schedule["排班编号"]
        keep_request["转下轮取水联"] = new_slip["取水联号"]

        incoming["轮灌班次"] = round_label
        scheduled = _schedule_request_locked(records, incoming, operator)
        if not scheduled.get("ok"):
            # 事务尚未提交，抛出以回滚已经做出的旧联作废等改动
            raise _ApprovalRollback(scheduled.get("message", "转入申请排班失败"))

        round_row["审批决定"] = "转给待受理申请"
        round_row["审批时间"] = now_text()
        round_row["审批人"] = operator or "主管"
        round_row["审批说明"] = (
            f"取消 {keep_request.get('原排班编号')} 未执行的取水，本班转给 "
            f"{incoming.get('申请编号')}；原申请重排至 {following.get('轮灌班次')}"
        )
        return {
            "ok": True,
            "decision": "转给待受理申请",
            "message": round_row["审批说明"],
            "round": schedule_summary(round_row),
            "moved_request": request_summary(keep_request),
            "next_schedule": schedule_summary(new_schedule),
            "next_slip": schedule_summary(new_slip),
            "old_slip": schedule_summary(old_slip),
            "scheduled_request": request_summary(incoming),
            "schedule": scheduled.get("schedule"),
            "slip": scheduled.get("slip"),
        }


class _ApprovalRollback(RuntimeError):
    """内部用：让 edit_many 回滚并保留可读原因。"""


def approve_round_safe(*args: Any, **kwargs: Any) -> dict[str, Any]:
    try:
        return approve_round(*args, **kwargs)
    except _ApprovalRollback as error:
        return {"ok": False, "message": str(error)}


def approve_by_round_id(round_id: int, decision: str, operator: str | None = None) -> dict[str, Any]:
    round_row = next((row for row in store.rows(ROUND) if int(row.get("id", 0)) == int(round_id)), None)
    if round_row is None:
        return {"ok": False, "message": f"班次 {round_id} 不存在"}
    return approve_round_safe(
        round_row.get("灌区编号"),
        round_row.get("渠口编号"),
        round_row.get("轮灌班次"),
        decision,
        operator=operator,
    )


# ---------------------------------------------------------------------------
# 渠口降容
# ---------------------------------------------------------------------------
def set_capacity(
    canal_id: int,
    available: Any,
    reason: str | None = None,
    operator: str | None = None,
) -> dict[str, Any]:
    amount = number(available, default=-1)
    if amount < 0:
        return {"ok": False, "message": "可用水量方必须是不小于 0 的数字"}
    with store.edit_many([CANAL, ROUND]) as records:
        canal = next((row for row in records[CANAL] if int(row.get("id", 0)) == int(canal_id)), None)
        if canal is None:
            return {"ok": False, "message": f"渠口 {canal_id} 不存在"}
        design = number(canal.get("设计流量"))
        canal["可用水量方"] = quantity(amount)
        canal["status"] = "降容" if amount + EPSILON < design else "正常"
        canal["最近调整"] = now_text()
        canal["调整原因"] = reason or "渠口来水变化"
        canal["调整人"] = operator or "主管"
        for round_row in records[ROUND]:
            if (
                str(round_row.get("灌区编号", "")) == str(canal.get("灌区编号", ""))
                and str(round_row.get("渠口编号", "")) == str(canal.get("渠口编号", ""))
                and round_row.get("status") != "已结束"
            ):
                round_row["可用水量方"] = quantity(amount)
        return {
            "ok": True,
            "message": (
                f"渠口 {canal.get('渠口名称')}（{canal.get('灌区编号')}/{canal.get('渠口编号')}）"
                f"当班可用水量调整为 {quantity(amount)} 方"
            ),
            "canal": schedule_summary(canal),
        }


# ---------------------------------------------------------------------------
# 查询：申请全链路 / 田块可取水联
# ---------------------------------------------------------------------------
def request_trace(request_id: int) -> dict[str, Any] | None:
    request = next((row for row in store.rows(REQUEST) if int(row.get("id", 0)) == int(request_id)), None)
    if request is None:
        return None
    schedules = [
        row for row in store.rows(SCHEDULE)
        if str(row.get("申请编号", "")) == str(request.get("申请编号"))
        or str(row.get("排班编号", "")) == str(request.get("原排班编号", ""))
    ]
    slip_codes = {
        str(row.get("取水联号", "")) for row in schedules if row.get("取水联号")
    } | {
        str(request.get("取水联号", "")), str(request.get("原取水联号", ""))
    }
    slips = [
        row for row in store.rows(SLIP)
        if str(row.get("取水联号", "")) in slip_codes
        or str(row.get("关联申请", "")) == str(request.get("申请编号"))
    ]
    gate_codes = {str(row.get("取水联号", "")) for row in slips}
    gates = [
        row for row in store.rows(GATE)
        if str(row.get("取水联号", "")) in gate_codes
        or str(row.get("关联申请", "")) == str(request.get("申请编号"))
    ]
    return {
        "ok": True,
        "request": dict(request),
        "schedules": schedules,
        "slips": slips,
        "gates": gates,
        "rescheduled": bool(request.get("原排班编号") or request.get("转下轮班次")),
        "message": request.get("重排说明") or request.get("驳回原因") or "",
    }


def slip_trace(slip_code: str) -> dict[str, Any] | None:
    slip = find_slip(store.rows(SLIP), slip_code)
    if slip is None:
        return None
    schedule = find_schedule(store.rows(SCHEDULE), slip.get("关联排班"))
    gate = find_gate_for_slip(store.rows(GATE), slip_code)
    request = find_request(store.rows(REQUEST), slip.get("关联申请"))
    return {
        "ok": True,
        "slip": dict(slip),
        "schedule": dict(schedule) if schedule else None,
        "gate": dict(gate) if gate else None,
        "request": dict(request) if request else None,
    }


def field_slips(field_code: str) -> dict[str, Any]:
    slips = [
        row for row in store.rows(SLIP)
        if str(row.get("田块编号", "")) == str(field_code)
    ]
    gates = {
        str(row.get("取水联号", "")): row
        for row in store.rows(GATE)
        if row.get("status") == "已登记"
    }
    return {
        "ok": True,
        "field_code": field_code,
        "slips": [
            {**row, "开闸记录": gates.get(str(row.get("取水联号", "")))}
            for row in slips
        ],
        "可开闸取水联": [
            row.get("取水联号") for row in slips
            if row.get("status") == "待开闸"
        ],
    }
