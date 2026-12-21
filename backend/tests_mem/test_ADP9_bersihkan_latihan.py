"""Task 9 (mode adaptasi) — skrip pembersihan stok latihan (P6): mode cek tidak menulis, rujukan/registrasi dijaga,
terapkan hanya daftar, idempoten, dan wajib --backup-ok."""
import json

import pytest

from scripts import bersihkan_stok_latihan as skrip

WH, PT, PROD = "wh_adp9", "ent_ksc", "prod_adp9"


def _roll(rid, via="initial", status="available", qty=100.0, lot="lot_a", **extra):
    return {"id": rid, "product_id": PROD, "warehouse_id": WH, "owner_entity_id": PT, "lot_id": lot, "unit": "meter",
            "status": status, "length_initial": qty, "length_remaining": qty, "reserved_ref": None,
            "acquired": {"via": via, "ref_id": "x"}, "roll_no": f"RL-{rid}", **extra}


def _mutasi(rid, tipe="initial_stock"):
    return {"id": f"mov_{rid}_{tipe}", "roll_id": rid, "movement_type": tipe, "product_id": PROD, "warehouse_id": WH,
            "owner_entity_id": PT, "quantity": 100.0}


async def _isi(db):
    for k in ("inventory_rolls", "inventory_movements", "inventory_lots", "inventory_balances", "rfid_tags",
              "sales_orders", "rfid_print_jobs", "audit_logs", "products", "warehouses", skrip.JURNAL):
        await db[k].delete_many({})
    await db.products.insert_one({"id": PROD, "name": "Kain Uji", "sku": "ADP9", "base_unit": "meter"})
    await db.warehouses.insert_one({"id": WH, "name": "Gudang Uji ADP9", "code": "G9"})
    rolls = [_roll(f"r_bersih{i}") for i in range(3)]                       # layak hapus (semua di lot_a)
    rolls += [_roll("r_so", lot="lot_b"), _roll("r_cetak", lot="lot_b"),   # dirujuk dokumen
              _roll("r_cadang", lot="lot_b", reserved_ref={"type": "sales_order", "id": "so_x"}),
              _roll("r_kirim", lot="lot_b", status="delivered"),
              _roll("r_reg", via="initial_registration", lot="lot_b"),      # dijaga
              _roll("r_inb", via="inbound", lot="lot_b")]
    await db.inventory_rolls.insert_many(rolls)
    await db.inventory_movements.insert_many([_mutasi(r["id"]) for r in rolls if r["acquired"]["via"] == "initial"])
    await db.inventory_movements.insert_one(_mutasi("r_reg", "initial_registration"))
    await db.inventory_lots.insert_many([{"id": "lot_a", "lot_number": "A", "product_id": PROD},
                                         {"id": "lot_b", "lot_number": "B", "product_id": PROD}])
    await db.rfid_tags.insert_one({"id": "rtag_1", "roll_id": "r_bersih0", "epc": "E1"})
    await db.sales_orders.insert_one({"id": "so_adp9", "so_number": "SO-ADP9",
                                      "lines": [{"product_id": PROD, "roll_ids": ["r_so"]}]})
    await db.rfid_print_jobs.insert_one({"id": "rpj_adp9", "items": [{"roll_id": "r_cetak", "status": "printed"}]})


async def _hitung(db):
    return {n: await db[n].count_documents({}) for n in sorted(await db.list_collection_names())}


async def _rolls(db):
    return {r["id"] async for r in db.inventory_rolls.find({}, {"_id": 0, "id": 1})}


async def test_cek_tidak_mengubah(aplikasi, db, tmp_path):
    await _isi(db)
    sebelum = await _hitung(db)
    laporan = await skrip.tulis_laporan(tmp_path)
    assert await _hitung(db) == sebelum
    assert sorted(p.name for p in tmp_path.iterdir()) == ["daftar_usulan.json", "laporan.json", "laporan.md"]
    assert laporan["ringkasan"]["layak_hapus"] == 3
    g = laporan["per_gudang_pt"][0]
    assert (g["roll"], g["mutasi"], g["tag"], g["lot_kosong"], g["qty_per_satuan"]) == (3, 3, 1, 1, {"meter": 300.0})
    assert "Gudang Uji ADP9" in (tmp_path / "laporan.md").read_text(encoding="utf-8")


