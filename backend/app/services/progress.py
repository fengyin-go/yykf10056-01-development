"""田管进度领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ProgressService(BaseModuleService):
    MODULE = "progress"
    ENTITY = "田管进度"
    OPERATION_TERM = "更新进度"
    ACTION_HOLD = None
    LIST_FIELDS = ["田块编号", "当前阶段", "完成率", "延误天数", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["田块编号", "当前阶段", "完成率"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"更新进度": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def aggregate_all_modules(self) -> dict:
        """进度看板 → 汇总所有模块状态：产出全模块农事看板快照。"""
        from app.store import store
        module_names = store.module_names()
        summary = {}
        total_pending = 0
        total_abnormal = 0
        for name in module_names:
            rows = store.rows(name)
            pending = sum(1 for r in rows if r.get("pending"))
            abnormal = sum(1 for r in rows if r.get("abnormal"))
            total = len(rows)
            summary[name] = {"total": total, "pending": pending, "abnormal": abnormal}
            total_pending += pending
            total_abnormal += abnormal
        return {
            "ok": True,
            "modules": summary,
            "total_modules": len(module_names),
            "total_pending": total_pending,
            "total_abnormal": total_abnormal,
            "health": "良好" if total_abnormal == 0 else "需要关注" if total_abnormal < 5 else "风险警告",
        }
