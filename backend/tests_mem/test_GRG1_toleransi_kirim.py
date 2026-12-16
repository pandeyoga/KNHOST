"""GRG-T1 — toleransi kirim bahan makloon per PT, izin setujui selisih, penjaga `issue_step`
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §6).

SPK greige `input_qty` 600 yard, toleransi bawaan 3 % → batas 600 × (1 − 0,03) = 582 s.d. 600 × (1 + 0,03) = 618 yard.
Roll 250 / 240 / 180 / 170 / 130 / 100 yard. Tiap kasus membuat roll lalu SPK sendiri lewat `pembantu_grg` (roll
terkirim tidak dipakai ulang; SPK yang kirimnya ditolak tetap mengunci rollnya sendiri).

    python -m pytest backend/tests_mem/test_GRG1_toleransi_kirim.py -n 0 -q
"""
from typing import Any, Dict, List

import pytest
from fastapi import HTTPException

from pembantu_grg import KANDA, KSC, dunia_grg, roll, spk  # noqa: F401 — `dunia_grg` = fixture modul

KUNCI = "makloon.toleransi_kirim_pct"
IZIN = "approve_issue_deviation"


async def _roll(db, d, *panjang: float, entity: str = KSC) -> List[Dict[str, Any]]:
    return [await roll(db, d, p, entity=entity) for p in panjang]


async def _kirim(klien, h, d, mko_id: str, rolls: List[Dict[str, Any]], **lain):
    return await klien.post(f"/api/makloon-orders/{mko_id}/issue", headers=h, json={
        "step_seq": 1, "from_warehouse_id": d["wh"], "roll_ids": [r["id"] for r in rolls], **lain})


async def _atur(klien, h, nilai, *, pt: str = KSC) -> None:
    r = await klien.put("/api/config/values", headers=h, json={"items": [{
        "key": KUNCI, "value": nilai, "scope_type": "entity", "scope_id": pt, "reason": "uji GRG toleransi kirim"}]})
    assert r.status_code == 200, r.text


async def _cabut(klien, h, *, pt: str = KSC) -> None:
    r = await klien.post("/api/config/values/clear", headers=h, json={
        "key": KUNCI, "scope_type": "entity", "scope_id": pt, "reason": "pulihkan sesudah uji GRG"})
    assert r.status_code == 200, r.text


@pytest.fixture(scope="module")
async def gudang_admin(akun, sesi) -> Dict[str, Dict[str, str]]:
    """Admin gudang (peran `warehouse_admin`, tanpa izin setujui selisih) di PT KSC dan Kanda."""
    u = await akun("warehouse_admin", entitas=(KSC, KANDA))
    return {KSC: await sesi(u, entitas=KSC), KANDA: await sesi(u, entitas=KANDA), "user": u}


async def _nama_admin(db) -> str:
    return (await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0, "name": 1}))["name"]


async def test_GRG1_U1_di_dalam_batas(klien, kepala_admin, db, dunia_grg, gudang_admin):
    """250 + 180 + 170 = 600 (selisih 0) → terkirim tanpa catatan penyimpangan. SPK baru 250 + 240 + 100 = 590:
    selisih −10 = −10 ÷ 600 × 100 = −1,67 % (di dalam 582–618) → terkirim, `issue_deviation` dicatat tanpa persetujuan."""
    d = dunia_grg
    rr = await _roll(db, d, 250, 180, 170)
    o = await spk(klien, kepala_admin, d, 600)
    r = await _kirim(klien, gudang_admin[KSC], d, o["id"], rr)
    assert r.status_code == 200, r.text
    s1 = r.json()["steps"][0]
    assert s1["status"] == "issued" and s1["input_qty"] == 600 and not s1.get("issue_deviation"), s1

    rr = await _roll(db, d, 250, 240, 100)
    o = await spk(klien, kepala_admin, d, 600)
    r = await _kirim(klien, gudang_admin[KSC], d, o["id"], rr)
    assert r.status_code == 200, r.text
    s1 = r.json()["steps"][0]
    dev = s1["issue_deviation"]
    assert (dev["planned_qty"], dev["issued_qty"], dev["diff_pct"]) == (600, 590, -1.67), dev
    assert "persetujuan" not in dev, dev
    assert not [x for x in r.json()["timeline"] if x["event"] == "issue_deviation_approved"]


