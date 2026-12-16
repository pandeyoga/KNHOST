"""GRG-T5 — jenis tugas C5 `outbound_makloon` ("Keluar · Makloon"): cek muat daftar kirim bahan makloon lewat jalur
handheld yang sudah ada (daftar tugas, snapshot, batch, Selesaikan, radio K-RFID-12/13), tanpa mengubah jenis lama
maupun APK lama (`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §8.1, §11).

Daftar 4 roll 250 / 180 / 170 / 130 = 730 yard (rak A-01). SPK 600 yard, toleransi bawaan 3 % → batas
600 × 0,97 = 582 s.d. 600 × 1,03 = 618 yard. Roll terbaca 250 + 180 + 170 = 600 → di dalam batas, selisih 0.
Tiap kasus memakai gudang + perangkat C5 SENDIRI (daftar tugas = gudang perangkat, jadi jumlahnya tidak tercampur kasus
lain) dan produk greige sendiri (`produk_baru`).

    python -m pytest backend/tests_mem/test_GRG5_handheld_makloon.py -n 0 -q
"""
import uuid
from typing import Any, Dict, List, Tuple

import pytest
from fastapi import HTTPException

from pembantu_grg import KSC, RAK, dunia_grg, epc_acak, produk_baru, roll, spk  # noqa: F401 — fixture modul
from test_HH_radio_mode import KUNCI_HASIL_LAMA

PANJANG = (250, 180, 170, 130)
KIND = "outbound_makloon"
# Delapan jenis lama: kode, label, butuh Selesaikan — urutan `order` 1…8 tidak berubah (APK 0.2.0-lab).
LAMA = [("putaway_in", "Masuk · Putaway", False), ("outbound_so", "Keluar · SO", True),
        ("outbound_sample", "Keluar · Sampel", True), ("transfer_in", "Transfer masuk", False),
        ("cutting", "Potong sampel", False), ("cycle_count", "Stock Opname RFID", True),
        ("print_verify", "Verifikasi cetak", True), ("registration", "Daftar Awal", False)]
MUAT = {"near": 8, "normal": 10, "far": 14, "default_preset": "near", "strong_rssi_dbm": -60}
KUNCI_MAKLOON = {"target_qty", "unit", "toleransi_pct", "batas_bawah", "batas_atas", "mitra", "mko_number", "step_seq",
                 "plan_status", "gerbang_out", "last_check"}
KUNCI_SELESAI = {"status", "result", "session", "makloon", "client_request_id", "server_time", "replay"}


def _url(o, akhir: str = "") -> str:
    return f"/api/makloon-orders/{o['id']}/steps/1/issue-plan{akhir}"


async def _gudang(db, klien, kepala_admin, d0) -> Dict[str, Any]:
    """Salinan dunia `d0` dengan gudang + perangkat C5 sendiri (cakupan `warehouse`) dan produk greige baru. Operator
    sama (peran `warehouse`, PT KSC)."""
    d = await produk_baru(db, d0)
    t = uuid.uuid4().hex[:6]
    wh, bins = f"wh_grg5_{t}", {kode: f"bin_grg5_{t}_{kode}" for kode in RAK}
    zona: Dict[str, Dict[str, Any]] = {}
    for kode in RAK:
        z, rak = kode[0], kode.split("-")[0]
        zn = zona.setdefault(z, {"id": f"zone_grg5_{t}_{z}", "name": f"Zona {z}", "code": z, "racks": []})
        rk = next((r for r in zn["racks"] if r["code"] == rak), None)
        if rk is None:
            rk = {"id": f"rack_grg5_{t}_{rak}", "name": f"Rak {rak}", "code": rak, "bins": []}
            zn["racks"].append(rk)
        rk["bins"].append({"id": bins[kode], "code": kode, "name": kode})
    await db.warehouses.insert_one({
        "id": wh, "code": f"GRG5-{t}", "name": f"Gudang Uji GRG5 {t}", "roles": ["storage"], "sharing_mode": "shared",
        "entity_ids": [], "active": True, "is_active": True, "zones": list(zona.values()),
        "created_at": "2026-11-01T03:00:00+00:00"})
    kode = f"C5-GRG5-{t}"
    r = await klien.post("/api/handheld/devices", headers=kepala_admin, json={
        "name": f"C5 Uji GRG5 {t}", "warehouse_id": wh, "code": kode, "scope_level": "warehouse"})
    assert r.status_code == 200, r.text
    key = r.json()["api_key"]
    return {**d, "wh": wh, "wh_code": f"GRG5-{t}", "bins": bins, "alat": f"C5 Uji GRG5 {t}",
            "perangkat": {"id": r.json()["device"]["id"], "key": key, "code": kode},
            "kepala_c5": {"Authorization": d0["kepala_c5"]["Authorization"], "X-Device-Key": key}}


