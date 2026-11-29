"""督办关联申请领域服务。

排污溯源在发现污染线索后，需要从**本排口**、**覆盖发生时段的未关闭督办**中
检索候选督办，并提交一条督办关联申请。本模块把候选筛选、关联唯一性、
受理、转派和追溯快照集中在这里，路由层不写业务判断。

关键约束（与业务口径一一对应）：

* 只有「本排口 + 覆盖发生时段 + 未关闭」的督办能成为候选；
* 同一污染线索至多存在一条有效（待受理/已受理）的督办关联，重复提交不会
  再并出第二条，也不会被另一张督办作为本次专属事实接收；
* 关联受理时固化当时的督办号、排口和时段快照，后续督办合并仍可追溯；
* 转派中的督办仍要能回答「由谁继续」。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

LINK_PENDING = "待受理"
LINK_ACCEPTED = "已受理"
LINK_REJECTED = "已驳回"
LINK_WITHDRAWN = "已撤回"
VALID_LINK_STATUSES = (LINK_PENDING, LINK_ACCEPTED)

_DATETIME_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M")
_DATE_FORMATS = ("%Y-%m-%d",)

# 关联申请不进入 18 个业务模块的种子表，避免污染模块计数与通用测试；
# 它作为领域内的一等对象单独存放。
_LINKS: list[dict[str, Any]] = []
_SEQ = {"id": 0}
_SEEDED = {"done": False}


def _store():
    from app.store import store

    return store


# ============================================================
# 时间与排口工具
# ============================================================


def parse_datetime(value: Any) -> datetime | None:
    """兼容 `YYYY-MM-DD HH:MM[:SS]`、ISO 与纯日期字符串。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    for fmt in _DATETIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _fmt(value: datetime | None) -> str | None:
    return value.strftime("%Y-%m-%d %H:%M") if value else None


def _window_label(start: datetime | None, end: datetime | None) -> str:
    if not start or not end:
        return "未登记时段"
    if start.date() == end.date():
        return f"{start:%H:%M}–{end:%H:%M}"
    return f"{start:%Y-%m-%d %H:%M}–{end:%Y-%m-%d %H:%M}"


def _outfall_code(entry: dict[str, Any]) -> str:
    return str(entry.get("排口编号") or "").strip()


def _outfall_position(entry: dict[str, Any]) -> str:
    return str(entry.get("排放口位置") or entry.get("排口位置") or "").strip()


def _same_outfall(source: dict[str, Any], order: dict[str, Any]) -> bool:
    """实际排口一致才算同口：优先排口编号，其次排口位置。"""
    src_code, ord_code = _outfall_code(source), _outfall_code(order)
    if src_code and ord_code:
        return src_code == ord_code
    src_pos, ord_pos = _outfall_position(source), _outfall_position(order)
    return bool(src_pos and ord_pos and src_pos == ord_pos)


def outfall_of(source: dict[str, Any]) -> dict[str, Any]:
    return {
        "排口编号": _outfall_code(source) or None,
        "排口名称": source.get("排口名称") or None,
        "排放口位置": _outfall_position(source) or None,
    }


def occurrence_window(source: dict[str, Any]) -> tuple[datetime | None, datetime | None]:
    """线索发生时段：优先显式开始/结束，退化到发生时刻前后 15 分钟。"""
    start = parse_datetime(source.get("发生开始"))
    end = parse_datetime(source.get("发生结束"))
    if start and end:
        return start, end
    at = parse_datetime(source.get("发生时刻"))
    if at:
        return at - timedelta(minutes=15), at + timedelta(minutes=15)
    return start, end


def order_window(order: dict[str, Any]) -> tuple[datetime | None, datetime | None]:
    return parse_datetime(order.get("督办开始")), parse_datetime(order.get("督办结束"))


