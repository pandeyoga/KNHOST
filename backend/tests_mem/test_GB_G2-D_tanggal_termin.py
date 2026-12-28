"""G2-D — batas hari WIB di pemasok, makloon, antar-PT, dan nomor lot; jangka waktu termin yang sudah dinonaktifkan; gudang
nonaktif di produksi; nilai PO yang sama di pemberitahuan dan papan persetujuan; foto sample uji baca surat jalan.

Semua uji hari memakai pukul 02.00 WIB: di UTC tanggalnya masih kemarin."""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso
from pembantu import hari_ini_tetap
from pembantu_bsk import produk, roll

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _id(a: str) -> str:
    return f"{a}_g2dt_{uuid.uuid4().hex[:8]}"


async def _termin(db, hari: int, *, aktif: bool = False, pt: str = "all", kode: str = "") -> str:
    kode = kode or f"T{uuid.uuid4().hex[:6].upper()}"
    await db.payment_terms.insert_one({"id": _id("pterm"), "entity_id": pt, "code": kode, "name": f"Tempo {hari} hari lama", "type": "credit",
                                       "net_days": hari, "dp_percent": 0, "installment_count": 0, "sort": 99, "active": aktif, "created_at": now_iso()})
    return kode


# ── hari WIB ───────────────────────────────────────────────────────────────────
async def test_umur_hari_kalender_wib():
    from services.book_date import umur_hari
    with hari_ini_tetap("2026-12-02", 2):
        assert [umur_hari(x) for x in ("2026-12-01", "2026-12-02", "2026-12-03", "", None, "bukan tanggal")] == [1, 0, -1, 0, 0, 0]
        assert umur_hari("2026-12-01T18:00:00+00:00") == 0 and umur_hari("2026-12-01T16:00:00+00:00") == 1   # 01.00 WIB tgl 2 · 23.00 WIB tgl 1


async def test_harga_pemasok_berlaku_penuh_di_hari_pertama_dan_terakhir(db):
    """Berlaku 1–8 Desember. 1 Desember 02.00 dan 8 Desember 22.00 WIB: berlaku. 9 Desember 02.00 WIB: habis."""
    from services import supplier_service as ss
    sup, pid = _id("sup"), await produk(db, _id("Kain"))
    await db.products.update_one({"id": pid}, {"$set": {"harga_pokok": 5_000}})
    await db.suppliers.insert_one({"id": sup, "code": sup[-8:], "name": "Pemasok Hari", "status": "active"})
    await db.supplier_price_lists.insert_one({"id": _id("spl"), "supplier_id": sup, "product_id": pid, "price": 21_000, "min_qty": 0, "status": "active",
                                              "valid_from": "2026-12-01", "valid_until": "2026-12-08", "created_at": now_iso()})
    for hari, jam, harga in (("2026-11-30", 23, 5_000), ("2026-12-01", 2, 21_000), ("2026-12-08", 22, 21_000), ("2026-12-09", 2, 5_000)):
        with hari_ini_tetap(hari, jam):
            assert (await ss.resolve_price(sup, pid, 10))["price"] == harga, (hari, jam)


@pytest.mark.parametrize("jenis", ["pemasok", "makloon"])
async def test_tagihan_lewat_tempo_mulai_besok_harinya(db, jenis):
    """Jatuh tempo 1 Desember: 1 Desember siang belum lewat; 2 Desember 02.00 WIB sudah lewat 1 hari."""
    from services import makloon_service as mk, supplier_service as ss
    pid, kolom = _id("mitra"), "supplier_id" if jenis == "pemasok" else "makloon_id"
    await db[jenis == "pemasok" and "suppliers" or "makloons"].insert_one({"id": pid, "code": pid[-8:], "name": pid, "status": "active", "entity_id": KSC})
    await db.vendor_bills.insert_one({"id": _id("vb"), "bill_number": _id("VB"), kolom: pid, "entity_id": KSC, "status": "posted", "grand_total": 1_110_000,
                                      "total_amount": 1_110_000, "amount_paid": 0, "due_date": "2026-12-01", "created_at": "2026-11-01T03:00:00+00:00"})
    baca = ss.supplier_360 if jenis == "pemasok" else mk.makloon_360
    for hari, jam, lewat, nilai in (("2026-12-01", 14, 0, 0), ("2026-12-02", 2, 1, 1_110_000), ("2026-12-04", 2, 3, 1_110_000)):
        with hari_ini_tetap(hari, jam):
            f = (await baca(pid))["finance"]
            assert (f["overdue_days"], f["overdue_amount"]) == (lewat, nilai), (hari, jam)