async def _siapkan(db, klien, h, d0, qty=600):
    """Gudang + C5 sendiri → roll 250/180/170/130 → SPK `qty` → daftar 4 roll (draft, rev 1)."""
    d = await _gudang(db, klien, h, d0)
    rr = {}
    for p in PANJANG:
        rr[p] = await roll(db, d, p)
    o = await spk(klien, h, d, qty)
    r = await klien.post(_url(o), headers=h, json={"warehouse_id": d["wh"], "roll_ids": [rr[p]["id"] for p in PANJANG]})
    assert r.status_code == 200, r.text
    plan = r.json()["plan"]
    assert (plan["status"], plan["rev"], plan["total_qty"]) == ("draft", 1, 730), plan
    return d, rr, o, plan


async def _tugas(klien, d) -> List[Dict[str, Any]]:
    r = await klien.get("/api/handheld/tasks", headers=d["kepala_c5"], params={"kind": KIND})
    assert r.status_code == 200, r.text
    return r.json()["tasks"]


async def _snapshot(klien, d, plan_id: str, start: bool = False) -> Dict[str, Any]:
    r = await klien.get(f"/api/handheld/tasks/{KIND}/{plan_id}/expected", headers=d["kepala_c5"],
                        params={"start": "true"} if start else {})
    assert r.status_code == 200, r.text
    return r.json()


def _badan(plan_id: str, sid: str, reads: Tuple = (), **kw) -> Dict[str, Any]:
    return {"client_batch_id": f"grg5-{uuid.uuid4()}", "kind": KIND, "doc_id": plan_id, "session_id": sid,
            "reads": [{"epc": e, **({"rssi": r} if r is not None else {})} for e, r in reads], **kw}


async def _kirim(klien, d, badan: Dict[str, Any]) -> Dict[str, Any]:
    r = await klien.post("/api/handheld/batches", headers=d["kepala_c5"], json=badan)
    assert r.status_code == 200, r.text
    return r.json()


async def _selesaikan(klien, d, plan_id: str, sid: str, kunci: str = "") -> Dict[str, Any]:
    r = await klien.post(f"/api/handheld/tasks/{KIND}/{plan_id}/complete", headers=d["kepala_c5"],
                         json={"client_request_id": kunci or f"grg5-c-{uuid.uuid4()}", "session_id": sid})
    assert r.status_code == 200, r.text
    return r.json()


def _hasil(out: Dict[str, Any]) -> Dict[str, str]:
    return {i["ref"]: i["result"] for i in out["items"]}


async def _plan(db, plan_id: str) -> Dict[str, Any]:
    return await db.makloon_issue_plans.find_one({"id": plan_id}, {"_id": 0})


async def _sesi(db, sid: str) -> Dict[str, Any]:
    return await db.rfid_verify_sessions.find_one({"id": sid}, {"_id": 0})


async def test_GRG5_U1_konfigurasi_kompatibel(klien, kepala_admin, db, dunia_grg):
    """`/device/config`: `min_app_version` tetap 0.1.0; delapan jenis lama sama (kode, label, Selesaikan, urutan) dan
    `outbound_makloon` di urutan 9; profil radio `rfid.range.outbound_makloon` = baris muat (K-RFID-13: cek muat ±2 m).
    `/tasks/summary`: satu daftar `draft` di gudang perangkat → `open_count` 1."""
    from services import handheld_range as radio
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    r = await klien.get("/api/handheld/device/config", headers={"X-Device-Key": d["perangkat"]["key"]})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["min_app_version"] == "0.1.0"
    assert [(k["code"], k["label"], k["complete"]) for k in c["kinds"]] == LAMA + [(KIND, "Keluar · Makloon", True)]
    assert c["kinds"][-1] == {"code": KIND, "label": "Keluar · Makloon", "complete": True,
                              "hint": "Cek muat kirim bahan ke mitra makloon"}
    rng = c["profile"]["rfid"]["range"]
    assert rng[KIND] == MUAT and rng["outbound_so"] == MUAT and rng["outbound_sample"] == MUAT, rng
    assert radio.strong_threshold({}, KIND) == -60
    s = await klien.get("/api/handheld/tasks/summary", headers=d["kepala_c5"])
    assert s.status_code == 200, s.text
    kinds = s.json()["kinds"]
    assert [k["code"] for k in kinds] == [k for k, _, _ in LAMA] + [KIND]
    baru = kinds[-1]
    assert (baru["allowed"], baru["permission"], baru["open_count"]) == (True, "wms.update", 1), baru
    # Admin boleh menimpa sebagian baris baru (baris bawaan ada → tidak wajib lengkap near/normal/far).
    r = await klien.put(f"/api/handheld/devices/{d['perangkat']['id']}/profile", headers=kepala_admin,
                        json={"profile": {"rfid": {"range": {KIND: {"near": 6}}}}})
    assert r.status_code == 200, r.text
    assert r.json()["profile"]["rfid"]["range"][KIND] == {**MUAT, "near": 6}


