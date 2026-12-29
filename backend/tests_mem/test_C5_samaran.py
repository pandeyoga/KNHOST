"""C5 — angka di gerbang bayar, tahan kredit, dan izin pada SEMUA jawaban yang membawanya, seperti yang dibaca orang gudang: setiap rute GET
(daftar tugas, rincian, meja, HP, cetakan, lonceng) dan jawaban penolakan. Berkas unduhan: `tests/test_bp_C5_syarat_kirim_mongo.py`
(salinannya memakai `$out`, yang tidak dikenal database tiruan).

    cd backend && python -m pytest tests_mem/test_C5_samaran.py -q -n 0
"""
from __future__ import annotations

import asyncio
import json
import re

import pytest

import nominal_registry as reg
from test_G3C_FX_M5_sapuan_semua_get import BOLEH_ISIAN   # angka per pelanggan: pertanyaan pemilik, tunda
from core_utils import now_iso
from pembantu_c5 import KSC, _biasa, _id, _lepas, _so, _tugas, siap  # noqa: F401

pytestmark = pytest.mark.anyio
_ANGKA = iter(range(7_310_119, 9_900_000, 40_013))
ANGKA: list = []


def _khas() -> float:
    """Satu angka yang tidak mungkin muncul kebetulan."""
    ANGKA.append(next(_ANGKA))
    return float(ANGKA[-1])


def _bocor(teks: str) -> list:
    """Angka khas di `teks`, mentah atau berformat ("7.310.119")."""
    return [n for n in ANGKA if str(n) in teks or f"{n:,}" in teks or f"{n:,}".replace(",", ".") in teks]