async def test_roll_dirujuk_dikecualikan(aplikasi, db):
    await _isi(db)
    laporan = await skrip.cek()
    usulan = set(laporan["_usulan"])
    assert usulan == {"r_bersih0", "r_bersih1", "r_bersih2"}
    dirujuk = {r["roll_id"]: r for r in laporan["dirujuk_dokumen"]}
    assert set(dirujuk) == {"r_so", "r_cetak", "r_cadang", "r_kirim"}
    assert dirujuk["r_so"]["rujukan"][0]["koleksi"] == "sales_orders" and dirujuk["r_so"]["rujukan"][0]["nomor"] == "SO-ADP9"
    assert dirujuk["r_cetak"]["rujukan"][0]["koleksi"] == "rfid_print_jobs"
    assert "reserved_ref" in dirujuk["r_cadang"]["alasan"] and "status:delivered" in dirujuk["r_kirim"]["alasan"]


async def test_registrasi_dijaga(aplikasi, db):
    await _isi(db)
    laporan = await skrip.cek()
    dijaga = {r["roll_id"]: r["via"] for r in laporan["dijaga"]}
    assert dijaga == {"r_reg": "initial_registration", "r_inb": "inbound"}
    assert "r_reg" not in laporan["_usulan"]
    # walau dicantumkan di daftar, roll non-initial tidak pernah dihapus
    hasil = await skrip.terapkan({"roll_ids": ["r_reg", "r_inb"]}, True)
    assert hasil["dihapus"] == 0 and len(hasil["ditolak"]) == 2
    assert {"r_reg", "r_inb"} <= await _rolls(db)


async def test_terapkan_hanya_daftar(aplikasi, db):
    await _isi(db)
    hasil = await skrip.terapkan({"roll_ids": ["r_bersih0", "r_bersih1", "r_so"]}, True)
    assert hasil["dihapus"] == 2 and [t["roll_id"] for t in hasil["ditolak"]] == ["r_so"]   # dirujuk ditolak
    sisa = await _rolls(db)
    assert "r_bersih0" not in sisa and "r_bersih1" not in sisa
    assert {"r_bersih2", "r_so", "r_cetak", "r_cadang", "r_kirim", "r_reg", "r_inb"} <= sisa
    # mutasi initial_stock & tag ikut hilang; mutasi roll lain tetap
    assert await db.inventory_movements.count_documents({"roll_id": {"$in": ["r_bersih0", "r_bersih1"]}}) == 0
    assert await db.inventory_movements.count_documents({"roll_id": "r_bersih2"}) == 1
    assert await db.rfid_tags.count_documents({}) == 0
    assert await db.inventory_lots.count_documents({"id": "lot_a"}) == 1       # masih ada r_bersih2
    # saldo dihitung ulang = Σ roll tersisa (yang available)
    bal = await db.inventory_balances.find_one({"product_id": PROD, "warehouse_id": WH, "owner_entity_id": PT})
    sisa_avail = sum([r["length_remaining"] async for r in db.inventory_rolls.find({"status": "available"})])
    assert bal["available_qty"] == pytest.approx(sisa_avail)
    assert await db.products.count_documents({"id": PROD}) == 1
    assert await db.audit_logs.count_documents({"action": "bersihkan_stok_latihan"}) == 1
    # lot kosong ikut hilang
    await skrip.terapkan({"roll_ids": ["r_bersih2"]}, True)
    assert await db.inventory_lots.count_documents({"id": "lot_a"}) == 0


async def test_terapkan_per_gudang(aplikasi, db):
    await _isi(db)
    hasil = await skrip.terapkan({"gudang_ids": [WH]}, True)
    assert hasil["dihapus"] == 3 and hasil["ditolak"] == []
    assert await _rolls(db) == {"r_so", "r_cetak", "r_cadang", "r_kirim", "r_reg", "r_inb"}


