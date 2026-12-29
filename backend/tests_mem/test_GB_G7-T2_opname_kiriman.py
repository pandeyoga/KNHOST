"""G7-T2 — hitungan opname yang tersimpan di HP dan baru terkirim belakangan: yang dibuat sebelum barangnya diminta dihitung
ulang, atau sebelum rollnya berubah, tidak mengisi hitungan. Umurnya dihitung HP (`X-Antre-Detik`), jadi jam HP tidak berpengaruh."""
from __future__ import annotations

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, WH, BIN, BIN2 = "ent_ksc", "wh_uji_kl", "b_kl_1", "b_kl_2"
_nomor = iter(range(1, 999))


def antre(h, detik=None):
    """Kepala permintaan dari antrean HP; `detik` = umur kiriman, None = HP memakai versi lama yang belum menyebutnya."""
    return {**h, "X-Idempotency-Auto": "true", **({} if detik is None else {"X-Antre-Detik": str(detik)})}


@pytest.fixture(scope="module")
async def h(db, klien, akun, sesi):
    await db.warehouses.insert_one({"id": WH, "name": "Gudang Kiriman Lama", "code": "WH-KL", "active": True, "sharing_mode": "shared",
                                    "entity_ids": [], "city": "Bandung", "zones": [{"id": "z_kl", "name": "Zona", "racks": [
                                        {"id": "r_kl", "name": "Rak", "levels": [{"id": "l_kl", "name": "1", "bins": [
                                            {"id": BIN, "code": "KL-01"}, {"id": BIN2, "code": "KL-02"}]}]}]}]})
    return {"petugas": await sesi(await akun("warehouse", entitas=(KSC,))),
            "kepala": await sesi(await akun("warehouse_admin", entitas=(KSC,)))}


async def _ok(r):
    assert r.status_code == 200, r.text[:500]
    return r.json()


@pytest.fixture
async def roll(db, h):
    from services.roll_service import rebuild_balance
    n = next(_nomor)
    await db.inventory_rolls.update_many({"warehouse_id": WH}, {"$set": {"warehouse_id": "wh_uji_arsip"}})
    await db.products.insert_one({"id": f"prod_kl_{n}", "sku": f"KL-{n}", "name": f"Kain {n}", "base_unit": "meter", "unit": "meter",
                                  "harga_pokok": 10000, "price": 25000, "active": True, "status": "active"})
    d = {"id": f"roll_kl_{n}", "roll_no": f"KL-{n}-A", "product_id": f"prod_kl_{n}", "lot": "L1", "owner_entity_id": KSC, "entity_id": KSC,
         "warehouse_id": WH, "bin_id": BIN, "status": "available", "length_initial": 50.0, "length_remaining": 50.0, "length_reserved": 0.0,
         "unit": "meter", "unit_cost": 10000.0, "base_unit_cost": 10000.0, "created_at": "2026-01-01T00:00:00+00:00",
         "updated_at": "2026-01-01T00:00:00+00:00"}
    await db.inventory_rolls.insert_one(dict(d))
    await rebuild_balance(d["product_id"], WH, KSC)
    return d


async def _sesi_roll(klien, h) -> str:
    sid = (await _ok(await klien.post("/api/cycle-count/sessions", headers=h, json={"warehouse_id": WH, "name": "Opname kiriman"})))["id"]
    await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/roll-scope", headers=h, json={"node_id": ""}))
    return sid


def _pindai(klien, sid, h, roll, ukur, rak=BIN):
    return klien.post(f"/api/cycle-count/sessions/{sid}/roll-scans", headers=h, json={"code": roll["roll_no"], "bin_id": rak, "measured_qty": ukur})


async def _dipotong(db, roll, sisa):
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"length_remaining": sisa, "updated_at": now_iso()}})


async def _baris(db, sid):
    return (await db.cycle_count_sessions.find_one({"id": sid}))["roll_count"]["scans"]


