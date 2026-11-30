"""G3-C T9 — wewenang tulis & setujui harga jual butuh izin lihat harga jual (keputusan pemilik M39 a: pengguna tersamar
tidak mengajukan harga khusus / mengubah harga baris; M39 b: tidak menyetujui dokumen bernilai; editor peran
memperingatkan izin setujui tanpa izin lihat nominal).

Peran uji = kustom TANPA ACUAN; bandingannya peran yang sama + `nominal.harga_jual`.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _h(peran_tanpa_acuan, akun, sesi, izin, label):
    rid = await peran_tanpa_acuan(izin, label=label)
    return rid, await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)


async def test_G3C_T9_U1_setujui_dan_ubah_harga_ditolak_tanpa_lihat(klien, db, peran_tanpa_acuan, akun, sesi):
    so = {"id": f"so_g3c_t9_{uuid.uuid4().hex[:6]}", "number": "SO-G3C9", "entity_id": KSC, "customer_id": "c",
          "customer_name": "Toko", "status": "waiting_approval", "order_type": "regular", "grand_total": 1.0,
          "created_at": "2026-11-28T00:00:00+00:00", "items": []}
    await db.sales_orders.insert_one(dict(so))
    _, h = await _h(peran_tanpa_acuan, akun, sesi,
                    {"order": ["view", "approve", "override"], "price_approval": ["view", "create", "approve"],
                     "od_pricing": ["set_price", "lock"]}, "Penyetuju Tanpa Harga Uji")
    for metode, url, body in (("post", f"/api/sales-orders/{so['id']}/approve", {}),
                              ("post", "/api/price-approvals/apa-saja/approve", {})):
        r = await getattr(klien, metode)(url, headers=h, json=body)
        assert r.status_code == 403, (url, r.status_code, r.text)
        assert "Admin" in r.json().get("detail", "")   # kalimat manusia (standar Z6), bukan kode izin
    me = (await klien.get("/api/auth/me", headers=h)).json()["permissions"]
    assert "approve" not in (me.get("order") or [])
    # Tinjauan akhir G3 (I-4) — override bukan izin harga: tetap berlaku (alamat/termin/qty); ubah harga baris ditolak
    # di `so_override_service.apply` (uji `test_G3C_FX_I4_override`).
    assert "override" in (me.get("order") or [])
    assert "set_price" not in (me.get("od_pricing") or []) and "create" not in (me.get("price_approval") or [])


async def test_G3C_T9_U2_dengan_lihat_izin_berlaku(klien, peran_tanpa_acuan, akun, sesi):
    _, h = await _h(peran_tanpa_acuan, akun, sesi,
                    {"order": ["view", "approve"], "price_approval": ["view", "create"], "nominal": ["harga_jual"]},
                    "Penyetuju Berharga Uji")
    me = (await klien.get("/api/auth/me", headers=h)).json()["permissions"]
    assert "approve" in me["order"] and "create" in me["price_approval"]
    r = await klien.post("/api/sales-orders/tidak-ada/approve", headers=h, json={})
    assert r.status_code == 404, r.text   # lolos gerbang izin, berhenti di dokumen yang tidak ada


async def test_G3C_T9_U3_checkout_harga_khusus_ditolak_tanpa_lihat(klien, db, peran_tanpa_acuan, akun, sesi):
    from services import nominal
    u = {"role": await peran_tanpa_acuan({"order": ["view", "create"], "customer": ["view"], "product": ["view"]},
                                         label="Checkout Tanpa Harga Uji")}
    with pytest.raises(Exception) as e:
        await nominal.wajib_lihat(u, "harga_jual", "mengajukan harga khusus atau mengetik harga sample")
    assert getattr(e.value, "status_code", None) == 403
    assert "Visibilitas Nominal" in e.value.detail and "mengajukan harga khusus" in e.value.detail


async def test_G3C_T9_U4_ringkasan_peran_memperingatkan(klien, kepala_admin, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"order": ["view", "approve"]}, label="Ringkasan Tanpa Harga Uji")
    r = await klien.get(f"/api/access/roles/{rid}/summary", headers=kepala_admin)
    if r.status_code == 404:   # bentuk lama: ringkasan di dalam rincian peran
        r = await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)
    assert r.status_code == 200, r.text
    j = r.json()
    nom = (j.get("summary") or j).get("nominal")
    assert nom, j.keys()
    assert "Lihat harga jual & nilai penjualan" in nom["tersamar"]
    assert any("Setujui" in t and "Visibilitas Nominal" in t for t in nom["tidak_berlaku"])