def covers(order: dict[str, Any], occurrence: tuple[datetime | None, datetime | None]) -> bool:
    """督办时段必须完整覆盖线索发生时段，才算「确实覆盖」。"""
    occ_start, occ_end = occurrence
    ord_start, ord_end = order_window(order)
    if not (occ_start and occ_end and ord_start and ord_end):
        return False
    return ord_start <= occ_start and ord_end >= occ_end


def is_closed(order: dict[str, Any]) -> bool:
    return str(order.get("关闭状态") or "").strip() == "已关闭"


def is_merged(order: dict[str, Any]) -> bool:
    return bool(str(order.get("合并至") or "").strip())


def _order_number(order: dict[str, Any]) -> str:
    return str(order.get("督办号") or order.get("登记编号") or f"RECT-{order.get('id')}")


# ============================================================
# 候选检索
# ============================================================


def _exclusion_reason(
    source: dict[str, Any],
    order: dict[str, Any],
    occurrence: tuple[datetime | None, datetime | None],
) -> str | None:
    """返回不可作为候选的原因；可候选时返回 None。"""
    if order.get("status") != "已确认":
        return f"督办未生效（状态：{order.get('status') or '未知'}）"
    if is_merged(order):
        return f"督办已合并至 {order.get('合并至')}"
    if is_closed(order):
        return "督办已关闭"
    if not _same_outfall(source, order):
        ord_code = _outfall_code(order) or _outfall_position(order) or "未登记"
        return f"非本排口（该督办排口：{ord_code}）"
    ord_start, ord_end = order_window(order)
    occ_start, occ_end = occurrence
    if not (ord_start and ord_end):
        return "督办未登记执行时段，无法确认覆盖"
    if not (occ_start and occ_end):
        return "污染线索缺少发生时段，无法比对覆盖"
    if not covers(order, occurrence):
        return (
            f"未覆盖发生时段（督办 {_window_label(ord_start, ord_end)} "
            f"不覆盖线索 {_window_label(occ_start, occ_end)}）"
        )
    return None


def _facts_for(order: dict[str, Any]) -> list[str]:
    """该督办能承接的事实：调查环节 + 专属事实清单 + 覆盖时段。"""
    facts: list[str] = []
    stage = str(order.get("调查环节") or "").strip()
    if stage:
        facts.append(f"调查环节：{stage}")
    declared = order.get("可承接事实")
    if isinstance(declared, list):
        facts.extend(str(item) for item in declared if str(item).strip())
    elif declared:
        facts.append(str(declared))
    ord_start, ord_end = order_window(order)
    facts.append(f"覆盖时段：{_window_label(ord_start, ord_end)}")
    problem = str(order.get("污染问题") or "").strip()
    if problem:
        facts.append(f"督办事项：{problem}")
    return facts


def _candidate_payload(source: dict[str, Any], order: dict[str, Any], active_link: dict[str, Any] | None) -> dict[str, Any]:
    ord_start, ord_end = order_window(order)
    stage = str(order.get("调查环节") or "未登记调查环节")
    return {
        "rectify_order_id": order.get("id"),
        "督办号": _order_number(order),
        "污染问题": order.get("污染问题"),
        "调查环节": stage,
        "经办组": order.get("经办组"),
        "经办人": order.get("经办人"),
        "转派状态": order.get("转派状态") or "未转派",
        "督办开始": _fmt(ord_start),
        "督办结束": _fmt(ord_end),
        "覆盖时段": _window_label(ord_start, ord_end),
        "同排口": True,
        "覆盖发生时段": True,
        "可承接事实": _facts_for(order),
        "承接说明": f"本单负责「{stage}」，可承接与 {_window_label(ord_start, ord_end)} 相关的事实",
        "已有关联": bool(active_link and active_link.get("rectify_order_id") == order.get("id")),
        "关联状态": active_link.get("status") if active_link and active_link.get("rectify_order_id") == order.get("id") else None,
        # 无有效关联时，每张候选都可提交；一旦已有有效关联，只有本单自身保持可查看
        "可提交": active_link is None and not (is_closed(order) or is_merged(order)),
    }


