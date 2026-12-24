"""G2-D bagian B — putusan bersamaan, saldo bersama, nomor pemasok, kode daftar induk, termin nonaktif, hari WIB, riwayat.

Hitungan tangan ditulis di tiap uji. Balapan sungguhan dan mutasi celup ulang dibuktikan di MongoDB asli (laporan unit)."""
from __future__ import annotations

import uuid
from datetime import date

import pytest

from core_utils import now_iso
from pembantu import hari_ini_tetap
from pembantu_bsk import produk, roll
from pembantu_plg import pelanggan

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _id(a: str) -> str:
    return f"{a}_g2d_{uuid.uuid4().hex[:8]}"


# ── 5. permintaan pembelian: putusan atas bacaan yang sudah basi ditolak ───────────────────────
async def test_putusan_kedua_atas_bacaan_lama_ditolak(db):
    from services import purchase_requisition_service as prs
    pr = {"id": _id("pr"), "number": "KSC/PR-G2D", "entity_id": KSC, "status": "pending_approval", "items": [], "created_at": now_iso()}
    await db.purchase_requisitions.insert_one(dict(pr))
    await prs._pindah_status(pr, {"status": "approved", "approved_by": "A"})
    with pytest.raises(ValueError, match="baru saja diubah orang lain"):
        await prs._pindah_status(pr, {"status": "rejected", "rejected_by": "B"})
    d = await db.purchase_requisitions.find_one({"id": pr["id"]})
    assert d["status"] == "approved" and "rejected_by" not in d


# ── 7. saldo lewat pintu bersama ────────────────────────────────────────────────────
async def test_saldo_penjual_antar_pt_dan_produksi_dari_pintu_bersama(db):
    """100 yd di gudang aktif + 40 yd di gudang nonaktif, 30 yd dicadangkan makloon: Tersedia 100 - 30 = 70. Dulu saldo mentah:
    140 di harga antar-PT dan 100 di produksi."""
    from services import interco_price_service as ips, production_service as prod
    from services.stock_availability import available_by_product
    pid, wh, mati = await produk(db, _id("Kain")), _id("wh"), _id("wh")   # bukan "Gudang Uji …": gudang data uji memang tidak dihitung
    for w, nyala, panjang in ((wh, True, 100.0), (mati, False, 40.0)):
        await db.warehouses.insert_one({"id": w, "code": w[-6:].upper(), "name": f"Gudang {w[-4:]}", "entity_id": KSC, "active": nyala, "is_active": nyala,
                                        "created_at": now_iso()})
        await roll(db, KSC, length=panjang, product_id=pid, warehouse_id=w)
        await db.inventory_balances.insert_one({"id": _id("bal"), "product_id": pid, "warehouse_id": w, "owner_entity_id": KSC,
                                                "on_hand": panjang, "on_hand_qty": panjang, "available": panjang, "available_qty": panjang})
    await db.material_reservations.insert_one({"id": _id("mr"), "status": "active", "product_id": pid, "owner_entity_id": KSC, "qty": 30.0})
    assert (await available_by_product(KSC))[pid] == 70
    assert (await ips._seller_stock(KSC))[pid] == 70
    assert await prod._available_qty(pid, wh, KSC) == 70


# ── 9. nomor pemasok & kode daftar induk ──────────────────────────────────────────────
async def test_nomor_pemasok_melewati_kode_yang_sudah_ada(klien, db, kepala_admin):
    from services.supplier_service import kode_pemasok_baru
    awal = await kode_pemasok_baru()
    n, lebar = int(awal.rsplit("-", 1)[1]), len(awal.rsplit("-", 1)[1])
    for k in range(1, 4):   # kode datang bersama data impor, di depan deretnya
        await db.suppliers.insert_one({"id": _id("sup"), "code": f"SUP-{n + k:0{lebar}d}", "name": _id("Impor"), "status": "active"})
    assert await kode_pemasok_baru() == f"SUP-{n + 4:0{lebar}d}"
    await db.suppliers.insert_one({"id": _id("sup"), "code": f"SUP-{n + 5:0{lebar}d}", "name": _id("Impor"), "status": "active"})
    r = await klien.post("/api/suppliers", headers=kepala_admin, json={"name": _id("Pemasok Baru"), "kode_singkat": "GDP"})
    assert r.status_code == 200, r.text
    assert await db.suppliers.count_documents({"code": r.json()["code"]}) == 1


