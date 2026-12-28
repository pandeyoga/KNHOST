"""PP-12 — nilai retur dihitung dari yang SUDAH DIBUKUKAN: retur lain yang masih draf, menunggu, ditolak pemasok, atau diurungkan tidak
memakan tagihannya. Tagihan yang melebihi barangnya tidak bisa disetujui berapa kali pun ditekan. Dua orang bersamaan dan server mati di
tengah, di MongoDB asli: `scripts/uji_mati/retur_tagihan.py`."""
import asyncio

import pytest

from pembantu_pp12 import HUTANG, KSC, dunia, po, uid
from test_GB_PP12_tagihan_po import tagih
from test_PK28_gr_ir import bahan, buat_po, sisa_po, terima, tagih as tagih_po  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(klien, db, akun, sesi, kepala_admin):
    return await dunia(klien, db, akun, sesi, kepala_admin)


async def _hutang(db, po_id):
    """Saldo kredit Hutang Usaha dari semua jurnal PO ini."""
    ids = [po_id] + [x["id"] for k in ("vendor_bills", "purchase_returns") async for x in db[k].find({"po_id": po_id}, {"_id": 0, "id": 1})]
    baris = [ln async for je in db.journal_entries.find({"source_id": {"$in": ids}, "status": {"$ne": "void"}}) for ln in je["lines"] if ln["account_code"] == HUTANG]
    return round(sum(float(ln.get("credit") or 0) - float(ln.get("debit") or 0) for ln in baris), 2)


@pytest.fixture
async def ditagih(klien, kepala_admin, db, bahan):  # noqa: F811
    """PO 100 m @ 10.000 + PPN 11 %, diterima dan ditagih seluruhnya: hutang 1.110.000, Barang Belum Ditagih 0."""
    p = await buat_po(db, bahan, ppn=True)
    await terima(klien, kepala_admin, db, bahan, p, 100)
    r = await tagih_po(klien, bahan, p, 100, 10_000, setujui=kepala_admin)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    roll = await db.inventory_rolls.find_one({"po_id": p["id"]}, {"_id": 0, "id": 1})
    return p, roll["id"]


async def _buat(klien, bahan, p, roll, qty, *, ajukan=True, lain=()):  # noqa: F811
    r = await klien.post("/api/purchase-returns", headers=bahan["h_buat"], json={
        "po_id": p["id"], "warehouse_id": bahan["wid"], "submit_now": ajukan, "reason": "cacat",
        "items": [{"product_id": bahan["pid"], "quantity": qty, "unit": "meter", "roll_ids": [roll], "condition": "damaged"}, *lain]})
    assert r.status_code == 200, r.text
    return r.json()


async def _setujui(klien, h, x):
    return await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=h, json={})


# ── yang belum dibukukan tidak dihitung ──────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ajukan", [False, True])
@pytest.mark.parametrize("qty,sisa", [(100, 0), (60, 444_000)])
async def test_retur_lain_yang_belum_dibukukan_tidak_memakan_tagihannya(klien, kepala_admin, db, bahan, ditagih, ajukan, qty, sisa):  # noqa: F811
    p, roll = ditagih
    await _buat(klien, bahan, p, roll, qty, ajukan=ajukan)              # dibiarkan
    b = await _buat(klien, bahan, p, roll, qty)
    r = await _setujui(klien, kepala_admin, b)
    assert r.status_code == 200, r.text
    assert (await _hutang(db, p["id"]), await sisa_po(p["id"])) == (sisa, 0)
    assert (b["grand_total"], r.json()["grand_total"]) == (qty * 11_100, qty * 11_100)


@pytest.mark.parametrize("keadaan", [
    {"status": "approved", "supplier_flow": True, "supplier_status": "goods_back"},          # ditolak pemasok, barangnya sudah kembali
    {"status": "approved", "supplier_flow": True, "supplier_status": "shipped_supplier"},    # masih di jalan
    {"status": "pending_approval", "source": "qc_reject", "stock_adjusted": True},           # tolak QC: barangnya keluar, returnya belum disetujui
    {"status": "cancelled", "reversed": True, "ap_basis": "hutang"},
    {"status": "approved", "stock_adjusted": True, "ap_basis": "hutang", "supplier_status": "accepted_supplier", "batal_gl_status": "posted"},   # sedang dibatalkan
])
async def test_retur_yang_tidak_jadi_atau_belum_jadi_tidak_dihitung(klien, kepala_admin, db, bahan, ditagih, keadaan):  # noqa: F811
    from services.vendor_bill_service import returned_unbilled_map
    p, roll = ditagih
    await db.purchase_returns.insert_one({
        "id": uid("pret"), "number": uid("PRET"), "po_id": p["id"], "entity_id": KSC, "total_amount": 600_000, "ppn_amount": 66_000, "grand_total": 666_000, **keadaan,
        "items": [{"product_id": bahan["pid"], "quantity": 100, "unit": "meter", "subtotal": 600_000, "qty_belum_ditagih": 40}]})
    assert await returned_unbilled_map(p["id"]) == {}
    r = await _setujui(klien, kepala_admin, await _buat(klien, bahan, p, roll, 100))
    assert r.status_code == 200 and r.json()["grand_total"] == 1_110_000, r.text
    assert (await _hutang(db, p["id"]), await sisa_po(p["id"])) == (0, 0)