async def test_pengingat_antar_pt_dan_nomor_lot_memakai_hari_wib(db):
    from datetime import datetime, timezone
    from services import doc_numbering_service as dn, interco_reminder as ir
    with hari_ini_tetap("2026-12-02", 2):
        assert ir._days_since("2026-12-01") == 1 and ir._days_since("") == 0
        assert ir._hari("2026-12-01T18:00:00+00:00") == "2026-12-02"
    saat = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)   # 1 Desember 01.00 WIB
    assert dn.render_stamp("YYMM", saat) == "2612"
    from core_utils import next_doc_number   # nomor bulanan lot memakai jalan yang sama
    assert callable(next_doc_number)


# ── termin nonaktif ─────────────────────────────────────────────────────────────
async def test_dokumen_lama_tetap_memakai_jangka_waktu_termin_nonaktif(db):
    from services import contra_bon_service as cbs
    from services.report_basis import hari_termin_pemasok   # PP-22 — lonceng memakai jatuh tempo yang sama dengan daftar hutang
    pemasok = {}

    async def lonceng(k):
        pemasok[k] = _id("sup")
        await db.suppliers.insert_one({"id": pemasok[k], "name": "Pemasok termin", "status": "active", "payment_term_code": k})
        return await hari_termin_pemasok(pemasok[k], KSC)
    kode = await _termin(db, 45)
    assert await cbs._term_days({"payment_term_code": kode}, KSC) == 45
    assert await lonceng(kode) == 45
    # Lapisan PT nonaktif tidak menutupi termin grup yang masih dipakai.
    grup = await _termin(db, 30, aktif=True)
    await _termin(db, 60, pt=KSC, kode=grup)
    assert await lonceng(grup) == 30 and await cbs._term_days({"payment_term_code": grup}, KSC) == 30


async def test_kontrak_pemasok_baru_tidak_memakai_termin_nonaktif(klien, db, kepala_admin):
    sup, mati, hidup = _id("sup"), await _termin(db, 45), await _termin(db, 30, aktif=True)
    await db.suppliers.insert_one({"id": sup, "code": sup[-8:].upper(), "name": "Pemasok Kontrak G2D", "status": "active"})
    h = {**kepala_admin, "X-Entity-Id": KSC}
    isi = {"contract_type": "purchase", "partner_id": sup, "title": "Kontrak G2D", "tariff_basis": "yard", "tariff_rate": 21_000, "payment_term_code": mati}
    r = await klien.post("/api/supplier-contracts", headers=h, json=isi)
    assert r.status_code == 400 and "Tempo 45 hari lama" in r.text and "sudah tidak dipakai" in r.text, r.text
    assert await db.supplier_contracts.count_documents({"partner_id": sup}) == 0
    r = await klien.post("/api/supplier-contracts", headers=h, json={**isi, "payment_term_code": hidup})
    assert r.status_code == 200, r.text
    kid = (r.json().get("contract") or r.json())["id"]
    r = await klien.patch(f"/api/supplier-contracts/{kid}", headers=h, json={"payment_term_code": mati, "dilihat": {"payment_term_code": hidup}})   # P1-C — isian uang wajib membawa nilai yang dilihat
    assert r.status_code == 400 and "sudah tidak dipakai" in r.text, r.text
    # Terminnya dinonaktifkan sesudah kontrak dibuat: kontrak tetap bisa disimpan dengan termin yang sudah disepakati.
    await db.payment_terms.update_one({"code": hidup}, {"$set": {"active": False}})
    r = await klien.patch(f"/api/supplier-contracts/{kid}", headers=h, json={"payment_term_code": hidup, "notes": "diperpanjang"})
    assert r.status_code == 200, r.text
    assert (await db.supplier_contracts.find_one({"id": kid}))["payment_term_code"] == hidup


