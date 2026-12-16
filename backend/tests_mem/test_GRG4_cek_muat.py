"""GRG-T4 — sesi cek muat C5 kirim bahan makloon (`rfid_verify_sessions` kind `makloon_loading`): mulai, hasil per roll
terbaca, kembalikan, tidak dimuat, manifest, batal cek, segarkan harapan; cabang `checked` di `kirim` (Task 3)
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §7.2–§7.3, §8.1, §12 KP-10).

Daftar 4 roll 250 / 180 / 170 / 130 = 730 yard (rak A-01). SPK 600 yard, toleransi bawaan 3 % → batas
600 × 0,97 = 582 s.d. 600 × 1,03 = 618 yard. Pindaian lewat `rfid_print_service.scan_session` (sumber `device` = bukti
perangkat). Tiap kasus memakai produk greige sendiri (`produk_baru`) + roll + SPK + daftar baru.

    python -m pytest backend/tests_mem/test_GRG4_cek_muat.py -n 0 -q
"""
from typing import Any, Dict, List

import pytest
from fastapi import HTTPException

from pembantu_grg import KSC, dunia_grg, produk_baru, roll, spk  # noqa: F401 — `dunia_grg` = fixture modul

PANJANG = (250, 180, 170, 130)
OLEH = "Operator Uji GRG4"
ALAT = "C5-GRG"
KIND = "makloon_loading"
KUNCI_CEK = {"session_id", "result", "shipped_roll_ids", "shipped_qty", "shipped_count", "tidak_dimuat", "kembalikan",
             "excluded_count", "nearby_count", "manifest", "dalam_toleransi", "selisih_qty", "selisih_pct",
             "checked_at", "checked_by", "device"}
T_TIDAK_BERSIH_1 = "Cek muat TIDAK BERSIH: 1 roll bukan daftar harus dikembalikan — ulangi cek muat."
T_LUAP = "Cek muat TIDAK BERSIH: pindaian tidak lengkap/meluap — ulangi cek muat."


def _url(o, akhir: str = "") -> str:
    return f"/api/makloon-orders/{o['id']}/steps/1/issue-plan{akhir}"


async def _siapkan(db, klien, h, d0, qty=600):
    """Produk baru → roll 250/180/170/130 → SPK `qty` → daftar 4 roll (draft, rev 1)."""
    d = await produk_baru(db, d0)
    rr = {}
    for p in PANJANG:
        rr[p] = await roll(db, d, p)
    o = await spk(klien, h, d, qty)
    r = await klien.post(_url(o), headers=h, json={"warehouse_id": d["wh"], "roll_ids": [rr[p]["id"] for p in PANJANG]})
    assert r.status_code == 200, r.text
    plan = r.json()["plan"]
    assert (plan["status"], plan["rev"], plan["total_qty"]) == ("draft", 1, 730), plan
    return d, rr, o, plan


async def _mulai(plan_id: str, oleh: str = OLEH) -> Dict[str, Any]:
    from services import makloon_cek_muat as cm
    return await cm.mulai(plan_id, actor_name=oleh, entity_ids=[KSC])


async def _selesai(sid: str) -> Dict[str, Any]:
    from services import makloon_cek_muat as cm
    return await cm.selesai(sid, entity_ids=[KSC], actor_name=OLEH, device_name=ALAT)


async def _pindai(sid: str, rolls: List[Dict[str, Any]], source: str = "device") -> Dict[str, Any]:
    from services import rfid_print_service as rps
    return await rps.scan_session(sid, [r["epc"] for r in rolls], [KSC], [KIND], source=source, actor=OLEH,
                                  device_name=ALAT)


async def _plan(db, plan_id: str) -> Dict[str, Any]:
    return await db.makloon_issue_plans.find_one({"id": plan_id}, {"_id": 0})


async def _sesi(db, sid: str) -> Dict[str, Any]:
    return await db.rfid_verify_sessions.find_one({"id": sid}, {"_id": 0})


async def _langkah(db, o) -> Dict[str, Any]:
    return (await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0}))["steps"][0]


async def _status_roll(db, r) -> str:
    return (await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0, "status": 1}))["status"]


async def _kirim(klien, h, o, **body):
    return await klien.post(_url(o, "/issue"), headers=h, json=body)


def _detail(r) -> Dict[str, Any]:
    d = r.json().get("detail")
    return d if isinstance(d, dict) else {}


async def _nama_admin(db) -> str:
    return (await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0, "name": 1}))["name"]


