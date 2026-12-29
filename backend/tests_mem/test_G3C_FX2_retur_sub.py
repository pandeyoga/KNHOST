"""G3 tinjauan ulang (putaran susulan) — sisa I-2 (retur jual).

Bukti peninjau (`scratchpad/g3fin/probe-izin2/test_probe2_retur_sub.py`, `test_probe2_sapuan_status.py`):
* `GET /sales-returns/{id}/replacement` → `obligation[].unit_price_base` & `value` utuh (panel Pesanan pengganti);
* `GET /sales-returns/{id}/timeline` → "Nota Kredit Rp 3.331.290" utuh;
* respons aksi `POST /sales-returns/{id}/submit` (layar menampilkan dokumen segar) → harga baris & total utuh.

Kini seluruh `^/api/sales-returns(/|$)` terdaftar; dikecualikan HANYA rute pembuatan yang memantulkan qty/masukan
(`returnable`, `eligible-orders`, `cutloss/simulate`, `discount/simulate`) dan `/{id}/logistics` (ongkir = biaya
logistik, bukan harga jual; layar menyimpan ulang isian ongkir → penanda akan menjadi 0, lihat laporan).
"""
from __future__ import annotations

import re
import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
MASK = "••••"
TOK = re.compile(r"111\.?043|3\.?331\.?290|7\.?765\.?237|6\.?995\.?709")


async def _peran_tanpa_harga(klien, kepala_admin, label: str) -> str:
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": label, "base_role": "sales_admin", "description": "uji susulan"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    role = (await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)).json()
    perms = {k: list(v) for k, v in role["permissions"].items()}
    perms["nominal"] = [a for a in perms.get("nominal", []) if a != "harga_jual"]
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"permissions": perms, "expected_version": role.get("version")})
    assert r.status_code == 200, r.text
    return rid


async def _retur(db, status: str) -> dict:
    """SO konsisten 63 × Rp111.043 = Rp6.995.709 (+PPN = Rp7.765.237); retur 30 yd × Rp111.043 = Rp3.331.290."""
    cust = await db.customers.find_one({"entity_id": KSC}, {"_id": 0}) or {}
    prod = await db.products.find_one({}, {"_id": 0}) or {}
    pid = prod.get("id", "p_fx2r")
    sid = f"so_fx2r_{uuid.uuid4().hex[:6]}"
    await db.sales_orders.insert_one({
        "id": sid, "number": f"SO-FX2R-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": cust.get("id", "c"),
        "customer_name": "Toko R", "status": "shipped", "order_type": "regular", "grand_total": 7765237.0,
        "total_amount": 6995709.0, "ppn_amount": 769528.0, "created_at": "2026-11-01T00:00:00+00:00",
        "items": [{"product_id": pid, "product_name": "K", "quantity": 63, "unit": prod.get("base_unit") or "yard",
                   "price": 111043.0, "subtotal": 6995709.0, "line_total": 6995709.0}]})
    cn = f"cn_fx2r_{uuid.uuid4().hex[:6]}"
    await db.credit_notes.insert_one({"id": cn, "number": f"NK-FX2R-{cn[-6:]}", "gross_amount": 3331290.0,
                                      "entity_id": KSC})
    rid = f"sr_fx2r_{uuid.uuid4().hex[:6]}"
    doc = {"id": rid, "number": f"RJ-FX2R-{uuid.uuid4().hex[:12]}", "order_id": sid, "order_number": "SO-FX2R",
           "entity_id": KSC, "customer_id": cust.get("id", "c"), "customer_name": "Toko R", "status": status,
           "return_type": "penggantian", "total_refund": 3331290.0, "credit_note_amount": 3331290.0,
           "created_at": "2026-11-29T05:00:00+00:00", "created_by": "x",
           "items": [{"product_id": pid, "product_name": "K", "quantity_returned": 30, "unit": "yard",
                      "price": 111043.0, "unit_price": 111043.0, "line_total": 3331290.0}]}
    if status == "settled":
        doc.update(settled_at="2026-11-29T06:00:00+00:00", settled_by="fin", outcome="refund", credit_note_id=cn,
                   credit_note_number=f"NK-FX2R-{cn[-6:]}")
    await db.sales_returns.insert_one(doc)
    return doc


async def test_G3C_FX2_R1_sub_rute_retur_tersamar(klien, db, kepala_admin, akun, sesi):
    h = await sesi(await akun(await _peran_tanpa_harga(klien, kepala_admin, "AS tanpa harga FX2 R1"),
                              entitas=(KSC,)), entitas=KSC)
    for status in ("draft", "settled"):
        ret = await _retur(db, status)
        for sub in ("replacement", "timeline", "disposition", "quarantine", ""):
            url = f"/api/sales-returns/{ret['id']}" + (f"/{sub}" if sub else "")
            r = await klien.get(url, headers=h)
            assert r.status_code == 200, (url, r.text[:200])
            assert not TOK.search(r.text), (status, sub, TOK.search(r.text).group(0))
        ob = (await klien.get(f"/api/sales-returns/{ret['id']}/replacement", headers=h)).json()["obligation"][0]
        assert ob["unit_price_base"] == MASK and ob["value"] == MASK and ob["qty_base"] == 30.0   # qty tetap


async def test_G3C_FX2_R2_respons_aksi_retur_tersamar(klien, db, kepala_admin, akun, sesi):
    h = await sesi(await akun(await _peran_tanpa_harga(klien, kepala_admin, "AS tanpa harga FX2 R2"),
                              entitas=(KSC,)), entitas=KSC)
    ret = await _retur(db, "draft")
    r = await klien.post(f"/api/sales-returns/{ret['id']}/submit", headers=h, json={})
    assert r.status_code == 200, r.text
    assert not TOK.search(r.text), TOK.search(r.text).group(0)
    assert r.json()["items"][0]["quantity_returned"] == 30


def test_G3C_FX2_R3_pengecualian_retur_hanya_rute_pembuatan():
    from services import nominal
    for p in ("/api/sales-returns", "/api/sales-returns/sr_1", "/api/sales-returns/sr_1/replacement",
              "/api/sales-returns/sr_1/timeline", "/api/sales-returns/sr_1/submit", "/api/sales-returns/status-counts",
              "/api/sales-returns/meta/complaint-reasons", "/api/sales-returns/sr_1/cutloss/c1/split-preview"):
        assert nominal.jalur_untuk(p) == "dokumen_penjualan", p
    for p in ("/api/sales-returns/returnable", "/api/sales-returns/eligible-orders",
              "/api/sales-returns/cutloss/simulate", "/api/sales-returns/discount/simulate",
              "/api/sales-returns/sr_1/logistics"):
        assert nominal.jalur_untuk(p) is None, p
