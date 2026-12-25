"""G5-D — Laporan Mutasi: layar membaca ringkasan per halaman; merangkai semua halaman = ringkasan lengkap, baris per baris."""
import json

import pytest

pytestmark = pytest.mark.anyio   # uji berparameter butuh tandanya sejak berkas dibaca
SUMMARY = "/api/inventory/movement-report/summary"
CHECK = "/api/inventory/movement-report/check"
ROWS = "/api/inventory/movement-report/rows"
DES = {"dari": "2026-12-01", "sampai": "2026-12-31"}
PT = "ent_ksc"
N = 70


@pytest.fixture(scope="module")
async def isi(aplikasi, db):
    """70 barang di dua gudang dan dua lot; sebagian berselisih, sebagian nol, dua tanpa SKU / tanpa master."""
    await db.warehouses.insert_many([{"id": f"wh_g5dm_{g}", "code": f"G5DM{g}", "name": f"Gudang G5D {g}", "zones": [], "active": True,
                                      "sharing_mode": "shared", "entity_ids": []} for g in "AB"])
    await db.products.insert_many([{"id": f"prod_g5dm_{(i * 37) % N:03d}", "sku": f"G5DM-{(i * 37) % N:03d}", "name": f"Kain {i}", "base_unit": "yard",
                                    "status": "active"} for i in range(N)])
    await db.products.insert_one({"id": "prod_g5dm_tanpa_sku", "sku": "", "name": "Kain tanpa kode", "base_unit": "yard"})
    mov, roll = [], []
    for i in range(N):
        for g in "AB":
            for lot in ("L1", "L2"):
                rid = f"r_g5dm_{i}_{g}_{lot}"
                dasar = {"product_id": f"prod_g5dm_{i:03d}", "warehouse_id": f"wh_g5dm_{g}", "owner_entity_id": PT, "unit": "yard", "lot": lot, "roll_id": rid}
                mov.append({**dasar, "id": f"{rid}_m", "movement_type": "manual_receipt", "quantity": 50 + i, "timestamp": f"2026-1{1 + i % 2}-05T03:00:00+00:00"})
                if i % 9 != 4:   # sebagian roll tidak ada → selisih buku
                    roll.append({**dasar, "id": rid, "roll_no": rid, "status": "available", "length_remaining": 50 + i - (i % 3) * 5})
                if i % 3:
                    mov.append({**dasar, "id": f"{rid}_k", "movement_type": "outbound_ship", "quantity": (i % 3) * 5, "timestamp": "2026-12-09T03:00:00+00:00"})
    for pid in ("prod_g5dm_tanpa_sku", "prod_g5dm_sudah_dihapus"):
        mov.append({"id": f"m_{pid}", "product_id": pid, "warehouse_id": "wh_g5dm_A", "owner_entity_id": PT, "unit": "yard", "lot": "", "roll_id": "",
                    "movement_type": "manual_receipt", "quantity": 7, "timestamp": "2026-12-03T03:00:00+00:00"})
    mov.append({"id": "m_g5dm_lama", "product_id": "prod_g5dm_003", "warehouse_id": "wh_g5dm_A", "owner_entity_id": PT, "unit": "yard", "lot": "L1",
                "movement_type": "jenis_lama_x", "quantity": 1, "timestamp": "2026-12-03T03:00:00+00:00"})
    await db.inventory_movements.insert_many(mov)
    await db.inventory_rolls.insert_many(roll)


def _kunci(r):
    return (r["product_id"], r.get("warehouse_id", ""), r.get("lot", ""))


async def _semua_halaman(klien, h, **p):
    rows, sesudah, n = [], "", 0
    while True:
        r = await klien.get(SUMMARY, headers=h, params={**DES, **p, "bagian": "baris", "sesudah": sesudah})
        assert r.status_code == 200, r.text
        rows, sesudah, n = rows + r.json()["rows"], r.json().get("lanjut"), n + 1
        assert n < 60, "halaman tidak pernah habis"
        if not sesudah:
            return rows, n


