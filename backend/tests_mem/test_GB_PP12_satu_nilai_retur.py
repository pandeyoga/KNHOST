"""PP-12 bersama PP-07 — satu hitungan nilai retur beli: tagihannya, PO bila belum ditagih, baru sumber harga lain. Ongkos masuk menambah nilai
buku rollnya dan tidak ditagihkan ke pemasok; barang yang memang tidak dibayar bernilai 0; yang belum diketahui menunggu diisi."""
import pytest

from pembantu_pp12 import KSC, dunia, po, uid
from test_GB_PP12_retur_dibukukan import _saldo
from test_GB_PP12_tagihan_po import tagih
from test_PK28_gr_ir import bahan, sisa_po  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(klien, db, akun, sesi, kepala_admin):
    return await dunia(klien, db, akun, sesi, kepala_admin)


async def _roll(d, p, *, biaya=100_000.0, ongkos=20_000.0, panjang=100.0, status="available", pid="", **lain):
    """Roll sesudah alokasi ongkos masuk (`landed_cost_service`): biaya belinya tetap di `base_unit_cost`."""
    r = {"id": uid("roll"), "roll_no": uid("R"), "product_id": pid or d["pid"], "status": status, "length_initial": panjang, "length_remaining": panjang,
         "unit_cost": biaya + ongkos, "base_unit_cost": biaya, "landed_cost_total": ongkos * panjang, "unit": "meter", "owner_entity_id": KSC, "entity_id": KSC,
         "warehouse_id": d["wid"], "supplier_id": d["sup"], **({"po_id": p["id"], "acquired": {"via": "po", "ref_id": p["id"]}} if p else {}), **lain}
    await d["db"].inventory_rolls.insert_one(dict(r))
    return r


async def _retur(d, p, qty, roll=None, **baris):
    r = await d["klien"].post("/api/purchase-returns", headers=d["a"], json={
        **({"po_id": p["id"]} if p else {"supplier_id": d["sup"], "entity_id": KSC}), "warehouse_id": d["wid"], "submit_now": True, "reason": "cacat",
        "items": [{"product_id": d["pid"], "quantity": qty, "unit": "meter", "condition": "damaged", **({"roll_ids": [roll["id"]]} if roll else {}), **baris}]})
    assert r.status_code == 200, r.text
    return r.json()


async def _setujui(d, x, **isi):
    return await d["klien"].post(f"/api/purchase-returns/{x['id']}/approve", headers=d["b"], json=isi)


async def _jurnal(d, x):
    je = await d["db"].journal_entries.find_one({"source_type": "purchase_return", "source_id": x["id"], "status": {"$ne": "void"}}, {"_id": 0})
    out = {}
    for ln in je["lines"]:
        out[ln["account_code"]] = round(out.get(ln["account_code"], 0) + float(ln.get("debit") or 0) - float(ln.get("credit") or 0), 2)
    return out


# ── ongkos masuk ─────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ditagih", [False, True])
@pytest.mark.parametrize("cara", ["manual", "qc", "terusan retur jual"])
async def test_ongkos_masuk_tidak_ditagihkan_ke_pemasok(d, db, bahan, cara, ditagih):  # noqa: F811
    """PO 100.000 + PPN, biaya roll 120.000 sesudah ongkos kirim: 10 yang diretur = 1.110.000, bukan 1.332.000. Selisih 200.000 ke akun
    selisih nilai buku retur."""
    from test_PK28_gr_ir import AKUN
    from services import gl_mapping_service as glm
    from services.gl_service import PURCHASE_RETURN_VARIANCE_KEY as KUNCI
    from pembantu import AKTOR_UJI
    p = await po(d, qty=100, harga=100_000)
    if ditagih:
        assert (await tagih(d, p)).json()["status"] == "posted"
    r = await _roll(d, p, panjang=10.0, status="quarantine" if cara == "terusan retur jual" else "available")
    if cara == "manual":
        x = await _retur(d, p, 10, r)
    elif cara == "qc":
        from services.qc_service import _create_qc_return
        x = await _create_qc_return({"id": uid("tsk"), "product_id": d["pid"], "po_id": p["id"], "warehouse_id": d["wid"], "unit": "meter"}, p, 10, "sobek", "Uji", qrolls=[r])
    else:
        from services.purchase_return_service import create_from_sales_return
        sr = uid("sr")
        await db.sales_returns.insert_one({"id": sr, "number": sr, "entity_id": KSC, "status": "settled", "items": []})
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"return_id": sr, "origin_type": "return", "origin": {"po_id": p["id"], "supplier_id": d["sup"]}}})
        x = await create_from_sales_return(sr, "Uji", supplier_id=d["sup"])
    assert (x["total_amount"], x["ppn_amount"], x["grand_total"]) == (1_000_000, 110_000, 1_110_000), x
    if cara != "manual":
        return
    await glm.set_mapping(KUNCI, KSC, AKUN, "uji selisih retur", AKTOR_UJI)
    try:
        assert (await _setujui(d, x)).status_code == 200
    finally:
        await glm.reset_mapping(KUNCI, KSC, "uji selesai", AKTOR_UJI)
    assert await _jurnal(d, x) == ({"2-1100": 1_110_000, "1-1500": -110_000, "1-1300": -1_200_000, AKUN: 200_000} if ditagih else
                                   {"2-1150": 1_000_000, "1-1300": -1_200_000, AKUN: 200_000})