async def test_GRG1_U2_di_luar_ditolak(klien, kepala_admin, db, dunia_grg, gudang_admin):
    """250 + 170 + 130 = 550 → selisih −50 = −8,33 % < 582 → 409 `DI_LUAR_TOLERANSI`; tanpa tulisan apa pun."""
    d = dunia_grg
    rr = await _roll(db, d, 250, 170, 130)
    o = await spk(klien, kepala_admin, d, 600)
    jurnal = await db.journal_entries.count_documents({})
    r = await _kirim(klien, gudang_admin[KSC], d, o["id"], rr)
    assert r.status_code == 409, r.text
    det = r.json()["detail"]
    assert det["code"] == "DI_LUAR_TOLERANSI", det
    assert (det["bawah"], det["atas"], det["qty"], det["rencana"], det["toleransi_pct"]) == (582, 618, 550, 600, 3), det
    assert det["satuan"] == "yard" and det["bisa_setujui"] is False, det
    assert "Kiriman 550 yard selisih -8,33% dari SPK 600 yard" in det["message"], det["message"]
    assert "di luar toleransi 3% (582–618 yard)" in det["message"], det["message"]
    assert "Setujui kirim bahan di luar toleransi" in det["message"] and "Anda memegang izin" not in det["message"]
    simpan = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    assert simpan["steps"][0]["status"] == "pending" and float(simpan["steps"][0]["input_qty"]) == 600
    assert not simpan.get("saga_lock"), "klaim saga tidak pernah diambil"
    for x in rr:
        assert (await db.inventory_rolls.find_one({"id": x["id"]}, {"_id": 0}))["status"] == "available"
    assert await db.journal_entries.count_documents({}) == jurnal


async def test_GRG1_U3_penyetuju_dengan_alasan(klien, kepala_admin, db, dunia_grg):
    """Admin (bawaan memegang `approve_issue_deviation`) + alasan → 550 terkirim; persetujuan `langsung` memotret
    toleransi 3 %, batas 582–618, qty 550, rencana 600, selisih −8,33 %."""
    d = dunia_grg
    rr = await _roll(db, d, 250, 170, 130)
    o = await spk(klien, kepala_admin, d, 600)
    r = await _kirim(klien, kepala_admin, d, o["id"], rr, deviation_reason="mitra minta kurang")
    assert r.status_code == 200, r.text
    j = r.json()
    dev = j["steps"][0]["issue_deviation"]
    p = dev["persetujuan"]
    assert (p["sumber"], p["oleh"], p["alasan"]) == ("langsung", await _nama_admin(db), "mitra minta kurang"), p
    assert (p["toleransi_pct"], p["bawah"], p["atas"], p["qty"], p["rencana"], p["selisih_pct"]) == (
        3, 582, 618, 550, 600, -8.33), p
    assert p["pada"], p
    baris = [x for x in j["timeline"] if x["event"] == "issue_deviation_approved"]
    assert len(baris) == 1 and "mitra minta kurang" in baris[0]["note"], baris
    simpan = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    assert simpan["steps"][0]["issue_deviation"]["persetujuan"]["sumber"] == "langsung"
    assert any(x["event"] == "issue_deviation_approved" for x in simpan["timeline"])


async def test_GRG1_U4_penyetuju_tanpa_alasan(klien, kepala_admin, db, dunia_grg):
    """Admin tanpa alasan, lalu alasan 2 huruf ("ok" < 5 huruf) → 409; `bisa_setujui` True + petunjuk isi alasan."""
    d = dunia_grg
    rr = await _roll(db, d, 250, 170, 130)
    o = await spk(klien, kepala_admin, d, 600)
    for alasan in ("", "ok"):
        r = await _kirim(klien, kepala_admin, d, o["id"], rr, deviation_reason=alasan)
        assert r.status_code == 409, r.text
        det = r.json()["detail"]
        assert det["code"] == "DI_LUAR_TOLERANSI" and det["bisa_setujui"] is True, det
        assert "isi alasan selisih" in det["message"] and det["message"].endswith(
            " Anda memegang izin itu: isi alasan selisih (min. 5 huruf) lalu kirim lagi."), det["message"]
    simpan = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    assert simpan["steps"][0]["status"] == "pending"


