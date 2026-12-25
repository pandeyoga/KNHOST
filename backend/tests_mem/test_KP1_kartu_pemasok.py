"""G4-A (Kartu Bagian 1, Tugas 2 + Revisi G4) — daftar kartu pemasok berhalaman (tagihan, kontrabon, pembayaran, PO,
retur beli, biaya masuk, penerimaan barang) + `/suppliers/{id}/360` tanpa larik penuh.

Persiapan = FIXTURE (disisipkan langsung): pemasok, tagihan, kontrabon, PO, retur beli, voucher biaya masuk, GRN,
gudang. Peran uji Tanpa Acuan / Manajer Kosong lewat `POST /api/access/roles` = ALUR.

Hitung tangan:
  U20  Tagihan T-a posted 5.000.000 dibayar 2.000.000 (sisa 3.000.000) · T-b paid · T-c cancelled · T-d draft →
       Semua 4, Terbuka 1 (T-a, sisa 3.000.000). T-a 25 barang → 20 + 5.
  U22  12 pembayaran di dua tagihan, 1 dibatalkan (`voided`) → 11 baris, terbaru dulu.
  U26  `/360` kepala: sisa tagihan terbuka = T-a 3.000.000 (T-b lunas; T-c batal & T-d draf bukan hutang);
       `counts.tagihan` = 4 (semua tagihan pemasok di PT sesi).
"""
from __future__ import annotations

import json
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
JT = 1_000_000
S: dict = {}


def _id(awal: str) -> str:
    return f"{awal}_kp1s_{uuid.uuid4().hex[:8]}"


def _barang(n: int):
    return [{"product_id": f"p{i}", "product_name": f"Barang {i}", "sku": f"B{i}", "quantity": 2, "billed_qty": 2,
             "unit": "yard", "price": 1000.0, "subtotal": 2000.0} for i in range(n)]


def _tagihan(sup, *, status="posted", total=5 * JT, paid=0.0, ent=KSC, items=None, at=None, payments=None,
             pay_status=None):
    b = {"id": _id("vb"), "bill_number": f"VB-{uuid.uuid4().hex[:6].upper()}", "entity_id": ent, "supplier_id": sup,
         "supplier_name": "Pemasok KP1", "status": status, "grand_total": float(total), "subtotal": float(total),
         "amount_paid": float(paid), "payments": payments or [], "items": items or _barang(1), "timeline": [],
         "bill_date": "2026-11-01", "due_date": "2026-12-01", "created_at": at or now_iso()}
    if pay_status:
        b["payment_status"] = pay_status
    return b


