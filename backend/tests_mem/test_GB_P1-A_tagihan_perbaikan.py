"""P1-A (temuan RP1) — ongkos perbaikan di mitra melewati pintu yang sama dengan jasa makloon.

Dulu hasil perbaikan di mitra langsung menjadi Hutang Usaha tanpa dokumen tagihan: tidak ada yang bisa dibayar, dan faktur
mitranya yang dicatat sebagai tagihan biasa menjadikan hutangnya dobel. Sekarang: hasil diterima → satu tagihan jasa
"Menunggu faktur", faktur mitra dicocokkan (selisih, PPN, persetujuan) lewat `makloon_ap_service`, lalu bisa dibayar.
Dokumen lama yang hutangnya sudah berjurnal tanpa tagihan tampil di daftar dan tagihannya dibuat Finance.

    python -m pytest "backend/tests_mem/test_GB_P1-A_tagihan_perbaikan.py" -n 0 -q
"""
from __future__ import annotations

import asyncio
import importlib.util
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest
from fastapi import HTTPException

from pembantu import AKTOR_UJI, pt_uji

_SPEK = importlib.util.spec_from_file_location("g1i_lot_mutasi_p1a", Path(__file__).with_name("test_GB_G1-I_lot_mutasi.py"))
lot = importlib.util.module_from_spec(_SPEK)
_SPEK.loader.exec_module(lot)

pytestmark = pytest.mark.anyio
SEDIA, GRIR, HUTANG, PPN = "1-1300", "2-1150", "2-1100", "1-1500"


def _u(awalan: str) -> str:
    return f"{awalan}_rp1_{uuid.uuid4().hex[:8]}"


async def _mode(pt: str, mode: str) -> None:
    from services import config_resolver as resolver
    await resolver.set_value("makloon.jasa_jadi_hutang", mode, scope_type="entity", scope_id=pt, reason="uji RP1", actor="uji")


async def _mitra(db) -> Dict[str, Any]:
    m = {"id": _u("mak"), "code": _u("MK").upper(), "name": "Pencelup RP1", "status": "active"}
    await db.makloons.insert_one(dict(m))
    return m


async def _terkirim(db, pt: str, *, mitra: Optional[Dict[str, Any]] = None, biaya: float = 50_000, panjang=(30.0,)) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    from services import repair_order_service as rep
    pid = await lot._produk(db)
    rolls = [await lot._roll(db, pid, q, owner=pt, lot=f"LOT {q}") for q in panjang]
    ro = await rep.create({"kind": "perbaikan", "partner_type": "makloon" if mitra else "internal", "partner_id": (mitra or {}).get("id", ""),
                           "roll_ids": [r["id"] for r in rolls], "cost": {"basis": "lumpsum", "rate": biaya}}, AKTOR_UJI, pt)
    return await rep.send(ro["id"], AKTOR_UJI), rolls


async def _terima(ro: Dict[str, Any], susut: float = 2.0) -> Dict[str, Any]:
    from services import repair_order_service as rep
    return await rep.receive(ro["id"], {"lines": [{"roll_id": ln["roll_id"], "qty_out": ln["qty_sent"] - susut} for ln in ro["lines"]]}, AKTOR_UJI)


async def _tagihan(db, ro_id: str) -> List[Dict[str, Any]]:
    return await db.vendor_bills.find({"repair_order_id": ro_id}, {"_id": 0}).to_list(None)


async def _saldo(db, pt: str) -> Dict[str, float]:
    """Saldo tiap akun PT uji ini (debit − kredit) dari semua jurnalnya."""
    out: Dict[str, float] = {}
    async for je in db.journal_entries.find({"entity_id": pt, "status": {"$ne": "void"}}, {"_id": 0, "lines": 1}):
        for ln in je["lines"]:
            out[ln["account_code"]] = round(out.get(ln["account_code"], 0) + float(ln.get("debit") or 0) - float(ln.get("credit") or 0), 2)
    return {k: v for k, v in out.items() if v}


async def _hutang(pt: str) -> Tuple[float, float]:
    """(sisa tagihan terbuka, selisih rekonsiliasi Hutang Usaha) — angka yang sama dengan butir tutup buku."""
    from core_utils import to_cents
    from routers.vendor_bills import _ap_reconciliation
    from services.vendor_bill_service import open_payables
    sen = sum(to_cents(x["fin"]["outstanding"]) for x in await open_payables({"entity_id": pt}))
    return sen / 100, (await _ap_reconciliation([pt], sen))["unexplained"]