async def test_ongkos_masuk_tidak_ditagihkan_di_retur_tanpa_po(d):
    x = await _retur(d, None, 10, await _roll(d, None, panjang=10.0))
    assert (x["items"][0]["price"], x["items"][0]["price_source"], x["grand_total"]) == (100_000, "roll", 1_000_000)


async def test_roll_yang_nilainya_hanya_ongkos_masuk_bukan_harga_beli(d):
    """Biaya belinya belum diketahui: ongkos kirimnya saja bukan harga barang."""
    lain = uid("prd")
    await d["db"].products.insert_one({"id": lain, "sku": lain.upper(), "name": "Belum pernah dibeli", "base_unit": "meter", "price": 0, "status": "active"})
    x = await _retur(d, None, 10, await _roll(d, None, biaya=0.0, panjang=10.0, pid=lain), product_id=lain)
    assert x["harga_belum_diisi"] is True and x["grand_total"] is None


# ── yang ditampilkan di form = yang disimpan ─────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ditagih", [False, True])
async def test_harga_di_form_sama_dengan_yang_disimpan(d, ditagih):
    p = await po(d, qty=100, harga=100_000, diskon=10)
    if ditagih:   # difaktur sedikit lebih murah dari PO-nya
        r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100, "price": 99_500}])
        assert r.json()["status"] == "posted", r.text
    r = await _roll(d, p)
    j = (await d["klien"].get("/api/purchase-returns/price", headers=d["a"], params={"product_id": d["pid"], "po_id": p["id"], "roll_ids": r["id"], "supplier_id": d["sup"]})).json()
    x = await _retur(d, p, 40, r)
    assert (j["price"], j["source"]) == (x["items"][0]["price"], x["items"][0]["price_source"]) == ((89_550, "tagihan") if ditagih else (90_000, "po"))
    assert x["items"][0]["price_ref"] and x["items"][0]["price_ref"] in j["note"]


async def test_harga_lebih_rendah_yang_diketik_berlaku_juga_dengan_roll(d):
    p = await po(d, qty=100, harga=100_000)
    assert (await tagih(d, p)).json()["status"] == "posted"
    x = await _retur(d, p, 10, await _roll(d, p), price=80_000)
    assert (x["items"][0]["price"], x["items"][0]["price_source"], x["grand_total"]) == (80_000, "manual", 888_000)
    y = await _retur(d, p, 10, await _roll(d, p), price=130_000)   # tidak pernah lebih tinggi dari tagihannya
    assert (y["items"][0]["price"], y["items"][0]["price_source"], y["grand_total"]) == (100_000, "tagihan", 1_110_000)


# ── gratis ≠ belum diketahui ─────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("isi", [{"diskon": 100, "harga": 100_000}, {"harga": 0}])
async def test_barang_gratis_di_po_nya_bernilai_nol_dan_bisa_disetujui(d, db, isi):
    p = await po(d, qty=100, **isi)
    x = await _retur(d, p, 10, await _roll(d, p, biaya=0.0, ongkos=0.0))
    assert (x["harga_belum_diisi"], x["grand_total"], x["items"][0]["price"]) == (False, 0, 0)
    r = await _setujui(d, x)
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json().get("gl_status") != "failed", r.text
    assert await sisa_po(p["id"]) == 0