async def test_terapkan_dua_kali_aman(aplikasi, db):
    await _isi(db)
    daftar = {"roll_ids": ["r_bersih0", "r_bersih1", "r_bersih2"]}
    h1 = await skrip.terapkan(daftar, True)
    keadaan = (await _hitung(db), await _rolls(db))
    h2 = await skrip.terapkan(daftar, True)
    assert (h1["dihapus"], h2["dihapus"], h2["sudah_tidak_ada"], h2["ditolak"]) == (3, 0, 3, [])
    assert (await _hitung(db), await _rolls(db)) == keadaan
    assert await db.audit_logs.count_documents({"action": "bersihkan_stok_latihan"}) == 1   # ulangan tak mencatat lagi


async def test_terapkan_tanpa_backup_ok_ditolak(aplikasi, db, tmp_path, capsys):
    await _isi(db)
    sebelum = await _hitung(db)
    with pytest.raises(ValueError, match="backup-ok"):
        await skrip.terapkan({"roll_ids": ["r_bersih0"]}, False)
    # jalur CLI: tanpa --backup-ok keluar 2 sebelum menyentuh apa pun
    f = tmp_path / "daftar.json"
    f.write_text(json.dumps({"roll_ids": ["r_bersih0"]}), encoding="utf-8")
    assert skrip.main(["--terapkan", "--daftar", str(f)]) == 2
    assert skrip.main(["--terapkan", "--backup-ok"]) == 2          # tanpa --daftar
    assert await _hitung(db) == sebelum and "r_bersih0" in await _rolls(db)


async def test_cek_melaporkan_saldo(aplikasi, db):
    await _isi(db)
    await db.inventory_balances.insert_one({"product_id": PROD, "warehouse_id": WH, "owner_entity_id": PT,
                                            "available_qty": 400.0, "on_hand_qty": 400.0, "roll_count": 4,
                                            "on_hand_roll_count": 4})
    laporan = await skrip.cek()
    p = laporan["per_produk"][0]
    assert p["saldo_sekarang"]["available_qty"] == 400.0 and p["ada_saldo"]
    assert p["saldo_sesudah_perkiraan"] == {"available_qty": 100.0, "on_hand_qty": 100.0, "roll_count": 1,
                                            "on_hand_roll_count": 1}
    g = laporan["per_gudang_pt"][0]
    assert g["saldo_sekarang"]["available_qty"] == 400.0 and g["saldo_sesudah_perkiraan"]["available_qty"] == 100.0
    assert not g["perkiraan_tak_pasti"]


async def test_id_roll_sebagai_kunci_dict_dihitung_rujukan(aplikasi, db):
    await _isi(db)
    await db.rfid_print_jobs.insert_one({"id": "rpj_kunci", "peta": {"r_bersih2": {"status": "x"}}})
    laporan = await skrip.cek()
    assert set(laporan["_usulan"]) == {"r_bersih0", "r_bersih1"}
    ruj = next(r for r in laporan["dirujuk_dokumen"] if r["roll_id"] == "r_bersih2")["rujukan"][0]
    assert ruj["koleksi"] == "rfid_print_jobs" and ruj["bidang"] == "peta.<kunci>"
    hasil = await skrip.terapkan({"roll_ids": ["r_bersih2"]}, True)
    assert hasil["dihapus"] == 0 and "r_bersih2" in await _rolls(db)


async def test_berubah_saat_hapus_dilewati(aplikasi, db, monkeypatch):
    await _isi(db)
    asli = skrip.analisis

    async def analisis_lalu_berubah():
        a = await asli()
        # sesudah analisis, SO lain mencadangkan r_bersih1 dan r_bersih2 terkirim
        await db.inventory_rolls.update_one({"id": "r_bersih1"}, {"$set": {"status": "reserved",
                                            "reserved_ref": {"type": "sales_order", "id": "so_baru"}}})
        await db.inventory_rolls.update_one({"id": "r_bersih2"}, {"$set": {"status": "delivered"}})
        return a
    monkeypatch.setattr(skrip, "analisis", analisis_lalu_berubah)
    hasil = await skrip.terapkan({"roll_ids": ["r_bersih0", "r_bersih1", "r_bersih2"]}, True)
    assert hasil["dihapus"] == 1 and hasil["berubah_saat_hapus"] == ["r_bersih1", "r_bersih2"]
    sisa = await _rolls(db)
    assert "r_bersih0" not in sisa and {"r_bersih1", "r_bersih2"} <= sisa
    # mutasi roll yang dilewati tetap ada; mutasi roll yang terhapus hilang
    assert await db.inventory_movements.count_documents({"roll_id": {"$in": ["r_bersih1", "r_bersih2"]}}) == 2
    assert await db.inventory_movements.count_documents({"roll_id": "r_bersih0"}) == 0
    assert await db[skrip.JURNAL].count_documents({}) == 0