async def test_retur_yang_sudah_dibukukan_tetap_dihitung(klien, kepala_admin, db, bahan, ditagih):  # noqa: F811
    p, roll = ditagih
    for qty in (33.33, 66.67):
        r = await _setujui(klien, kepala_admin, await _buat(klien, bahan, p, roll, qty))
        assert r.status_code == 200, r.text
    assert (await _hutang(db, p["id"]), await sisa_po(p["id"])) == (0, 0)


async def test_retur_yang_batal_di_tengah_tidak_meninggalkan_bekas(klien, kepala_admin, db, bahan, ditagih):  # noqa: F811
    """Barang keduanya tidak cukup: potongan roll barang pertama dikembalikan (`potongan_diurungkan`), dan retur berikutnya tetap sebesar tagihannya."""
    p, roll = ditagih
    a = await _buat(klien, bahan, p, roll, 60, lain=[{"product_id": bahan["pid"], "quantity": 90, "unit": "meter"}])
    r = await _setujui(klien, kepala_admin, a)
    assert r.status_code == 400, r.text
    induk = await db.inventory_rolls.find_one({"id": roll}, {"_id": 0})
    assert induk["length_remaining"] == 100 and induk.get("potongan_diurungkan"), induk
    r = await _setujui(klien, kepala_admin, await _buat(klien, bahan, p, roll, 100))
    assert r.status_code == 200, r.text
    assert (await _hutang(db, p["id"]), await sisa_po(p["id"])) == (0, 0)


async def test_retur_lama_yang_menunggu_tidak_melebihi_tagihannya(klien, kepala_admin, db, bahan, ditagih):  # noqa: F811
    """Dibuat sebelum aturan ini, dengan harga PO sebelum diskon dan PPN di atasnya: saat dibukukan paling banyak sebesar tagihannya."""
    p, roll = ditagih
    x = await _buat(klien, bahan, p, roll, 100)
    await db.purchase_returns.update_one({"id": x["id"]}, {"$unset": {"tagihan_dasar": "", "belum_ditagih": "", "nilai_belum_ditagih": ""}, "$set": {
        "items.0.price": 12_000, "items.0.subtotal": 1_200_000, "total_amount": 1_200_000, "ppn_amount": 132_000, "grand_total": 1_332_000}})
    r = await _setujui(klien, kepala_admin, x)
    assert r.status_code == 200 and r.json()["grand_total"] == 1_110_000, r.text
    assert (await _hutang(db, p["id"]), await sisa_po(p["id"])) == (0, 0)


async def test_rincian_retur_yang_menunggu_menampilkan_nilai_terbarunya(klien, kepala_admin, db, bahan):  # noqa: F811
    """Yang dilihat penyetuju = yang akan dibukukan (A18), juga bila tagihannya lahir sesudah returnya dibuat."""
    p = await buat_po(db, bahan, ppn=True)
    await terima(klien, kepala_admin, db, bahan, p, 100)
    roll = (await db.inventory_rolls.find_one({"po_id": p["id"]}, {"_id": 0, "id": 1}))["id"]
    x = await _buat(klien, bahan, p, roll, 100)
    assert (x["belum_ditagih"], x["grand_total"]) == (True, 1_110_000)
    assert (await tagih_po(klien, bahan, p, 100, 9_700, setujui=kepala_admin)).status_code == 200
    y = (await klien.get(f"/api/purchase-returns/{x['id']}", headers=kepala_admin)).json()
    assert (y["belum_ditagih"], y["grand_total"]) == (False, 1_076_700)
    assert (await _setujui(klien, kepala_admin, x)).json()["grand_total"] == 1_076_700


# ── kunci PO ─────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("aksi", ["setujui", "batalkan"])
async def test_po_yang_sedang_dipakai_menahan_retur_tanpa_mengubah_apa_pun(klien, kepala_admin, db, bahan, ditagih, aksi, monkeypatch):  # noqa: F811
    from services import atomic_claim as saga
    monkeypatch.setattr(saga, "JEDA_TUNGGU", (0.01,))
    p, roll = ditagih
    x = await _buat(klien, bahan, p, roll, 100)
    if aksi == "batalkan":
        assert (await _setujui(klien, kepala_admin, x)).status_code == 200
    jalan = {"setujui": "approve", "batalkan": "reverse"}[aksi]
    lama = await db.purchase_returns.find_one({"id": x["id"]}, {"_id": 0})
    await saga.claim("purchase_orders", p["id"], "vendor_bill_create", actor="Orang lain")
    try:
        r = await klien.post(f"/api/purchase-returns/{x['id']}/{jalan}", headers=kepala_admin, json={"reason": "salah"})
        assert r.status_code == 409 and "Orang lain" in r.text, r.text
        assert await db.purchase_returns.find_one({"id": x["id"]}, {"_id": 0}) == lama
        assert (await db.inventory_rolls.find_one({"id": roll}))["status"] == ("quarantine" if aksi == "setujui" else "returned_supplier")
    finally:
        await saga.release("purchase_orders", p["id"])
    r = await klien.post(f"/api/purchase-returns/{x['id']}/{jalan}", headers=kepala_admin, json={"reason": "salah"})
    assert r.status_code == 200, r.text
    assert "saga_lock" not in await db.purchase_orders.find_one({"id": p["id"]})


