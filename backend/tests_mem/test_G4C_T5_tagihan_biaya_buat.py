"""G4-C T5 (VB-2, rancangan vendor biaya §5.4, §5.10; keputusan F1, F3, F9) — tagihan biaya: buat, ubah, lampiran.

Alur lewat API (`/api/expense-bills`); sakelar PT lewat `PUT /api/config/values` (putaran t1_config); pemasok non-produk
lewat `/api/expense-vendors`. Hitungan tangan:
  * 2 baris 6-4100 Rp 400.000 + 6-4500 Rp 300.000 = harga Rp 700.000; aturan bawaan tarif 12 % + DPP nilai lain 11/12
    (R1 T5: rumus tagihan ber-PO) → DPP Rp 641.666,67; PPN faktur Rp 77.000 (≤ ⌈700.000 × 11 %⌉ = 77.000) → total
    Rp 777.000.
  * Tarif sintetis 13 % berlaku sejak 2027-01-01 (H4: bukan tarif nyata): tagihan 2026-12-31 batas ⌈700.000 × 11 %⌉ =
    77.000 → PPN 80.000 ditolak; tagihan 2027-01-05 batas ⌈700.000 × 13 % × 11/12⌉ = 83.417 → PPN 80.000 diterima.
"""
import pytest

from core_utils import now_iso
from pembantu import aktifkan_akun, jumlah, nonaktifkan_akun
from services import config_resolver as resolver

KSC, KANDA = "ent_ksc", "ent_kanda"
DUA_BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
             {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]


def _put(key, value, scope_type="entity", scope_id=KSC):
    return {"items": [{"key": key, "value": value, "scope_type": scope_type, "scope_id": scope_id,
                       "reason": "uji G4-C tagihan biaya"}]}


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    r = await klien.post("/api/expense-vendors", headers=kepala_admin,
                         json={"name": "Toko ATK T5", "default_expense_account_code": "6-4100"})
    assert r.status_code == 200, r.text
    await db.suppliers.insert_one({"id": "sup_t5_kain", "name": "Kain Produk T5", "entity_id": KSC, "status": "active",
                                   "created_at": now_iso()})
    return {"vid": r.json()["id"]}


def _isi(vid, **lain):
    return {"vendor_id": vid, "supplier_invoice_no": lain.pop("inv", ""), "bill_date": lain.pop("tgl", "2026-11-10"),
            "lines": lain.pop("lines", DUA_BARIS), "tax_mode": lain.pop("mode", "ppn"),
            "ppn_amount": lain.pop("ppn", 77000), **lain}


async def test_G4C_T5_U11_pt_mati_ditolak_tanpa_tulisan(klien, kepala_admin, siap):
    n0 = await jumlah("vendor_bills", {"bill_type": "expense"})
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json=_isi(siap["vid"]))
    assert r.status_code == 409 and "belum dipakai di PT ini" in r.text, r.text
    assert await jumlah("vendor_bills", {"bill_type": "expense"}) == n0
    assert (await klien.get("/api/expense-bills/meta", headers=kepala_admin)).json()["aktif"] is False


async def test_G4C_T5_putaran_sakelar_per_pt(klien, kepala_admin, siap):
    r = await klien.put("/api/config/values", headers=kepala_admin, json=_put("tagihan_biaya.aktif", True))
    assert r.status_code == 200, r.text
    assert await resolver.value_of("tagihan_biaya.aktif", {"entity_id": KSC}) is True
    assert await resolver.value_of("tagihan_biaya.aktif", {"entity_id": KANDA}) is False   # PT lain tidak ikut
    r = await klien.put("/api/config/values", headers=kepala_admin, json=_put("tagihan_biaya.aktif", "bukan bool"))
    assert r.status_code == 400, r.text
    assert (await klien.get("/api/expense-bills/meta", headers=kepala_admin)).json()["aktif"] is True


