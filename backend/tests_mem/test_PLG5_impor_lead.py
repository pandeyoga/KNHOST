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
    out = await _impor(klien, adm, f"Toko Empat D,CUST-7777,Dewi,081511000046,{em},Bandung,Jl. 1\n", dry_run=True)
    assert (out["created"], out["dry_run"]) == (1, True)
    assert await db.customers.count_documents({"name": "Toko Empat D"}) == 0
    assert await db.number_sequences.find_one({"doc_type": {"$regex": "CUST"}}, {"_id": 0}) == seq0
    assert await db.customer_owner_history.count_documents({"sales_id": uji["s1"]["id"], "kind": "impor",
                                                            "reason": "dry"}) == 0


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
    r = await klien.post(url, headers=adm, json={"name": "Toko Dewi Enam"})
    assert r.status_code == 400, r.text           # nama ada, alamat tidak
    assert "Alamat" in str(r.json()["detail"])
    assert (await db.crm_leads.find_one({"id": lead["id"]})).get("customer_id") in (None, "")
    r = await klien.post(url, headers=adm, json={"name": "Toko Dewi Enam", "address": "Jl. Enam 6", "city": "Bandung"})
    assert r.status_code == 200, r.text
    cid = r.json()["customer_id"]
    c = await db.customers.find_one({"id": cid}, {"_id": 0})
    assert c["assigned_sales_id"] == s1["id"] and c["pic_name"] == "Dewi" and c["name"] == "Toko Dewi Enam"
    assert len(c["addresses"]) == 1 and c["addresses"][0]["is_primary"] and c["addresses"][0]["address"] == "Jl. Enam 6"
    assert [b["kind"] for b in await riwayat(db, cid)] == ["lead"]
    assert c["source_lead_id"] == lead["id"] if "source_lead_id" in c else True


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
