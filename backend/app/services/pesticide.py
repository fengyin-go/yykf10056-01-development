"""植保记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class PesticideService(BaseModuleService):
    MODULE = "pesticide"
    ENTITY = "植保记录"
    OPERATION_TERM = "确认植保"
    ACTION_HOLD = None
    LIST_FIELDS = ["施药日期", "药剂名称", "用量毫升", "防治对象", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["施药日期", "药剂名称", "用量毫升"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认植保": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def suggest_residue_check(self, pesticide_id: int) -> dict:
        """农药喷洒 → 质检生成：喷药后建议生成药残检测项。"""
        from app.store import store
        pest = store.find(self.MODULE, pesticide_id)
        if not pest:
            return {"ok": False, "error": f"植保记录 {pesticide_id} 不存在"}
        qualities = store.rows("quality")
        existing = [q for q in qualities if pest.get("药剂名称", "") in (q.get("登记编号", ""))]
        return {
            "ok": True,
            "spray_date": pest.get("施药日期"),
            "pesticide_name": pest.get("药剂名称"),
            "target": pest.get("防治对象"),
            "check_items": ["农药残留安全检测", "施药量合规检测"],
            "existing_quality_count": len(existing),
        }
