"""C5-BKL — Barang Keluar Manual dari C5 (`services/handheld_manual_issue.py`, kontrak
`.superpowers/sdd/2026-12-22-kode-produk-baru/c5-bkl-kontrak.md`; pemilik 22 Des 2026).

Pratinjau EPC (alasan tolak), Keluarkan = BKL ERP yang sama (stok, status roll, mutasi), kontrol dua orang "2" → draf,
idempotensi (kunci sama → BKL sama), izin & cakupan.

    python -m pytest backend/tests_mem/test_C5BKL_barang_keluar_c5.py -n 0 -q
"""
import uuid
from typing import Any, Dict, List

import pytest

pytestmark = pytest.mark.anyio

KANDA, KSC = "ent_kanda", "ent_ksc"
URL = "/api/handheld/manual-issues"
KUNCI_DUA = "kontrol.barang_keluar_manual.min_orang"


def _id(awal: str) -> str:
    return f"{awal}_c5bkl{uuid.uuid4().hex[:8]}"


def _epc() -> str:
    return uuid.uuid4().hex[:24].upper()


@pytest.fixture(scope="module")
async def mode(aplikasi):
    from services import config_resolver
    await config_resolver.set_value("inventory.mode_adaptasi", True, scope_type="entity", scope_id=KANDA,
                                    reason="uji C5-BKL", actor="uji")
    await config_resolver.set_value("inventory.mode_adaptasi", False, scope_type="entity", scope_id=KSC,
                                    reason="uji C5-BKL", actor="uji")
    return KANDA


async def _gudang(db) -> Dict[str, Any]:
    t = uuid.uuid4().hex[:6]
    bins = {k: f"bin_c5bkl_{t}_{k}" for k in ("A", "B")}
    wh = {"id": f"wh_c5bkl_{t}", "code": f"CB-{t}", "name": f"Gudang Uji C5BKL {t}", "roles": ["storage"],
          "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
          "zones": [{"id": f"zone_c5bkl_{t}", "name": "Zona Z", "code": "Z", "racks": [
              {"id": f"rack_c5bkl_{t}", "name": "Rak R", "code": "R",
               "bins": [{"id": bid, "code": k, "name": k} for k, bid in bins.items()]}]}]}
    await db.warehouses.insert_one(dict(wh))
    return {"id": wh["id"], "bins": bins, "name": wh["name"]}


async def _produk(db, nama: str = "") -> str:
    pid = _id("prod")
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": nama or f"Kain {pid}", "base_unit": "yard",
                                  "grade": "A", "harga_pokok": 10000, "status": "active"})
    return pid


async def _roll(db, wh, pid, panjang: float = 50.0, *, pt: str = KANDA, tag: str = "active", **ubah) -> Dict[str, Any]:
    from services.roll_service import create_inbound_roll
    r = await create_inbound_roll(pid, wh["id"], pt, panjang, lot="LOT 9", bin_id=wh["bins"]["A"], unit="yard",
                                  acquired_via="manual_receipt", movement_type="manual_receipt", ref_id="bmm_uji",
                                  movement_meta={"source_doc_id": "bmm_uji", "adaptasi": True})
    if ubah:
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": ubah})
    epc = _epc()
    await db.rfid_tags.insert_one({"id": _id("tag"), "epc": epc, "status": tag, "roll_id": r["id"],
                                   "roll_no": r.get("roll_no"), "warehouse_id": wh["id"]})
    return {**await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0}), "_epc": epc}


@pytest.fixture(scope="module")
async def hh(klien, kepala_admin, akun, sesi, db, mode):
    wh = await _gudang(db)
    r = await klien.post("/api/handheld/devices", headers=kepala_admin,
                         json={"name": "C5 Uji BKL", "warehouse_id": wh["id"], "code": "C5-BKL", "scope_level": "warehouse"})
    assert r.status_code == 200, r.text
    kunci = r.json()["api_key"]
    operator = await akun("warehouse", entitas=(KANDA, KSC))
    return {"kepala": {"Authorization": (await sesi(operator, entitas=KANDA))["Authorization"], "X-Device-Key": kunci},
            "wh": wh, "kunci": kunci, "operator": operator}