async def test_GRG5_U2_daftar_tugas(klien, kepala_admin, db, dunia_grg):
    """Operator gudang di perangkat gudang daftar → satu baris: nomor daftar, 4 roll, `Siap muat`, subjudul target
    600 yard (±3%). Perangkat di gudang lain → 0 baris. Sesi dimulai → `Sedang dicek` (tetap tugas)."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    rows = await _tugas(klien, d)
    assert len(rows) == 1, rows
    t = rows[0]
    assert (t["kind"], t["kind_label"], t["doc_id"], t["number"], t["expected_count"], t["done_count"]) == (
        KIND, "Keluar · Makloon", plan["id"], plan["nomor"], 4, 0), t
    assert (t["status"], t["status_label"], t["counts_as_task"], t["warehouse_id"]) == (
        "draft", "Siap muat", True, d["wh"])
    assert t["subtitle"] == "4 roll · target 600 yard (±3%)", t["subtitle"]
    assert t["title"] == f"{d['mitra_name']} · {plan['product_name']}", t["title"]
    assert t["order"] == {"mko_id": o["id"], "step_seq": 1}, t
    lain = await _gudang(db, klien, kepala_admin, dunia_grg)
    assert await _tugas(klien, lain) == []
    snap = await _snapshot(klien, d, plan["id"], start=True)
    t = (await _tugas(klien, d))[0]
    assert (t["status"], t["status_label"], t["counts_as_task"], t["session_id"]) == (
        "loading", "Sedang dicek", True, snap["session_id"]), t


async def test_GRG5_U3_snapshot_mulai(klien, kepala_admin, db, dunia_grg):
    """Tanpa `start`: roll daftar `pending`, `needs_start`, daftar tetap `draft`. `start=true` → sesi `makloon_loading`,
    4 baris ber-qty/satuan/lot/rak, blok `makloon` (batas 582–618), `labels_allowed` False, daftar `loading`. Mulai
    lagi → sesi yang sama (idempoten)."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    s0 = await _snapshot(klien, d, plan["id"])
    assert (s0["needs_start"], s0["session_id"], s0["closed"], s0["status"]) == (True, None, False, "not_started"), s0
    assert sorted(r["roll_id"] for r in s0["rows"]) == sorted(rr[p]["id"] for p in PANJANG)
    assert {r["state"] for r in s0["rows"]} == {"pending"}
    assert (await _plan(db, plan["id"]))["status"] == "draft", "snapshot tanpa start tidak memulai sesi"
    snap = await _snapshot(klien, d, plan["id"], start=True)
    sid = snap["session_id"]
    assert sid and sid.startswith("rvs_") and snap["needs_start"] is False and snap["closed"] is False, snap
    assert (snap["kind"], snap["status"], snap["labels_allowed"], snap["complete_supported"]) == (
        KIND, "open", False, True)
    assert (snap["number"], snap["warehouse_id"]) == (plan["nomor"], d["wh"])
    baris = {r["roll_id"]: r for r in snap["rows"]}
    assert {rid: (b["epc"], b["qty"], b["unit"], b["bin_code"], b["state"]) for rid, b in baris.items()} == {
        rr[p]["id"]: (rr[p]["epc"], p, "yard", "A-01", "pending") for p in PANJANG}
    assert all(b["lot"] and b["roll_no"] for b in baris.values())
    assert snap["counts"] == {"expected": 4, "done": 0, "pending": 4, "untagged": 0}
    assert snap["qty_by_unit"] == {"yard": 730}
    m = snap["makloon"]
    assert set(m) == KUNCI_MAKLOON, set(m) ^ KUNCI_MAKLOON
    # 600 × (1 − 3/100) = 582 · 600 × (1 + 3/100) = 618
    assert (m["target_qty"], m["unit"], m["toleransi_pct"], m["batas_bawah"], m["batas_atas"]) == (
        600, "yard", 3, 582, 618)
    assert (m["mitra"], m["mko_number"], m["step_seq"], m["plan_status"], m["gerbang_out"], m["last_check"]) == (
        d["mitra_name"], o["mko_number"], 1, "loading", False, None), m
    p = await _plan(db, plan["id"])
    assert (p["status"], p["session_id"]) == ("loading", sid), p
    sess = await _sesi(db, sid)
    assert (sess["kind"], sess["plan_id"], sess["status"]) == ("makloon_loading", plan["id"], "open")
    assert (await _snapshot(klien, d, plan["id"], start=True))["session_id"] == sid
    assert await db.rfid_verify_sessions.count_documents({"plan_id": plan["id"]}) == 1