async def _cek_bersih_600(db, klien, h, d0):
    """Alur U2: pindai 250 + 180 + 170 (bukti perangkat) → selesai → daftar `checked`."""
    d, rr, o, plan = await _siapkan(db, klien, h, d0)
    s = await _mulai(plan["id"])
    await _pindai(s["id"], [rr[250], rr[180], rr[170]])
    res = await _selesai(s["id"])
    return d, rr, o, plan, s, res


async def _sim(klien, h, nyala: bool) -> None:
    if nyala:
        r = await klien.put("/api/config/values", headers=h, json={"items": [{
            "key": "wms.rfid_simulation", "value": True, "scope_type": "entity", "scope_id": KSC,
            "reason": "uji GRG4 simulasi cek muat"}]})
    else:
        r = await klien.post("/api/config/values/clear", headers=h, json={
            "key": "wms.rfid_simulation", "scope_type": "entity", "scope_id": KSC,
            "reason": "pulihkan sesudah uji GRG4"})
    assert r.status_code == 200, r.text


async def test_GRG4_U1_mulai_idempoten(klien, kepala_admin, db, dunia_grg):
    """`mulai` dua kali → sesi yang sama; harapan = 4 EPC roll daftar (dengan nomor roll); daftar `loading`."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    s1 = await _mulai(plan["id"])
    s2 = await _mulai(plan["id"])
    assert s1["id"] == s2["id"] and s1["id"].startswith("rvs_"), (s1, s2)
    assert (s1["kind"], s1["status"]) == (KIND, "open")
    assert {e["epc"]: e["roll_no"] for e in s1["expected"]} == {rr[p]["epc"]: rr[p]["roll_no"] for p in PANJANG}
    assert {e["roll_id"] for e in s1["expected"]} == {rr[p]["id"] for p in PANJANG}
    assert all(e.get("product_name") for e in s1["expected"]) and s1["untagged"] == []
    assert (s1["plan_id"], s1["mko_id"], s1["mko_number"], s1["step_seq"], s1["owner_entity_id"],
            s1["warehouse_id"]) == (plan["id"], o["id"], o["mko_number"], 1, KSC, d["wh"]), s1
    assert (s1["expected_count"], s1["matched_count"]) == (4, 0)
    p = await _plan(db, plan["id"])
    assert (p["status"], p["session_id"], p["aktif"], p["rev"]) == ("loading", s1["id"], True, 1), p
    assert p["history"][-1]["event"] == "mulai_cek"
    assert await db.rfid_verify_sessions.count_documents({"plan_id": plan["id"]}) == 1
    g = (await klien.get(_url(o), headers=kepala_admin)).json()["plan"]
    assert g["status"] == "loading" and g["cek"] == {"open": True, "matched": 0, "expected": 4}, g
    assert await db.audit_logs.count_documents({"action": "makloon_issue_plan_check_started",
                                                "entity_id": plan["id"]}) == 1


async def test_GRG4_U2_bersih_sebagian_dimuat(klien, kepala_admin, db, dunia_grg):
    """Pindai 250 / 180 / 170 → selesai. Hitungan: 250 + 180 + 170 = 600 → di dalam 582–618, selisih 0. Roll 130 tidak
    terbaca → `tidak_dimuat` (hasil tetap bersih, KP-10)."""
    d, rr, o, plan, s, res = await _cek_bersih_600(db, klien, kepala_admin, dunia_grg)
    assert res["result"] == "clean", res
    assert res["makloon"] == {"shipped_qty": 600, "shipped_count": 3, "dalam_toleransi": True, "selisih_pct": 0,
                              "kembalikan_count": 0}, res
    assert res["session"] == {"id": s["id"], "status": "completed", "result": "clean", "expected": 4, "matched": 3,
                              "missing": 1, "extra": 0}, res
    p = await _plan(db, plan["id"])
    c = p["check"]
    assert (p["status"], p["session_id"], p["aktif"]) == ("checked", s["id"], True), p
    assert set(c) == KUNCI_CEK, sorted(c)
    tiga = [rr[250]["id"], rr[180]["id"], rr[170]["id"]]
    assert sorted(c["shipped_roll_ids"]) == sorted(tiga)
    assert (c["shipped_count"], c["shipped_qty"], c["dalam_toleransi"], c["selisih_qty"], c["selisih_pct"]) == (
        3, 600, True, 0, 0), c
    assert [x["roll_id"] for x in c["tidak_dimuat"]] == [rr[130]["id"]]
    assert (c["tidak_dimuat"][0]["roll_no"], c["tidak_dimuat"][0]["length"]) == (rr[130]["roll_no"], 130)
    assert c["kembalikan"] == [] and c["result"] == "clean" and c["session_id"] == s["id"]
    assert sorted(c["manifest"], key=lambda m: m["roll_id"]) == sorted(
        ({"roll_id": rr[q]["id"], "length": q} for q in (250, 180, 170)), key=lambda m: m["roll_id"])
    assert (c["checked_by"], c["device"], c["excluded_count"], c["nearby_count"]) == (OLEH, ALAT, 0, 0)
    assert c["checked_at"]
    sess = await _sesi(db, s["id"])
    assert (sess["status"], sess["result"]) == ("completed", "clean") and "saga_lock" not in sess, sess
    assert p["history"][-1]["event"] == "cek_muat"
    g = (await klien.get(_url(o), headers=kepala_admin)).json()["plan"]
    assert g["kirim"] == {"roll_count": 3, "qty": 600} and g["dalam_toleransi"] is True, g
    assert g["cek"]["open"] is False
    assert await db.audit_logs.count_documents({"action": "makloon_issue_plan_checked", "entity_id": plan["id"]}) == 1


async def test_GRG4_U3_asing_kotor(klien, kepala_admin, db, dunia_grg):
    """Cek pertama hanya 250 (bersih, 250 < 582 → disetujui) → mulai lagi dari `checked`: hasil lama ke riwayat (1),
    persetujuan dihapus. Pindai 3 roll daftar + 1 roll lain gudang (240) → `with_issues`, `kembalikan` = roll 240 →
    kirim 409 `CEK_MUAT_TIDAK_BERSIH` (1 roll)."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    asing = await roll(db, d, 240)
    s1 = await _mulai(plan["id"])
    await _pindai(s1["id"], [rr[250]])
    assert (await _selesai(s1["id"]))["result"] == "clean"
    r = await klien.post(_url(o, "/approve"), headers=kepala_admin, json={"alasan": "mitra minta sebagian dulu"})
    assert r.status_code == 200 and r.json()["plan"]["approval"]["session_id"] == s1["id"], r.text
    s2 = await _mulai(plan["id"])
    assert s2["id"] != s1["id"]
    p = await _plan(db, plan["id"])
    assert (p["status"], p["session_id"], p["check"], p["approval"]) == ("loading", s2["id"], None, None), p
    assert len(p["checks_riwayat"]) == 1 and p["checks_riwayat"][0]["session_id"] == s1["id"]
    await _pindai(s2["id"], [rr[250], rr[180], rr[170], asing])
    res = await _selesai(s2["id"])
    assert res["result"] == "with_issues" and res["makloon"]["kembalikan_count"] == 1, res
    c = (await _plan(db, plan["id"]))["check"]
    assert c["kembalikan"] == [{"epc": asing["epc"], "roll_no": asing["roll_no"], "sumber": "asing"}], c
    assert c["shipped_count"] == 3 and asing["id"] not in c["shipped_roll_ids"]
    r = await _kirim(klien, kepala_admin, o)
    assert r.status_code == 409, r.text
    assert _detail(r) == {"code": "CEK_MUAT_TIDAK_BERSIH", "message": T_TIDAK_BERSIH_1}, r.json()
    assert (await _langkah(db, o))["status"] == "pending"
    for x in (rr[250], rr[180], rr[170], asing):
        assert await _status_roll(db, x) == "available"


