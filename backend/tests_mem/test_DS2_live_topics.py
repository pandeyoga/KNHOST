"""DS-T2 — peta topik dampak (`live_topics`) dan wadah pelaku/PT per permintaan (`live_context`)."""
from __future__ import annotations

import pytest

import live_context
import request_context
from services.live_topics import IMPACT, excluded, ids_from_path, own_only, topics_for

pytestmark = pytest.mark.anyio


def test_topik_dasar_dan_dampak():
    assert topics_for("/api/sales-orders/so_0123456789ab/confirm")[:1] == ["sales-orders"]
    assert {"approvals", "wms", "deliveries"} <= set(topics_for("/api/sales-orders"))
    assert {"wms", "outbound", "transfers", "sales-orders", "deliveries"} <= set(topics_for("/api/handheld/batches"))
    assert topics_for("/api/handheld/presence") == ["presence"]
    assert "approvals" in topics_for("/api/expense-bills/eb_0123456789ab/approve")
    assert topics_for("/api/brand-baru/x") == ["brand-baru"]
    assert {"sample-orders", "wms"} <= set(topics_for("/api/sample-orders/so_0123456789ab/confirm"))


def test_awalan_tanpa_garis_miring_tidak_menangkap_saudara():
    assert "wms" in topics_for("/api/transfers/tr_0123456789ab/receive")
    assert "wms" not in topics_for("/api/transfers-x/a")


def test_ids_dari_path():
    assert ids_from_path("/api/sales-orders/so_0123456789ab/approvals/apr_aaaaaaaaaaaa/decide") == [
        "so_0123456789ab", "apr_aaaaaaaaaaaa"]
    assert ids_from_path("/api/handheld/tasks/outbound_so/so_0123456789ab/complete") == ["so_0123456789ab"]
    assert ids_from_path("/api/x/123e4567-e89b-12d3-a456-426614174000/y") == ["123e4567-e89b-12d3-a456-426614174000"]
    assert ids_from_path("/api/customers") == []


def test_dikecualikan():
    for p in ("/api/auth/login", "/api/live", "/api/live/status", "/api/ai/chat", "/api/handheld/identify",
              "/api/handheld/session/start", "/api/telemetry/x", "/api/products/search", "/api/reports/export"):
        assert excluded(p), p
    assert not excluded("/api/handheld/batches")


def test_dikecualikan_ingest_mesin():
    # DS-T3 — endpoint mesin berfrekuensi tinggi (detak, telemetri, event pembaca, cek kesehatan) tidak bersinyal.
    for p in ("/api/rfid/heartbeat", "/api/rfid/v2/device/telemetry", "/api/rfid/printer-agent/telemetry",
              "/api/rfid/v2/events", "/api/rfid/v2/ops/health/check"):
        assert excluded(p), p
    # Path persis saja: saudara/anaknya tetap bersinyal.
    for p in ("/api/rfid/v2/events/arsip", "/api/rfid/v2/ops/health", "/api/rfid/v2/passages/rp_0123456789ab/close",
              "/api/rfid/v2/ops/devices/dev_0123456789ab/config"):
        assert not excluded(p), p


def test_own_only():
    assert own_only("/api/notifications/read-all")
    assert not own_only("/api/sales-orders")


async def test_wadah_terisi_dari_request_context_dan_mark():
    tok, h = live_context.begin()
    request_context.set_actor({"id": "u1", "name": "A"})
    request_context.set_active_entity("ent_ksc")
    live_context.mark(entity_ids=["ent_kanda"], ids=["so_1"])
    live_context.mark(entity_ids=["ent_ksc"], kind="outbound_so")
    assert h["actor"]["id"] == "u1" and h["active_entity"] == "ent_ksc"
    assert h["entity_ids"] == ["ent_kanda", "ent_ksc"] and h["ids"] == ["so_1"] and h["kind"] == "outbound_so"
    live_context.end(tok)
    live_context.mark(entity_ids=["x"])  # tanpa wadah: tidak galat
    assert live_context.current() is None


async def test_setiap_awalan_dampak_punya_rute_nyata(aplikasi):
    tulis = {"POST", "PUT", "PATCH", "DELETE"}
    rute = [(getattr(r, "path", ""), set(getattr(r, "methods", None) or ())) for r in aplikasi.routes]
    tanpa = []
    for awalan, _extra, _ganti in IMPACT:
        if awalan.endswith("/"):
            cocok = lambda p: p.startswith(awalan)  # noqa: E731
        else:
            cocok = lambda p: p == awalan or p.startswith(awalan + "/")  # noqa: E731
        if not any(cocok(p) and (m & tulis) for p, m in rute):
            tanpa.append(awalan)
    assert not tanpa, f"awalan tanpa rute tulis: {tanpa}"
