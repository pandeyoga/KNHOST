"""GRG-T3 — daftar kirim bahan makloon `makloon_issue_plans`: simpan/ganti ber-`rev`, batal, setujui selisih, kirim dari
daftar (idempoten, lanjut aman), sinkron saat dibaca
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §7, §6.2, §12 KP-3/KP-9).

SPK greige 600 yard, toleransi bawaan 3 % → batas 600 × 0,97 = 582 s.d. 600 × 1,03 = 618 yard. Roll 250 / 240 / 180 /
170 / 130 yard (rak A-01). Saran = 250 + 180 + 170 = 600 (selisih 0). Tiap kasus memakai produk greige sendiri
(`produk_baru`) + roll baru + SPK baru: roll kasus lain tidak ikut kandidat dan tidak terkunci cadangan SPK lain.

    python -m pytest backend/tests_mem/test_GRG3_daftar_kirim.py -n 0 -q
"""
from contextlib import contextmanager
from typing import Any, Dict, List

import mongomock.collection as _mc
import pytest
from pymongo.errors import DuplicateKeyError

from pembantu_grg import KSC, dunia_grg, produk_baru, roll, spk  # noqa: F401 — `dunia_grg` = fixture modul

KUNCI = "makloon.toleransi_kirim_pct"
PANJANG = (250, 240, 180, 170, 130)
ALASAN_SINKRON = "Langkah sudah dikirim lewat jalur lain / SPK dibatalkan"


async def _siapkan(db, klien, h, d0, panjang=PANJANG, qty=600):
    """Produk greige baru → roll (urut FIFO sesuai urutan `panjang`) → SPK. Roll dikembalikan per panjang."""
    d = await produk_baru(db, d0)
    rr = {}
    for p in panjang:
        rr[p] = await roll(db, d, p)
    o = await spk(klien, h, d, qty)
    return d, rr, o


def _url(o, akhir: str = "") -> str:
    return f"/api/makloon-orders/{o['id']}/steps/1/issue-plan{akhir}"


async def _simpan(klien, h, d, o, rolls: List[Dict[str, Any]], **lain):
    return await klien.post(_url(o), headers=h, json={
        "warehouse_id": d["wh"], "roll_ids": [r["id"] for r in rolls], **lain})


async def _kirim(klien, h, o, kunci: str = "", **body):
    hh = {**h, **({"Idempotency-Key": kunci} if kunci else {})}
    return await klien.post(_url(o, "/issue"), headers=hh, json=body)


async def _langkah(db, o) -> Dict[str, Any]:
    return (await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0}))["steps"][0]


async def _status_roll(db, r) -> str:
    return (await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0, "status": 1}))["status"]


def _kode(r) -> str:
    return (r.json().get("detail") or {}).get("code", "") if isinstance(r.json().get("detail"), dict) else ""


async def _nama_admin(db) -> str:
    return (await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0, "name": 1}))["name"]


@pytest.fixture(scope="module")
async def gudang_admin(akun, sesi) -> Dict[str, str]:
    """Admin gudang PT KSC — `makloon_order.issue` tanpa `approve_issue_deviation`."""
    return await sesi(await akun("warehouse_admin", entitas=(KSC,)))


@contextmanager
def _kembar_sekali(koleksi: str):
    """Sisipan pertama ke `koleksi` melempar DuplicateKeyError indeks `uq_mip_active` (basis data tiruan tidak
    menegakkan indeks unik parsial)."""
    asli = _mc.Collection.insert_one
    sisa = {"n": 1}

    def _palsu(self, doc, *a, **kw):
        if self.name == koleksi and sisa["n"]:
            sisa["n"] -= 1
            raise DuplicateKeyError("E11000 duplicate key (uji GRG)", 11000,
                                    {"keyPattern": {"mko_id": 1, "step_seq": 1}, "keyValue": {}})
        return asli(self, doc, *a, **kw)
    _mc.Collection.insert_one = _palsu
    try:
        yield
    finally:
        _mc.Collection.insert_one = asli


