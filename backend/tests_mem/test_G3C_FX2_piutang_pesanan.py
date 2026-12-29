"""G3 tinjauan ulang (putaran susulan) — M36 (d): sisa tagihan & nominal kwitansi PER PESANAN ikut tersamar bila harga jual
tersamar (keputusan pemilik, `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` M36 d: "angka dalam satu rantai
disamarkan bersama").

Bukti peninjau (`scratchpad/g3fin/probe-izin2/test_probe2_ar_paths.py`, `test_probe2_journey*.py`): untuk "Admin Sales
tanpa harga" dengan SO terkirim + piutang terbuka, angka per pesanan utuh di rekening koran (JSON & cetak), naskah
pengingat, jadwal tagihan, Meja Kredit "Jatuh tempo" (`lines[].outstanding`), daftar tagih & pengingat tagih, kalimat
status kredit ("… senilai Rp …"), capaian insentif (`sisa_piutang`), dan alur pesanan ("Sisa tagihan 4.442.002" tanpa
"Rp" + `ar_ledger`). Kwitansi (`CETAK["ar_receipt"]`) kini berkelompok harga jual + piutang seperti nota kredit.

TIDAK di putaran ini (pertanyaan pemilik): angka per PELANGGAN (`credit.ar_outstanding`, `exposure`, `overdue_amount`,
`total_outstanding` Meja Kredit) tetap kelompok `piutang` — uji U6 menegaskan angka itu masih terbaca.
"""
from __future__ import annotations

import re
import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
MASK = "••••"
TOK = re.compile(r"7\.?773\.?119|4\.?442\.?002|3\.?331\.?117")


def _bocor(o, path=""):
    out = []
    if isinstance(o, dict):
        for k, v in o.items():
            out += _bocor(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            out += _bocor(v, f"{path}[{i}]")
    elif TOK.search(str(o)):
        out.append((path, str(o)[:160]))
    return out


async def _peran_tanpa_harga(klien, kepala_admin, label: str) -> str:
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": label, "base_role": "sales_admin", "description": "uji M36 d"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    role = (await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)).json()
    perms = {k: list(v) for k, v in role["permissions"].items()}
    perms["nominal"] = [a for a in perms.get("nominal", []) if a != "harga_jual"]
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"permissions": perms, "expected_version": role.get("version")})
    assert r.status_code == 200, r.text
    return rid


async def _terkirim_piutang(db, u: dict) -> dict:
    """SO terkirim Rp7.773.119, belum dibayar, jatuh tempo lewat; jurnal surat jalan membentuk piutang."""
    from services import gl_service as gl
    cust = await db.customers.find_one({"entity_id": KSC}, {"_id": 0}) or {}
    cid = cust.get("id") or "cus_fx2"
    sid = f"so_fx2p_{uuid.uuid4().hex[:6]}"
    so = {"id": sid, "number": f"SO-FX2P-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": cid,
          "customer_name": cust.get("name") or "Toko FX2", "status": "shipped", "order_type": "regular",
          "payment_status": "unpaid", "grand_total": 7773119.0, "total_amount": 7002809.0, "dpp": 7002809.0,
          "ppn_rate": 11, "ppn_amount": 770310.0, "paid_total": 0.0, "payments": [], "is_pkp": True,
          "payment_term_code": "NET30", "payment_term_days": 30, "due_date": "2026-10-25",
          "created_at": "2026-09-20T05:00:00+00:00", "updated_at": "2026-11-29T05:00:00+00:00",
          "confirmed_at": "2026-09-20T05:00:00+00:00", "shipped_at": "2026-09-25T05:00:00+00:00",
          "sales_name": "Sales Uji", "created_by_id": u["id"], "sales_id": u["id"],
          "items": [{"product_id": "p_fx2", "product_name": "Kain FX2", "quantity": 63, "unit": "yard",
                     "price": 111043.0, "line_total": 7002809.0, "subtotal": 7002809.0}]}
    await db.sales_orders.insert_one(dict(so))
    shid = f"shp_fx2p_{uuid.uuid4().hex[:6]}"
    await db.shipments.insert_one({"id": shid, "shipment_no": f"SJ-FX2P-{uuid.uuid4().hex[:12]}", "order_id": sid,
                                   "entity_id": KSC, "customer_id": cid, "status": "dispatched",
                                   "rolls": [{"roll_id": "r_fx2", "length": 63.0}],
                                   "created_at": "2026-09-25T05:00:00+00:00"})
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": 7773119.0, "credit": 0.0},
                                  {"account_code": "4-1000", "debit": 0.0, "credit": 7773119.0}],
                           description="uji SJ", date="2026-09-25T03:00:00+00:00", source_type="shipment_revenue",
                           source_id=shid, entity_id=KSC, created_by="system", source_label="SJ-FX2P",
                           ref={"order_id": sid, "order_number": so["number"]})
    return so


async def _sesi(klien, db, kepala_admin, akun, sesi, label):
    u = await akun(await _peran_tanpa_harga(klien, kepala_admin, label), entitas=(KSC,))
    so = await _terkirim_piutang(db, u)
    return await sesi(u, entitas=KSC), so


