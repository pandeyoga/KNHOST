"""G1-fix (tinjauan akhir G1, izin & layar) — Surat Jalan per muatan di meja sopir, cetak lewat dokumen anggota, Rekap,
dan manifest sopir.

* Z-M (M1) — Meja Saya sopir "Kiriman hari ini": satu baris per NOMOR Surat Jalan (dulu satu baris per baris barang,
  nomornya kosong karena SJ menyimpan `shipment_no`).
* Z-M (M2) — SJ dicetak lewat id dokumen anggota (kartu Jejak Dokumen) memuat blok tanda tangan kepala nomor itu.
* Z-M (M5) — Rekap Pengiriman mencetak label status pesanan, bukan kode mentah.
* Z-I3 — sopir (preset bawaan, izin `logistics` saja) tetap bisa melihat manifest kendaraannya (JSON
  `GET /logistics/deliveries/{id}/manifest`, modul manifest = `logistics`); cetak resmi tetap butuh `document.print`.

Persiapan: dokumen `shipments`, `logistics_deliveries`, `sales_orders`, dan satu tanda tangan disisipkan langsung
(FIXTURE) di ent_ksc; meja, cetak, dan manifest lewat API (ALUR).
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
T0, T1 = "2026-11-28T00:00:00+00:00", "2026-11-28T00:00:05+00:00"


def _sj(sid, no, so, prod, created, **kw):
    return {"id": sid, "entity_id": KSC, "shipment_no": no, "order_id": so, "order_number": f"SO-{so[-6:]}",
            "warehouse_id": "wh_g1fs", "warehouse_name": "Gudang G1FS", "product_id": prod, "product_name": prod,
            "qty": 10.0, "unit": "yard", "rolls": [], "status": "dispatched", "logistics_status": "in_transit",
            "customer_name": "Toko G1FS", "created_at": created, **kw}


async def _meja(klien, sesi, u):
    r = await klien.get("/api/desks/me", headers=await sesi(u))
    assert r.status_code == 200, r.text
    return r.json()


# ── M1 — meja sopir: satu baris per nomor SJ ───────────────────────────────────────────────────────────────────────
async def test_G1fix_ZM1_meja_sopir_satu_baris_per_nomor_sj(klien, db, sesi, akun):
    sopir = await akun("driver")
    tag = uuid.uuid4().hex[:6]
    so = f"so_g1fs_{tag}"
    await db.sales_orders.insert_one({"id": so, "entity_id": KSC, "number": f"SO-G1FS-{tag}", "status": "shipped",
                                      "customer_name": "Toko G1FS", "items": [], "created_at": T0})
    docs = [_sj(f"shp_g1fs_{tag}_1", f"SJ-G1FS-{tag}-1", so, "Satin", T0, driver_id=sopir["id"]),
            _sj(f"shp_g1fs_{tag}_2", f"SJ-G1FS-{tag}-1", so, "Katun", T1, driver_id=sopir["id"]),
            _sj(f"shp_g1fs_{tag}_3", f"SJ-G1FS-{tag}-2", so, "Satin", T1, driver_id=sopir["id"])]
    for d in docs:
        await db.shipments.insert_one(dict(d))
    rows = [r for q in (await _meja(klien, sesi, sopir))["queues"] if q["id"] == "kiriman" for r in q["rows"]]
    assert sorted((r["number"], r["ref_id"]) for r in rows) == [
        (f"SJ-G1FS-{tag}-1", f"shp_g1fs_{tag}_1"), (f"SJ-G1FS-{tag}-2", f"shp_g1fs_{tag}_3")], rows
    assert all(r["title"] == "Toko G1FS" for r in rows)


# ── M2 — SJ lewat id anggota memuat tanda tangan kepala ────────────────────────────────────────────────────────────
async def test_G1fix_ZM2_cetak_sj_lewat_anggota_memuat_tanda_tangan_kepala(klien, db, kepala_admin):
    from core_utils import now_iso
    from services import pdf_service
    tag = uuid.uuid4().hex[:6]
    so = f"so_g1fs_{tag}"
    await db.sales_orders.insert_one({"id": so, "entity_id": KSC, "number": f"SO-G1FS-{tag}", "status": "shipped",
                                      "customer_name": "Toko G1FS", "items": [], "created_at": T0})
    kepala, anggota = f"shp_g1fs_{tag}_h", f"shp_g1fs_{tag}_m"
    await db.shipments.insert_one(_sj(kepala, f"SJ-G1FS-{tag}", so, "Satin", T0))
    await db.shipments.insert_one(_sj(anggota, f"SJ-G1FS-{tag}", so, "Katun", T1))
    built = await pdf_service.build_document("shipment", kepala, KSC)
    await db.document_signatures.insert_one({
        "id": f"sig_g1fs_{tag}", "doc_type": "shipment", "source_id": kepala, "entity_id": KSC, "status": "signed",
        "hash_version": pdf_service.ESIGN_HASH_VERSION, "doc_hash": built["content_hash"],
        "verification_code": f"VC-G1FS-{tag}", "signer_name": "Eko Gudang", "signer_role": "Gudang",
        "signed_at": now_iso()})
    for sid in (kepala, anggota):
        r = await klien.get(f"/api/pdf/render/shipment/{sid}", headers=kepala_admin, params={"format": "html"})
        assert r.status_code == 200 and f"VC-G1FS-{tag}" in r.text, (sid, r.status_code)


# ── M5 — Rekap: label status, bukan kode mentah ────────────────────────────────────────────────────────────────────
async def test_G1fix_ZM5_rekap_label_status_pesanan(klien, db, kepala_admin):
    tag = uuid.uuid4().hex[:6]
    await db.sales_orders.insert_one({"id": f"so_g1fs_{tag}", "entity_id": KSC, "number": f"SO-G1FS-{tag}",
                                      "status": "partially_shipped", "customer_name": "Toko G1FS", "items": [],
                                      "created_at": T0})
    r = await klien.get(f"/api/pdf/render/delivery_note/so_g1fs_{tag}", headers=kepala_admin,
                        params={"format": "html"})
    assert r.status_code == 200, r.text[:200]
    assert "Dikirim sebagian" in r.text and "partially_shipped" not in r.text


# ── Z-I3 — sopir melihat manifest kendaraannya ─────────────────────────────────────────────────────────────────────
async def test_G1fix_ZI3_sopir_melihat_manifest_tanpa_izin_cetak(klien, db, sesi, akun):
    from services.pdf_resolvers import DOC_REGISTRY
    sopir = await akun("driver")
    tag = uuid.uuid4().hex[:6]
    so, sid, lg = f"so_g1fs_{tag}", f"shp_g1fs_{tag}", f"lg_g1fs_{tag}"
    await db.sales_orders.insert_one({"id": so, "entity_id": KSC, "number": f"SO-G1FS-{tag}", "status": "shipped",
                                      "customer_name": "Toko G1FS", "items": [], "created_at": T0})
    await db.shipments.insert_one(_sj(sid, f"SJ-G1FS-{tag}", so, "Satin", T0, logistics_id=lg))
    await db.logistics_deliveries.insert_one({
        "id": lg, "entity_id": KSC, "number": f"LG-G1FS-{tag}", "shipment_ids": [sid], "shipment_nos": [f"SJ-G1FS-{tag}"],
        "order_id": so, "order_ids": [so], "orders": [{"order_id": so, "order_number": f"SO-G1FS-{tag}",
                                                        "customer_name": "Toko G1FS"}],
        "mode": "own_fleet", "status": "loaded", "driver_user_id": sopir["id"], "driver_name": sopir["name"],
        "created_at": T0})
    assert DOC_REGISTRY["delivery_manifest"]["module"] == "logistics"
    h = await sesi(sopir)
    r = await klien.get(f"/api/logistics/deliveries/{lg}/manifest", headers=h)
    assert r.status_code == 200 and r.json()["totals"]["shipments"] == 1, r.text
    # cetak resmi tetap izin cetak (preset sopir tidak memegang `document.print`) — layar tidak menawarkan tombolnya
    assert (await klien.get(f"/api/pdf/render/delivery_manifest/{lg}", headers=h,
                            params={"format": "html"})).status_code == 403
    assert (await klien.get("/api/pdf/doc-types", headers=h)).status_code == 403