async def test_GRG3_U1_simpan_dari_saran(klien, kepala_admin, db, dunia_grg):
    """Saran 250 + 180 + 170 = 600 → disimpan apa adanya: draft, rev 1, nomor `<SPK>/L1`, total 600 (selisih 0)."""
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    sar = (await klien.get(f"/api/makloon-orders/{o['id']}/steps/1/roll-suggestion", headers=kepala_admin)).json()
    ids = [x["id"] for x in sar["rolls"]]
    assert sorted(ids) == sorted(rr[p]["id"] for p in (250, 180, 170)), sar
    r = await klien.post(_url(o), headers=kepala_admin, json={"warehouse_id": d["wh"], "roll_ids": ids})
    assert r.status_code == 200, r.text
    p = r.json()["plan"]
    assert (p["status"], p["aktif"], p["rev"]) == ("draft", True, 1), p
    assert p["nomor"] == f"{o['mko_number']}/L1" and p["id"].startswith("mip_")
    assert (p["mko_id"], p["step_seq"], p["warehouse_id"], p["product_id"], p["unit"]) == (
        o["id"], 1, d["wh"], d["g"], "yard"), p
    assert (p["entity_id"], p["makloon_id"]) == (KSC, d["mitra"])
    assert (p["total_qty"], p["roll_count"], p["target_qty"], p["toleransi_pct"], p["bawah"], p["atas"]) == (
        600, 3, 600, 3, 582, 618), p
    assert (p["selisih_qty"], p["selisih_pct"], p["dalam_toleransi"], p["perlu_persetujuan"]) == (0, 0, True, False)
    assert p["kirim"] == {"roll_count": 3, "qty": 600} and p["cek"]["open"] is False
    assert {x["asal"] for x in p["rolls"]} == {"saran"} and sorted(p["saran"]["roll_ids"]) == sorted(ids)
    assert {x["roll_id"]: x["epc"] for x in p["rolls"]} == {rr[q]["id"]: rr[q]["epc"] for q in (250, 180, 170)}
    assert p["approval"] is None and p["check"] is None and p["issued"] is None and p["cancel"] is None
    assert [h["event"] for h in p["history"]] == ["simpan"]
    g = await klien.get(_url(o), headers=kepala_admin)
    assert g.status_code == 200, g.text
    assert g.json()["plan"] == p
    assert await db.audit_logs.count_documents({"action": "makloon_issue_plan_saved", "entity_id": p["id"]}) == 1


async def test_GRG3_U2_ganti_dengan_rev(klien, kepala_admin, db, dunia_grg):
    """Simpan ulang `rev: 1` dengan 250 + 240 + 130 = 620 → rev 2; 620 > atas 618 → di luar toleransi (selisih +20 =
    +3,33 %), perlu persetujuan. Tetap satu daftar aktif."""
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    r = await _simpan(klien, kepala_admin, d, o, [rr[250], rr[180], rr[170]])
    assert r.status_code == 200, r.text
    r = await _simpan(klien, kepala_admin, d, o, [rr[250], rr[240], rr[130]], rev=1)
    assert r.status_code == 200, r.text
    p = r.json()["plan"]
    assert (p["rev"], p["status"], p["total_qty"], p["dalam_toleransi"], p["perlu_persetujuan"]) == (
        2, "draft", 620, False, True), p
    assert (p["selisih_qty"], p["selisih_pct"]) == (20, 3.33)
    asal = {x["roll_id"]: x["asal"] for x in p["rolls"]}
    assert asal == {rr[250]["id"]: "saran", rr[240]["id"]: "tambahan", rr[130]["id"]: "tambahan"}, asal
    assert [h["event"] for h in p["history"]] == ["simpan", "ubah"]
    assert await db.makloon_issue_plans.count_documents({"mko_id": o["id"], "aktif": True}) == 1
    assert await db.makloon_issue_plans.count_documents({"mko_id": o["id"]}) == 1


async def test_GRG3_U3_tanpa_rev_ditolak(klien, kepala_admin, db, dunia_grg):
    """Daftar aktif ada: simpan tanpa `rev` atau `rev` basi → 409 `DAFTAR_KIRIM_BERUBAH`. Sisip kalah indeks unik
    (`DuplicateKeyError`) pada SPK lain → 409 yang sama, tidak ada daftar."""
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    assert (await _simpan(klien, kepala_admin, d, o, [rr[250], rr[180], rr[170]])).status_code == 200
    for lain in ({}, {"rev": 5}):
        r = await _simpan(klien, kepala_admin, d, o, [rr[250], rr[240], rr[130]], **lain)
        assert r.status_code == 409, r.text
        assert r.json()["detail"] == {
            "code": "DAFTAR_KIRIM_BERUBAH",
            "message": "Daftar kirim langkah ini baru saja diubah orang lain — muat ulang."}
    simpan = await db.makloon_issue_plans.find_one({"mko_id": o["id"], "aktif": True}, {"_id": 0})
    assert simpan["rev"] == 1 and len(simpan["rolls"]) == 3

    d2, rr2, o2 = await _siapkan(db, klien, kepala_admin, dunia_grg)
    with _kembar_sekali("makloon_issue_plans"):
        r = await _simpan(klien, kepala_admin, d2, o2, [rr2[250], rr2[180], rr2[170]])
    assert r.status_code == 409 and _kode(r) == "DAFTAR_KIRIM_BERUBAH", r.text
    assert await db.makloon_issue_plans.count_documents({"mko_id": o2["id"]}) == 0


