"""Tests for 督办关联申请：候选检索、唯一关联、转派/合并追溯与下一位处理人。"""
from __future__ import annotations

import pytest

SOURCE_HQ = 4  # 华桥上游排口（HQ-01），10:10 巡河线索
D1 = 5  # RECT-2026-HQ01，9:30–10:30 查来源
D2 = 6  # RECT-2026-HQ02，10:00–11:00 补历史证据


def _submit(client, order_id, **extra):
    return client.post(
        f"/api/biz/pollution-source/{SOURCE_HQ}/rectify-links",
        json={"rectify_order_id": order_id, **extra},
    )


class TestCandidateRetrieval:
    def test_only_same_outfall_and_covering_open_orders_are_candidates(self, client):
        data = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/candidate-orders").json()
        ids = [item["rectify_order_id"] for item in data["candidates"]]
        # D1、D2 同口且都确实覆盖 10:10 线索
        assert ids == [D1, D2]
        assert data["can_submit"] is True
        assert data["occurrence"]["label"] == "10:00–10:20"

    def test_candidate_exposes_what_each_order_can_undertake(self, client):
        data = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/candidate-orders").json()
        by_id = {item["rectify_order_id"]: item for item in data["candidates"]}
        assert by_id[D1]["调查环节"] == "污染来源溯源"
        assert by_id[D2]["调查环节"] == "历史证据补查"
        assert by_id[D1]["调查环节"] != by_id[D2]["调查环节"]
        assert by_id[D1]["可承接事实"] != by_id[D2]["可承接事实"]
        assert any("9:30–10:30" in fact for fact in by_id[D1]["可承接事实"])
        assert any("10:00–11:00" in fact for fact in by_id[D2]["可承接事实"])
        assert all(item["同排口"] and item["覆盖发生时段"] for item in by_id.values())

    def test_non_covering_same_outfall_order_is_not_candidate(self, client):
        data = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/candidate-orders").json()
        excluded = {item["rectify_order_id"]: item["不可为候选原因"] for item in data["excluded"]}
        assert 7 in excluded  # 同口但 11:30–12:30 不覆盖
        assert "未覆盖" in excluded[7]

    def test_other_outfall_covering_order_is_not_candidate(self, client):
        data = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/candidate-orders").json()
        excluded = {item["rectify_order_id"]: item["不可为候选原因"] for item in data["excluded"]}
        assert 9 in excluded  # NB-02 时段覆盖但非本排口
        assert "非本排口" in excluded[9]

    def test_closed_order_is_history_only_not_candidate(self, client):
        data = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/candidate-orders").json()
        assert 8 not in [item["rectify_order_id"] for item in data["candidates"]]
        history = {item["rectify_order_id"]: item for item in data["history"]}
        assert 8 in history
        assert "已关闭" in history[8]["不可提交原因"]

    def test_unknown_source_returns_404(self, client):
        assert client.get("/api/biz/pollution-source/99999/candidate-orders").status_code == 404


class TestSingleValidLink:
    def test_submit_link_is_pending(self, client):
        result = _submit(client, D1, applicant="沈一").json()
        assert result["ok"] is True
        assert result["code"] == "created"
        assert result["entry"]["status"] == "待受理"
        assert result["entry"]["督办号快照"] == "RECT-2026-HQ01"
        assert result["entry"]["排口编号快照"] == "HQ-01"

    def test_resubmitting_same_order_returns_old_link_not_a_second(self, client):
        first = _submit(client, D1).json()
        second = _submit(client, D1).json()
        assert second["ok"] is True
        assert second["duplicated"] is True
        assert second["entry"]["id"] == first["entry"]["id"]
        listing = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/rectify-links").json()
        assert listing["total"] == 1

    def test_second_order_cannot_merge_into_same_clue(self, client):
        _submit(client, D1)
        blocked = _submit(client, D2).json()
        assert blocked["ok"] is False
        assert blocked["code"] == "clue_locked"
        assert blocked["active_link"]["rectify_order_id"] == D1

    def test_candidates_locked_once_active_link_exists(self, client):
        _submit(client, D1)
        data = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/candidate-orders").json()
        assert data["can_submit"] is False
        assert data["active_link"]["rectify_order_id"] == D1
        assert all(item["可提交"] is False for item in data["candidates"])

    def test_non_candidate_order_cannot_be_submitted(self, client):
        result = _submit(client, 7).json()  # 同口但未覆盖
        assert result["ok"] is False
        assert result["code"] == "not_candidate"
        assert "未覆盖" in result["message"]

    def test_rejected_link_frees_the_clue(self, client):
        created = _submit(client, D1).json()["entry"]
        client.post(f"/api/biz/rectify-links/{created['id']}/reject", json={"reason": "证据不足"})
        again = _submit(client, D2).json()
        assert again["ok"] is True
        assert again["code"] == "created"