# ── tagihan yang melebihi barangnya ──────────────────────────────────────────────────────────────────────────────────
async def _menunggu(d, p, qty, harga=20_000):
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": qty, "price": harga}])
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    return r.json()["id"]


async def _sudah_diretur(d, p, qty):
    await d["db"].purchase_returns.insert_one({"id": uid("pret"), "number": uid("PRET"), "po_id": p["id"], "entity_id": KSC, "status": "approved", "stock_adjusted": True,
                                               "ap_basis": "gr_ir", "items": [{"product_id": d["pid"], "quantity": qty, "unit": "meter"}]})


@pytest.mark.parametrize("kali", [2, 3])
async def test_tagihan_melebihi_barang_ditolak_setiap_kali_ditekan(d, db, kali):
    p = await po(d, qty=100)
    bid = await _menunggu(d, p, 100)
    await _sudah_diretur(d, p, 10)
    for _ in range(kali):
        r = await d["klien"].post(f"/api/vendor-bills/{bid}/approve", headers=d["b"], json={})
        assert r.status_code == 400 and "melebihi sisa yang boleh ditagih 90" in r.json()["detail"], r.text
    assert (await db.vendor_bills.find_one({"id": bid}))["status"] == "pending_approval"
    assert not await db.journal_entries.count_documents({"source_id": bid})


async def test_draf_melebihi_barang_ditolak_setiap_kali_dikirim(d, db):
    """Kirim juga menyimpan hasil pencocokannya; tekanan berikutnya tetap dihitung lagi."""
    p = await po(d, qty=100)
    r = await tagih(d, p, submit_now=False)
    assert r.status_code == 200 and r.json()["status"] == "draft", r.text
    await _sudah_diretur(d, p, 10)
    for _ in range(3):
        x = await d["klien"].post(f"/api/vendor-bills/{r.json()['id']}/submit", headers=d["b"], json={})
        assert x.status_code == 400, x.text
    assert (await db.vendor_bills.find_one({"id": r.json()["id"]}))["status"] == "draft"


async def test_tagihan_menunggu_tidak_menahan_kontrabon_tagihan_lain(d, db):
    """Yang sudah menjadi hutang dinilai terhadap tagihan lain yang juga sudah menjadi hutang, bukan yang masih menunggu."""
    from services.contra_bon_service import _bill_match, policy
    p = await po(d, qty=100)
    a = (await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 60}])).json()
    await _menunggu(d, p, 40)
    await _sudah_diretur(d, p, 40)
    assert (await _bill_match(await db.vendor_bills.find_one({"id": a["id"]}, {"_id": 0}), await policy(KSC)))["exceptions"] == []


async def test_tagihan_melebihi_barang_ditekan_dua_orang_bersamaan(d, db):
    p = await po(d, qty=100)
    bid = await _menunggu(d, p, 100)
    await _sudah_diretur(d, p, 10)
    rs = await asyncio.gather(*(d["klien"].post(f"/api/vendor-bills/{bid}/approve", headers=d["b"], json={}) for _ in range(4)))
    assert {r.status_code for r in rs} <= {400, 409}, [r.text for r in rs]
    assert not await db.journal_entries.count_documents({"source_id": bid})


async def test_dua_tagihan_menunggu_tidak_saling_mengunci(d, db):
    """60 dan 40 menunggu, 40 diretur: yang disetujui lebih dulu dan masih cukup barangnya boleh menjadi hutang; yang kedua melebihi."""
    p = await po(d, qty=100)
    a, b = await _menunggu(d, p, 60), await _menunggu(d, p, 40)
    await _sudah_diretur(d, p, 40)
    kode = []
    for bid in (a, a, b, b):
        r = await d["klien"].post(f"/api/vendor-bills/{bid}/approve", headers=d["b"], json={})
        kode.append(r.status_code)
    assert kode[1] in (200, 409) and kode[2:] == [400, 400], kode
    assert [x["status"] for x in [await db.vendor_bills.find_one({"id": i}) for i in (a, b)]] == ["posted", "pending_approval"]


# ── batas selisih per PO ─────────────────────────────────────────────────────────────────────────────────────────────
async def test_beda_beberapa_sen_tidak_menunggu_walau_selisih_po_sudah_di_batasnya(d):
    p = await po(d, qty=1_000, harga=100_000)
    for _ in range(4):                                                                                   # 4 × 250.000 = tepat 1.000.000
        r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 50, "price": 105_000}])
        assert r.json()["status"] == "posted", r.text
    for harga, hasil in ((100_000.02, "posted"), (100_001, "pending_approval")):                          # beda Rp 1 dan Rp 50
        r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 50, "price": harga}])
        assert r.status_code == 200 and r.json()["status"] == hasil, r.text