# ── produksi di gudang nonaktif ──────────────────────────────────────────────────
async def test_spk_produksi_hanya_di_gudang_yang_masih_dipakai(db):
    from fastapi import HTTPException
    from services import production_service as prod
    from services.roll_service import rebuild_balance
    bahan, hasil, wh, bom = await produk(db, _id("Benang")), await produk(db, _id("Kain")), _id("wh"), _id("bom")
    await db.warehouses.insert_one({"id": wh, "code": wh[-6:].upper(), "name": "Gudang Celup Lama", "entity_id": KSC, "sharing_mode": "shared",
                                    "entity_ids": [], "active": True, "created_at": now_iso()})
    await roll(db, KSC, length=100.0, product_id=bahan, warehouse_id=wh)
    await rebuild_balance(bahan, wh, KSC)
    await db.mfg_boms.insert_one({"id": bom, "entity_id": KSC, "code": "BOM-G2D", "status": prod.BOM_ACTIVE, "output_product_id": hasil,
                                  "components": [{"material_product_id": bahan, "qty_per_unit": 1.0, "unit": "yard"}], "created_at": now_iso()})
    isi = {"bom_id": bom, "planned_qty": 10, "warehouse_id": wh}
    lama = await prod.create_work_order(isi, KSC, "Uji")
    assert lama["material_plan"][0]["available_qty"] == 100
    await db.warehouses.update_one({"id": wh}, {"$set": {"active": False}})
    assert await prod._available_qty(bahan, wh, KSC) == 0
    for aksi in (prod.create_work_order(isi, KSC, "Uji"), prod.release_work_order(lama["id"], {"entity_id": KSC}, "Uji")):
        with pytest.raises(HTTPException) as e:
            await aksi
        assert e.value.status_code == 400 and "Gudang Celup Lama" in e.value.detail and "NONAKTIF" in e.value.detail
    assert await db.mfg_work_orders.count_documents({"bom_id": bom}) == 1
    assert (await db.mfg_work_orders.find_one({"id": lama["id"]}))["status"] == prod.WO_DRAFT


# ── nilai PO di pemberitahuan dan papan persetujuan ───────────────────────────────────
async def test_nilai_po_sama_di_pemberitahuan_dan_papan(db):
    """1.000.000 + PPN 110.000 = 1.110.000 di kedua tempat; PO tanpa PPN tidak disebut "termasuk PPN"."""
    from services import approval_backlog_service as abs_, notification_service as ns
    po = {"id": _id("po"), "po_number": "KSC/PO-G2DN", "entity_id": KSC, "supplier_name": "Pemasok Nilai", "status": "waiting_approval",
          "total_amount": 1_000_000, "ppn_amount": 110_000, "grand_total": 1_110_000, "required_approval_role": "manager", "created_at": now_iso()}
    await db.purchase_orders.insert_one(dict(po))
    n = await ns.notify_po_awaiting_approval(po)
    assert "1.110.000 termasuk PPN" in n["body"] and "1.000.000" not in n["body"]
    n = await ns.notify_po_awaiting_approval({**po, "id": _id("po"), "ppn_amount": 0, "grand_total": 1_000_000})
    assert "1.000.000" in n["body"] and "PPN" not in n["body"]
    papan = await abs_.queue_detail("purchase_order", KSC, limit=500)
    baris = next(x for x in papan["rows"] if x["id"] == po["id"])
    assert baris["amount"] == 1_110_000 and baris["role"] == "manager"


# ── foto surat jalan yang dipakai sample uji ──────────────────────────────────────────
async def test_hapus_halaman_tidak_menghapus_foto_sample_uji(db, monkeypatch):
    from types import SimpleNamespace
    from services import goods_receipt_service as grs, storage_service as st
    terhapus = []

    async def _hapus(path):
        terhapus.append(path)
    monkeypatch.setattr(st, "delete_object", _hapus)
    gid = _id("grn")
    berkas = [{"page": i, "path": f"kn7/grn/{gid}/{i}.jpg", "content_type": "image/jpeg"} for i in (1, 2)]
    await db.goods_receipts.insert_one({"id": gid, "number": "GRN-G2D", "entity_id": KSC, "status": "review", "version": 1, "files": berkas, "lines": [],
                                        "created_at": now_iso()})
    await db.ocr_samples.insert_one({"id": _id("ocs"), "entity_id": KSC, "source_grn_id": gid, "files": [dict(berkas[0])], "answer": {}})

    async def _muat(i, _ctx):
        return await db.goods_receipts.find_one({"id": i}, {"_id": 0})
    monkeypatch.setattr(grs, "load", _muat)
    d = await grs.delete_file(gid, 1, 1, {"name": "Uji"}, SimpleNamespace(active_entity_id=KSC))
    assert terhapus == [] and [f["path"] for f in d["files"]] == [berkas[1]["path"]], "foto sample uji tetap ada"
    await grs.delete_file(gid, 1, d["version"], {"name": "Uji"}, SimpleNamespace(active_entity_id=KSC))
    assert terhapus == [berkas[1]["path"]], "foto yang tidak dipakai siapa pun tetap dihapus"