async def test_GRG3_U4_validasi_roll(klien, kepala_admin, db, dunia_grg):
    """Roll tanpa tag / panjang belum terverifikasi / satuan lain / dipesan SO / tak dikenal → ditolak, tanpa daftar."""
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    tanpa = await roll(db, d, 100, tag=False)
    belum = await roll(db, d, 100, length_verified=False)
    meter = await roll(db, d, 100, unit="meter")
    so = await roll(db, d, 100)
    await db.inventory_rolls.update_one({"id": so["id"]}, {"$set": {
        "reserved_ref": {"type": "sales_order", "id": "so_grg3_u4", "number": "SO-GRG3-U4"}}})
    harapan = [
        (tanpa, 400, "ROLL_TANPA_TAG",
         f"Roll {tanpa['roll_no']} belum bertag RFID aktif — cetak/tulis tag dulu "
         "(daftar kirim dicek dengan handheld)."),
        (belum, 400, "PANJANG_BELUM_TERVERIFIKASI",
         f"Roll {belum['roll_no']} panjangnya belum terverifikasi — ukur dulu sebelum masuk daftar kirim."),
        (meter, 400, "SATUAN_ROLL_BERBEDA",
         f"Roll {meter['roll_no']} bersatuan meter, bahan memakai yard — tidak bisa masuk daftar kirim."),
    ]
    for buruk, http, kode, pesan in harapan:
        r = await _simpan(klien, kepala_admin, d, o, [rr[250], buruk])
        assert r.status_code == http, r.text
        assert r.json()["detail"] == {"code": kode, "message": pesan}, r.json()
    r = await _simpan(klien, kepala_admin, d, o, [rr[250], so])
    assert r.status_code == 409 and _kode(r) == "ROLL_TIDAK_BISA_DIKIRIM", r.text
    assert so["roll_no"] in r.json()["detail"]["message"] and "SO-GRG3-U4" in r.json()["detail"]["message"]
    r = await klien.post(_url(o), headers=kepala_admin, json={"warehouse_id": d["wh"],
                                                              "roll_ids": [rr[250]["id"], "roll_tidak_ada"]})
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == {"code": "ROLL_TIDAK_BISA_DIKIRIM", "message": "Roll roll_tidak_ada tidak ditemukan."}
    assert await db.makloon_issue_plans.count_documents({"mko_id": o["id"]}) == 0


async def test_GRG3_U5_kirim_draft_dalam_batas(klien, kepala_admin, db, dunia_grg, monkeypatch):
    """Daftar 250 + 180 + 170 = 600 dikirim (kunci idempotensi) → langkah `issued` dengan tepat tiga roll itu; kirim
    ulang kunci sama = jawaban tersimpan. Lanjut aman: proses mati sesudah `issue_step` sebelum daftar ditandai →
    panggilan berikut menandai `issued` tanpa kiriman kedua (satu jurnal, satu surat jalan)."""
    from services import makloon_daftar_kirim as dk
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    tiga = [rr[250], rr[180], rr[170]]
    assert (await _simpan(klien, kepala_admin, d, o, tiga)).status_code == 200
    r = await _kirim(klien, kepala_admin, o, "grg3-u5-a")
    assert r.status_code == 200, r.text
    j = r.json()
    s1 = await _langkah(db, o)
    assert s1["status"] == "issued" and sorted(s1["issued_roll_ids"]) == sorted(x["id"] for x in tiga), s1
    assert j["order"]["steps"][0]["status"] == "issued"
    for x in tiga:
        assert await _status_roll(db, x) == "subcon"
    p = await db.makloon_issue_plans.find_one({"mko_id": o["id"]}, {"_id": 0})
    assert p["status"] == "issued" and "aktif" not in p, p
    assert p["issued"]["qty"] == 600 and sorted(p["issued"]["roll_ids"]) == sorted(x["id"] for x in tiga)
    assert j["plan"]["status"] == "issued" and j["plan"]["issued"]["qty"] == 600
    assert await db.audit_logs.count_documents({"action": "makloon_issue_plan_issued", "entity_id": p["id"]}) == 1

    ulang = await _kirim(klien, kepala_admin, o, "grg3-u5-a")
    assert ulang.status_code == 200 and ulang.headers.get("X-Idempotent-Replay") == "true", ulang.text
    assert ulang.json() == j
    assert (await _langkah(db, o))["issued_at"] == s1["issued_at"]
    for x in (rr[240], rr[130]):
        assert await _status_roll(db, x) == "available"

    # Lanjut aman (SPK kedua)
    d2, rr2, o2 = await _siapkan(db, klien, kepala_admin, dunia_grg)
    tiga2 = [rr2[250], rr2[180], rr2[170]]
    assert (await _simpan(klien, kepala_admin, d2, o2, tiga2)).status_code == 200
    asli = dk._tandai_terkirim
    sisa = {"n": 1}

    async def _mati_sekali(*a, **kw):
        if sisa["n"]:
            sisa["n"] -= 1
            raise RuntimeError("uji GRG: proses mati sebelum daftar ditandai")
        return await asli(*a, **kw)
    monkeypatch.setattr(dk, "_tandai_terkirim", _mati_sekali)
    r = await _kirim(klien, kepala_admin, o2, "grg3-u5-b")
    assert r.status_code == 500, r.text
    assert (await _langkah(db, o2))["status"] == "issued"
    assert (await db.makloon_issue_plans.find_one({"mko_id": o2["id"]}, {"_id": 0}))["status"] == "draft"
    r = await _kirim(klien, kepala_admin, o2, "grg3-u5-c")
    assert r.status_code == 200, r.text
    p2 = await db.makloon_issue_plans.find_one({"mko_id": o2["id"]}, {"_id": 0})
    assert p2["status"] == "issued" and "aktif" not in p2 and p2["issued"]["lanjut_aman"] is True, p2
    assert sorted(p2["issued"]["roll_ids"]) == sorted(x["id"] for x in tiga2) and p2["issued"]["qty"] == 600
    assert await db.journal_entries.count_documents({"source_type": "subcon_issue", "source_id": f"{o2['id']}:1"}) == 1
    assert await db.makloon_shipments.count_documents({"mko_id": o2["id"]}) == 1


