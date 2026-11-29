"""督办关联申请接口：候选督办检索、关联提交/受理、转派与追溯查询。

路由层只做参数校验和转发，候选筛选、唯一性和状态流转全部在
`app.services.rectify_link` 中实现。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services import rectify_link

router = APIRouter(prefix="/api/biz", tags=["督办关联申请"])


class LinkSubmitPayload(BaseModel):
    rectify_order_id: int
    applicant: str | None = None
    note: str | None = None


class LinkAcceptPayload(BaseModel):
    acceptor: str | None = None
    note: str | None = None
    rectify_order_id: int | None = None


class LinkRejectPayload(BaseModel):
    reason: str | None = None
    operator: str | None = None


class LinkWithdrawPayload(BaseModel):
    operator: str | None = None


class OrderTransferPayload(BaseModel):
    to_group: str | None = None
    to_person: str | None = None
    note: str | None = None
    operator: str | None = None


class OrderMergePayload(BaseModel):
    target_order_id: int
    operator: str | None = None


class OrderClosePayload(BaseModel):
    operator: str | None = None


def _require_source(source_id: int) -> None:
    from app.store import store

    if store.find("pollution_src", source_id) is None:
        raise HTTPException(status_code=404, detail=f"污染源/线索 {source_id} 不存在或已归档")


def _require_order(order_id: int) -> None:
    from app.store import store

    if store.find("rectify_order", order_id) is None:
        raise HTTPException(status_code=404, detail=f"督办单 {order_id} 不存在或已归档")


# ============================================================
# 候选督办检索
# ============================================================


@router.get("/pollution-source/{source_id}/candidate-orders")
def candidate_orders(
    source_id: int,
    at: str | None = Query(default=None, description="按发生时刻检索，如 2026-11-28 10:10"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    include_closed: bool = Query(default=True),
) -> dict[str, Any]:
    """从污染源按实际排口与发生时段检索未关闭督办。"""
    _require_source(source_id)
    result = rectify_link.evaluate_candidates(
        source_id, at=at, start=start, end=end, include_closed=include_closed)
    if result is None:
        raise HTTPException(status_code=404, detail=f"污染源/线索 {source_id} 不存在或已归档")
    return result


# ============================================================
# 关联申请
# ============================================================


@router.get("/pollution-source/{source_id}/rectify-links")
def list_source_links(source_id: int, include_history: bool = Query(default=True)) -> dict[str, Any]:
    """列出某污染线索的督办关联，含已驳回/已撤回的历史快照。"""
    _require_source(source_id)
    links = rectify_link.links_for_source(source_id, include_history=include_history)
    active = rectify_link.active_link_for_source(source_id)
    return {
        "pollution_source_id": source_id,
        "items": links,
        "active": rectify_link.public_link(active),
        "total": len(links),
    }


@router.post("/pollution-source/{source_id}/rectify-links")
def submit_source_link(source_id: int, payload: LinkSubmitPayload) -> dict[str, Any]:
    """提交督办关联申请；同一线索至多一条有效关联。"""
    _require_source(source_id)
    link, message, extra = rectify_link.submit_link(
        source_id, payload.rectify_order_id, applicant=payload.applicant, note=payload.note)
    ok = extra.get("code") in ("created", "duplicated")
    return {
        "ok": ok,
        "message": message,
        "entry": rectify_link.public_link(link),
        **extra,
    }


@router.get("/rectify-links/{link_id}")
def get_link(link_id: int) -> dict[str, Any]:
    link = rectify_link.find_link(link_id)
    if link is None:
        raise HTTPException(status_code=404, detail=f"督办关联申请 {link_id} 不存在")
    return rectify_link.public_link(link)


@router.post("/rectify-links/{link_id}/accept")
def accept_link(link_id: int, payload: LinkAcceptPayload) -> dict[str, Any]:
    """督办整改按关联申请受理线索。"""
    link, message = rectify_link.accept_link(
        link_id, acceptor=payload.acceptor, note=payload.note, order_id=payload.rectify_order_id)
    return {"ok": link is not None, "message": message, "entry": rectify_link.public_link(link)}


@router.post("/rectify-links/{link_id}/reject")
def reject_link(link_id: int, payload: LinkRejectPayload) -> dict[str, Any]:
    link, message = rectify_link.reject_link(
        link_id, reason=payload.reason, operator=payload.operator)
    return {"ok": link is not None, "message": message, "entry": rectify_link.public_link(link)}


@router.post("/rectify-links/{link_id}/withdraw")
def withdraw_link(link_id: int, payload: LinkWithdrawPayload) -> dict[str, Any]:
    link, message = rectify_link.withdraw_link(link_id, operator=payload.operator)
    return {"ok": link is not None, "message": message, "entry": rectify_link.public_link(link)}


# ============================================================
# 督办侧：关联、转派、合并与下一位处理人
# ============================================================


@router.get("/rectify-order/{order_id}/context")
def order_context(order_id: int) -> dict[str, Any]:
    """督办侧的线索视角：关联申请、转派情况和下一位处理人。"""
    _require_order(order_id)
    context = rectify_link.order_context(order_id)
    if context is None:
        raise HTTPException(status_code=404, detail=f"督办单 {order_id} 不存在或已归档")
    return context


@router.post("/rectify-order/{order_id}/transfer")
def transfer_order(order_id: int, payload: OrderTransferPayload) -> dict[str, Any]:
    """督办转派给其他经办组，并向原污染口交代由谁继续。"""
    _require_order(order_id)
    order, message = rectify_link.transfer_order(
        order_id,
        to_group=payload.to_group,
        to_person=payload.to_person,
        note=payload.note,
        operator=payload.operator,
    )
    return {"ok": order is not None, "message": message, "entry": order}


@router.post("/rectify-order/{order_id}/merge")
def merge_order(order_id: int, payload: OrderMergePayload) -> dict[str, Any]:
    """督办合并；已有受理关联保留原督办号与排口快照。"""
    _require_order(order_id)
    _require_order(payload.target_order_id)
    order, message = rectify_link.merge_order(
        order_id, payload.target_order_id, operator=payload.operator)
    return {"ok": order is not None, "message": message, "entry": order}


@router.post("/rectify-order/{order_id}/close")
def close_order(order_id: int, payload: OrderClosePayload) -> dict[str, Any]:
    """办结关闭督办；关闭后不再进入候选，历史关联保留原快照。"""
    _require_order(order_id)
    order, message = rectify_link.close_order(order_id, operator=payload.operator)
    return {"ok": order is not None, "message": message, "entry": order}


@router.get("/rectify-order/{order_id}/next-handler")
def order_next_handler(order_id: int) -> dict[str, Any]:
    """沿指定督办查真正的下一位处理人（转派/合并后跟随）。"""
    _require_order(order_id)
    handler = rectify_link.next_handler_for_order(order_id)
    if handler is None:
        raise HTTPException(status_code=404, detail=f"督办单 {order_id} 不存在或已归档")
    return handler


@router.get("/pollution-source/{source_id}/next-handler")
def source_next_handler(source_id: int) -> dict[str, Any]:
    """沿原污染源查真正的下一位处理人。"""
    _require_source(source_id)
    handler = rectify_link.next_handler_for_source(source_id)
    if handler is None:
        raise HTTPException(status_code=404, detail=f"污染源/线索 {source_id} 不存在或已归档")
    return handler