def _k(hh, kunci: str = "") -> Dict[str, str]:
    return {**hh["kepala"], "Idempotency-Key": kunci or f"c5bkl-{uuid.uuid4()}"}


async def _pratinjau(klien, hh, epcs: List[str], wh=None, pt: str = KANDA):
    return await klien.post(f"{URL}/preview", headers=hh["kepala"],
                            json={"entity_id": pt, "warehouse_id": (wh or hh["wh"])["id"], "epcs": epcs})


def _badan(hh, roll_ids: List[str], tujuan: str = "dijual_luar", **lain) -> Dict[str, Any]:
    return {"entity_id": KANDA, "warehouse_id": hh["wh"]["id"], "tujuan": tujuan, "note": lain.pop("note", ""),
            "recipient_name": lain.pop("recipient_name", "Toko Uji"), "roll_ids": roll_ids, **lain}


async def _saldo(db, wh, pid, pt: str = KANDA) -> float:
    b = await db.inventory_balances.find_one({"product_id": pid, "warehouse_id": wh["id"], "owner_entity_id": pt},
                                             {"_id": 0}) or {}
    return float(b.get("on_hand_qty") or 0)


# ── opsi & penanda ubin ──────────────────────────────────────────────────────────────────────────────────────────────
async def test_opsi_pt_mode_adaptasi_tujuan_gudang(klien, hh):
    r = await klien.get(f"{URL}/options", headers=hh["kepala"])
    assert r.status_code == 200, r.text
    o = r.json()
    assert [e["id"] for e in o["entities"]] == [KANDA]            # KSC: mode adaptasi mati → tidak ditawarkan
    pt = o["entities"][0]
    assert pt["dua_orang"] is False and pt["tujuan_error"] == ""
    assert [t["kode"] for t in pt["tujuan"]] == ["dijual_luar", "sampel", "internal", "rusak", "lainnya"]
    assert next(t for t in pt["tujuan"] if t["kode"] == "lainnya")["keterangan_wajib"] is True
    assert [w["id"] for w in o["warehouses"]] == [hh["wh"]["id"]] and pt["warehouse_ids"] == [hh["wh"]["id"]]
    assert o["max_rolls"] == 500 and o["whole_rolls_only"] is True
    me = (await klien.get("/api/handheld/me", headers=hh["kepala"])).json()
    assert me["features"] == {"manual_issue": True}
    ring = (await klien.get("/api/handheld/tasks/summary", headers=hh["kepala"])).json()
    assert ring["features"] == {"manual_issue": True}


