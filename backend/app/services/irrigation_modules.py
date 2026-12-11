"""轮灌排班六个数据模块的通用列表/登记服务。

轮灌排班本身的可办理动作在 ``services/irrigation.py`` 的专用接口里，
这里的服务只负责让通用资源路由能查询、导出这些底表。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.irrigation import (
    CANAL,
    GATE,
    REQUEST,
    ROUND,
    SCHEDULE,
    SLIP,
    find_canal,
    find_round,
    next_code,
    next_id,
    number,
)
from app.store import store


class CanalService(BaseModuleService):
    MODULE = CANAL
    ENTITY = "渠口"
    LIST_FIELDS = ["灌区编号", "灌区名称", "渠口编号", "渠口名称", "设计流量", "可用水量方", "最近调整", "调整原因"]
    REQUIRED_FIELDS = ["灌区编号", "渠口编号", "设计流量", "可用水量方"]
    STATUS_ORDER = ["正常", "降容", "停用"]
    ACTION_RULES = {"停用渠口": "停用", "恢复渠口": "正常"}
    NEGATIVE_ACTIONS = ["停用渠口"]


class RoundService(BaseModuleService):
    MODULE = ROUND
    ENTITY = "轮灌班次"
    LIST_FIELDS = ["班次编号", "轮灌班次", "灌区编号", "渠口编号", "班次日期", "起止时刻", "可用水量方", "审批决定", "审批说明"]
    REQUIRED_FIELDS = ["轮灌班次", "灌区编号", "渠口编号", "班次日期"]
    STATUS_ORDER = ["待开班", "当班", "已结束"]
    ACTION_RULES = {"开班": "当班", "结束班次": "已结束"}
    NEGATIVE_ACTIONS = ["结束班次"]


class RequestService(BaseModuleService):
    MODULE = REQUEST
    ENTITY = "用水申请"
    LIST_FIELDS = [
        "申请编号", "灌区编号", "渠口编号", "轮灌班次", "田块编号", "田块名称",
        "申请水量方", "申请人", "申请时间", "排班编号", "取水联号", "驳回原因",
    ]
    REQUIRED_FIELDS = ["灌区编号", "渠口编号", "轮灌班次", "田块编号", "申请水量方"]
    STATUS_ORDER = ["待排班", "已排班", "已办理", "已转下轮", "已驳回", "已撤回"]
    ACTION_RULES = {"撤回申请": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回申请"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        amount = number(values.get("申请水量方"), default=-1)
        if amount <= 0:
            return None, ["申请水量方必须大于 0"]
        region = str(values.get("灌区编号", "")).strip()
        canal_code = str(values.get("渠口编号", "")).strip()
        label = str(values.get("轮灌班次", "")).strip()
        if find_canal(store.rows(CANAL), region, canal_code) is None:
            return None, ["该灌区编号下没有这个渠口，请核对灌区编号和渠口编号"]
        if find_round(store.rows(ROUND), region, canal_code, label) is None:
            return None, ["该渠口没有这个轮灌班次，请核对班次"]
        rows = store.rows(REQUEST)
        if any(
            str(row.get("灌区编号", "")) == region
            and str(row.get("渠口编号", "")) == canal_code
            and str(row.get("轮灌班次", "")) == label
            and str(row.get("田块编号", "")) == str(values.get("田块编号", ""))
            and row.get("status") in ("待排班", "已排班", "已转下轮")
            for row in rows
        ):
            return None, ["该田块在本渠口本班次已有在办申请，请勿重复提交"]
        entry = {
            "id": next_id(rows),
            "status": "待排班",
            "pending": True,
            "abnormal": False,
            "申请编号": next_code(rows, "申请编号", "REQ"),
            "灌区编号": region,
            "渠口编号": canal_code,
            "轮灌班次": label,
            "田块编号": str(values.get("田块编号", "")).strip(),
            "田块名称": str(values.get("田块名称", "") or "").strip(),
            "申请水量方": str(values.get("申请水量方", "")).strip(),
            "申请人": str(values.get("申请人", "") or "管水员").strip(),
            "申请时间": datetime.now().astimezone().isoformat(timespec="seconds"),
            "排班编号": "",
            "取水联号": "",
            "驳回原因": "",
            "备注说明": str(values.get("备注说明", "") or "").strip(),
        }
        rows.append(entry)
        return entry, []


class ScheduleService(BaseModuleService):
    MODULE = SCHEDULE
    ENTITY = "轮灌安排"
    LIST_FIELDS = [
        "排班编号", "灌区编号", "渠口编号", "轮灌班次", "田块编号", "田块名称",
        "申请编号", "配水量方", "排班时间", "取水联号", "开闸时间", "实放水量方",
        "备注说明",
    ]
    REQUIRED_FIELDS = ["灌区编号", "渠口编号", "轮灌班次", "田块编号"]
    STATUS_ORDER = ["已排定", "已出联", "已开闸", "已转下轮", "已取消"]
    ACTION_RULES = {}
    NEGATIVE_ACTIONS = []


class SlipService(BaseModuleService):
    MODULE = SLIP
    ENTITY = "轮灌取水联"
    LIST_FIELDS = [
        "取水联号", "关联申请", "关联排班", "灌区编号", "渠口编号", "轮灌班次",
        "田块编号", "田块名称", "核定水量方", "开闸时间", "实放水量方",
        "开闸登记编号", "作废原因", "备注说明",
    ]
    REQUIRED_FIELDS = ["关联排班", "田块编号"]
    STATUS_ORDER = ["待开闸", "已开闸", "已作废"]
    ACTION_RULES = {}
    NEGATIVE_ACTIONS = []


class GateService(BaseModuleService):
    MODULE = GATE
    ENTITY = "开闸记录"
    LIST_FIELDS = [
        "开闸登记编号", "取水联号", "关联排班", "关联申请", "灌区编号", "渠口编号",
        "轮灌班次", "田块编号", "田块名称", "开闸时间", "实放量方", "登记人",
        "核对结果", "备注说明",
    ]
    REQUIRED_FIELDS = ["取水联号", "田块编号", "实放量方"]
    STATUS_ORDER = ["已登记", "已纠正"]
    ACTION_RULES = {}
    NEGATIVE_ACTIONS = []