async def test_GRG3_U6_di_luar_butuh_setuju(klien, kepala_admin, db, dunia_grg, gudang_admin):
    """Daftar 250 + 240 + 130 = 620 > 618: admin gudang kirim → 409. Admin menyetujui (potret 3 %, 582–618, 620,
    +3,33 %) → admin gudang kirim lolos dengan persetujuan sumber `daftar_kirim`."""
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    tiga = [rr[250], rr[240], rr[130]]
    assert (await _simpan(klien, kepala_admin, d, o, tiga)).status_code == 200
    r = await _kirim(klien, gudang_admin, o)
    assert r.status_code == 409 and _kode(r) == "DI_LUAR_TOLERANSI", r.text
    assert r.json()["detail"]["bisa_setujui"] is False
    assert (await _langkah(db, o))["status"] == "pending"
    r = await klien.post(_url(o, "/approve"), headers=kepala_admin, json={"alasan": "mitra minta lebih"})
    assert r.status_code == 200, r.text
    p = r.json()["plan"]
    a = p["approval"]
    assert (a["qty"], a["rencana"], a["bawah"], a["atas"], a["toleransi_pct"], a["selisih_pct"]) == (
        620, 600, 582, 618, 3, 3.33), a
    assert sorted(a["roll_ids"]) == sorted(x["id"] for x in tiga)
    assert (a["by"], a["alasan"]) == (await _nama_admin(db), "mitra minta lebih") and a["at"] and a["by_id"]
    assert p["perlu_persetujuan"] is False and p["dalam_toleransi"] is False and p["rev"] == 1
    assert await db.audit_logs.count_documents({"action": "makloon_issue_plan_approved", "entity_id": p["id"]}) == 1
    r = await _kirim(klien, gudang_admin, o)
    assert r.status_code == 200, r.text
    per = (await _langkah(db, o))["issue_deviation"]["persetujuan"]
    assert (per["sumber"], per["oleh"], per["alasan"]) == ("daftar_kirim", await _nama_admin(db), "mitra minta lebih")
    assert (per["toleransi_pct"], per["bawah"], per["atas"], per["qty"]) == (3, 582, 618, 620), per


