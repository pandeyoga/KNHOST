"""BSK Task 3 (spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.1, §6.3, §7.5, §12, §14) — karung BS kiloan:
jenis, terima karung (SPK makloon / stok lama), Stok BS, label "Karung".

Hitungan tangan:
  U1  karung 25,5 + 30 + 12,25 kg = 67,75 kg; nilai 0 → tidak ada jurnal baru.
  U2  kirim ulang `kunci` yang sama → tetap 3 karung dan nomor tidak bergeser; kunci baru → nomor berikutnya.
  U5  fixture gudang sendiri: 2 karung + 1 roll BS (10 yd × Rp 20.000 = Rp 200.000) + 1 roll A → `bentuk=karung` 2;
      tanpa saringan 3 (roll A bukan BS); umur: masuk 10 Des, hari ini 15 Des → 5 hari.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu_bsk import HARI, gudang, produk, roll, uid
from test_MK0_makloon_cepat import KSC

pytestmark = pytest.mark.anyio


async def _spk(db, ent: str = KSC, status: str = "in_process") -> str:
    mko = uid("mko")
    await db.makloon_orders.insert_one({"id": mko, "mko_number": f"{ent}/MKO-BSK3-{mko[-6:]}", "entity_id": ent,
                                        "status": status, "steps": [], "timeline": [], "created_at": now_iso()})
    return mko


def _isi(mko: str, wh: str, pid: str, kunci: str, berat=(25.5, 30, 12.25), **lain) -> dict:
    return {"sumber": "makloon", "mko_id": mko, "warehouse_id": wh, "kunci": kunci,
            "karung": [{"berat_kg": b, "product_id": pid} for b in berat], **lain}


async def _jenis(db, nama: str = "BS Campur Uji") -> str:
    return await produk(db, nama, base_unit="kg", grade="BS", bs_kiloan=True)


async def _jurnal(db) -> int:
    return await db.journal_entries.count_documents({})


async def test_BSK3_U1_terima_dari_spk(klien, kepala_admin, db):
    mko, wh, pid = await _spk(db), await gudang(db, KSC), await _jenis(db)
    sebelum = await _jurnal(db)
    r = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(mko, wh, pid, uid("k")))
    assert r.status_code == 201, r.text
    assert r.json()["jumlah"] == 3 and r.json()["total_kg"] == 67.75
    rolls = await db.inventory_rolls.find({"bs_asal.ref_id": mko}, {"_id": 0}).to_list(10)
    assert len(rolls) == 3
    for x in rolls:
        assert x["bentuk"] == "karung" and x["roll_no"].startswith("KRG-") and x["unit"] == "kg"
        assert x["grade"] == "BS" and x["base_unit_cost"] == 0 and not x["unit_cost"]
        assert x["bs_asal"]["sumber"] == "makloon" and x["bs_asal"]["ref_id"] == mko
        assert x["status"] == "available" and x["bs_nilai"]["alasan"] == "karung"
        assert x["weight_kg"] == x["length_remaining"] and x["owner_entity_id"] == KSC
    assert await _jurnal(db) == sebelum                          # nilai 0 → tidak ada jurnal baru
    g = await klien.get("/api/bs/karung", headers=kepala_admin, params={"mko_id": mko})
    assert g.status_code == 200 and len(g.json()) == 3
    assert round(sum(x["berat_kg"] for x in g.json()), 2) == 67.75


async def test_BSK3_U2_kirim_ulang(klien, kepala_admin, db):
    mko, wh, pid = await _spk(db), await gudang(db, KSC), await _jenis(db)
    kunci = uid("k")
    r1 = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(mko, wh, pid, kunci))
    r2 = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(mko, wh, pid, kunci))
    assert r1.status_code == r2.status_code == 201
    assert [k["nomor"] for k in r1.json()["karung"]] == [k["nomor"] for k in r2.json()["karung"]]
    assert await db.inventory_rolls.count_documents({"bs_asal.ref_id": mko}) == 3
    akhir = int(r1.json()["karung"][-1]["nomor"].split("-")[1])
    r3 = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(mko, wh, pid, uid("k"), berat=(5,)))
    assert r3.json()["karung"][0]["nomor"] == f"KRG-{akhir + 1:05d}"       # nomor tidak bolong


async def test_BSK3_U3_spk_batal_dan_pt_lain(klien, kepala_admin, db):
    wh, pid = await gudang(db, KSC), await _jenis(db)
    batal = await _spk(db, status="cancelled")
    r = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(batal, wh, pid, uid("k")))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SPK_BATAL"
    assert "sudah dibatalkan" in r.json()["detail"]["message"]
    lain = await _spk(db, ent="ent_tidak_dikenal_bsk3")
    r = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(lain, wh, pid, uid("k")))
    assert r.status_code == 404
    assert await db.inventory_rolls.count_documents({"bs_asal.ref_id": {"$in": [batal, lain]}}) == 0


async def test_BSK3_U4_validasi(klien, kepala_admin, db):
    mko, wh, pid = await _spk(db), await gudang(db, KSC), await _jenis(db)
    r = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(mko, wh, pid, uid("k"), berat=(5, 0)))
    assert r.status_code == 400 and r.json()["detail"]["code"] == "BERAT_WAJIB"
    biasa = await produk(db, "Kain Biasa BSK3")
    r = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(mko, wh, biasa, uid("k"), berat=(5,)))
    assert r.status_code == 400 and r.json()["detail"]["code"] == "JENIS_BS_TIDAK_DIKENAL"
    assert await db.inventory_rolls.count_documents({"bs_asal.ref_id": mko}) == 0     # tidak ada tulisan sebagian
    r = await klien.post("/api/bs/karung", headers=kepala_admin, json={
        "sumber": "stok_awal", "warehouse_id": wh, "kunci": uid("k"),
        "karung": [{"berat_kg": 18, "product_id": pid}]})
    assert r.status_code == 201, r.text
    x = await db.inventory_rolls.find_one({"roll_no": r.json()["karung"][0]["nomor"]})
    assert x["bs_asal"]["sumber"] == "stok_awal" and x["bs_asal"]["ref_id"] == ""


async def test_BSK3_U5_stok_bs(klien, kepala_admin, db, akun, sesi, peran_tanpa_acuan):
    from services import bs_stok
    wh = uid("wh")
    await db.warehouses.insert_one({"id": wh, "name": "Gudang U5", "entity_id": KSC, "is_active": True,
                                    "created_at": now_iso()})
    pid = await _jenis(db, "BS Kiloan U5")
    masuk = {"created_at": "2026-12-10T03:00:00+00:00", "acquired": {"via": "bs_karung", "date": "2026-12-10T03:00:00+00:00"}}
    for _ in range(2):
        await roll(db, KSC, grade="BS", length=20, unit_cost=None, unit="kg", product_id=pid, bentuk="karung",
                   base_unit_cost=0, bs_nilai={"alasan": "karung"}, warehouse_id=wh, weight_kg=20, **masuk)
    bs = await roll(db, KSC, grade="BS", length=10, unit_cost=20_000.0, warehouse_id=wh, **masuk)
    await roll(db, KSC, grade="A", length=10, warehouse_id=wh)
    r = await klien.get("/api/bs/stok", headers=kepala_admin, params={"bentuk": "karung", "warehouse_id": wh})
    assert r.status_code == 200 and r.json()["total"] == 2
    assert all(x["bentuk"] == "karung" and x["keadaan"] == "tersedia" and not x["bernilai"] for x in r.json()["items"])
    r = await klien.get("/api/bs/stok", headers=kepala_admin, params={"warehouse_id": wh})
    assert r.json()["total"] == 3                                                  # roll A tidak ikut
    r = await klien.get("/api/bs/stok", headers=kepala_admin, params={"warehouse_id": wh, "keadaan": "bernilai"})
    assert [x["id"] for x in r.json()["items"]] == [bs["id"]]
    assert r.json()["items"][0]["nilai"] == 200_000.0                              # 10 × 20.000
    peran = await peran_tanpa_acuan({"bs": ["view"]}, label="Lihat BS U5")
    h2 = await sesi(await akun(peran))
    r2 = await klien.get("/api/bs/stok", headers=h2, params={"warehouse_id": wh})
    assert r2.status_code == 200 and r2.json()["total"] == 3
    assert all(x["nilai"] is None for x in r2.json()["items"])                     # tanpa costing.view
    hal = await bs_stok.daftar([KSC], warehouse_id=wh, hari_ini=HARI, lihat_nilai=True, page_size=500)
    assert hal["page_size"] == 200 and {x["umur_hari"] for x in hal["items"]} == {5}   # 10 Des → 15 Des


async def test_BSK3_U6_label(klien, kepala_admin, db):
    from services import rfid_label_template as tpl
    from services.rfid_print_service import create_qr_label_job
    mko, wh, pid = await _spk(db), await gudang(db, KSC), await _jenis(db)
    r = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(mko, wh, pid, uid("k"), berat=(8,)))
    k = r.json()["karung"][0]
    job = await create_qr_label_job([k["id"]], [KSC], "Uji BSK3")
    label = job["items"][0]["label"]
    assert label["kata"] == "Karung"
    teks = [e["text"] for e in tpl.layout(label, tpl.normalize_profile(None))["elements"] if e["type"] == "text"]
    assert f"Karung {k['nomor']}" in teks
    biasa = await roll(db, KSC)
    assert (await create_qr_label_job([biasa["id"]], [KSC], "Uji BSK3"))["items"][0]["label"]["kata"] == "Roll"
    g = await klien.get("/api/rfid/lookup", headers=kepala_admin, params={"code": k["nomor"]})
    assert g.status_code == 200 and k["id"] in g.text


async def test_BSK3_U7_izin(klien, kepala_admin, db, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong, peran_sopir):
    from dependencies import denied_message
    mko, wh, pid = await _spk(db), await gudang(db, KSC), await _jenis(db)
    isi = _isi(mko, wh, pid, uid("k"))
    peran = await peran_tanpa_acuan({"bs": ["view"]}, label="Lihat BS U7")
    h = await sesi(await akun(peran))
    assert (await klien.get("/api/bs/stok", headers=h)).status_code == 200
    r = await klien.post("/api/bs/karung", headers=h, json=isi)
    assert r.status_code == 403 and r.json()["detail"] == denied_message([("bs", "create")])
    assert (await klien.post("/api/bs/jenis", headers=h, json={"nama": "X"})).status_code == 403
    hm = await sesi(await akun(await peran_manajer_kosong()))
    assert (await klien.post("/api/bs/karung", headers=hm, json=isi)).status_code == 403
    assert (await klien.get("/api/bs/stok", headers=hm)).status_code == 403
    hs = await sesi(await akun(peran_sopir))
    assert (await klien.post("/api/bs/karung", headers=hs, json=isi)).status_code == 403
    assert await db.inventory_rolls.count_documents({"bs_asal.ref_id": mko}) == 0


async def test_BSK3_U8_jenis(klien, kepala_admin):
    r = await klien.post("/api/bs/jenis", headers=kepala_admin, json={"nama": "BS Kiloan Katun", "fabric_type": "woven"})
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["bs_kiloan"] is True and j["base_unit"] == "kg" and j["lifecycle"] == "produksi" and j["grade"] == "BS"
    r = await klien.post("/api/bs/jenis", headers=kepala_admin, json={"nama": "bs kiloan KATUN"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "JENIS_BS_ADA"
    assert "BS Kiloan Katun" in [x["name"] for x in (await klien.get("/api/bs/jenis", headers=kepala_admin)).json()]


async def test_BSK3_U9_jenis_bawaan(db):
    from services import bs_karung
    a = await bs_karung.pastikan_jenis_bawaan()
    b = await bs_karung.pastikan_jenis_bawaan()
    assert a["id"] == b["id"] and b["dibuat"] is False
    rows = await db.products.find({"sku": "BSK-CAMPUR"}, {"_id": 0}).to_list(5)
    assert len(rows) == 1 and rows[0]["bs_kiloan"] is True and rows[0]["name"] == "BS Kiloan Campur"
    assert rows[0]["stage"] == "remnant" and rows[0]["base_unit"] == "kg" and rows[0]["category"] == "BS Kiloan"


async def test_BSK3_U10_kunci_bentrok_berat_beda(klien, kepala_admin, db):
    mko, wh, pid = await _spk(db), await gudang(db, KSC), await _jenis(db)
    kunci = uid("k")
    r1 = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(mko, wh, pid, kunci, catatan="asli"))
    asli = await db.inventory_rolls.find({"bs_asal.ref_id": mko}, {"_id": 0}).sort("id", 1).to_list(10)
    r2 = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(mko, wh, pid, kunci, berat=(99, 30, 12.25)))
    assert r1.status_code == 201 and r2.status_code == 409 and r2.json()["detail"]["code"] == "KUNCI_BENTROK"
    r3 = await klien.post("/api/bs/karung", headers=kepala_admin, json=_isi(mko, wh, pid, kunci, berat=(25.5, 30)))
    assert r3.status_code == 409                                          # jumlah karung beda
    sesudah = await db.inventory_rolls.find({"bs_asal.ref_id": mko}, {"_id": 0}).sort("id", 1).to_list(10)
    assert sesudah == asli and sesudah[0]["catatan"] == "asli"             # tidak ada yang ditulis ulang


async def test_BSK3_U11_kunci_sama_pt_lain(klien, kepala_admin, sesi, akun, db):
    wh_a, pid = await gudang(db, KSC), await _jenis(db)
    wh_b = await gudang(db, "ent_kanda")
    kunci = uid("k")
    isi = {"sumber": "stok_awal", "kunci": kunci, "karung": [{"berat_kg": 7, "product_id": pid}]}
    ra = await klien.post("/api/bs/karung", headers=kepala_admin, json={**isi, "warehouse_id": wh_a})
    assert ra.status_code == 201, ra.text
    asli = await db.inventory_rolls.find_one({"id": f"krg_{kunci}_0"}, {"_id": 0})
    hb = await sesi(await akun("admin", entitas=("ent_kanda",)), entitas="ent_kanda")
    rb = await klien.post("/api/bs/karung", headers=hb, json={**isi, "warehouse_id": wh_b, "catatan": "PT B"})
    assert rb.status_code == 409 and rb.json()["detail"]["code"] == "KUNCI_BENTROK"
    assert await db.inventory_rolls.find_one({"id": f"krg_{kunci}_0"}, {"_id": 0}) == asli
    assert await db.inventory_rolls.count_documents({"owner_entity_id": "ent_kanda", "bentuk": "karung"}) == 0


async def test_BSK3_U12_sembuh_dari_henti_di_tengah(db):
    from services import bs_karung
    from services.roll_service import create_inbound_roll
    wh, pid, kunci = await gudang(db, KSC), await _jenis(db), uid("k")
    await create_inbound_roll(pid, wh, KSC, 9, unit="kg", grade="BS", grade_paksa=True, unit_cost=0.0,
                              acquired_via="bs_karung", ref_id=kunci, roll_id=f"krg_{kunci}_0",
                              roll_no=await bs_karung.nomor_karung())     # henti sebelum $set
    kw = dict(entity_id=KSC, sumber="stok_awal", karung=[{"berat_kg": 9, "product_id": pid}], warehouse_id=wh,
              actor={"name": "Uji"}, kunci=kunci)
    a = await bs_karung.terima_karung(**kw)
    assert a[0]["bentuk"] == "karung" and a[0]["weight_kg"] == 9 and a[0]["bs_nilai"]["alasan"] == "karung"
    pada = a[0]["bs_nilai"]["pada"]
    b = await bs_karung.terima_karung(**kw)
    assert b[0]["bs_nilai"]["pada"] == pada and a[0]["roll_no"] == b[0]["roll_no"]    # sembuh sekali saja
    with pytest.raises(Exception) as e:                                                 # PT lain pada roll setengah jadi
        await bs_karung.terima_karung(**{**kw, "entity_id": "ent_kanda", "kunci": kunci})
    assert e.value.detail["code"] == "KUNCI_BENTROK"


async def test_BSK3_U13_berat_tidak_wajar(db):
    from services import bs_karung
    wh, pid = await gudang(db, KSC), await _jenis(db)
    for berat in (float("nan"), float("inf")):
        with pytest.raises(Exception) as e:
            await bs_karung.terima_karung(entity_id=KSC, sumber="stok_awal", warehouse_id=wh, actor={}, kunci=uid("k"),
                                          karung=[{"berat_kg": berat, "product_id": pid}])
        assert e.value.detail["code"] == "BERAT_WAJIB"


async def test_BSK3_U14_lanjut_sesudah_henti_di_antara_karung(db, monkeypatch):
    """Proses mati sesudah karung pertama (stok lama, 2 karung): kirim ulang kunci sama meneruskan — karung yang ada
    harus berupa awalan `krg_{kunci}_0..k-1` yang cocok; nomor tidak kembar/bolong."""
    from services import bs_karung
    from services.roll_service import create_inbound_roll
    wh, pid, kunci = await gudang(db, KSC), await _jenis(db), uid("k")
    kw = dict(entity_id=KSC, sumber="stok_awal", warehouse_id=wh, actor={"name": "Uji"}, kunci=kunci,
              karung=[{"berat_kg": 11, "product_id": pid}, {"berat_kg": 12.5, "product_id": pid}])
    asli, n = bs_karung.nomor_karung, {"panggil": 0}

    async def _mati():
        n["panggil"] += 1
        if n["panggil"] == 2:
            raise RuntimeError("uji: proses mati sebelum karung kedua")
        return await asli()
    monkeypatch.setattr(bs_karung, "nomor_karung", _mati)
    with pytest.raises(RuntimeError):
        await bs_karung.terima_karung(**kw)
    monkeypatch.setattr(bs_karung, "nomor_karung", asli)
    k0 = await db.inventory_rolls.find_one({"id": f"krg_{kunci}_0"}, {"_id": 0})
    assert k0["bentuk"] == "karung" and not await db.inventory_rolls.find_one({"id": f"krg_{kunci}_1"})
    hasil = await bs_karung.terima_karung(**kw)
    assert [k["id"] for k in hasil] == [f"krg_{kunci}_0", f"krg_{kunci}_1"] and hasil[0] == k0   # utuh: tidak ditulis
    assert hasil[1]["roll_no"] == f"KRG-{int(k0['roll_no'].split('-')[1]) + 1:05d}" and hasil[1]["weight_kg"] == 12.5
    assert await bs_karung.terima_karung(**kw) == hasil                                           # kirim ulang ketiga
    # Isian lain dengan kunci yang sama (berat karung kedua beda) → 409, tidak ada yang berubah.
    with pytest.raises(Exception) as e:
        await bs_karung.terima_karung(**{**kw, "karung": [{"berat_kg": 11, "product_id": pid},
                                                          {"berat_kg": 13, "product_id": pid}]})
    assert e.value.detail["code"] == "KUNCI_BENTROK"
    assert await db.inventory_rolls.count_documents({"id": {"$regex": f"^krg_{kunci}_"}}) == 2
    # Karung yang ada bukan awalan (hanya indeks 1) → 409, karung indeks 0 tidak dibuat.
    k2 = uid("k")
    await create_inbound_roll(pid, wh, KSC, 12.5, unit="kg", grade="BS", grade_paksa=True, unit_cost=0.0,
                              acquired_via="bs_karung", ref_id=k2, roll_id=f"krg_{k2}_1",
                              roll_no=await bs_karung.nomor_karung())
    with pytest.raises(Exception) as e:
        await bs_karung.terima_karung(**{**kw, "kunci": k2})
    assert e.value.detail["code"] == "KUNCI_BENTROK"
    assert not await db.inventory_rolls.find_one({"id": f"krg_{k2}_0"})