async def test_G4C_T5_U1_buat_draf_dihitung_server(klien, kepala_admin, db, siap):
    r = await klien.post("/api/expense-bills", headers=kepala_admin,
                         json=_isi(siap["vid"], inv="INV-T5-1", entity_id=KANDA, grand_total=1))
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["entity_id"] == KSC and b["bill_type"] == "expense" and b["ap_ledger"] == "biaya" and b["po_id"] == ""
    assert b["status"] == "draft" and (b["total_amount"], b["dpp"], b["ppn_amount"], b["grand_total"]) == \
        (700000, 641666.67, 77000, 777000)   # R1 T5 — DPP nilai lain 11/12 (aturan bawaan)
    assert [(i["expense_account_code"], i["line_total"], i["unit"]) for i in b["items"]] == \
        [("6-4100", 400000, "jasa"), ("6-4500", 300000, "jasa")]
    assert await jumlah("journal_entries", {"source_id": b["id"]}) == 0   # draf belum berjurnal
    siap["draf"] = b["id"]


SALAH = [
    ({"lines": [{"description": "Kas", "expense_account_code": "1-1100", "amount": 1000}]}, "bukan akun beban"),
    ({"lines": [{"description": "ab", "expense_account_code": "6-4100", "amount": 1000}]}, "min. 3"),
    ({"lines": [{"description": "Kertas", "expense_account_code": "6-4100", "amount": 0}]}, "lebih dari 0"),
    ({"lines": []}, "minimal satu baris"),
    ({"ppn": 84001}, "melebihi"),          # ⌈700.000 × 12 %⌉ = 84.000
    ({"mode": "ppn", "ppn": 0}, "nominal PPN"),
]


async def test_G4C_T5_isian_salah_400(klien, kepala_admin, siap):
    for ubah, kata in SALAH:
        r = await klien.post("/api/expense-bills", headers=kepala_admin, json=_isi(siap["vid"], **ubah))
        assert r.status_code == 400 and kata in r.text, (ubah, r.text)


async def test_G4C_T5_vendor_produk_akun_nonaktif_invoice_ganda(klien, kepala_admin, siap):
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={**_isi(siap["vid"]), "vendor_id": "sup_t5_kain"})
    assert r.status_code == 400 and "pemasok produk" in r.text, r.text
    await nonaktifkan_akun(KSC, "6-4500")
    try:
        r = await klien.post("/api/expense-bills", headers=kepala_admin, json=_isi(siap["vid"]))
        assert r.status_code == 400 and "6-4500" in r.text, r.text
    finally:
        await aktifkan_akun(KSC, "6-4500")
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json=_isi(siap["vid"], inv="INV-T5-1"))
    assert r.status_code == 409 and "sudah pernah ditagihkan" in r.text, r.text


async def test_G4C_T5_ppn_tarif_pada_tanggal_tagihan(klien, kepala_admin, db, siap):
    await resolver.set_value("tax.ppn_rate", 13.0, reason="uji G4-C tarif sintetis", effective_from="2027-01-01")
    try:
        r = await klien.post("/api/expense-bills", headers=kepala_admin, json=_isi(siap["vid"], tgl="2026-12-31", ppn=80000))
        assert r.status_code == 400 and "12%" in r.text, r.text
        r = await klien.post("/api/expense-bills", headers=kepala_admin, json=_isi(siap["vid"], tgl="2027-01-05", ppn=80000))
        assert r.status_code == 200, r.text
    finally:
        await db.config_values.delete_many({"key": "tax.ppn_rate"})
        await db.system_settings.update_one({"scope": "global"}, {"$set": {"tax.ppn_rate": 12.0}})


async def test_G4C_T5_pt_bukan_pkp_ppn_ditolak(klien, kepala_admin, sesi, siap):
    await klien.put("/api/config/values", headers=kepala_admin, json=_put("tagihan_biaya.aktif", True, scope_id=KANDA))
    h = await sesi("admin@kainnusantara.id", entitas=KANDA)
    r = await klien.post("/api/expense-bills", headers=h, json=_isi(siap["vid"]))
    assert r.status_code == 400 and "bukan PKP" in r.text, r.text
    r = await klien.post("/api/expense-bills", headers=h, json=_isi(siap["vid"], mode="non_ppn", ppn=0))
    assert r.status_code == 200 and r.json()["entity_id"] == KANDA and r.json()["grand_total"] == 700000, r.text


