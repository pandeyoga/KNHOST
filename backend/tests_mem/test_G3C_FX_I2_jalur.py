"""G3 tinjauan akhir I-2 — layar harga jual yang dilewati `JALUR` kini tersamar untuk "Admin Sales tanpa harga".

Bukti tinjauan (probe sapuan semua GET + `test_probe_cetak_lama.py`): `/sales-returns` (nilai nota kredit, harga baris,
total refund), `/reports/{summary,top-customers,order-velocity,reservation-funnel}` (omzet — M36 b), Jejak Dokumen
(`trace`, `refs`, `relations`, `trace-search`, cetak jejak: simpul SO membawa total), dan
`/sales-admin/orders/{id}/fulfillment` (`order_preview`) mengirim angka utuh.

Kini: JALUR baru (retur jual = dokumen penjualan; empat laporan = KPI penjualan; pratinjau pemenuhan & relasi SO =
dokumen penjualan) + mekanisme jejak (`doc_refs_service.redact_node`) tersambung ke kelompok nominal jenis dokumen
(`nominal_registry.JEJAK` / `CETAK`): nominal "••••", tombol buka simpul TETAP hidup (beda dengan PK-17 yang menutup
simpul modul yang tidak boleh dilihat). Qty, jumlah, status tetap angka/teks. Peran bawaan tetap utuh.
"""
from __future__ import annotations

import json
import re
import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
MASK = "••••"
ANGKA = ("7773119", "7.773.119", "7002809", "7.002.809", "111043", "111.043", "770310", "3331117", "3.331.117")
RP_ANGKA = re.compile(r"Rp\s?-?\d")


def _bocor(txt: str):
    return [a for a in ANGKA if a in txt]


async def _peran_tanpa_harga(klien, kepala_admin, label: str) -> str:
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": label, "base_role": "sales_admin", "description": "uji I-2"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    role = (await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)).json()
    perms = {k: list(v) for k, v in role["permissions"].items()}
    perms["nominal"] = [a for a in perms.get("nominal", []) if a != "harga_jual"]
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"permissions": perms, "expected_version": role.get("version")})
    assert r.status_code == 200, r.text
    return rid


async def _data(db) -> dict:
    cust = await db.customers.find_one({"entity_id": KSC}, {"_id": 0}) or {}
    cid = cust.get("id") or "cus_fxi2"
    sid = f"so_fxi2_{uuid.uuid4().hex[:6]}"
    rid = f"sr_fxi2_{uuid.uuid4().hex[:6]}"
    so = {"id": sid, "number": f"SO-FXI2-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": cid,
          "customer_name": cust.get("name") or "Toko I2", "customer_city": "Solo", "status": "submitted",
          "order_type": "regular", "payment_status": "partial", "grand_total": 7773119.0, "total_amount": 7002809.0,
          "dpp": 7002809.0, "ppn_rate": 11, "ppn_amount": 770310.0, "paid_total": 3331117.0,
          "created_at": "2026-11-29T05:00:00+00:00", "updated_at": "2026-11-29T05:00:00+00:00",
          "sales_name": "Sales Uji", "created_by": "sales@kainnusantara.id",
          "items": [{"product_id": "p_fxi2", "product_name": "Kain I2", "sku": "I2-1", "quantity": 63, "unit": "yard",
                     "price": 111043.0, "line_total": 7002809.0, "subtotal": 7002809.0}],
          "refs": [{"rel": "child", "doc_type": "sales_return", "doc_id": rid, "note": "retur Rp 3.331.117"}]}
    await db.sales_orders.insert_one(dict(so))
    await db.sales_returns.insert_one({
        "id": rid, "number": f"RJ-FXI2-{uuid.uuid4().hex[:12]}", "order_id": sid, "order_number": so["number"],
        "entity_id": KSC, "customer_id": cid, "customer_name": so["customer_name"], "status": "pending",
        "total_refund": 3331117.0, "total_amount": 3331117.0, "credit_note_amount": 3331117.0,
        "created_at": "2026-11-29T05:00:00+00:00", "created_by": "sales@kainnusantara.id",
        "items": [{"product_id": "p_fxi2", "quantity_returned": 30, "unit": "yard", "price": 111043.0}],
        "refs": [{"rel": "parent", "doc_type": "sales_order", "doc_id": sid}]})
    return {"so": so, "rid": rid}


async def _sesi_tersamar(klien, kepala_admin, akun, sesi, label):
    return await sesi(await akun(await _peran_tanpa_harga(klien, kepala_admin, label), entitas=(KSC,)), entitas=KSC)


