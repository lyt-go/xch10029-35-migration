"""原警来源迁移单：一次警次一张单，记录原发来源、目标站点时段与来源版本。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class WarningMigrationService(BaseModuleService):
    MODULE = "warning_migration"
    ENTITY = "来源迁移单"
    OPERATION_TERM = "建立迁移单"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "迁移单号", "原警号", "原来源编号", "新来源编号", "目标站点", "目标时段",
        "迁移状态", "核验状态", "采用来源编号", "经办人", "备注说明",
    ]
    REQUIRED_FIELDS = ["迁移单号", "原警号"]
    STATUS_ORDER = ["待迁移", "迁移中", "已暂停", "已回切", "已完成"]
    ACTION_RULES = {
        "启动迁移": "迁移中",
        "暂停迁移": "已暂停",
        "回切原来源": "已回切",
        "完成迁移": "已完成",
    }
    NEGATIVE_ACTIONS = []


class WarningConfirmationService(BaseModuleService):
    MODULE = "warning_confirmation"
    ENTITY = "预警确认"
    OPERATION_TERM = "受理确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "受理号", "预警编号", "警次编号", "迁移单号", "来源编号", "来源版本",
        "确认结论", "有效", "受理时间", "备注说明",
    ]
    REQUIRED_FIELDS = ["预警编号"]
    STATUS_ORDER = ["已受理", "已撤回"]
    ACTION_RULES = {"受理确认": "已受理", "撤回确认": "已撤回"}
    NEGATIVE_ACTIONS = []
