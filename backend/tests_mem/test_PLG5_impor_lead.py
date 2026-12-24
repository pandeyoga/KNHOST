"""PLG-T5 — impor pelanggan dan konversi lead lewat pintu tulis yang sama (`customer_write_service`).

Lingkungan B (database tiruan). Impor TIDAK menimpa pemegang/PIC/HP dengan kolom kosong, tidak mengganti pemegang (hanya
melaporkan `selisih_pemilik`), dan baru lewat `create_customer(sumber="impor")`. Tiap uji memakai HP sendiri supaya cek
kembar antar-uji tidak saling mengganggu.
"""
from __future__ import annotations

import uuid

import pytest

from pembantu_plg import pelanggan, riwayat

KSC, KANDA = "ent_ksc", "ent_kanda"
KOLOM = "name,code,pic_name,phone,sales_email,city,address\n"


@pytest.fixture(scope="module")
async def uji(akun, sesi, kepala_admin):
    s1 = await akun("sales", entitas=(KSC,))
    s2 = await akun("sales", entitas=(KSC,))
    sk = await akun("sales", entitas=(KANDA,))
    return {"s1": s1, "s2": s2, "sk": sk, "h1": await sesi(s1), "adm": kepala_admin}


async def _impor(klien, h, isi: str, dry_run: bool = False):
    r = await klien.post(f"/api/master-data/import-customers?dry_run={'true' if dry_run else 'false'}", headers=h,
                         files={"file": ("pelanggan.csv", (KOLOM + isi).encode("utf-8"), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


# ═══ U1 — impor tidak menimpa pemilik, PIC, HP ═══════════════════════════════════════════════════════════════════════
async def test_PLG5_U1_impor_tidak_menimpa_pemilik_pic_hp(klien, db, uji):
    s1, s2 = uji["s1"], uji["s2"]
    a = await pelanggan(db, nama="Toko Ani Satu", sales_id=s1["id"], pic_name="Ani", phone="6281511000001")
    out = await _impor(klien, uji["adm"], f"Toko Ani Satu,{a['code']},,,{s2['email']},,\n")
    # Hitungan tangan: 1 baris cocok menurut kode → updated 1; kolom PIC/HP kosong → tidak ditimpa; sales beda → dilaporkan.
    assert (out["created"], out["updated"], out["errors"]) == (0, 1, [])
    c = await db.customers.find_one({"id": a["id"]}, {"_id": 0})
    assert c["pic_name"] == "Ani" and c["phone"] == "6281511000001"
    assert c["assigned_sales_id"] == s1["id"] and c["sales_team"][0]["sales_id"] == s1["id"]
    assert len(out["selisih_pemilik"]) == 1
    s = out["selisih_pemilik"][0]
    assert (s["baris"], s["code"], s["name"], s["pemegang_kini"], s["di_berkas"]) == (
        2, a["code"], "Toko Ani Satu", s1["name"], s2["name"])
    assert out["perlu_ditinjau"] == []


# ═══ U2 — impor ulang dengan nama dirapikan = ubah, bukan kembar ══════════════════════════════════════════════════════
async def test_PLG5_U2_impor_ulang_nama_dirapikan_tidak_kembar(klien, db, uji):
    s1 = uji["s1"]
    await pelanggan(db, nama="Toko ABC", sales_id=s1["id"], phone="6281511000002")
    out = await _impor(klien, uji["adm"], f"TOKO ABC,,,,{s1['email']},,\n")
    assert (out["created"], out["updated"], out["errors"]) == (0, 1, [])
    assert await db.customers.count_documents({"name_key": "abc", "entity_id": KSC}) == 1


# ═══ U3 — HP kembar dengan toko PT lain → perlu ditinjau, tidak dibuat ═══════════════════════════════════════════════
async def test_PLG5_U3_impor_kembar_hp_ditinjau(klien, db, uji):
    await pelanggan(db, nama="Toko Kanda Tiga", ent=KANDA, sales_id=uji["sk"]["id"], phone="6281511000003")
    out = await _impor(klien, uji["adm"], f"Toko Baru Tiga,,Budi,08151 1000003,{uji['s1']['email']},Bandung,Jl. Tiga 3\n")
    assert out["created"] == 0 and len(out["perlu_ditinjau"]) == 1, out
    p = out["perlu_ditinjau"][0]
    assert p["baris"] == 2 and p["name"] == "Toko Baru Tiga" and p["kembar"][0]["name"] == "Toko Kanda Tiga"
    assert await db.customers.count_documents({"name": "Toko Baru Tiga"}) == 0


# ═══ U4 — kode dari berkas menggeser deret ═══════════════════════════════════════════════════════════════════════════
async def test_PLG5_U4_impor_kode_menggeser_deret(klien, db, uji):
    out = await _impor(klien, uji["adm"],
                       f"Toko Empat,CUST-0950,Dewi,081511000004,{uji['s1']['email']},Bandung,Jl. Empat 4\n")
    assert (out["created"], out["errors"]) == (1, [])
    assert (await db.customers.find_one({"name": "Toko Empat"}))["code"] == "CUST-0950"
    r = await klien.post("/api/customers", headers=uji["h1"], json={
        "name": "Toko Empat B", "pic_name": "Rina", "phone": "081511000044", "address": "Jl. Empat 44", "city": "Bandung"})
    assert r.status_code == 200, r.text
    assert int(r.json()["code"].split("-")[1]) > 950, r.json()["code"]


async def test_PLG5_U4b_kode_bukan_pola_ditolak_dan_dry_run_tak_menulis(klien, db, uji):
    adm, em = uji["adm"], uji["s1"]["email"]
    out = await _impor(klien, adm, f"Toko Empat C,XYZ-1,Dewi,081511000045,{em},Bandung,Jl. 1\n")
    assert out["created"] == 0 and "CUST-" in out["errors"][0]
    seq0 = await db.number_sequences.find_one({"doc_type": {"$regex": "CUST"}}, {"_id": 0})
    n0, h0 = await db.customers.count_documents({}), await db.customer_owner_history.count_documents({})
    out = await _impor(klien, adm, f"Toko Empat D,CUST-7777,Dewi,081511000046,{em},Bandung,Jl. 1\n", dry_run=True)
    assert (out["created"], out["dry_run"]) == (1, True)
    assert "Pratinjau" in out["catatan"]
    # Dry run tidak menulis: tanpa toko baru, tanpa baris riwayat, deret tidak bergeser.
    assert await db.customers.count_documents({}) == n0
    assert await db.customers.count_documents({"name": "Toko Empat D"}) == 0
    assert await db.customers.count_documents({"code": "CUST-7777"}) == 0
    assert await db.customer_owner_history.count_documents({}) == h0
    assert await db.number_sequences.find_one({"doc_type": {"$regex": "CUST"}}, {"_id": 0}) == seq0


# ═══ Pratinjau (dry run) = impor nyata ═══════════════════════════════════════════════════════════════════════════════
async def test_PLG5_U4c_dry_run_baris_ubah_ditolak_seperti_nyata(klien, db, uji):
    s1 = uji["s1"]
    a = await pelanggan(db, nama="Toko Rina Empat", sales_id=s1["id"], pic_name="Rina", phone="6281511000041")
    # Kolom PIC = nama toko -> NAMA_SAMA_PIC; HP tak sah -> galat; dua-duanya bukan "updated".
    b = await pelanggan(db, nama="Toko Hp Empat", sales_id=s1["id"], phone="6281511000042")
    isi = f"Toko Rina Empat,{a['code']},Toko Rina Empat,,{s1['email']},,\nToko Hp Empat,{b['code']},,12,{s1['email']},,\n"
    for dry in (True, False):
        out = await _impor(klien, uji["adm"], isi, dry_run=dry)
        assert out["updated"] == 0 and len(out["errors"]) == 2, (dry, out)
        assert "Baris 2" in out["errors"][0] and "Baris 3" in out["errors"][1]
    # Dry run: HP berubah ke milik toko lain -> perlu ditinjau, bukan updated (sama dengan nyata).
    await pelanggan(db, nama="Toko Lain Empat", sales_id=s1["id"], phone="6281511000043")
    isi = f"Toko Hp Empat,{b['code']},,081511000043,{s1['email']},,\n"
    d = await _impor(klien, uji["adm"], isi, dry_run=True)
    n = await _impor(klien, uji["adm"], isi, dry_run=False)
    assert (d["updated"], len(d["perlu_ditinjau"])) == (n["updated"], len(n["perlu_ditinjau"])) == (0, 1)
    assert (await db.customers.find_one({"id": b["id"]}))["phone"] == "6281511000042"


async def test_PLG5_U4d_dua_baris_baru_hp_sama_satu_berkas(klien, db, uji):
    em = uji["s1"]["email"]
    isi = (f"Toko Kembar Satu,,Ani,081511000047,{em},Bandung,Jl. 1\n"
           f"Toko Kembar Dua,,Budi,081511000047,{em},Bandung,Jl. 2\n")
    d = await _impor(klien, uji["adm"], isi, dry_run=True)
    assert await db.customers.count_documents({"name": {"$regex": "^Toko Kembar"}}) == 0
    n = await _impor(klien, uji["adm"], isi, dry_run=False)
    for out in (d, n):      # hitungan tangan: baris 2 dibuat, baris 3 HP sama -> ditinjau
        assert (out["created"], out["errors"], [p["baris"] for p in out["perlu_ditinjau"]]) == (1, [], [3]), out
    assert await db.customers.count_documents({"name": {"$regex": "^Toko Kembar"}}) == 1


async def test_PLG5_U4e_dry_run_sales_tak_boleh_ubah_toko_sales_lain(db, uji):
    # Peran sales tak punya izin impor lewat HTTP; layanannya dipanggil langsung dengan pelaku sales (cakupan milik sendiri).
    from services.customer_import_service import impor_pelanggan
    a = await pelanggan(db, nama="Toko Milik S2 Empat", sales_id=uji["s2"]["id"], phone="6281511000048")
    rows = [{"name": "Toko Milik S2 Empat", "code": a["code"], "pic_name": "Citra"}]
    d = await impor_pelanggan(rows, uji["s1"], KSC, dry_run=True)
    n = await impor_pelanggan(rows, uji["s1"], KSC, dry_run=False)
    assert d["updated"] == n["updated"] == 0 and len(d["errors"]) == len(n["errors"]) == 1, (d, n)
    assert (await db.customers.find_one({"id": a["id"]}))["pic_name"] == "Bu Rina"


# ═══ U5 — toko merged tidak dicocokkan ═══════════════════════════════════════════════════════════════════════════════
async def test_PLG5_U5_impor_tidak_menyentuh_merged(klien, db, uji):
    lama = await pelanggan(db, nama="Toko Gabung Lima", sales_id=uji["s1"]["id"], status="merged",
                           phone="6281511000005")
    out = await _impor(klien, uji["adm"],
                       f"Toko Gabung Lima,,Eka,081511000055,{uji['s1']['email']},Bandung,Jl. Lima 5\n")
    assert (out["updated"], out["created"] + len(out["perlu_ditinjau"])) == (0, 1), out
    assert (await db.customers.find_one({"id": lama["id"]}))["status"] == "merged"
    assert (await db.customers.find_one({"id": lama["id"]}))["phone"] == "6281511000005"


# ═══ U6 / U7 — konversi lead ═════════════════════════════════════════════════════════════════════════════════════════
async def _lead(db, owner, **kw) -> dict:
    doc = {"id": f"lead_plg_{uuid.uuid4().hex[:8]}", "entity_id": KSC, "name": "Dewi", "company": "", "phone": "081511000006",
           "email": "", "stage": "new", "owner_id": owner["id"], "owner_name": owner["name"], "customer_id": None,
           "created_at": "2026-12-01T00:00:00+00:00", "updated_at": "2026-12-01T00:00:00+00:00", **kw}
    await db.crm_leads.insert_one(dict(doc))
    return doc


def _kode(r, kode: str, status: int = 400):
    assert r.status_code == status, r.text
    assert r.json()["detail"]["code"] == kode, r.json()


async def test_PLG5_U6_lead_tanpa_nama_alamat(klien, db, uji):
    adm, s1 = uji["adm"], uji["s1"]
    lead = await _lead(db, s1)
    url = f"/api/crm/leads/{lead['id']}/convert"
    r = await klien.post(url, headers=adm, json={})
    _kode(r, "NAMA_TOKO_KOSONG")
    assert r.json()["detail"]["message"] == "Isi nama toko / brand (minimal 2 huruf)."
    # kunci klaim dilepas: konversi berikutnya tidak 409.
    # G1-C (keputusan S2: cukup sampai kota) — yang wajib KOTA; alamat jalan boleh menyusul (dulu alamat wajib).
    r = await klien.post(url, headers=adm, json={"name": "Toko Dewi Enam", "address": "Jl. Enam 6"})
    _kode(r, "KOTA_WAJIB")
    assert (await db.crm_leads.find_one({"id": lead["id"]})).get("customer_id") in (None, "")
    r = await klien.post(url, headers=adm, json={"name": "Toko Dewi Enam", "address": "Jl. Enam 6", "city": "Bandung"})
    assert r.status_code == 200, r.text
    cid = r.json()["customer_id"]
    c = await db.customers.find_one({"id": cid}, {"_id": 0})
    assert c["assigned_sales_id"] == s1["id"] and c["pic_name"] == "Dewi" and c["name"] == "Toko Dewi Enam"
    assert len(c["addresses"]) == 1 and c["addresses"][0]["is_primary"] and c["addresses"][0]["address"] == "Jl. Enam 6"
    assert [b["kind"] for b in await riwayat(db, cid)] == ["lead"]
    assert c["source_lead_id"] == lead["id"]


async def test_PLG5_U6b_pemilik_lead_bukan_daftar_sales_pt(klien, db, uji):
    lead = await _lead(db, uji["sk"], phone="081511000066", company="Toko Pemilik Kanda")
    r = await klien.post(f"/api/crm/leads/{lead['id']}/convert", headers=uji["adm"],
                         json={"address": "Jl. Tujuh 7", "city": "Bandung"})
    _kode(r, "SALES_BUKAN_DAFTAR")
    assert await db.customers.count_documents({"name": "Toko Pemilik Kanda"}) == 0


async def test_PLG5_U7_lead_ke_pelanggan_merged(klien, db, uji):
    gabung = await pelanggan(db, nama="Toko Merged Tujuh", sales_id=uji["s1"]["id"], status="merged",
                             phone="6281511000007")
    lead = await _lead(db, uji["s1"], phone="081511000077", company="Toko Lead Tujuh")
    r = await klien.post(f"/api/crm/leads/{lead['id']}/convert", headers=uji["adm"], json={"customer_id": gabung["id"]})
    _kode(r, "PELANGGAN_DIGABUNG", 409)
    assert (await db.crm_leads.find_one({"id": lead["id"]})).get("customer_id") in (None, "")


# ═══ PLG-AKHIR (M4) — ekspor membawa `segment` (bukan `type`), siklus ekspor → impor tidak kehilangan segmen ═══════
async def test_PLG5_U8_ekspor_impor_membawa_segmen(klien, db, uji):
    import csv
    import io
    s1 = uji["s1"]
    a = await pelanggan(db, nama="Toko Segmen Ekspor", sales_id=s1["id"], phone="6281511000081", segment="Wholesale")
    lama = await pelanggan(db, nama="Toko Tipe Lama", sales_id=s1["id"], phone="6281511000082", segment="", type="VIP")
    r = await klien.get("/api/master-data/export-customers", headers=uji["adm"])
    assert r.status_code == 200, r.text
    baris = list(csv.DictReader(io.StringIO(r.text)))
    assert "segment" in baris[0] and "type" not in baris[0], list(baris[0])
    per = {b["id"]: b for b in baris}
    assert (per[a["id"]]["segment"], per[lama["id"]]["segment"]) == ("Wholesale", "VIP")   # `type` lama terbawa
    # segmen di sistem berubah, berkas ekspor lama diimpor ulang → segmen dari berkas
    await db.customers.update_one({"id": a["id"]}, {"$set": {"segment": "Retail"}})
    isi = io.StringIO()
    w = csv.DictWriter(isi, fieldnames=list(baris[0]))
    w.writeheader()
    w.writerow(per[a["id"]])
    r = await klien.post("/api/master-data/import-customers?dry_run=false", headers=uji["adm"],
                         files={"file": ("pelanggan.csv", isi.getvalue().encode("utf-8"), "text/csv")})
    assert r.status_code == 200 and r.json()["errors"] == [], r.text
    assert (await db.customers.find_one({"id": a["id"]}, {"_id": 0}))["segment"] == "Wholesale"
