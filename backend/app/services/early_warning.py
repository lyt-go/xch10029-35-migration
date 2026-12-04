"""预警发布领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

触发来源按版本迁移：旧字段保留，来源版本只追加；确认发布先核来源、再落一份有效结果。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import warning_source


class EarlyWarningService(BaseModuleService):
    MODULE = "early_warning"
    ENTITY = "预警信息"
    OPERATION_TERM = "分析研判"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "预警编号", "隐患点", "预警等级", "影响范围", "发布范围", "发布人", "发布时间", "备注说明",
        "警次编号", "原警号", "触发来源", "触发数据ID", "采用来源编号", "采用来源版本",
        "迁移单号", "来源核验状态",
    ]
    REQUIRED_FIELDS = ["预警编号", "隐患点", "预警等级"]
    STATUS_ORDER = ["待研判", "已研判", "已发布", "已解除"]
    ACTION_RULES = {"分析研判": "已研判", "确认发布": "已发布", "解除预警": "已解除", "升级预警": "待研判"}
    NEGATIVE_ACTIONS = []

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        number = str(
            values.get("原警号") or values.get("预警编号") or ""
        ).strip()
        existing = warning_source.find_warning_by_number(number)
        if existing is not None and str(values.get("预警编号", "") or number) == warning_source.warning_number(existing):
            # 同一警号的新草稿：追加来源版本，不再开新警次。
            warning_source.attach_draft(existing, values)
            return existing, []
        rows = super()._create_entry(values)
        entry, missing = rows
        if entry is not None:
            entry["警次编号"] = entry.get("警次编号") or entry.get("预警编号")
            entry["原警号"] = entry.get("原警号") or entry.get("预警编号")
            if values.get("监测站点"):
                entry["监测站点"] = values.get("监测站点")
            if entry.get("触发来源") or entry.get("触发数据ID") is not None:
                entry["来源版本"] = warning_source.merge_versions(entry, None)
                verification = warning_source.verify_legacy(entry)
                entry["来源核验状态"] = verification["来源核验状态"]
                entry["可继续办理"] = verification["可继续办理"]
        return rows

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "确认发布":
            return warning_source.confirm_warning(entry_id)
        return super()._run_action(entry_id, action)