async def test_GRG1_U5_per_pt(klien, kepala_admin, db, dunia_grg, gudang_admin):
    """Toleransi 10 % khusus KSC → batas 600 × 0,9 = 540 s.d. 600 × 1,1 = 660: 550 lolos tanpa persetujuan. PT Kanda
    tetap bawaan 3 % (582–618): 550 → 409."""
    d = dunia_grg
    await _atur(klien, kepala_admin, 10)
    try:
        rr = await _roll(db, d, 250, 170, 130)
        o = await spk(klien, kepala_admin, d, 600)
        r = await _kirim(klien, gudang_admin[KSC], d, o["id"], rr)
        assert r.status_code == 200, r.text
        dev = r.json()["steps"][0]["issue_deviation"]
        assert dev["diff_pct"] == -8.33 and "persetujuan" not in dev, dev

        rr = await _roll(db, d, 250, 170, 130, entity=KANDA)
        o = await spk(klien, kepala_admin, d, 600, entity=KANDA)
        r = await _kirim(klien, gudang_admin[KANDA], d, o["id"], rr)
        assert r.status_code == 409, r.text
        det = r.json()["detail"]
        assert (det["code"], det["toleransi_pct"], det["bawah"], det["atas"]) == ("DI_LUAR_TOLERANSI", 3, 582, 618)
    finally:
        await _cabut(klien, kepala_admin)


async def test_GRG1_U6_nol(klien, kepala_admin, db, dunia_grg, gudang_admin):
    """Toleransi 0 di KSC → batas 600–600: 590 (−1,67 %) → 409."""
    d = dunia_grg
    await _atur(klien, kepala_admin, 0)
    try:
        rr = await _roll(db, d, 250, 240, 100)
        o = await spk(klien, kepala_admin, d, 600)
        r = await _kirim(klien, gudang_admin[KSC], d, o["id"], rr)
        assert r.status_code == 409, r.text
        det = r.json()["detail"]
        assert (det["code"], det["toleransi_pct"], det["bawah"], det["atas"], det["qty"]) == (
            "DI_LUAR_TOLERANSI", 0, 600, 600, 590), det
    finally:
        await _cabut(klien, kepala_admin)


async def test_GRG1_U7_terusan_tidak_dinilai(kepala_admin, klien, db, dunia_grg):
    """Kiriman terusan dari mitra (`sent_from` terisi) tidak dinilai: 550 dari rencana 600 tetap terkirim."""
    from services.makloon_order_service import issue_step
    d = dunia_grg
    rr = await _roll(db, d, 250, 170, 130)
    o = await spk(klien, kepala_admin, d, 600)
    o = await issue_step(o["id"], 1, from_warehouse_id=d["wh"], roll_ids=[x["id"] for x in rr], actor_name="uji GRG",
                         sent_from={"kind": "mitra", "id": "x", "name": "x"})
    s1 = o["steps"][0]
    assert s1["status"] == "issued" and s1["input_qty"] == 550, s1
    assert s1["issue_deviation"]["diff_pct"] == -8.33 and "persetujuan" not in s1["issue_deviation"]