@pytest.mark.parametrize("kind,koleksi,pemakai,isi,kata", [
    ("product-lines", "product_lines", "products", {"line_code": None}, "1 barang"),
    ("product-lines", "product_lines", "sales_orders", {"line_codes": [None]}, "1 pesanan penjualan"),
    ("sample-types", "sample_types", "md_samples", {"sample_types": [None]}, "1 sample R&D"),
    ("expense-categories", "expense_categories", "petty_expenses", {"category": None}, "1 pengeluaran kas kecil"),
    ("payment-methods", "payment_methods", "ar_receipts", {"payment_method_code": None}, "1 kwitansi")])
async def test_kode_daftar_induk_yang_dipakai_tidak_diganti(klien, db, kepala_admin, kind, koleksi, pemakai, isi, kata):
    asal = await db[koleksi].find_one({}, {"_id": 0}) or {"name": _id("Baris"), "active": True, "created_at": now_iso()}
    kode = f"g2d{uuid.uuid4().hex[:5]}"
    baris = {**asal, "id": _id("ms"), "code": kode, "entity_id": "all"}
    await db[koleksi].insert_one(dict(baris))
    url, h = f"/api/entity-masters/{kind}/{baris['id']}", {**kepala_admin, "X-Entity-Id": "all"}
    pakai = _id("pakai")
    await db[pemakai].insert_one({"id": pakai, "entity_id": KSC, "created_at": now_iso(),
                                  **{k: ([kode] if isinstance(v, list) else kode) for k, v in isi.items()}})
    r = await klien.patch(url, headers=h, json={"data": {"code": kode + "x"}})
    assert r.status_code == 409 and kata in r.json()["detail"], r.text
    assert (await db[koleksi].find_one({"id": baris["id"]}))["code"] == kode
    await db[pemakai].delete_one({"id": pakai})
    r = await klien.patch(url, headers=h, json={"data": {"code": kode + "x"}})
    assert r.status_code == 200, r.text   # tidak dipakai siapa pun: boleh


async def test_termin_nonaktif_tidak_dipilih_untuk_pesanan_baru(klien, db, kepala_admin):
    cus, pid = await pelanggan(db, nama="Toko Termin G2D"), await produk(db, _id("Kain"))
    await db.products.update_one({"id": pid}, {"$set": {"price": 20_000}})
    await roll(db, KSC, length=500.0, product_id=pid)
    kode = f"T{uuid.uuid4().hex[:6].upper()}"
    await db.payment_terms.insert_one({"id": _id("pterm"), "entity_id": "all", "code": kode, "name": "Tempo lama", "type": "cash", "net_days": 0,
                                       "dp_percent": 0, "installment_count": 0, "sort": 99, "active": False, "created_at": now_iso()})
    isi = {"customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC, "payment_term_code": kode,
           "items": [{"product_id": pid, "quantity": 10, "unit": "yard"}]}
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=isi)
    assert r.status_code == 400 and "Tempo lama" in r.text and "sudah tidak dipakai" in r.text, r.text
    assert await db.sales_orders.count_documents({"customer_id": cus["id"]}) == 0
    await db.payment_terms.update_one({"code": kode}, {"$set": {"active": True}})
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=isi)
    assert r.status_code == 200, r.text