async def test_G3C_FX_I2_U1_retur_jual_tersamar(klien, db, kepala_admin, akun, sesi):
    d = await _data(db)
    h = await _sesi_tersamar(klien, kepala_admin, akun, sesi, "AS tanpa harga I2 U1")
    r = await klien.get(f"/api/sales-returns?order_id={d['so']['id']}", headers=h)
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["items"] if x["id"] == d["rid"])
    assert row["credit_note_amount"] == MASK and row["total_refund"] == MASK and row["items"][0]["price"] == MASK
    assert row["items"][0]["quantity_returned"] == 30 and row["status"] == "pending"   # qty & status tetap
    assert not _bocor(r.text) and r.headers.get("x-kn-nominal-hidden") == "harga_jual"
    det = await klien.get(f"/api/sales-returns/{d['rid']}", headers=h)
    assert det.status_code == 200, det.text
    assert det.json()["total_refund"] == MASK and not _bocor(det.text)
    # jalur pembuatan retur (qty "remaining" terkirim, pemilih SO) TIDAK disamarkan — pekerjaan non-harga tetap jalan.
    # Putaran susulan: hitungan status & kamus kini ikut awalan terdaftar (tanpa angka uang; uji FX2 R3).
    from services import nominal
    for p in ("/api/sales-returns/returnable", "/api/sales-returns/eligible-orders"):
        assert nominal.jalur_untuk(p) is None, p


async def test_G3C_FX_I2_U2_laporan_penjualan_tersamar(klien, db, kepala_admin, akun, sesi):
    await _data(db)
    h = await _sesi_tersamar(klien, kepala_admin, akun, sesi, "AS tanpa harga I2 U2")
    for url in ("/api/reports/summary", "/api/reports/top-customers", "/api/reports/order-velocity",
                "/api/reports/reservation-funnel"):
        r = await klien.get(url, headers=h)
        assert r.status_code == 200, (url, r.text)
        assert not _bocor(r.text), (url, _bocor(r.text))
        assert r.headers.get("x-kn-nominal-hidden") == "harga_jual", url
    s = (await klien.get("/api/reports/summary", headers=h)).json()
    assert s["monthly_revenue"] == MASK and isinstance(s["orders_today"], int)       # jumlah pesanan tetap angka
    f = (await klien.get("/api/reports/reservation-funnel", headers=h)).json()
    assert isinstance(f["total_orders"], int) and all(isinstance(x["count"], int) for x in f["funnel"])


async def test_G3C_FX_I2_U3_jejak_dokumen_tersamar_tombol_buka_tetap(klien, db, kepala_admin, akun, sesi):
    d = await _data(db)
    so = d["so"]
    h = await _sesi_tersamar(klien, kepala_admin, akun, sesi, "AS tanpa harga I2 U3")
    tr = await klien.get(f"/api/documents/trace/sales_order/{so['id']}", headers=h)
    assert tr.status_code == 200, tr.text
    assert not _bocor(tr.text), _bocor(tr.text)
    a = tr.json()["anchor"]
    assert a["amount"] == MASK and a.get("can_open") is not False and not a.get("amount_hidden")
    assert a["number"] == so["number"] and a["title"] == so["customer_name"]
    assert all(not RP_ANGKA.search(e.get("note") or "") for e in tr.json()["edges"])
    rf = await klien.get(f"/api/documents/refs/sales_order/{so['id']}", headers=h)
    assert rf.status_code == 200 and not _bocor(rf.text) and rf.json()["anchor"]["amount"] == MASK
    ts = await klien.get(f"/api/documents/trace-search?q={so['number']}", headers=h)
    assert ts.status_code == 200 and not _bocor(ts.text)
    assert next(n for n in ts.json() if n["doc_id"] == so["id"])["amount"] == MASK
    rl = await klien.get(f"/api/documents/relations/sales_order/{so['id']}", headers=h)
    assert rl.status_code == 200 and not _bocor(rl.text), _bocor(rl.text)
    pr = await klien.get(f"/api/documents/trace/sales_order/{so['id']}/print?format=html", headers=h)
    assert pr.status_code == 200 and not _bocor(pr.text) and "Rp ••••" in pr.text
    # peran Admin Sales bawaan tetap melihat angka utuh
    h0 = await sesi(await akun("sales_admin", entitas=(KSC,)), entitas=KSC)
    a0 = (await klien.get(f"/api/documents/trace/sales_order/{so['id']}", headers=h0)).json()["anchor"]
    assert a0["amount"] == 7773119.0


async def test_G3C_FX_I2_U4_pratinjau_pemenuhan_tersamar(klien, db, kepala_admin, akun, sesi):
    d = await _data(db)
    h = await _sesi_tersamar(klien, kepala_admin, akun, sesi, "AS tanpa harga I2 U4")
    r = await klien.get(f"/api/sales-admin/orders/{d['so']['id']}/fulfillment", headers=h)
    assert r.status_code == 200, r.text
    assert not _bocor(r.text), _bocor(r.text)
    assert json.dumps(r.json().get("order_preview") or {}, ensure_ascii=False).count(MASK) >= 1


def test_G3C_FX_I2_U5_setiap_jenis_jejak_terklasifikasi():
    """Setiap jenis dokumen Jejak terklasifikasi nominalnya: lewat jenis cetak padanannya (`CETAK`) atau `JEJAK`."""
    import nominal_registry as nr
    from services import doc_refs_service as refs
    belum = [t for t in refs.DOC_TYPES if t not in nr.JEJAK and not refs.pdf_type_of(t)]
    assert not belum, f"jenis Jejak Dokumen tanpa kelompok nominal (nominal_registry.JEJAK): {belum}"
    assert not sorted(set(nr.JEJAK) - set(refs.DOC_TYPES)), "klasifikasi Jejak basi"
    for kel in nr.JEJAK.values():
        assert set(kel or ()) <= set(nr.KELOMPOK)
