"""作业通知领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class TaskService(BaseModuleService):
    MODULE = "task"
    ENTITY = "作业单"
    OPERATION_TERM = "发送通知"
    ACTION_HOLD = None
    LIST_FIELDS = ["作业日期", "作业类型", "田块编号", "农机编号", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["作业日期", "作业类型", "田块编号"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发送通知": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def match_machine(self, task_id: int) -> dict:
        """任务调度 → 农机调配：根据作业类型匹配农机资源。"""
        from app.store import store
        task = store.find(self.MODULE, task_id)
        if not task:
            return {"ok": False, "error": f"作业单 {task_id} 不存在"}
        machines = store.rows("machine")
        task_type = task.get("作业类型", "")
        matched = [m for m in machines if task_type.casefold() in (m.get("登记编号", "").casefold())]
        available = [m for m in machines if m.get("status") == "已确认" and not m.get("异常标记")]
        return {
            "ok": True,
            "task_type": task_type,
            "field_code": task.get("田块编号"),
            "matched_machines": len(matched),
            "available_machines": len(available),
            "suggested": matched[:3] if matched else available[:3],
        }