async def test_terapkan_pulih_setelah_proses_mati(aplikasi, db, monkeypatch):
    from services import roll_service
    await _isi(db)
    await db.inventory_balances.insert_one({"product_id": PROD, "warehouse_id": WH, "owner_entity_id": PT,
                                            "available_qty": 999.0})   # saldo basi
    daftar = {"roll_ids": ["r_bersih0", "r_bersih1", "r_bersih2"]}
    asli = roll_service.rebuild_balance

    async def mati(*a, **k):
        raise RuntimeError("uji: proses mati sebelum saldo dihitung ulang")
    monkeypatch.setattr(roll_service, "rebuild_balance", mati)
    with pytest.raises(RuntimeError):
        await skrip.terapkan(daftar, True)
    # keadaan setengah jalan: roll sudah hilang, lot kosong & mutasi masih ada, saldo basi, catatan jurnal tersisa
    assert not ({"r_bersih0", "r_bersih1", "r_bersih2"} & await _rolls(db))
    assert await db.inventory_lots.count_documents({"id": "lot_a"}) == 1
    assert await db[skrip.JURNAL].count_documents({}) == 1
    monkeypatch.setattr(roll_service, "rebuild_balance", asli)
    h = await skrip.terapkan(daftar, True)               # ulangi daftar yang sama
    assert h["sudah_tidak_ada"] == 3 and h["dihapus"] == 0 and h["dipulihkan_dari_jalan_sebelumnya"] == 1
    assert await db.inventory_lots.count_documents({"id": "lot_a"}) == 0
    assert await db.inventory_movements.count_documents({"roll_id": {"$regex": "^r_bersih"}}) == 0
    assert await db.rfid_tags.count_documents({}) == 0
    assert await db[skrip.JURNAL].count_documents({}) == 0
    bal = await db.inventory_balances.find_one({"product_id": PROD, "warehouse_id": WH, "owner_entity_id": PT})
    sisa_avail = sum([r["length_remaining"] async for r in db.inventory_rolls.find({"status": "available"})])
    assert bal["available_qty"] == pytest.approx(sisa_avail)
    assert await db.audit_logs.count_documents({"action": "bersihkan_stok_latihan"}) == 1
    h3 = await skrip.terapkan(daftar, True)               # ketiga kali: tidak ada yang berubah
    assert (h3["dihapus"], h3["dipulihkan_dari_jalan_sebelumnya"]) == (0, 0)


async def test_panjang_berubah_saat_hapus_dilewati(aplikasi, db, monkeypatch):
    await _isi(db)
    asli = skrip.analisis

    async def analisis_lalu_dipotong():
        a = await asli()
        await db.inventory_rolls.update_one({"id": "r_bersih1"}, {"$set": {"length_remaining": 60.0}})   # dipotong
        return a
    monkeypatch.setattr(skrip, "analisis", analisis_lalu_dipotong)
    hasil = await skrip.terapkan({"roll_ids": ["r_bersih0", "r_bersih1", "r_bersih2"]}, True)
    assert hasil["dihapus"] == 2 and hasil["berubah_saat_hapus"] == ["r_bersih1"]
    assert await _rolls(db) >= {"r_bersih1"} and "r_bersih0" not in await _rolls(db)
    assert await db.inventory_movements.count_documents({"roll_id": "r_bersih1"}) == 1


async def test_saldo_rusak_tidak_membuat_cek_gagal(aplikasi, db):
    await _isi(db)
    await db.inventory_balances.insert_one({"product_id": PROD, "warehouse_id": WH, "owner_entity_id": PT,
                                            "available_qty": "bukan angka"})
    laporan = await skrip.cek()
    assert laporan["per_produk"][0]["saldo_sekarang"]["available_qty"] == 0.0
