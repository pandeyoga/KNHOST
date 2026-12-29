"""G3 tinjauan akhir I-4 — override SO non-harga tetap jalan untuk "Admin Sales tanpa harga".

Dulu `PRASYARAT[("order","override")] = harga_jual` mencabut SELURUH override (alamat, tanggal, termin, catatan, qty,
tambah barang) dari peran tersamar — padahal M39 (a) hanya melarang mengubah HARGA baris, dan pemilik meminta "yang tidak
bisa dilihat hanya nominalnya saja". Kini override keluar dari `PRASYARAT`; server menuntut izin lihat harga jual
(`nominal.wajib_lihat`, 403 berkalimat) HANYA bila harga/diskon baris berubah. Usulan harga/diskon tetap menunggu
pemegang `order.approve_price_edit` (sudah ber-prasyarat).
"""
from __future__ import annotations

import datetime as dt
import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _peran_tanpa_harga(klien, kepala_admin, label: str) -> str:
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": label, "base_role": "sales_admin", "description": "uji I-4"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    role = (await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)).json()
    perms = {k: list(v) for k, v in role["permissions"].items()}
    assert "override" in perms["order"]
    perms["nominal"] = [a for a in perms.get("nominal", []) if a != "harga_jual"]
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"permissions": perms, "expected_version": role.get("version")})
    assert r.status_code == 200, r.text
    return rid


async def _so(db) -> str:
    sid = f"so_fxi4_{uuid.uuid4().hex[:6]}"
    await db.sales_orders.insert_one({
        "id": sid, "number": f"SO-FXI4-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": "cus_fxi4",
        "customer_name": "Toko I4", "status": "confirmed", "payment_term_code": "CBD",
        "grand_total": 6_160_500.0, "total_amount": 5_550_000.0,   # 10 × 555.000 + PPN 11 %
        "paid_total": 0, "payments": [], "fulfillment_method": "kirim", "order_type": "regular",
        "created_at": "2026-11-29T05:00:00+00:00", "updated_at": "2026-11-29T05:00:00+00:00",
        "items": [{"product_id": "prd_fxi4", "product_name": "Kain I4", "quantity": 10, "base_quantity": 10,
                   "price": 555_000.0, "discount_percent": 0, "unit": "meter", "base_unit": "meter"}]})
    return sid


async def test_G3C_FX_I4_U1_override_non_harga_boleh(klien, db, kepala_admin, akun, sesi):
    rid = await _peran_tanpa_harga(klien, kepala_admin, "AS tanpa harga I4 U1")
    h = await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)
    me = (await klien.get("/api/auth/me", headers=h)).json()["permissions"]
    assert "override" in me["order"], "izin efektif tetap memuat override (bukan izin harga)"
    sid = await _so(db)
    from services.book_date import tanggal_buku
    kirim = (dt.date.fromisoformat(tanggal_buku()) + dt.timedelta(days=5)).isoformat()   # tanggal lampau ditolak server
    r = await klien.post(f"/api/sales-orders/{sid}/changes", headers=h,
                         json={"header": {"notes": "Kirim pagi, hubungi PIC dulu", "delivery_date": kirim},
                               "note": "koreksi catatan kirim"})
    assert r.status_code == 200, r.text
    assert {c["field"] for c in r.json()["changes"]} >= {"notes", "delivery_date"}
    assert r.json()["status"] == "auto_applied" and not r.json().get("approval_permission")
    doc = await db.sales_orders.find_one({"id": sid}, {"_id": 0})
    assert doc["notes"] == "Kirim pagi, hubungi PIC dulu" and doc["items"][0]["price"] == 555_000.0
    sm = (await klien.get(f"/api/access/roles/{rid}/summary", headers=kepala_admin)).json()
    nom = (sm.get("summary") or sm)["nominal"]
    assert not any("Override" in t or "override" in t for t in nom["tidak_berlaku"]), nom["tidak_berlaku"]


@pytest.mark.parametrize("baris", [{"price": 500_000}, {"discount_percent": 5}])
async def test_G3C_FX_I4_U2_ubah_harga_ditolak_berkalimat(klien, db, kepala_admin, akun, sesi, baris):
    rid = await _peran_tanpa_harga(klien, kepala_admin, f"AS tanpa harga I4 U2 {list(baris)[0]}")
    h = await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)
    sid = await _so(db)
    r = await klien.post(f"/api/sales-orders/{sid}/changes", headers=h,
                         json={"lines": [{"product_id": "prd_fxi4", **baris}], "note": "uji ubah harga I-4"})
    assert r.status_code == 403, r.text
    assert "Visibilitas Nominal" in r.json()["detail"] and "harga" in r.json()["detail"]
    assert (await db.sales_orders.find_one({"id": sid}))["items"][0]["price"] == 555_000.0
    assert not await db.doc_amendments.find_one({"doc_id": sid, "status": "pending"})


async def test_G3C_FX_I4_U3_pemegang_harga_tetap_bisa_mengusulkan(klien, db, akun, sesi):
    h = await sesi(await akun("sales_admin", entitas=(KSC,)), entitas=KSC)
    sid = await _so(db)
    r = await klien.post(f"/api/sales-orders/{sid}/changes", headers=h,
                         json={"lines": [{"product_id": "prd_fxi4", "price": 500_000}], "note": "uji usul harga I-4"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending_approval" and r.json()["approval_permission"], "usul harga lahir menunggu pemegang order.approve_price_edit"


def test_G3C_FX_I4_U4_override_bukan_prasyarat():
    import nominal_registry as nr
    assert ("order", "override") not in nr.PRASYARAT
    assert nr.PRASYARAT[("order", "approve_price_edit")] == "harga_jual"   # penyetuju harga tetap wajib melihat
