"""产量记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class CropyieldService(BaseModuleService):
    MODULE = "cropyield"
    ENTITY = "产量记录"
    OPERATION_TERM = "记录产量"
    ACTION_HOLD = None
    LIST_FIELDS = ["田块编号", "实收产量", "亩产公斤", "记录日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["田块编号", "实收产量", "亩产公斤"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"记录产量": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