@pytest.fixture(scope="module")
async def data(db):
    if S:
        return S
    sup, sup_lain = _id("sup"), _id("sup")
    for sid in (sup, sup_lain):
        await db.suppliers.insert_one({"id": sid, "name": f"Pemasok {sid[-4:]}", "code": sid[-6:].upper(),
                                       "entity_id": KSC, "status": "active"})
    bayar = [{"id": f"pay{i}", "amount": 100_000.0, "method": "transfer", "paid_at": f"2026-11-{i + 1:02d}",
              "cash_txn_number": f"KAS-{i}", **({"voided": True} if i == 3 else {})} for i in range(12)]
    ta = _tagihan(sup, total=5 * JT, paid=2 * JT, items=_barang(25), at="2026-11-04T00:00:00+00:00",
                  payments=bayar[:6])
    tb = _tagihan(sup, status="paid", total=1 * JT, paid=1 * JT, pay_status="paid", at="2026-11-03T00:00:00+00:00",
                  payments=bayar[6:])
    tc = _tagihan(sup, status="cancelled", at="2026-11-02T00:00:00+00:00")
    td = _tagihan(sup, status="draft", at="2026-11-01T00:00:00+00:00")
    tk = _tagihan(sup, ent=KANDA)   # PT lain — tidak terlihat di sesi KSC
    await db.vendor_bills.insert_many([dict(x) for x in (ta, tb, tc, td, tk)])
    for st in ("approved", "scheduled_payment", "paid", "cancelled", "draft"):
        await db.contra_bons.insert_one({
            "id": _id("cbn"), "number": f"CB-{st}", "entity_id": KSC, "supplier_id": sup, "supplier_name": "Pemasok KP1",
            "status": st, "created_at": now_iso(), "timeline": [], "payments": [], "decisions": [], "deductions": [],
            "bills": [{"bill_id": ta["id"], "bill_number": ta["bill_number"], "applied_amount": 1_000_000.0,
                       "settled_amount": 0.0, "po_id": None}]})
    po_ids = []
    for st in ("draft", "approved", "partially_received", "completed", "cancelled"):
        pid = _id("po")
        po_ids.append(pid)
        await db.purchase_orders.insert_one({"id": pid, "po_number": f"PO-{st}", "entity_id": KSC, "supplier_id": sup,
                                             "status": st, "total_amount": 1_000_000.0, "items": _barang(2),
                                             "created_at": now_iso()})
    for st, ss in (("pending_approval", ""), ("approved", "requested_supplier"), ("approved", "shipped_supplier"),
                   ("approved", "accepted_supplier"), ("approved", ""), ("rejected", "")):
        await db.purchase_returns.insert_one({"id": _id("prt"), "number": f"PR-{st}-{ss}", "entity_id": KSC,
                                              "supplier_id": sup, "status": st, "supplier_status": ss,
                                              "total_amount": 500_000.0, "items": _barang(1), "created_at": now_iso()})
    await db.landed_cost_vouchers.insert_one({"id": _id("lcv"), "voucher_number": "LCV-KP1", "entity_id": KSC,
                                              "po_ids": [po_ids[1]], "status": "posted", "created_at": now_iso(),
                                              "lines": [{"amount": 250_000.0}]})
    wa, wb = _id("wh"), _id("wh")
    for wid, nama in ((wa, "Gudang A KP1"), (wb, "Gudang B KP1")):
        await db.warehouses.insert_one({"id": wid, "name": nama, "code": nama[-6:], "entity_id": KSC})

    def grn(wh, st, nomor):
        return {"id": _id("grn"), "number": nomor, "entity_id": KSC, "partner_type": "supplier", "partner_id": sup,
                "partner_name": "Pemasok KP1", "warehouse_id": wh, "status": st, "version": 1,
                # Bentuk penulis nyata (`goods_receipt_service.create_grn`, tinjauan akhir G4 Kartu I-2): nomor PO di
                # kepala SJ `dn.po_refs`, id PO di `source.po_ids`; TANPA akar `po_refs` (tidak pernah ditulis aplikasi).
                "dn": {"number": f"DN-{nomor}", "date": "2026-11-01", "po_refs": ["PO-approved"]},
                "source": {"opened_from": "po", "po_ids": [po_ids[1]], "mko_ids": []}, "created_at": now_iso(),
                "files": [], "discrepancies": [],
                "lines": [{"id": "ln1", "target": {"type": "po_task", "product_id": "pA", "product_name": "Kain A",
                                                   "sku": "KA", "unit": "yard"},
                           "declared": {"qty": 999, "rolls": 9}, "read": {"qty": 998}, "converted": {"qty": 997},
                           "counted": {"qty": 120.5, "rolls": 3, "weight_kg": 0}},
                          {"id": "ln2", "target": None, "declared": {"qty": 5}, "counted": {"qty": 0, "rolls": 0}}]}
    ga, gb, gc = grn(wa, "counting", "GRN-A1"), grn(wb, "reconcile", "GRN-B1"), grn(wa, "closed", "GRN-A2")
    await db.goods_receipts.insert_many([dict(x) for x in (ga, gb, gc)])
    S.update({"S": sup, "S_lain": sup_lain, "TA": ta, "TB": tb, "WA": wa, "WB": wb, "GA": ga, "GB": gb, "GC": gc,
              "PO": po_ids})
    return S


async def _get(klien, h, sid, daftar, **params):
    return await klien.get(f"/api/suppliers/{sid}/card/{daftar}", headers=h, params=params)


async def test_KP1_U20_tagihan(klien, kepala_admin, data):
    semua = (await _get(klien, kepala_admin, data["S"], "tagihan")).json()
    assert semua["total"] == 4, semua
    buka = (await _get(klien, kepala_admin, data["S"], "tagihan", state="open")).json()
    assert [r["id"] for r in buka["items"]] == [data["TA"]["id"]], buka
    ta = buka["items"][0]
    assert ta["financials"]["outstanding"] == 3 * JT                     # 5.000.000 − 2.000.000
    assert len(ta["items"]) == 20 and ta["items_more"] == 5


async def test_KP1_U21_kontrabon_po_retur_terbuka(klien, kepala_admin, data):
    cb = (await _get(klien, kepala_admin, data["S"], "kontrabon", state="open")).json()
    assert {r["number"] for r in cb["items"]} == {"CB-approved", "CB-scheduled_payment"}, cb
    assert cb["items"][0]["bills"][0]["bill_number"] == data["TA"]["bill_number"]
    assert cb["items"][0]["bills"][0]["bill_date"] == "2026-11-01"
    assert (await _get(klien, kepala_admin, data["S"], "kontrabon")).json()["total"] == 5
    po = (await _get(klien, kepala_admin, data["S"], "po", state="open")).json()
    assert {r["po_number"] for r in po["items"]} == {"PO-approved", "PO-partially_received"}, po
    assert (await _get(klien, kepala_admin, data["S"], "po")).json()["total"] == 5
    rt = (await _get(klien, kepala_admin, data["S"], "retur", state="open")).json()
    assert {r["number"] for r in rt["items"]} == {"PR-pending_approval-", "PR-approved-requested_supplier",
                                                  "PR-approved-shipped_supplier"}, rt
    assert (await _get(klien, kepala_admin, data["S"], "retur")).json()["total"] == 6


