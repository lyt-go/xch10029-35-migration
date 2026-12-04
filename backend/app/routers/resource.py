"""统一资源接口：查询、导出、登记和动作按模块 key 分派到领域服务。
注意：跨模块聚合端点（/chain/*, /dashboard/*, /cross/*）必须在动态 /{module} 之前定义，
否则 FastAPI 会将 "chain"/"dashboard"/"cross" 当作 module 参数匹配。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.schemas import ActionPayload, ActionResult, EntryPayload, PageResult
from app.services import service_for, warning_source
from app.store import store

router = APIRouter(prefix="/api", tags=["业务资源"])


def require_service(module: str):
    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


# ═══════════════════════════════════════════════════════════════
# 跨模块聚合查询端点（必须在 /{module} 之前定义）
# ═══════════════════════════════════════════════════════════════

@router.get("/chain/hazard_point/{hazard_point_id}")
def cross_chain(hazard_point_id: str) -> dict[str, Any]:
    """围绕指定隐患点编号，聚合所有关联模块的数据链路。"""
    hp = None
    for row in store.rows("hazard_point"):
        if row.get("隐患点编号") == hazard_point_id:
            hp = row
            break
    if hp is None:
        raise HTTPException(status_code=404, detail=f"隐患点 {hazard_point_id} 不存在")
    chain = store.cross_module_chain(hazard_point_id)
    return {"hazard_point": hp, "related_data": chain}


@router.get("/dashboard/risk")
def risk_dashboard() -> dict[str, Any]:
    """跨模块风险聚合仪表板。"""
    return store.risk_dashboard()


@router.get("/dashboard/hazard-points")
def hazard_points_summary() -> dict[str, Any]:
    """隐患点全局汇总：列出所有隐患点及其关联模块统计。"""
    all_hp = store.rows("hazard_point")
    all_devices = store.rows("monitor_device")
    all_warnings = store.rows("early_warning")
    all_displacement = store.rows("displacement_data")
    all_relocate = store.rows("relocate_record")

    summary = []
    for hp in all_hp:
        hp_id = hp.get("隐患点编号", "")
        device_count = sum(1 for d in all_devices if d.get("关联隐患点") == hp_id)
        disp_count = sum(1 for d in all_displacement if d.get("关联隐患点") == hp_id)
        warning_count = sum(1 for w in all_warnings if w.get("隐患点") == hp_id)
        active_warnings = [
            w for w in all_warnings
            if w.get("隐患点") == hp_id and w.get("status") in ("已发布", "已研判")
        ]
        relocate = next(
            (r for r in all_relocate
             if r.get("隐患点") == hp_id and r.get("status") in ("搬迁中", "待搬迁")),
            None,
        )
        summary.append({
            "id": hp["id"],
            "编号": hp_id,
            "灾害类型": hp.get("灾害类型"),
            "地理位置": hp.get("地理位置"),
            "风险等级": hp.get("风险等级"),
            "状态": hp.get("status"),
            "关联设备数": device_count,
            "位移数据数": disp_count,
            "预警总次数": warning_count,
            "活跃预警数": len(active_warnings),
            "当前搬迁状态": relocate.get("status") if relocate else "无",
            "最高预警等级": active_warnings[0].get("预警等级") if active_warnings else "无",
        })
    return {"total": len(summary), "items": summary}


@router.get("/cross/device-displacement-warning")
def device_to_warning_chain() -> dict[str, Any]:
    """设备 → 位移 → 预警的数据链路聚合。"""
    all_warnings = store.rows("early_warning")
    all_displacement = store.rows("displacement_data")
    all_devices = store.rows("monitor_device")

    chains = []
    for w in all_warnings:
        chain_item: dict[str, Any] = {"warning": w, "trigger_data": None, "device": None}
        source = w.get("触发来源", "")
        data_id = w.get("触发数据ID", 0)
        if isinstance(data_id, str):
            try:
                data_id = int(data_id)
            except ValueError:
                data_id = 0

        if source == "displacement_data" and data_id:
            disp = next((d for d in all_displacement if d["id"] == data_id), None)
            if disp:
                chain_item["trigger_data"] = disp
                device_code = disp.get("关联设备", "")
                device = next((d for d in all_devices if d.get("设备编号") == device_code), None)
                if device:
                    chain_item["device"] = device
        elif source == "rainfall_record" and data_id:
            rain = next((r for r in store.rows("rainfall_record") if r["id"] == data_id), None)
            chain_item["trigger_data"] = rain
        elif source == "site_inspect" and data_id:
            inspect = next((s for s in store.rows("site_inspect") if s["id"] == data_id), None)
            chain_item["trigger_data"] = inspect
        chains.append(chain_item)
    return {"total": len(chains), "chains": chains}


@router.get("/cross/patrol-inspect-plan")
def patrol_to_inspect_to_plan() -> dict[str, Any]:
    """巡查路线 → 现场检查 → 应急方案的数据链路。"""
    all_patrol = store.rows("patrol_route")
    all_inspect = store.rows("site_inspect")
    all_plans = store.rows("emergency_plan")

    chains = []
    for patrol in all_patrol:
        route_name = patrol.get("路线名称", "")
        related_inspects = [s for s in all_inspect if s.get("关联巡查路线") == route_name]
        hp_id = patrol.get("途经隐患点", "")
        related_plans = [p for p in all_plans if p.get("关联隐患点") == hp_id]
        chains.append({
            "patrol_route": patrol,
            "site_inspects": related_inspects,
            "emergency_plans": related_plans,
            "inspect_count": len(related_inspects),
            "plan_count": len(related_plans),
        })
    return {"total": len(chains), "chains": chains}


@router.get("/cross/survey-review-treat")
def survey_to_review_to_treat() -> dict[str, Any]:
    """地质调查 → 专家评审 → 工程治理的数据链路。"""
    all_surveys = store.rows("geology_survey")
    all_reviews = store.rows("expert_review")
    all_treats = store.rows("engineering_treat")

    chains = []
    for survey in all_surveys:
        hp_id = survey.get("关联隐患点", "")
        related_reviews = [r for r in all_reviews if r.get("关联隐患点") == hp_id]
        related_treats = [t for t in all_treats if t.get("关联隐患点") == hp_id]
        if related_reviews or related_treats:
            chains.append({
                "survey": survey,
                "reviews": related_reviews,
                "treatments": related_treats,
                "review_count": len(related_reviews),
                "treat_count": len(related_treats),
            })
    return {"total": len(chains), "chains": chains}


@router.get("/cross/treat-fund")
def treat_to_fund() -> dict[str, Any]:
    """工程治理 → 资金拨付的数据链路。"""
    all_treats = store.rows("engineering_treat")
    all_funds = store.rows("fund_allocate")

    chains = []
    for treat in all_treats:
        treat_id = treat["id"]
        target = f"engineering_treat-{treat_id}"
        related_funds = [f for f in all_funds if f.get("关联工程") == target]
        chains.append({
            "treatment": treat,
            "funds": related_funds,
            "fund_count": len(related_funds),
            "total_allocated": sum(f.get("到账金额", 0) or 0 for f in related_funds),
        })
    return {"total": len(chains), "chains": chains}


@router.get("/cross/warning-drill-education")
def warning_to_drill_to_education() -> dict[str, Any]:
    """预警 → 疏散演练 → 科普宣传的主动防御链路。"""
    all_warnings = store.rows("early_warning")
    all_drills = store.rows("evacuation_drill")
    all_education = store.rows("public_education")

    chains = []
    for w in all_warnings:
        hp_id = w.get("隐患点", "")
        related_drills = [d for d in all_drills if d.get("关联隐患点") == hp_id]
        related_edu = [e for e in all_education if e.get("关联隐患点") == hp_id]
        chains.append({
            "warning": w,
            "drills": related_drills,
            "education": related_edu,
            "drill_count": len(related_drills),
            "education_count": len(related_edu),
        })
    return {"total": len(chains), "chains": chains}


# ═══════════════════════════════════════════════════════════════
# 预警来源版本迁移端点（同样必须在 /{module} 之前定义）
# ═══════════════════════════════════════════════════════════════

def _warning_or_404(warning_no: str) -> dict[str, Any]:
    warning = warning_source.find_warning_by_number(warning_no)
    if warning is None:
        raise HTTPException(status_code=404, detail=f"预警编号 {warning_no} 不存在")
    return warning


def _warning_by_entry(entry_id: Any) -> dict[str, Any]:
    if isinstance(entry_id, int):
        row = store.find("early_warning", entry_id)
        if row is not None:
            return row
    warning = warning_source.find_warning_by_number(str(entry_id))
    if warning is None:
        raise HTTPException(status_code=404, detail=f"预警 {entry_id} 不存在")
    return warning


@router.get("/warning-source/{warning_no}")
def warning_source_history(warning_no: str) -> dict[str, Any]:
    """旧预警详情页回查：旧警次、来源字段、来源版本和核验结论一起返回。"""
    return warning_source.source_history(_warning_or_404(warning_no))


@router.get("/warning-source/{warning_no}/records")
def warning_source_records(warning_no: str) -> dict[str, Any]:
    """通过来源关系读到的同一条既有数据，详情页和降雨核验台共用。"""
    history = warning_source.source_history(_warning_or_404(warning_no))
    return {
        "预警编号": history["预警编号"],
        "来源记录": history["来源记录"],
        "原发来源编号": history["原发来源编号"],
        "来源版本": history["来源版本"],
        "迁移单": history["迁移单"],
    }


@router.post("/warning-source/{warning_no}/confirm")
def warning_confirm(warning_no: str, payload: EntryPayload) -> ActionResult:
    """确认发布：切换期间重复投递只落一份有效结果，暂停/回切后可按原警号续办。"""
    warning = _warning_or_404(warning_no)
    values = payload.values or {}
    entry, message = warning_source.confirm_warning(
        int(warning["id"]),
        source_no=values.get("来源编号"),
        source_version=values.get("来源版本"),
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/warning-source/{warning_no}/confirmations")
def warning_confirmations(warning_no: str) -> dict[str, Any]:
    warning = _warning_or_404(warning_no)
    history = warning_source.source_history(warning)
    return {
        "预警编号": history["预警编号"],
        "有效确认": history["确认"],
        "可继续办理": history["可继续办理"],
        "提示": history["提示"],
    }


@router.post("/warning-source/{warning_no}/versions")
def warning_version_draft(warning_no: str, payload: EntryPayload) -> ActionResult:
    """新草稿提交：作为同一警号的新来源版本追加，对不到原站就落待核。"""
    warning = _warning_or_404(warning_no)
    with store.edit("early_warning"):
        current = store.find("early_warning", warning["id"])
        entry = warning_source.attach_draft(current, payload.values or {})
    return ActionResult(ok=True, message="草稿已登记为新的来源版本", entry=entry)


@router.get("/warning-migration/board")
def warning_migration_board() -> dict[str, Any]:
    """降雨核验工作台：逐张迁移单对照原发与补报，显示实际采用哪一次。"""
    return warning_source.verification_board()


@router.post("/warning-migration/{ticket_no}/verify")
def warning_migration_verify(ticket_no: str, payload: EntryPayload) -> ActionResult:
    """降雨记录接到原警来源迁移单：按原站小时核验并回写关系。"""
    values = payload.values or {}
    rainfall_id = values.get("记录ID", values.get("rainfall_id"))
    ticket, verification, message = warning_source.link_rainfall_to_ticket(
        ticket_no, rainfall_id, values
    )
    ok = ticket is not None
    return ActionResult(
        ok=ok,
        message=message,
        entry={
            "迁移单": ticket,
            "核验": verification,
        } if ok else None,
    )


@router.post("/warning-migration/{ticket_no}/supplement")
def warning_migration_supplement(ticket_no: str, payload: EntryPayload) -> ActionResult:
    """降雨台按迁移单补报 RN：核验落点，原发采用项保持不变。"""
    return warning_migration_verify(ticket_no, payload)


@router.get("/warning-migration/{ticket_no}/segments")
def warning_migration_segments(ticket_no: str) -> dict[str, Any]:
    ticket = warning_source.find_ticket(ticket_no)
    if ticket is None:
        raise HTTPException(status_code=404, detail=f"迁移单 {ticket_no} 不存在")
    warning = warning_source.find_warning_by_number(str(ticket.get("原警号", "") or ""))
    verification = warning_source.verify_source(
        warning_source.ticket_for_warning(warning) or ticket, warning
    )
    return {
        "迁移单号": ticket.get("迁移单号"),
        "迁移状态": ticket.get("status"),
        "原警号": ticket.get("原警号"),
        "来源核验状态": verification["来源核验状态"],
        "已核雨段": verification["已核雨段"],
        "原发来源": verification["原发来源"],
        "补报来源": verification["补报来源"],
        "候选": verification["候选"],
        "可继续办理": verification["可继续办理"],
        "提示": verification["提示"],
    }


@router.post("/warning-confirmation/{entry_id}/actions")
def warning_confirmation_action(entry_id: int, payload: ActionPayload) -> ActionResult:
    """确认单的受理/撤回；撤回只影响当前这一份，不代表可以另开一份有效结果。"""
    entry = store.find("warning_confirmation", entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"预警确认 {entry_id} 不存在")
    if payload.action.strip() == "撤回确认":
        with store.edit("warning_confirmation"):
            entry = store.find("warning_confirmation", entry_id)
            entry["status"] = "已撤回"
            entry["有效"] = False
            entry["pending"] = False
        return ActionResult(ok=True, message="确认已撤回", entry=entry)
    return ActionResult(ok=True, message="预警确认已在受理状态", entry=entry)


@router.get("/early-warning/{warning_no}/history")
def early_warning_history(warning_no: str) -> dict[str, Any]:
    """旧预警详情页：别名端点，便于前端直接按警号取来源关系。"""
    return warning_source.source_history(_warning_or_404(warning_no))


# ═══════════════════════════════════════════════════════════════
# 通用 CRUD 端点（动态 /{module} 路由）
# ═══════════════════════════════════════════════════════════════

@router.get("/{module}", response_model=PageResult[dict])
def list_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, total = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=page, size=size)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/{module}/export")
def export_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> StreamingResponse:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, _ = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=1, size=1_000_000)
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", *service.LIST_FIELDS, "status"])
    for item in items:
        values = [item.get("id"), *(item.get(field, "") for field in service.LIST_FIELDS),
                  item.get("status", "")]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{module}.csv"'},
    )


@router.get("/{module}/{entry_id}", response_model=dict)
def get_entry(module: str, entry_id: int) -> dict[str, Any]:
    service = require_service(module)
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return entry


@router.post("/{module}", response_model=ActionResult)
def create_entry(module: str, payload: EntryPayload) -> ActionResult:
    service = require_service(module)
    entry, missing = service.create_entry(payload.values)
    if missing:
        return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(missing)}")
    return ActionResult(ok=True, message=f"{service.ENTITY}已登记", entry=entry)


@router.post("/{module}/{entry_id}/actions", response_model=ActionResult)
def run_action(module: str, entry_id: int, payload: ActionPayload) -> ActionResult:
    service = require_service(module)
    entry, message = service.run_action(entry_id, payload.action.strip())
    return ActionResult(ok=entry is not None, message=message, entry=entry)