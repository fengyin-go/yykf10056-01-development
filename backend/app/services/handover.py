"""农技交接领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class HandoverService(BaseModuleService):
    MODULE = "handover"
    ENTITY = "交接单"
    OPERATION_TERM = "完成交接"
    ACTION_HOLD = None
    LIST_FIELDS = ["交出人员", "接班农技", "遗留事项", "接班时刻", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["交出人员", "接班农技", "遗留事项"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"完成交接": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def freeze_incomplete(self) -> dict:
        """农事交接 → 冻结未完成项：列出全模块中待处理或异常条目。"""
        from app.store import store
        module_names = store.module_names()
        incomplete = []
        for name in module_names:
            rows = store.rows(name)
            for r in rows:
                if r.get("pending") or r.get("abnormal"):
                    incomplete.append({
                        "module": name,
                        "id": r["id"],
                        "status": r.get("status"),
                        "pending": r.get("pending"),
                        "abnormal": r.get("abnormal"),
                    })
        return {
            "ok": True,
            "total_incomplete": len(incomplete),
            "items": incomplete,
            "can_handover": len(incomplete) == 0,
            "message": "所有事项已完成，可以交接" if len(incomplete) == 0 else f"还有{len(incomplete)}项待解决，建议冻结后交接",
        }
