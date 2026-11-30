"""G3 tinjauan ulang (putaran susulan 2) — sisa M36 (d) di Meja Kredit & capaian, amplop skalar, hitungan `total`,
kwitansi.

Bukti peninjau (`scratchpad/g3fin/probe-izin3/test_probe3_amplop*.py`, `test_probe3_salah_samar.py`,
`test_probe3_capaian_sumber.py`):
* Meja Kredit antrean `denda` (`base_amount`, `explain` "2% × Rp 4.442.002 × 1 bulan") dan `janji_bayar`
  (`promise_amount`) utuh — jenis `meja_kredit` dulu daftar-boleh (hanya `lines` + tiga jenis baris), jadi gagal-terbuka
  untuk antrean/baris lain. Kini gagal-tertutup: SEMUA baris tersamar kecuali isian per PELANGGAN yang terdaftar
  (`total_outstanding` jatuh tempo, `credit_limit` kaji ulang, baris `ubah_profil`) — pertanyaan pemilik masih terbuka;
* `/incentive/achievement/sources` (dokumen di balik satu sel: `amount` per dokumen + `sum`) tidak terdaftar;
* amplop berhalaman: kunci akar SKALAR (`total_amount`, `note` "Sisa Rp …") tidak pernah disamarkan;
* pola `total` menyamarkan HITUNGAN di respons bukan-amplop: `/credit-notes` `total = len(docs)`, `GET /sales-returns`
  tanpa halaman, alur pesanan `progress.total` ("7/•••• tahap");
* `/ar-receipts*` (termasuk `open-orders`, sisa per pesanan) belum terdaftar (`CETAK`/`EKSPOR` sudah harga jual + piutang).
"""
from __future__ import annotations

import re
import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
MASK = "••••"
TOK = re.compile(r"7\.?773\.?119|4\.?442\.?002|3\.?331\.?117|88\.?840")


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
        "label": label, "base_role": "sales_admin", "description": "uji susulan 2"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    role = (await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)).json()
    perms = {k: list(v) for k, v in role["permissions"].items()}
    perms["nominal"] = [a for a in perms.get("nominal", []) if a != "harga_jual"]
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"permissions": perms, "expected_version": role.get("version")})
    assert r.status_code == 200, r.text
    return rid


async def _sesi_tersamar(klien, kepala_admin, akun, sesi, label):
    u = await akun(await _peran_tanpa_harga(klien, kepala_admin, label), entitas=(KSC,))
    return u, await sesi(u, entitas=KSC)


async def test_G3C_FX3_U1_meja_kredit_gagal_tertutup(klien, db, kepala_admin, akun, sesi):
    """Denda (dasar = sisa per pesanan 7.773.119 − 3.331.117 = 4.442.002; 2 % × 1 bulan = 88.840) & janji bayar."""
    from services import penalty_service as ps
    cust = await db.customers.find_one({"entity_id": KSC}, {"_id": 0}) or {}
    cid = cust.get("id") or "cus_fx3"
    u, h = await _sesi_tersamar(klien, kepala_admin, akun, sesi, "AS tanpa harga FX3 U1")
    sid = f"so_fx3_{uuid.uuid4().hex[:6]}"
    await db[ps.COLL].insert_one({"id": f"pnl_fx3_{uuid.uuid4().hex[:6]}", "number": f"DN-FX3-{sid[-4:]}",
                                  "entity_id": KSC, "doc_type": "sales_order", "doc_id": sid, "doc_number": "SO-FX3",
                                  "customer_id": cid, "customer_name": "Toko FX3", "base_amount": 4442002.0,
                                  "base": "outstanding", "amount": 88840.0, "status": "draft",
                                  "explain": "2% × Rp 4.442.002 × 1 bulan", "created_at": "2026-11-29T05:00:00+00:00"})
    await db.collection_followups.insert_one({"id": f"fu_fx3_{uuid.uuid4().hex[:6]}", "entity_id": KSC,
                                              "customer_id": cid, "customer_name": "Toko FX3", "order_id": sid,
                                              "outcome": "promised", "promise_date": "2026-12-05",
                                              "promise_amount": 4442002.0, "created_at": "2026-11-29T05:00:00+00:00"})
    for qq in ("denda", "janji_bayar"):
        r = await klien.get(f"/api/credit-desk?queue={qq}", headers=h)
        assert r.status_code == 200, (qq, r.text)
        assert not _bocor(r.json()), (qq, _bocor(r.json()))
        assert isinstance(r.json()["total"], int), qq                        # jumlah baris tetap angka
    d = next(x for x in (await klien.get("/api/credit-desk?queue=denda", headers=h)).json()["items"] if x["doc_id"] == sid)
    assert d["base_amount"] == MASK and d["amount"] == MASK and "Rp ••••" in d["explain"]