async def _grir_cocok(pt: str) -> float:
    from services import makloon_rekon_service as mrs
    return (await mrs.rekonsiliasi(pt))["gr_ir"]["selisih"]


async def test_hasil_mitra_melahirkan_satu_tagihan_menunggu_faktur(db):
    pt, m = await pt_uji("RP1A"), await _mitra(db)
    ro, _ = await _terkirim(db, pt, mitra=m)
    ro = await _terima(ro)
    bills = await _tagihan(db, ro["id"])
    assert len(bills) == 1 and ro["service_bill_id"] == bills[0]["id"]
    b = bills[0]
    assert (b["status"], b["bill_type"], b["ap_mode"], b["net_amount"], b["ppn_amount"], b["supplier_id"], b["entity_id"]) == (
        "awaiting_invoice", "makloon_service", "saat_faktur", 50_000, 0, m["id"], pt)
    assert await _saldo(db, pt) == {SEDIA: 50_000, GRIR: -50_000}      # belum hutang
    assert await _hutang(pt) == (0, 0) and await _grir_cocok(pt) == 0
    from services import grir_service
    baris = [x for x in (await grir_service.list_grir(pt))["items"] if x["doc_id"] == ro["id"]]
    assert [(x["doc_number"], x["balance"], x["awaiting_bills"], x["link"]["focus_type"]) for x in baris] == [
        (ro["number"], 50_000, [b["bill_number"]], "repair_order")]


async def test_faktur_dicocokkan_lalu_bisa_dibayar(db):
    from services import makloon_ap_service as ap
    pt, m = await pt_uji("RP1B"), await _mitra(db)
    ro = await _terima((await _terkirim(db, pt, mitra=m))[0])
    hasil = await ap.match_invoice(ro["id"], 1, {"supplier_invoice_no": "INV-B1", "net_amount": 50_000, "ppn_amount": 5_500}, actor_name="uji")
    assert (hasil["status"], hasil["grand_total"], hasil["gl_status"]) == ("posted", 55_500, "posted")
    assert await _saldo(db, pt) == {SEDIA: 50_000, PPN: 5_500, HUTANG: -55_500}
    assert await _hutang(pt) == (55_500, 0) and await _grir_cocok(pt) == 0
    b = (await _tagihan(db, ro["id"]))[0]
    assert b["supplier_invoice_no"] == "INV-B1" and "cocok_belum_tuntas" not in b
    kini = await db.repair_orders.find_one({"id": ro["id"]}, {"_id": 0})
    assert kini["service_invoice_status"] == "cocok" and kini["timeline"][-1]["note"].startswith("Faktur INV-B1 dicocokkan") and " oleh " not in kini["timeline"][-1]["note"]
    with pytest.raises(HTTPException) as e:                              # faktur kedua untuk perbaikan yang sama
        await ap.match_invoice(ro["id"], 1, {"supplier_invoice_no": "INV-B2", "net_amount": 50_000}, actor_name="uji")
    assert e.value.status_code == 409 and len(await _tagihan(db, ro["id"])) == 1
    from core_utils import now_iso
    from services import ap_payment_service as bayar
    from services.book_date import tanggal_buku
    rek = _u("rek")
    await db.bank_accounts.insert_one({"id": rek, "name": "Bank uji RP1", "entity_id": pt, "account_type": "bank", "status": "active",
                                       "gl_account_code": "1-1200", "opening_balance": 0.0, "created_at": now_iso()})
    await bayar.pay_payable(kind="vendor_bill", target_id=b["id"], actor=AKTOR_UJI, amount=55_500, paid_at=tanggal_buku(), bank_account_id=rek)
    assert (await _tagihan(db, ro["id"]))[0]["status"] == "paid" and await _hutang(pt) == (0, 0)