# ── pratinjau ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_pratinjau_alasan_tolak(klien, db, hh):
    wh = hh["wh"]
    pa, pb = await _produk(db, "Katun A"), await _produk(db, "Linen B")
    ok1, ok2, ok3 = await _roll(db, wh, pa, 50), await _roll(db, wh, pa, 40.5), await _roll(db, wh, pb, 30)
    pt_lain = await _roll(db, wh, pa, 20, pt=KSC)
    luar = await _gudang(db)                                       # gudang di luar cakupan perangkat
    gudang_lain = await _roll(db, luar, pa, 20)
    dipesan = await _roll(db, wh, pa, 20, status="reserved",
                          reserved_ref={"type": "sales_order", "id": "so_c5bkl", "number": "SO-UJI-77"})
    ditahan = await _roll(db, wh, pa, 20, status="hold")
    keluar = await _roll(db, wh, pa, 20, status="delivered")
    pensiun = await _roll(db, wh, pa, 20, tag="retired")
    asing = _epc()
    sebelum_roll = await db.inventory_rolls.count_documents({})
    epcs = [ok1["_epc"], ok2["_epc"].lower(), ok3["_epc"], pt_lain["_epc"], gudang_lain["_epc"], dipesan["_epc"],
            ditahan["_epc"], keluar["_epc"], pensiun["_epc"], asing, ok1["_epc"]]   # ganda diabaikan
    r = await _pratinjau(klien, hh, epcs)
    assert r.status_code == 200, r.text
    p = r.json()
    assert sorted(x["roll_id"] for x in p["accepted"]) == sorted([ok1["id"], ok2["id"], ok3["id"]])
    assert p["total_rolls"] == 3 and p["totals"] == [{"unit": "yard", "qty": 120.5}]
    g = {x["product_name"]: x for x in p["groups"]}
    assert list(g) == ["Katun A", "Linen B"]
    assert g["Katun A"]["rolls"] == 2 and g["Katun A"]["totals"] == [{"unit": "yard", "qty": 90.5}]
    assert g["Linen B"]["rolls"] == 1
    tolak = {x["epc"]: x for x in p["rejected"]}
    assert len(tolak) == 7
    assert tolak[pt_lain["_epc"]]["code"] == "ROLL_PT_LAIN" and tolak[pt_lain["_epc"]]["roll_no"] == pt_lain["roll_no"]
    gl = tolak[gudang_lain["_epc"]]
    assert gl["code"] == "ROLL_GUDANG_LAIN" and gl["roll_id"] == "" and gl["roll_no"] == ""   # di luar cakupan: tanpa rincian
    assert gl["reason"] == "Roll ada di gudang lain."
    dp = tolak[dipesan["_epc"]]
    assert dp["code"] == "ROLL_TIDAK_TERSEDIA" and "SO-UJI-77" in dp["reason"] and dp["roll_no"] == dipesan["roll_no"]
    assert tolak[ditahan["_epc"]]["code"] == "ROLL_TIDAK_TERSEDIA" and "ditahan" in tolak[ditahan["_epc"]]["reason"]
    assert tolak[keluar["_epc"]]["code"] == "ROLL_TIDAK_TERSEDIA" and "sudah keluar" in tolak[keluar["_epc"]]["reason"]
    assert tolak[pensiun["_epc"]]["code"] == "TAG_TIDAK_AKTIF"
    assert tolak[asing]["code"] == "TAG_TIDAK_DIKENAL"
    # hanya membaca
    assert await db.manual_issues.count_documents({}) == 0 and await db.inventory_rolls.count_documents({}) == sebelum_roll
    assert (await db.inventory_rolls.find_one({"id": ok1["id"]}))["status"] == "available"


async def test_pratinjau_area_beku(klien, db, hh):
    wh = hh["wh"]
    a = await _roll(db, wh, await _produk(db))
    await db.cycle_count_sessions.insert_one({"id": _id("ccs"), "name": "Daftar Awal Uji", "warehouse_id": wh["id"],
                                              "warehouse_name": wh["name"], "status": "active", "mode": "registration",
                                              "freeze": {"active": True, "mode": "warehouse"}})
    try:
        p = (await _pratinjau(klien, hh, [a["_epc"]])).json()
        assert p["accepted"] == [] and p["rejected"][0]["code"] == "ROLL_AREA_BEKU", p
    finally:
        await db.cycle_count_sessions.delete_many({"warehouse_id": wh["id"]})