async def test_KP1_U22_pembayaran(klien, kepala_admin, data):
    j = (await _get(klien, kepala_admin, data["S"], "pembayaran")).json()
    assert j["total"] == 11 and len(j["items"]) == 10, j                 # 12 − 1 dibatalkan
    tanggal = [r["paid_at"] for r in j["items"]]
    assert tanggal == sorted(tanggal, reverse=True) and "pay3" not in {r["id"] for r in j["items"]}
    assert j["items"][0]["bill_number"] == data["TB"]["bill_number"]     # 12 Nov milik T-b
    j2 = (await _get(klien, kepala_admin, data["S"], "pembayaran", page=2)).json()
    assert len(j2["items"]) == 1


async def test_KP1_U22b_biaya_masuk(klien, kepala_admin, data):
    j = (await _get(klien, kepala_admin, data["S"], "biaya_masuk")).json()
    assert j["total"] == 1 and j["items"][0]["voucher_number"] == "LCV-KP1" and "financials" in j["items"][0], j


async def test_KP1_U23_penerimaan_pagar_lokasi(klien, db, data, akun, sesi):
    from services import location_scope
    import time
    gudang = await akun("warehouse")
    await db.users.update_one({"id": gudang["id"]}, {"$set": {"location_warehouse_ids": [data["WA"]],
                                                              "location_site_ids": []}})
    keu = await akun("finance")
    await db.users.update_one({"id": keu["id"]}, {"$set": {"location_warehouse_ids": [], "location_site_ids": []}})
    simpan = dict(location_scope._CACHE)
    location_scope._CACHE.update({"at": time.monotonic() + 3600, "on": True})
    try:
        g = (await _get(klien, await sesi({**gudang, "location_warehouse_ids": [data["WA"]]}), data["S"],
                        "penerimaan")).json()
        k = (await _get(klien, await sesi(keu), data["S"], "penerimaan")).json()
    finally:
        location_scope._CACHE.clear()
        location_scope._CACHE.update(simpan)
    assert {r["number"] for r in g["items"]} == {"GRN-A1", "GRN-A2"}, g
    assert {r["number"] for r in k["items"]} == {"GRN-A1", "GRN-A2", "GRN-B1"}, k
    a1 = next(r for r in k["items"] if r["number"] == "GRN-A1")
    assert a1["lines"][0] == {"product_name": "Kain A", "sku": "KA", "qty": 120.5, "unit": "yard", "rolls": 3}
    assert a1["lines"][1]["product_name"] == "Barang belum dicocokkan"
    assert a1["warehouse_name"] == "Gudang A KP1" and a1["dn_number"] == "DN-GRN-A1" and a1["po_numbers"] == ["PO-approved"]


async def test_KP1_U24_grn_hitung_buta(klien, data, peran_tanpa_acuan, akun, sesi):
    h = await sesi(await akun(await peran_tanpa_acuan({"supplier": ["view"], "goods_receipt": ["view"]},
                                                      label="KP1 GRN lihat")))
    r = await _get(klien, h, data["S"], "penerimaan")
    assert r.status_code == 200, r.text
    # Id dokumen acak dan jam pencatatan bisa kebetulan memuat angka yang dicari, jadi dibuang dulu.
    acak = ("id", "warehouse_id", "created_at", "closed_at")
    teks = json.dumps([{k: v for k, v in x.items() if k not in acak} for x in r.json()["items"]])
    for bocor in ("declared", "converted", "999", "998", "997", '"read"', '"recon"'):
        assert bocor not in teks, bocor
    buka = (await _get(klien, h, data["S"], "penerimaan", state="open")).json()
    assert {x["number"] for x in buka["items"]} == {"GRN-A1", "GRN-B1"}


