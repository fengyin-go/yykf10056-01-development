"""品质检测领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class QualityService(BaseModuleService):
    MODULE = "quality"
    ENTITY = "品质检测"
    OPERATION_TERM = "确认检测"
    ACTION_HOLD = None
    LIST_FIELDS = ["检测日期", "样本编号", "检测项目", "检测结果", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["检测日期", "样本编号", "检测项目"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认检测": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