async def test_GRG3_U7_setuju_tidak_perlu_dan_gugur(klien, kepala_admin, db, dunia_grg):
    """600 di dalam batas → 409 `PERSETUJUAN_TIDAK_PERLU`. 620 disetujui lalu disimpan ulang dengan roll lain →
    persetujuan gugur. Daftar `checked` disimpan ulang → `draft`, hasil cek pindah ke riwayat."""
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    assert (await _simpan(klien, kepala_admin, d, o, [rr[250], rr[180], rr[170]])).status_code == 200
    r = await klien.post(_url(o, "/approve"), headers=kepala_admin, json={"alasan": "mitra minta lebih"})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"code": "PERSETUJUAN_TIDAK_PERLU",
                                  "message": "Kiriman ini di dalam toleransi — tidak perlu persetujuan."}
    assert (await _simpan(klien, kepala_admin, d, o, [rr[250], rr[240], rr[130]], rev=1)).status_code == 200
    r = await klien.post(_url(o, "/approve"), headers=kepala_admin, json={"alasan": "mitra minta lebih"})
    assert r.status_code == 200 and r.json()["plan"]["approval"]["qty"] == 620, r.text
    r = await _simpan(klien, kepala_admin, d, o, [rr[250], rr[240], rr[170]], rev=2)
    assert r.status_code == 200, r.text
    p = r.json()["plan"]
    assert p["approval"] is None and p["rev"] == 3 and p["perlu_persetujuan"] is True, p   # 660 > 618
    # daftar `checked` (potret cek dari Task 4) → simpan ulang: cek gugur, status draft, hasil lama ke riwayat
    cek = {"session_id": "rvs_grg3_u7", "result": "clean", "shipped_roll_ids": [rr[250]["id"]], "shipped_qty": 250}
    await db.makloon_issue_plans.update_one({"id": p["id"]}, {"$set": {"status": "checked", "check": cek,
                                                                       "session_id": "rvs_grg3_u7"}})
    r = await _simpan(klien, kepala_admin, d, o, [rr[250], rr[180], rr[170]], rev=3)
    assert r.status_code == 200, r.text
    p = r.json()["plan"]
    assert (p["status"], p["check"], p["session_id"], p["rev"]) == ("draft", None, None, 4), p
    assert p["checks_riwayat"] == [cek]


async def test_GRG3_U8_sinkron_basi(klien, kepala_admin, db, dunia_grg):
    """Langkah dikirim lewat `/issue` lama dengan roll lain (240 + 180 + 170 = 590, di dalam batas) → GET: daftar
    `cancelled` alasan "jalur lain". SPK dibatalkan → sama."""
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    assert (await _simpan(klien, kepala_admin, d, o, [rr[250], rr[180], rr[170]])).status_code == 200
    r = await klien.post(f"/api/makloon-orders/{o['id']}/issue", headers=kepala_admin, json={
        "step_seq": 1, "from_warehouse_id": d["wh"], "roll_ids": [rr[240]["id"], rr[180]["id"], rr[170]["id"]]})
    assert r.status_code == 200, r.text
    g = await klien.get(_url(o), headers=kepala_admin)
    assert g.status_code == 200, g.text
    p = g.json()["plan"]
    assert p["status"] == "cancelled" and "aktif" not in p and "jalur lain" in p["cancel"]["alasan"], p
    assert p["cancel"]["alasan"] == ALASAN_SINKRON and p["history"][-1]["event"] == "sinkron_batal"
    assert (await klien.get(_url(o), headers=kepala_admin)).json() == {"plan": None}
    r = await _kirim(klien, kepala_admin, o)
    assert r.status_code == 404 and _kode(r) == "DAFTAR_KIRIM_TIDAK_ADA", r.text

    d2, rr2, o2 = await _siapkan(db, klien, kepala_admin, dunia_grg)
    assert (await _simpan(klien, kepala_admin, d2, o2, [rr2[250], rr2[180], rr2[170]])).status_code == 200
    r = await klien.post(f"/api/makloon-orders/{o2['id']}/cancel", headers=kepala_admin,
                         json={"reason": "batal uji GRG"})
    assert r.status_code == 200, r.text
    p = (await klien.get(_url(o2), headers=kepala_admin)).json()["plan"]
    assert p["status"] == "cancelled" and "jalur lain" in p["cancel"]["alasan"], p
    assert await db.audit_logs.count_documents({"action": "makloon_issue_plan_cancelled", "entity_id": p["id"]}) == 1
    for x in (rr2[250], rr2[180], rr2[170]):
        assert await _status_roll(db, x) == "available"


