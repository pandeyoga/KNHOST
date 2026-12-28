"""DS-T2 — peta topik dampak (`live_topics`) dan wadah pelaku/PT per permintaan (`live_context`)."""
from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path

import pytest

import live_context
import request_context
from services import live_topics
from services.live_topics import IMPACT, excluded, ids_from_path, own_only, topics_for

pytestmark = pytest.mark.anyio

_PENJAGA_AUTH = Path(__file__).resolve().parents[2] / "scripts" / "guardrails" / "verify_auth_coverage.py"
_TULIS = {"POST", "PUT", "PATCH", "DELETE"}
_SESI_OPERATOR = re.compile(r"\bcore\.(context|kind_context)\s*\(")
_KUNCI_PERANGKAT = re.compile(r"\bcore\.device_from\s*\(")


def test_topik_dasar_dan_dampak():
    assert topics_for("/api/sales-orders/so_0123456789ab/review-release")[:1] == ["sales-orders"]
    assert {"approvals", "wms", "deliveries"} <= set(topics_for("/api/sales-orders"))
    assert {"wms", "outbound", "transfers", "sales-orders", "deliveries"} <= set(topics_for("/api/handheld/batches"))
    assert topics_for("/api/handheld/presence") == ["presence"]
    assert "approvals" in topics_for("/api/expense-bills/eb_0123456789ab/approve")
    assert topics_for("/api/brand-baru/x") == ["brand-baru"]
    assert {"sample-orders", "wms"} <= set(topics_for("/api/sample-orders/so_0123456789ab/confirm"))
    # DS-T16 — jejak pindai HP bertopik sempit sendiri; tulis tag & registri perangkat C5 ikut topik `rfid`.
    assert topics_for("/api/rfid/roll-scans") == ["roll-scans"]
    assert "rfid" in topics_for("/api/handheld/tag-writes") and "rfid" in topics_for("/api/handheld/devices")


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


def test_dikecualikan_poll_konektor_dan_post_baca_saja():
    # Ulasan akhir A1 — klaim/perpanjang lease konektor printer (poll tiap 5 dtk, jawab 200 walau kosong), ingest gerbang
    # lama (bacaan mentah, sejenis /rfid/v2/events), dan POST baca-saja registrasi tidak bersinyal.
    for p in ("/api/rfid/device-jobs/claim",
              "/api/rfid/device-jobs/pj_0123456789ab/attempts/patt_0123456789ab/renew",
              "/api/rfid/ingest",
              "/api/handheld/registration/cc_0123456789ab/label-decode",
              "/api/registration/sessions/cc_0123456789ab/label-decode",
              "/api/registration/sessions/cc_0123456789ab/epc-check",
              "/api/rfid/printers/label-preview"):   # DS-T16 — pratinjau label printer baca-saja
        assert excluded(p), p
    # Rute perangkat yang mengubah data layar, dan klaim/tulis pengguna di modul lain, tetap bersinyal.
    for p in ("/api/rfid/device-jobs/pj_0123456789ab/ack",
              "/api/rfid/device-jobs/pj_0123456789ab/attempts/patt_0123456789ab/start",
              "/api/rfid/device-jobs/pj_0123456789ab/attempts/patt_0123456789ab/results",
              "/api/makloon-orders/mko_0123456789ab/claim",
              "/api/registration/sessions/cc_0123456789ab/lines",
              "/api/handheld/registration/cc_0123456789ab/lines/mark-written"):
        assert not excluded(p), p


def test_dampak_antar_pt_potong_registrasi_sampai_ke_handheld():
    # Ulasan akhir B1 — C5 (topik transfers, wms, handheld, …) ikut mendengar transfer antar-PT, serah terima potong, dan
    # sesi registrasi yang diubah dari web; polling cadangannya 5 menit saat tersambung.
    assert {"interco", "transfers", "wms"} <= set(topics_for("/api/interco/transactions"))
    assert {"interco", "transfers", "wms"} <= set(topics_for("/api/interco/transactions/ict_0123456789ab/warehouse-task"))
    assert {"cutting", "transfers", "wms"} <= set(topics_for("/api/cutting/tasks/wt_0123456789ab/receive"))
    assert {"registration", "handheld"} <= set(topics_for("/api/registration/sessions/cc_0123456789ab/start"))
    # Hanya transaksi antar-PT yang memindah barang: pinjaman antar-PT tidak menyentuh gudang.
    assert not {"transfers", "wms"} & set(topics_for("/api/interco/loans/il_0123456789ab/repay"))