async def test_GRG4_U4_manual_bukan_bukti(klien, kepala_admin, db, dunia_grg):
    """250 hanya diketik (`manual`), 180 dari perangkat → yang dikirim hanya 180. Hitungan: 180 < batas bawah 582 →
    di luar toleransi; selisih 180 − 600 = −420 = −70 %. Roll 250 `tidak_dimuat` (alasan manual), bukan `kembalikan`."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    s = await _mulai(plan["id"])
    await _pindai(s["id"], [rr[250]], source="manual")
    await _pindai(s["id"], [rr[180]])
    res = await _selesai(s["id"])
    c = (await _plan(db, plan["id"]))["check"]
    assert c["shipped_roll_ids"] == [rr[180]["id"]], c
    assert (c["shipped_qty"], c["dalam_toleransi"], c["selisih_qty"], c["selisih_pct"]) == (180, False, -420, -70), c
    assert res["result"] == "clean" and c["kembalikan"] == []
    alasan = {x["roll_id"]: x["alasan"] for x in c["tidak_dimuat"]}
    assert alasan == {rr[250]["id"]: "manual", rr[170]["id"]: "tidak_terbaca", rr[130]["id"]: "tidak_terbaca"}, alasan


async def test_GRG4_U5_simulasi(klien, kepala_admin, db, dunia_grg):
    """Pindaian simulasi → `simulated`. Kirim saat mode simulasi PT mati → 409 `CEK_MUAT_SIMULASI`; dinyalakan → lolos.
    R6: simulasi dengan roll asing → `CEK_MUAT_TIDAK_BERSIH`, mode simulasi mati maupun menyala."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    s = await _mulai(plan["id"])
    await _pindai(s["id"], [rr[250], rr[180], rr[170]], source="simulated")
    assert (await _selesai(s["id"]))["result"] == "simulated"
    r = await _kirim(klien, kepala_admin, o)
    assert r.status_code == 409, r.text
    assert _detail(r) == {"code": "CEK_MUAT_SIMULASI",
                          "message": "Cek muat hanya berisi pindaian simulasi — ulangi dengan handheld."}, r.json()
    # simulasi + roll asing (daftar lain)
    d2, rr2, o2, plan2 = await _siapkan(db, klien, kepala_admin, dunia_grg)
    asing = await roll(db, d2, 240)
    s2 = await _mulai(plan2["id"])
    await _pindai(s2["id"], [rr2[250], rr2[180], rr2[170], asing], source="simulated")
    assert (await _selesai(s2["id"]))["result"] == "simulated"
    r = await _kirim(klien, kepala_admin, o2)
    assert r.status_code == 409 and _detail(r) == {"code": "CEK_MUAT_TIDAK_BERSIH", "message": T_TIDAK_BERSIH_1}, r.text
    await _sim(klien, kepala_admin, True)
    try:
        r = await _kirim(klien, kepala_admin, o2)
        assert r.status_code == 409 and _detail(r)["code"] == "CEK_MUAT_TIDAK_BERSIH", r.text
        r = await _kirim(klien, kepala_admin, o)
        assert r.status_code == 200, r.text
    finally:
        await _sim(klien, kepala_admin, False)
    s1 = await _langkah(db, o)
    assert s1["status"] == "issued" and sorted(s1["issued_roll_ids"]) == sorted(
        rr[q]["id"] for q in (250, 180, 170)), s1
    assert (await _langkah(db, o2))["status"] == "pending"


