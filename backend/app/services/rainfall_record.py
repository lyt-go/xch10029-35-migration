"""降雨记录领域服务：录入之后可按原警来源迁移单核验原站小时雨段。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class RainfallRecordService(BaseModuleService):
    MODULE = "rainfall_record"
    ENTITY = "降雨数据"
    OPERATION_TERM = "录入数据"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "记录编号", "监测站点", "关联隐患点", "小时雨量", "日累计雨量", "降雨强度",
        "触发阈值", "记录人", "记录日期", "记录时段", "备注说明",
        "迁移单号", "原警号", "核验状态",
    ]
    REQUIRED_FIELDS = ["监测站点", "小时雨量", "日累计雨量"]
    STATUS_ORDER = ["已记录", "正常降雨", "暴雨预警", "特大暴雨"]
    ACTION_RULES = {"录入数据": "正常降雨", "暴雨警报": "暴雨预警", "特大警报": "特大暴雨", "解除警报": "已记录"}
    NEGATIVE_ACTIONS = []