async def test_selisih_faktur_masuk_nilai_roll_hasil(db):
    """Selisih +400 (0,8 %, dalam toleransi 1 %) dibagi menurut panjang HASIL, bukan panjang roll sebelum diperbaiki."""
    from services import config_resolver as resolver
    from services import makloon_ap_service as ap
    pt, m = await pt_uji("RP1C"), await _mitra(db)
    await resolver.set_value("makloon.toleransi_selisih_faktur_pct", 1, scope_type="entity", scope_id=pt, reason="uji RP1", actor="uji")
    ro, rolls = await _terkirim(db, pt, mitra=m, panjang=(30.0, 14.0))
    ro = await _terima(ro, susut=2.0)                                    # hasil 28 dan 12 = 40
    awal = {r["id"]: r["unit_cost"] async for r in db.inventory_rolls.find({"id": {"$in": [x["id"] for x in rolls]}}, {"_id": 0})}
    hasil = await ap.match_invoice(ro["id"], 1, {"supplier_invoice_no": "INV-C1", "net_amount": 50_400}, actor_name="uji")
    assert hasil["selisih"] == 400 and hasil["gl_status"] == "posted", hasil
    kini = {r["id"]: r["unit_cost"] async for r in db.inventory_rolls.find({"id": {"$in": list(awal)}}, {"_id": 0})}
    assert {round(kini[i] - awal[i], 4) for i in awal} == {10.0}         # 400 ÷ 40
    assert await _saldo(db, pt) == {SEDIA: 50_400, HUTANG: -50_400}
    assert await _hutang(pt) == (50_400, 0)


async def test_potongan_lama_tidak_menanggung_selisih(db):
    """Potongan yang sudah lepas dari rollnya SEBELUM diperbaiki tidak ikut naik nilainya."""
    from services import makloon_ap_service as ap
    pt, m = await pt_uji("RP1K"), await _mitra(db)
    ro, rolls = await _terkirim(db, pt, mitra=m)
    lama = {**{k: v for k, v in rolls[0].items() if k != "_id"}, "id": _u("roll"), "roll_no": _u("R"), "parent_roll_id": rolls[0]["id"],
            "root_roll_id": rolls[0]["id"], "length_remaining": 5.0, "length_initial": 5.0, "unit_cost": 20_000.0, "created_at": "2026-01-01T00:00:00+00:00"}
    await db.inventory_rolls.insert_one(dict(lama))
    ro = await _terima(ro)
    split = await ap.bagi_nilai((await ap._order_langkah(ro["id"], 1))[1]["lots"], 280, naik=True)
    assert [x["roll_id"] for x in split["per_roll"]] == [rolls[0]["id"]] and split["inventory_amount"] == 280


async def test_selisih_besar_diajukan_lalu_diputus(db):
    from services import config_resolver as resolver
    from services import makloon_ap_service as ap
    pt, m = await pt_uji("RP1D"), await _mitra(db)
    await resolver.set_value("makloon.toleransi_selisih_faktur_pct", 1, scope_type="entity", scope_id=pt, reason="uji RP1", actor="uji")
    ro = await _terima((await _terkirim(db, pt, mitra=m))[0])
    isi = {"supplier_invoice_no": "INV-D1", "net_amount": 110_000}   # selisih Rp 60.000: di atas "selisih kecil yang diabaikan" (PP-12, Rp 50.000)
    with pytest.raises(HTTPException) as e:
        await ap.match_invoice(ro["id"], 1, isi, actor_name="uji")
    assert e.value.status_code == 400
    aju = await ap.match_invoice(ro["id"], 1, {**isi, "alasan": "obat celup naik"}, actor=AKTOR_UJI)
    assert aju["status"] == "menunggu_persetujuan"
    b = (await _tagihan(db, ro["id"]))[0]
    rq = b["invoice_variance_request"]
    assert ro["number"] in rq["keterangan"] and "langkah" not in rq["keterangan"]
    from services import approval_backlog_service as abs_
    assert (await abs_._row_links("vendor_bill", [b]))[b["id"]]["focus_type"] == "repair_order"
    out = await ap.putus_selisih(ro["id"], 1, b["id"], setuju=True, request_id=rq["id"], nominal=60_000,
                                 actor={"id": "u_pemutus_rp1", "name": "Pemutus RP1", "role": "admin"})
    assert out["keputusan"] == "disetujui"
    assert await _saldo(db, pt) == {SEDIA: 110_000, HUTANG: -110_000}