async def test_GRG4_U6_roll_berubah(klien, kepala_admin, db, dunia_grg):
    """Review Focus 5 — sesudah cek bersih, panjang roll 180 dikoreksi jadi 175 → kirim 409 `ROLL_BERUBAH_SESUDAH_CEK`
    menyebut nomornya; tidak ada roll pindah."""
    d, rr, o, plan, s, res = await _cek_bersih_600(db, klien, kepala_admin, dunia_grg)
    assert res["result"] == "clean"
    await db.inventory_rolls.update_one({"id": rr[180]["id"]}, {"$set": {"length_remaining": 175.0}})
    r = await _kirim(klien, kepala_admin, o)
    assert r.status_code == 409, r.text
    assert _detail(r) == {"code": "ROLL_BERUBAH_SESUDAH_CEK",
                          "message": f"Roll {rr[180]['roll_no']} berubah sesudah cek muat — ulangi cek muat."}, r.json()
    for q in PANJANG:
        assert await _status_roll(db, rr[q]) == "available"
    assert (await _langkah(db, o))["status"] == "pending"
    assert (await _plan(db, plan["id"]))["status"] == "checked"


async def test_GRG4_U7_kirim_tepat_yang_terbaca(klien, kepala_admin, db, dunia_grg):
    """Cek bersih 250 + 180 + 170 = 600 → kirim: langkah `issued_roll_ids` = 3 roll terbaca; roll 130 tetap
    `available`; daftar `issued` (qty 600)."""
    d, rr, o, plan, s, res = await _cek_bersih_600(db, klien, kepala_admin, dunia_grg)
    r = await _kirim(klien, kepala_admin, o)
    assert r.status_code == 200, r.text
    tiga = sorted(rr[q]["id"] for q in (250, 180, 170))
    s1 = await _langkah(db, o)
    assert s1["status"] == "issued" and sorted(s1["issued_roll_ids"]) == tiga, s1
    assert float(s1["input_qty"]) == 600
    for q in (250, 180, 170):
        assert await _status_roll(db, rr[q]) == "subcon"
    assert await _status_roll(db, rr[130]) == "available"
    p = await _plan(db, plan["id"])
    assert p["status"] == "issued" and "aktif" not in p and sorted(p["issued"]["roll_ids"]) == tiga, p
    assert p["issued"]["qty"] == 600
    assert (await _sesi(db, s["id"]))["status"] == "completed"