async def test_GRG5_U4_batch_asing_kuat_lemah(klien, kepala_admin, db, dunia_grg):
    """Batch 3 EPC daftar (sinyal apa pun = milik dokumen) + asing −50 (≥ ambang −60 = kuat, merah) + asing −75 (lemah =
    roll di sekitar, bukan bacaan sesi). Bukti: satu pengecualian sah (EPC belum terkirim) + satu ditolak ERP. Jejak
    audit radio ber-entitas `makloon_order` (SPK), bukan `sales_order` kosong."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    snap = await _snapshot(klien, d, plan["id"], start=True)
    sid = snap["session_id"]
    kuat, lemah, keluar, salah = epc_acak(), epc_acak(), epc_acak(), epc_acak()
    out = await _kirim(klien, d, _badan(
        plan["id"], sid,
        [(rr[250]["epc"], -55), (rr[180]["epc"], -80), (rr[170]["epc"], None), (kuat, -50), (lemah, -75)],
        range_preset="near", power_dbm=8, snapshot_version=snap["version"],
        excluded_reads=[{"epc": keluar, "rssi": -52, "reason": "nearby"},
                        {"epc": salah, "rssi": -50, "reason": "other", "note": ""}]))
    assert out["status"] == "accepted" and out["snapshot_stale"] is False, out
    assert _hasil(out) == {rr[250]["epc"]: "matched", rr[180]["epc"]: "matched", rr[170]["epc"]: "matched",
                           kuat: "extra"}, out["items"]
    assert (out["doc"]["done"], out["doc"]["extra"], out["doc"]["pending"]) == (3, 1, 1), out["doc"]
    assert out["radio"]["nearby"] == [lemah] and out["radio"]["excluded"] == [keluar], out["radio"]
    assert out["radio"]["strong_rssi_dbm"] == -60 and [t["epc"] for t in out["evidence_rejected"]] == [salah]
    s = await _sesi(db, sid)
    assert sorted(s["scanned_epcs"]) == sorted([rr[250]["epc"], rr[180]["epc"], rr[170]["epc"], kuat])
    assert [(n["epc"], n["rssi"]) for n in s["nearby_reads"]] == [(lemah, -75)]
    assert [x["epc"] for x in s["excluded_reads"]] == [keluar]
    assert [x["epc"] for x in s["rejected_exclusions"]] == [salah]
    assert [(x["preset"], x["power_dbm"]) for x in s["scan_ranges"]] == [("near", 8)]
    for aksi in ("loading_check_read_excluded", "loading_check_exclusion_rejected"):
        rows = await db.audit_logs.find({"action": aksi, "after.check_id": sid}, {"_id": 0}).to_list(5)
        assert [(a["entity_type"], a["entity_id"], a["after"]["via"]) for a in rows] == [
            ("makloon_order", o["id"], "handheld_c72")], (aksi, rows)


async def test_GRG5_U5_keluarkan_lalu_selesai(klien, kepala_admin, db, dunia_grg):
    """Alur C5: roll merah −50 dikeluarkan SEBELUM terkirim sebagai bacaan (batch kedua = bukti saja `excluded_reads`
    removed) → Selesaikan: bersih, 250 + 180 + 170 = 600 (selisih 0, di dalam 582–618), 130 tidak dimuat, 0 kembalikan.
    Daftar `checked`, `check.excluded_count` 1. Kirim ulang = putar ulang; kunci lain = `already_completed`."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    snap = await _snapshot(klien, d, plan["id"], start=True)
    sid = snap["session_id"]
    kuat, lemah = epc_acak(), epc_acak()
    baca = [(rr[p]["epc"], -55) for p in (250, 180, 170)] + [(lemah, -75)]
    out = await _kirim(klien, d, _badan(plan["id"], sid, baca, range_preset="near", power_dbm=8))
    assert _hasil(out) == {rr[p]["epc"]: "matched" for p in (250, 180, 170)}, out
    keluar = [{"epc": kuat, "rssi": -50, "reason": "removed"}]
    out = await _kirim(klien, d, _badan(plan["id"], sid, excluded_reads=keluar))
    assert out["status"] == "accepted" and out["items"] == [] and out["radio"]["excluded"] == [kuat], out
    kunci = f"grg5-c-{uuid.uuid4()}"
    res = await _selesaikan(klien, d, plan["id"], sid, kunci)
    assert set(res) == KUNCI_SELESAI, set(res) ^ KUNCI_SELESAI
    assert (res["status"], res["result"], res["replay"]) == ("accepted", "clean", False), res
    assert res["makloon"] == {"shipped_qty": 600, "shipped_count": 3, "dalam_toleransi": True, "selisih_pct": 0,
                              "kembalikan_count": 0}, res["makloon"]
    assert res["session"] == {"id": sid, "status": "completed", "result": "clean", "expected": 4, "matched": 3,
                              "missing": 1, "extra": 0}, res["session"]
    p = await _plan(db, plan["id"])
    c = p["check"]
    assert (p["status"], c["result"], c["excluded_count"], c["nearby_count"], c["kembalikan"]) == (
        "checked", "clean", 1, 1, []), c
    assert c["shipped_roll_ids"] == [rr[p_]["id"] for p_ in (250, 180, 170)] and c["device"] == d["alat"], c
    assert [x["roll_id"] for x in c["tidak_dimuat"]] == [rr[130]["id"]]
    a = await db.audit_logs.find({"action": "makloon_issue_check_completed", "entity_id": o["id"]},
                                 {"_id": 0}).to_list(5)
    assert len(a) == 1 and a[0]["entity_type"] == "makloon_order", a
    # `check_id` = id sesi (kunci `session_id` disamarkan jejak audit GN-14), sama dengan audit radio.
    assert {k: a[0]["after"][k] for k in ("plan_id", "check_id", "result", "shipped_count", "shipped_qty",
                                          "kembalikan_count", "via")} == {
        "plan_id": plan["id"], "check_id": sid, "result": "clean", "shipped_count": 3, "shipped_qty": 600,
        "kembalikan_count": 0, "via": "handheld_c72"}, a[0]["after"]
    ulang = await _selesaikan(klien, d, plan["id"], sid, kunci)
    assert ulang["replay"] is True and ulang["makloon"] == res["makloon"]
    lain = await _selesaikan(klien, d, plan["id"], sid)
    assert (lain["status"], lain["already_completed"], lain["result"]) == ("accepted", True, "clean"), lain
    assert lain["makloon"] == res["makloon"] and lain["session"] == res["session"], lain
    assert await db.audit_logs.count_documents({"action": "makloon_issue_check_completed", "entity_id": o["id"]}) == 1
    # Sesudah dicek: baris tugas `Sudah dicek · tunggu kirim di ERP` (bukan tugas lagi); snapshot boleh cek ulang.
    t = (await _tugas(klien, d))[0]
    assert (t["status"], t["status_label"], t["counts_as_task"], t["done_count"]) == (
        "checked", "Sudah dicek · tunggu kirim di ERP", False, 3), t
    s = await klien.get("/api/handheld/tasks/summary", headers=d["kepala_c5"])
    assert next(k for k in s.json()["kinds"] if k["code"] == KIND)["open_count"] == 0
    snap = await _snapshot(klien, d, plan["id"])
    assert (snap["needs_start"], snap["closed"], snap["session_id"]) == (True, False, None), snap
    lc = snap["makloon"]["last_check"]
    assert (lc["result"], lc["shipped_qty"], lc["shipped_count"], lc["kembalikan_count"], lc["dalam_toleransi"]) == (
        "clean", 600, 3, 0, True), lc