@pytest.fixture
async def minta_ulang(klien, db, h, roll):
    """Roll dihitung 48, lalu dipotong orang lain menjadi 40 sebelum disetujui → persetujuannya meminta roll itu dihitung lagi."""
    sid = await _sesi_roll(klien, h["petugas"])
    await _ok(await _pindai(klien, sid, h["petugas"], roll, 48))
    await _dipotong(db, roll, 40.0)
    r = await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/roll-finalize", headers=h["kepala"], json={"reason": "hasil hitung diperiksa"}))
    assert r["recount"], r
    assert (await _baris(db, sid))[0]["adjustment"]["status"] == "recount"
    return sid


@pytest.mark.parametrize("umur", [3600, None])
async def test_kiriman_lama_tidak_mengisi_roll_yang_diminta_hitung_ulang(klien, db, h, roll, minta_ulang, umur):
    r = await _pindai(klien, minta_ulang, antre(h["petugas"], umur), roll, 48)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "HITUNG_LAGI" and roll["roll_no"] in r.json()["detail"]["message"]
    baris = (await _baris(db, minta_ulang))[0]
    assert baris["adjustment"]["status"] == "recount" and baris["live_qty"] == 50.0, "baris lamanya tidak tersentuh"
    r = await _ok(await klien.post(f"/api/cycle-count/sessions/{minta_ulang}/roll-finalize", headers=h["kepala"], json={"reason": "hasil hitung diperiksa"}))
    assert r["recount"], "tetap menunggu dihitung lagi"
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["length_remaining"] == 40.0


@pytest.mark.parametrize("kepala", [lambda h: h, lambda h: antre(h, 0)])
async def test_hitungan_sesudah_diminta_ulang_diterima(klien, db, h, roll, minta_ulang, kepala):
    """Dihitung lagi sekarang: langsung, atau lewat antrean HP yang baru beberapa detik."""
    r = await _ok(await _pindai(klien, minta_ulang, kepala(h["petugas"]), roll, 39.5))
    assert r["duplicate"] is False
    baris = (await _baris(db, minta_ulang))[0]
    assert "adjustment" not in baris and (baris["measured_qty"], baris["live_qty"]) == (39.5, 40.0)


@pytest.mark.parametrize("ubah,ukur,rak", [({"length_remaining": 30.0}, 50, BIN), ({"bin_id": BIN2}, 50, BIN)])
async def test_kiriman_lama_atas_roll_yang_sudah_berubah_ditolak(klien, db, h, roll, ubah, ukur, rak):
    """Dihitung satu jam lalu, sesudah itu rollnya dipotong atau dipindah: hitungan lama akan mengembalikan yang sudah berubah."""
    sid = await _sesi_roll(klien, h["petugas"])
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {**ubah, "updated_at": now_iso()}})
    r = await _pindai(klien, sid, antre(h["petugas"], 3600), roll, ukur, rak)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "HITUNG_LAGI", r.text
    assert await _baris(db, sid) == []


async def test_kiriman_lama_atas_roll_yang_tidak_berubah_diterima(klien, db, h, roll):
    sid = await _sesi_roll(klien, h["petugas"])
    assert "qty_diff" in (await _ok(await _pindai(klien, sid, antre(h["petugas"], 3600), roll, 47)))["scan"]["kinds"]


async def test_kiriman_lama_yang_cocok_dengan_keadaan_kini_diterima(klien, db, h, roll):
    """Rollnya sempat dipesan (berubah), tetapi rak dan panjangnya sama dengan yang dihitung: tidak perlu dihitung lagi."""
    sid = await _sesi_roll(klien, h["petugas"])
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"status": "reserved", "updated_at": now_iso()}})
    assert (await _ok(await _pindai(klien, sid, antre(h["petugas"], 3600), roll, 50)))["scan"]["kinds"] == ["matched"]