async def test_GRG4_U8_ubah_saat_loading(klien, kepala_admin, db, dunia_grg):
    """Daftar `loading`: simpan ulang tanpa roll 130 + tambah roll 240 → harapan sesi = 250/180/170/240 (status tetap
    `loading`, sesi sama). Review Focus 2: roll 130 yang sudah terpindai kini bukan daftar → `kembalikan`; roll 240
    yang tidak terbaca → `tidak_dimuat`."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    r240 = await roll(db, d, 240)
    s = await _mulai(plan["id"])
    await _pindai(s["id"], [rr[130]])
    r = await klien.post(_url(o), headers=kepala_admin, json={
        "warehouse_id": d["wh"], "roll_ids": [rr[250]["id"], rr[180]["id"], rr[170]["id"], r240["id"]], "rev": 1})
    assert r.status_code == 200, r.text
    p = r.json()["plan"]
    assert (p["status"], p["session_id"], p["rev"]) == ("loading", s["id"], 2), p
    sess = await _sesi(db, s["id"])
    harap = {e["roll_id"]: e["epc"] for e in sess["expected"]}
    assert harap == {x["id"]: x["epc"] for x in (rr[250], rr[180], rr[170], r240)}, harap
    assert sess["status"] == "open" and sess["expected_refreshed_at"]
    await _pindai(s["id"], [rr[250], rr[180], rr[170]])
    res = await _selesai(s["id"])
    c = (await _plan(db, plan["id"]))["check"]
    assert res["result"] == "with_issues"
    assert c["kembalikan"] == [{"epc": rr[130]["epc"], "roll_no": rr[130]["roll_no"], "sumber": "asing"}], c
    assert [x["roll_id"] for x in c["tidak_dimuat"]] == [r240["id"]]


async def test_GRG4_U9_batal_cek(klien, kepala_admin, db, dunia_grg, akun, sesi, peran_tanpa_acuan):
    """Kirim saat `loading` → 409 `CEK_MUAT_BERJALAN`. `…/check/cancel` tanpa alasan → 400; hanya izin lihat → 403;
    dengan alasan → sesi `cancelled`, daftar `draft`. Batal kedua → 409 `CEK_MUAT_TIDAK_BERJALAN`."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    s = await _mulai(plan["id"])
    await _pindai(s["id"], [rr[250]])
    r = await _kirim(klien, kepala_admin, o)
    assert r.status_code == 409, r.text
    assert _detail(r) == {"code": "CEK_MUAT_BERJALAN", "message": "Cek muat daftar ini masih berjalan di handheld — "
                                                                  "selesaikan atau batalkan dulu."}, r.json()
    r = await klien.post(_url(o, "/check/cancel"), headers=kepala_admin, json={"alasan": ""})
    assert r.status_code == 400 and "Alasan" in str(r.json()["detail"]), r.text
    lihat = await sesi(await akun(await peran_tanpa_acuan({"makloon_order": ["view"]})))
    r = await klien.post(_url(o, "/check/cancel"), headers=lihat, json={"alasan": "salah mulai sesi"})
    assert r.status_code == 403, r.text
    r = await klien.post(_url(o, "/check/cancel"), headers=kepala_admin, json={"alasan": "salah mulai sesi"})
    assert r.status_code == 200, r.text
    p = r.json()["plan"]
    assert (p["status"], p["session_id"], p["aktif"], p["check"]) == ("draft", None, True, None), p
    assert p["history"][-1]["event"] == "batal_cek" and p["history"][-1]["note"] == "salah mulai sesi"
    sess = await _sesi(db, s["id"])
    assert (sess["status"], sess["cancel_reason"], sess["cancelled_by"]) == (
        "cancelled", "salah mulai sesi", await _nama_admin(db)), sess
    with pytest.raises(HTTPException) as exc:
        await _pindai(s["id"], [rr[180]])
    assert exc.value.status_code == 400
    r = await klien.post(_url(o, "/check/cancel"), headers=kepala_admin, json={"alasan": "salah mulai sesi"})
    assert r.status_code == 409 and _detail(r)["code"] == "CEK_MUAT_TIDAK_BERJALAN", r.text
    assert await db.audit_logs.count_documents({"action": "makloon_issue_plan_check_cancelled",
                                                "entity_id": plan["id"]}) == 1
    # sesudah batal: kirim sesuai daftar (draft) dinilai lagi — 730 > atas 618 tanpa alasan selisih → penjaga
    # toleransi (bukan lagi CEK_MUAT_BERJALAN)
    r = await _kirim(klien, kepala_admin, o)
    assert r.status_code == 409 and _detail(r).get("code") == "DI_LUAR_TOLERANSI", r.text