async def test_pt_yang_menagih_saat_terima(db):
    """PT bersakelar "saat terima": tagihannya langsung terposting dan bisa dibayar; tanpa GR/IR."""
    pt, m = await pt_uji("RP1E"), await _mitra(db)
    await _mode(pt, "saat_terima")
    ro = await _terima((await _terkirim(db, pt, mitra=m))[0])
    b = (await _tagihan(db, ro["id"]))[0]
    assert (b["status"], b["ap_mode"], b["grand_total"]) == ("posted", "saat_terima", 50_000)
    assert await _saldo(db, pt) == {SEDIA: 50_000, HUTANG: -50_000}
    assert await _hutang(pt) == (50_000, 0)


@pytest.mark.parametrize("kasus", ["internal", "gratis"])
async def test_tanpa_ongkos_mitra_tidak_ada_tagihan(db, kasus):
    pt, m = await pt_uji("RP1F"), await _mitra(db)
    ro, _ = await _terkirim(db, pt, mitra=m if kasus == "gratis" else None, biaya=0 if kasus == "gratis" else 50_000)
    ro = await _terima(ro)
    assert ro["status"] == "done" and not await _tagihan(db, ro["id"]) and not ro.get("service_bill_id")


async def test_nomor_faktur_yang_sudah_dicatat_ditolak(db):
    """Faktur mitra yang terlanjur dicatat sebagai tagihan biasa tidak bisa dicocokkan lagi di sini: hutangnya jadi dobel."""
    from services import makloon_ap_service as ap
    pt, m = await pt_uji("RP1G"), await _mitra(db)
    ro = await _terima((await _terkirim(db, pt, mitra=m))[0])
    await db.vendor_bills.insert_one({"id": _u("vb"), "bill_number": "VB-RP1G", "entity_id": pt, "supplier_id": m["id"], "status": "posted",
                                      "supplier_invoice_no": "INV-G1", "grand_total": 50_000})
    with pytest.raises(HTTPException) as e:
        await ap.match_invoice(ro["id"], 1, {"supplier_invoice_no": "INV-G1", "net_amount": 50_000}, actor_name="uji")
    assert e.value.status_code == 409 and "VB-RP1G" in e.value.detail
    assert (await _tagihan(db, ro["id"]))[0]["status"] == "awaiting_invoice"


async def test_tagihan_perbaikan_tidak_bisa_dibatalkan_dari_hutang(db):
    from services import makloon_ap_service as ap
    pt, m = await pt_uji("RP1H"), await _mitra(db)
    ro = await _terima((await _terkirim(db, pt, mitra=m))[0])
    pesan = await ap.alasan_tolak_batal((await _tagihan(db, ro["id"]))[0])
    assert ro["number"] in pesan and "SPK" not in pesan


# ── dokumen lama: hutangnya sudah berjurnal, tagihannya tidak pernah ada ─────────────────────────────────────
async def _lama(db, pt: str, m: Dict[str, Any]) -> Dict[str, Any]:
    """Seperti hasil versi sebelumnya: jurnal Dr Persediaan / Cr Hutang, tanpa tagihan."""
    ro = await _terima((await _terkirim(db, pt, mitra=m))[0])
    je = await db.journal_entries.find_one({"source_type": "repair_order", "source_id": ro["id"]}, {"_id": 0})
    for ln in je["lines"]:
        if ln["account_code"] == GRIR:
            ln.update({"account_code": HUTANG, "account_name": "Hutang Usaha"})
    await db.journal_entries.update_one({"id": je["id"]}, {"$set": {"lines": je["lines"]}, "$unset": {"ref": ""}})
    await db.vendor_bills.delete_many({"repair_order_id": ro["id"]})
    await db.repair_orders.update_one({"id": ro["id"]}, {"$unset": {"service_bill_id": "", "service_invoice_status": ""}})
    return await db.repair_orders.find_one({"id": ro["id"]}, {"_id": 0})