async def test_GRG5_U6_regresi_jenis_lama(klien, kepala_admin, db, dunia_grg):
    """Cek muat SO (`outbound_so`) di perangkat yang sama: jawaban batch tanpa field radio = kunci lama persis
    (`KUNCI_HASIL_LAMA`), Selesaikan = bentuk lama; tidak ada kunci `makloon` di mana pun."""
    d = await _gudang(db, klien, kepala_admin, dunia_grg)
    so, sid, rid, tid, own, asing = (f"so_grg5{uuid.uuid4().hex[:8]}", f"rvs_grg5{uuid.uuid4().hex[:8]}",
                                     f"roll_grg5{uuid.uuid4().hex[:8]}", f"rtag_grg5{uuid.uuid4().hex[:8]}",
                                     epc_acak(), epc_acak())
    await db.sales_orders.insert_one({"id": so, "number": f"SO-{so[-8:]}", "entity_id": KSC})
    await db.inventory_rolls.insert_one({"id": rid, "roll_no": f"R-{rid[-6:]}", "warehouse_id": d["wh"],
                                         "owner_entity_id": KSC, "status": "committed", "length_remaining": 25.0,
                                         "rfid_tag_id": tid, "reserved_ref": {"type": "sales_order", "id": so},
                                         "updated_at": "2026-12-09T08:00:00+07:00"})
    await db.rfid_tags.insert_one({"id": tid, "epc": own, "status": "active", "roll_id": rid})
    await db.rfid_verify_sessions.insert_one({
        "id": sid, "kind": "loading_check", "order_id": so, "so_number": f"SO-{so[-8:]}", "print_job_id": None,
        "owner_entity_id": KSC, "warehouse_id": d["wh"], "status": "open", "scanned_epcs": [], "missing": [],
        "extra": [], "expected": [{"epc": own, "roll_id": rid, "roll_no": f"R-{rid[-6:]}"}], "untagged": [],
        "untagged_resolved": []})
    doc = f"{so}~{d['wh']}"
    out = await _kirim(klien, d, {"client_batch_id": f"grg5-{uuid.uuid4()}", "kind": "outbound_so", "doc_id": doc,
                                  "session_id": sid, "reads": [{"epc": own}, {"epc": asing, "rssi": -40}]})
    assert set(out) == KUNCI_HASIL_LAMA, set(out) ^ KUNCI_HASIL_LAMA
    assert _hasil(out) == {own: "matched", asing: "extra"}
    r = await klien.post(f"/api/handheld/tasks/outbound_so/{doc}/complete", headers=d["kepala_c5"],
                         json={"client_request_id": f"grg5-c-{uuid.uuid4()}", "session_id": sid})
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"status", "result", "session", "client_request_id", "server_time", "replay"}, r.json()
    assert r.json()["result"] == "with_issues"