async def test_GRG4_U10_tidak_ada_terbaca(klien, kepala_admin, db, dunia_grg):
    """Selesai tanpa pindaian → `with_issues`, `kembalikan` kosong, 0 roll; kirim → 409 `TIDAK_ADA_ROLL_TERBACA`."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    s = await _mulai(plan["id"])
    res = await _selesai(s["id"])
    assert res["result"] == "with_issues" and res["makloon"]["shipped_count"] == 0, res
    c = (await _plan(db, plan["id"]))["check"]
    assert (c["kembalikan"], c["shipped_count"], c["shipped_qty"], c["shipped_roll_ids"]) == ([], 0, 0, []), c
    assert len(c["tidak_dimuat"]) == 4
    r = await _kirim(klien, kepala_admin, o)
    assert r.status_code == 409, r.text
    assert _detail(r) == {"code": "TIDAK_ADA_ROLL_TERBACA", "message": "Tidak ada roll daftar yang terbaca di cek muat "
                                                                       "— tidak ada yang bisa dikirim."}, r.json()


async def test_GRG4_U11_mulai_daftar_basi(klien, kepala_admin, db, dunia_grg):
    """`mulai` menyinkronkan daftar dulu: langkah sudah dikirim lewat `/issue` lama (240 + 180 + 170 = 590) → 409
    `LANGKAH_SUDAH_DIKIRIM`, daftar `cancelled`, tidak ada sesi. SPK dibatalkan → 404 `DAFTAR_KIRIM_TIDAK_ADA`."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    r240 = await roll(db, d, 240)
    r = await klien.post(f"/api/makloon-orders/{o['id']}/issue", headers=kepala_admin, json={
        "step_seq": 1, "from_warehouse_id": d["wh"], "roll_ids": [r240["id"], rr[180]["id"], rr[170]["id"]]})
    assert r.status_code == 200, r.text
    with pytest.raises(HTTPException) as exc:
        await _mulai(plan["id"])
    assert (exc.value.status_code, exc.value.detail["code"]) == (409, "LANGKAH_SUDAH_DIKIRIM"), exc.value.detail
    assert (await _plan(db, plan["id"]))["status"] == "cancelled"
    assert await db.rfid_verify_sessions.count_documents({"plan_id": plan["id"]}) == 0

    d2, rr2, o2, plan2 = await _siapkan(db, klien, kepala_admin, dunia_grg)
    r = await klien.post(f"/api/makloon-orders/{o2['id']}/cancel", headers=kepala_admin,
                         json={"reason": "batal uji GRG4"})
    assert r.status_code == 200, r.text
    with pytest.raises(HTTPException) as exc:
        await _mulai(plan2["id"])
    assert (exc.value.status_code, exc.value.detail["code"]) == (404, "DAFTAR_KIRIM_TIDAK_ADA"), exc.value.detail
    assert (await _plan(db, plan2["id"]))["status"] == "cancelled"
    assert await db.rfid_verify_sessions.count_documents({"plan_id": plan2["id"]}) == 0


async def test_GRG4_U12_mulai_kalah_cas(klien, kepala_admin, db, dunia_grg, monkeypatch):
    """Dua `mulai` bersamaan: yang kalah CAS menutup sesinya sendiri dan mengembalikan sesi pemenang (tepat satu sesi
    `open`). Daftar dibatalkan di celah baca → tulis: sesi sendiri ditutup, galat 404, tidak ada sesi `open`."""
    from services import makloon_cek_muat as cm
    from services import makloon_daftar_kirim as dk
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    asli = cm._harapan
    jejak: Dict[str, Any] = {"n": 1}

    async def _balapan(p):
        if jejak["n"]:
            jejak["n"] -= 1
            jejak["menang"] = await cm.mulai(plan["id"], actor_name="Operator Lain", entity_ids=[KSC])
        return await asli(p)
    monkeypatch.setattr(cm, "_harapan", _balapan)
    s = await _mulai(plan["id"])
    assert s["id"] == jejak["menang"]["id"] and s["status"] == "open", (s, jejak)
    semua = await db.rfid_verify_sessions.find({"plan_id": plan["id"]}, {"_id": 0}).to_list(10)
    assert sorted(x["status"] for x in semua) == ["cancelled", "open"], semua
    kalah = next(x for x in semua if x["status"] == "cancelled")
    assert kalah["id"] != s["id"] and kalah["cancelled_by"] == OLEH and kalah["cancel_reason"]
    p = await _plan(db, plan["id"])
    assert (p["status"], p["session_id"]) == ("loading", s["id"])

    d2, rr2, o2, plan2 = await _siapkan(db, klien, kepala_admin, dunia_grg)
    jejak2 = {"n": 1}

    async def _batal_di_celah(p):
        if jejak2["n"]:
            jejak2["n"] -= 1
            await dk.batal(o2["id"], 1, alasan="admin membatalkan daftar", actor={"name": "Admin Lain"})
        return await asli(p)
    monkeypatch.setattr(cm, "_harapan", _batal_di_celah)
    with pytest.raises(HTTPException) as exc:
        await _mulai(plan2["id"])
    assert (exc.value.status_code, exc.value.detail["code"]) == (404, "DAFTAR_KIRIM_TIDAK_ADA"), exc.value.detail
    semua = await db.rfid_verify_sessions.find({"plan_id": plan2["id"]}, {"_id": 0}).to_list(10)
    assert [x["status"] for x in semua] == ["cancelled"], semua
    assert (await _plan(db, plan2["id"]))["status"] == "cancelled"