def evaluate_candidates(
    source_id: int,
    *,
    include_closed: bool = False,
    at: Any = None,
    start: Any = None,
    end: Any = None,
) -> dict[str, Any] | None:
    """检索某污染源/线索的候选督办，并给出其余督办的排除原因。"""
    source = _store().find("pollution_src", source_id)
    if source is None:
        return None

    occurrence = (parse_datetime(start), parse_datetime(end))
    if not (occurrence[0] and occurrence[1]):
        occurrence = occurrence_window(source)
    at_dt = parse_datetime(at)
    if at_dt:
        occurrence = (at_dt, at_dt)

    active_link = active_link_for_source(source_id)
    candidates: list[dict[str, Any]] = []
    history: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for order in _store().rows("rectify_order"):
        reason = _exclusion_reason(source, order, occurrence)
        if reason is None:
            candidates.append(_candidate_payload(source, order, active_link))
            continue
        # 只读历史：本排口 + 确实覆盖，但已关闭或已合并。
        # 仅用于追溯展示，绝不放进候选，也不放开排口与时段限制。
        if (
            include_closed
            and _same_outfall(source, order)
            and covers(order, occurrence)
            and (is_closed(order) or is_merged(order))
        ):
            payload = _candidate_payload(source, order, active_link)
            payload["历史督办"] = True
            payload["不可提交原因"] = reason
            history.append(payload)
        else:
            excluded.append(_excluded_payload(order, reason))

    return {
        "pollution_source_id": source_id,
        "pollution_source": {
            "id": source.get("id"),
            "污染源名称": source.get("污染源名称"),
            "负责人": source.get("负责人"),
        },
        "outfall": outfall_of(source),
        "occurrence": {
            "start": _fmt(occurrence[0]),
            "end": _fmt(occurrence[1]),
            "at": source.get("发生时刻") or _fmt(occurrence[0]),
            "label": _window_label(*occurrence),
        },
        "candidates": candidates,
        "history": history,
        "excluded": excluded,
        "active_link": public_link(active_link) if active_link else None,
        "can_submit": active_link is None,
        "message": _candidate_message(candidates, active_link),
    }


def _excluded_payload(order: dict[str, Any], reason: str) -> dict[str, Any]:
    ord_start, ord_end = order_window(order)
    return {
        "rectify_order_id": order.get("id"),
        "督办号": _order_number(order),
        "调查环节": order.get("调查环节"),
        "督办开始": _fmt(ord_start),
        "督办结束": _fmt(ord_end),
        "关闭状态": order.get("关闭状态") or "未关闭",
        "合并至": order.get("合并至"),
        "不可为候选原因": reason,
    }


def _candidate_message(candidates: list[dict[str, Any]], active_link: dict[str, Any] | None) -> str:
    if active_link:
        return (
            f"该污染线索已有关联督办 {active_link.get('督办号快照')}"
            f"（{active_link.get('status')}），不能再并第二单"
        )
    if not candidates:
        return "本排口没有覆盖发生时段且未关闭的督办"
    if len(candidates) == 1:
        return "找到 1 张覆盖发生时段的未关闭督办，可提交督办关联申请"
    stages = "、".join(str(item.get("调查环节") or "未登记环节") for item in candidates)
    return f"找到 {len(candidates)} 张覆盖发生时段的未关闭督办，调查环节分别为：{stages}，请核对各自可承接的事实"


# ============================================================
# 关联申请
# ============================================================


def _seed_history() -> None:
    """预置一条已受理的历史关联，用于演示「旧关联保留当时督办号和排口」。"""
    if _SEEDED["done"]:
        return
    _SEEDED["done"] = True
    source = _store().find("pollution_src", 1)
    order = _store().find("rectify_order", 1)
    if not (source and order):
        return
    _LINKS.append(
        _build_link(source, order, status=LINK_ACCEPTED, applicant="系统迁移", acceptor="李四")
    )