@pytest.mark.parametrize("cara", ["manual", "manual tanpa roll", "qc", "terusan retur jual"])
async def test_barang_gratis_tetap_nol_walau_pernah_dibeli_dengan_harga(d, db, bahan, cara):  # noqa: F811
    """PO 0, pernah dibeli 70.000 dan rollnya bernilai 70.000: returnya Rp 0, bukan 700.000. Nilai buku rollnya keluar ke akun selisih nilai buku."""
    from pembantu import AKTOR_UJI
    from services import gl_mapping_service as glm
    from services.gl_service import PURCHASE_RETURN_VARIANCE_KEY as KUNCI
    from test_PK28_gr_ir import AKUN
    await po(d, qty=100, harga=70_000)
    p = await po(d, qty=100, harga=0)
    r = await _roll(d, p, biaya=70_000.0, ongkos=0.0, panjang=10.0, status="quarantine" if cara == "terusan retur jual" else "available")
    if cara.startswith("manual"):
        x = await _retur(d, p, 10, None if "tanpa" in cara else r)
    elif cara == "qc":
        from services.qc_service import _create_qc_return
        x = await _create_qc_return({"id": uid("tsk"), "product_id": d["pid"], "po_id": p["id"], "warehouse_id": d["wid"], "unit": "meter"}, p, 10, "sobek", "Uji", qrolls=[r])
    else:
        from services.purchase_return_service import create_from_sales_return
        sr = uid("sr")
        await db.sales_returns.insert_one({"id": sr, "number": sr, "entity_id": KSC, "status": "settled", "items": []})
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"return_id": sr, "origin_type": "return", "origin": {"po_id": p["id"], "supplier_id": d["sup"]}}})
        x = await create_from_sales_return(sr, "Uji", supplier_id=d["sup"])
    assert (x["harga_belum_diisi"], x["total_amount"], x["grand_total"], x["items"][0]["price"]) == (False, 0, 0, 0), x
    if cara != "manual":
        return
    j = (await d["klien"].get("/api/purchase-returns/price", headers=d["a"], params={"product_id": d["pid"], "po_id": p["id"], "supplier_id": d["sup"]})).json()
    assert j["price"] == 0 and "Rp 0" in j["note"], j
    await glm.set_mapping(KUNCI, KSC, AKUN, "uji selisih retur", AKTOR_UJI)
    try:
        assert (await _setujui(d, x)).status_code == 200
    finally:
        await glm.reset_mapping(KUNCI, KSC, "uji selesai", AKTOR_UJI)
    assert await _jurnal(d, x) == {"1-1300": -700_000, AKUN: 700_000}


async def test_barang_gratis_yang_ternyata_ditagih_mengikuti_fakturnya(d):
    """PO-nya berharga 0, fakturnya tidak (disetujui orang lain): retur yang masih menunggu kini memotong yang ditagih."""
    p = await po(d, qty=100, harga=0)
    x = await _retur(d, p, 10, await _roll(d, p, biaya=0.0, ongkos=0.0))
    assert x["grand_total"] == 0
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100, "price": 40_000}])
    if r.json()["status"] == "pending_approval":
        r = await d["klien"].post(f"/api/vendor-bills/{r.json()['id']}/approve", headers=d["b"], json={})
    assert r.json()["status"] == "posted", r.text
    lihat = (await d["klien"].get(f"/api/purchase-returns/{x['id']}", headers=d["b"])).json()
    assert (lihat["total_amount"], lihat["items"][0]["price_source"]) == (400_000, "tagihan")
    r = await _setujui(d, x, nilai_dilihat=lihat["grand_total"])
    assert r.status_code == 200 and r.json()["total_amount"] == 400_000, r.text


@pytest.mark.parametrize("ditagih", [False, True])
async def test_barang_di_luar_po_diisi_harganya_dan_yang_di_po_tetap(d, db, ditagih):
    """Satu retur: barang PO-nya dari tagihan atau PO, barang lain menunggu diisi. Isiannya bertahan saat tagihannya terbit sesudah itu."""
    p, lain = await po(d, qty=100, harga=100_000), uid("prd")
    await db.products.insert_one({"id": lain, "sku": lain.upper(), "name": "Di luar PO", "base_unit": "meter", "price": 0, "status": "active"})
    r = await d["klien"].post("/api/purchase-returns", headers=d["a"], json={"po_id": p["id"], "warehouse_id": d["wid"], "submit_now": True, "reason": "cacat", "items": [
        {"product_id": x, "quantity": 10, "unit": "meter", "condition": "damaged"} for x in (d["pid"], lain)]})
    x = r.json()
    assert (x["harga_belum_diisi"], x["grand_total"], x["items"][0]["subtotal"], x["items"][1]["price"]) == (True, None, 1_000_000, None), x
    r = await d["klien"].post(f"/api/purchase-returns/{x['id']}/price", headers=d["b"], json={"prices": [{"line": 1, "price": 50_000}]})
    assert r.status_code == 200 and (r.json()["total_amount"], r.json()["ppn_amount"]) == (1_500_000, 165_000), r.text
    if ditagih:
        assert (await tagih(d, p)).json()["status"] == "posted"
    kini = (await d["klien"].get(f"/api/purchase-returns/{x['id']}", headers=d["b"])).json()
    assert (kini["total_amount"], kini["ppn_amount"], kini["items"][1]["price"], kini["items"][1]["price_source"]) == (1_500_000, 165_000, 50_000, "diisi"), kini
    assert (kini["belum_ditagih"], kini["nilai_belum_ditagih"]) == (not ditagih, 0)