@pytest.mark.parametrize("sedikit", [5000, 10])
async def test_semua_halaman_sama_dengan_ringkasan_lengkap(isi, klien, kepala_admin, monkeypatch, sedikit):
    from services import movement_report_service as svc
    monkeypatch.setattr(svc, "MUTASI_SEDIKIT", sedikit, raising=False)   # 10 = jalur cakupan besar (dibaca bertahap)
    for p in ({"per": "produk"}, {"per": "gudang"}, {"per": "lot"}, {"per": "produk", "arah": "keluar"}, {"per": "gudang", "warehouse_id": "wh_g5dm_B"},
              {"per": "lot", "lot": "L2"}, {"per": "produk", "jenis": "manual_receipt"}, {"per": "gudang", "product_id": "prod_g5dm_007"}):
        lengkap = (await klien.get(SUMMARY, headers=kepala_admin, params={**DES, **p})).json()
        rows, n = await _semua_halaman(klien, kepala_admin, **p)
        assert len(rows) == len({_kunci(r) for r in rows}), (p, "baris kembar")
        assert sorted(rows, key=_kunci) == sorted(lengkap["rows"], key=_kunci), p
        ber_sku = [_kunci(r) for r in rows if r["sku"]]
        assert ber_sku == [_kunci(r) for r in lengkap["rows"] if r["sku"]], (p, "urutan SKU")
        assert n > 1 or len(lengkap["rows"]) <= 25, (p, n)
        periksa = (await klien.get(CHECK, headers=kepala_admin, params={**DES, **p})).json()
        selisih = [abs(w["nilai"]) for w in lengkap["peringatan"] if w["kode"] == "SELISIH_BUKU"]
        assert (periksa["jumlah"], periksa["jumlah_selisih"]) == (len(lengkap["rows"]), len(selisih)), p
        pita = [abs(w["nilai"]) for w in periksa["peringatan"] if w["kode"] == "SELISIH_BUKU" and "nilai" in w]
        assert pita == sorted(selisih, reverse=True)[:5], p


async def test_halaman_kecil_dan_tidak_membaca_seluruh_buku(isi, klien, kepala_admin, db, monkeypatch):
    from services import movement_report_service as svc
    monkeypatch.setattr(svc, "MUTASI_SEDIKIT", 10, raising=False)
    cakup, asli = [], svc._buku

    async def catat(q, f, per):
        cakup.append(f.produk)
        return await asli(q, f, per)
    monkeypatch.setattr(svc, "_buku", catat)
    r = await klien.get(SUMMARY, headers=kepala_admin, params={**DES, "bagian": "baris"})
    d = r.json()
    assert len(d["rows"]) == 25 and d["lanjut"] and len(r.content) < 25_000
    assert cakup and all(c and len(c) <= 200 for c in cakup), "halaman pertama membaca mutasi semua barang"
    r = await klien.get(CHECK, headers=kepala_admin, params=DES)
    assert len(r.content) < 5_000, "peringatan dikirim satu per satu untuk semua barang"
    kode = [w["kode"] for w in r.json()["peringatan"]]
    assert kode.count("SELISIH_BUKU") == 6 and "JENIS_TAK_DIKENAL" in kode


async def test_rincian_menandai_hanya_baris_halaman(isi, klien, kepala_admin):
    """Rincian tanpa saringan arah = irisan rincian ber-arah: jumlah dan isi baris tidak berubah."""
    semua = (await klien.get(ROWS, headers=kepala_admin, params={**DES, "limit": 200, "warehouse_id": "wh_g5dm_A"})).json()
    arah = {a: (await klien.get(ROWS, headers=kepala_admin, params={**DES, "limit": 200, "warehouse_id": "wh_g5dm_A", "arah": a})).json()
            for a in ("masuk", "keluar", "pindah", "non_fisik")}
    assert semua["total"] == sum(x["total"] for x in arah.values()) == len(semua["rows"])
    satu = {r["id"]: json.dumps(r, sort_keys=True) for x in arah.values() for r in x["rows"]}
    assert satu == {r["id"]: json.dumps(r, sort_keys=True) for r in semua["rows"]}


async def test_izin_pemeriksaan(isi, klien, akun, sesi, peran_tanpa_acuan):
    peran = await peran_tanpa_acuan({"customer": ["view"]})
    h = await sesi(await akun(peran))
    assert (await klien.get(CHECK, headers=h, params=DES)).status_code == 403