async def test_termin_nonaktif_tidak_dipilih_untuk_po_dan_kontrak_baru(klien, db, kepala_admin):
    """Dipilih sendiri → ditolak; terbawa dari kontrak (penarikan) atau dari data pemasok → tetap jalan."""
    pid, sup, wh, kode = await produk(db, _id("Kain")), _id("sup"), _id("wh"), f"T{uuid.uuid4().hex[:6].upper()}"
    await db.suppliers.insert_one({"id": sup, "code": sup[-8:].upper(), "name": "Pemasok Termin G2D", "status": "active"})
    await db.warehouses.insert_one({"id": wh, "code": wh[-6:].upper(), "name": wh, "roles": ["storage"], "sharing_mode": "shared", "entity_ids": [],
                                    "active": True, "is_active": True, "zones": [], "created_at": now_iso()})
    await db.payment_terms.insert_one({"id": _id("pterm"), "entity_id": "all", "code": kode, "name": "Tempo lama PO", "type": "credit", "net_days": 30,
                                       "dp_percent": 0, "installment_count": 0, "sort": 99, "active": True, "created_at": now_iso()})
    h = {**kepala_admin, "X-Entity-Id": KSC}
    kontrak = {"supplier_id": sup, "warehouse_id": wh, "entity_id": KSC, "payment_term_code": kode,
               "items": [{"product_id": pid, "contract_qty": 100, "contract_price": 1000}]}
    po = {"supplier_id": sup, "warehouse_id": wh, "entity_id": KSC, "payment_term_code": kode,
          "items": [{"product_id": pid, "quantity": 10, "price": 1000, "unit": "yard", "expected_grade": "A"}]}
    k = await klien.post("/api/purchase-orders/blanket", headers=h, json=kontrak)
    assert k.status_code == 200, k.text
    await db.payment_terms.update_one({"code": kode}, {"$set": {"active": False}})
    for jalur, isi in (("/api/purchase-orders", po), ("/api/purchase-orders/blanket", kontrak)):
        r = await klien.post(jalur, headers=h, json=isi)
        assert r.status_code == 400 and "Tempo lama PO" in r.text and "sudah tidak dipakai" in r.text, (jalur, r.text)
    r = await klien.post(f"/api/purchase-orders/{k.json()['id']}/call-off", headers=h, json={"items": [{"product_id": pid, "quantity": 5}]})
    assert r.status_code == 200, r.text
    await db.suppliers.update_one({"id": sup}, {"$set": {"payment_term_code": kode}})
    r = await klien.post("/api/purchase-orders", headers=h, json={**po, "payment_term_code": ""})
    assert r.status_code == 200 and r.json()["payment_term_code"] == kode, r.text


# ── 11. batas hari WIB ─────────────────────────────────────────────────────────
async def test_hari_ini_wib_di_semua_layanan(db):
    """2 Desember 2026 pukul 02.00 WIB masih 1 Desember di UTC. Jatuh tempo 1 Desember = sudah lewat."""
    from services import book_date, customer_feedback_service as fb, internal_request_service as irs, po_board_service as pob, rnd_kpi_service as kpi
    from services import rnd_sample_service as rnd
    await db.customer_feedbacks.insert_one({"id": _id("fb"), "entity_id": "ent_g2d_hari", "status": "open", "severity": "tinggi", "due_date": "2026-12-01"})
    with hari_ini_tetap("2026-12-02", 2):
        assert book_date.hari_ini() == date(2026, 12, 2)
        assert irs._today() == "2026-12-02"
        assert (await fb.summary({"entity_id": "ent_g2d_hari"}))["overdue"] == 1
        assert rnd._plus_days("", 1) == "2026-12-03" and rnd._is_overdue("2026-12-01") and not rnd._is_overdue("2026-12-02")
        # selesai 2 Desember 01.00 WIB (= 1 Desember 18.00 UTC) atas tenggat 1 Desember: terlambat
        assert rnd._is_overdue("2026-12-01", "2026-12-01T18:00:00+00:00")
        assert kpi.hari_ini() == date(2026, 12, 2)
    assert pob.tanggal_buku is book_date.tanggal_buku


