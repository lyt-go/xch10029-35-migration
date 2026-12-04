"""预警触发来源的版本化引用。

约定：
- 预警行上的旧字段（触发来源、触发数据ID、采用来源编号…）始终保留，迁移只追加来源版本。
- 来源核验必须对到原站、原小时；对不到就落“待核”，绝不用别处的新雨量顶替。
- 一次警次的确认只留一份有效结果，重复投递返回原受理号。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

WARNING_MODULE = "early_warning"
RAINFALL_MODULE = "rainfall_record"
MIGRATION_MODULE = "warning_migration"
CONFIRM_MODULE = "warning_confirmation"

PAUSED_STATUSES = ("已暂停", "已回切", "已完成")
SEGMENT_FIELDS = (
    "id",
    "记录编号",
    "监测站点",
    "关联隐患点",
    "小时雨量",
    "日累计雨量",
    "降雨强度",
    "记录日期",
    "记录时段",
    "迁移单号",
    "原警号",
    "核验状态",
)


def warning_number(row: dict[str, Any] | None) -> str:
    if not row:
        return ""
    return str(row.get("预警编号") or row.get("原警号") or f"EW-{row.get('id')}")


def rainfall_number(row: dict[str, Any] | None) -> str:
    if not row:
        return ""
    return str(row.get("记录编号") or f"rainfall_record-{row.get('id')}")


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def find_warning_by_number(number: str) -> dict[str, Any] | None:
    wanted = str(number or "").strip()
    if not wanted:
        return None
    matches = [
        row for row in store.rows(WARNING_MODULE)
        if warning_number(row) == wanted or str(row.get("原警号", "")) == wanted
    ]
    if not matches:
        return None
    # 同一警号优先取已迁移的记录，其次取 id 最大的那条。
    return max(matches, key=lambda row: (bool(row.get("迁移单号")), int(row.get("id", 0))))


def find_rainfall_by_number(number: str) -> dict[str, Any] | None:
    wanted = str(number or "").strip()
    if not wanted:
        return None
    for row in store.rows(RAINFALL_MODULE):
        if rainfall_number(row) == wanted or str(row.get("记录编号", "")) == wanted:
            return row
    return None


def find_rainfall_by_id(entry_id: Any) -> dict[str, Any] | None:
    wanted = _as_int(entry_id)
    if wanted is None:
        return None
    return next((row for row in store.rows(RAINFALL_MODULE) if _as_int(row.get("id")) == wanted), None)


def find_ticket(number: str) -> dict[str, Any] | None:
    wanted = str(number or "").strip()
    if not wanted:
        return None
    matches = [
        row for row in store.rows(MIGRATION_MODULE)
        if str(row.get("迁移单号", "")) == wanted or str(row.get("原警号", "")) == wanted
    ]
    if not matches:
        return None
    return max(matches, key=lambda row: int(row.get("id", 0)))


def ticket_for_warning(warning: dict[str, Any] | None) -> dict[str, Any] | None:
    if not warning:
        return None
    ticket_no = str(warning.get("迁移单号", "") or "")
    if ticket_no:
        ticket = find_ticket(ticket_no)
        if ticket:
            return ticket
    return find_ticket(warning_number(warning))


def legacy_source_record(warning: dict[str, Any] | None) -> dict[str, Any] | None:
    if not warning:
        return None
    source = str(warning.get("触发来源", "") or "")
    data_id = warning.get("触发数据ID")
    if source == RAINFALL_MODULE and data_id not in (None, "", 0, "0"):
        return find_rainfall_by_id(data_id)
    return None


def legacy_source_number(warning: dict[str, Any] | None) -> str:
    if not warning:
        return ""
    explicit = str(warning.get("采用来源编号", "") or "")
    if explicit:
        return explicit
    record = legacy_source_record(warning)
    if record:
        return rainfall_number(record)
    source = str(warning.get("触发来源", "") or "")
    data_id = warning.get("触发数据ID")
    if source and data_id not in (None, ""):
        return f"{source}-{data_id}"
    return ""


def resolve_original(
    ticket: dict[str, Any] | None,
    warning: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, str]:
    """原发来源：优先迁移单登记的原来源编号，其次旧触发字段实际采用的 ID。"""
    if ticket:
        number = str(ticket.get("原来源编号", "") or "")
        if number:
            return find_rainfall_by_number(number), number
    record = legacy_source_record(warning)
    if record:
        return record, rainfall_number(record)
    return None, legacy_source_number(warning)


def expected_segment(
    ticket: dict[str, Any] | None,
    warning: dict[str, Any] | None,
    original: dict[str, Any] | None,
) -> tuple[str, str]:
    station = str((ticket or {}).get("目标站点", "") or "")
    period = str((ticket or {}).get("目标时段", "") or "")
    if not station:
        station = str((original or {}).get("监测站点", "") or "")
    if not station and warning:
        station = str(warning.get("监测站点", "") or "")
    if not period:
        period = str((original or {}).get("记录时段", "") or "")
    return station, period


def period_matches(record: dict[str, Any] | None, expected: str) -> bool:
    if not expected:
        return bool(record)
    if not record:
        return False
    period = str(record.get("记录时段", "") or "")
    if period:
        return period == expected
    # 旧数据没有时段字段时只按同一日期兜底，不跨日借用。
    return str(record.get("记录日期", "") or "") == expected[:10]


def segment_of(record: dict[str, Any] | None) -> dict[str, Any] | None:
    if not record:
        return None
    return {field: record.get(field) for field in SEGMENT_FIELDS if field in record}


def _candidate(
    *,
    version: int,
    kind: str,
    number: str,
    record: dict[str, Any] | None,
    station: str,
    period: str,
    adopted: str,
) -> dict[str, Any]:
    same_station = bool(record) and str(record.get("监测站点", "")) == station
    same_period = bool(period_matches(record, period))
    verified = bool(record) and same_station and same_period
    return {
        "版本": version,
        "类别": kind,
        "来源编号": number,
        "来源模块": RAINFALL_MODULE,
        "记录": segment_of(record),
        "已核雨段": segment_of(record) if verified else None,
        "同站": same_station,
        "同时段": same_period,
        "校验": "已核" if verified else "待核",
        "采用": bool(number) and number == adopted,
    }


def _supplement_numbers(ticket: dict[str, Any] | None, original_no: str = "") -> list[str]:
    numbers: list[str] = []
    versions = (ticket or {}).get("来源版本")
    if isinstance(versions, list):
        for item in versions:
            number = str(item.get("来源编号", "") or "")
            if not number or number == original_no:
                continue
            if str(item.get("状态", "")) == "已发出":
                continue
            if number not in numbers:
                numbers.append(number)
    newest = str((ticket or {}).get("新来源编号", "") or "")
    if newest and newest != original_no and newest not in numbers:
        numbers.append(newest)
    return numbers


def verify_source(
    ticket: dict[str, Any] | None,
    warning: dict[str, Any] | None,
) -> dict[str, Any]:
    """按原站小时核验：原发、补报各成候选；采用项永远保留原发。"""
    original, original_no = resolve_original(ticket, warning)
    station, period = expected_segment(ticket, warning, original)
    adopted = (
        str((warning or {}).get("采用来源编号", "") or "")
        or str((ticket or {}).get("采用来源编号", "") or "")
        or original_no
    )
    ticket_status = str((ticket or {}).get("status", "") or "")

    original_check = _candidate(
        version=1,
        kind="原发",
        number=original_no,
        record=original,
        station=station,
        period=period,
        adopted=adopted,
    )
    if original_check["校验"] == "待核":
        original_check["说明"] = (
            f"存量来源对不到同一站点和时段（要求 {station or '未指定站点'} / "
            f"{period or '未指定时段'}），待核"
            if original_no else "存量来源没有可回读的记录，待核"
        )

    candidates: list[dict[str, Any]] = [original_check]
    supplements: list[dict[str, Any]] = []
    for version, number in enumerate(_supplement_numbers(ticket, original_no), start=2):
        record = find_rainfall_by_number(number)
        item = _candidate(
            version=version,
            kind="补报",
            number=number,
            record=record,
            station=station,
            period=period,
            adopted=adopted,
        )
        if item["校验"] == "待核":
            item["说明"] = (
                f"补报 {number} 对不到原站 {station} / 原时段 {period}，只作待核候选，不替代原发"
            )
        else:
            item["说明"] = "补报与原发同站同时段，仅作对照版本，不覆盖已发出的采用项"
        candidates.append(item)
        supplements.append(item)

    primary_supplement = next(
        (item for item in supplements if item["来源编号"] == str((ticket or {}).get("新来源编号", ""))),
        supplements[-1] if supplements else None,
    )
    verified = original_check["校验"] == "已核"
    can_proceed = verified or ticket_status in PAUSED_STATUSES
    if verified:
        hint = f"已核原站小时雨段 {station} {period}，预警确认端可继续办理"
    elif ticket_status in PAUSED_STATUSES:
        hint = f"迁移已{ticket_status}，可按原警号 {warning_number(warning)} 续办或回查原确认"
    else:
        hint = (
            f"存量来源待核（要求原站 {station or '未指定'} / 原时段 {period or '未指定'}），"
            f"不能拿其他点新雨量替代，预警确认暂不能继续"
        )

    return {
        "迁移单号": (ticket or {}).get("迁移单号", ""),
        "原警号": (warning or {}).get("原警号", "") or warning_number(warning),
        "迁移状态": ticket_status,
        "来源核验状态": "已核" if verified else "待核",
        "目标站点": station,
        "目标时段": period,
        "已核雨段": original_check["已核雨段"],
        "原发来源": original_check,
        "补报来源": primary_supplement,
        "候选": candidates,
        "采用来源编号": adopted,
        "可继续办理": can_proceed,
        "提示": hint,
    }


def _verify_non_rain_legacy(warning: dict[str, Any] | None) -> dict[str, Any]:
    """位移、现场检查等旧来源没有站点雨段概念，保留原引用即可续办。"""
    source = str((warning or {}).get("触发来源", "") or "")
    data_id = (warning or {}).get("触发数据ID")
    referenced: dict[str, Any] | None = None
    if source in store.module_names() and data_id is not None:
        referenced = store.find(source, _as_int(data_id) or -1)
    number = legacy_source_number(warning)
    return {
        "迁移单号": "",
        "原警号": warning_number(warning),
        "迁移状态": "未迁移",
        "来源核验状态": "沿用原触发来源" if referenced else "来源记录缺失",
        "沿用旧来源": bool(referenced),
        "目标站点": "",
        "目标时段": "",
        "已核雨段": None,
        "原发来源": {
            "版本": 1,
            "类别": "原发",
            "来源编号": number,
            "来源模块": source,
            "记录": referenced,
            "已核雨段": None,
            "同站": True,
            "同时段": True,
            "校验": "沿用",
            "采用": True,
            "说明": "非降雨来源，无站点小时雨段可核",
        },
        "补报来源": None,
        "候选": [],
        "采用来源编号": number,
        "可继续办理": True,
        "提示": f"旧警次沿用原触发来源 {source}，按原警号 {warning_number(warning)} 可直接办理",
    }


def verify_legacy(warning: dict[str, Any] | None) -> dict[str, Any]:
    """未建迁移单的旧预警：直接按旧触发字段回读，读不到就明确待核。"""
    source = str((warning or {}).get("触发来源", "") or "")
    if source and source != RAINFALL_MODULE:
        return _verify_non_rain_legacy(warning)
    record = legacy_source_record(warning)
    number = legacy_source_number(warning)
    declared_station = str((warning or {}).get("监测站点", "") or "")
    station = declared_station or str((record or {}).get("监测站点", "") or "")
    period = str((record or {}).get("记录时段", "") or "")
    same_station = bool(record) and (not declared_station or str(record.get("监测站点", "")) == declared_station)
    candidate = _candidate(
        version=1,
        kind="原发",
        number=number,
        record=record,
        station=station,
        period=period,
        adopted=number,
    )
    candidate["同站"] = same_station
    if record is None:
        candidate["校验"] = "待核"
        candidate["已核雨段"] = None
    elif not same_station:
        candidate["校验"] = "待核"
        candidate["已核雨段"] = None
        candidate["说明"] = f"存量来源对不到同一站点（要求 {declared_station}），待核"
    resolved = candidate["校验"] == "已核"
    return {
        "迁移单号": "",
        "原警号": warning_number(warning),
        "迁移状态": "未迁移",
        "来源核验状态": "沿用旧来源" if resolved else "待核",
        "沿用旧来源": resolved,
        "目标站点": station,
        "目标时段": period,
        "已核雨段": candidate["已核雨段"] if resolved else None,
        "原发来源": candidate,
        "补报来源": None,
        "候选": [candidate] if number else [],
        "采用来源编号": number,
        "可继续办理": resolved,
        "提示": (
            "未迁移的旧警次沿用原触发字段，可直接办理"
            if resolved else "存量来源没有可回读的同站记录，明确待核，不能拿其他点雨量替代"
        ),
    }


def _effective_confirmation(warning_no: str) -> dict[str, Any] | None:
    if not warning_no:
        return None
    matches = [
        row for row in store.rows(CONFIRM_MODULE)
        if str(row.get("预警编号", "")) == warning_no and bool(row.get("有效"))
    ]
    if not matches:
        return None
    return max(matches, key=lambda row: int(row.get("id", 0)))


def _confirmation_view(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        "受理号": row.get("受理号"),
        "预警编号": row.get("预警编号"),
        "迁移单号": row.get("迁移单号"),
        "来源编号": row.get("来源编号"),
        "来源版本": row.get("来源版本"),
        "确认结论": row.get("确认结论"),
        "有效": bool(row.get("有效")),
        "受理时间": row.get("受理时间"),
        "status": row.get("status"),
    }


def merge_versions(
    warning: dict[str, Any] | None,
    ticket: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """旧字段、草稿提交和迁移单补报合成的来源版本，全部保留。"""
    versions: list[dict[str, Any]] = []
    raw = (warning or {}).get("来源版本")
    if isinstance(raw, list):
        versions.extend(dict(item) for item in raw if isinstance(item, dict))
    if not versions and warning and (warning.get("触发来源") or legacy_source_number(warning)):
        versions.append({
            "版本": 1,
            "来源编号": legacy_source_number(warning),
            "来源模块": warning.get("触发来源", ""),
            "旧触发来源": warning.get("触发来源", ""),
            "旧触发数据ID": warning.get("触发数据ID"),
            "状态": "已发出",
            "采用": True,
            "说明": "由旧触发字段回读",
        })
    raw_ticket = (ticket or {}).get("来源版本")
    if isinstance(raw_ticket, list):
        for item in raw_ticket:
            if not isinstance(item, dict):
                continue
            number = str(item.get("来源编号", "") or "")
            if not number:
                continue
            existing = next(
                (old for old in versions if str(old.get("来源编号", "")) == number),
                None,
            )
            if existing is None:
                versions.append(dict(item))
                continue
            for key, value in item.items():
                if value not in (None, ""):
                    existing[key] = value
    newest = str((ticket or {}).get("新来源编号", "") or "")
    if newest and not any(str(item.get("来源编号", "")) == newest for item in versions):
        versions.append({
            "版本": max([int(item.get("版本", 1)) for item in versions], default=1) + 1,
            "来源编号": newest,
            "来源模块": RAINFALL_MODULE,
            "状态": "补报",
            "采用": False,
            "迁移单号": ticket.get("迁移单号"),
        })
    return versions


def apply_verification_flags(
    versions: list[dict[str, Any]],
    verification: dict[str, Any],
) -> list[dict[str, Any]]:
    adopted = str(verification.get("采用来源编号", "") or "")
    checks = {
        str(item.get("来源编号", "")): item
        for item in verification.get("候选", [])
    }
    for item in versions:
        number = str(item.get("来源编号", ""))
        item["采用"] = bool(number) and number == adopted
        if number in checks:
            item["校验"] = checks[number].get("校验")
            item["已核雨段"] = checks[number].get("已核雨段")
            if item.get("状态") in ("补报", "待补报", ""):
                item["状态"] = "补报已核" if checks[number].get("校验") == "已核" else "补报待核"
    return versions


def source_history(warning: dict[str, Any]) -> dict[str, Any]:
    """旧预警详情页与降雨核验工作台共用的来源关系视图。"""
    number = warning_number(warning)
    ticket = ticket_for_warning(warning)
    verification = verify_source(ticket, warning) if ticket else verify_legacy(warning)
    versions = apply_verification_flags(merge_versions(warning, ticket), verification)
    confirmation = _effective_confirmation(number)
    original, original_no = resolve_original(ticket, warning)
    adopted = str(verification.get("采用来源编号", "") or "")
    adopted_version = next(
        (item.get("版本", 1) for item in versions if str(item.get("来源编号", "")) == adopted),
        1,
    )
    return {
        "预警": warning,
        "预警编号": number,
        "警次编号": warning.get("警次编号") or number,
        "旧警次": {
            "id": warning.get("id"),
            "预警编号": number,
            "警次编号": warning.get("警次编号") or number,
            "触发来源": warning.get("触发来源"),
            "触发数据ID": warning.get("触发数据ID"),
            "采用来源编号": warning.get("采用来源编号") or legacy_source_number(warning),
            "采用来源版本": warning.get("采用来源版本"),
            "迁移单号": warning.get("迁移单号") or (ticket or {}).get("迁移单号"),
            "status": warning.get("status"),
        },
        "旧来源字段": {
            "触发来源": warning.get("触发来源"),
            "触发数据ID": warning.get("触发数据ID"),
            "采用来源编号": warning.get("采用来源编号"),
            "采用来源版本": warning.get("采用来源版本"),
            "来源核验状态": warning.get("来源核验状态"),
        },
        "来源版本": versions,
        "当前采用": {
            "来源编号": adopted,
            "版本": adopted_version,
        },
        "来源记录": segment_of(original),
        "原发来源编号": original_no,
        "迁移单": ticket,
        "核验": verification,
        "确认": _confirmation_view(confirmation),
        "可继续办理": verification.get("可继续办理", True),
        "提示": verification.get("提示", ""),
    }


def _link_rainfall(
    ticket_no: str,
    rainfall_id: Any = None,
    values: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str]:
    """降雨记录接到原警来源迁移单：按原站小时核验并回写关系，不更动采用项。"""
    values = values or {}
    ticket = find_ticket(ticket_no or values.get("迁移单号", ""))
    if ticket is None:
        return None, None, f"迁移单 {ticket_no or values.get('迁移单号', '')} 不存在"
    warning = find_warning_by_number(str(ticket.get("原警号", "") or ""))
    record = find_rainfall_by_id(rainfall_id) if rainfall_id is not None else None
    if record is None:
        number = str(values.get("记录编号", "") or "")
        record = find_rainfall_by_number(number) if number else None
    if record is None:
        station = str(values.get("监测站点", "") or "")
        hourly = str(values.get("小时雨量", "") or "")
        daily = str(values.get("日累计雨量", "") or "")
        if not (station and hourly and daily):
            return None, ticket, "降雨记录不存在，补报需提供监测站点、小时雨量和日累计雨量"
        with store.edit(RAINFALL_MODULE):
            rows = store.rows(RAINFALL_MODULE)
            entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            record = {
                "id": entry_id,
                "status": "已记录",
                "pending": False,
                "abnormal": False,
                "记录编号": str(values.get("记录编号", "") or f"RN-{entry_id}"),
                "监测站点": station,
                "关联隐患点": str(values.get("关联隐患点", "") or ""),
                "小时雨量": hourly,
                "日累计雨量": daily,
                "降雨强度": str(values.get("降雨强度", "") or ""),
                "触发阈值": str(values.get("触发阈值", "") or ""),
                "记录人": str(values.get("记录人", "") or ""),
                "记录日期": str(values.get("记录日期", "") or ""),
                "记录时段": str(values.get("记录时段", "") or ""),
                "备注说明": str(values.get("备注说明", "") or "降雨台按迁移单补报"),
            }
            rows.append(record)
            record = next(row for row in store.rows(RAINFALL_MODULE) if row["id"] == entry_id)

    original, _ = resolve_original(ticket, warning)
    station, period = expected_segment(ticket, warning, original)
    same_station = str(record.get("监测站点", "")) == station
    same_period = period_matches(record, period)
    verified = same_station and same_period
    record_no = rainfall_number(record)
    record_status = "已核" if verified else "待核"

    with store.edit(RAINFALL_MODULE):
        target = find_rainfall_by_id(record.get("id"))
        if target is not None:
            target["记录编号"] = target.get("记录编号") or record_no
            target["迁移单号"] = ticket.get("迁移单号")
            target["原警号"] = ticket.get("原警号")
            target["核验状态"] = record_status
            record_no = rainfall_number(target)

    with store.edit(MIGRATION_MODULE):
        current = find_ticket(ticket.get("迁移单号", ""))
        if current is None:
            return None, None, "迁移单已归档"
        versions = current.get("来源版本")
        if not isinstance(versions, list):
            versions = []
        existing = next(
            (item for item in versions if str(item.get("来源编号", "")) == record_no),
            None,
        )
        payload = {
            "来源编号": record_no,
            "来源模块": RAINFALL_MODULE,
            "状态": "补报已核" if verified else "补报待核",
            "校验": record_status,
            "采用": False,
            "站点": record.get("监测站点"),
            "时段": record.get("记录时段"),
            "记录": segment_of(find_rainfall_by_number(record_no) or record),
            "迁移单号": current.get("迁移单号"),
        }
        if existing is None:
            payload["版本"] = max(
                [int(item.get("版本", 1)) for item in versions], default=1
            ) + 1
            versions.append(payload)
        else:
            existing.update(payload)
        current["来源版本"] = versions
        current["核验状态"] = record_status
        current["最近核验"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if verified and not current.get("新来源编号"):
            current["新来源编号"] = record_no
        ticket = dict(current)

    verification = verify_source(ticket, warning)
    if warning:
        with store.edit(WARNING_MODULE):
            current_warning = store.find(WARNING_MODULE, warning.get("id"))
            if current_warning is not None:
                current_warning["来源核验状态"] = verification["来源核验状态"]
                current_warning["可继续办理"] = verification["可继续办理"]
                current_warning["最近核验"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    message = (
        f"迁移单 {ticket.get('迁移单号')} 已按原站 {station} / {period} 核验 {record_no}（{record_status}）；"
        f"已核雨段：{(verification['已核雨段'] or {}).get('记录编号') or '无'} "
        f"{(verification['已核雨段'] or {}).get('小时雨量') or ''}；"
        f"预警确认端{'可继续办理' if verification['可继续办理'] else '暂不能继续办理（待核）'}"
    )
    return ticket, verification, message


def link_rainfall_to_ticket(
    ticket_no: str,
    rainfall_id: Any = None,
    values: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str]:
    return _link_rainfall(ticket_no, rainfall_id, values)


def attach_draft(
    warning: dict[str, Any],
    values: dict[str, Any],
    ticket: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """新草稿作为同一警号的新来源版本追加；对不到原站就落待核。"""
    ticket = ticket or ticket_for_warning(warning) or find_ticket(
        str(values.get("迁移单号", "") or "")
    )
    number = str(
        values.get("采用来源编号", "")
        or values.get("记录编号", "")
        or ""
    )
    data_id = values.get("触发数据ID")
    record = None
    if values.get("触发来源") == RAINFALL_MODULE:
        record = find_rainfall_by_id(data_id)
    if record is None and number:
        record = find_rainfall_by_number(number)
    if record is not None and not number:
        number = rainfall_number(record)
    original, _ = resolve_original(ticket, warning)
    station, period = expected_segment(ticket, warning, original)
    matched = (
        bool(record)
        and str(record.get("监测站点", "")) == station
        and period_matches(record, period)
    )
    versions = merge_versions(warning, ticket)
    next_version = max([int(item.get("版本", 1)) for item in versions], default=1) + 1
    draft = {
        "版本": next_version,
        "来源编号": number,
        "来源模块": values.get("触发来源") or RAINFALL_MODULE,
        "旧触发来源": values.get("触发来源"),
        "旧触发数据ID": data_id,
        "状态": "草稿已核" if matched else "草稿待核",
        "校验": "已核" if matched else "待核",
        "采用": False,
        "迁移单号": (ticket or {}).get("迁移单号") or values.get("迁移单号"),
        "草稿提交": {
            field: values.get(field)
            for field in (
                "预警编号", "警次编号", "触发来源", "触发数据ID", "采用来源编号",
                "记录编号", "监测站点", "记录日期", "记录时段", "备注说明",
            )
            if values.get(field) not in (None, "")
        },
    }
    versions.append(draft)
    warning["来源版本"] = versions
    warning["草稿核验状态"] = "已核" if matched else "待核"
    warning["最近草稿提交"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # 旧警次、旧来源字段和此前采用的 ID 一律不动。
    return warning


def confirm_warning(
    entry_id: int,
    source_no: str | None = None,
    source_version: int | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """确认发布：先核来源，再原子地只落一份有效结果；重复投递沿用原受理号。"""
    warning = store.find(WARNING_MODULE, entry_id)
    if warning is None:
        return None, f"预警信息 {entry_id} 不存在或已归档"
    number = warning_number(warning)
    existing = _effective_confirmation(number)
    if existing is None and warning.get("确认受理号"):
        existing = {"受理号": warning.get("确认受理号"), "有效": True}
    if existing is not None:
        with store.edit(WARNING_MODULE):
            current = store.find(WARNING_MODULE, entry_id)
            if current is not None:
                current["确认受理号"] = existing.get("受理号")
                current["确认状态"] = "已受理"
        return store.find(WARNING_MODULE, entry_id) or warning, (
            f"确认请求已受理，沿用原受理号 {existing.get('受理号')}（同一警次只保留一份有效结果）"
        )

    ticket = ticket_for_warning(warning)
    verification = verify_source(ticket, warning) if ticket else verify_legacy(warning)
    if not verification.get("可继续办理", False):
        return None, (
            f"来源核验待核（{verification.get('提示', '')}），暂不能确认；"
            f"可按原警号 {number} 回查或等待原站小时核验"
        )

    adopted = str(verification.get("采用来源编号", "") or "")
    requested = str(source_no or "").strip()
    adopt_no = adopted or requested or str((ticket or {}).get("采用来源编号", "") or "")
    requested_version = int(source_version or 0)
    versions = merge_versions(warning, ticket)
    adopt_version = requested_version or next(
        (int(item.get("版本", 1)) for item in versions
         if str(item.get("来源编号", "")) == adopt_no),
        1,
    )

    created: dict[str, Any] | None = None
    reused = False
    with store.edit(CONFIRM_MODULE):
        rows = store.rows(CONFIRM_MODULE)
        duplicate = next(
            (row for row in rows
             if str(row.get("预警编号", "")) == number and bool(row.get("有效"))),
            None,
        )
        if duplicate is not None:
            created = dict(duplicate)
            reused = True
        else:
            entry_id_new = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            ticket_no = str((ticket or {}).get("迁移单号", "") or warning.get("迁移单号", "") or "")
            entry = {
                "id": entry_id_new,
                "受理号": f"CF-{ticket_no or 'LEGACY'}-{entry_id_new:02d}",
                "预警编号": number,
                "警次编号": warning.get("警次编号") or number,
                "迁移单号": ticket_no,
                "来源编号": adopt_no,
                "来源版本": adopt_version,
                "确认结论": "确认发布",
                "有效": True,
                "受理时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "备注说明": "切换期间受理的确认，只保留这一份有效结果",
                "status": "已受理",
                "pending": False,
                "abnormal": False,
            }
            rows.append(entry)
            created = dict(entry)

    with store.edit(WARNING_MODULE):
        current = store.find(WARNING_MODULE, entry_id)
        if current is not None:
            if not current.get("确认受理号"):
                current["确认受理号"] = (created or {}).get("受理号")
            current["确认状态"] = "已受理"
            if not current.get("采用来源编号") and adopt_no:
                current["采用来源编号"] = adopt_no
            if not current.get("采用来源版本"):
                current["采用来源版本"] = adopt_version
            current["来源核验状态"] = verification.get("来源核验状态", "")
            current["可继续办理"] = verification.get("可继续办理", True)
            current.setdefault("迁移单号", (ticket or {}).get("迁移单号", ""))
            current["status"] = "已发布"
            current["pending"] = False
            warning = current

    if reused:
        message = (
            f"确认请求已受理，沿用原受理号 {(created or {}).get('受理号')}"
            f"（同一警次只保留一份有效结果）"
        )
    else:
        message = (
            f"确认已受理：{(created or {}).get('受理号')}，"
            f"采用来源 {adopt_no or '旧来源'}（版本 {adopt_version}）"
        )
    return warning, message


def verification_board() -> dict[str, Any]:
    """降雨核验工作台：逐张迁移单对照原发与补报，显示实际采用哪一次。"""
    items: list[dict[str, Any]] = []
    for ticket in store.rows(MIGRATION_MODULE):
        warning = find_warning_by_number(str(ticket.get("原警号", "") or ""))
        if warning:
            verification = verify_source(
                ticket_for_warning(warning) or ticket, warning
            )
            history = source_history(warning)
        else:
            verification = verify_source(ticket, None)
            history = None
        confirmation = _effective_confirmation(warning_number(warning))
        items.append({
            "迁移单": ticket,
            "迁移单号": ticket.get("迁移单号"),
            "迁移状态": ticket.get("status"),
            "原警号": ticket.get("原警号"),
            "预警": warning,
            "预警编号": warning_number(warning),
            "原发来源": verification.get("原发来源"),
            "补报来源": verification.get("补报来源"),
            "候选": verification.get("候选", []),
            "已核雨段": verification.get("已核雨段"),
            "来源核验状态": verification.get("来源核验状态"),
            "采用来源编号": verification.get("采用来源编号"),
            "可继续办理": verification.get("可继续办理"),
            "提示": verification.get("提示"),
            "来源版本": history.get("来源版本", []) if history else [],
            "确认": _confirmation_view(confirmation),
            "旧警次": history.get("旧警次") if history else None,
        })
    return {"total": len(items), "items": items}
