"""施肥记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class FertilizeService(BaseModuleService):
    MODULE = "fertilize"
    ENTITY = "施肥记录"
    OPERATION_TERM = "确认施肥"
    ACTION_HOLD = None
    LIST_FIELDS = ["施肥日期", "肥料种类", "用量公斤", "施用方式", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["施肥日期", "肥料种类", "用量公斤"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认施肥": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def suggest_quality_check(self, fertilize_id: int) -> dict:
        """施肥执行 → 质检生成：施肥后建议生成土壤肥力检测项。"""
        from app.store import store
        fert = store.find(self.MODULE, fertilize_id)
        if not fert:
            return {"ok": False, "error": f"施肥记录 {fertilize_id} 不存在"}
        qualities = store.rows("quality")
        existing = [q for q in qualities if fert.get("施肥日期", "") in (q.get("登记编号", ""))]
        return {
            "ok": True,
            "fertilize_date": fert.get("施肥日期"),
            "fertilizer_type": fert.get("肥料种类"),
            "amount": fert.get("用量公斤"),
            "check_items": ["氮磷钾含量检测", "土壤酸碱度检测", "有机质含量检测"],
            "existing_quality_count": len(existing),
        }