async def test_G3C_FX2_U1_rekening_koran_dan_naskah_pengingat(klien, db, kepala_admin, akun, sesi):
    h, so = await _sesi(klien, db, kepala_admin, akun, sesi, "AS tanpa harga FX2 U1")
    cid = so["customer_id"]
    q = f"entity_id={KSC}&from=2026-09-01&to=2026-11-30"
    r = await klien.get(f"/api/customers/{cid}/statement?{q}", headers=h)
    assert r.status_code == 200, r.text
    assert not _bocor(r.json()), _bocor(r.json())
    assert r.json()["closing_balance"] == MASK and r.headers.get("x-kn-nominal-hidden")
    r = await klien.get(f"/api/customers/{cid}/statement.pdf?{q}&format=html", headers=h)
    assert r.status_code == 200 and not TOK.search(r.text) and "Rp ••••" in r.text
    r = await klien.get(f"/api/customers/{cid}/reminder-text?entity_id={KSC}", headers=h)
    assert r.status_code == 200, r.text
    assert not _bocor(r.json()), _bocor(r.json())
    assert "Rp ••••" in r.json()["text"] and so["number"] in r.json()["text"] and r.json()["total"] == MASK


async def test_G3C_FX2_U2_jadwal_tagihan_daftar_tagih_dan_meja_kredit(klien, db, kepala_admin, akun, sesi):
    h, so = await _sesi(klien, db, kepala_admin, akun, sesi, "AS tanpa harga FX2 U2")
    cid = so["customer_id"]
    for url in (f"/api/customers/{cid}/billing-schedule?entity_id={KSC}", "/api/collection-worklist",
                "/api/collection-reminders?days_ahead=60"):
        r = await klien.get(url, headers=h)
        assert r.status_code == 200, (url, r.text)
        assert not _bocor(r.json()), (url, _bocor(r.json()))
    bs = (await klien.get(f"/api/customers/{cid}/billing-schedule?entity_id={KSC}", headers=h)).json()
    assert bs["totals"]["outstanding"] == MASK and isinstance(bs["total"], int)   # jumlah baris tetap angka
    r = await klien.get("/api/credit-desk?queue=jatuh_tempo", headers=h)
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["items"] if any(ln.get("order_id") == so["id"] for ln in x.get("lines") or []))
    ln = next(ln for ln in row["lines"] if ln["order_id"] == so["id"])
    assert ln["outstanding"] == MASK, ln
    # angka per PELANGGAN tetap kelompok piutang (pertanyaan pemilik) — angka, bukan penanda (≥ SO uji ini)
    assert isinstance(row["total_outstanding"], float) and row["total_outstanding"] >= 7773119.0


async def test_G3C_FX2_U3_status_kredit_kalimat_dan_capaian(klien, db, kepala_admin, akun, sesi):
    h, so = await _sesi(klien, db, kepala_admin, akun, sesi, "AS tanpa harga FX2 U3")
    r = await klien.get(f"/api/customers/{so['customer_id']}/credit-status", headers=h)
    assert r.status_code == 200, r.text
    kalimat = [*r.json()["reasons"], *[x.get("message", "") for x in (r.json()["gate"].get("reasons") or [])]]
    assert kalimat and all(not TOK.search(k) for k in kalimat), kalimat
    assert any("Rp ••••" in k for k in kalimat)
    r = await klien.get("/api/incentive/achievement", headers=h)
    if r.status_code == 200:   # Admin Sales bawaan memegang incentive.view
        hits = [p for p in _bocor(r.json()) if "sisa_piutang" in p[0] or "lewat_tempo" in p[0]]
        assert not hits, hits


async def test_G3C_FX2_U4_alur_pesanan_sisa_tagihan(klien, db, kepala_admin, akun, sesi):
    h, so = await _sesi(klien, db, kepala_admin, akun, sesi, "AS tanpa harga FX2 U4")
    r = await klien.get(f"/api/sales-orders/{so['id']}/journey", headers=h)
    assert r.status_code == 200, r.text
    assert not _bocor(r.json()), _bocor(r.json())
    step = next(s for s in r.json()["steps"] if s["key"] == "dibayar")
    assert step["detail"] == "Sisa tagihan Rp ••••", step
    # bayar sebagian: sisa 7.773.119 − 3.331.117 = 4.442.002 (turunan tanpa "Rp" dulu lolos)
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"paid_total": 3331117.0, "payment_status": "partial",
                                                                 "payments": [{"amount": 3331117.0}]}})
    r = await klien.get(f"/api/sales-orders/{so['id']}/journey", headers=h)
    assert not _bocor(r.json()), _bocor(r.json())


async def test_G3C_FX2_U5_kwitansi_berkelompok_harga_jual(klien):
    import nominal_registry as nr
    assert nr.CETAK["ar_receipt"] == ("harga_jual", "piutang")
    from services import doc_print_inventory as inv
    rk = next(m for m in inv.OTHER_ENGINES if m["nama"] == "Rekening koran pelanggan")
    assert rk["nominal"] == ("harga_jual", "piutang") and rk["penjaga"] == "tersamar"
    assert inv.pelanggaran() == []


async def test_G3C_FX2_U6_angka_per_pelanggan_tetap_piutang_dan_bawaan_utuh(klien, db, kepala_admin, akun, sesi):
    h, so = await _sesi(klien, db, kepala_admin, akun, sesi, "AS tanpa harga FX2 U6")
    c = (await klien.get(f"/api/customers/{so['customer_id']}/360", headers=h)).json()
    assert isinstance((c.get("credit") or {}).get("ar_outstanding"), (int, float)), "per pelanggan = piutang (tunda)"
    h0 = await sesi(await akun("sales_admin", entitas=(KSC,)), entitas=KSC)
    r = await klien.get(f"/api/customers/{so['customer_id']}/reminder-text?entity_id={KSC}", headers=h0)
    assert "7.773.119" in r.json()["text"], "peran bawaan tetap melihat angka utuh"