async def test_GRG1_U8_izin(klien, kepala_admin, db, dunia_grg, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    """Izin, bukan nama peran: peran kustom view + issue + approve_issue_deviation + alasan → 550 terkirim atas nama
    pemegang peran itu. Peran Manajer tanpa modul apa pun → 403 di `/issue`."""
    d = dunia_grg
    rid = await peran_tanpa_acuan({"makloon_order": ["view", "issue", IZIN]})
    u = await akun(rid)
    rr = await _roll(db, d, 250, 170, 130)
    o = await spk(klien, kepala_admin, d, 600)
    r = await _kirim(klien, await sesi(u), d, o["id"], rr, deviation_reason="mitra minta kurang")
    assert r.status_code == 200, r.text
    p = r.json()["steps"][0]["issue_deviation"]["persetujuan"]
    assert (p["sumber"], p["oleh"]) == ("langsung", u["name"]), p

    kosong = await akun(await peran_manajer_kosong())
    rr = await _roll(db, d, 250, 170, 130)
    o = await spk(klien, kepala_admin, d, 600)
    r = await _kirim(klien, await sesi(kosong), d, o["id"], rr, deviation_reason="mitra minta kurang")
    assert r.status_code == 403, r.text


async def test_GRG1_U9_registri():
    import config_registry as reg
    from access_modules import ACTION_LABEL
    from permissions_config import DEFAULT_PERMISSIONS, GRG_DEFAULT_PAIRS
    e = reg.require(KUNCI)
    assert e["default"] == 3 and (e["type"], e["min"], e["max"], e["step"], e["unit"]) == ("pct", 0, 50, 0.5, "%")
    assert (e["group"], e["section"], tuple(e["scopes"])) == ("pembelian", "makloon-kirim", ("global", "entity"))
    assert (tuple(e["permission"]), e["bertanggal"], e["risk"], e["requires_reason"]) == (
        ("makloon", "configure"), False, "high", True)
    assert e["label"] == "Batas selisih kirim bahan tanpa persetujuan"
    assert e["example"] == ("3 % · SPK 5.000 yard → 4.850–5.150 yard langsung tercatat; 4.800 yard perlu "
                            "persetujuan")
    assert "services/makloon_kirim_toleransi.py:toleransi_pct" in e["consumers"]
    assert reg.eksplisit(KUNCI) >= {"permission", "scopes", "bertanggal"}
    seksi = [s["id"] for s in next(g for g in reg.GROUPS if g["id"] == "pembelian")["sections"]]
    assert seksi[seksi.index("makloon-hasil") + 1] == "makloon-kirim", seksi
    for peran in ("admin", "manager", "finance"):
        assert IZIN in DEFAULT_PERMISSIONS[peran]["makloon_order"], peran
        assert IZIN in GRG_DEFAULT_PAIRS[peran]["makloon_order"], peran
    assert ACTION_LABEL[f"makloon_order.{IZIN}"] == "Setujui kirim bahan di luar toleransi"


async def test_GRG1_U10_hitungan_murni(monkeypatch):
    """Batas dibulatkan 2 desimal, ε 0,005; target 0 → selisih % 0; pengaturan gagal dibaca → bawaan registri 3."""
    from services import config_resolver
    from services import makloon_kirim_toleransi as tol
    assert tol.KUNCI == KUNCI
    assert tol.batas(600, 3) == (582.0, 618.0)
    assert tol.batas(5000, 3) == (4850.0, 5150.0)
    assert tol.batas(333.33, 2) == (326.66, 340.0)   # 333,33 × 0,98 = 326,6634 → 326,66; × 1,02 = 339,9966 → 340,00
    assert tol.dalam_batas(582, 582, 618) and tol.dalam_batas(618.004, 582, 618)
    assert not tol.dalam_batas(581.99, 582, 618) and not tol.dalam_batas(618.01, 582, 618)
    assert tol.selisih(590, 600) == (-10.0, -1.67)
    assert tol.selisih(5, 0) == (5.0, 0.0)

    async def _gagal(*_a, **_k):
        raise RuntimeError("uji: penyimpanan pengaturan tidak terbaca")
    monkeypatch.setattr(config_resolver, "value_of", _gagal)
    assert await tol.toleransi_pct(KSC) == 3.0


async def test_GRG1_U11_persetujuan_daftar(dunia_grg):
    """`persetujuan_daftar` (approval daftar kirim, spec §7.3) sah hanya untuk roll yang sama (urutan bebas) dan qty
    selisih ≤ 0,01; selain itu dinilai seperti biasa (tanpa izin → 409)."""
    from services import makloon_kirim_toleransi as tol
    order = {"id": "mko_x", "entity_id": KSC}
    step = {"seq": 1, "input_qty": 600, "input_unit": "yard"}
    daftar = {"by": "Bu Rina", "alasan": "mitra minta kurang", "at": "2026-12-01T03:00:00+00:00", "qty": 550,
              "roll_ids": ["r1", "r2", "r3"]}
    assert await tol.periksa(order, step, 600, roll_ids=["r1"], actor_name="a", can_approve=False) is None
    assert await tol.periksa(order, {**step, "input_qty": 0}, 550, roll_ids=[], actor_name="a",
                             can_approve=False) is None
    p = await tol.periksa(order, step, 550.005, roll_ids=["r3", "r1", "r2"], actor_name="a", can_approve=False,
                          persetujuan_daftar=daftar)
    assert (p["sumber"], p["oleh"], p["alasan"], p["pada"]) == ("daftar_kirim", "Bu Rina", "mitra minta kurang",
                                                                daftar["at"]), p
    assert (p["toleransi_pct"], p["bawah"], p["atas"], p["rencana"]) == (3, 582, 618, 600), p
    for roll_ids, qty in ((["r1", "r2"], 550), (["r1", "r2", "r3"], 550.02)):
        with pytest.raises(HTTPException) as ei:
            await tol.periksa(order, step, qty, roll_ids=roll_ids, actor_name="a", can_approve=False,
                              persetujuan_daftar=daftar)
        assert ei.value.status_code == 409 and ei.value.detail["code"] == "DI_LUAR_TOLERANSI"


async def test_GRG1_U12_satuan_dokumen_ditolak(klien, kepala_admin, db, dunia_grg, gudang_admin):
    """Jalur jumlah dengan satuan dokumen (tanpa pilih roll): 500 meter = 500 ÷ 0,9144 = 546,81 yard < bawah 582 →
    admin gudang (tanpa izin setujui) 409 `DI_LUAR_TOLERANSI`, tanpa tulisan apa pun."""
    d = dunia_grg
    rr = await _roll(db, d, 250, 240, 180)
    o = await spk(klien, kepala_admin, d, 600)
    jurnal = await db.journal_entries.count_documents({})
    r = await klien.post(f"/api/makloon-orders/{o['id']}/issue", headers=gudang_admin[KSC], json={
        "step_seq": 1, "from_warehouse_id": d["wh"], "doc_uom": "meter", "doc_qty": 500})
    assert r.status_code == 409, r.text
    det = r.json()["detail"]
    assert (det["code"], det["bisa_setujui"], det["bawah"], det["atas"]) == ("DI_LUAR_TOLERANSI", False, 582, 618), det
    assert abs(det["qty"] - 546.81) <= 0.01 and "di luar toleransi 3% (582–618 yard)" in det["message"], det
    simpan = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    assert simpan["steps"][0]["status"] == "pending" and not simpan.get("saga_lock")
    for x in rr:
        assert (await db.inventory_rolls.find_one({"id": x["id"]}, {"_id": 0}))["status"] == "available"
    assert await db.journal_entries.count_documents({}) == jurnal


async def test_GRG1_U13_kirim_lebih_ditolak(klien, kepala_admin, db, dunia_grg, gudang_admin):
    """Kirim LEBIH: 250 + 240 + 160 = 650 → selisih +50 = +50 ÷ 600 × 100 = +8,33 % > atas 618 → 409 untuk admin gudang."""
    d = dunia_grg
    rr = await _roll(db, d, 250, 240, 160)
    o = await spk(klien, kepala_admin, d, 600)
    r = await _kirim(klien, gudang_admin[KSC], d, o["id"], rr)
    assert r.status_code == 409, r.text
    det = r.json()["detail"]
    assert (det["code"], det["qty"], det["bisa_setujui"]) == ("DI_LUAR_TOLERANSI", 650, False), det
    assert det["message"].startswith("Kiriman 650 yard selisih +8,33% dari SPK 600 yard — di luar toleransi 3% "
                                     "(582–618 yard)."), det["message"]
    assert (await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0}))["steps"][0]["status"] == "pending"


