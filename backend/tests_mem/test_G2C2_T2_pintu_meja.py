"""G2-C2 T2 (12-IZ-01, keputusan pemilik M43 b) — pintu Meja Keuangan = memegang SALAH SATU izin antreannya.

Dulu `GET /api/finance/desk`, menu `finance-desk(-pantau)`, dan halaman awal "Meja Keuangan" berpintu satu izin
(`payment_variance.decide`) yang tidak berkaitan dengan sebagian besar antreannya: peran kustom "Pajak"/"Penagih" tanpa
izin memutus selisih tidak punya meja. Kini pintu = pasangan pertama tiap antrean di `desk_queue_access` (satu sumber
untuk router, `view_actions`, `nav_allowed_for_perms`, `HOME_CHOICES`).

Kasus (fixture peran kustom lewat `POST /api/access/roles`; akun & sesi disisipkan):
* U1 Tanpa Acuan {tax_invoice.create} → 200, antrean hanya `siap_faktur_pajak`; `/auth/me` `view_actions["finance-desk"]`
  memuat pasangan itu; pratinjau peran memuat layar `finance-desk`; halaman awal "Meja Keuangan" boleh dipilih.
* U2 Tanpa Acuan {customer.view} (tak satu pun izin antrean) → 403 kalimat manusia (tanpa `x.y`).
* U3 Tanpa Acuan {accounting.view} (modul Akuntansi saja) → tab `finance-desk` ada di menu (hub `finance-tower` ada di modul itu).
* U4 Sales bawaan (cakupan milik sendiri; memegang `ar_receipt.create` & `cash_advance.view`) → 200 dengan antrean
  kwitansi/LPJ saja; baris tunai yang sudah dikirim dan CBD tertahan hanya pesanan miliknya.
  Hitungan tangan: dua pesanan tunai dikirim belum dibayar Rp 1.000.000 (milik sales uji) dan Rp 2.000.000 (milik
  sales lain) → Sales uji melihat satu baris bernilai 1.000.000; Finance melihat keduanya.
* U5 Meja Admin Sales: pintu tetap `order.confirm` (setiap antreannya mensyaratkan izin itu).
"""
from __future__ import annotations

import re
import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
SKRG = "2026-11-28T00:00:00+00:00"
POLA_TEKNIS = re.compile(r"\b[a-z_]+\.[a-z_]+\b")


def _ids(d):
    return [q["id"] for q in d["queues"]]


async def test_U1_pajak_saja_membuka_meja_keuangan(klien, sesi, akun, kepala_admin, peran_tanpa_acuan):
    from services import desk_queue_access as dqa
    rid = await peran_tanpa_acuan({"tax_invoice": ["create"]}, label="Tanpa Acuan Pajak")
    u = await akun(rid)
    r = await klien.get("/api/finance/desk", headers=await sesi(u))
    assert r.status_code == 200, r.text
    assert _ids(r.json()) == ["siap_faktur_pajak"]
    me = (await klien.get("/api/auth/me", headers=await sesi(u))).json()
    pintu = [list(p) for p in dqa.pintu("finance")]
    assert me["view_actions"]["finance-desk"] == me["view_actions"]["finance-desk-pantau"] == pintu
    assert ["tax_invoice", "create"] in pintu and ["payment_variance", "decide"] in pintu
    pv = await klien.post("/api/access/roles/preview", headers=kepala_admin, json={"role_id": rid})
    assert pv.status_code == 200, pv.text
    assert {"finance-desk", "finance-desk-pantau"} <= set(pv.json()["screens"])
    roles = {x["id"]: x for x in (await klien.get("/api/access/roles", headers=kepala_admin)).json()["roles"]}
    pilih = {c["view"]: c for c in roles[rid]["home_choices"]}["finance-desk"]
    assert pilih["allowed"] is True and ["tax_invoice", "create"] in pilih["requires_any"]


async def test_U2_tanpa_izin_antrean_ditolak(klien, sesi, akun, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"customer": ["view"]}, label="Tanpa Acuan Pelanggan")
    r = await klien.get("/api/finance/desk", headers=await sesi(await akun(rid)))
    assert r.status_code == 403, r.text
    detail = r.json()["detail"]
    assert detail.startswith("Anda belum punya akses") and not POLA_TEKNIS.search(detail), detail


async def test_U3_modul_akuntansi_membuka_tab_meja(klien, kepala_admin, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"accounting": ["view"]}, label="Tanpa Acuan Akuntansi")
    pv = await klien.post("/api/access/roles/preview", headers=kepala_admin, json={"role_id": rid})
    assert pv.status_code == 200, pv.text
    layar = set(pv.json()["screens"])
    assert {"finance-tower", "finance-desk", "finance-desk-pantau"} <= layar, sorted(layar)


async def test_U4_sales_hanya_antrean_kwitansi_milik_sendiri(klien, db, sesi, akun):
    sales = await akun("sales")
    lain = await akun("sales")
    fin = await akun("finance")
    nomor = {}
    for pemilik, nilai in ((sales, 1000000.0), (lain, 2000000.0)):
        oid = f"so_g2c2_{uuid.uuid4().hex[:6]}"
        nomor[pemilik["id"]] = f"SO-G2C2-{oid[-4:]}"
        await db.sales_orders.insert_one({
            "id": oid, "number": nomor[pemilik["id"]], "entity_id": KSC, "customer_id": f"c_{oid}",
            "customer_name": "Toko Tunai", "order_type": "regular", "status": "shipped", "payment_status": "unpaid",
            "payment_term_code": "CASH", "payment_profile_method": "tunai", "grand_total": nilai, "paid_total": 0,
            "sales_id": pemilik["id"], "created_by": pemilik["id"], "created_at": SKRG, "updated_at": SKRG})
    r = await klien.get("/api/finance/desk", headers=await sesi(sales))
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(_ids(d)) <= {"uang_masuk", "bayar_sebelum_kirim", "lpj_uang_muka_lewat_tenggat"}, _ids(d)
    um = next(q for q in d["queues"] if q["id"] == "uang_masuk")
    tunai = [x for x in um["rows"] if x["number"] in nomor.values()]
    assert [x["number"] for x in tunai] == [nomor[sales["id"]]] and tunai[0]["value"] == 1000000.0
    rf = await klien.get("/api/finance/desk", headers=await sesi(fin))
    um_f = next(q for q in rf.json()["queues"] if q["id"] == "uang_masuk")
    assert sorted(x["number"] for x in um_f["rows"] if x["number"] in nomor.values()) == sorted(nomor.values())


async def test_U5_pintu_admin_sales_tetap_konfirmasi(klien, sesi, akun, peran_tanpa_acuan):
    from services import desk_queue_access as dqa
    assert dqa.pintu("sales_admin") == [("order", "confirm")]
    rid = await peran_tanpa_acuan({"sales_return": ["view", "update"]}, label="Tanpa Acuan Retur")
    r = await klien.get("/api/sales-admin/desk", headers=await sesi(await akun(rid)))
    assert r.status_code == 403, r.text


async def test_U6_halaman_awal_pilihan_dari_pintu():
    import role_registry as reg
    assert reg.home_allowed("finance-desk", {"penalty": ["issue"]}, "") is True
    assert reg.home_allowed("finance-desk", {"customer": ["view"]}, "") is False
    assert reg.home_allowed("sales-admin-desk", {"order": ["confirm"]}, "") is True
