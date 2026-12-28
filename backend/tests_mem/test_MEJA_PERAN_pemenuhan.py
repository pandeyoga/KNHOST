"""MEJA-PERAN (tinjauan, temuan 1b) — keputusan pemenuhan yang sama terkirim dua kali tidak menjadi dua transaksi.

Dua lapis, keduanya mekanisme yang sudah ada: `Idempotency-Key` (kirim ulang sebelum jawabannya tiba = jawaban pertama) dan angka yang
dilihat penyusunnya (`services/simpan_usang.py`): rencana dari kekurangan yang sudah lain ditolak 409 dengan kalimat yang jelas.
Yang benar-benar bersamaan diuji di MongoDB asli (`tests/test_bp_MEJA_dua_orang_mongo.py`).
"""
from test_GB_G1D_lot import _masuk
from test_GB_G1D_pemenuhan_jujur import _menunggu



async def _siap(klien, db, sesi):
    # Kurang 100, stok sendiri 40. Sesudah sebuah keputusan, sisa stok sendiri ikut mengisi pesanannya (kunci pesanan lepas): kurangnya 60.
    h, pid, so, _ = await _menunggu(klien, db, sesi)
    alamat = f"/api/sales-admin/orders/{so['id']}/fulfillment-plan"
    ln = (await klien.get(alamat, headers=h)).json()["lines"][0]
    lihat = {pid: {"kurang": ln["backorder_qty"], "direncanakan": ln["planned_qty"], "keputusan": 0}}

    async def kirim(stok=15, dilihat=lihat, **kepala):
        isi = {"note": "", "lines": [{"product_id": pid, "stock_qty": stok}], **({"dilihat": dilihat} if dilihat is not None else {})}
        return await klien.post(alamat, headers={**h, **kepala}, json=isi)

    async def terisi():
        d = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
        return sum(a["quantity"] for a in d.get("allocations") or []), len(d.get("fulfillment_decisions") or [])
    return kirim, terisi, alamat, h, pid


async def test_dua_kiriman_sama_berurutan_dari_layar_yang_sama(klien, db, sesi):
    kirim, terisi, *_ = await _siap(klien, db, sesi)
    assert (await kirim()).status_code == 200
    r = await kirim()                                           # tekan kedua: angkanya masih yang lama
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert d["code"] == "ISIAN_USANG"
    assert "Kekurangan" in d["message"] and "kini 60" in d["message"] and "sudah diubah Anda sendiri dari layar lain" in d["message"], d
    assert await terisi() == (40, 1)


async def test_kunci_permintaan_sama_memutar_jawaban_pertama(klien, db, sesi):
    kirim, terisi, *_ = await _siap(klien, db, sesi)
    a, b = await kirim(**{"Idempotency-Key": "pemenuhan-uji-1"}), await kirim(**{"Idempotency-Key": "pemenuhan-uji-1"})
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    assert b.headers.get("X-Idempotent-Replay") == "true" and a.json()["decision"]["at"] == b.json()["decision"]["at"]
    assert await terisi() == (40, 1)


async def test_kekurangan_basi_menyebut_rekan_yang_mendahului(klien, db, sesi):
    kirim, terisi, alamat, h, pid = await _siap(klien, db, sesi)
    rekan = await sesi("manager@kainnusantara.id")
    r = await klien.post(alamat, headers=rekan, json={"lines": [{"product_id": pid, "stock_qty": 10}], "dilihat": {pid: {"kurang": 100, "direncanakan": 0}}})
    assert r.status_code == 200, r.text
    nama = r.json()["decision"]["by"]
    r = await kirim(20)
    assert r.status_code == 409 and f"sudah diubah {nama}" in r.json()["detail"]["message"] and "Simpanan Anda belum masuk" in r.text, r.text
    assert r.json()["detail"]["terkini"][pid] == {"kurang": 60, "direncanakan": 0}
    assert await terisi() == (40, 1)
    await _masuk(db, pid, "A", 30)
    r = await kirim(20, {pid: {"kurang": 60, "direncanakan": 0, "keputusan": 1}})      # sesudah melihat angka terbarunya
    assert r.status_code == 200, r.text
    assert await terisi() == (70, 2)


async def test_kekurangan_berubah_tanpa_keputusan_siapa_pun(klien, db, sesi):
    kirim, terisi, *_, pid = await _siap(klien, db, sesi)
    r = await kirim(10, {pid: {"kurang": 120, "direncanakan": 0, "keputusan": 0}})
    assert r.status_code == 409 and "barang masuk atau perubahan pesanan" in r.text, r.text
    assert (await terisi())[1] == 0


async def test_layar_lama_tanpa_penanda_diminta_muat_ulang(klien, db, sesi):
    kirim, terisi, *_ = await _siap(klien, db, sesi)
    r = await kirim(10, None)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PENANDA_KURANG" and "Muat ulang" in r.text, r.text
    assert (await terisi())[1] == 0