async def test_GRG3_U9_roll_diambil_dokumen_lain(klien, kepala_admin, db, dunia_grg):
    """Review Focus 1 — sesudah disimpan, roll 180 dipesan SO: kirim → 409 menyebut nomor roll 180; tidak ada roll
    pindah, langkah tetap `pending`, daftar tetap `draft`."""
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    assert (await _simpan(klien, kepala_admin, d, o, [rr[250], rr[180], rr[170]])).status_code == 200
    await db.inventory_rolls.update_one({"id": rr[180]["id"]}, {"$set": {
        "reserved_ref": {"type": "sales_order", "id": "so_grg3_u9", "number": "SO-GRG3-U9"}}})
    r = await _kirim(klien, kepala_admin, o)
    assert r.status_code == 409 and _kode(r) == "ROLL_TIDAK_BISA_DIKIRIM", r.text
    assert rr[180]["roll_no"] in r.json()["detail"]["message"], r.json()
    for x in (rr[250], rr[170], rr[180]):
        assert await _status_roll(db, x) == "available"
    assert (await _langkah(db, o))["status"] == "pending"
    p = await db.makloon_issue_plans.find_one({"mko_id": o["id"]}, {"_id": 0})
    assert p["status"] == "draft" and p["aktif"] is True


async def test_GRG3_U10_batal(klien, kepala_admin, db, dunia_grg):
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    assert (await _simpan(klien, kepala_admin, d, o, [rr[250], rr[180], rr[170]])).status_code == 200
    r = await klien.post(_url(o, "/cancel"), headers=kepala_admin, json={"alasan": ""})
    assert r.status_code == 400 and "Alasan" in str(r.json()["detail"]), r.text
    r = await klien.post(_url(o, "/cancel"), headers=kepala_admin, json={"alasan": "salah pilih gudang"})
    assert r.status_code == 200, r.text
    p = r.json()["plan"]
    assert p["status"] == "cancelled" and "aktif" not in p and p["cancel"]["alasan"] == "salah pilih gudang", p
    assert p["cancel"]["by"] == await _nama_admin(db) and p["history"][-1]["event"] == "batal"
    assert (await klien.get(_url(o), headers=kepala_admin)).json() == {"plan": None}
    r = await klien.post(_url(o, "/cancel"), headers=kepala_admin, json={"alasan": "salah pilih gudang"})
    assert r.status_code == 404, r.text
    assert r.json()["detail"] == {"code": "DAFTAR_KIRIM_TIDAK_ADA",
                                  "message": "Belum ada daftar kirim aktif untuk langkah ini."}
    # daftar baru boleh dibuat lagi (tanpa rev) sesudah yang lama batal
    r = await _simpan(klien, kepala_admin, d, o, [rr[250], rr[180], rr[170]])
    assert r.status_code == 200 and r.json()["plan"]["rev"] == 1, r.text


async def test_GRG3_U11_toleransi_dibaca_saat_ini(klien, kepala_admin, db, dunia_grg):
    """Daftar 620: 3 % → di luar (582–618). Pengaturan KSC diubah 5 % → 600 × 0,95 = 570 s.d. 600 × 1,05 = 630 → di
    dalam, tanpa menyimpan ulang daftar."""
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    assert (await _simpan(klien, kepala_admin, d, o, [rr[250], rr[240], rr[130]])).status_code == 200
    p = (await klien.get(_url(o), headers=kepala_admin)).json()["plan"]
    assert (p["dalam_toleransi"], p["bawah"], p["atas"]) == (False, 582, 618)
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": KUNCI, "value": 5, "scope_type": "entity", "scope_id": KSC, "reason": "uji GRG3 toleransi"}]})
    assert r.status_code == 200, r.text
    try:
        p = (await klien.get(_url(o), headers=kepala_admin)).json()["plan"]
        assert (p["dalam_toleransi"], p["perlu_persetujuan"], p["toleransi_pct"], p["bawah"], p["atas"]) == (
            True, False, 5, 570, 630), p
    finally:
        r = await klien.post("/api/config/values/clear", headers=kepala_admin, json={
            "key": KUNCI, "scope_type": "entity", "scope_id": KSC, "reason": "pulihkan sesudah uji GRG3"})
        assert r.status_code == 200, r.text


