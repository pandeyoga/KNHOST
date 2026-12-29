"""G3 tinjauan akhir M-2 — galat di langkah PENYAMARAN middleware respons tidak lagi mengirim badan asli.

Dulu satu `try` membungkus urai JSON DAN penyamaran (`services/redaksi_respons.py`), dengan `except ValueError: content =
body`: bila redaktor melempar `ValueError`, respons asli (angka utuh) terkirim ke peran yang seharusnya tersamar. Kini
`try` hanya untuk urai JSON (badan bukan JSON tetap diteruskan apa adanya); galat penyamaran = gagal-tertutup (500
berkalimat, tanpa badan asli).
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def test_G3C_FX_M2_U1_galat_penyamaran_tidak_mengirim_badan_asli(klien, db, peran_tanpa_acuan, akun, sesi,
                                                                       monkeypatch):
    sid = f"so_fxm2_{uuid.uuid4().hex[:6]}"
    await db.sales_orders.insert_one({
        "id": sid, "number": f"SO-FXM2-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": "c",
        "customer_name": "Toko M2", "status": "approved", "order_type": "regular", "grand_total": 9876543.0,
        "created_at": "2026-11-29T05:00:00+00:00", "items": []})
    rid = await peran_tanpa_acuan({"order": ["view"]}, label="FX M2 tanpa nominal")
    h = await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)
    from services import nominal

    def _rusak(*_a, **_k):
        raise ValueError("redaktor rusak (uji M-2)")
    monkeypatch.setattr(nominal, "samarkan_jalur", _rusak)
    r = await klien.get(f"/api/sales-orders/{sid}", headers=h)
    assert r.status_code == 500, (r.status_code, r.text[:200])
    assert "9876543" not in r.text and "Toko M2" not in r.text
    assert "disamarkan" in r.json()["detail"]


async def test_G3C_FX_M2_U2_tanpa_galat_tetap_tersamar(klien, db, peran_tanpa_acuan, akun, sesi):
    sid = f"so_fxm2_{uuid.uuid4().hex[:6]}"
    await db.sales_orders.insert_one({
        "id": sid, "number": f"SO-FXM2-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": "c",
        "customer_name": "Toko M2", "status": "approved", "order_type": "regular", "grand_total": 9876543.0,
        "created_at": "2026-11-29T05:00:00+00:00", "items": []})
    rid = await peran_tanpa_acuan({"order": ["view"]}, label="FX M2 tanpa nominal b")
    h = await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)
    r = await klien.get(f"/api/sales-orders/{sid}", headers=h)
    assert r.status_code == 200 and r.json()["grand_total"] == "••••"