async def test_GRG1_U14_potret_persetujuan_daftar(dunia_grg):
    """Persetujuan daftar kirim disetujui saat toleransi 5 % (600 × 0,95 = 570 s.d. 600 × 1,05 = 630) untuk 640 roll yang
    sama; kini pengaturan 3 % (582–618). Persetujuan tetap sah (roll & qty sama) dan `persetujuan` memotret toleransi &
    batas SAAT DISETUJUI; qty, rencana, selisih (640 − 600 = 40 → 6,67 %) = angka saat kirim."""
    from services import makloon_kirim_toleransi as tol
    order = {"id": "mko_x", "entity_id": KSC}
    step = {"seq": 1, "input_qty": 600, "input_unit": "yard"}
    daftar = {"by": "Bu Rina", "alasan": "mitra minta lebih", "at": "2026-12-01T03:00:00+00:00", "qty": 640,
              "roll_ids": ["r1", "r2"], "toleransi_pct": 5, "bawah": 570, "atas": 630}
    p = await tol.periksa(order, step, 640, roll_ids=["r2", "r1"], actor_name="a", can_approve=False,
                          persetujuan_daftar=daftar)
    assert (p["sumber"], p["toleransi_pct"], p["bawah"], p["atas"]) == ("daftar_kirim", 5, 570, 630), p
    assert (p["qty"], p["rencana"], p["selisih_pct"], p["oleh"]) == (640, 600, 6.67, "Bu Rina"), p
    assert tol.cocok_daftar(daftar, ["r1", "r2"], 640) and not tol.cocok_daftar(daftar, ["r1"], 640)