def _build_link(
    source: dict[str, Any],
    order: dict[str, Any],
    *,
    status: str,
    applicant: str | None,
    acceptor: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    _SEQ["id"] += 1
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ord_start, ord_end = order_window(order)
    link = {
        "id": _SEQ["id"],
        "status": status,
        "pollution_src_id": source.get("id"),
        "rectify_order_id": order.get("id"),
        # 快照：受理当时固化，后续督办合并/改号都不覆盖
        "督办号快照": _order_number(order),
        "排口编号快照": _outfall_code(source) or None,
        "排口名称快照": source.get("排口名称") or None,
        "排放口位置快照": _outfall_position(source) or None,
        "污染源名称快照": source.get("污染源名称"),
        "污染源负责人快照": source.get("负责人"),
        "调查环节快照": order.get("调查环节"),
        "督办开始快照": _fmt(ord_start),
        "督办结束快照": _fmt(ord_end),
        "经办组快照": order.get("经办组"),
        "经办人快照": order.get("经办人"),
        "申请人": applicant or source.get("负责人") or "环保专员",
        "申请时间": now,
        "受理人": acceptor,
        "受理时间": now if status == LINK_ACCEPTED else None,
        "驳回理由": None,
        "备注": note,
        "继续经办组": order.get("经办组"),
        "继续经办人": order.get("经办人"),
        "督办合并至": None,
    }
    return link


def _ensure_seeded() -> None:
    _seed_history()


def active_link_for_source(source_id: int) -> dict[str, Any] | None:
    _ensure_seeded()
    for link in _LINKS:
        if link.get("pollution_src_id") == source_id and link.get("status") in VALID_LINK_STATUSES:
            return link
    return None


def links_for_source(source_id: int, *, include_history: bool = True) -> list[dict[str, Any]]:
    _ensure_seeded()
    rows = [link for link in _LINKS if link.get("pollution_src_id") == source_id]
    if not include_history:
        rows = [link for link in rows if link.get("status") in VALID_LINK_STATUSES]
    return [public_link(link) for link in rows]


def links_for_order(order_id: int, *, include_history: bool = True) -> list[dict[str, Any]]:
    _ensure_seeded()
    rows = [link for link in _LINKS if link.get("rectify_order_id") == order_id]
    if not include_history:
        rows = [row for row in rows if row.get("status") in VALID_LINK_STATUSES]
    return [public_link(link) for link in rows]


def find_link(link_id: int) -> dict[str, Any] | None:
    _ensure_seeded()
    for link in _LINKS:
        if link.get("id") == link_id:
            return link
    return None


def public_link(link: dict[str, Any] | None) -> dict[str, Any] | None:
    if link is None:
        return None
    return dict(link)


def submit_link(
    source_id: int,
    order_id: int,
    *,
    applicant: str | None = None,
    note: str | None = None,
) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
    """提交督办关联申请。

    返回 (link, message, extra)。同一线索重复提交同一督办时返回既有记录
    （duplicated=True）；已存在有效关联时另一张督办会被拒绝。
    """
    _ensure_seeded()
    source = _store().find("pollution_src", source_id)
    if source is None:
        return None, f"污染源/线索 {source_id} 不存在或已归档", {"code": "source_not_found"}
    order = _store().find("rectify_order", order_id)
    if order is None:
        return None, f"督办单 {order_id} 不存在或已归档", {"code": "order_not_found"}

    active = active_link_for_source(source_id)
    if active is not None:
        if active.get("rectify_order_id") == order_id:
            return active, (
                f"该污染线索已关联督办 {active.get('督办号快照')}，无需重复提交"
            ), {"code": "duplicated", "duplicated": True}
        return None, (
            f"该污染线索已有有效关联（督办 {active.get('督办号快照')}，{active.get('status')}），"
            "不能再并第二单"
        ), {"code": "clue_locked", "active_link": public_link(active)}

    occurrence = occurrence_window(source)
    reason = _exclusion_reason(source, order, occurrence)
    if reason is not None:
        return None, f"该督办不能作为本线索候选：{reason}", {"code": "not_candidate", "reason": reason}

    link = _build_link(source, order, status=LINK_PENDING, applicant=applicant, note=note)
    _LINKS.append(link)
    return link, f"已提交督办 {link.get('督办号快照')} 的关联申请，待督办整改受理", {
        "code": "created",
        "duplicated": False,
    }


def accept_link(
    link_id: int,
    *,
    acceptor: str | None = None,
    note: str | None = None,
    order_id: int | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """督办整改按关联申请受理线索，并回写双方状态。"""
    _ensure_seeded()
    link = find_link(link_id)
    if link is None:
        return None, f"督办关联申请 {link_id} 不存在"
    if order_id is not None and link.get("rectify_order_id") != order_id:
        return None, "该关联申请不属于当前督办，不能受理"
    if link.get("status") == LINK_ACCEPTED:
        return None, "该关联申请已受理，不能重复受理"
    if link.get("status") != LINK_PENDING:
        return None, f"关联申请状态为「{link.get('status')}」，不能受理"

    source = _store().find("pollution_src", link.get("pollution_src_id"))
    order = _store().find("rectify_order", link.get("rectify_order_id"))
    if source is None or order is None:
        return None, "关联的污染线索或督办已归档"
    if is_closed(order) or is_merged(order):
        return None, "督办已关闭或已合并，不能受理新线索"

    # 一条线索只能被一张督办最终受理；其他有效关联必须先驳回/撤回。
    for other in _LINKS:
        if other is link:
            continue
        if other.get("pollution_src_id") == link.get("pollution_src_id") and other.get("status") == LINK_ACCEPTED:
            return None, (
                f"该污染线索已由督办 {other.get('督办号快照')} 受理，"
                "不能再作为本次专属事实被另一单接收"
            )

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    link["status"] = LINK_ACCEPTED
    link["受理人"] = acceptor or order.get("经办人") or "督办经办"
    link["受理时间"] = now
    if note:
        link["备注"] = note
    # 转派中的督办，继续经办人跟随转派结果
    link["继续经办组"] = order.get("经办组") or link.get("经办组快照")
    link["继续经办人"] = order.get("经办人") or link.get("经办人快照")

    accepted = order.setdefault("已受理线索", [])
    accepted.append(
        {
            "督办关联申请id": link.get("id"),
            "污染源id": source.get("id"),
            "污染源名称": source.get("污染源名称"),
            "排口编号": link.get("排口编号快照"),
            "受理人": link.get("受理人"),
            "受理时间": now,
        }
    )
    order["线索受理数"] = len(accepted)

    source["关联督办号"] = link.get("督办号快照")
    source["关联督办id"] = link.get("rectify_order_id")
    source["关联状态"] = LINK_ACCEPTED
    source["关联督办关联申请id"] = link.get("id")

    return link, f"督办 {link.get('督办号快照')} 已受理线索「{source.get('污染源名称')}」"


def reject_link(link_id: int, *, reason: str | None = None, operator: str | None = None) -> tuple[dict[str, Any] | None, str]:
    _ensure_seeded()
    link = find_link(link_id)
    if link is None:
        return None, f"督办关联申请 {link_id} 不存在"
    if link.get("status") != LINK_PENDING:
        return None, f"关联申请状态为「{link.get('status')}」，不能驳回"
    link["status"] = LINK_REJECTED
    link["驳回理由"] = reason or "督办经办驳回"
    link["驳回人"] = operator
    return link, "关联申请已驳回，该线索可重新检索候选督办"


def withdraw_link(link_id: int, *, operator: str | None = None) -> tuple[dict[str, Any] | None, str]:
    _ensure_seeded()
    link = find_link(link_id)
    if link is None:
        return None, f"督办关联申请 {link_id} 不存在"
    if link.get("status") != LINK_PENDING:
        return None, f"关联申请状态为「{link.get('status')}」，不能撤回"
    link["status"] = LINK_WITHDRAWN
    link["撤回人"] = operator
    return link, "关联申请已撤回，该线索可重新检索候选督办"


# ============================================================
# 转派 / 合并 / 下一位处理人
# ============================================================


def transfer_order(
    order_id: int,
    *,
    to_group: str | None,
    to_person: str | None,
    note: str | None = None,
    operator: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """把督办转给其他经办组，同时保留对原污染口的「由谁继续」交代。"""
    _ensure_seeded()
    if not (to_group or to_person):
        return None, "转派必须指定转入经办组或经办人"
    order = _store().find("rectify_order", order_id)
    if order is None:
        return None, f"督办单 {order_id} 不存在或已归档"
    if is_closed(order) or is_merged(order):
        return None, "督办已关闭或已合并，不能转派"

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    history = order.setdefault("转派记录", [])
    history.append(
        {
            "转出经办组": order.get("经办组"),
            "转出经办人": order.get("经办人"),
            "转入经办组": to_group,
            "转入经办人": to_person,
            "转派时间": now,
            "说明": note,
            "操作人": operator,
        }
    )
    order["转派状态"] = "转派中"
    if to_group:
        order["经办组"] = to_group
    if to_person:
        order["经办人"] = to_person

    # 关联申请跟随督办，回答原污染口由谁继续
    for link in _LINKS:
        if link.get("rectify_order_id") == order_id and link.get("status") in VALID_LINK_STATUSES:
            link["继续经办组"] = order.get("经办组")
            link["继续经办人"] = order.get("经办人")

    target = order.get("经办人") or order.get("经办组") or "转入经办组"
    return order, f"督办 {_order_number(order)} 已转派，由 {target} 继续办理"


def close_order(order_id: int, *, operator: str | None = None) -> tuple[dict[str, Any] | None, str]:
    """办结关闭督办：关闭后不再出现在候选里，已受理的历史关联仍可追溯。"""
    _ensure_seeded()
    order = _store().find("rectify_order", order_id)
    if order is None:
        return None, f"督办单 {order_id} 不存在或已归档"
    if is_closed(order):
        return None, "督办已关闭，不能重复关闭"
    order["关闭状态"] = "已关闭"
    order["关闭时间"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    order["关闭操作人"] = operator
    return order, f"督办 {_order_number(order)} 已关闭"


def merge_order(
    order_id: int,
    target_order_id: int,
    *,
    operator: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """督办合并：被合并单关闭并指向合并后的督办，历史关联快照保持不变。"""
    _ensure_seeded()
    order = _store().find("rectify_order", order_id)
    target = _store().find("rectify_order", target_order_id)
    if order is None or target is None:
        return None, "督办单不存在或已归档"
    if order_id == target_order_id:
        return None, "不能把督办合并到自身"
    if is_closed(order) or is_merged(order):
        return None, "督办已关闭或已合并，不能再次合并"

    order["合并至"] = _order_number(target)
    order["合并至督办id"] = target.get("id")
    order["关闭状态"] = "已关闭"
    order["合并时间"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    order["合并操作人"] = operator

    # 快照不覆盖，仅补充合并去向，保证旧关联可追溯
    for link in _LINKS:
        if link.get("rectify_order_id") == order_id:
            link["督办合并至"] = order["合并至"]

    return order, f"督办 {_order_number(order)} 已合并至 {order['合并至']}，历史关联按原督办号保留"


def _find_order_by_number(number: str) -> dict[str, Any] | None:
    for order in _store().rows("rectify_order"):
        if _order_number(order) == number:
            return order
    return None


def next_handler_for_order(order_id: int) -> dict[str, Any] | None:
    """查某张督办「真正的下一位处理人」。

    * 转派中 → 转入的经办组/经办人；
    * 已合并 → 合并后督办的经办人；
    * 否则 → 本单经办人。
    """
    _ensure_seeded()
    order = _store().find("rectify_order", order_id)
    if order is None:
        return None

    if is_merged(order):
        target = _find_order_by_number(str(order.get("合并至") or ""))
        if target is not None:
            return {
                "scope": "rectify_order",
                "rectify_order_id": order.get("id"),
                "督办号": _order_number(order),
                "调查环节": order.get("调查环节"),
                "处理人": target.get("经办人"),
                "处理组": target.get("经办组"),
                "依据": f"原督办已合并至 {order.get('合并至')}，由合并后督办继续",
                "是否转派中": target.get("转派状态") == "转派中",
                "合并至": order.get("合并至"),
            }

    reason = "转派后的接手经办" if order.get("转派状态") == "转派中" else "本单经办人"
    return {
        "scope": "rectify_order",
        "rectify_order_id": order.get("id"),
        "督办号": _order_number(order),
        "调查环节": order.get("调查环节"),
        "处理人": order.get("经办人"),
        "处理组": order.get("经办组"),
        "依据": reason,
        "是否转派中": order.get("转派状态") == "转派中",
        "转派状态": order.get("转派状态") or "未转派",
    }


def next_handler_for_source(source_id: int) -> dict[str, Any] | None:
    """沿原污染源查真正的下一位处理人：优先跟随有效关联申请所在督办。"""
    _ensure_seeded()
    source = _store().find("pollution_src", source_id)
    if source is None:
        return None

    link = active_link_for_source(source_id)
    if link is None:
        return {
            "scope": "pollution_src",
            "pollution_source_id": source_id,
            "污染源名称": source.get("污染源名称"),
            "排口": outfall_of(source),
            "处理人": source.get("负责人"),
            "处理组": None,
            "依据": "污染源登记负责人，尚未提交督办关联",
            "关联督办号": None,
            "关联状态": None,
            "追踪链路": [],
        }

    order = _store().find("rectify_order", link.get("rectify_order_id"))
    handler = next_handler_for_order(link.get("rectify_order_id")) if order else None
    chain = [
        {
            "环节": "污染线索",
            "对象": source.get("污染源名称"),
            "处理人": source.get("负责人"),
            "排口": outfall_of(source),
        },
        {
            "环节": "督办关联申请",
            "对象": link.get("督办号快照"),
            "状态": link.get("status"),
            "申请人": link.get("申请人"),
            "受理人": link.get("受理人"),
            "排口": link.get("排口编号快照"),
        },
    ]
    if handler:
        chain.append(
            {
                "环节": "督办办理",
                "对象": handler.get("督办号"),
                "处理人": handler.get("处理人"),
                "处理组": handler.get("处理组"),
                "依据": handler.get("依据"),
            }
        )
    return {
        "scope": "pollution_src",
        "pollution_source_id": source_id,
        "污染源名称": source.get("污染源名称"),
        "排口": outfall_of(source),
        "处理人": (handler or {}).get("处理人") or link.get("继续经办人") or source.get("负责人"),
        "处理组": (handler or {}).get("处理组") or link.get("继续经办组"),
        "依据": (handler or {}).get("依据") or f"关联督办 {link.get('督办号快照')} 继续办理",
        "关联督办号": link.get("督办号快照"),
        "关联状态": link.get("status"),
        "是否转派中": bool(handler and handler.get("是否转派中")),
        "追踪链路": chain,
    }


def order_context(order_id: int) -> dict[str, Any] | None:
    """督办侧的线索视角：关联申请、转派情况与下一位处理人。"""
    _ensure_seeded()
    order = _store().find("rectify_order", order_id)
    if order is None:
        return None
    return {
        "rectify_order_id": order_id,
        "督办号": _order_number(order),
        "调查环节": order.get("调查环节"),
        "经办组": order.get("经办组"),
        "经办人": order.get("经办人"),
        "转派状态": order.get("转派状态") or "未转派",
        "关闭状态": order.get("关闭状态") or "未关闭",
        "合并至": order.get("合并至"),
        "links": links_for_order(order_id),
        "next_handler": next_handler_for_order(order_id),
    }