async def test_opname_per_barang_kiriman_lama_tidak_mengisi_hitung_ulang(klien, db, h, roll):
    """PP-18 (A03) — cara per barang ditutup: hitungan yang tertinggal di antrean HP dijawab 410 beserta jalan penggantinya, dan tidak mengisi apa pun."""
    from pembantu_opname_lama import sesi_barang
    sid = await sesi_barang(klien, h["petugas"], WH, roll["product_id"], {KSC: None}, nama="Per barang", kirim=False)
    [it] = (await db.cycle_count_sessions.find_one({"id": sid}))["items"]
    for r in (await klien.patch(f"/api/cycle-count/sessions/{sid}/items/{it['id']}", headers=antre(h["petugas"], 3600), json={"actual_qty": 48}),
              await klien.post(f"/api/cycle-count/sessions/{sid}/items", headers=h["petugas"], json={"product_id": roll["product_id"]})):
        assert r.status_code == 410 and "per roll" in r.text, r.text
    assert (await db.cycle_count_sessions.find_one({"id": sid}))["items"] == [it]


@pytest.mark.parametrize("isi", ["-5", "abc", "nan", "1e999"])
async def test_umur_kiriman_yang_tidak_terbaca_dianggap_tidak_diketahui(klien, db, h, roll, minta_ulang, isi):
    r = await _pindai(klien, minta_ulang, {**antre(h["petugas"]), "X-Antre-Detik": isi}, roll, 48)
    assert r.status_code == 409, r.text


async def test_kartu_setujui_tidak_memutus_opname_yang_baru_dibuka_kembali(klien, db, h, roll, monkeypatch):
    """Dibuka kembali untuk dihitung ulang tepat sesudah kartu Setujui membaca sesinya: hasil lamanya tidak diterapkan."""
    from routers import cycle_count as cc
    sid = await _sesi_roll(klien, h["petugas"])
    await _ok(await _pindai(klien, sid, h["petugas"], roll, 48))
    await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/submit", headers=h["petugas"], json={}))
    asli, ke = cc._load_session, []

    async def baca(session_id, request):
        s = await asli(session_id, request)
        ke.append(1)
        if len(ke) == 1:
            monkeypatch.setattr(cc, "_load_session", asli)
            await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/reopen", headers=h["kepala"], json={}))
        return s
    monkeypatch.setattr(cc, "_load_session", baca)
    r = await klien.post(f"/api/cycle-count/sessions/{sid}/approve", headers=h["kepala"], json={"reason": "hasil hitung diperiksa"})
    assert r.status_code == 409 and "dibuka kembali" in r.text, r.text[:300]
    assert (await db.cycle_count_sessions.find_one({"id": sid}))["status"] == "open"
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["length_remaining"] == 50.0


# ─── Opname per roll yang dibuka kembali: hitungan yang salah bisa digantikan ─────────────────────────────────────────

@pytest.fixture
async def dibuka_lagi(klien, db, h, roll):
    """Roll 50 m salah diukur 5 m, dikirim, lalu Admin Gudang menekan Hitung ulang."""
    sid = await _sesi_roll(klien, h["petugas"])
    await _ok(await _pindai(klien, sid, h["petugas"], roll, 5))
    await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/submit", headers=h["petugas"], json={}))
    await _ok(await klien.post(f"/api/cycle-count/sessions/{sid}/reopen", headers=h["kepala"], json={}))
    return sid


async def _setujui(klien, h, sid):
    j = f"/api/cycle-count/sessions/{sid}"
    await _ok(await klien.post(f"{j}/submit", headers=h["petugas"], json={}))
    return await _ok(await klien.post(f"{j}/approve", headers=h["kepala"], json={"reason": "hasil hitung diperiksa"}))


