"""农时编排领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class SeasonService(BaseModuleService):
    MODULE = "season"
    ENTITY = "农时"
    OPERATION_TERM = "确认农时"
    ACTION_HOLD = None
    LIST_FIELDS = ["农时名称", "起止日期", "作物类型", "作业阶段", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["农时名称", "起止日期", "作物类型"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认农时": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