def test_G3C_FX3_U2_meja_kredit_baris_tak_dikenal_tertutup():
    """Gagal-tertutup: baris antrean baru tanpa klasifikasi disamarkan; isian per PELANGGAN terdaftar tetap angka."""
    from services import nominal
    body = {"items": [{"id": "x", "kind": "jenis_baru", "amount": 4442002.0, "note": "Sisa Rp 4.442.002"},
                      {"id": "c:e", "customer_id": "c", "total_outstanding": 15546238.0, "line_count": 2,
                       "lines": [{"order_id": "so", "outstanding": 4442002.0, "days_late": 3}]},
                      {"id": "p:plafon", "kind": "plafon", "credit_limit": 50000000.0, "rejections_90d": 1},
                      {"id": "rq", "kind": "ubah_profil", "amount": 75000000.0, "summary": "plafon Rp 75.000.000"}],
            "total": 4, "page": 1, "page_size": 25, "queue": "x", "combined": False}
    out = nominal.samarkan_jalur(body, "meja_kredit", frozenset({"harga_jual"}))
    a, b, c, d = out["items"]
    assert a["amount"] == MASK and "Rp ••••" in a["note"]
    assert b["total_outstanding"] == 15546238.0 and b["line_count"] == 2 and b["lines"][0]["outstanding"] == MASK
    assert b["lines"][0]["days_late"] == 3
    assert c["credit_limit"] == 50000000.0 and c["rejections_90d"] == 1
    assert d["amount"] == 75000000.0 and d["summary"] == "plafon Rp 75.000.000"   # profil kredit = per pelanggan
    assert out["total"] == 4 and out["page"] == 1


def test_G3C_FX3_U3_amplop_skalar_gagal_tertutup():
    from services import nominal
    body = {"items": [{"amount": 1.0}], "total": 5, "page": 1, "page_size": 20, "has_more": False,
            "total_amount": 7773119.0, "note": "Sisa Rp 7.773.119", "sum": 4442002, "count_open": 3}
    out = nominal.samarkan(body, "piutang_pesanan", frozenset({"harga_jual"}))
    assert (out["total"], out["page"], out["page_size"], out["has_more"]) == (5, 1, 20, False)
    assert out["total_amount"] == MASK and out["note"] == "Sisa Rp ••••" and out["sum"] == MASK
    assert out["count_open"] == 3 and out["items"][0]["amount"] == MASK


async def test_G3C_FX3_U4_hitungan_total_tetap_angka(klien, db, kepala_admin, akun, sesi):
    u, h = await _sesi_tersamar(klien, kepala_admin, akun, sesi, "AS tanpa harga FX3 U4")
    cn = f"cn_fx3_{uuid.uuid4().hex[:6]}"
    await db.credit_notes.insert_one({"id": cn, "number": f"NK-{cn[-6:]}", "gross_amount": 3331117.0, "entity_id": KSC,
                                      "created_at": "2026-11-29T05:00:00+00:00"})
    r = await klien.get("/api/credit-notes", headers=h)
    assert r.status_code == 200, r.text
    assert isinstance(r.json()["total"], int) and r.json()["total_amount"] == MASK and not _bocor(r.json())
    r = await klien.get("/api/sales-returns", headers=h)
    assert r.status_code == 200 and isinstance(r.json()["total"], int), r.text
    sid = f"so_fx3j_{uuid.uuid4().hex[:6]}"
    await db.sales_orders.insert_one({"id": sid, "number": f"SO-FX3J-{sid[-4:]}", "entity_id": KSC, "customer_id": "c",
                                      "customer_name": "T", "status": "approved", "order_type": "regular",
                                      "payment_status": "partial", "grand_total": 7773119.0, "paid_total": 3331117.0,
                                      "created_at": "2026-11-29T05:00:00+00:00", "created_by_id": u["id"],
                                      "sales_id": u["id"], "items": []})
    j = (await klien.get(f"/api/sales-orders/{sid}/journey", headers=h)).json()
    assert isinstance(j["progress"]["total"], int) and isinstance(j["progress"]["done"], int), j["progress"]
    assert j["grand_total"] == MASK and not _bocor(j)