def _angkakan(o):
    """Potret yang sama bentuknya, tiap angkanya diganti angka khas."""
    if isinstance(o, dict):
        return {k: v if k in ("days", "block_days", "hari", "warning_pct", "dp_percent") else _angkakan(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_angkakan(v) for v in o]
    return _khas() if isinstance(o, (int, float)) and not isinstance(o, bool) else o


@pytest.fixture(scope="module")
async def pesanan(klien, db, siap):
    """CBD yang sudah di gudang dengan izin yang nilainya terlampaui, tertahan kredit, tugasnya ada dan sebagian tertahan."""
    from services import credit_gate as cg
    from services import dispatch_payment_gate as dpg
    cus, prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    izin = f"/api/sales-orders/{oid}/dispatch-payment-release"
    assert (await klien.post(izin, headers=siap["h_fin"], json={"reason": "transfer sore ini"})).status_code == 200
    so = await _so(db, oid)
    rel = {**so["dispatch_payment_release"], "paid_at_release": _khas(), "required_at_release": _khas(), "shortfall_at_release": _khas()}
    nilai = _khas() * 10                                     # nilainya kini jauh di atas yang dilihat pemberi izinnya
    ANGKA.append(int(nilai))
    potret = await cg.evaluate(customer_id=cus, entity_id=KSC, checkpoint=cg.PERIKSA_ULANG, order=so)
    info = {"since": now_iso(), "checkpoint": "surat_jalan", "by": "uji", "exposure": _angkakan(potret["exposure"]),
            "reasons": [{"code": "TELAT", "result": "tahan", "hari": 20, "message": f"Ada tagihan telat 20 hari senilai Rp {int(_khas()):,}.".replace(",", ".")}]}
    await db.sales_orders.update_one({"id": oid}, {"$set": {
        "grand_total": nilai, "total_amount": nilai, "dispatch_payment_release": rel, "dispatch_payment_release_history": [_angkakan(rel)], "credit_hold": True,
        "credit_hold_info": info, "credit_hold_history": [_angkakan(info)], "credit_gate_at_order": _angkakan(cg.ringkas(potret)),
        "pay_hold": {"since": now_iso(), "required": _khas(), "basis": "tercatat"}, "credit_override_used": {"id": "cro_x", "amount": _khas(), "decided_by": "uji"},
        "tugas_tertahan": {"sejak": now_iso(), "sebab": ["bayar", "kredit"], "alokasi": [so["allocations"][0]["id"]], "lengkap": True}}})
    await db.credit_overrides.insert_one({"id": _id("cro"), "customer_id": cus, "entity_id": KSC, "scope": "pesanan", "order_id": oid, "status": "approved",
                                          "amount": _khas(), "remaining_amount": _khas(), "used_by": [{"order_id": oid, "amount": _khas()}],
                                          "dilihat": _angkakan(cg.potret_izin(potret)), "created_at": now_iso()})
    so = await _so(db, oid)
    st = await dpg.evaluate(so)
    assert st["blocked"] and st["release_exceeded"] and len(ANGKA) > 40
    ANGKA.extend(int(v) for v in (st["required"], st["shortfall"], st["paid"]) if v > 1000)
    return {"cus": cus, "prd": prd, "so": oid, "nomor": so["number"], "kalimat": info["reasons"][0]["message"], "tugas": (await _tugas(db, oid))[0]["id"]}


def test_daftar_kunci_gudang_dan_penjualan_memuat_gerbang_bayar():
    assert reg.KUNCI_GERBANG_BAYAR <= reg.KUNCI_PENJUALAN and reg.KUNCI_GERBANG_BAYAR <= reg.KUNCI_UANG_GUDANG


async def test_isian_uang_gerbang_dan_izin_terdaftar(db, pesanan):
    """Isian angka baru di jawaban gerbang bayar atau di izinnya: didaftarkan sebagai uang, atau disebut di sini sebagai bukan uang."""
    from services import dispatch_payment_gate as dpg
    st = await dpg.evaluate(await _so(db, pesanan["so"]))

    def angka(o):
        for k, v in o.items():
            if isinstance(v, dict):
                yield from angka(v)
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                yield k
    assert not set(angka(st)) - reg.KUNCI_GERBANG_BAYAR - {"dp_percent", "giro_batal_lembar"}   # persen dan jumlah lembar giro (PP-28) bukan uang


async def test_semua_jawaban_untuk_gudang_tanpa_angka(klien, db, siap, pesanan):
    import server
    h, bocor, diuji, dibawa = siap["h_gudang"], {}, 0, set()
    ganti = {"customer_id": pesanan["cus"], "cid": pesanan["cus"], "task_id": pesanan["tugas"], "tid": pesanan["tugas"], "product_id": pesanan["prd"], "doc_type": "sales_order"}
    rute = {re.sub(r"\{([^}:]+)[^}]*\}", lambda m: ganti.get(m.group(1), pesanan["so"]), r.path) for r in server.app.routes
            if getattr(r, "path", "").startswith("/api/") and "GET" in (getattr(r, "methods", None) or ()) and not re.search(r"stream|/sse|/live|backup", r.path)}
    rute |= {f"/api/pdf/render/{j}/{i}?format=html" for j in ("sales_order", "picking_list", "pick_list", "surat_jalan", "packing_list") for i in (pesanan["so"], pesanan["tugas"])}
    rute |= {f"/api/documents/trace/sales_order/{pesanan['so']}/print?format=html", f"/api/sales-orders?search={pesanan['nomor']}", "/api/wms/tasks?jenis=keluar"}
    for url in sorted(rute):
        try:
            r = await asyncio.wait_for(klien.get(url, headers=h), timeout=15)
        except Exception:  # noqa: BLE001 — rute yang galat bukan bocor
            continue
        diuji += r.status_code == 200
        teks = r.text if re.search("json|text|html", r.headers.get("content-type", "")) else ""
        dibawa |= {k for k in ("payment_hold", "credit_hold_info", "release_exceeded", "tahan_kirim", "belum dibayar") if k in teks}
        if _bocor(teks) and not any(re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", b), url) for b in BOLEH_ISIAN):
            bocor[url] = [teks[max(0, teks.find(str(n)) - 60):teks.find(str(n)) + 12] or n for n in _bocor(teks)[:3]]
    assert diuji >= 150 and {"payment_hold", "credit_hold_info", "release_exceeded", "tahan_kirim"} <= dibawa, (diuji, dibawa)
    assert not bocor, json.dumps(bocor, ensure_ascii=False, indent=1)


async def test_penolakan_untuk_gudang_tanpa_angka(klien, db, siap, pesanan):
    h, bocor = siap["h_gudang"], {}
    t = await db.wms_tasks.find_one({"id": pesanan["tugas"]})
    muat = {"mode": "own_fleet", "vehicle_plate": "D 1 UJI", "driver_name": "Pak Uji", "warehouse_id": t["warehouse_id"], "alasan": "ikut truk uji",
            "muatan": [{"order_id": pesanan["so"], "rencana_id": "", "roll_ids": ["roll_uji"]}]}
    for url, isi in ((f"/api/outbound/tasks/{pesanan['tugas']}/dispatch", {}), (f"/api/picking-list/wh_tidak_ada/{pesanan['so']}/-/bawa", {}), ("/api/logistics/perjalanan", muat)):
        r = await klien.post(url, headers=h, json=isi)
        assert r.status_code >= 400, (url, r.text)
        assert isi != muat or r.json()["detail"]["code"] == "KIRIMAN_DITAHAN", r.text
        if _bocor(r.text) or re.search(r"Rp\s?\d", r.text):
            bocor[url] = r.text[:300]
    assert not bocor, json.dumps(bocor, ensure_ascii=False, indent=1)


async def test_lonceng_untuk_gudang_tanpa_angka(klien, db, siap, pesanan):
    from services.notification_service import create_notification
    gudang = (await klien.get("/api/auth/me", headers=siap["h_gudang"])).json()
    gudang = gudang.get("user") or gudang
    await create_notification(notif_type="pay_due_soon", title=f"{pesanan['nomor']} ditahan", body=pesanan["kalimat"], severity="warning",
                              link="orders", entity_id=KSC, recipient_role="", recipient_user=gudang["id"], dedupe=False)
    r = await klien.get("/api/notifications", headers=siap["h_gudang"])
    assert r.status_code == 200 and pesanan["nomor"] in r.text and not _bocor(r.text), _bocor(r.text)
