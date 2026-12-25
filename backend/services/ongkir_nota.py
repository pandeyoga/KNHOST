"""G4-A — ongkir yang ditanggung pelanggan → tagihan tambahan pesanannya.

Satu nota debit (`credit_notes`, sumber `ongkir_kirim`) per kiriman: baris tagihannya masuk `sales_orders.extra_billing_lines[]`
lewat mesin nota yang sudah ada, piutangnya diakui saat itu juga ke akun penggantian ongkir (Pemetaan Akun), jatuh temponya
mengikuti termin pesanan. Faktur pesanan belum terbit → tampil sebagai baris di faktur itu (`di_faktur`); sudah terbit → nota
tersendiri.

Hanya jalan bila `sales.ongkir_tagih_aktif` menyala untuk PT itu. PPN hanya bila `sales.ongkir_ppn_aktif`, dengan tarif dari aturan
pajak PT yang sudah ada.

TAHAN MATI. Id nota dicatat dulu di catatan ongkir, baru notanya dibuat: klik kedua atau percobaan ulang meneruskan nota yang sama.
Pembatalan menandai dulu, lalu membalik jurnal, tagihan, dan notanya; diulang aman.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, next_doc_number, now_iso
from db import db
from services import rencana_kirim as rk
from services.doc_events import catat_di_pesanan
from services.kunci_pesanan import kunci_pesanan

K_TAGIH = "sales.ongkir_tagih_aktif"
K_PPN = "sales.ongkir_ppn_aktif"
EPS = 0.01


async def aturan(entity_id: str) -> Dict[str, bool]:
    from services.config_resolver import value_of
    ctx = {"entity_id": entity_id or ""}
    return {"tagih_aktif": bool(await value_of(K_TAGIH, ctx)), "ppn_aktif": bool(await value_of(K_PPN, ctx))}


async def faktur_terbit(order: Dict[str, Any]) -> str:
    """Sebab faktur pesanan ini dianggap sudah terbit ("" = belum): faktur pajaknya terbit, fakturnya sudah ditandatangani,
    atau sudah ada pembayaran."""
    f = await db.tax_invoices.find_one({"order_id": order["id"], "status": {"$nin": ["draf", "batal"]}, "doc_kind": {"$ne": "retur"},
                                        "trigger": {"$ne": "ongkir"}},
                                       {"_id": 0, "number": 1})
    if f:
        return f"Faktur pajak {f.get('number') or ''} sudah terbit".replace("  ", " ")
    if await db.document_signatures.find_one({"doc_type": "invoice", "source_id": order["id"]}, {"_id": 1}):
        return "Fakturnya sudah ditandatangani"
    if float(order.get("paid_total") or 0) > EPS:
        return "Pesanan ini sudah dibayar"
    return ""


def _baris(d: Dict[str, Any], baris_id: str) -> Dict[str, Any]:
    r = next((x for x in d["rincian"] if x["id"] == baris_id), None)
    if not r:
        raise HTTPException(status_code=404, detail="Kiriman ini tidak ada di catatan ongkirnya.")
    return r


async def _pajak(amount: float, entity_id: str, kena: bool) -> Tuple[float, Dict[str, Any]]:
    """(PPN, dasar pengenaannya untuk faktur pajak) menurut aturan pajak PT hari ini."""
    if not kena:
        return 0.0, {}
    from services import tax_config_service as tcs
    from services.config_service import compute_tax
    potret = tcs.potret(await tcs.tax_settings(entity_id))
    t = await compute_tax(amount, entity_id, "excluded", snapshot=potret)
    return round(float(t.get("ppn_amount") or 0), 2), {**{k: t[k] for k in ("dpp", "ppn_rate", "effective_rate", "dpp_nilai_lain")}, "tax_snapshot": potret}


async def rancang(biaya_id: str, baris_id: str, amount: Optional[float] = None) -> Dict[str, Any]:
    """Pratinjau tagihan satu kiriman: nominal, PPN, dan masuk faktur atau nota tersendiri. Tidak menulis apa pun."""
    from services import ongkir_service as ok
    d = await ok.ambil(biaya_id)
    r = _baris(d, baris_id)
    a = await aturan(d["entity_id"])
    order = await db.sales_orders.find_one({"id": r["order_id"]}, {"_id": 0}) or {}
    net = ok._uang(r["amount"] if amount is None else amount, "Ongkir yang ditagih")   # noqa: SLF001
    ppn, pajak = await _pajak(net, d["entity_id"], a["ppn_aktif"])
    sebab = await faktur_terbit(order) if order else ""
    return {**a, "order_number": r["order_number"], "customer_name": r["customer_name"], "net": net, "ppn": ppn, "gross": round(net + ppn, 2),
            "di_faktur": not sebab, "sebab_nota": sebab, "pajak": pajak}


async def tagih(biaya_id: str, baris_id: str, actor: Dict[str, Any], *, amount: Optional[float] = None) -> Dict[str, Any]:
    from services import credit_note_service as cns
    from services import gl_service as gl
    from services import ongkir_service as ok
    from services import tax_invoice_service as tis
    d = await ok.ambil(biaya_id)
    r = _baris(d, baris_id)
    if not (await aturan(d["entity_id"]))["tagih_aktif"]:
        raise rk.galat("TAGIH_MATI", "Penagihan ongkir ke pelanggan belum dinyalakan untuk PT ini (Pengaturan › Penjualan › Ongkos kirim ke "
                                     "pelanggan). Ongkirnya tetap tercatat sebagai biaya.", 409)
    if r["ditanggung"] != "pelanggan":
        raise rk.galat("DITANGGUNG_KN", "Ongkir kiriman ini ditanggung kita, jadi tidak ditagihkan.", 409)
    async with kunci_pesanan(r["order_id"], "menagihkan ongkir"):
        d = await ok.ambil(biaya_id)
        r = _baris(d, baris_id)
        if d["status"] != "dicatat":
            raise rk.galat("SUDAH_BATAL", "Catatan ongkir ini sudah dibatalkan.", 409)
        order = await db.sales_orders.find_one({"id": r["order_id"]}, {"_id": 0})
        if not order or order.get("status") in gl.DEAD_STATUSES:
            raise rk.galat("PESANAN_BATAL", "Pesanannya sudah dibatalkan, jadi ongkirnya tidak bisa ditagihkan.", 409)
        tanda = r.get("nota") or {}
        if tanda.get("batal"):
            raise rk.galat("SEDANG_DIBATALKAN", "Tagihan ongkir ini sedang dibatalkan. Selesaikan pembatalannya dulu.", 409)
        ada = await db.credit_notes.find_one({"id": tanda["id"]}, {"_id": 0}) if tanda else None
        if ada and ada.get("status") == "posted":
            raise rk.galat("SUDAH_DITAGIH", f"Ongkir ini sudah ditagihkan ({ada.get('number', '')}).", 409)
        if not tanda:
            p = await rancang(biaya_id, baris_id, amount)
            if p["net"] <= EPS:
                raise rk.galat("ONGKIR_SALAH", "Isi ongkir yang ditagih.")
            from services.book_date import periksa_periode_dokumen_409
            await periksa_periode_dokumen_409(d["entity_id"], None, jenis="nota debit")
            tanda = {"id": new_id("dn"), "number": await next_doc_number("credit_notes", "number", "DN-", entity_id=d["entity_id"]),
                     "net": p["net"], "ppn": p["ppn"], "pajak": p["pajak"], "di_faktur": p["di_faktur"], "oleh": actor.get("name", ""), "pada": now_iso()}
            d = await _tulis(d, baris_id, tanda, actor, "tagih", tanda["number"])
        sj = ", ".join(r["shipment_nos"])
        await cns.issue(kind="debit_note", source=cns.SUMBER_ONGKIR, order=order, number=tanda["number"], net=tanda["net"], ppn=tanda["ppn"],
                        lines=[{"description": "Ongkos kirim", "label": f"Surat jalan {sj}", "line_total": tanda["net"]}], actor=actor,
                        refs={"biaya_kirim_id": d["id"], "logistics_id": r["logistics_id"]}, note_id=tanda["id"],
                         extra={"reason_label": f"Ongkos kirim {sj}", "di_faktur": tanda["di_faktur"], "pajak": tanda.get("pajak") or {}})
        await catat_di_pesanan(r["order_id"], "ongkir_ditagih", tanda["id"], f"{tanda['number']}: ongkos kirim surat jalan {sj}.", aktor=actor)
        nota = await cns.settle(tanda["id"], actor)
        # uang muka yang masih tersisa ikut menutup piutang baru ini; gagal → terlihat di notanya, surat jalan berikutnya menghitung ulang
        segar = await db.sales_orders.find_one({"id": r["order_id"]}, {"_id": 0}) or order
        await gl.post_durable("credit_notes", tanda["id"], lambda: gl.post_advance_reclass(segar), source_type="advance_reclass",
                              source_id=r["order_id"], field="reclass_gl_status")
        if tanda["ppn"] > EPS:      # PPN di buku harus punya dokumen pajak: dimuat faktur pesanannya, atau draf sendiri
            await tis.susulkan_ongkir(r["order_id"], actor=actor.get("name", ""))
    return {"nota": nota, "catatan": (await ok.lengkapi([await ok.ambil(biaya_id)]))[0]}


async def _tulis(d: Dict[str, Any], baris_id: str, nota: Optional[Dict[str, Any]], actor: Dict[str, Any], aksi: str, catatan: str) -> Dict[str, Any]:
    from services import ongkir_service as ok
    return await ok.ubah(d, {"rincian": [{**x, "nota": nota} if x["id"] == baris_id else x for x in d["rincian"]]}, actor, aksi, catatan)


async def batalkan(biaya_id: str, baris_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Tagihan ongkir yang salah ditarik: selama belum dibayar dan bulannya belum ditutup."""
    from input_rules import require_reason
    from services import billing_schedule_service as bss
    from services import gl_service as gl
    from services import ongkir_service as ok
    from services import pintu_status
    from services import tax_invoice_service as tis
    alasan = require_reason(alasan, label="Alasan membatalkan tagihan ongkir")
    d = await ok.ambil(biaya_id)
    oid = _baris(d, baris_id)["order_id"]
    async with kunci_pesanan(oid, "membatalkan tagihan ongkir"):
        d = await ok.ambil(biaya_id)
        tanda = _baris(d, baris_id).get("nota")
        if not tanda:
            raise rk.galat("SUDAH_BATAL", "Tagihan ongkir ini sudah dibatalkan.", 409)
        order = await db.sales_orders.find_one({"id": oid}, {"_id": 0}) or {}
        bruto = round(tanda["net"] + tanda["ppn"], 2)
        if not tanda.get("batal"):
            await _boleh_batal(order, bruto, d["entity_id"], tanda["number"])
            fkt = await tis.faktur_nota_ongkir(tanda["id"])
            if fkt and fkt["status"] != "draf":
                raise rk.galat("FAKTUR_TERBIT", f"Faktur pajak {fkt['number']} memuat ongkir ini dan sudah terbit. Batalkan fakturnya dulu, "
                                                "lalu batalkan tagihan ongkirnya.", 409)
            tanda = {**tanda, "batal": {"alasan": alasan, "oleh": actor.get("name", ""), "pada": now_iso()}}
            d = await _tulis(d, baris_id, tanda, actor, "batal_tagih", f"{tanda['number']}: {alasan}")
        await gl.post_durable(
            "credit_notes", tanda["id"],
            lambda: gl.reverse_document("amendment_debit_note", tanda["id"], actor_name=actor.get("name") or "system",
                                        reason=f"Tagihan ongkir {tanda['number']} dibatalkan: {tanda['batal']['alasan']}"),
            source_type=gl.jenis_pembalik("amendment_debit_note"), source_id=tanda["id"], field="void_gl_status", raise_on_fail=True)
        fkt = await tis.faktur_nota_ongkir(tanda["id"])
        if fkt and fkt["status"] == "draf":
            await tis.discard_draft(fkt["id"], f"Tagihan ongkir {tanda['number']} dibatalkan", actor)
        kini = now_iso()
        await pintu_status.tulis("credit_notes", {"id": tanda["id"], "status": {"$ne": "void"}}, {"$set": {
            "status": "void", "void_reason": tanda["batal"]["alasan"], "voided_by": tanda["batal"]["oleh"], "voided_at": kini, "updated_at": kini}},
            aktor=actor, catatan=tanda["batal"]["alasan"])
        await db.sales_orders.update_one({"id": oid}, {"$pull": {"extra_billing_lines": {"debit_note_id": tanda["id"]}}, "$set": {"updated_at": kini}})
        order = await db.sales_orders.find_one({"id": oid}, {"_id": 0}) or order
        piutang = max(0.0, (await gl.order_revenue_recognized(oid, order))["ar"] - gl.order_direct_ar_paid(order))
        lebih = round(await gl.order_advance_reclassed(oid) - min(gl.order_advance_total(order), piutang), 2)
        if lebih > EPS:
            await gl.post_durable(
                "credit_notes", tanda["id"], lambda: gl.post_advance_reclass_reversal(order, tanda["id"], lebih, label=tanda["number"]),
                source_type="advance_reclass_reversal", source_id=f"{oid}:{tanda['id']}", field="reclass_void_gl_status", raise_on_fail=True)
        from services import ar_allocation_service as aas
        await aas._segarkan(oid)   # noqa: SLF001 — status bayar mengikuti nilai tagihan baru, cara yang sama dengan `credit_note_service`
        await bss.sync_order(oid, alasan=f"Tagihan ongkir {tanda['number']} dibatalkan", actor=actor)
        await catat_di_pesanan(oid, "ongkir_tagih_batal", tanda["id"], f"{tanda['number']}: {tanda['batal']['alasan']}.",
                               aktor=tanda["batal"]["oleh"])
        await _tulis(await ok.ambil(biaya_id), baris_id, None, actor, "tagih_batal", tanda["number"])
    return (await ok.lengkapi([await ok.ambil(biaya_id)]))[0]


async def _boleh_batal(order: Dict[str, Any], bruto: float, entity_id: str, nomor: str) -> None:
    from services import gl_service as gl
    from services.credit_note_service import outstanding
    if outstanding(order) < bruto - EPS:
        raise rk.galat("SUDAH_DIBAYAR", f"{nomor} sudah dibayar pelanggan, jadi tidak bisa dibatalkan. Minta bagian keuangan membatalkan "
                                        "penerimaan uangnya dulu.", 409)
    try:
        await gl.preflight_posting(entity_id)
    except Exception as exc:
        raise rk.galat("PERIODE_TERTUTUP", str(exc), 409)
