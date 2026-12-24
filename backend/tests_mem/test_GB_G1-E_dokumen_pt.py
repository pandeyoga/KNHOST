"""G1-E — pemeriksaan badan usaha di setiap pengambilan dokumen lewat id (baca dan ubah).

Daftar sudah lama disaring per badan usaha; aturan yang sama kini berlaku saat dokumennya dibuka atau ditindak lewat id:
akun yang hanya ditugaskan di PT Sukacita mendapat 404 untuk dokumen CV Kanda dan dokumennya tidak berubah.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
IZIN = {"nominal": ["harga_jual", "harga_pokok"], "accounting": ["view", "manage", "reopen"], "supplier_contract": ["view", "create", "update", "delete"], "supplier_item": ["view", "create", "update", "delete"],
        "process_recipe": ["view", "create", "update", "delete"],
        "purchase_requisition": ["view", "create", "update", "approve", "reject"], "purchase_order": ["view", "create", "update", "approve"],
        "supplier": ["view", "update", "create", "delete"], "inventory": ["view", "pegging", "update"], "product": ["view"],
        "order": ["view", "create", "update", "approve", "delete"], "contra_bon": ["view"], "makloon_order": ["view", "create"]}


def _doc(koleksi: str, ent: str, **kw) -> dict:
    return {"id": f"{koleksi}_{ent}", "entity_id": ent, "status": "draft", "name": f"Uji {ent}", "number": f"NO-{ent}",
            "created_at": now_iso(), "updated_at": now_iso(), **kw}


@pytest.fixture(scope="module")
async def uji(db, akun, sesi, peran_tanpa_acuan):
    for ent in (KSC, KANDA):
        await db.supplier_contracts.insert_one(_doc("kontrak", ent, supplier_id="s", items=[], contract_number=f"K-{ent}"))
        await db.supplier_items.insert_one(_doc("barang", ent, supplier_id="s", supplier_sku=f"A-{ent}", supplier_name="S"))
        await db.process_recipes.insert_one(_doc("resep", ent, process_type="tenun"))
        await db.purchase_requisitions.insert_one(_doc("pr", ent, items=[], lines=[]))
        await db.purchase_orders.insert_one(_doc("po", ent, po_number=f"PO-{ent}", items=[]))
        await db.period_closings.insert_one({**_doc("tutup", ent, period_key="2024-01"), "status": "closed"})
        await db.supplier_price_lists.insert_one(_doc("harga", ent, supplier_id="s", product_id="p", price=1000))
        await db.special_orders.insert_one(_doc("od", ent, customer_id="", items=[]))
        await db.bank_statement_lines.insert_one(_doc("mutasi", ent, amount=5000))
        await db.inventory_rolls.insert_one({**_doc("roll", ent, roll_no=f"RL-{ent}", product_id="p", length_remaining=5,
                                                    earmark={"order_id": "x"}), "owner_entity_id": ent, "status": "available"})
    satu = await akun(await peran_tanpa_acuan(IZIN, label="G1E Satu PT"))
    dua = await akun("admin", entitas=(KSC, KANDA))
    return {"satu": await sesi(satu), "dua": await sesi(dua)}


BACA = ["/api/supplier-contracts/kontrak_{e}", "/api/supplier-items/barang_{e}", "/api/purchase-requisitions/pr_{e}",
        "/api/contra-bons/bank-line-candidates/mutasi_{e}"]


@pytest.mark.parametrize("pola", BACA)
async def test_baca_lewat_id(klien, uji, pola):
    assert (await klien.get(pola.format(e=KSC), headers=uji["satu"])).status_code == 200
    assert (await klien.get(pola.format(e=KANDA), headers=uji["satu"])).status_code == 404
    assert (await klien.get(pola.format(e=KANDA), headers=uji["dua"])).status_code == 200, "akun dua PT tetap membuka"


UBAH = [
    ("PATCH", "/api/supplier-contracts/{i}", {"notes": "x", "data": {"notes": "x"}}, "supplier_contracts", "kontrak"),
    ("DELETE", "/api/supplier-contracts/{i}", None, "supplier_contracts", "kontrak"),
    ("PATCH", "/api/supplier-items/{i}", {"notes": "x", "data": {"notes": "x"}}, "supplier_items", "barang"),
    ("DELETE", "/api/supplier-items/{i}", None, "supplier_items", "barang"),
    ("PATCH", "/api/process-recipes/{i}", {"data": {"name": "x"}}, "process_recipes", "resep"),
    ("DELETE", "/api/process-recipes/{i}", None, "process_recipes", "resep"),
    ("PATCH", "/api/supplier-price-list/{i}", {"data": {"price": 1}}, "supplier_price_lists", "harga"),
    ("DELETE", "/api/supplier-price-list/{i}", None, "supplier_price_lists", "harga"),
    ("POST", "/api/purchase-requisitions/{i}/submit", {}, "purchase_requisitions", "pr"),
    ("POST", "/api/purchase-requisitions/{i}/approve", {}, "purchase_requisitions", "pr"),
    ("POST", "/api/purchase-requisitions/{i}/reject", {}, "purchase_requisitions", "pr"),
    ("POST", "/api/purchase-requisitions/{i}/cancel", {}, "purchase_requisitions", "pr"),
    ("POST", "/api/purchase-orders/{i}/cancel", {}, "purchase_orders", "po"),
    ("POST", "/api/purchase-orders/{i}/close-contract", {"reason": "Uji tutup"}, "purchase_orders", "po"),
    ("POST", "/api/purchase-orders/{i}/call-off", {"items": [{"product_id": "p", "quantity": 1}]}, "purchase_orders", "po"),
    ("POST", "/api/finance/closing/{i}/reclose", {}, "period_closings", "tutup"),
    ("POST", "/api/finance/closing/{i}/reopen", {}, "period_closings", "tutup"),
    ("POST", "/api/purchase-orders/{i}/close", {"reason": "uji pagar"}, "purchase_orders", "po"),
    ("DELETE", "/api/inventory/rolls/{i}/earmark", None, "inventory_rolls", "roll"),
    ("POST", "/api/special-orders/{i}/approve", {}, "special_orders", "od"),
    ("POST", "/api/special-orders/{i}/reject", {"reason": "uji pagar", "notes": "uji"}, "special_orders", "od"),
    ("DELETE", "/api/special-orders/{i}", None, "special_orders", "od"),
]


@pytest.mark.parametrize("metode,pola,badan,koleksi,awal", UBAH)
async def test_ubah_lewat_id(klien, uji, db, metode, pola, badan, koleksi, awal):
    i = f"{awal}_{KANDA}"
    sebelum = await db[koleksi].find_one({"id": i}, {"_id": 0})
    assert sebelum
    r = await klien.request(metode, pola.format(i=i), headers=uji["satu"], **({"json": badan} if badan is not None else {}))
    assert r.status_code == 404, f"{r.status_code} {r.text[:300]}"
    assert await db[koleksi].find_one({"id": i}, {"_id": 0}) == sebelum, "dokumen badan usaha lain berubah"


async def test_buat_atas_nama_pt_lain_ditolak(klien, uji, db):
    r = await klien.post("/api/supplier-contracts", headers=uji["satu"],
                         json={"supplier_id": "s", "entity_id": KANDA, "items": [], "data": {"entity_id": KANDA}})
    assert r.status_code in (400, 403, 422), r.text[:300]
    assert await db.supplier_contracts.count_documents({"entity_id": KANDA}) == 1
    r = await klien.post("/api/process-recipes", headers=uji["satu"], json={"name": "Resep titipan", "entity_id": KANDA})
    assert r.status_code == 403, r.text[:300]
    for ent, simpan in ((KSC, KSC), ("", KSC)):
        r = await klien.post("/api/process-recipes", headers=uji["satu"], json={"name": "Resep sah", "entity_id": ent})
        assert r.status_code == 200 and r.json()["entity_id"] == simpan, r.text[:300]


async def test_baris_milik_semua_pt_tetap_terbuka(klien, uji, db):
    """Resep proses lama bertanda "all" (berlaku semua badan usaha) tetap bisa disunting dari badan usaha mana pun."""
    await db.process_recipes.insert_one(_doc("resep", "all", process_type="tenun"))
    r = await klien.patch("/api/process-recipes/resep_all", headers=uji["satu"], json={"data": {"notes": "bersama"}})
    assert r.status_code == 200, r.text[:300]


async def test_karyawan_tanpa_izin_data_pribadi(klien, akun, sesi, peran_tanpa_acuan, db):
    """DP-04 — jawaban sesudah mengubah karyawan mengikuti aturan rinciannya: gaji & rekening butuh `hr.view_pii`."""
    from services import hr_service
    await db.hr_employees.insert_one({"id": "emp_g1e", "entity_id": KSC, "full_name": "Uji", "name": "Uji", "status": "active",
                                      "base_salary": 7_654_321, "bank_account": "1234509876", "bank_account_no": "1234509876",
                                      "npwp": "998877665544332", "created_at": now_iso()})
    h = await sesi(await akun(await peran_tanpa_acuan({"hr": ["view", "update"]}, label="G1E HR tanpa data pribadi")))
    r = await klien.patch("/api/hr/employees/emp_g1e", headers=h, json={"data": {"phone": "0812"}})
    assert r.status_code == 200, r.text[:300]
    j = r.json()
    rahasia = {k: j[k] for k in hr_service.PII_FIELDS if k in j}
    asli = await db.hr_employees.find_one({"id": "emp_g1e"}, {"_id": 0})
    assert all(j.get(k) != asli.get(k) for k in rahasia if asli.get(k)), rahasia
