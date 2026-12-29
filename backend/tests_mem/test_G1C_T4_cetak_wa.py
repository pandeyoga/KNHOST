"""G1-C T4 (07-G3 + 07-G4) — cetak PDF dan kirim dokumen lewat WA memakai SATU pemeriksaan:
  1. izin cetak `document.print` (cetak) / `document_delivery.send` (WA) — sudah ada;
  2. izin modul dokumen jenis itu (`DOC_REGISTRY[jenis]["module"]` + `view`) — BARU, diperiksa SEBELUM render/kirim;
  3. penyamaran atribut (`hidden_for_user`) — cetak sudah, WA BARU.
Tidak ada angka: yang diuji adalah keputusan boleh/tidak dan argumen render.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


async def _so(db) -> dict:
    so = {"id": f"so_g1c_t4_{uuid.uuid4().hex[:6]}", "number": f"SO-G1C4-{uuid.uuid4().hex[:12]}", "entity_id": KSC,
          "customer_name": "Toko Cetak", "status": "approved", "grand_total": 1000.0, "items": [],
          "created_at": "2026-11-20T00:00:00+00:00"}
    await db.sales_orders.insert_one(dict(so))
    return so


# ── 07-G3 cetak ──────────────────────────────────────────────────────────────
async def test_cetak_ditolak_bila_izin_modul_dokumen_tidak_dipegang(klien, sesi, akun):
    gudang = await akun("warehouse")     # document.print ya; vendor_bill.view tidak
    r = await klien.get("/api/pdf/render/vendor_bill/tidak-perlu-ada", headers=await sesi(gudang))
    assert r.status_code == 403, r.text
    assert "vendor_bill.view" not in r.text and "belum punya akses" in r.text.lower()   # kalimat manusia (Z6)


async def test_cetak_lolos_pemeriksaan_modul_untuk_peran_pemegangnya(klien, sesi, akun, db):
    gudang = await akun("warehouse")     # wms.view ya → surat pengambilan boleh (Rekap kini modul pesanan, G1-fix)
    r = await klien.get("/api/pdf/render/picking_list/tidak-ada", headers=await sesi(gudang))
    assert r.status_code == 404, r.text  # lolos izin; dokumen tak ada
    sales_admin = await akun("sales_admin")
    so = await _so(db)
    r2 = await klien.get(f"/api/pdf/render/sales_order/{so['id']}?format=html", headers=await sesi(sales_admin))
    assert r2.status_code == 200, r2.text


async def test_cetak_peran_kustom_menurut_izin_modul(klien, sesi, akun, peran_tanpa_acuan, db):
    so = await _so(db)
    tanpa = await akun(await peran_tanpa_acuan({"document": ["view", "print"]}))
    dengan = await akun(await peran_tanpa_acuan({"document": ["view", "print"], "order": ["view"]}))
    assert (await klien.get(f"/api/pdf/render/sales_order/{so['id']}?format=html", headers=await sesi(tanpa))).status_code == 403
    assert (await klien.get(f"/api/pdf/render/sales_order/{so['id']}?format=html", headers=await sesi(dengan))).status_code == 200


# ── 07-G4 WA ─────────────────────────────────────────────────────────────────
@pytest.fixture
def mata_render(monkeypatch):
    """Rekam pemanggilan `render_document` (tanpa merender PDF sungguhan)."""
    from services import pdf_service as ps
    panggilan = []

    async def _palsu(doc_type, source_id, entity_id, fmt="pdf", cfg_override=None, public_base="", hidden=None,
                     override_layer="", nominal_hidden=None):   # G3-C — + kelompok nominal tersembunyi pelaku
        panggilan.append({"doc_type": doc_type, "hidden": set(hidden or ()),
                          "nominal_hidden": set(nominal_hidden or ())})
        return b"%PDF-uji", "application/pdf", {"source": {"id": source_id, "number": "NOMOR-UJI", "entity_id": KSC},
                                                "doc": {}}
    monkeypatch.setattr(ps, "render_document", _palsu)
    return panggilan


async def _kirim(klien, h, so, to="081234567890"):
    return await klien.post("/api/deliveries/whatsapp/send", headers=h,
                            json={"doc_type": "sales_order", "source_id": so["id"], "entity_id": KSC, "to": to})


async def test_wa_ditolak_tanpa_izin_modul_dokumen_sebelum_render(klien, sesi, akun, peran_tanpa_acuan, db, mata_render):
    so = await _so(db)
    pengirim = await akun(await peran_tanpa_acuan({"document_delivery": ["send"]}))   # tanpa order.view
    r = await _kirim(klien, await sesi(pengirim), so)
    assert r.status_code == 403, r.text
    assert mata_render == []


async def test_wa_memakai_penyamaran_yang_sama_dengan_cetak(klien, sesi, akun, peran_tanpa_acuan, db, mata_render):
    so = await _so(db)
    terbatas = await akun(await peran_tanpa_acuan({"document_delivery": ["send"], "order": ["view"]}))  # tanpa field_visibility
    r = await _kirim(klien, await sesi(terbatas), so)
    assert r.status_code == 200, r.text
    assert mata_render and mata_render[-1]["hidden"] == {"grade", "lot", "origin", "supplier", "rak"}   # KODE R-11 + pemasok, STOK-1 + rak


async def test_wa_admin_tanpa_penyamaran(klien, kepala_admin, db, mata_render):
    so = await _so(db)
    r = await _kirim(klien, kepala_admin, so)
    assert r.status_code == 200, r.text
    assert mata_render[-1]["hidden"] == set()