async def test_dokumen_lama_tampil_dan_tagihannya_dibuat_finance(db):
    from services import closing_checklist as cc
    from services import makloon_ap_service as ap
    from services import repair_order_service as rep
    from services import repair_tagihan_service as rt
    pt, m = await pt_uji("RP1L"), await _mitra(db)
    ro = await _lama(db, pt, m)
    assert await _hutang(pt) == (0, 50_000)                              # hutang tanpa tagihan
    assert [x["id"] for x in await rep.list_orders([pt], rt.PERLU_TAGIHAN)] == [ro["id"]]
    assert (await rep.status_counts([pt]))[rt.PERLU_TAGIHAN] == 1
    butir = await cc._hutang_cocok(cc.Konteks(entity_id=pt, period_type="month", period_key="2026-12", start="2026-12-01", end="2026-12-31", today="2026-12-25"))
    assert "1 perbaikan di mitra belum punya tagihan" in butir["detail"], butir
    await rt.buat_susulan(ro["id"], AKTOR_UJI)
    b = (await _tagihan(db, ro["id"]))[0]
    assert (b["status"], b["net_amount"]) == ("awaiting_invoice", 50_000)
    assert await _saldo(db, pt) == {SEDIA: 50_000, GRIR: -50_000}        # hutang lamanya pindah ke "belum ditagih", tidak dobel
    assert await _hutang(pt) == (0, 0) and await _grir_cocok(pt) == 0
    assert await rep.list_orders([pt], rt.PERLU_TAGIHAN) == []
    with pytest.raises(HTTPException) as e:
        await rt.buat_susulan(ro["id"], AKTOR_UJI)
    assert e.value.status_code == 409
    await ap.match_invoice(ro["id"], 1, {"supplier_invoice_no": "INV-L1", "net_amount": 50_000}, actor_name="uji")
    assert await _saldo(db, pt) == {SEDIA: 50_000, HUTANG: -50_000}
    assert await _hutang(pt) == (50_000, 0)


async def test_dokumen_lama_di_pt_saat_terima_langsung_bisa_dibayar(db):
    from services import repair_tagihan_service as rt
    pt, m = await pt_uji("RP1M"), await _mitra(db)
    ro = await _lama(db, pt, m)
    await _mode(pt, "saat_terima")
    await rt.buat_susulan(ro["id"], AKTOR_UJI)
    assert (await _tagihan(db, ro["id"]))[0]["status"] == "posted"
    assert await _saldo(db, pt) == {SEDIA: 50_000, HUTANG: -50_000}      # tidak ada jurnal kedua
    assert await _hutang(pt) == (50_000, 0)


async def test_dua_orang_membuat_tagihan_dokumen_lama_bersamaan(db):
    from services import repair_tagihan_service as rt
    pt, m = await pt_uji("RP1N"), await _mitra(db)
    ro = await _lama(db, pt, m)
    hasil = await asyncio.gather(*(rt.buat_susulan(ro["id"], AKTOR_UJI) for _ in range(2)), return_exceptions=True)
    assert sorted(type(x).__name__ for x in hasil) == ["HTTPException", "dict"]
    assert len(await _tagihan(db, ro["id"])) == 1 and await _saldo(db, pt) == {SEDIA: 50_000, GRIR: -50_000}


async def test_jurnal_gagal_masuk_posting_gagal_dan_diulang(db, monkeypatch):
    from services import gl_service as gl
    from services import makloon_ap_service as ap
    from services import posting_registry as reg
    pt, m = await pt_uji("RP1P"), await _mitra(db)
    ro = await _terima((await _terkirim(db, pt, mitra=m))[0])
    asli = gl.post_subcon_service_invoice

    async def gagal(**kw):
        raise RuntimeError("akun tidak ada")
    monkeypatch.setattr(gl, "post_subcon_service_invoice", gagal)
    hasil = await ap.match_invoice(ro["id"], 1, {"supplier_invoice_no": "INV-P1", "net_amount": 50_000}, actor_name="uji")
    assert hasil["gl_status"] == "failed"
    spek = reg.KINDS["repair_order_tagihan"]
    doc = await db.repair_orders.find_one({"id": ro["id"], **spek["failed_query"]}, {"_id": 0})
    assert doc
    monkeypatch.setattr(gl, "post_subcon_service_invoice", asli)
    await spek["retry"](doc, AKTOR_UJI)
    assert await _saldo(db, pt) == {SEDIA: 50_000, HUTANG: -50_000}
    assert (await db.repair_orders.find_one({"id": ro["id"]}, {"_id": 0}))["gl_status"] == "posted"