async def test_GRG3_U12_izin(klien, kepala_admin, db, dunia_grg, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    """Izin, bukan nama peran: view + issue tanpa `approve_issue_deviation` → setujui 403 (lihat & simpan boleh); hanya
    view → simpan 403; Manajer tanpa modul → lihat 403."""
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    kirim = await sesi(await akun(await peran_tanpa_acuan({"makloon_order": ["view", "issue"]})))
    r = await _simpan(klien, kirim, d, o, [rr[250], rr[240], rr[130]])
    assert r.status_code == 200, r.text
    assert (await klien.get(_url(o), headers=kirim)).status_code == 200
    r = await klien.post(_url(o, "/approve"), headers=kirim, json={"alasan": "mitra minta lebih"})
    assert r.status_code == 403, r.text
    lihat = await sesi(await akun(await peran_tanpa_acuan({"makloon_order": ["view"]})))
    r = await _simpan(klien, lihat, d, o, [rr[250], rr[180], rr[170]], rev=1)
    assert r.status_code == 403, r.text
    for akhir in ("/cancel", "/issue"):
        r = await klien.post(_url(o, akhir), headers=lihat, json={"alasan": "uji izin GRG"})
        assert r.status_code == 403, (akhir, r.text)
    kosong = await sesi(await akun(await peran_manajer_kosong()))
    r = await klien.get(_url(o), headers=kosong)
    assert r.status_code == 403, r.text


async def test_GRG3_U13_registri():
    """Indeks (kinerja, `id`, unik wajib `uq_mip_active`) dan pola idempotensi `…/issue-plan/issue`."""
    import idempotency
    import indexes
    assert indexes.INDEX_SPECS["makloon_issue_plans"] == [[("entity_id", 1), ("status", 1), ("warehouse_id", 1)],
                                                          [("mko_id", 1), ("step_seq", 1)]]
    assert "makloon_issue_plans" in indexes.ID_INDEX_COLLECTIONS_MORE
    [ix] = [i for i in indexes.REQUIRED_UNIQUE_INDEXES if i["name"] == "uq_mip_active"]
    assert (ix["collection"], ix["keys"], ix["partial"]) == (
        "makloon_issue_plans", [("mko_id", 1), ("step_seq", 1)], {"aktif": True})
    assert idempotency.is_idempotent_path("/api/makloon-orders/mko_x/steps/1/issue-plan/issue")
    assert not idempotency.is_idempotent_path("/api/makloon-orders/mko_x/steps/1/issue-plan")
    assert not idempotency.is_idempotent_path("/api/makloon-orders/mko_x/steps/1/issue-plan/approve")


async def _mulai_sesi_palsu(db, plan_id: str, sid: str) -> None:
    """Meniru `makloon_cek_muat.mulai` (Task 4): sesi `open` + daftar `loading` ber-`session_id`."""
    await db.rfid_verify_sessions.insert_one({"id": sid, "kind": "makloon_loading", "status": "open",
                                              "plan_id": plan_id, "expected": [], "scanned_epcs": []})
    await db.makloon_issue_plans.update_one({"id": plan_id}, {"$set": {"status": "loading", "session_id": sid}})


async def _status_sesi(db, sid: str) -> str:
    return (await db.rfid_verify_sessions.find_one({"id": sid}, {"_id": 0, "status": 1}))["status"]


async def test_GRG3_U14_tulisan_akhir_cas_status(klien, kepala_admin, db, dunia_grg, monkeypatch):
    """Perbaikan review 1 — sesi C5 dimulai SESUDAH daftar dibaca dan SEBELUM tulisan akhir. Tulisan akhir CAS status
    + sesi: meleset → baca ulang → sesi yang benar-benar menempel ikut `cancelled` (tidak tertinggal `open` pada daftar
    mati). (a) sinkron dengan potret basi, (b) batal, (c) kirim (bahan sudah keluar → `issued` + catatan perubahan)."""
    from services import makloon_daftar_kirim as dk
    from services import makloon_order_service as mos
    # (a) sinkron: langkah dikirim lewat /issue lama, potret daftar dibaca (draft, tanpa sesi), lalu sesi dimulai
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    assert (await _simpan(klien, kepala_admin, d, o, [rr[250], rr[180], rr[170]])).status_code == 200
    r = await klien.post(f"/api/makloon-orders/{o['id']}/issue", headers=kepala_admin, json={
        "step_seq": 1, "from_warehouse_id": d["wh"], "roll_ids": [rr[240]["id"], rr[180]["id"], rr[170]["id"]]})
    assert r.status_code == 200, r.text
    basi = await dk.aktif_untuk(o["id"], 1)
    assert (basi["status"], basi["session_id"]) == ("draft", None)
    await _mulai_sesi_palsu(db, basi["id"], "rvs_grg3_u14a")
    p = await dk.sinkron(basi)
    assert (p["status"], p["cancel"]["alasan"], p["session_id"]) == ("cancelled", ALASAN_SINKRON, "rvs_grg3_u14a"), p
    assert await _status_sesi(db, "rvs_grg3_u14a") == "cancelled"

    # (b) batal: sesi dimulai di antara baca (sinkron) dan tulisan batal
    d2, rr2, o2 = await _siapkan(db, klien, kepala_admin, dunia_grg)
    assert (await _simpan(klien, kepala_admin, d2, o2, [rr2[250], rr2[180], rr2[170]])).status_code == 200
    asli_sinkron = dk.sinkron

    async def _sinkron_lalu_mulai(plan, **kw):
        hasil = await asli_sinkron(plan, **kw)
        if hasil and hasil.get("status") == "draft" and not hasil.get("session_id"):
            await _mulai_sesi_palsu(db, hasil["id"], "rvs_grg3_u14b")
        return hasil
    monkeypatch.setattr(dk, "sinkron", _sinkron_lalu_mulai)
    r = await klien.post(_url(o2, "/cancel"), headers=kepala_admin, json={"alasan": "salah pilih roll"})
    monkeypatch.setattr(dk, "sinkron", asli_sinkron)
    assert r.status_code == 200, r.text
    p = r.json()["plan"]
    assert (p["status"], p["cancel"]["alasan"], p["session_id"]) == ("cancelled", "salah pilih roll", "rvs_grg3_u14b")
    sesi = await db.rfid_verify_sessions.find_one({"id": "rvs_grg3_u14b"}, {"_id": 0})
    assert (sesi["status"], sesi["cancel_reason"]) == ("cancelled", "salah pilih roll"), sesi

    # (c) kirim: sesi dimulai saat `issue_step` berjalan (sesudah pemeriksaan awal kirim)
    d3, rr3, o3 = await _siapkan(db, klien, kepala_admin, dunia_grg)
    tiga = [rr3[250], rr3[180], rr3[170]]
    assert (await _simpan(klien, kepala_admin, d3, o3, tiga)).status_code == 200
    asli_issue = mos.issue_step

    async def _issue_lalu_mulai(*a, **kw):
        hasil = await asli_issue(*a, **kw)
        await _mulai_sesi_palsu(db, (await dk.aktif_untuk(o3["id"], 1))["id"], "rvs_grg3_u14c")
        return hasil
    monkeypatch.setattr(mos, "issue_step", _issue_lalu_mulai)
    r = await _kirim(klien, kepala_admin, o3)
    monkeypatch.setattr(mos, "issue_step", asli_issue)
    assert r.status_code == 200, r.text
    p = await db.makloon_issue_plans.find_one({"mko_id": o3["id"]}, {"_id": 0})
    assert p["status"] == "issued" and "aktif" not in p and sorted(p["issued"]["roll_ids"]) == sorted(
        x["id"] for x in tiga), p
    assert "daftar berubah saat kirim (status draft → loading" in p["history"][-1]["note"], p["history"][-1]
    assert await _status_sesi(db, "rvs_grg3_u14c") == "cancelled"
    assert (await _langkah(db, o3))["status"] == "issued"


async def test_GRG3_U15_rev_setujui_kirim(klien, kepala_admin, db, dunia_grg):
    """Perbaikan review 2 — `rev` opsional di setujui & kirim: `rev` basi → 409 `DAFTAR_KIRIM_BERUBAH` tanpa tulisan;
    `rev` sama → lolos. Daftar 620 (rev 1) diganti 250 + 240 + 170 = 660 (rev 2, > atas 618)."""
    d, rr, o = await _siapkan(db, klien, kepala_admin, dunia_grg)
    assert (await _simpan(klien, kepala_admin, d, o, [rr[250], rr[240], rr[130]])).status_code == 200
    r = await _simpan(klien, kepala_admin, d, o, [rr[250], rr[240], rr[170]], rev=1)
    assert r.status_code == 200 and r.json()["plan"]["rev"] == 2, r.text
    berubah = {"code": "DAFTAR_KIRIM_BERUBAH",
               "message": "Daftar kirim langkah ini baru saja diubah orang lain — muat ulang."}
    r = await klien.post(_url(o, "/approve"), headers=kepala_admin, json={"alasan": "mitra minta lebih", "rev": 1})
    assert r.status_code == 409 and r.json()["detail"] == berubah, r.text
    assert (await db.makloon_issue_plans.find_one({"mko_id": o["id"]}, {"_id": 0}))["approval"] is None
    r = await klien.post(_url(o, "/approve"), headers=kepala_admin, json={"alasan": "mitra minta lebih", "rev": 2})
    assert r.status_code == 200 and r.json()["plan"]["approval"]["qty"] == 660, r.text
    r = await _kirim(klien, kepala_admin, o, rev=1)
    assert r.status_code == 409 and r.json()["detail"] == berubah, r.text
    assert (await _langkah(db, o))["status"] == "pending"
    for x in (rr[250], rr[240], rr[170]):
        assert await _status_roll(db, x) == "available"
    r = await _kirim(klien, kepala_admin, o, rev=2)
    assert r.status_code == 200 and r.json()["plan"]["status"] == "issued", r.text
    assert (await _langkah(db, o))["issue_deviation"]["persetujuan"]["sumber"] == "daftar_kirim"