async def test_batas_retur_berlaku_sampai_akhir_hari(db):
    """Barang dikirim 1 Desember 08.00 WIB, batas 7 hari → 8 Desember penuh. Dulu mati pukul 08.00 pagi harinya."""
    from services import return_policy_service as rps
    batas = rps.compute_deadline("2026-12-01T01:00:00+00:00", 7)
    assert batas[:10] == "2026-12-08" and batas == "2026-12-08T16:59:59+00:00"
    oid = _id("so")
    await db.shipments.insert_one({"id": _id("shp"), "order_id": oid, "status": "dispatched", "shipment_no": "SJ-G2D", "dispatched_at": "2026-12-01T01:00:00+00:00"})
    await db.sales_return_policies.insert_one({"id": _id("srp"), "entity_id": KSC, "name": "Tujuh hari G2D", "scope": "global", "window_days": 7,
                                               "status": "active", "allowed_return_types": ["refund"], "priority": 999})
    pesanan = {"id": oid, "entity_id": KSC, "items": [], "customer_id": "", "number": "SO-G2D"}
    hari = (await rps.check_sales_return_eligibility(pesanan, on_date="2026-12-08T01:30:00+00:00"))["deadline"][:10]
    n = (date.fromisoformat(hari) - date(2026, 12, 1)).days
    d = date.fromordinal(date(2026, 12, 1).toordinal() + n).isoformat()
    assert (await rps.check_sales_return_eligibility(pesanan, on_date=f"{d}T15:00:00+00:00"))["within_window"] is True    # 22.00 WIB
    assert (await rps.check_sales_return_eligibility(pesanan, on_date=f"{d}T17:30:00+00:00"))["within_window"] is False   # besoknya 00.30 WIB
    assert rps._is_policy_active({"valid_until": "2026-12-08"}, rps.parse_dt("2026-12-08T10:00:00+00:00"))
    assert not rps._is_policy_active({"valid_until": "2026-12-08"}, rps.parse_dt("2026-12-08T17:30:00+00:00"))


# ── 12. tingkat persetujuan pesanan masuk Riwayat ─────────────────────────────────────────
async def test_tingkat_persetujuan_pesanan_tercatat(klien, db, kepala_admin):
    sid, t = _id("so"), now_iso()
    await db.sales_orders.insert_one({
        "id": sid, "number": "KSC/SO-G2D-T", "status": "waiting_approval", "entity_id": KSC, "customer_name": "Toko", "grand_total": 5_000_000,
        "items": [], "created_at": t, "updated_at": t,
        "pending_approvals": [{"id": "apr1", "type": "nilai", "status": "pending", "requested_at": t, "amount": 5_000_000},
                              {"id": "apr2", "type": "pembayaran_sampel", "status": "pending", "requested_at": t}]})
    r = await klien.post(f"/api/sales-orders/{sid}/approvals/apr1/decide", headers=kepala_admin, json={"decision": "approve"})
    assert r.status_code == 200, r.text
    baris = await db.doc_events.find({"doc_id": sid, "event": "disetujui_tingkat"}, {"_id": 0}).to_list(None)
    assert len(baris) == 1, baris
    assert "Tingkat 1" in str(baris[0]) and "Pembayaran Sample" in str(baris[0])


# ── 14. pengaturan yang tidak dibaca mesin ─────────────────────────────────────────────
def test_pengaturan_alokasi_yang_tidak_dibaca_disembunyikan():
    import re
    from pathlib import Path
    import config_registry as reg
    akar = Path(reg.__file__).resolve().parent
    mesin = "".join((akar / "services" / f).read_text(encoding="utf-8") for f in ("roll_service.py", "alokasi_pesanan.py", "backorder_service.py"))
    for k in ("allow_partial", "allow_intercompany"):
        assert not re.search(rf"(pol|policy)(\.get\(|\[)[\"']{k}", mesin), k   # bila kelak dibaca: tampilkan lagi
        e = reg.require(f"allocation.{k}")
        assert e["status"] == "not_used" and e["not_used_reason"]