# ── keluarkan ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_keluarkan_posting_stok_status_mutasi_dan_putar_ulang(klien, db, hh):
    wh = hh["wh"]
    pid = await _produk(db)
    a, b = await _roll(db, wh, pid, 50), await _roll(db, wh, pid, 30)
    assert await _saldo(db, wh, pid) == 80
    jurnal = await db.journal_entries.count_documents({})
    kunci = f"c5bkl-{uuid.uuid4()}"
    badan = _badan(hh, [a["id"], b["id"]])
    r = await klien.post(URL, headers=_k(hh, kunci), json=badan)
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["posted"] is True and o["needs_second_person"] is False and o["replay"] is False
    no = o["issue"]["number"]
    assert no.startswith("BKL-") and o["issue"]["status"] == "posted" and o["total_rolls"] == 2
    assert o["totals"] == [{"unit": "yard", "qty": 80.0}] and no in o["message"]
    doc = await db.manual_issues.find_one({"number": no}, {"_id": 0})
    assert doc["channel"] == "c5" and doc["client_ref"].endswith(kunci) and doc["device_code"] == "C5-BKL"
    assert [ln["qty"] for ln in doc["lines"]] == [None, None]                       # roll utuh
    assert doc["created_by"]["id"] == hh["operator"]["id"] == doc["posted_by"]["id"]
    for r_ in (a, b):
        roll = await db.inventory_rolls.find_one({"id": r_["id"]}, {"_id": 0})
        assert roll["status"] == "delivered" and roll["manual_issue"]["number"] == no
    movs = await db.inventory_movements.find({"source_doc_id": doc["id"]}, {"_id": 0}).to_list(10)
    assert sorted((m["roll_id"], m["quantity"], m["movement_type"], m["adaptasi"]) for m in movs) == sorted(
        [(a["id"], -50.0, "manual_issue", True), (b["id"], -30.0, "manual_issue", True)])
    assert await _saldo(db, wh, pid) == 0
    assert await db.journal_entries.count_documents({}) == jurnal                  # A-1: tanpa jurnal
    jejak = await db.audit_logs.find({"entity_id": doc["id"]}, {"_id": 0}).to_list(10)
    assert {j["action"] for j in jejak} >= {"manual_issue_created", "manual_issue_posted"}
    assert all(j.get("source") == "handheld:C5-BKL" for j in jejak if j["action"].startswith("manual_issue_"))
    # kirim ulang: kunci sama + badan sama → BKL sama, tanpa dokumen/mutasi kedua
    r2 = await klien.post(URL, headers=_k(hh, kunci), json=badan)
    assert r2.status_code == 200 and r2.json()["replay"] is True and r2.json()["issue"]["number"] == no, r2.text
    assert await db.manual_issues.count_documents({"client_ref": doc["client_ref"]}) == 1
    assert await db.inventory_movements.count_documents({"source_doc_id": doc["id"]}) == 2
    # kunci sama + badan lain → 409
    r3 = await klien.post(URL, headers=_k(hh, kunci), json=_badan(hh, [a["id"]]))
    assert r3.status_code == 409 and r3.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT", r3.text
    # roll yang sudah keluar, kunci baru → ditolak sebelum dokumen dibuat
    n = await db.manual_issues.count_documents({})
    r4 = await klien.post(URL, headers=_k(hh), json=badan)
    assert r4.status_code == 409 and r4.json()["detail"]["code"] == "ROLL_BERUBAH", r4.text
    assert {x["roll_id"] for x in r4.json()["detail"]["rolls"]} == {a["id"], b["id"]}
    assert await db.manual_issues.count_documents({}) == n


async def test_keluarkan_internal_consumed_dan_keterangan_wajib(klien, db, hh):
    wh = hh["wh"]
    a = await _roll(db, wh, await _produk(db), 25)
    r = await klien.post(URL, headers=_k(hh), json=_badan(hh, [a["id"]], tujuan="lainnya"))
    assert r.status_code == 400 and r.json()["detail"]["code"] == "KETERANGAN_WAJIB", r.text
    assert await db.manual_issues.count_documents({"lines.roll_id": a["id"]}) == 0
    r = await klien.post(URL, headers=_k(hh), json=_badan(hh, [a["id"]], tujuan="internal"))
    assert r.status_code == 200, r.text
    roll = await db.inventory_rolls.find_one({"id": a["id"]}, {"_id": 0})
    assert roll["status"] == "consumed" and r.json()["issue"]["tujuan_label"] == "Pemakaian internal"