async def test_GRG4_U13_selesai_daftar_mati(klien, kepala_admin, db, dunia_grg, monkeypatch):
    """`selesai` atas daftar yang tidak lagi `loading` dengan sesi ini → 409 `CEK_MUAT_TIDAK_BERLAKU`, tanpa `check`,
    sesi ditutup tanpa kunci saga: (a) SPK dibatalkan sebelum selesai; (b) daftar dibatalkan sesudah sesi diklaim."""
    from services import makloon_cek_muat as cm
    from services import makloon_daftar_kirim as dk
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    s = await _mulai(plan["id"])
    await _pindai(s["id"], [rr[250], rr[180], rr[170]])
    r = await klien.post(f"/api/makloon-orders/{o['id']}/cancel", headers=kepala_admin,
                         json={"reason": "batal uji GRG4"})
    assert r.status_code == 200, r.text
    with pytest.raises(HTTPException) as exc:
        await _selesai(s["id"])
    assert (exc.value.status_code, exc.value.detail["code"]) == (409, "CEK_MUAT_TIDAK_BERLAKU"), exc.value.detail
    p = await _plan(db, plan["id"])
    assert (p["status"], p["check"]) == ("cancelled", None), p
    sess = await _sesi(db, s["id"])
    assert sess["status"] == "cancelled" and "saga_lock" not in sess, sess

    d2, rr2, o2, plan2 = await _siapkan(db, klien, kepala_admin, dunia_grg)
    s2 = await _mulai(plan2["id"])
    await _pindai(s2["id"], [rr2[250], rr2[180], rr2[170]])
    asli_harapan = cm._harapan
    jejak = {"n": 1}

    async def _batal_sesudah_klaim(p):
        if jejak["n"]:
            jejak["n"] -= 1
            assert (await _sesi(db, s2["id"])).get("saga_lock"), "sesi harus sudah diklaim"
            await dk.batal(o2["id"], 1, alasan="admin membatalkan daftar", actor={"name": "Admin Lain"})
        return await asli_harapan(p)
    monkeypatch.setattr(cm, "_harapan", _batal_sesudah_klaim)
    with pytest.raises(HTTPException) as exc:
        await _selesai(s2["id"])
    assert (exc.value.status_code, exc.value.detail["code"]) == (409, "CEK_MUAT_TIDAK_BERLAKU"), exc.value.detail
    p = await _plan(db, plan2["id"])
    assert (p["status"], p["check"], p["cancel"]["alasan"]) == ("cancelled", None, "admin membatalkan daftar"), p
    sess = await _sesi(db, s2["id"])
    assert sess["status"] == "cancelled" and "saga_lock" not in sess, sess


async def test_GRG4_U14_luap_bukan_nol_roll(klien, kepala_admin, db, dunia_grg):
    """R6 — hasil tidak sah, `kembalikan` kosong, ada roll terbaca (daftar pengecualian ditolak meluap) → 409
    `CEK_MUAT_TIDAK_BERSIH` dengan teks luap (bukan "0 roll")."""
    d, rr, o, plan = await _siapkan(db, klien, kepala_admin, dunia_grg)
    s = await _mulai(plan["id"])
    await _pindai(s["id"], [rr[250], rr[180], rr[170]])
    await db.rfid_verify_sessions.update_one({"id": s["id"]}, {"$set": {"rejected_exclusions_overflow": True}})
    res = await _selesai(s["id"])
    c = (await _plan(db, plan["id"]))["check"]
    assert res["result"] == "with_issues" and c["kembalikan"] == [] and c["shipped_count"] == 3, (res, c)
    r = await _kirim(klien, kepala_admin, o)
    assert r.status_code == 409, r.text
    assert _detail(r) == {"code": "CEK_MUAT_TIDAK_BERSIH", "message": T_LUAP}, r.json()
    assert (await _langkah(db, o))["status"] == "pending"


