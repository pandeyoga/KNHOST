"""PP-03 — di luar pesanan: pindah gudang per roll yang dimuat, bahan makloon menurut daftar kirim (A23), kewajiban cek muat per gudang,
antar PT dengan roll utuh, tutup sisa, dan cetakannya."""
from __future__ import annotations

import importlib

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_grg import dunia_grg, produk_baru, roll as roll_grg, spk  # noqa: F401
from tests_mem.pembantu_kirim import KSC, abc, ambil_semua, barang, hari, pesan, so_kini, tugas

_g7t2 = importlib.import_module("tests_mem.test_GB_G7-T2_gudang")
mesin = _g7t2.mesin
pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


def _kode(r) -> str:
    x = r.json().get("detail")
    return x.get("code", "") if isinstance(x, dict) else ""


# ── pindah gudang ────────────────────────────────────────────────────────────────────────────────────────────────────
async def _pindah(klien, db, d, nama, rol=(50, 50, 50)):
    """Pindah gudang yang sudah disetujui, isinya semua roll barang baru. → (barang, dokumen, id roll)."""
    a = await barang(db, d, nama, rol=rol)
    wid2 = pk.uid("wh")
    await db.warehouses.insert_one({"id": wid2, "name": "Gudang Tujuan", "entity_id": KSC, "city": "Bandung", "is_active": True, "created_at": pk.now_iso()})
    ids = [x["id"] async for x in db.inventory_rolls.find({"product_id": a}).sort("roll_no", 1)]
    r = await klien.post("/api/transfers", headers=d["adm"], json={"source_warehouse_id": d["wid"], "dest_warehouse_id": wid2, "owner_entity_id": KSC,
                                                                  "items": [{"product_id": a, "qty": sum(rol), "unit": "meter", "roll_ids": ids}]})
    assert r.status_code == 200, r.text
    t = r.json()
    r = await klien.post(f"/api/transfers/{t['id']}/approve", headers=d["adm"], json={"approved_by": "Kepala", "notes": ""})
    assert r.status_code == 200, r.text
    for st in ("picking", "staging"):
        r = await _maju(klien, d, t, st)
        assert r.status_code == 200, r.text
    return a, await db.warehouse_transfers.find_one({"id": t["id"]}, {"_id": 0}), ids


async def _maju(klien, d, t, status="dispatched", **kw):
    return await klien.post(f"/api/transfers/{t['id']}/status", headers=d["h_log"], json={"status": status, **kw})


async def _muat(klien, d, t, status=200, **kw):
    r = await klien.post(f"/api/transfers/{t['id']}/muat", headers=d["h_log"], json=kw)
    assert r.status_code == status, r.text
    return r.json()


async def _status(db, ids):
    per = {x["id"]: x["status"] async for x in db.inventory_rolls.find({"id": {"$in": ids}})}
    return [per[i] for i in ids]


