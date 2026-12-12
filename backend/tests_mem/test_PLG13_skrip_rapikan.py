"""PLG-T13 — skrip perapian data pelanggan lama (`scripts/pelanggan_rapikan.py`, H3: dijalankan pemilik).

Lingkungan B (database tiruan). `--cek` tidak menulis; `--terapkan` idempoten; laporan memuat calon kembar, toko tanpa
pemegang, nama tidak sah, dan pesanan lintas PT 90 hari (KP-5). Skrip hanya pernah dijalankan di sini pada DB tiruan.
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from pembantu_plg import pelanggan, pesanan, riwayat

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import integrity_pelanggan as inv  # noqa: E402
import pelanggan_rapikan as skrip  # noqa: E402

KSC, KANDA = "ent_ksc", "ent_kanda"


async def _isi(db) -> dict:
    return {n: sorted((await db[n].find({}, {"_id": 0}).to_list(None)), key=lambda d: json.dumps(d, default=str,
                                                                                                  sort_keys=True))
            for n in sorted(await db.list_collection_names())}


async def _jalan(db, tmp_path, *argv) -> dict:
    out = tmp_path / "hasil.json"
    kode = await skrip.jalankan([*argv, "--json", str(out)], db=db)
    assert kode == 0
    return json.loads(out.read_text(encoding="utf-8"))


def _hari(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


async def _data_kotor(db) -> dict:
    """Satu set data lama berantakan: tanpa riwayat/kunci, type lama, created_by teks, kolom usang, gabung lama."""
    await db.users.replace_one({"id": "usr_plg13_budi"}, {"id": "usr_plg13_budi", "name": "Budi Uji Tigabelas",
                                                           "email": "budi13@uji.id", "role": "sales",
                                                           "status": "active"}, upsert=True)
    s1 = await pelanggan(db, nama="Toko Kembar Satu", sales_id="usr_plg13_s1", sales_name="Sales Satu",
                         created_at="2026-01-05", phone="081211110001", email="Satu@Toko.ID", npwp="01.234.567.8-901.000",
                         type="Wholesaler", segment="", sales_pic="Budi", customer_group_id="g1",
                         created_by="Budi Uji Tigabelas")
    s1.pop("name_key", None)
    await db.customers.update_one({"id": s1["id"]}, {"$unset": {"name_key": ""}})
    aneh = await pelanggan(db, nama="Toko Aneh", sales_id="usr_plg13_s1", sales_name="Sales Satu", type="Aneh",
                           segment="", created_by="seed")
    sama = await pelanggan(db, nama="Toko Kembar Satu", ent=KANDA, sales_id="", phone="081211110001",
                           npwp="012345678901000")
    pic = await pelanggan(db, nama="Bu Rina", pic_name="Bu Rina", sales_id="usr_plg13_s1", sales_name="Sales Satu",
                          created_by="usr_plg13_budi")
    asal = await pelanggan(db, nama="Toko Sumber Gabung", sales_id="usr_plg13_s1", sales_name="Sales Satu",
                           status="merged", merged_into=s1["id"])
    so = await pesanan(db, s1, created_at="2026-02-10")
    await pesanan(db, asal, created_at="2026-02-01")
    await db.customers.create_index([("code", 1)], name="code_1")
    await db.customers.create_index([("customer_group_id", 1)], name="customer_group_id_1")
    return {"s1": s1, "aneh": aneh, "sama": sama, "pic": pic, "asal": asal, "so": so}


async def test_PLG13_U1_cek_tidak_menulis(db, tmp_path):
    await _data_kotor(db)
    sebelum, indeks = await _isi(db), copy.deepcopy(await db.customers.index_information())
    h = await _jalan(db, tmp_path, "--cek")
    assert await _isi(db) == sebelum
    assert await db.customers.index_information() == indeks
    # bukti laporan jalan: data kotor terbaca sebagai "akan diubah", bukan diam
    assert h["riwayat"]["diubah"] >= 4 and h["kunci"]["diubah"] >= 1 and h["segmen"]["diubah"] >= 1
    assert set(h["usang"]["rincian"]["indeks_usang"]) == {"customer_group_id_1", "code_1"}


async def test_PLG13_U2_terapkan_idempoten(db, tmp_path):
    d = await _data_kotor(db)
    h1 = await _jalan(db, tmp_path, "--terapkan")
    assert h1["riwayat"]["diubah"] >= 4 and h1["pembuat"]["diubah"] >= 2 and h1["usang"]["diubah"] >= 1
    s1 = await db.customers.find_one({"id": d["s1"]["id"]}, {"_id": 0})
    assert s1["phone"] == "6281211110001" and s1["email"] == "satu@toko.id" and s1["npwp_digits"] == "012345678901000"
    assert s1["name_key"] == "kembar satu" and "sales_pic" not in s1 and "customer_group_id" not in s1
    assert s1["created_by_id"] == "usr_plg13_budi" and s1["created_by_name"] == "Budi Uji Tigabelas" and "created_by" not in s1
    dip = await db.customers.find_one({"id": d["pic"]["id"]}, {"_id": 0})
    assert dip["created_by_id"] == "usr_plg13_budi" and dip["created_by_name"] == "Budi Uji Tigabelas"
    seed = await db.customers.find_one({"id": d["aneh"]["id"]}, {"_id": 0})
    assert seed["created_by_name"] == "seed" and "created_by_id" not in seed
    rows = await riwayat(db, d["s1"]["id"])
    assert [(r["kind"], r["terbuka"], r["sales_id"], r["entity_id"], r["valid_from"][:10]) for r in rows] == \
        [("isi_awal", True, "usr_plg13_s1", KSC, "2026-01-05")]
    assert s1["owner_since"] == rows[0]["valid_from"]
    assert (await db.customers.find_one({"id": d["asal"]["id"]}, {"_id": 0}))["aktivitas_gabung"]["first_order_at"] \
        == "2026-02-01"
    assert not {"code_1", "customer_group_id_1"} & set(await db.customers.index_information())
    h2 = await _jalan(db, tmp_path, "--terapkan")
    assert {n: x["diubah"] for n, x in h2.items()} == dict.fromkeys(h2, 0), h2


async def test_PLG13_U3_atribusi_isi_awal(db, tmp_path):
    cus = await pelanggan(db, nama="Toko Atribusi S1", sales_id="usr_plg13_s1", sales_name="Sales Satu")
    so = await pesanan(db, cus, created_at="2026-03-03")
    pengganti = await pesanan(db, cus, created_at="2026-03-04", replacement_for_return={"return_id": "ret_x"})
    punya = await pesanan(db, cus, created_at="2026-03-05", attribution=[("usr_plg13_lama", 1.0)])
    h = await _jalan(db, tmp_path, "--terapkan", "--langkah", "atribusi")
    ambil = {x["id"]: x async for x in db.sales_orders.find({"customer_id": cus["id"]}, {"_id": 0})}
    assert ambil[so["id"]]["sales_attribution"] == [{"sales_id": "usr_plg13_s1", "split": 1.0}]
    assert ambil[so["id"]]["sales_attribution_sumber"] == "isi_awal"
    assert "sales_attribution" not in ambil[pengganti["id"]]          # pengganti retur dilewati (komisi memberi 0)
    assert ambil[punya["id"]]["sales_attribution"] == [{"sales_id": "usr_plg13_lama", "split": 1.0}]  # tidak ditimpa
    assert "sales_attribution_sumber" not in ambil[punya["id"]]
    assert h["atribusi"]["rincian"]["pengganti_retur_dilewati"]


async def test_PLG13_U3b_atribusi_pemilik_pada_tanggal(db, tmp_path):
    """Pesanan tanpa tim/sales/pembuat sales: pemilik = pemegang toko PADA tanggal pesanan (riwayat), bukan sekarang."""
    cus = await pelanggan(db, nama="Toko Pindah Sales", sales_id="usr_plg13_baru", sales_name="Sales Baru",
                          team=[])
    await db.customer_owner_history.insert_many([
        {"id": "coh_a", "customer_id": cus["id"], "entity_id": KSC, "sales_id": "usr_plg13_lama", "sales_name": "L",
         "valid_from": "2026-01-01T00:00:00+00:00", "valid_to": "2026-04-01T00:00:00+00:00", "terbuka": False,
         "kind": "isi_awal"},
        {"id": "coh_b", "customer_id": cus["id"], "entity_id": KSC, "sales_id": "usr_plg13_baru", "sales_name": "B",
         "valid_from": "2026-04-01T00:00:00+00:00", "valid_to": None, "terbuka": True, "kind": "pindah_sales"}])
    so = await pesanan(db, cus, created_at="2026-02-02", sales_id="", sales_name="")
    await _jalan(db, tmp_path, "--terapkan", "--langkah", "atribusi")
    assert (await db.sales_orders.find_one({"id": so["id"]}))["sales_attribution"] == \
        [{"sales_id": "usr_plg13_lama", "split": 1.0}]


async def test_PLG13_U4_segmen(db, tmp_path):
    a = await pelanggan(db, nama="Toko Segmen A", type="Wholesaler", segment="")
    b = await pelanggan(db, nama="Toko Segmen B", type="Aneh", segment="")
    c = await pelanggan(db, nama="Toko Segmen C", type="Boutique", segment="Segmen lama")
    h = await _jalan(db, tmp_path, "--terapkan", "--langkah", "segmen")
    da = await db.customers.find_one({"id": a["id"]}, {"_id": 0})
    assert da["segment"] == "Wholesale" and "type" not in da
    db_ = await db.customers.find_one({"id": b["id"]}, {"_id": 0})
    assert db_["type"] == "Aneh" and db_["segment"] == ""            # dilaporkan, tidak ditulis
    assert {x["id"] for x in h["segmen"]["rincian"]["segmen_tak_dikenal"]} >= {b["id"]}
    dc = await db.customers.find_one({"id": c["id"]}, {"_id": 0})
    assert dc["segment"] == "Retail" and "type" not in dc


async def test_PLG13_U5_laporan_kp5_dan_kembar(db, tmp_path):
    ksc = await pelanggan(db, nama="Toko Lintas PT", sales_id="usr_plg13_s1", phone="081288880001")
    await pesanan(db, ksc, ent=KANDA, created_at=_hari(30))
    lama = await pelanggan(db, nama="Toko Lintas Lama", sales_id="usr_plg13_s1", phone="081288880002")
    await pesanan(db, lama, ent=KANDA, created_at=_hari(200))        # di luar 90 hari
    batal = await pelanggan(db, nama="Toko Lintas Batal", sales_id="usr_plg13_s1", phone="081288880003")
    await pesanan(db, batal, ent=KANDA, created_at=_hari(10), status="cancelled")   # bukan belanja
    kembar = await pelanggan(db, nama="Lintas PT", ent=KANDA, sales_id="", phone="081288880001")
    h = await _jalan(db, tmp_path, "--cek", "--langkah", "laporan")
    r = h["laporan"]["rincian"]
    assert [x["id"] for x in r["kp5_pesanan_lintas_pt"] if x["id"] in {ksc["id"], lama["id"], batal["id"]}] == \
        [ksc["id"]]
    assert any({t["id"] for t in g["toko"]} >= {ksc["id"], kembar["id"]} for g in r["kembar_hp"])
    assert any({t["id"] for t in g["toko"]} >= {ksc["id"], kembar["id"]} for g in r["kembar_nama_lintas_pt"])
    assert kembar["id"] in {t["id"] for t in r["tanpa_pemegang"]}
    sah = await pelanggan(db, nama="X", pic_name="Budi")
    assert sah["id"] in {t["id"] for t in (await _jalan(db, tmp_path, "--cek", "--langkah", "laporan")
                                           )["laporan"]["rincian"]["nama_tidak_sah"]}


async def test_PLG13_U6_langkah_tidak_dikenal(db):
    assert await skrip.jalankan(["--langkah", "ngawur"], db=db) == 2


async def test_PLG13_U7_gabung_tanpa_riwayat_baris_tertutup(db, tmp_path):
    """Pelanggan `merged` tanpa riwayat → satu baris isi_awal TUTUP: valid_from = created_at, valid_to = merged_at."""
    asal = await pelanggan(db, nama="Toko Gabung Tutup", sales_id="usr_plg13_s1", sales_name="Sales Satu",
                           created_at="2026-01-05", status="merged", merged_into="cus_tujuan_x",
                           merged_at="2026-05-06T04:00:00+00:00")
    tanpa_waktu = await pelanggan(db, nama="Toko Gabung Cadangan", sales_id="usr_plg13_s1", created_at="2026-01-05",
                                  status="merged", merged_into="cus_tujuan_x", updated_at="2026-06-07T04:00:00+00:00")
    await _jalan(db, tmp_path, "--terapkan", "--langkah", "riwayat")
    r = await riwayat(db, asal["id"])
    assert len(r) == 1 and r[0]["kind"] == "isi_awal" and r[0]["terbuka"] is False
    assert r[0]["valid_from"][:10] == "2026-01-05" and r[0]["valid_to"] == "2026-05-06T04:00:00+00:00"
    assert r[0]["ditutup_karena"] == "gabung" and r[0]["gabung_ke"] == "cus_tujuan_x"
    assert (await riwayat(db, tanpa_waktu["id"]))[0]["valid_to"] == "2026-06-07T04:00:00+00:00"   # cadangan updated_at
    assert not any(asal["id"] in x or tanpa_waktu["id"] in x for x in (await inv.periksa_pelanggan(db))["plg01"])
    h2 = await _jalan(db, tmp_path, "--terapkan", "--langkah", "riwayat")
    assert h2["riwayat"]["diubah"] == 0 and len(await riwayat(db, asal["id"])) == 1


async def test_PLG13_U8_satu_dokumen_rusak_dilaporkan(db, tmp_path):
    """Nama bertipe angka merusak `kunci_nama`: langkah tetap selesai, dokumen lain tertulis, gagal = 1, kode keluar 1."""
    baik = await pelanggan(db, nama="Toko Baik Setelah Rusak", phone="081277770001", email="BAIK@X.ID")
    await db.customers.update_one({"id": baik["id"]}, {"$unset": {"name_key": ""}})
    rusak = await pelanggan(db, nama="x", phone="081277770002")
    await db.customers.update_one({"id": rusak["id"]}, {"$set": {"name": 12345}})
    out = tmp_path / "hasil.json"
    try:
        kode = await skrip.jalankan(["--terapkan", "--langkah", "kunci", "--json", str(out)], db=db)
        h = json.loads(out.read_text(encoding="utf-8"))["kunci"]
        assert kode == 1 and h["gagal"] == 1
        assert [x["id"] for x in h["rincian"]["gagal"]] == [rusak["id"]] and "AttributeError" in h["rincian"]["gagal"][0]["galat"]
        d = await db.customers.find_one({"id": baik["id"]}, {"_id": 0})
        assert d["email"] == "baik@x.id" and d["name_key"] == "baik setelah rusak"
        assert "name_key" in d and (await db.customers.find_one({"id": rusak["id"]}))["phone"] == "081277770002"
    finally:
        await db.customers.delete_one({"id": rusak["id"]})