async def test_G4C_T5_ubah_draf_dan_lampiran(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db, siap):
    rid = await peran_tanpa_acuan({"expense_bill": ["view", "create", "update"]}, label="Staf Tagihan Biaya")
    u = await akun(rid)
    h = await sesi(u)
    bid = siap["draf"]
    baru = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 500000}]
    r = await klien.patch(f"/api/expense-bills/{bid}", headers=h, json=_isi(siap["vid"], inv="INV-T5-1", lines=baru,
                                                                           mode="non_ppn", ppn=0))
    assert r.status_code == 200, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["grand_total"] == 500000 and u["id"] in b["editors"] and len(b["editors"]) == 2
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    r = await klien.post(f"/api/expense-bills/{bid}/attachments", headers=h,
                         files={"file": ("nota.png", png, "image/png")})
    assert r.status_code == 200, r.text
    att = r.json()["id"]
    r = await klien.get(f"/api/expense-bills/{bid}/attachments/{att}", headers=h)
    assert r.status_code == 200 and r.content == png
    r = await klien.delete(f"/api/expense-bills/{bid}/attachments/{att}", headers=h)
    assert r.status_code == 200, r.text
    await db.vendor_bills.update_one({"id": bid}, {"$set": {"status": "pending_approval"}})
    try:
        r = await klien.patch(f"/api/expense-bills/{bid}", headers=h, json=_isi(siap["vid"], inv="INV-T5-1"))
        assert r.status_code == 409 and "hanya draf" in r.text, r.text
        r = await klien.post(f"/api/expense-bills/{bid}/attachments", headers=h, files={"file": ("n.png", png, "image/png")})
        assert r.status_code == 409, r.text
    finally:
        await db.vendor_bills.update_one({"id": bid}, {"$set": {"status": "draft"}})


async def test_G4C_T5_tiga_peran_baku(klien, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong, siap):
    h = await sesi(await akun(await peran_tanpa_acuan({"expense_bill": ["view", "create"]}, label="Buat Tagihan Biaya")))
    r = await klien.post("/api/expense-bills", headers=h, json=_isi(siap["vid"], mode="non_ppn", ppn=0))
    assert r.status_code == 200, r.text
    assert (await klien.get(f"/api/expense-bills/{r.json()['id']}", headers=h)).status_code == 200
    for hh in (await sesi(await akun(await peran_manajer_kosong())), await sesi(await akun("md"))):   # + uji preset MD
        assert (await klien.post("/api/expense-bills", headers=hh, json=_isi(siap["vid"]))).status_code == 403
        assert (await klien.get(f"/api/expense-bills/{r.json()['id']}", headers=hh)).status_code == 403
        assert (await klien.get("/api/expense-bills/meta", headers=hh)).status_code == 403


async def test_G4C_T5_U9_kampanye_vendor_non_produk(klien, kepala_admin, db, siap):
    from services import marketing_cost_service as mcs
    camp = {"id": "camp_t5", "name": "Kampanye T5", "entity_id": KSC}
    b = await mcs.create_campaign_bill(camp, {"amount": 100000, "description": "Iklan media sosial",
                                              "supplier_id": siap["vid"], "expense_account_code": "6-4700"},
                                       {"id": "u", "name": "Uji"})
    assert b["ap_ledger"] == "biaya"
    camp2 = {"id": "camp_t5b", "name": "Kampanye T5 Kanda", "entity_id": "ent_uji_mati"}
    await db.business_entities.insert_one({"id": "ent_uji_mati", "name": "PT Mati", "short_name": "MATI"})
    b2 = await mcs.create_campaign_bill(camp2, {"amount": 100000, "description": "Iklan cetak",
                                                "supplier_id": siap["vid"], "expense_account_code": "6-4700"},
                                        {"id": "u", "name": "Uji"})
    assert b2["ap_ledger"] == "usaha"   # PT yang belum menyalakan tagihan biaya: Hutang Usaha seperti dulu
    b3 = await mcs.create_campaign_bill(camp, {"amount": 100000, "description": "Iklan radio",
                                               "supplier_id": "sup_t5_kain", "expense_account_code": "6-4700"},
                                        {"id": "u", "name": "Uji"})
    assert b3["ap_ledger"] == "usaha"   # vendor produk