async def test_pindah_gudang_hanya_roll_yang_dimuat_yang_berangkat(klien, db, d):
    """PG-918 — petugas memindai dua dari tiga roll. Dulu ketiganya tercatat di perjalanan."""
    a, t, (r1, r2, r3) = await _pindah(klien, db, d, "Drill Pindah")
    no = {x["id"]: x["roll_no"] async for x in db.inventory_rolls.find({"id": {"$in": [r1, r2, r3]}})}
    x = await _muat(klien, d, t, tambah=[no[r1], r2, "R-ASING"], cara="pindai")
    assert x["ditambah"] == [no[r1], no[r2]] and "Turunkan dari truk" in x["ditolak"][0]["sebab"]
    r = await _maju(klien, d, t)
    assert r.status_code == 409 and _kode(r) == "KURANG_MUAT" and no[r3] in r.json()["detail"]["message"], r.text
    assert await _status(db, [r1, r2, r3]) == ["reserved"] * 3, "belum disetujui kurang: tidak ada yang bergerak"
    r = await _maju(klien, d, t, setuju_kurang=True, roll_ids=[r1, r3])
    assert r.status_code == 409 and _kode(r) == "DAFTAR_BERUBAH", "yang ditekan harus sama dengan yang tercatat dimuat"
    r = await _maju(klien, d, t, setuju_kurang=True, roll_ids=[r1, r2])
    assert r.status_code == 200, r.text
    assert await _status(db, [r1, r2, r3]) == ["in_transit_transfer", "in_transit_transfer", "available"]
    sisa = await db.inventory_rolls.find_one({"id": r3})
    assert sisa["warehouse_id"] == d["wid"] and not sisa.get("reserved_ref") and not sisa.get("transfer_ref")
    b = await db.inventory_balances.find_one({"product_id": a, "warehouse_id": d["wid"]})
    assert (b["available_qty"], b.get("reserved_qty") or 0) == (50, 0), b
    kini = await db.warehouse_transfers.find_one({"id": t["id"]}, {"_id": 0})
    assert ([x["roll_id"] for x in kini["items"][0]["rolls"]], kini["items"][0]["qty"], [x["roll_id"] for x in kini["tertinggal"]]) == ([r1, r2], 100, [r3])
    teks = str((await klien.get(f"/api/pdf/render/transfer/{t['id']}", headers=d["adm"], params={"format": "html"})).text)
    assert no[r1] in teks and no[r3] not in teks, "surat jalan pindah gudang memuat roll yang berangkat saja"
    x = await _muat(klien, d, t, status=409, tambah=[r3])
    assert x["detail"]["code"] == "SUDAH_BERANGKAT"


async def test_pindah_gudang_tanpa_catatan_mengikuti_layar(klien, db, d):
    """Belum ada yang memindai: roll di layar penekannya yang berangkat, dan yang dibuka centangnya tinggal."""
    a, t, ids = await _pindah(klien, db, d, "Drill Pindah Layar")
    r = await _maju(klien, d, t, roll_ids=ids[:1])
    assert r.status_code == 409 and _kode(r) == "KURANG_MUAT"
    r = await _maju(klien, d, t, roll_ids=ids)
    assert r.status_code == 200, r.text
    assert await _status(db, ids) == ["in_transit_transfer"] * 3
    a, t, ids = await _pindah(klien, db, d, "Drill Pindah Kosong")
    assert _kode(await _maju(klien, d, t, roll_ids=[], setuju_kurang=True)) == "TIDAK_ADA_MUATAN"
    x = await _muat(klien, d, t, lepas=[ids[0]])      # menurunkan satu roll dari "semuanya naik"
    assert x["roll_ids"] == ids[1:]


async def test_pindah_gudang_server_mati_sisanya_tetap_di_rak(klien, db, kepala_admin, mesin):  # noqa: F811
    """Server mati di setiap titik tulis: yang dimuat berangkat, yang tinggal tersedia lagi di rak asal, tidak ada yang di tengah."""
    async def siapkan():
        c = await _g7t2._benih(db, n=3, trf={"status": "staging"}, roll=_g7t2._pegang("wh_transfer"))
        await db.warehouse_transfers.update_one({"id": c["id"]}, {"$set": {"muat": {"rolls": [{"roll_id": x, "cara": "pindai"} for x in c["rolls"][:2]]}}})
        return c
    await _g7t2._jalankan(db, klien, kepala_admin, mesin, siapkan, lambda c: (f"/api/transfers/{c['id']}/status", {"status": "dispatched", "setuju_kurang": True}),
                          "warehouse_transfers")


async def test_gudang_wajib_cek_muat_juga_untuk_pindah_gudang(klien, db, d):
    """PG-987 — "Wajib cek muat" berlaku untuk pesanan, bahan makloon, dan pindah gudang."""
    a, t, ids = await _pindah(klien, db, d, "Drill Wajib Cek")
    await db.warehouses.update_one({"id": d["wid"]}, {"$set": {"loading_check_policy": "required"}})
    try:
        r = await _maju(klien, d, t, roll_ids=ids)
        assert r.status_code == 409 and _kode(r) == "WAJIB_CEK_MUAT", r.text
        await _muat(klien, d, t, tambah=ids, cara="pindai")
        r = await _maju(klien, d, t, roll_ids=ids)
        assert r.status_code == 200, r.text
    finally:
        await db.warehouses.update_one({"id": d["wid"]}, {"$unset": {"loading_check_policy": ""}})


