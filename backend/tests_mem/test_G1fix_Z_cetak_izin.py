"""G1-fix (tinjauan akhir G1, izin & visibilitas) — SATU predikat "boleh melihat/mencetak dokumen jenis X" dipakai cetak,
WA manual, tanda tangan elektronik, daftar Pusat Dokumen, `/pdf/doc-types`, dan kartu Jejak Dokumen.

* Z-I1 — Pusat Dokumen (daftar + jenis) menyaring menurut izin lihat modul dokumen (dulu hanya `document.view`: gudang
  melihat nomor + total Tagihan Supplier yang cetaknya 403).
* Z-I2 — `/pdf/doc-types` per pengguna membawa `can_print`; Rekap Pengiriman (`delivery_note`) pindah ke modul `order`
  (keputusan lead: dokumen pelacakan pesanan tanpa harga yang ditanyakan pelanggan); kartu Jejak Dokumen mematikan
  `pdf_doc_type` bila izin cetak jenis itu tidak dipegang.
* Z-I4 — manifest (`delivery_manifest`) mengikuti pagar lokasi gudang yang sama dengan manifest JSON (cetak, WA,
  tanda tangan, daftar).
* Z-I5 — dokumen pesanan (koleksi `sales_orders`) dan Nota Retur Jual mengikuti cakupan "pesanan saya" yang sama dengan
  rinciannya (cetak, WA, tanda tangan, daftar).
* Z-M — tanda tangan elektronik memeriksa izin lihat modul; WA manual memeriksa PT dokumen.

Persiapan: semua dokumen disisipkan langsung (FIXTURE) di ent_ksc/ent_kanda; akun peran bawaan & peran uji lewat fixture;
cetak, daftar, WA, dan tanda tangan lewat API (ALUR). Tidak ada angka uang yang dihitung: yang diuji keputusan boleh/tidak.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
T0 = "2026-11-20T00:00:00+00:00"
GUDANG_JENIS_UANG = {"vendor_bill", "ar_receipt", "sales_return", "tax_invoice"}


@pytest.fixture
def mata_render(monkeypatch):
    """Rekam render WA (tanpa merender PDF sungguhan)."""
    from services import pdf_service as ps
    panggilan = []

    async def _palsu(doc_type, source_id, entity_id, fmt="pdf", cfg_override=None, public_base="", hidden=None,
                     override_layer=""):
        panggilan.append(doc_type)
        return b"%PDF-uji", "application/pdf", {"source": {"id": source_id, "number": "NOMOR-UJI",
                                                           "entity_id": entity_id or KSC}, "doc": {}}
    monkeypatch.setattr(ps, "render_document", _palsu)
    return panggilan


async def _cetak(klien, h, jenis, sid):
    return await klien.get(f"/api/pdf/render/{jenis}/{sid}", headers=h, params={"format": "html"})


async def _daftar(klien, h, jenis):
    return await klien.get(f"/api/pdf/documents/{jenis}", headers=h, params={"limit": 500})


def _nomor(r):
    return {d.get("number") for d in (r.json().get("documents") or [])}


async def _wa(klien, h, jenis, sid, eid=KSC):
    return await klien.post("/api/deliveries/whatsapp/send", headers=h, json={
        "doc_type": jenis, "source_id": sid, "entity_id": eid, "to": "081234567890"})


async def _tanda_tangan(klien, h, jenis, sid):
    return await klien.post("/api/esign/request", headers=h, json={
        "doc_type": jenis, "source_id": sid, "signer_name": "Penanda Uji", "channel": "simulated"})


# ── Z-I1 — Pusat Dokumen menyaring jenis & daftar menurut izin lihat modul ─────────────────────────────────────────
async def test_G1fix_ZI1_gudang_tidak_melihat_daftar_tagihan_pemasok(klien, sesi, akun, db):
    await db.vendor_bills.insert_one({"id": "vb_g1fz", "entity_id": KSC, "bill_number": "VB-G1FZ",
                                      "supplier_name": "Pemasok G1FZ", "grand_total": 1234567.0, "status": "open",
                                      "created_at": T0})
    h = await sesi(await akun("warehouse"))
    r = await _daftar(klien, h, "vendor_bill")
    assert r.status_code == 403, r.text
    assert "belum punya akses" in r.text.lower() and "1234567" not in r.text and "vendor_bill.view" not in r.text
    jenis = {t["doc_type"]: t for t in (await klien.get("/api/pdf/doc-types", headers=h)).json()}
    assert not (GUDANG_JENIS_UANG & set(jenis)), GUDANG_JENIS_UANG & set(jenis)
    assert {"shipment", "picking_list", "delivery_manifest", "delivery_note"} <= set(jenis)
    assert all(t["can_print"] for t in jenis.values())


async def test_G1fix_ZI1_admin_melihat_semua_jenis(klien, kepala_admin):
    from services.pdf_resolvers import DOC_REGISTRY
    jenis = (await klien.get("/api/pdf/doc-types", headers=kepala_admin)).json()
    assert {t["doc_type"] for t in jenis} == set(DOC_REGISTRY) and all(t["can_print"] for t in jenis)


async def test_G1fix_ZI1_lihat_tanpa_cetak_jenis_tampil_tanpa_can_print(klien, sesi, akun, peran_tanpa_acuan):
    h = await sesi(await akun(await peran_tanpa_acuan({"document": ["view"], "order": ["view"]})))
    jenis = {t["doc_type"]: t for t in (await klien.get("/api/pdf/doc-types", headers=h)).json()}
    assert jenis["sales_order"]["can_print"] is False and jenis["delivery_note"]["module"] == "order"
    assert "vendor_bill" not in jenis and "shipment" not in jenis
    assert (await _daftar(klien, h, "sales_order")).status_code == 200
    assert (await _daftar(klien, h, "vendor_bill")).status_code == 403


# ── Z-I2 — Rekap Pengiriman = modul pesanan; kartu Jejak mengikuti izin cetak jenisnya ──────────────────────────────
async def test_G1fix_ZI2_modul_dokumen_pengiriman():
    from services.pdf_resolvers import DOC_REGISTRY as R
    assert R["delivery_note"]["module"] == "order"
    assert {R[k]["module"] for k in ("shipment", "picking_list", "put_away", "po_receipt")} == {"wms"}


async def test_G1fix_ZI2_kartu_jejak_tanpa_izin_cetak_jenisnya(klien):
    from permissions_config import DEFAULT_PERMISSIONS as P
    from services import doc_refs_service as refs
    sj = refs.node_of("shipment", {"id": "shp_g1fz_x", "shipment_no": "SJ-X"})
    assert sj["pdf_doc_type"] == "shipment"
    assert refs.redact_node(dict(sj), P["sales"])["pdf_doc_type"] == ""            # sales: tanpa wms.view
    assert refs.redact_node(dict(sj), P["warehouse"])["pdf_doc_type"] == "shipment"
    assert refs.redact_node(dict(sj), P["driver"])["pdf_doc_type"] == ""           # tanpa document.print
    assert refs.redact_node(dict(sj), None)["pdf_doc_type"] == "shipment"          # pemanggil sistem
    so = refs.node_of("sales_order", {"id": "so_x", "number": "SO-X", "grand_total": 10.0})
    assert refs.redact_node(dict(so), P["sales"])["pdf_doc_type"] == "sales_order"


# ── Z-I4 — manifest mengikuti pagar lokasi gudang ──────────────────────────────────────────────────────────────────
@pytest.fixture
async def manifest_dua_lokasi(db, monkeypatch):
    from services import location_scope

    async def _nyala():
        return True
    monkeypatch.setattr(location_scope, "enforced", _nyala)
    for k in ("a", "b"):
        if await db.logistics_deliveries.find_one({"id": f"lg_g1fz_{k}"}):
            continue
        await db.shipments.insert_one({"id": f"shp_g1fz_{k}", "entity_id": KSC, "shipment_no": f"SJ-G1FZ-{k.upper()}",
                                       "order_id": f"so_g1fz_{k}", "order_number": f"SO-G1FZ-{k.upper()}",
                                       "warehouse_id": f"wh_g1fz_{k}", "warehouse_name": f"Gudang {k.upper()}",
                                       "product_id": "p1", "product_name": "Kain", "qty": 10, "unit": "yard",
                                       "rolls": [], "status": "dispatched", "logistics_id": f"lg_g1fz_{k}",
                                       "created_at": T0})
        await db.logistics_deliveries.insert_one({
            "id": f"lg_g1fz_{k}", "entity_id": KSC, "number": f"LG-G1FZ-{k.upper()}",
            "shipment_ids": [f"shp_g1fz_{k}"], "shipment_nos": [f"SJ-G1FZ-{k.upper()}"],
            "order_id": f"so_g1fz_{k}", "order_ids": [f"so_g1fz_{k}"],
            "orders": [{"order_id": f"so_g1fz_{k}", "order_number": f"SO-G1FZ-{k.upper()}",
                        "customer_name": f"Pelanggan {k.upper()}"}],
            "mode": "own_fleet", "status": "prepared", "created_at": T0})
    return {"a": "lg_g1fz_a", "b": "lg_g1fz_b"}


async def test_G1fix_ZI4_manifest_gudang_lain_tertutup_di_semua_pintu(klien, sesi, akun, db, manifest_dua_lokasi,
                                                                    mata_render):
    gudang = await akun("warehouse")
    await db.users.update_one({"id": gudang["id"]}, {"$set": {"location_warehouse_ids": ["wh_g1fz_a"]}})
    h = await sesi(await db.users.find_one({"id": gudang["id"]}, {"_id": 0}))
    luar, dalam = manifest_dua_lokasi["b"], manifest_dua_lokasi["a"]
    assert (await klien.get(f"/api/logistics/deliveries/{luar}/manifest", headers=h)).status_code == 404
    assert (await _cetak(klien, h, "delivery_manifest", luar)).status_code == 404
    assert (await _wa(klien, h, "delivery_manifest", luar)).status_code == 404 and mata_render == []
    assert (await _tanda_tangan(klien, h, "delivery_manifest", luar)).status_code == 404
    r = await _daftar(klien, h, "delivery_manifest")
    assert r.status_code == 200 and "LG-G1FZ-B" not in _nomor(r) and "LG-G1FZ-A" in _nomor(r), _nomor(r)
    assert (await _cetak(klien, h, "delivery_manifest", dalam)).status_code == 200


# ── Z-I5 — dokumen pesanan mengikuti "pesanan saya" ────────────────────────────────────────────────────────────────
@pytest.fixture
async def pesanan_sales(db, akun):
    sales = await akun("sales")
    rekan, milik = f"so_g1fz_rekan_{sales['id'][-4:]}", f"so_g1fz_milik_{sales['id'][-4:]}"
    for sid, pemilik, nomor in ((rekan, "usr_g1fz_rekan", "SO-G1FZ-REKAN"), (milik, sales["id"], "SO-G1FZ-MILIK")):
        await db.sales_orders.insert_one({"id": sid, "entity_id": KSC, "number": f"{nomor}-{sales['id'][-4:]}",
                                          "customer_name": "Pelanggan G1FZ", "created_by": pemilik,
                                          "sales_id": pemilik, "status": "confirmed", "grand_total": 777000.0,
                                          "items": [], "created_at": T0})
        await db.sales_returns.insert_one({"id": f"sr_{sid}", "entity_id": KSC, "number": f"RJ-{nomor}-{sales['id'][-4:]}",
                                           "order_id": sid, "order_number": nomor, "customer_name": "Pelanggan G1FZ",
                                           "created_by": "Admin", "created_by_id": "usr_g1fz_admin", "items": [],
                                           "status": "approved", "created_at": T0})
    return {"sales": sales, "rekan": rekan, "milik": milik, "akhir": sales["id"][-4:]}


async def test_G1fix_ZI5_cetak_dan_daftar_pesanan_rekan_tertutup(klien, sesi, db, pesanan_sales, kepala_admin):
    p = pesanan_sales
    h = await sesi(p["sales"])
    assert (await klien.get(f"/api/sales-orders/{p['rekan']}", headers=h)).status_code == 403   # rincian (acuan)
    for jenis in ("sales_order", "invoice", "delivery_note", "quotation"):
        r = await _cetak(klien, h, jenis, p["rekan"])
        assert r.status_code == 403 and "bukan pesanan Anda" in r.json()["detail"], (jenis, r.text[:200])
    for jenis in ("sales_order", "invoice", "delivery_note"):
        assert (await _cetak(klien, h, jenis, p["milik"])).status_code == 200, jenis
    r = await _cetak(klien, h, "picking_list", p["milik"])        # Surat Pengambilan tetap modul gudang
    assert r.status_code == 403 and "belum punya akses" in r.text.lower(), r.text[:200]
    for jenis in ("sales_order", "invoice"):
        nos = _nomor(await _daftar(klien, h, jenis))
        assert f"SO-G1FZ-MILIK-{p['akhir']}" in nos and f"SO-G1FZ-REKAN-{p['akhir']}" not in nos, (jenis, nos)
    nos = _nomor(await _daftar(klien, kepala_admin, "sales_order"))   # cakupan "semua": keduanya
    assert {f"SO-G1FZ-MILIK-{p['akhir']}", f"SO-G1FZ-REKAN-{p['akhir']}"} <= nos


async def test_G1fix_ZI5_retur_atas_pesanan_rekan_tertutup(klien, sesi, pesanan_sales):
    p = pesanan_sales
    h = await sesi(p["sales"])
    assert (await klien.get(f"/api/sales-returns/sr_{p['rekan']}", headers=h)).status_code == 403   # rincian (acuan)
    assert (await _cetak(klien, h, "sales_return", f"sr_{p['rekan']}")).status_code == 403
    assert (await _cetak(klien, h, "sales_return", f"sr_{p['milik']}")).status_code == 200
    nos = _nomor(await _daftar(klien, h, "sales_return"))
    assert f"RJ-SO-G1FZ-MILIK-{p['akhir']}" in nos and f"RJ-SO-G1FZ-REKAN-{p['akhir']}" not in nos, nos


async def test_G1fix_ZI5_wa_dan_tanda_tangan_pesanan_rekan_tertutup(klien, sesi, pesanan_sales, mata_render):
    p = pesanan_sales
    h = await sesi(p["sales"])
    assert (await _wa(klien, h, "sales_order", p["rekan"])).status_code == 403 and mata_render == []
    assert (await _tanda_tangan(klien, h, "sales_order", p["rekan"])).status_code == 403
    assert (await _wa(klien, h, "invoice", p["milik"])).status_code == 200 and mata_render == ["invoice"]


# ── Z-M — tanda tangan memeriksa izin modul; WA memeriksa PT dokumen ───────────────────────────────────────────────
async def test_G1fix_ZM_tanda_tangan_tanpa_izin_modul_ditolak(klien, sesi, akun, db):
    if not await db.vendor_bills.find_one({"id": "vb_g1fz"}):
        await db.vendor_bills.insert_one({"id": "vb_g1fz", "entity_id": KSC, "bill_number": "VB-G1FZ",
                                          "grand_total": 1.0, "status": "open", "created_at": T0})
    h = await sesi(await akun("warehouse"))   # esign.sign ya; vendor_bill.view tidak
    r = await _tanda_tangan(klien, h, "vendor_bill", "vb_g1fz")
    assert r.status_code == 403 and "belum punya akses" in r.text.lower(), r.text
    r = await klien.get("/api/esign/signatures/vendor_bill/vb_g1fz", headers=h)
    assert r.status_code == 403, r.text


async def test_G1fix_ZM_wa_dokumen_pt_lain_ditolak(klien, sesi, akun, db, mata_render):
    await db.sales_orders.insert_one({"id": "so_g1fz_kanda", "entity_id": KANDA, "number": "SO-G1FZ-KANDA",
                                      "customer_name": "Pelanggan Kanda", "status": "confirmed", "items": [],
                                      "created_at": T0})
    h = await sesi(await akun("sales_admin", entitas=(KSC,)))
    # PT di isi permintaan = PT penugasan (lolos pagar tulis), dokumennya milik PT lain → 404 sebelum render
    r = await _wa(klien, h, "sales_order", "so_g1fz_kanda", eid=KSC)
    assert r.status_code == 404 and mata_render == [], r.text