# ── yang disetujui = yang dilihat ────────────────────────────────────────────────────────────────────────────────────
async def test_nilainya_berubah_saat_sedang_disetujui_ditolak_dan_utuh(d, db, monkeypatch):
    """Tagihannya disahkan tepat sesudah wewenang penyetujunya diperiksa: returnya tidak dibukukan dengan nilai yang belum dilihat."""
    from services import atomic_claim as saga
    p = await po(d, qty=100, harga=100_000)
    roll = await _roll(d, p)
    x = await _retur(d, p, 10, roll)
    asli, sekali = saga.claim, []

    async def sela(koleksi, did, aksi, **kw):
        if aksi == "purchase_return_finalize_stock" and not sekali:
            sekali.append(1)
            assert (await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100, "price": 100_900}])).json()["status"] == "posted"
        return await asli(koleksi, did, aksi, **kw)
    monkeypatch.setattr(saga, "claim", sela)
    r = await _setujui(d, x)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "angka_berubah", r.text
    kini = await db.purchase_returns.find_one({"id": x["id"]})
    assert (kini["status"], kini["stock_adjusted"], "saga_lock" in kini) == ("pending_approval", False, False)
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["length_remaining"] == 100
    assert kini["total_amount"] == 1_009_000   # nilai barunya sudah tertulis, jadi terbaca di daftarnya
    r = await _setujui(d, x)
    assert r.status_code == 200 and r.json()["total_amount"] == 1_009_000, r.text
    assert await _saldo(db, p["id"], "2-1100") == round(100_900 * 100 * 1.11 - 1_009_000 * 1.11, 2)


@pytest.mark.parametrize("dilihat", [None, 1_110_000, 1_119_990])
async def test_nilai_berubah_sesudah_diajukan_dilihat_dulu(d, db, dilihat):
    """Returnya dibuat sebelum ditagih, fakturnya sedikit lebih mahal. Dari daftar (nilai lama tersimpan) ditolak 409 dan nilai barunya dimuat; yang
    membukanya di rincian sudah melihat nilai barunya, jadi sekali tekan cukup."""
    p = await po(d, qty=100, harga=100_000)
    x = await _retur(d, p, 10, await _roll(d, p))
    assert (await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100, "price": 100_900}])).json()["status"] == "posted"
    baru = (await d["klien"].get(f"/api/purchase-returns/{x['id']}", headers=d["b"])).json()["grand_total"]
    assert (x["grand_total"], baru) == (1_110_000, 1_119_990)
    r = await _setujui(d, x, **({} if dilihat is None else {"nilai_dilihat": dilihat}))
    if dilihat != baru:
        assert r.status_code == 409 and r.json()["detail"]["code"] == "angka_berubah" and "Periksa nilainya" in r.json()["detail"]["message"], r.text
        kini = await db.purchase_returns.find_one({"id": x["id"]})
        assert (kini["status"], kini["grand_total"], kini["debit_note_number"]) == ("pending_approval", baru, "")
        r = await _setujui(d, x, nilai_dilihat=baru)
    assert r.status_code == 200 and r.json()["grand_total"] == baru, r.text


async def test_pencatat_tagihan_yang_mengubah_harganya_ikut_dihitung_pengaju(d, db, monkeypatch):
    """Fakturnya mengubah nilai retur yang sedang menunggu: tercatat di riwayat harganya, dan yang mencatat faktur itu dihitung ikut mengajukan."""
    from services import dual_control as dc
    p = await po(d, qty=100, harga=100_000)
    x = await _retur(d, p, 10, await _roll(d, p))
    b = (await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100, "price": 100_900}])).json()
    pencatat = (await db.vendor_bills.find_one({"id": b["id"]}))["created_by_id"]
    dicatat = []

    async def catat(aksi, doc, user, eid, *, nominal=0.0, pengaju=()):
        dicatat.extend(pengaju)
    monkeypatch.setattr(dc, "tolak_bila_pelaku_sama", catat)
    r = await _setujui(d, x, nilai_dilihat=1_119_990)
    assert r.status_code == 200 and pencatat and pencatat in dicatat, (r.text, dicatat)
    [h] = (await db.purchase_returns.find_one({"id": x["id"]}))["harga_riwayat"]
    assert (h["by_id"], h["tagihan"], h["prices"]) == (pencatat, b["bill_number"], [{"line": 0, "price": 100_900}])
    teks = str((await d["klien"].get(f"/api/purchase-returns/{x['id']}/timeline", headers=d["b"])).json())
    assert f"Harganya mengikuti tagihan {b['bill_number']}" in teks


async def test_harga_dari_tagihan_yang_sudah_ada_bukan_pengisian_baru(d, db):
    p = await po(d, qty=100, harga=100_000)
    assert (await tagih(d, p)).json()["status"] == "posted"
    x = await _retur(d, p, 10, await _roll(d, p))
    assert (await _setujui(d, x)).status_code == 200
    assert not (await db.purchase_returns.find_one({"id": x["id"]})).get("harga_riwayat")