async def test_pindah_gudang_untuk_pesanan_yang_tertinggal_tetap_miliknya(klien, db, d):
    from services.roll_service import tinggalkan_transfer
    a = await barang(db, d, "Drill Pindah Pesanan", rol=(50, 50))
    so = await pesan(klien, db, d, [(a, 100)])
    ids = [x["id"] async for x in db.inventory_rolls.find({"product_id": a})]
    await db.inventory_rolls.update_many({"id": {"$in": ids}}, {"$set": {"transfer_ref": {"type": "wh_transfer", "id": "trf_x", "so_id": so["id"]}}})
    assert await tinggalkan_transfer("trf_x", ids[:1]) == 1
    x = await db.inventory_rolls.find_one({"id": ids[0]})
    assert (x["status"], x["reserved_ref"]["id"], x["transfer_ref"]) == ("committed", so["id"], None)


# ── makloon ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_bahan_makloon_tidak_bisa_lewat_jalan_lain_saat_ada_daftar_kirim(klien, db, kepala_admin, dunia_grg):  # noqa: F811
    """PG-410 (A23) — daftar kirim berisi roll A dan B; tombol langsung dengan roll C ditolak."""
    e = await produk_baru(db, dunia_grg)
    a, b, c = [await roll_grg(db, e, 300) for _ in range(3)]
    o = await spk(klien, kepala_admin, e, 600)
    url = f"/api/makloon-orders/{o['id']}/steps/1/issue-plan"
    r = await klien.post(url, headers=kepala_admin, json={"warehouse_id": e["wh"], "roll_ids": [a["id"], b["id"]]})
    assert r.status_code == 200, r.text
    langsung = {"step_seq": 1, "from_warehouse_id": e["wh"], "roll_ids": [a["id"], c["id"]]}
    r = await klien.post(f"/api/makloon-orders/{o['id']}/issue", headers=kepala_admin, json=langsung)
    assert r.status_code == 409 and _kode(r) == "ADA_DAFTAR_KIRIM" and "2 roll" in r.json()["detail"]["message"], r.text
    assert await _status(db, [a["id"], b["id"], c["id"]]) == ["available"] * 3 or "reserved" in await _status(db, [a["id"]])
    r = await klien.post(url + "/issue", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    st = await _status(db, [a["id"], b["id"], c["id"]])
    assert st[0] == st[1] and st[0] not in ("available", "reserved") and st[2] in ("available", "reserved")


async def test_bahan_makloon_langsung_masih_boleh_tanpa_daftar_kecuali_gudang_wajib_cek(klien, db, kepala_admin, dunia_grg, akun, sesi):  # noqa: F811
    e = await produk_baru(db, dunia_grg)
    a = await roll_grg(db, e, 300)
    o = await spk(klien, kepala_admin, e, 300)
    langsung = {"step_seq": 1, "from_warehouse_id": e["wh"], "roll_ids": [a["id"]]}
    await db.warehouses.update_one({"id": e["wh"]}, {"$set": {"loading_check_policy": "required"}})
    try:
        r = await klien.post(f"/api/makloon-orders/{o['id']}/issue", headers=kepala_admin, json=langsung)
        assert r.status_code == 409 and _kode(r) == "WAJIB_CEK_MUAT", r.text
        url = f"/api/makloon-orders/{o['id']}/steps/1/issue-plan"
        assert (await klien.post(url, headers=kepala_admin, json={"warehouse_id": e["wh"], "roll_ids": [a["id"]]})).status_code == 200
        r = await klien.post(url + "/issue", headers=kepala_admin, json={})
        assert r.status_code == 409 and _kode(r) == "WAJIB_CEK_MUAT", "daftar yang belum dicek belum boleh jalan"
        # bahan tanpa tag tidak bisa dibaca alat: izin beralasan, sama dengan pesanan, dan hanya untuk daftar ini
        p = (await klien.get(url, headers=kepala_admin)).json()["plan"]
        assert p["wajib_cek"] and p["izin_muat"] is None
        petugas = await sesi(await akun("warehouse", entitas=(p["entity_id"],)))
        assert (await klien.post(url + "/check/override", headers=petugas, json={"alasan": "rollnya belum bertag"})).status_code == 403
        assert (await klien.post(url + "/check/override", headers=kepala_admin, json={"alasan": "a"})).status_code in (400, 409, 422)
        r = await klien.post(url + "/check/override", headers=kepala_admin, json={"alasan": "rollnya belum bertag", "rev": p["rev"]})
        assert r.status_code == 200 and not r.json()["plan"]["wajib_cek"] and r.json()["plan"]["izin_muat"]["alasan"] == "rollnya belum bertag", r.text
        b = await roll_grg(db, e, 5)
        p = (await klien.post(url, headers=kepala_admin, json={"warehouse_id": e["wh"], "roll_ids": [a["id"], b["id"]], "rev": p["rev"]})).json()["plan"]
        assert p["wajib_cek"], "daftar yang diubah perlu izin baru"
        r = await klien.post(url + "/issue", headers=kepala_admin, json={"alasan_selisih": "lebih satu roll pendek"})
        assert r.status_code == 409 and _kode(r) == "WAJIB_CEK_MUAT", r.text
        assert (await klien.post(url + "/check/override", headers=kepala_admin, json={"alasan": "rollnya belum bertag"})).status_code == 200
        r = await klien.post(url + "/issue", headers=kepala_admin, json={"alasan_selisih": "lebih satu roll pendek"})
        assert r.status_code == 200 and await _status(db, [a["id"], b["id"]]) != ["available"] * 2, r.text
        o, a = await spk(klien, kepala_admin, e, 300), await roll_grg(db, e, 300)
        langsung["roll_ids"] = [a["id"]]
    finally:
        await db.warehouses.update_one({"id": e["wh"]}, {"$unset": {"loading_check_policy": ""}})
    r = await klien.post(f"/api/makloon-orders/{o['id']}/issue", headers=kepala_admin, json=langsung)
    assert r.status_code == 200, r.text


# ── antar PT, tutup sisa ─────────────────────────────────────────────────────────────────────────────────────────────
def test_roll_utuh_terdekat():
    """PG-1167 — sistem memilih roll utuh; tidak ada gulungan yang dibelah di catatan."""
    from services.roll_service import roll_utuh_terdekat
    def pilih(jumlah, *p):
        return [r["length_remaining"] for r in roll_utuh_terdekat([{"length_remaining": x} for x in p], jumlah)]
    assert pilih(100, 50, 50, 50) == [50, 50]
    assert pilih(100, 60, 60, 60) == [60, 60], "lebih 20 lebih dekat daripada kurang 40"
    assert pilih(100, 70, 90) == [70], "kurang 30 lebih dekat daripada lebih 60"
    assert pilih(40, 50, 60) == []
    assert pilih(100, 80, 20.005) == [80, 20.005]


async def test_antar_pt_menurut_jumlah_tidak_membelah_roll(klien, db, d):
    from services.roll_service import release_transfer_rolls, reserve_rolls_for_transfer
    a = await barang(db, d, "Antar PT Utuh", rol=(60, 60, 60))
    hasil = await reserve_rolls_for_transfer(a, KSC, 100, "trn_utuh", utuh=True)
    assert [x["length_remaining"] for x in hasil] == [60, 60]
    assert await db.inventory_rolls.count_documents({"product_id": a}) == 3, "tidak ada roll baru di catatan"
    await release_transfer_rolls("trn_utuh")
    with pytest.raises(Exception) as e:
        await reserve_rolls_for_transfer(a, KSC, 40, "trn_utuh2", utuh=True)
    assert e.value.status_code == 409 and "tidak dibelah" in e.value.detail


async def test_tugas_pindah_antar_pt_sama_dengan_jumlah_rollnya(klien, db, d, monkeypatch):
    """Diminta 100, roll utuhnya 60 + 60: tugas gudangnya, nilainya, dan cetakannya 120, bukan 100."""
    from services import interco_service as ic
    from services.pdf_resolvers import resolve_transfer
    a = await barang(db, d, "Antar PT Jumlah", rol=(60, 60, 60))
    pair, iid = pk.uid("pair"), pk.uid("ict")
    dasar = {"pair_id": pair, "status": "confirmed", "seller_entity_id": KSC, "buyer_entity_id": pk.KANDA, "tax_rate": 0, "tax_apply": False, "subtotal": 2000000.0, "tax_amount": 0, "grand_total": 2000000.0,
             "items": [{"product_id": a, "product_name": "Antar PT Jumlah", "quantity": 100, "unit": "meter", "unit_price": 20000, "line_subtotal": 2000000.0}]}
    await db.interco_transactions.insert_many([{**dasar, "id": iid, "role": "seller", "number": pk.uid("IC")}, {**dasar, "id": pk.uid("ict"), "role": "buyer", "number": pk.uid("IC")}])
    t = await ic.create_warehouse_task(iid, "uji")
    i, = t["items"]
    assert (i["qty"], i["qty_diminta"], i["qty_rolls"], sum(x["length"] for x in i["rolls"]), t["transfer_price"]) == (120, 100, 2, 120, 2400000)
    assert await db.inventory_rolls.count_documents({"product_id": a}) == 3
    cetak = str(await resolve_transfer(t, db))
    assert "120" in cetak and "'100 meter'" not in cetak


def test_tutup_sisa_menurunkan_jumlah_roll():
    """PG-744 — pesanan 4 roll, dua berangkat, sisanya ditutup: jumlah rollnya ikut turun."""
    from services.so_close_remaining_service import _baris_baru, _roll_terkirim
    t = [{"product_id": "p", "status": "dispatched", "scan_log": [{"scan_type": "pick", "rolls": ["a"]}, {"scan_type": "dispatch", "rolls": ["a", "b"]}]},
         {"product_id": "p", "status": "cancelled", "scan_log": [{"scan_type": "dispatch", "rolls": ["z"]}]}]
    baris, _ = _baris_baru([{"product_id": "p", "quantity": 200, "base_quantity": 200, "qty_rolls": 4}], {"p": 100}, _roll_terkirim(t))
    assert (baris[0]["quantity"], baris[0]["qty_rolls"], baris[0]["qty_rolls_ordered_original"]) == (100, 2, 4)
    lama, _ = _baris_baru([{"product_id": "p", "quantity": 200, "base_quantity": 200, "qty_rolls": None}], {"p": 100}, _roll_terkirim(t))
    assert lama[0]["qty_rolls"] is None, "dokumen yang tidak menyebut roll tetap tidak menyebutnya"


# ── cetakan ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_surat_pengambilan_sama_dengan_layar(klien, db, d):
    """PG-984, PG-1428 — sudah diambil, belum diambil, sudah berangkat, ditolak mutu."""
    from services.pdf_resolvers import resolve_picking_list
    a = await barang(db, d, "Cetak Ambil", rol=(50, 50, 50, 50))
    so = await pesan(klien, db, d, [(a, 200)])
    t, = await tugas(db, so["id"])
    ids = [e["roll_id"] for e in next(x for x in so["allocations"] if x["id"] == t["allocation_id"])["rolls"]]
    no = {x["id"]: x["roll_no"] async for x in db.inventory_rolls.find({"id": {"$in": ids}})}
    for i in ids[:2]:
        assert (await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": i})).status_code == 200
    await db.inventory_rolls.update_one({"id": ids[3]}, {"$set": {"qc_status": "rejected"}})
    per = {x["roll"]: x for x in (await resolve_picking_list(await so_kini(db, so["id"]), db))["items"]}
    assert len(per) == 4 and set(per) == set(no.values()), "tiap roll sekali, yang belum diambil juga"
    assert [per[no[i]]["ket"] for i in ids[:3]] == ["Sudah diambil", "Sudah diambil", "Belum diambil"]
    r, = await pk.kiriman(klien, d, so["id"])
    p = await pk.susun_truk(klien, d, so["id"], r, baris=[{"line_id": a, "qty": 100}])
    x = await pk.kirim_muatan(klien, d, so["id"], pj=p["id"])
    assert x.status_code == 200, x.text
    teks = await resolve_picking_list(await so_kini(db, so["id"]), db)
    assert {y["roll"] for y in teks["items"]} == {no[i] for i in ids[2:]}, "roll yang sudah berangkat tidak ikut dicetak"


async def test_surat_pengambilan_nomor_roll_tidak_patah(klien, db, d):
    """Tinjauan PP-03: di daftar 1.000 roll nomornya patah dua baris dan barisnya terbelah dua halaman."""
    from services import pdf_engine
    from services.pdf_resolvers import resolve_picking_list
    a = await barang(db, d, "Cetak Nomor Utuh", rol=(50, 50))
    so = await pesan(klien, db, d, [(a, 100)])
    kolom = lambda x: next(c["align"] for c in x["columns"] if c["key"] == "roll")      # noqa: E731
    assert kolom(await resolve_picking_list(await so_kini(db, so["id"]), db)) == "ctr utuh"
    assert "td.utuh { white-space:nowrap" in pdf_engine.MASTER_TEMPLATE and "table.items tr { break-inside:avoid" in pdf_engine.MASTER_TEMPLATE
    await db.inventory_rolls.update_one({"product_id": a}, {"$set": {"roll_no": "R-" + "9" * 40}})
    assert kolom(await resolve_picking_list(await so_kini(db, so["id"]), db)) == "ctr", "nomor yang luar biasa panjang tidak menimpa kolom sebelahnya"


async def test_konfirmasi_dan_rekap_menyebut_setiap_alamat(klien, db, d):
    """PG-1386 — pesanan ke dua alamat dan satu diambil: dulu cuma alamat pertama yang tercetak."""
    from services.pdf_resolvers import resolve_delivery_note, resolve_sales_order
    a, b, c = [await barang(db, d, f"Cetak Alamat {x}", rol=(50,)) for x in "ABC"]
    so = await pesan(klien, db, d, [(a, 50), (b, 50), (c, 50)], rencana=abc(d, a, b, c))
    for cetak in (resolve_sales_order, resolve_delivery_note):
        isi = await cetak(so, db)
        tabel = isi["extra_tables"][0]
        assert tabel["title"] == "Tujuan kiriman" and len(tabel["items"]) == 3
        assert ["Cetak Alamat A" in tabel["items"][0]["barang"], "Cimahi" in tabel["items"][1]["tujuan"], tabel["items"][2]["tujuan"]] == [True, True, "Diambil sendiri"], tabel
    meta = {m["label"]: m["value"] for m in (await resolve_sales_order(so, db))["meta"]}
    assert meta["Kota Kirim"].startswith("3 kiriman: ") and "Cimahi" in meta["Kota Kirim"]
    satu = await pesan(klien, db, d, [(await barang(db, d, "Cetak Satu", rol=(50,)), 50)])
    assert "extra_tables" not in await resolve_sales_order(satu, db), "satu alamat: cetakannya tidak berubah"


async def test_rekap_dan_surat_jalan_memuat_roll_truknya(klien, db, d):
    from services import pdf_resolvers as pr
    a = await barang(db, d, "Cetak Truk", rol=(41, 42, 43, 44))
    so = await pesan(klien, db, d, [(a, 170)])
    r, = await pk.kiriman(klien, d, so["id"])
    await ambil_semua(klien, db, d, so["id"])
    ids = [x["id"] async for x in db.inventory_rolls.find({"product_id": a}).sort("length_remaining", 1)]
    no = {x["id"]: x["roll_no"] async for x in db.inventory_rolls.find({"product_id": a})}
    for pilih, tgl in ((ids[:2], hari(0)), (ids[2:], hari(1))):
        r = (await pk.kiriman(klien, d, so["id"]))[0]
        p = await pk.susun_truk(klien, d, so["id"], r, tanggal=tgl, baris=[{"line_id": a, "qty": 83 if pilih == ids[:2] else 87}])
        await pk.pilih_roll(klien, d, so["id"], p["id"], tambah=pilih)
        x = await pk.kirim_muatan(klien, d, so["id"], pj=p["id"])
        assert x.status_code == 200, x.text
        s = (await pk.sj(db, so["id"]))[-1]
        cetak = await pr.resolve_shipment(s, db)
        assert {y["roll"] for y in cetak["appendix"][0]["items"]} == {no[i] for i in pilih}, "daftar kemasan = isi truk"