# ── layar: izin dan lingkup PT ───────────────────────────────────────────────────────────────────────────────
async def test_rute_mencocokkan_dan_membuat_tagihan(klien, db, kepala_admin, akun, sesi, peran_tanpa_acuan):
    pt, m = "ent_ksc", await _mitra(db)
    h = {**kepala_admin, "X-Entity-Id": pt}
    ro = await _terima((await _terkirim(db, pt, mitra=m))[0])
    r = await klien.get(f"/api/repair-orders/{ro['id']}", headers=h)
    assert r.status_code == 200 and r.json()["service_bill"]["status"] == "awaiting_invoice", r.text
    r = await klien.post(f"/api/repair-orders/{ro['id']}/service-invoice", headers=h, json={"supplier_invoice_no": _u("INV"), "net_amount": 50_000})
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    lama = await _lama(db, pt, m)
    r = await klien.get("/api/repair-orders", headers=h, params={"status": "perlu_tagihan"})
    assert lama["id"] in [x["id"] for x in r.json()["items"]] and r.json()["counts"]["perlu_tagihan"] >= 1
    penagih = await peran_tanpa_acuan({"repair_order": ["view"], "vendor_bill": ["view", "create", "approve"]})   # berizin, tetapi hanya di PT lain
    pt_lain = await sesi(await akun(penagih, entitas=("ent_kanda",)), entitas="ent_kanda")
    gudang = await sesi(await akun("warehouse"))
    for kepala, jalur, isi in ((pt_lain, "service-bill", {}), (gudang, "service-bill", {}),
                               (gudang, "service-invoice", {"supplier_invoice_no": "INV-G", "net_amount": 50_000}),
                               (gudang, "service-invoice/approve", {}), (gudang, "service-invoice/reject", {"catatan": "tidak cocok"})):
        r = await klien.post(f"/api/repair-orders/{lama['id']}/{jalur}", headers=kepala, json=isi)
        assert r.status_code in (403, 404), (jalur, r.status_code, r.text)
    r = await klien.post(f"/api/repair-orders/{lama['id']}/service-bill", headers=h)
    assert r.status_code == 200 and r.json()["service_bill"]["status"] == "awaiting_invoice", r.text
    assert (await klien.post(f"/api/repair-orders/{lama['id']}/service-bill", headers=h)).status_code == 409   # sudah punya tagihan


# ── rusak total: nilai rollnya tidak tertinggal di akun persediaan ─────────────────────────────────────────────
@pytest.mark.parametrize("kode,hasil,hapus,sisa", [("RP1X", (28.0, 0.0), 120_000, -70_000), ("RP1Y", (0.0, 0.0), 770_000, -720_000)])
async def test_roll_rusak_total_dihapus_dari_persediaan(db, kode, hasil, hapus, sisa):
    """Roll yang tidak kembali: nilainya menjadi kerugian, sehingga perubahan akun persediaan = perubahan nilai roll."""
    from services import repair_order_service as rep
    pt, m = await pt_uji(kode), await _mitra(db)
    ro, rolls = await _terkirim(db, pt, mitra=m, panjang=(30.0, 6.0))
    lama = sum(r["length_remaining"] * r["unit_cost"] for r in rolls)
    await rep.receive(ro["id"], {"lines": [{"roll_id": ln["roll_id"], "qty_out": q} for ln, q in zip(ro["lines"], hasil)]}, AKTOR_UJI)
    baru = sum([r["length_remaining"] * r["unit_cost"] async for r in db.inventory_rolls.find({"id": {"$in": [x["id"] for x in rolls]}})])
    s = await _saldo(db, pt)
    assert (s["5-9500"], s[SEDIA]) == (hapus, sisa), s
    assert round(baru - lama, 0) == s[SEDIA]


async def test_antrean_minta_faktur_memuat_perbaikan(klien, db, kepala_admin):
    m = await _mitra(db)
    ro = await _terima((await _terkirim(db, "ent_ksc", mitra=m))[0])
    r = await klien.get("/api/md/desk", headers={**kepala_admin, "X-Entity-Id": "ent_ksc"})
    assert r.status_code == 200, r.text
    q = next(x for x in r.json()["queues"] if x["id"] == "makloon_faktur")
    baris = [x for x in q["rows"] if x["ref_id"] == ro["id"]]
    assert [(x["ref_type"], x["number"], x["value"]) for x in baris] == [("repair_order", ro["number"], 50_000)]