def test_GRG4_U15_hitung_hasil_murni():
    """`hitung_hasil` murni (tanpa I/O). Bukti = perangkat ∪ simulasi; EPC yang hanya diketik bukan bukti dan bukan
    asing. Pengecualian ditolak ERP (EPC asing) = `kembalikan`; untuk EPC daftar diabaikan (DS-FR4).

    Roll a 100 (kini 99,5), b 200, c 50 (tanpa tag). Bukti {EA, EX}: kirim a = 99,5. Target 100, 3 % → 97–103 → di
    dalam; selisih 99,5 − 100 = −0,5 = −0,5 %."""
    from services import makloon_cek_muat as cm
    plan = {"rolls": [{"roll_id": "a", "roll_no": "A", "length": 100}, {"roll_id": "b", "roll_no": "B", "length": 200},
                      {"roll_id": "c", "roll_no": "C", "length": 50}]}
    sess = {"id": "rvs_murni", "expected": [{"epc": "EA", "roll_id": "a", "roll_no": "A"},
                                            {"epc": "EB", "roll_id": "b", "roll_no": "B"}],
            "scanned_epcs": ["EA", "EB", "EX", "EY"], "proof_epcs": ["EA", "EX"], "manual_epcs": ["EB", "EY"],
            "scan_sources": ["device", "manual"],
            "rejected_exclusions": [
                {"epc": "EZ", "roll_no": "Z", "reason": "other", "note": "x", "error": "alasan tidak sah"},
                {"epc": "EA", "roll_no": "A", "reason": "other", "note": "", "error": "milik dokumen"}],
            "excluded_reads": [{"epc": "EQ", "reason": "removed"}], "nearby_reads": [{"epc": "EN1"}, {"epc": "EN2"}]}
    now = {"a": {"id": "a", "roll_no": "A", "length_remaining": 99.5, "status": "available"},
           "b": {"id": "b", "roll_no": "B", "length_remaining": 200, "status": "available"},
           "c": {"id": "c", "roll_no": "C", "length_remaining": 50, "status": "available"}}
    c = cm.hitung_hasil(plan, sess, now, pct=3, target=100, nomor_epc={"EX": "RX"},
                        waktu="2026-12-17T03:00:00+00:00", oleh="Uji", alat="C5-X")
    assert set(c) == KUNCI_CEK
    assert (c["shipped_roll_ids"], c["shipped_qty"], c["shipped_count"]) == (["a"], 99.5, 1), c
    assert c["manifest"] == [{"roll_id": "a", "length": 99.5}]
    assert [(x["roll_id"], x["alasan"]) for x in c["tidak_dimuat"]] == [("b", "manual"), ("c", "tanpa_tag")]
    kembali = [(k["epc"], k["roll_no"], k["sumber"]) for k in c["kembalikan"]]
    assert kembali == [("EX", "RX", "asing"), ("EZ", "Z", "ditolak")], c
    assert (c["result"], c["excluded_count"], c["nearby_count"]) == ("with_issues", 1, 2)
    assert (c["dalam_toleransi"], c["selisih_qty"], c["selisih_pct"]) == (True, -0.5, -0.5)
    assert (c["session_id"], c["checked_at"], c["checked_by"], c["device"]) == (
        "rvs_murni", "2026-12-17T03:00:00+00:00", "Uji", "C5-X")
    # tanpa asing & penolakan → bersih; meluap → tidak bersih; ada sumber simulasi → `simulated`
    bersih = {**sess, "scanned_epcs": ["EA", "EB"], "rejected_exclusions": []}
    assert cm.hitung_hasil(plan, bersih, now, pct=3, target=100)["result"] == "clean"
    assert cm.hitung_hasil(plan, {**bersih, "rejected_exclusions_overflow": True}, now, pct=3,
                           target=100)["result"] == "with_issues"
    sim = {**bersih, "simulated_epcs": ["EB"], "scan_sources": ["device", "simulated"]}
    hs = cm.hitung_hasil(plan, sim, now, pct=3, target=100)
    assert hs["result"] == "simulated" and hs["shipped_roll_ids"] == ["a", "b"]   # simulasi = bukti (hasil `simulated`)
    assert hs["kembalikan"] == []