async def test_kontrol_dua_orang_draf_lalu_orang_lain_posting_di_erp(klien, db, hh, kepala_admin, akun, sesi):
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": KUNCI_DUA, "value": "2", "scope_type": "entity", "scope_id": KANDA, "reason": "uji C5-BKL dua orang"}]})
    assert r.status_code == 200, r.text
    try:
        wh = hh["wh"]
        pid = await _produk(db)
        a = await _roll(db, wh, pid, 40)
        o = (await klien.get(f"{URL}/options", headers=hh["kepala"])).json()
        assert o["entities"][0]["dua_orang"] is True
        assert (await _pratinjau(klien, hh, [a["_epc"]])).json()["dua_orang"] is True
        r = await klien.post(URL, headers=_k(hh), json=_badan(hh, [a["id"]]))
        assert r.status_code == 200, r.text
        x = r.json()
        assert x["posted"] is False and x["needs_second_person"] is True and x["issue"]["status"] == "draft"
        assert "DRAF" in x["message"] and "orang lain" in x["message"]
        assert (await db.inventory_rolls.find_one({"id": a["id"]}))["status"] == "available"
        assert await db.inventory_movements.count_documents({"source_doc_id": x["issue"]["id"]}) == 0
        assert await _saldo(db, wh, pid) == 40
        # orang kedua memposting draf itu di ERP (jalur ERP biasa)
        h2 = await sesi(await akun("manager", entitas=(KANDA,)), entitas=KANDA)
        r = await klien.post(f"/api/inventory/manual-issues/{x['issue']['id']}/post", headers=h2)
        assert r.status_code == 200, r.text
        assert (await db.inventory_rolls.find_one({"id": a["id"]}))["status"] == "delivered"
    finally:
        r = await klien.post("/api/config/values/clear", headers=kepala_admin, json={
            "key": KUNCI_DUA, "scope_type": "entity", "scope_id": KANDA, "reason": "pulihkan uji C5-BKL"})
        assert r.status_code == 200, r.text


async def test_posting_ditolak_draf_dibatalkan_otomatis(klien, db, hh, monkeypatch):
    """Balapan: roll keburu dipesan sesudah periksa awal → posting (`_rencana`) menolak → draf dibatalkan, stok utuh."""
    from services import handheld_manual_issue as hmi
    wh = hh["wh"]
    a = await _roll(db, wh, await _produk(db), 40, status="reserved",
                    reserved_ref={"type": "sales_order", "id": "so_c5bkl2", "number": "SO-UJI-88"})
    asli = hmi._nilai

    async def _lolos(ctx, roll, eid, wid, freezes, nama):
        return "", ""
    monkeypatch.setattr(hmi, "_nilai", _lolos)
    kunci = f"c5bkl-{uuid.uuid4()}"
    r = await klien.post(URL, headers=_k(hh, kunci), json=_badan(hh, [a["id"]]))
    monkeypatch.setattr(hmi, "_nilai", asli)
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert d["code"] == "ROLL_TIDAK_TERSEDIA" and d["cancelled"] is True and "SO-UJI-88" in d["message"]
    doc = await db.manual_issues.find_one({"number": d["number"]}, {"_id": 0})
    assert doc["status"] == "cancelled" and "C5" in doc["cancel_reason"]
    assert (await db.inventory_rolls.find_one({"id": a["id"]}))["status"] == "reserved"
    r = await klien.post(URL, headers=_k(hh, kunci), json=_badan(hh, [a["id"]]))   # putar ulang hasil final
    assert r.status_code == 409 and r.json()["detail"]["replay"] is True, r.text
    assert await db.manual_issues.count_documents({"lines.roll_id": a["id"]}) == 1


async def test_galat_sementara_tidak_disimpan_draf_dipakai_ulang(klien, db, hh, monkeypatch):
    """Posting 503 (sementara) → tidak disimpan; ulang dengan kunci sama memakai DRAF yang sama (tanpa dokumen kedua)."""
    from fastapi import HTTPException

    from services import manual_issue_service as svc
    wh = hh["wh"]
    a = await _roll(db, wh, await _produk(db), 33)
    asli = svc.post

    async def _gagal(issue_id, actor):
        raise HTTPException(status_code=503, detail={"code": "UJI_SEMENTARA", "message": "gangguan uji"})
    monkeypatch.setattr(svc, "post", _gagal)
    kunci = f"c5bkl-{uuid.uuid4()}"
    r = await klien.post(URL, headers=_k(hh, kunci), json=_badan(hh, [a["id"]]))
    monkeypatch.setattr(svc, "post", asli)
    assert r.status_code == 503, r.text
    (draf,) = await db.manual_issues.find({"lines.roll_id": a["id"]}, {"_id": 0}).to_list(5)
    assert draf["status"] == "draft"
    r = await klien.post(URL, headers=_k(hh, kunci), json=_badan(hh, [a["id"]]))
    assert r.status_code == 200 and r.json()["replay"] is False, r.text
    assert r.json()["issue"]["number"] == draf["number"] and r.json()["posted"] is True
    assert await db.manual_issues.count_documents({"lines.roll_id": a["id"]}) == 1