async def test_GRG5_U7_daftar_diubah_saat_offline(klien, kepala_admin, db, dunia_grg):
    """Review Focus 2 — snapshot versi A; admin mengganti roll 130 dengan 240 (daftar tetap `loading`, harapan sesi ikut
    berubah). Batch berisi EPC 130 TANPA RSSI (= kuat) + versi A → `snapshot_stale`, 130 = asing (merah). Snapshot
    baru memuat 240 `pending`, tanpa 130."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    r240 = await roll(db, d, 240)
    a = await _snapshot(klien, d, plan["id"], start=True)
    sid = a["session_id"]
    r = await klien.post(_url(o), headers=kepala_admin, json={
        "warehouse_id": d["wh"], "roll_ids": [rr[250]["id"], rr[180]["id"], rr[170]["id"], r240["id"]], "rev": 1})
    assert r.status_code == 200, r.text
    assert (r.json()["plan"]["status"], r.json()["plan"]["session_id"], r.json()["plan"]["rev"]) == ("loading", sid, 2)
    out = await _kirim(klien, d, _badan(plan["id"], sid, [(rr[130]["epc"], None)], snapshot_version=a["version"]))
    assert out["status"] == "accepted" and out["snapshot_stale"] is True, out
    assert out["current_version"] and out["current_version"] != a["version"]
    assert _hasil(out) == {rr[130]["epc"]: "extra"}, out["items"]
    b = await _snapshot(klien, d, plan["id"])
    assert b["version"] == out["current_version"] and b["session_id"] == sid
    assert {x["roll_id"]: x["state"] for x in b["rows"]} == {
        rr[250]["id"]: "pending", rr[180]["id"]: "pending", rr[170]["id"]: "pending", r240["id"]: "pending"}, b["rows"]
    assert next(x for x in b["rows"] if x["roll_id"] == r240["id"])["qty"] == 240


async def test_GRG5_U8_spk_batal_saat_sesi(klien, kepala_admin, db, dunia_grg):
    """Review Focus 4 — sesi terbuka, SPK dibatalkan. Batch C5 berikutnya: daftar disinkron lebih dulu (`cancelled`,
    sesi ikut `cancelled`) → konflik `DOC_CLOSED`; Selesaikan juga konflik. Tidak ada roll bergerak."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    sid = (await _snapshot(klien, d, plan["id"], start=True))["session_id"]
    out = await _kirim(klien, d, _badan(plan["id"], sid, [(rr[250]["epc"], -50)]))
    assert out["status"] == "accepted"
    r = await klien.post(f"/api/makloon-orders/{o['id']}/cancel", headers=kepala_admin,
                         json={"reason": "batal uji GRG5"})
    assert r.status_code == 200, r.text
    out = await _kirim(klien, d, _badan(plan["id"], sid, [(rr[180]["epc"], -50)]))
    assert out["status"] == "conflict" and out["error"]["code"] == "DOC_CLOSED", out
    p = await _plan(db, plan["id"])
    assert (p["status"], "aktif" in p) == ("cancelled", False), p
    sess = await _sesi(db, sid)
    assert sess["status"] == "cancelled" and rr[180]["epc"] not in sess["scanned_epcs"], sess
    res = await _selesaikan(klien, d, plan["id"], sid)
    assert res["status"] == "conflict" and res["error"]["code"] == "DOC_CLOSED", res
    assert p.get("check") is None
    for p_ in PANJANG:
        x = await db.inventory_rolls.find_one({"id": rr[p_]["id"]}, {"_id": 0, "status": 1, "warehouse_id": 1,
                                                                     "length_remaining": 1})
        assert (x["status"], x["warehouse_id"], x["length_remaining"]) == ("available", d["wh"], p_), x
    snap = await _snapshot(klien, d, plan["id"])
    assert (snap["closed"], snap["rows"], snap["status"], snap["offline_allowed"]) == (
        True, [], "cancelled", False), snap
    assert await _tugas(klien, d) == []