@pytest.mark.parametrize("kepala", [lambda h: h, lambda h: antre(h, 0)])
async def test_roll_salah_ukur_bisa_dihitung_lagi_sesudah_dibuka_kembali(klien, db, h, roll, dibuka_lagi, kepala):
    rek = await _ok(await klien.get(f"/api/cycle-count/sessions/{dibuka_lagi}/roll-reconcile", headers=h["petugas"]))
    assert rek["lines"][0]["hitung_lagi"] is True
    r = await _ok(await _pindai(klien, dibuka_lagi, kepala(h["petugas"]), roll, 49, BIN2))
    assert r["duplicate"] is False and r["scan"]["measured_qty"] == 49
    baris = await _baris(db, dibuka_lagi)
    assert len(baris) == 1 and (baris[0]["measured_qty"], baris[0]["bin_id"]) == (49, BIN2)
    rek = await _ok(await klien.get(f"/api/cycle-count/sessions/{dibuka_lagi}/roll-reconcile", headers=h["petugas"]))
    assert rek["lines"][0]["hitung_lagi"] is False
    assert (await _ok(await _pindai(klien, dibuka_lagi, h["petugas"], roll, 49, BIN2)))["duplicate"] is True, "isinya sama: pindaian ganda"
    await _setujui(klien, h, dibuka_lagi)
    d = await db.inventory_rolls.find_one({"id": roll["id"]})
    assert (d["length_remaining"], d["bin_id"]) == (49.0, BIN2)


async def test_yang_tidak_dipindai_lagi_memakai_hitungan_lama(klien, db, h, roll, dibuka_lagi):
    await _setujui(klien, h, dibuka_lagi)
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["length_remaining"] == 5.0


@pytest.mark.parametrize("umur,kode", [(3600, 200), (None, 409)])
async def test_kiriman_lama_sesudah_dibuka_kembali_tidak_menggantikan(klien, db, h, roll, dibuka_lagi, umur, kode):
    """Dibuat sebelum dibuka kembali = pindai ganda seperti biasa; HP versi lama yang tidak menyebut umurnya diminta menghitung lagi."""
    r = await _pindai(klien, dibuka_lagi, antre(h["petugas"], umur), roll, 20)
    assert r.status_code == kode and (kode == 409 or r.json()["duplicate"] is True), r.text
    assert (await _baris(db, dibuka_lagi))[0]["measured_qty"] == 5.0


async def test_yang_pernah_beda_panjang_harus_diukur_lagi(klien, db, h, roll, dibuka_lagi):
    """Dipindai ulang tanpa ukuran: selisih yang sudah dicatat tidak hilang diam-diam."""
    r = await _pindai(klien, dibuka_lagi, h["petugas"], roll, None)
    assert r.status_code == 409 and "5 m" in r.json()["detail"]["message"], r.text
    assert (await _baris(db, dibuka_lagi))[0]["measured_qty"] == 5.0


async def test_sesi_yang_belum_pernah_dikirim_tetap_menolak_pindai_ganda(klien, db, h, roll):
    """PP-18 (PG-930, 931) — pindaian yang isinya sama tetap ganda; ukuran yang berbeda menjadi hitungan kedua, dan yang pertama tidak hilang."""
    sid = await _sesi_roll(klien, h["petugas"])
    await _ok(await _pindai(klien, sid, h["petugas"], roll, 48))
    for ukur in (48, None):
        assert (await _ok(await _pindai(klien, sid, h["petugas"], roll, ukur)))["duplicate"] is True
    assert [(x["measured_qty"], x.get("riwayat")) for x in await _baris(db, sid)] == [(48, None)]


async def test_roll_yang_stoknya_sudah_mulai_disesuaikan_tidak_diganti(klien, db, h, roll, dibuka_lagi):
    """Penerapannya terhenti di tengah lalu sesinya dibuka kembali: roll itu dituntaskan memakai hitungan lamanya."""
    await db.cycle_count_sessions.update_one({"id": dibuka_lagi}, {"$set": {f"roll_count.ops.scan_{roll['id']}": {"token": "cop_x", "status": "pending"}}})
    assert (await _ok(await _pindai(klien, dibuka_lagi, h["petugas"], roll, 49)))["duplicate"] is True
    assert (await _baris(db, dibuka_lagi))[0]["measured_qty"] == 5.0