# ── izin & cakupan ───────────────────────────────────────────────────────────────────────────────────────────────────
async def test_izin_dan_cakupan(klien, db, hh, akun, sesi, peran_tanpa_acuan, mode):
    wh = hh["wh"]
    a = await _roll(db, wh, await _produk(db), 20)

    async def kepala(izin):
        u = await akun(await peran_tanpa_acuan(izin), entitas=(KANDA,))
        return {"Authorization": (await sesi(u, entitas=KANDA))["Authorization"], "X-Device-Key": hh["kunci"]}
    tanpa_scan = await kepala({"inventory": ["view", "manual_out"], "wms": ["view"]})
    tanpa_out = await kepala({"inventory": ["view"], "wms": ["view", "scan"]})
    for h in (tanpa_scan, tanpa_out):
        for metode, url, json in (("GET", f"{URL}/options", None),
                                  ("POST", f"{URL}/preview", {"entity_id": KANDA, "warehouse_id": wh["id"], "epcs": []}),
                                  ("POST", URL, _badan(hh, [a["id"]]))):
            r = await klien.request(metode, url, headers={**h, "Idempotency-Key": f"c5bkl-{uuid.uuid4()}"}, json=json)
            assert r.status_code == 403 and r.json()["detail"]["code"] == "PERMISSION_DENIED", (url, r.text)
    me = (await klien.get("/api/handheld/me", headers=tanpa_scan)).json()
    assert me["features"] == {"manual_issue": False}
    # tanpa kunci perangkat → 401
    r = await klien.get(f"{URL}/options", headers={"Authorization": hh["kepala"]["Authorization"]})
    assert r.status_code == 401
    # PT bukan penugasan
    lain = await db.business_entities.find_one({"id": {"$nin": [KANDA, KSC]}}, {"_id": 0, "id": 1})
    assert lain, "seed tanpa PT ketiga"
    r = await _pratinjau(klien, hh, [a["_epc"]], pt=lain["id"])
    # penjaga isian `entity_id` global (PT di luar penugasan) menolak lebih dulu; tanpa itu `_pagar` → ENTITY_DENIED
    assert r.status_code == 403, r.text
    r = await klien.post(URL, headers=_k(hh), json={**_badan(hh, [a["id"]]), "entity_id": lain["id"]})
    assert r.status_code == 403, r.text
    # PT penugasan tetapi mode adaptasi mati
    r = await _pratinjau(klien, hh, [a["_epc"]], pt=KSC)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "MODE_ADAPTASI_MATI", r.text
    r = await klien.post(URL, headers=_k(hh), json={**_badan(hh, [a["id"]]), "entity_id": KSC})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "MODE_ADAPTASI_MATI", r.text
    # gudang di luar cakupan perangkat
    luar = await _gudang(db)
    r = await _pratinjau(klien, hh, [a["_epc"]], wh=luar)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "SCOPE_DENIED", r.text
    # Idempotency-Key wajib; sesi operator milik orang lain ditolak
    r = await klien.post(URL, headers=hh["kepala"], json=_badan(hh, [a["id"]]))
    assert r.status_code == 400 and r.json()["detail"]["code"] == "IDEMPOTENCY_KEY_REQUIRED", r.text
    r = await klien.post(URL, headers=_k(hh), json=_badan(hh, [a["id"]], user_id="usr_orang_lain"))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "OPERATOR_MISMATCH", r.text
    r = await klien.post(URL, headers=_k(hh), json=_badan(hh, []))
    assert r.status_code == 400 and r.json()["detail"]["code"] == "TANPA_ROLL", r.text
    assert (await db.inventory_rolls.find_one({"id": a["id"]}))["status"] == "available"
    assert await db.manual_issues.count_documents({"lines.roll_id": a["id"]}) == 0