async def test_GRG5_U9_izin_jenis(klien, kepala_admin, db, dunia_grg, akun, sesi, peran_tanpa_acuan):
    """Izin jenis tugas = `wms.update` (sama dengan cek muat SO). Operator tanpa `wms.update` → 403
    `PERMISSION_DENIED` di daftar, snapshot, batch, Selesaikan; `/me` menandai jenis ini tidak boleh."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    u = await akun(await peran_tanpa_acuan({"wms": ["view", "scan"]}, label="GRG5 tanpa wms.update"))
    h = {"Authorization": (await sesi(u))["Authorization"], "X-Device-Key": d["perangkat"]["key"]}
    for r in (await klien.get("/api/handheld/tasks", headers=h, params={"kind": KIND}),
              await klien.get(f"/api/handheld/tasks/{KIND}/{plan['id']}/expected", headers=h, params={"start": "true"}),
              await klien.post("/api/handheld/batches", headers=h,
                               json=_badan(plan["id"], "rvs_x", [(rr[250]["epc"], -50)])),
              await klien.post(f"/api/handheld/tasks/{KIND}/{plan['id']}/complete", headers=h,
                               json={"client_request_id": f"grg5-c-{uuid.uuid4()}", "session_id": "rvs_x"})):
        assert r.status_code == 403 and r.json()["detail"]["code"] == "PERMISSION_DENIED", r.text
    assert (await _plan(db, plan["id"]))["status"] == "draft", "tanpa izin tidak memulai sesi"
    me = await klien.get("/api/handheld/me", headers=h)
    assert me.status_code == 200, me.text
    jenis = {k["code"]: k for k in me.json()["kinds"]}
    assert (jenis[KIND]["allowed"], jenis[KIND]["permission"]) == (False, "wms.update")
    assert jenis["cycle_count"]["allowed"] is True, "jenis lama ber-izin wms.scan tetap boleh"


async def test_GRG5_U10_batal_cek_balapan(klien, kepala_admin, db, dunia_grg, monkeypatch):
    """Perbaikan T4 `batal_cek`: CAS daftar meleset padahal daftar masih aktif → 409 `CEK_MUAT_TIDAK_BERJALAN`, tanpa
    audit dan tanpa mengubah daftar. (a) C5 menyelesaikan cek di antara baca dan tulis batal; (b) klik ganda."""
    from services import makloon_cek_muat as cm
    from services import makloon_daftar_kirim as dk

    async def _audit_batal(plan_id: str) -> int:
        return await db.audit_logs.count_documents({"action": "makloon_issue_plan_check_cancelled",
                                                    "entity_id": plan_id})

    # (a) potret `loading` dibaca, lalu C5 menyelesaikan cek → batal memakai potret basi
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    sid = (await _snapshot(klien, d, plan["id"], start=True))["session_id"]
    basi = await _plan(db, plan["id"])
    await _kirim(klien, d, _badan(plan["id"], sid, [(rr[p]["epc"], -50) for p in (250, 180, 170)]))
    assert (await _selesaikan(klien, d, plan["id"], sid))["result"] == "clean"

    async def _potret_basi(mko_id, seq, oleh):
        return dict(basi)
    monkeypatch.setattr(dk, "_aktif_tersinkron", _potret_basi)
    with pytest.raises(HTTPException) as exc:
        await cm.batal_cek(o["id"], 1, alasan="salah mulai sesi", actor_name="Admin Uji GRG5")
    assert (exc.value.status_code, exc.value.detail["code"]) == (409, "CEK_MUAT_TIDAK_BERJALAN"), exc.value.detail
    monkeypatch.undo()
    p = await _plan(db, plan["id"])
    assert (p["status"], p["check"]["result"], p["history"][-1]["event"]) == ("checked", "clean", "cek_muat"), p
    assert await _audit_batal(plan["id"]) == 0

    # (b) klik ganda: batal pertama sah, batal kedua membawa potret `loading` yang sama
    d2, rr2, o2, plan2 = await _siapkan(db, klien, kepala_admin, dunia_grg)
    await _snapshot(klien, d2, plan2["id"], start=True)
    basi2 = await _plan(db, plan2["id"])
    r = await klien.post(_url(o2, "/check/cancel"), headers=kepala_admin, json={"alasan": "salah mulai sesi"})
    assert r.status_code == 200 and r.json()["plan"]["status"] == "draft", r.text

    async def _potret_basi2(mko_id, seq, oleh):
        return dict(basi2)
    monkeypatch.setattr(dk, "_aktif_tersinkron", _potret_basi2)
    with pytest.raises(HTTPException) as exc:
        await cm.batal_cek(o2["id"], 1, alasan="salah mulai sesi", actor_name="Admin Uji GRG5")
    assert (exc.value.status_code, exc.value.detail["code"]) == (409, "CEK_MUAT_TIDAK_BERJALAN"), exc.value.detail
    monkeypatch.undo()
    assert await _audit_batal(plan2["id"]) == 1
    assert (await _plan(db, plan2["id"]))["status"] == "draft"


async def test_GRG5_U11_sinyal_dan_pt_dokumen(klien, kepala_admin, db, dunia_grg):
    """Sinyal seketika: rute `/api/handheld/` membawa topik `makloon-orders` (panel daftar kirim web); `/presence` tetap
    hanya `presence`. PT dokumen (tanda sinyal) = PT daftar; daftar tidak ada → []."""
    from services import handheld_tasks
    from services.handheld_core import HandheldCtx
    from services.live_topics import topics_for
    for path in ("/api/handheld/batches", f"/api/handheld/tasks/{KIND}/mip_0123456789ab/complete"):
        assert "makloon-orders" in topics_for(path), path
    assert topics_for("/api/handheld/presence") == ["presence"]
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    ctx = HandheldCtx(device={}, user={}, entity_ids=[KSC], warehouses=[], user_warehouse_ids=None)
    assert await handheld_tasks.doc_entities(ctx, KIND, plan["id"]) == [KSC]
    assert await handheld_tasks.doc_entities(ctx, KIND, "mip_tidak_ada") == []
    assert await handheld_tasks.doc_entities(ctx, KIND, "") == []


async def test_GRG5_U12_apk_lama_tanpa_makloon(klien, kepala_admin, db, dunia_grg):
    """Spec §11 (ulasan T5, Important 1) — APK 0.2.0-lab memilih tab Tugas dari ringkasan tanpa memeriksa jenis yang
    dikenalnya. Klien yang versinya DIKETAHUI < 0.3.0 tidak menerima `outbound_makloon` di `kinds` (`/device/config`,
    `/me`, `/session/start`, `/tasks/summary`); delapan jenis lama tetap sama (isi & urutan). Versi tidak diketahui →
    tetap tampil. Sumber versi: laporan permintaan itu → laporan terakhir alat (/device/config) → sesi operator terbuka."""
    from services import handheld_makloon as hm
    assert [hm.apk_lama(v) for v in ("0.2.0-lab", "0.2", "0.1.9", "v0.2.5", " 0.2.0")] == [True] * 5
    assert [hm.apk_lama(v) for v in ("0.3.0-lab", "0.3.0", "0.10.0", "1", "", None, "lab-build")] == [False] * 7
    lama = [k for k, _, _ in LAMA]
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)   # satu daftar draft → open_count 1 bila tampil
    key = d["perangkat"]["key"]

    async def jenis(app_version=None):
        q = {} if app_version is None else {"app_version": app_version}
        cfg = (await klien.get("/api/handheld/device/config", headers={"X-Device-Key": key}, params=q)).json()
        me = (await klien.get("/api/handheld/me", headers=d["kepala_c5"])).json()
        s = (await klien.get("/api/handheld/tasks/summary", headers=d["kepala_c5"])).json()
        return cfg["kinds"], [k["code"] for k in me["kinds"]], s["kinds"]

    cfg, me, ring = await jenis("0.2.0-lab")
    assert [(k["code"], k["label"], k["complete"]) for k in cfg] == LAMA, cfg
    assert me == lama and [k["code"] for k in ring] == lama, (me, ring)
    cfg, me, ring_baru = await jenis("0.3.0-lab")
    assert [(k["code"], k["label"], k["complete"]) for k in cfg] == LAMA + [(KIND, "Keluar · Makloon", True)]
    assert me == lama + [KIND] and ring_baru[-1]["code"] == KIND and ring_baru[-1]["open_count"] == 1, ring_baru
    assert ring == ring_baru[:-1], "jenis lama tidak berubah (izin, open_count, urutan)"
    cfg, me, _ = await jenis()   # tanpa app_version → laporan terakhir alat (0.3.0-lab)
    assert cfg[-1]["code"] == KIND and me[-1] == KIND

    # Alat tanpa laporan versi: sesi operator /session/start menjadi sumbernya; lalu APK diperbarui tanpa login ulang →
    # /device/config (dipanggil APK tiap aplikasi mulai) melaporkan 0.3.0-lab → jenis tampil lagi.
    d2 = await _gudang(db, klien, kepala_admin, dunia_grg)
    r = await klien.post("/api/handheld/session/start", headers=d2["kepala_c5"], json={"app_version": "0.2.0-lab"})
    assert r.status_code == 200, r.text
    assert [k["code"] for k in r.json()["kinds"]] == lama
    s = (await klien.get("/api/handheld/tasks/summary", headers=d2["kepala_c5"])).json()
    assert [k["code"] for k in s["kinds"]] == lama
    r = await klien.get("/api/handheld/device/config", headers={"X-Device-Key": d2["perangkat"]["key"]},
                        params={"app_version": "0.3.0-lab"})
    assert r.json()["kinds"][-1]["code"] == KIND
    s = (await klien.get("/api/handheld/tasks/summary", headers=d2["kepala_c5"])).json()
    assert [k["code"] for k in s["kinds"]] == lama + [KIND]
    r = await klien.post("/api/handheld/session/start", headers=d2["kepala_c5"], json={"app_version": "0.3.0-lab"})
    assert [k["code"] for k in r.json()["kinds"]] == lama + [KIND]