async def test_KP1_U25_izin(klien, data, peran_tanpa_acuan, peran_manajer_kosong, akun, sesi):
    h = await sesi(await akun(await peran_tanpa_acuan({"supplier": ["view"], "goods_receipt": ["view"]},
                                                      label="KP1 GRN saja")))
    assert (await _get(klien, h, data["S"], "penerimaan")).status_code == 200
    assert (await _get(klien, h, data["S"], "tagihan")).status_code == 403
    po = await sesi(await akun(await peran_tanpa_acuan({"supplier": ["view"], "purchase_order": ["view"]},
                                                       label="KP1 PO saja")))
    assert (await _get(klien, po, data["S"], "penerimaan")).status_code == 200
    assert (await _get(klien, po, data["S"], "po")).status_code == 200
    assert (await _get(klien, po, data["S"], "biaya_masuk")).status_code == 403
    kosong = await sesi(await akun(await peran_manajer_kosong()))
    for daftar in ("tagihan", "kontrabon", "pembayaran", "po", "retur", "biaya_masuk", "penerimaan"):
        assert (await _get(klien, kosong, data["S"], daftar)).status_code == 403, daftar
    assert (await _get(klien, h, data["S"], "xyz")).status_code == 404
    assert (await _get(klien, h, "sup_tidak_ada", "penerimaan")).status_code == 404


async def test_KP1_U26_360(klien, kepala_admin, data):
    j = (await klien.get(f"/api/suppliers/{data['S']}/360", headers=kepala_admin)).json()
    for k in ("bills", "payments", "contra_bons", "landed_costs"):
        assert k not in j, k
    assert j["counts"] == {"tagihan": 4, "kontrabon": 5, "pembayaran": 11, "retur": 6, "po": 5, "biaya_masuk": 1,
                           "penerimaan": 3}, j["counts"]
    assert j["payables"]["outstanding"] == 3 * JT, j["payables"]
    assert "penerimaan" in j["sections_allowed"] and j["sections_allowed"][-1] == "lainnya"
    assert j["purchase_orders"] is not None and isinstance(j["documents"], list)


async def test_KP1_U26b_360_tanpa_izin_hitungan_null(klien, data, peran_tanpa_acuan, akun, sesi):
    h = await sesi(await akun(await peran_tanpa_acuan({"supplier": ["view"]}, label="KP1 pemasok saja")))
    j = (await klien.get(f"/api/suppliers/{data['S']}/360", headers=h)).json()
    assert set(j["counts"].values()) == {None} and j["payables"] is None, j["counts"]
    assert j["sections_allowed"] == ["lainnya"]


async def test_KP1_U27_pt_sesi(klien, kepala_admin, sesi, data):
    j = (await _get(klien, kepala_admin, data["S"], "tagihan")).json()
    assert {r["entity_id"] for r in j["items"]} == {KSC}
    semua = await sesi("admin@kainnusantara.id", entitas="all")
    j = (await _get(klien, semua, data["S"], "tagihan")).json()
    assert {r["entity_id"] for r in j["items"]} == {KSC, KANDA} and j["total"] == 5


def test_KP1_U28_jalur_terdaftar():
    from services import nominal
    for daftar, jenis in (("tagihan", "kartu_hutang"), ("kontrabon", "kartu_hutang"), ("pembayaran", "kartu_hutang"),
                          ("po", "kartu_pembelian"), ("retur", "kartu_pembelian"), ("biaya_masuk", "kartu_pembelian"),
                          ("penerimaan", "kartu_penerimaan")):
        assert nominal.jalur_untuk(f"/api/suppliers/s1/card/{daftar}") == jenis, daftar
    assert nominal.jalur_untuk("/api/suppliers/s1/360") == "kartu_hutang"


async def test_KP1_U29_indeks_grn_partner():
    from indexes import INDEX_SPECS
    assert any([f for f, _ in spec] == ["partner_id", "created_at"] for spec in INDEX_SPECS["goods_receipts"])


def test_KP1_U30_izin_rute_sama_dengan_tabel_daftar():
    """Satu rute per daftar: izin yang terbaca dari router (peta endpoint → izin, SW-06) = tabel daftar layanan
    (`party_card_lists.CUSTOMER_LISTS`, `supplier_card_lists.SUPPLIER_LISTS`) = cermin U15 jest."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import sapuan_peran_lib as lib
    from services.party_card_lists import CUSTOMER_LISTS
    from services.supplier_card_lists import SUPPLIER_LISTS
    peta = lib.peta_endpoint_izin()

    def izin(e):
        return sorted(map(tuple, e["semua"] or e["salah_satu"]))
    for daftar, pasangan in CUSTOMER_LISTS.items():
        assert izin(peta[f"GET /customers/*/card/{daftar}"]) == sorted(pasangan), daftar
    for daftar, pasangan in SUPPLIER_LISTS.items():
        assert izin(peta[f"GET /suppliers/*/card/{daftar}"]) == sorted(pasangan), daftar
