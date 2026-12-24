"""G3-A putaran 2 — opname banyak PT: wewenang dinilai dari PT yang ADA di sesi, dan penutupan yang terhenti di tengah
dilanjutkan oleh percobaan berikutnya (stok, mutasi, dan jurnal tiap PT tepat satu kali).
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio

KSC, KANDA, CST = "ent_ksc", "ent_kanda", "ent_uji_gop2"
PTS = (KSC, KANDA, CST)
WH, BIN, BIN2 = "wh_uji_op2", "b_op2_1", "b_op2_2"
MODAL = 10000.0


@pytest.fixture(scope="module")
async def op(db, klien, akun, sesi, kepala_admin):
    await pt_uji("GOP2")
    await db.warehouses.insert_one({"id": WH, "name": "Gudang Opname Dua", "code": "WH-OP2", "active": True, "sharing_mode": "shared",
                                    "entity_ids": [], "city": "Bandung", "zones": [{"id": "z_op2", "name": "Zona", "racks": [
                                        {"id": "r_op2", "name": "Rak", "levels": [{"id": "l_op2", "name": "1", "bins": [
                                            {"id": BIN, "code": "OP2-01"}, {"id": BIN2, "code": "OP2-02"}]}]}]}]})

    async def sifat_pt(label: str) -> str:
        r = await klien.post("/api/access/roles", headers=kepala_admin, json={
            "label": label, "description": "peran uji", "traits": {"lingkup_kerja": "pt"},
            "permissions": {"inventory": ["view", "cycle_count", "approve_count"], "product": ["view"], "warehouse": ["view"]}})
        assert r.status_code == 200, r.text[:300]
        return r.json()["id"]
    dua_pt = await akun(await sifat_pt("Kepala Stok Dua PT"), entitas=(KSC, KANDA))
    return {"petugas": await sesi(await akun("warehouse", entitas=(KSC,))),
            "kepala": await sesi(await akun("warehouse_admin", entitas=(KSC,))),
            "dua_pt": {**await sesi(dua_pt), "X-Entity-Id": "all"}, "dua_pt_ksc": await sesi(dua_pt, entitas=KSC)}


_nomor = iter(range(1, 999))


@pytest.fixture
async def barang(db, op):
    """Satu barang baru per uji, satu roll 50 m per PT, di gudang yang sama."""
    from services.roll_service import rebuild_balance
    n = next(_nomor)
    prod = f"prod_op2_{n}"
    # roll uji sebelumnya disingkirkan dari gudang supaya "seluruh gudang" = barang uji ini saja
    await db.inventory_rolls.update_many({"warehouse_id": WH}, {"$set": {"warehouse_id": "wh_uji_arsip"}})
    await db.products.insert_one({"id": prod, "sku": prod.upper(), "name": f"Kain {n}", "base_unit": "meter", "unit": "meter",
                                  "harga_pokok": MODAL, "price": 25000, "active": True, "status": "active"})
    for e in PTS:
        await db.inventory_rolls.insert_one({
            "id": f"r{n}_{e}", "roll_no": f"OP2-{n}-{e[-4:].upper()}", "product_id": prod, "lot": f"LOT-{e}", "owner_entity_id": e,
            "entity_id": e, "warehouse_id": WH, "bin_id": BIN, "status": "available", "length_initial": 50.0, "length_remaining": 50.0,
            "length_reserved": 0.0, "unit": "meter", "unit_cost": MODAL, "base_unit_cost": MODAL, "created_at": now_iso(),
            "updated_at": now_iso()})
        await rebuild_balance(prod, WH, e)
    return {"prod": prod, "roll": {e: f"r{n}_{e}" for e in PTS}, "no": {e: f"OP2-{n}-{e[-4:].upper()}" for e in PTS}}


async def _ok(r):
    assert r.status_code == 200, r.text[:500]
    return r.json()


async def _sesi_barang(klien, h, prod: str, fisik: dict) -> str:
    sid = (await _ok(await klien.post("/api/cycle-count/sessions", headers=h, json={"warehouse_id": WH, "name": "Opname dua"})))["id"]
    baris = (await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/items", headers=h, json={"product_id": prod})))["items_added"]
    for b in baris:
        await _ok(await klien.patch(f"/api/cycle-count/sessions/{sid}/items/{b['id']}", headers=h,
                                    json={"actual_qty": fisik[b["owner_entity_id"]]}))
    await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/submit", headers=h, json={}))
    return sid


async def _sesi_roll(klien, h, barang: dict, ukur: dict, hilang=(), kirim: bool = True, rak: dict | None = None) -> str:
    sid = (await _ok(await klien.post("/api/cycle-count/sessions", headers=h, json={"warehouse_id": WH, "name": "Opname roll dua"})))["id"]
    await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/roll-scope", headers=h, json={"node_id": ""}))
    for e in PTS:
        if e in hilang:
            await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/roll-missing-recount", headers=h, json={"roll_id": barang["roll"][e]}))
        else:
            await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/roll-scans", headers=h, json={
                "code": barang["no"][e], "bin_id": (rak or {}).get(e, BIN), "measured_qty": ukur[e]}))
    if kirim:
        await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/submit", headers=h, json={}))
    return sid


async def _periksa_tuntas(db, barang: dict, akhir: dict) -> None:
    """Stok, saldo, mutasi, dan jurnal tiap PT cocok satu sama lain dan masing-masing tepat satu kali."""
    for e, sisa in akhir.items():
        rolls = await db.inventory_rolls.find({"product_id": barang["prod"], "owner_entity_id": e}, {"_id": 0}).to_list(None)
        fisik = round(sum(r["length_remaining"] for r in rolls if r["status"] == "available"), 2)
        assert fisik == sisa, (e, fisik)
        assert not [r for r in rolls if r.get("count_op") or r.get("opname_potong")], "penanda proses tidak tertinggal"
        mut = await db.inventory_movements.find({"product_id": barang["prod"], "owner_entity_id": e, "quantity": {"$ne": 0}}, {"_id": 0}).to_list(None)
        assert round(sum(m["quantity"] for m in mut), 2) == round(sisa - 50, 2), (e, mut)
        assert len(mut) == (0 if sisa == 50 else 1), (e, mut)
        saldo = await db.inventory_balances.find_one({"product_id": barang["prod"], "warehouse_id": WH, "owner_entity_id": e}, {"_id": 0})
        assert round(float((saldo or {}).get("on_hand_qty") or 0), 2) == sisa, (e, saldo)
        je = await db.journal_entries.find({"source_type": "cycle_count_variance", "entity_id": e, "status": {"$ne": "void"},
                                            "lines.debit": round(abs(sisa - 50) * MODAL, 2), "description": {"$regex": "Opname"}}, {"_id": 0}).to_list(None)
        kunci = [j for j in je if barang["prod"].upper() in str(j).upper() or barang["no"][e] in str(j)]
        assert len(kunci) == (0 if sisa == 50 else 1), (e, je)
        for j in kunci:
            assert sum(x["debit"] for x in j["lines"]) == sum(x["credit"] for x in j["lines"]) == abs(sisa - 50) * MODAL


# ─── 1. Wewenang dari PT yang ada di sesi ───────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("cara", ["roll", "barang"])
@pytest.mark.parametrize("siapa", ["dua_pt", "dua_pt_ksc"])
async def test_memutus_opname_wajib_berwenang_di_semua_pt_sesi(klien, db, op, barang, cara, siapa):
    fisik = {KSC: 48, KANDA: 52, CST: 45}
    if cara == "roll":
        sid = await _sesi_roll(klien, op["petugas"], barang, fisik)
        pintu = [("roll-finalize", {"reason": "hasil hitung ulang"}), ("approve", {"reason": "hasil hitung ulang"})]
    else:
        sid = await _sesi_barang(klien, op["petugas"], barang["prod"], fisik)
        pintu = [("approve", {"reason": "hasil hitung ulang"})]
    for url, isi in [*pintu, ("reject", {"reason": "salah hitung semua"}), ("reopen", {})]:
        r = await klien.post(f"/api/cycle-count/sessions/{sid}/{url}", headers=op[siapa], json=isi)
        assert r.status_code == 403, (url, r.status_code, r.text[:300])
        assert "GOP2" in r.text.upper() or "Uji" in r.text, "pesannya menyebut PT-nya: " + r.text[:300]
    assert (await db.cycle_count_sessions.find_one({"id": sid}))["status"] == "submitted"
    await _periksa_tuntas(db, barang, {e: 50 for e in PTS})


async def test_wewenang_dinilai_juga_saat_barang_pt_lain_cocok(klien, db, op, barang):
    """Barang PT ketiga tidak berselisih pun menutup hitungannya tetap memutus untuk PT itu."""
    sid = await _sesi_roll(klien, op["petugas"], barang, {KSC: 48, KANDA: 50, CST: 50})
    r = await klien.post(f"/api/cycle-count/sessions/{sid}/roll-finalize", headers=op["dua_pt"], json={"reason": "hasil hitung ulang"})
    assert r.status_code == 403, r.text[:300]


async def test_peran_per_pt_hanya_melihat_barang_ptnya(klien, op, barang):
    """Rincian sesi untuk peran per PT: baris, roll yang diharapkan, dan hasil pindai PT lain tidak ikut."""
    satu = await _sesi_barang(klien, op["petugas"], barang["prod"], {e: 50 for e in PTS})
    dua = await _sesi_roll(klien, op["petugas"], barang, {e: 50 for e in PTS})
    for sid in (satu, dua):
        for h in (op["dua_pt"], op["dua_pt_ksc"]):
            j = await _ok(await klien.get(f"/api/cycle-count/sessions/{sid}", headers=h))
            teks = str(j)
            assert barang["roll"][CST] not in teks and barang["no"][CST] not in teks and CST not in teks, teks[:400]
            assert {x["entity_id"] for x in j["per_pt"]} == {KSC, KANDA}
            assert j["barang_pt_lain"] == 1
        j = await _ok(await klien.get(f"/api/cycle-count/sessions/{sid}", headers=op["petugas"]))
        assert {x["entity_id"] for x in j["per_pt"]} == set(PTS) and not j.get("barang_pt_lain")
    j = await _ok(await klien.get(f"/api/cycle-count/sessions/{dua}/roll-reconcile", headers=op["dua_pt"]))
    assert CST not in str(j) and barang["no"][CST] not in str(j)


# ─── 2. Terhenti di tengah → dilanjutkan ────────────────────────────────────────────────────────────────────────────
def _gagal_sekali(monkeypatch, obj, nama: str, cocok=lambda *a, **k: True, sisa=None):
    asli, sisa = getattr(obj, nama), {"n": 1} if sisa is None else sisa

    async def _palsu(*a, **kw):
        if sisa["n"] and cocok(*a, **kw):
            sisa["n"] -= 1
            raise RuntimeError(f"uji: {nama} dipaksa gagal")
        return await asli(*a, **kw)
    monkeypatch.setattr(obj, nama, _palsu)
    return sisa


def _titik(monkeypatch, db, titik: str):
    from services import gl_service, stock_count_roll_service, stock_count_service
    if titik == "jurnal":
        return _gagal_sekali(monkeypatch, gl_service, "_insert_entry",
                             lambda *a, **k: KANDA in (k.get("entity_id"), *a) and k.get("source_type") == "cycle_count_variance")
    if titik == "saldo":
        sisa = {"n": 1}   # satu kegagalan untuk kedua modul
        for m in (stock_count_service, stock_count_roll_service):
            _gagal_sekali(monkeypatch, m, "rebuild_balance", lambda p, w, e: e == KANDA, sisa)
        return sisa
    if titik == "mutasi":     # roll sudah berubah, mutasinya belum tertulis
        kelas, sisa = type(db.inventory_movements), {"n": 1}

        def _mutasi(d):
            d = d.get("$setOnInsert", d) if isinstance(d, dict) else {}
            return KANDA in (d.get("owner_entity_id"), d.get("entity_id")) and "movement_type" in d
        _gagal_sekali(monkeypatch, kelas, "insert_one", lambda self, d, *a, **k: _mutasi(d), sisa)
        _gagal_sekali(monkeypatch, kelas, "update_one", lambda self, q, d, *a, **k: _mutasi(d), sisa)
        return sisa
    raise AssertionError(titik)


@pytest.mark.parametrize("titik", ["jurnal", "saldo", "mutasi"])
@pytest.mark.parametrize("beda", ["kurang", "lebih"])
@pytest.mark.parametrize("dibuka", [False, True], ids=["langsung", "dibuka_dulu"])
async def test_opname_per_barang_dilanjutkan(klien, db, op, barang, monkeypatch, titik, beda, dibuka):
    fisik = {KSC: 48, KANDA: 44 if beda == "kurang" else 53, CST: 47}
    sid = await _sesi_barang(klien, op["petugas"], barang["prod"], fisik)
    with monkeypatch.context() as mp:
        sisa = _titik(mp, db, titik)
        r = await klien.post(f"/api/cycle-count/sessions/{sid}/approve", headers=op["kepala"], json={"reason": "Selisih opname bulanan"})
        assert r.status_code >= 400 and sisa["n"] == 0, (r.status_code, r.text[:300], sisa)
    assert (await db.cycle_count_sessions.find_one({"id": sid}))["status"] == "submitted"
    # sebagian stok sudah berubah: tidak boleh ditolak. Putaran 3: "Hitung ulang" kini boleh (dulu 409, sehingga sesi buntu
    # bila stok sisanya bergerak); yang sudah atau sedang disesuaikan tidak ikut dihitung lagi, jadi hasil akhirnya sama.
    r = await klien.post(f"/api/cycle-count/sessions/{sid}/reject", headers=op["kepala"], json={"reason": "batal saja semuanya"})
    assert r.status_code == 409, r.text[:300]
    if dibuka:
        assert not (await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/reopen", headers=op["kepala"], json={})))["recount_items"]
        await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/submit", headers=op["petugas"]))
    j = await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/approve", headers=op["kepala"], json={"reason": "Selisih opname bulanan"}))
    assert j["status"] == "approved" and not j.get("saga_lock"), j.get("exceptions")
    assert all(i["adjustment"]["status"] == "applied" and i["adjustment"]["journal_id"] for i in j["items"])
    await _periksa_tuntas(db, barang, fisik)


@pytest.mark.parametrize("titik", ["jurnal", "saldo", "mutasi"])
async def test_opname_per_roll_dan_roll_hilang_dilanjutkan(klien, db, op, barang, monkeypatch, titik):
    """Roll Kanda hilang dan dihapus dari stok; terhenti sesudahnya → finalisasi ulang menuntaskan jurnalnya."""
    sid = await _sesi_roll(klien, op["petugas"], barang, {KSC: 48, CST: 47}, hilang=(KANDA,), kirim=False)
    with monkeypatch.context() as mp:
        sisa = _titik(mp, db, titik)
        r = await klien.post(f"/api/cycle-count/sessions/{sid}/roll-finalize", headers=op["kepala"], json={"reason": "Hasil hitung ulang rak"})
        assert r.status_code >= 400 and sisa["n"] == 0, (r.status_code, r.text[:300], sisa)
    j = await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/roll-finalize", headers=op["kepala"], json={"reason": "Hasil hitung ulang rak"}))
    assert str(j["status"]).startswith("approved"), j
    hilang = {m["roll_id"]: m for m in j["missing"]}
    assert hilang[barang["roll"][KANDA]]["adjustment"]["journal_id"], hilang
    assert {x["entity_id"] for x in j["per_pt"] if x["journal_ids"]} == set(PTS)
    await _periksa_tuntas(db, barang, {KSC: 48, KANDA: 0, CST: 47})


async def test_roll_temuan_dilanjutkan(klien, db, op, barang, monkeypatch):
    """Kode tak dikenal → roll baru. Terhenti di antara roll dan mutasinya → percobaan ulang melengkapi, tidak menggandakan."""
    h = op["petugas"]
    sid = await _sesi_roll(klien, h, barang, {e: 50 for e in PTS}, kirim=False)
    scan = (await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/roll-scans", headers=h, json={
        "code": f"TANPA-LABEL-{barang['prod']}", "bin_id": BIN, "measured_qty": 12})))["scan"]
    isi = {"reason": "Roll tanpa label", "new_rolls": [{"scan_id": scan["id"], "product_id": barang["prod"], "owner_entity_id": KANDA, "qty": 12}]}
    with monkeypatch.context() as mp:
        sisa = _titik(mp, db, "mutasi")
        r = await klien.post(f"/api/cycle-count/sessions/{sid}/roll-finalize", headers=op["kepala"], json=isi)
        assert r.status_code >= 400 and sisa["n"] == 0
    await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/roll-finalize", headers=op["kepala"], json=isi))
    await _periksa_tuntas(db, barang, {KSC: 50, KANDA: 62, CST: 50})


# ─── Butir kecil ────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_roll_asing_tidak_dihitung_cocok(klien, db, op, barang):
    """Roll yang ditemukan di rak lain bukan "cocok": hasil per PT menyebutnya tersendiri."""
    sid = await _sesi_roll(klien, op["petugas"], barang, {e: 50 for e in PTS}, rak={KANDA: BIN2})
    per = {x["entity_id"]: x for x in (await _ok(await klien.get(f"/api/cycle-count/sessions/{sid}", headers=op["petugas"])))["per_pt"]}
    assert (per[KSC]["cocok"], per[KANDA]["cocok"], per[KANDA]["salah_tempat"]) == (1, 0, 1), per


async def test_periode_tertutup_menyebut_ptnya(klien, db, op, barang):
    from pembantu import tutup_periode
    from services.book_date import tanggal_buku
    sid = await _sesi_barang(klien, op["petugas"], barang["prod"], {KSC: 48, KANDA: 50, CST: 47})
    c = await tutup_periode(CST, tanggal_buku()[:7])
    try:
        r = await klien.post(f"/api/cycle-count/sessions/{sid}/approve", headers=op["kepala"], json={"reason": "Selisih opname bulanan"})
    finally:
        await db.period_closings.delete_one({"id": c["id"]})
    nama = (await db.business_entities.find_one({"id": CST}, {"_id": 0})).get("short_name")
    assert r.status_code == 409 and nama and nama in r.text, (nama, r.text[:300])
    await _periksa_tuntas(db, barang, {e: 50 for e in PTS})
