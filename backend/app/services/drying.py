"""烘干批次领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class DryingService(BaseModuleService):
    MODULE = "drying"
    ENTITY = "烘干批次"
    OPERATION_TERM = "确认批次"
    ACTION_HOLD = None
    LIST_FIELDS = ["批次编号", "进粮日期", "水分率", "烘干温度", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["批次编号", "进粮日期", "水分率"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认批次": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def suggest_moisture_check(self, batch_id: int) -> dict:
        """烘干完成 → 水分质检建议：生成水分检测项。"""
        from app.store import store
        batch = store.find(self.MODULE, batch_id)
        if not batch:
            return {"ok": False, "error": f"烘干批次 {batch_id} 不存在"}
        qualities = store.rows("quality")
        existing = [q for q in qualities if batch.get("批次编号", "") in (q.get("登记编号", ""))]
        return {
            "ok": True,
            "batch_code": batch.get("批次编号"),
            "moisture_rate": batch.get("水分率"),
            "temperature": batch.get("烘干温度"),
            "check_items": ["含水率达标检测", "色泽气味检测", "杂质率检测"],
            "existing_quality_count": len(existing),
        }
