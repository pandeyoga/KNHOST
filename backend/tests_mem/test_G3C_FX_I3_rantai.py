"""G3 tinjauan akhir I-3 — rantai harga tidak bocor lewat kunci turunan (M36 d).

Bukti tinjauan (probe `test_probe_rantai.py`): `/price-approvals` menyamarkan `normal_price`/`requested_price`, tetapi
`savings_per_unit` lolos (pengecualian pola `unit$`) dan `discount_percent` sengaja tetap (M36 c) → 24.000 ÷ 20 % =
harga normal Rp120.000, diminta Rp96.000 — tepat. Sejenis: `price_per_unit`, `previous_price_per_unit` (negosiasi
Pesanan Khusus), `excess` (uang pembatalan SO yang pindah ke titipan).

Kini keempat kunci eksplisit di `KUNCI_PENJUALAN`, `savings` masuk `POLA_UANG`, dan pengecualian `unit$`/`^unit`
tidak lagi mengecualikan kunci berakar uang (`…price_per_unit`, `unit_price_net`). Diskon % tetap terbaca (M36 c) —
tanpa satu pun harga, persentase tidak membuka harga.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
MASK = "••••"


@pytest.mark.parametrize("kunci", ["savings_per_unit", "price_per_unit", "previous_price_per_unit", "excess",
                                   "unit_price_net", "cost_per_unit", "harga_per_unit", "savings_total"])
def test_G3C_FX_I3_U1_kunci_turunan_harga_tersamar(kunci):
    from services import nominal
    hasil = nominal.samarkan({"id": "x", kunci: 24000.0}, "dokumen_penjualan", frozenset({"harga_jual"}))
    assert hasil[kunci] == MASK, kunci


@pytest.mark.parametrize("kunci,nilai", [("discount_percent", 20.0), ("unit", "yard"), ("base_unit", "yard"),
                                         ("qty_per_unit", 3), ("rolls_per_unit", 2), ("unit_factor", 0.9144),
                                         ("ppn_rate", 11)])
def test_G3C_FX_I3_U2_kunci_bukan_uang_tetap(kunci, nilai):
    """Persempitan `unit$` tidak menyamarkan satuan, faktor, qty per satuan, tarif, atau diskon % (M36 c)."""
    from services import nominal
    hasil = nominal.samarkan({"id": "x", kunci: nilai, "grand_total": 1.0}, "dokumen_penjualan",
                             frozenset({"harga_jual"}))
    assert hasil[kunci] == nilai and hasil["grand_total"] == MASK, kunci


async def test_G3C_FX_I3_U3_harga_khusus_tanpa_turunan(klien, db, peran_tanpa_acuan, akun, sesi):
    pid = f"pa_fxi3_{uuid.uuid4().hex[:6]}"
    await db.price_approvals.insert_one({
        "id": pid, "number": f"HK-FXI3-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": "c1",
        "customer_name": "Toko RT", "product_id": "p1", "product_name": "Kain RT", "normal_price": 120000.0,
        "requested_price": 96000.0, "unit": "yard", "status": "pending", "source": "sales", "scope": "standing",
        "created_at": "2026-11-29T05:00:00+00:00", "updated_at": "2026-11-29T05:00:00+00:00"})
    rid = await peran_tanpa_acuan({"price_approval": ["view"], "order": ["view"]}, label="FX I3 tanpa nominal")
    h = await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)
    r = await klien.get("/api/price-approvals", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    rows = body.get("items") if isinstance(body, dict) else body
    row = next(x for x in rows if x.get("id") == pid)
    assert row["normal_price"] == MASK and row["requested_price"] == MASK
    assert row["savings_per_unit"] == MASK, "selisih per satuan membuka harga bersama diskon %"
    assert row["discount_percent"] == 20.0 and row["unit"] == "yard"           # M36 c: persentase tetap
    assert "24000" not in r.text and "120000" not in r.text and "96000" not in r.text