def test_roll_baru_dari_rute_inventori_sampai_ke_tulis_tag_c5():
    # Ulasan akhir RFID M2 — C5 tidak berlangganan `inventory` (baterai): rute yang MEMBUAT roll baru (belum bertag) tanpa
    # lewat /api/rfid/* atau handheld wajib membawa `rfid` supaya Tulis Tag C5 & web ikut seketika. Tambahan, bukan ganti:
    # topik dasar tetap. Segmen `{}` di awalan = tepat satu segmen apa pun (id di tengah path).
    for p, dasar in (("/api/inventory/rolls/roll_0123456789ab/reservations/rsv_0123456789ab/cut", "inventory"),
                     ("/api/inventory/initial-stock", "inventory"),
                     ("/api/sales-returns/sr_0123456789ab/journey/scan", "sales-returns"),
                     ("/api/repair-orders/ro_0123456789ab/receive", "repair-orders")):
        assert topics_for(p) == [dasar, "rfid"], p
    # Saudara yang tidak membuat roll baru tetap tanpa `rfid`.
    for p in ("/api/inventory/rolls/roll_0123456789ab/hold", "/api/inventory/rolls/roll_0123456789ab/verify-identity",
              "/api/inventory/rolls/roll_0123456789ab/reservations", "/api/inventory/initial-stock-x",
              "/api/inventory/rolls", "/api/sales-returns/sr_0123456789ab/approve",
              "/api/sales-returns/sr_0123456789ab/journey", "/api/repair-orders/ro_0123456789ab/receive-back",
              "/api/repair-orders/receive"):
        assert "rfid" not in topics_for(p), p


def _publik() -> set:
    """`PUBLIC_ALLOWLIST` penjaga auth statik, dibaca dari sumbernya (tanpa mengimpornya)."""
    pohon = ast.parse(_PENJAGA_AUTH.read_text(encoding="utf-8"))
    for n in pohon.body:
        if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "PUBLIC_ALLOWLIST" for t in n.targets):
            return set(ast.literal_eval(n.value))
    raise AssertionError(f"PUBLIC_ALLOWLIST tidak ditemukan di {_PENJAGA_AUTH}")


def _rute_kunci_perangkat(aplikasi) -> set:
    """`METHOD /path` (tanpa `/api`) rute tulis berkunci perangkat: entri `PUBLIC_ALLOWLIST` berawalan `/rfid/`, ditambah
    rute router handheld yang memakai kunci perangkat (`core.device_from`) tanpa sesi operator (`core.context`)."""
    rute = set()
    for k in _publik():
        metode, path = k.split(" ", 1)
        if metode in _TULIS and path.startswith("/rfid/"):
            rute.add(k)
    for r in aplikasi.routes:
        path = getattr(r, "path", "")
        metode = set(getattr(r, "methods", None) or ()) & _TULIS
        if not path.startswith("/api/handheld/") or not metode:
            continue
        try:
            sumber = inspect.getsource(r.endpoint)
        except (OSError, TypeError):
            continue
        if _KUNCI_PERANGKAT.search(sumber) and not _SESI_OPERATOR.search(sumber):
            rute.update(f"{m} {path[len('/api'):]}" for m in metode)
    return rute


async def test_rute_kunci_perangkat_dikecualikan_atau_boleh_bersinyal(aplikasi):
    # Ulasan akhir A1 — perangkat tidak punya pelaku/PT: tulisannya jadi sinyal umum ke SEMUA PT. Tiap rute berkunci
    # perangkat wajib diputuskan: dikecualikan, ATAU tercantum (dengan alasan) di `DEVICE_ROUTES_SIGNAL_OK`.
    boleh = live_topics.DEVICE_ROUTES_SIGNAL_OK
    rute = _rute_kunci_perangkat(aplikasi)
    assert "POST /rfid/device-jobs/claim" in rute, "pembaca PUBLIC_ALLOWLIST tidak menemukan rute perangkat"
    contoh = lambda p: "/api" + re.sub(r"\{[^}]+\}", "x_0123456789abcdef", p)  # noqa: E731
    salah = []
    for k in sorted(rute):
        kecuali = excluded(contoh(k.split(" ", 1)[1]))
        if kecuali and k in boleh:
            salah.append(f"{k}: dikecualikan, tetapi juga di DEVICE_ROUTES_SIGNAL_OK")
        elif not kecuali and k not in boleh:
            salah.append(f"{k}: bersinyal tanpa putusan (kecualikan atau cantumkan di DEVICE_ROUTES_SIGNAL_OK)")
    assert not salah, "\n".join(salah)
    assert not sorted(set(boleh) - rute), "DEVICE_ROUTES_SIGNAL_OK memuat rute yang bukan rute kunci perangkat"
    assert all(str(alasan).strip() for alasan in boleh.values()), "setiap rute boleh-bersinyal wajib beralasan"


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
    # Parameter rute (`{roll_id}`) diganti contoh id supaya awalan bersegmen `{}` (ulasan akhir RFID M2) ikut teruji.
    contoh = lambda p: re.sub(r"\{[^}]+\}", "x_0123456789abcdef", p)  # noqa: E731
    rute = [(contoh(getattr(r, "path", "")), set(getattr(r, "methods", None) or ())) for r in aplikasi.routes]
    tanpa = []
    for awalan, _extra, _ganti in IMPACT:
        if not any(live_topics._cocok(p, awalan) and (m & tulis) for p, m in rute):
            tanpa.append(awalan)
    assert not tanpa, f"awalan tanpa rute tulis: {tanpa}"