def test_G3C_FX3_U5_sumber_capaian_dan_kwitansi_terdaftar():
    from services import nominal
    assert nominal.jalur_untuk("/api/incentive/achievement/sources") == "capaian_sumber"
    body = {"metric": "omzet", "metric_label": "Omzet", "key": "s1", "total": 1, "sum": 7002809, "page": 1,
            "page_size": 50, "items": [{"doc_type": "shipment", "doc_number": "SJ-1", "so_number": "SO-1",
                                        "split": 1.0, "amount": 7002809.0, "link": {"view": "orders"}}]}
    out = nominal.samarkan_jalur(body, "capaian_sumber", frozenset({"harga_jual"}))
    assert out["sum"] == MASK and out["items"][0]["amount"] == MASK and out["total"] == 1
    assert out["items"][0]["split"] == 1.0
    for p in ("/api/ar-receipts", "/api/ar-receipts/ar_1", "/api/ar-receipts/open-orders"):
        assert nominal.jalur_untuk(p) == "piutang_pesanan", p
    # saldo titipan per PELANGGAN (pertanyaan pemilik): G5-A T1 mendaftarkannya ke jalur kartu `kartu_piutang` (kelompok
    # `piutang`, status `rencana`) — terdaftar sejak lahir, BELUM disamarkan sampai pemilik memutus / G9-A.
    assert nominal.jalur_untuk("/api/ar-receipts/deposit") == "kartu_piutang"
    assert nominal.reg.JENIS["kartu_piutang"]["kelompok"] == ("piutang",)
    assert nominal.reg.KELOMPOK["piutang"]["status"] == "rencana"


async def test_G3C_FX3_U6_kwitansi_tersamar(klien, db, kepala_admin, akun, sesi):
    _u, h = await _sesi_tersamar(klien, kepala_admin, akun, sesi, "AS tanpa harga FX3 U6")
    rid = f"ar_fx3_{uuid.uuid4().hex[:6]}"
    await db.ar_receipts.insert_one({"id": rid, "number": f"KW-FX3-{rid[-4:]}", "entity_id": KSC, "customer_id": "c",
                                     "customer_name": "Toko FX3", "amount": 3331117.0, "status": "posted",
                                     "method": "transfer", "receipt_date": "2026-11-29",
                                     "allocations": [{"order_id": "so_x", "order_number": "SO-X", "amount": 3331117.0}],
                                     "created_at": "2026-11-29T05:00:00+00:00"})
    for url in ("/api/ar-receipts", "/api/ar-receipts?page=1&page_size=20", f"/api/ar-receipts/{rid}"):
        r = await klien.get(url, headers=h)
        assert r.status_code == 200, (url, r.text[:200])
        assert not _bocor(r.json()), (url, _bocor(r.json()))


def test_G3C_FX3_U7_kartu_kwitansi_sisa_tersamar_ditolak_berkalimat():
    """Kartu Tanya KN "Catat kwitansi" membaca `/ar-receipts/open-orders` sebagai pengguna: sisa tersamar → 403
    berkalimat (dulu dibaca 0 → "melebihi sisa tagihannya (Rp 0)")."""
    from fastapi import HTTPException

    from services import ai_cards
    with pytest.raises(HTTPException) as e:
        ai_cards._alloc_rows([{"order_id": "so1", "amount": 1000.0}],
                             {"so1": {"order_id": "so1", "number": "SO-1", "outstanding": MASK}})
    assert e.value.status_code == 403 and "Visibilitas Nominal" in e.value.detail
    rows = ai_cards._alloc_rows([{"order_id": "so1", "amount": 1000.0}],
                                {"so1": {"order_id": "so1", "number": "SO-1", "outstanding": 5000.0}})
    assert (rows[0]["before"], rows[0]["after"]) == (5000.0, 4000.0)
