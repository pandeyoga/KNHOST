"""G3 tinjauan ulang (putaran susulan) — Meja Sample: antrean JUMLAH bernilai baris.

Bukti peninjau (`scratchpad/g3fin/probe-izin2/test_probe2_sapuan_status.py`): `GET /sample-orders/desk` antrean jumlah
(`siap_gudang`, `di_gudang`, `kirim_ambil`, `selesai` — dulu terdaftar `None`) membawa `grand_total`/`paid_total`/harga
baris (`routers/sample_orders.py` `_rows`). Kini berkelompok harga jual: baris disamarkan, nilai antrean & baris (jumlah
pesanan) tetap angka, antrean tidak diberi `value_masked`.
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


async def test_G3C_FX2_S1_meja_sample_antrean_jumlah_tersamar(klien, db, kepala_admin, akun, sesi):
    h = await sesi(await akun(await _peran_tanpa_harga(klien, kepala_admin, "AS tanpa harga FX2 S1"),
                              entitas=(KSC,)), entitas=KSC)
    sid = f"so_fx2s_{uuid.uuid4().hex[:6]}"
    await db.sales_orders.insert_one({
        "id": sid, "number": f"SOS-FX2S-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": "c",
        "customer_name": "Toko Sampel", "status": "confirmed", "order_type": "sample", "sample_billing": "paid",
        "grand_total": 7765237.0, "paid_total": 3331290.0, "created_at": "2026-11-29T05:00:00+00:00",
        "updated_at": "2026-11-29T05:00:00+00:00",
        "items": [{"product_id": "p", "product_name": "K", "quantity": 63, "unit": "yard", "price": 111043.0,
                   "sample_price_per_unit": 111043.0, "subtotal": 6995709.0, "is_sample": True}]})
    r = await klien.get("/api/sample-orders/desk", headers=h)
    assert r.status_code == 200, r.text
    assert not TOK.search(r.text), TOK.search(r.text).group(0)
    q = next(x for x in r.json()["queues"] if x["id"] == "di_gudang")
    row = next(x for x in q["rows"] if x["ref_id"] == sid)
    assert row["grand_total"] == MASK and row["paid_total"] == MASK
    assert q["value_kind"] == "count" and isinstance(q["count"], int) and "value_masked" not in q   # jumlah tetap
    assert "harga_jual" in (r.headers.get("x-kn-nominal-hidden") or "")
    h0 = await sesi(await akun("sales_admin", entitas=(KSC,)), entitas=KSC)
    q0 = next(x for x in (await klien.get("/api/sample-orders/desk", headers=h0)).json()["queues"]
              if x["id"] == "di_gudang")
    assert next(x for x in q0["rows"] if x["ref_id"] == sid)["grand_total"] == 7765237.0