class TestAcceptance:
    def test_rectify_order_accepts_clue_from_link(self, client):
        link = _submit(client, D1).json()["entry"]
        result = client.post(
            f"/api/biz/rectify-links/{link['id']}/accept",
            json={"acceptor": "周敏", "rectify_order_id": D1},
        ).json()
        assert result["ok"] is True
        assert result["entry"]["status"] == "已受理"
        context = client.get(f"/api/biz/rectify-order/{D1}/context").json()
        assert context["links"][0]["status"] == "已受理"
        assert context["links"][0]["受理人"] == "周敏"

    def test_other_order_cannot_accept_someone_elses_link(self, client):
        link = _submit(client, D1).json()["entry"]
        result = client.post(
            f"/api/biz/rectify-links/{link['id']}/accept",
            json={"rectify_order_id": D2},
        ).json()
        assert result["ok"] is False
        assert "不属于当前督办" in result["message"]

    def test_accepted_clue_cannot_be_received_by_another_order(self, client):
        link = _submit(client, D1).json()["entry"]
        client.post(f"/api/biz/rectify-links/{link['id']}/accept", json={"rectify_order_id": D1})
        # 另一张督办尝试把同一线索作为本次专属事实接收
        blocked = _submit(client, D2).json()
        assert blocked["ok"] is False
        assert blocked["code"] == "clue_locked"


class TestTransferAndContinuation:
    def test_transfer_answers_who_continues_for_the_outfall(self, client):
        _submit(client, D1)
        transferred = client.post(
            f"/api/biz/rectify-order/{D1}/transfer",
            json={"to_group": "溯源三组", "to_person": "王新"},
        ).json()
        assert transferred["ok"] is True
        assert transferred["entry"]["转派状态"] == "转派中"

        source_handler = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/next-handler").json()
        assert source_handler["处理人"] == "王新"
        assert source_handler["处理组"] == "溯源三组"
        assert source_handler["关联督办号"] == "RECT-2026-HQ01"

        # 转派中的一份仍能被原污染口交代由谁继续
        link = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/rectify-links").json()["items"][0]
        assert link["继续经办人"] == "王新"
        assert link["继续经办组"] == "溯源三组"

    def test_next_handler_per_order_and_per_source(self, client):
        _submit(client, D1)
        client.post(
            f"/api/biz/rectify-order/{D1}/transfer",
            json={"to_group": "溯源三组", "to_person": "王新"},
        )
        d1_next = client.get(f"/api/biz/rectify-order/{D1}/next-handler").json()
        d2_next = client.get(f"/api/biz/rectify-order/{D2}/next-handler").json()
        assert (d1_next["处理人"], d1_next["处理组"]) == ("王新", "溯源三组")
        assert (d2_next["处理人"], d2_next["处理组"]) == ("陈立", "证据二组")

        source_next = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/next-handler").json()
        assert source_next["处理人"] == "王新"
        assert [step["环节"] for step in source_next["追踪链路"]] == [
            "污染线索", "督办关联申请", "督办办理",
        ]


class TestMergeTraceability:
    def test_accepted_link_keeps_original_number_and_outfall_after_merge(self, client):
        link = _submit(client, D1).json()["entry"]
        client.post(f"/api/biz/rectify-links/{link['id']}/accept", json={"rectify_order_id": D1})
        merged = client.post(
            f"/api/biz/rectify-order/{D1}/merge", json={"target_order_id": D2}).json()
        assert merged["ok"] is True

        listing = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/rectify-links").json()
        old = listing["items"][0]
        assert old["督办号快照"] == "RECT-2026-HQ01"
        assert old["排口编号快照"] == "HQ-01"
        assert old["督办合并至"] == "RECT-2026-HQ02"
        # 快照不被合并后的督办号覆盖
        assert old["督办号快照"] != "RECT-2026-HQ02"

        # 合并后下一位处理人跟随合并后的督办
        d1_next = client.get(f"/api/biz/rectify-order/{D1}/next-handler").json()
        assert d1_next["处理人"] == "陈立"
        assert "合并至" in d1_next["依据"]

    def test_merged_order_cannot_be_candidate(self, client):
        client.post(f"/api/biz/rectify-order/{D1}/merge", json={"target_order_id": D2})
        data = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/candidate-orders").json()
        assert D1 not in [item["rectify_order_id"] for item in data["candidates"]]
        history = {item["rectify_order_id"]: item for item in data["history"]}
        assert D1 in history
        assert "合并" in history[D1]["不可提交原因"]


class TestSeededHistory:
    def test_preexisting_accepted_link_is_traceable(self, client):
        listing = client.get("/api/biz/pollution-source/1/rectify-links").json()
        assert listing["total"] == 1
        old = listing["items"][0]
        assert old["status"] == "已受理"
        assert old["督办号快照"] == "RECT-0001"
        assert old["受理人"] == "李四"

    def test_preexisting_link_blocks_new_one(self, client):
        blocked = client.post(
            "/api/biz/pollution-source/1/rectify-links", json={"rectify_order_id": 2}).json()
        assert blocked["ok"] is False
        assert blocked["code"] == "clue_locked"


class TestCloseOrder:
    def test_closed_order_leaves_candidate_pool(self, client):
        data = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/candidate-orders").json()
        assert D2 in [item["rectify_order_id"] for item in data["candidates"]]

        closed = client.post(f"/api/biz/rectify-order/{D2}/close", json={"operator": "陈立"}).json()
        assert closed["ok"] is True
        assert closed["entry"]["关闭状态"] == "已关闭"

        data = client.get(f"/api/biz/pollution-source/{SOURCE_HQ}/candidate-orders").json()
        assert D2 not in [item["rectify_order_id"] for item in data["candidates"]]
        history = {item["rectify_order_id"]: item for item in data["history"]}
        assert D2 in history
        assert "已关闭" in history[D2]["不可提交原因"]

    def test_closed_order_cannot_be_submitted(self, client):
        client.post(f"/api/biz/rectify-order/{D2}/close", json={})
        result = _submit(client, D2).json()
        assert result["ok"] is False
        assert result["code"] == "not_candidate"
