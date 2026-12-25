"""G4-A — ongkir yang ditanggung pelanggan → tagihan tambahan pesanannya.

Satu nota debit (`credit_notes`, sumber `ongkir_kirim`) per kiriman: baris tagihannya masuk `sales_orders.extra_billing_lines[]`
lewat mesin nota yang sudah ada, piutangnya diakui saat itu juga ke akun penggantian ongkir (Pemetaan Akun), jatuh temponya
mengikuti termin pesanan. Faktur pesanan belum terbit → tampil sebagai baris di faktur itu (`di_faktur`); sudah terbit → nota
tersendiri.

Hanya jalan bila `sales.ongkir_tagih_aktif` menyala untuk PT itu. PPN hanya bila `sales.ongkir_ppn_aktif`, dengan tarif dari aturan
pajak PT yang sudah ada.

TAHAN MATI. Menagih dan membatalkan sama-sama menulis niatnya dulu (`services/niat.py`), lalu langkahnya di bawah kunci pesanan; tiap
langkah aman diulang. Yang terhenti diteruskan penyapu atau tombol yang sama, dengan id nota yang sama. Yang terhenti sebelum menulis
apa pun diperiksa lagi dari awal: bisa jadi catatannya sudah dibatalkan atau tagihannya sudah dibayar.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, next_doc_number, now_iso
from db import db
from services import niat
from services import rencana_kirim as rk
from services.doc_events import catat_di_pesanan
from services.pesanan_tuntas import kunci_pesanan

K_TAGIH = "sales.ongkir_tagih_aktif"
K_PPN = "sales.ongkir_ppn_aktif"
EPS = 0.01
TAGIH, BATAL = "tagih_ongkir", "batal_tagih_ongkir"      # jenis niatnya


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


async def _tulis(biaya_id: str, baris_id: str, nota: Optional[Dict[str, Any]], actor: Dict[str, Any], aksi: str, catatan: str) -> None:
    """Tanda tagihan satu kiriman di catatan ongkirnya. Satu truk membawa beberapa pesanan yang kuncinya berbeda, jadi catatan yang
    baru diubah lewat kiriman lain dibaca ulang lalu dicoba lagi."""
    from services import ongkir_service as ok
    for sisa in reversed(range(6)):
        d = await ok.ambil(biaya_id)
        if d["status"] != "dicatat":
            raise rk.galat("SUDAH_BATAL", "Catatan ongkir ini sudah dibatalkan.", 409)
        try:
            await ok.ubah(d, {"rincian": [{**x, "nota": nota} if x["id"] == baris_id else x for x in d["rincian"]]}, actor, aksi, catatan)
            return
        except HTTPException:
            if not sisa:
                raise


async def _terhenti(jenis: str, biaya_id: str, baris_id: str) -> Optional[Dict[str, Any]]:
    """Proses `jenis` kiriman ini yang belum tuntas. Dibaca di bawah kunci pesanannya, jadi yang menjalankannya pasti sudah mati."""
    return await db[niat.COLL].find_one({"jenis": jenis, "doc_id": biaya_id, "isi.baris_id": baris_id, "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 0})


async def _mulai(jenis: str, d: Dict[str, Any], r: Dict[str, Any], tanda: Dict[str, Any], actor: Dict[str, Any], jalankan) -> Any:
    n = await niat.mulai(jenis, d["id"], entity_id=d["entity_id"], number=tanda["number"], amount=round(tanda["net"] + tanda["ppn"], 2), actor=actor,
                         isi={"biaya_id": d["id"], "baris_id": r["id"], "order_id": r["order_id"], "tanda": tanda})
    try:
        return await jalankan(n, actor)
    except Exception as exc:
        await niat.gagal(n, exc)
        raise


async def _lanjutkan(n: Dict[str, Any], actor: Dict[str, Any], untuk: str, jalankan) -> Any:
    async with kunci_pesanan(n["isi"]["order_id"], untuk):
        await niat.catat(n)      # 409 bila selama menunggu kuncinya sudah diteruskan orang lain
        return await jalankan(n, n.get("actor") or actor)      # tercatat atas nama yang memutuskannya


# ── menagih ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def tagih(biaya_id: str, baris_id: str, actor: Dict[str, Any], *, amount: Optional[float] = None) -> Dict[str, Any]:
    from services import ongkir_service as ok
    async with kunci_pesanan(_baris(await ok.ambil(biaya_id), baris_id)["order_id"], "menagihkan ongkir"):
        n = await _terhenti(TAGIH, biaya_id, baris_id)
        if n:
            return await niat.lanjutkan(n["id"], actor, paksa=True)
        d = await ok.ambil(biaya_id)
        r = _baris(d, baris_id)
        n = await _terhenti(BATAL, biaya_id, baris_id)
        if (r.get("nota") or {}).get("batal") or (n and r.get("nota")):
            raise rk.galat("SEDANG_DIBATALKAN", "Tagihan ongkir ini sedang dibatalkan. Selesaikan pembatalannya dulu.", 409)
        if n:      # pembatalannya tinggal ditutup
            await niat.lanjutkan(n["id"], actor, paksa=True)
        if not (await aturan(d["entity_id"]))["tagih_aktif"]:
            raise rk.galat("TAGIH_MATI", "Penagihan ongkir ke pelanggan belum dinyalakan untuk PT ini (Pengaturan › Penjualan › Ongkos kirim ke "
                                         "pelanggan). Ongkirnya tetap tercatat sebagai biaya.", 409)
        if r["ditanggung"] != "pelanggan":
            raise rk.galat("DITANGGUNG_KN", "Ongkir kiriman ini ditanggung kita, jadi tidak ditagihkan.", 409)
        await _boleh_tagih(d, r)
        tanda = r.get("nota")
        if tanda:
            ada = await db.credit_notes.find_one({"id": tanda["id"]}, {"_id": 0, "status": 1, "number": 1}) or {}
            if ada.get("status") == "posted" and not await _tanpa_dokumen_pajak(r["order_id"], tanda):
                raise rk.galat("SUDAH_DITAGIH", f"Ongkir ini sudah ditagihkan ({ada.get('number', '')}).", 409)
        else:
            p = await rancang(biaya_id, baris_id, amount)
            if p["net"] <= EPS:
                raise rk.galat("ONGKIR_SALAH", "Isi ongkir yang ditagih.")
            from services.book_date import periksa_periode_dokumen_409
            await periksa_periode_dokumen_409(d["entity_id"], None, jenis="nota debit")
            tanda = {"id": new_id("dn"), "number": await next_doc_number("credit_notes", "number", "DN-", entity_id=d["entity_id"]),
                     "net": p["net"], "ppn": p["ppn"], "pajak": p["pajak"], "di_faktur": p["di_faktur"], "oleh": actor.get("name", ""), "pada": now_iso()}
        return await _mulai(TAGIH, d, r, tanda, actor, _jalankan_tagih)


async def _boleh_tagih(d: Dict[str, Any], r: Dict[str, Any]) -> Dict[str, Any]:
    """Catatan dan pesanannya masih berlaku. → pesanannya."""
    from services import gl_service as gl
    if d["status"] != "dicatat":
        raise rk.galat("SUDAH_BATAL", "Catatan ongkir ini sudah dibatalkan.", 409)
    order = await db.sales_orders.find_one({"id": r["order_id"]}, {"_id": 0})
    if not order or order.get("status") in gl.DEAD_STATUSES:
        raise rk.galat("PESANAN_BATAL", "Pesanannya sudah dibatalkan, jadi ongkirnya tidak bisa ditagihkan.", 409)
    return order


async def _tanpa_dokumen_pajak(order_id: str, tanda: Dict[str, Any]) -> bool:
    """Nota ber-PPN yang sudah tuntas tetapi draf fakturnya tidak sempat dibuat. Draf yang dibuang orang tidak termasuk."""
    from services import tax_invoice_service as tis
    return tanda["ppn"] > EPS and "dibuat" in await tis.susulkan_ongkir(order_id) and bool(await tis.faktur_nota_ongkir(tanda["id"]))


async def lanjutkan_tagih(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    return await _lanjutkan(n, actor, "meneruskan tagihan ongkir", _jalankan_tagih)


async def _jalankan_tagih(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import credit_note_service as cns
    from services import gl_service as gl
    from services import ongkir_service as ok
    from services import tax_invoice_service as tis
    biaya_id, baris_id, tanda = (n["isi"][k] for k in ("biaya_id", "baris_id", "tanda"))
    d = await ok.ambil(biaya_id)
    r = _baris(d, baris_id)
    if not await db.credit_notes.find_one({"id": tanda["id"]}, {"_id": 1}):
        try:
            order = await _boleh_tagih(d, r)
            if not r.get("nota"):
                await _tulis(biaya_id, baris_id, tanda, actor, "tagih", tanda["number"])
        except HTTPException:
            await _lepas_tagih(n, actor, "tidak jadi ditagihkan")
            raise
        sj, nama = ", ".join(r["shipment_nos"]), await ok.nama_baris(d, r)
        await cns.issue(kind="debit_note", source=cns.SUMBER_ONGKIR, order=order, number=tanda["number"], net=tanda["net"], ppn=tanda["ppn"],
                        lines=[{"description": nama, "label": f"Surat jalan {sj}", "line_total": tanda["net"]}], actor=actor,
                        refs={"biaya_kirim_id": d["id"], "logistics_id": r["logistics_id"]}, note_id=tanda["id"],
                        extra={"reason_label": nama, "di_faktur": tanda["di_faktur"], "pajak": tanda.get("pajak") or {}})
    await catat_di_pesanan(r["order_id"], "ongkir_ditagih", tanda["id"], f"{tanda['number']}: ongkos kirim surat jalan {', '.join(r['shipment_nos'])}.", aktor=actor)
    nota = await cns.settle(tanda["id"], actor)
    # uang muka yang masih tersisa ikut menutup piutang baru ini; gagal → terlihat di notanya, surat jalan berikutnya menghitung ulang
    segar = await db.sales_orders.find_one({"id": r["order_id"]}, {"_id": 0})
    await gl.post_durable("credit_notes", tanda["id"], lambda: gl.post_advance_reclass(segar), source_type="advance_reclass",
                          source_id=r["order_id"], field="reclass_gl_status")
    if tanda["ppn"] > EPS:      # PPN di buku harus punya dokumen pajak: dimuat faktur pesanannya, atau draf sendiri
        await tis.susulkan_ongkir(r["order_id"], actor=actor.get("name", ""))
    await niat.tutup(n)
    return {"nota": nota, "catatan": (await ok.lengkapi([await ok.ambil(biaya_id)]))[0]}


async def _lepas_tagih(n: Dict[str, Any], actor: Dict[str, Any], sebab: str) -> None:
    """Tagihan yang terhenti sebelum notanya ada: tandanya dilepas, tidak ada yang perlu dibalik."""
    from services import ongkir_service as ok
    isi = n["isi"]
    if (_baris(await ok.ambil(isi["biaya_id"]), isi["baris_id"]).get("nota") or {}).get("id") == isi["tanda"]["id"]:
        await _tulis(isi["biaya_id"], isi["baris_id"], None, actor, "tagih_batal", f"{isi['tanda']['number']}: {sebab}")
    await niat.tutup(n, batal=True)


# ── membatalkan tagihan ─────────────────────────────────────────────────────────────────────────────────────────────
async def batalkan(biaya_id: str, baris_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Tagihan ongkir yang salah ditarik: selama belum dibayar dan bulannya belum ditutup."""
    from input_rules import require_reason
    from services import ongkir_service as ok
    alasan = require_reason(alasan, label="Alasan membatalkan tagihan ongkir")
    async with kunci_pesanan(_baris(await ok.ambil(biaya_id), baris_id)["order_id"], "membatalkan tagihan ongkir"):
        n = await _terhenti(BATAL, biaya_id, baris_id)
        if n:
            return await niat.lanjutkan(n["id"], actor, paksa=True)
        n = await _terhenti(TAGIH, biaya_id, baris_id)
        if n and not await db.credit_notes.find_one({"id": n["isi"]["tanda"]["id"]}, {"_id": 1}):
            await _lepas_tagih(n, actor, alasan)
            return (await ok.lengkapi([await ok.ambil(biaya_id)]))[0]
        if n:      # notanya sudah ada tetapi belum tuntas: dituntaskan dulu, lalu dibalik seluruhnya
            await niat.lanjutkan(n["id"], actor, paksa=True)
        d = await ok.ambil(biaya_id)
        r = _baris(d, baris_id)
        tanda = r.get("nota")
        if not tanda:
            raise rk.galat("SUDAH_BATAL", "Tagihan ongkir ini sudah dibatalkan.", 409)
        if not tanda.get("batal"):
            await _boleh_batal(r["order_id"], tanda, d["entity_id"])
            tanda = {**tanda, "batal": {"alasan": alasan, "oleh": actor.get("name", ""), "pada": now_iso()}}
        return await _mulai(BATAL, d, r, tanda, actor, _jalankan_batal)


async def lanjutkan_batal(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    return await _lanjutkan(n, actor, "meneruskan pembatalan tagihan ongkir", _jalankan_batal)


async def _jalankan_batal(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import ar_allocation_service as aas
    from services import billing_schedule_service as bss
    from services import gl_service as gl
    from services import ongkir_service as ok
    from services import pintu_status
    from services import tax_invoice_service as tis
    biaya_id, baris_id, oid, tanda = (n["isi"][k] for k in ("biaya_id", "baris_id", "order_id", "tanda"))
    batal = tanda["batal"]
    d = await ok.ambil(biaya_id)
    kini_ = _baris(d, baris_id).get("nota") or {}
    if kini_.get("id") == tanda["id"] and not kini_.get("batal"):
        try:      # belum ada yang dibalik: diperiksa sekali lagi, lalu ditandai
            await _boleh_batal(oid, tanda, d["entity_id"])
        except HTTPException:
            await niat.tutup(n, batal=True)
            raise
        await _tulis(biaya_id, baris_id, tanda, actor, "batal_tagih", f"{tanda['number']}: {batal['alasan']}")
    await gl.post_durable(
        "credit_notes", tanda["id"],
        lambda: gl.reverse_document("amendment_debit_note", tanda["id"], actor_name=actor.get("name") or "system",
                                    reason=f"Tagihan ongkir {tanda['number']} dibatalkan: {batal['alasan']}"),
        source_type=gl.jenis_pembalik("amendment_debit_note"), source_id=tanda["id"], field="void_gl_status", raise_on_fail=True)
    fkt = await tis.faktur_nota_ongkir(tanda["id"])
    if fkt and fkt["status"] == "draf":
        await tis.discard_draft(fkt["id"], f"Tagihan ongkir {tanda['number']} dibatalkan", actor)
    kini = now_iso()
    await pintu_status.tulis("credit_notes", {"id": tanda["id"], "status": {"$ne": "void"}}, {"$set": {
        "status": "void", "void_reason": batal["alasan"], "voided_by": batal["oleh"], "voided_at": kini, "updated_at": kini}}, aktor=actor, catatan=batal["alasan"])
    await db.sales_orders.update_one({"id": oid}, {"$pull": {"extra_billing_lines": {"debit_note_id": tanda["id"]}}, "$set": {"updated_at": kini}})
    order = await db.sales_orders.find_one({"id": oid}, {"_id": 0}) or {}
    piutang = max(0.0, (await gl.order_revenue_recognized(oid, order))["ar"] - gl.order_direct_ar_paid(order))
    lebih = round(await gl.order_advance_reclassed(oid) - min(gl.order_advance_total(order), piutang), 2)
    if lebih > EPS:
        await gl.post_durable(
            "credit_notes", tanda["id"], lambda: gl.post_advance_reclass_reversal(order, tanda["id"], lebih, label=tanda["number"]),
            source_type="advance_reclass_reversal", source_id=f"{oid}:{tanda['id']}", field="reclass_void_gl_status", raise_on_fail=True)
    await aas._segarkan(oid)   # noqa: SLF001 — status bayar mengikuti nilai tagihan baru, cara yang sama dengan `credit_note_service`
    await bss.sync_order(oid, alasan=f"Tagihan ongkir {tanda['number']} dibatalkan", actor=actor)
    await catat_di_pesanan(oid, "ongkir_tagih_batal", tanda["id"], f"{tanda['number']}: {batal['alasan']}.", aktor=batal["oleh"])
    if (_baris(await ok.ambil(biaya_id), baris_id).get("nota") or {}).get("id") == tanda["id"]:
        await _tulis(biaya_id, baris_id, None, actor, "tagih_batal", tanda["number"])
    await niat.tutup(n)
    return (await ok.lengkapi([await ok.ambil(biaya_id)]))[0]


async def _boleh_batal(order_id: str, tanda: Dict[str, Any], entity_id: str) -> None:
    from services import gl_service as gl
    from services import tax_invoice_service as tis
    from services.credit_note_service import outstanding
    nomor, order = tanda["number"], await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    if outstanding(order) < round(tanda["net"] + tanda["ppn"], 2) - EPS:
        raise rk.galat("SUDAH_DIBAYAR", f"{nomor} sudah dibayar pelanggan, jadi tidak bisa dibatalkan. Minta bagian keuangan membatalkan "
                                        "penerimaan uangnya dulu.", 409)
    try:
        await gl.preflight_posting(entity_id)
    except Exception as exc:
        raise rk.galat("PERIODE_TERTUTUP", str(exc), 409)
    fkt = await tis.faktur_nota_ongkir(tanda["id"])
    if fkt and fkt["status"] != "draf":
        raise rk.galat("FAKTUR_TERBIT", f"Faktur pajak {fkt['number']} memuat ongkir ini dan sudah terbit. Batalkan fakturnya dulu, "
                                        "lalu batalkan tagihan ongkirnya.", 409)


# ── pesanannya dibatalkan ───────────────────────────────────────────────────────────────────────────────────────────
async def _tagihan_pesanan(order_id: str) -> List[Dict[str, Any]]:
    """Semua tagihan ongkir pesanan ini yang masih hidup atau terhenti di tengah."""
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    async for d in db.biaya_kirim.find({"status": "dicatat", "rincian.order_id": order_id}, {"_id": 0, "id": 1, "entity_id": 1, "rincian": 1}).sort("id", 1):
        for r in d["rincian"]:
            if r["order_id"] == order_id and r.get("nota"):
                out[d["id"], r["id"]] = {"biaya_id": d["id"], "baris_id": r["id"], "entity_id": d["entity_id"], "nota": r["nota"]}
    async for n in db.niat_transaksi.find({"jenis": {"$in": [TAGIH, BATAL]}, "isi.order_id": order_id, "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 0}):
        out.setdefault((n["doc_id"], n["isi"]["baris_id"]), {"biaya_id": n["doc_id"], "baris_id": n["isi"]["baris_id"], "entity_id": n["entity_id"], "nota": None})
    return list(out.values())


async def periksa_batal_pesanan(order: Dict[str, Any]) -> None:
    """Pesanan boleh dibatalkan selama tagihan ongkirnya masih bisa ditarik. Uang yang masuk SESUDAH ongkirnya ditagih dianggap
    membayarnya; uang muka yang masuk sebelumnya tidak menghalangi dan kembali menjadi titipan pelanggan."""
    from services import gl_service as gl
    awal, akhir = f"Pesanan {order.get('number') or ''} belum bisa dibatalkan: ", ", lalu batalkan pesanannya."
    f = await db.tax_invoices.find_one({"order_id": order["id"], "trigger": "ongkir", "status": {"$nin": ["draf", "batal"]}}, {"_id": 0, "number": 1})
    if f:
        raise rk.galat("FAKTUR_TERBIT", f"{awal}faktur pajak {f.get('number') or ''} untuk ongkos kirimnya sudah terbit. Batalkan faktur itu "
                                        f"dulu (menu Faktur Pajak, alasan wajib){akhir}", 409)
    for t in await _tagihan_pesanan(order["id"]):
        tanda = t["nota"]
        if not tanda or tanda.get("batal"):
            continue
        uang = [p for p in order.get("payments") or [] if p.get("gl_bucket") not in gl.NOTE_BUCKETS and not p.get("reversed_by") and not p.get("reverses")
                and float(p.get("amount") or 0) > EPS and str(p.get("recorded_at") or "") >= str(tanda.get("pada") or "")]
        try:
            await _boleh_batal(order["id"], tanda, t["entity_id"])
        except HTTPException as exc:
            if exc.detail.get("code") != "SUDAH_DIBAYAR":
                raise rk.galat(exc.detail["code"], f"{awal}{exc.detail['message']}", 409)
            uang = uang or [{}]
        if uang:
            kw = ", ".join(dict.fromkeys(str(p.get("receipt_number") or "") for p in uang if p.get("receipt_number")))
            raise rk.galat("SUDAH_DIBAYAR", f"{awal}tagihan ongkos kirim {tanda['number']} sudah dibayar pelanggan{f' ({kw})' if kw else ''}. Kembalikan "
                                            f"uangnya dulu: bagian keuangan membatalkan penerimaan uang itu{akhir}", 409)


async def balik_untuk_pesanan(order: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> None:
    """Bagian dari pembatalan pesanan, di bawah kunci pesanannya: semua tagihan ongkirnya ditarik lewat pintu yang sama dengan
    "Batalkan tagihan". Ongkirnya sendiri tetap biaya kita. Semuanya diperiksa dulu, jadi tidak ada yang ditarik bila salah satunya
    ditolak. Aman diulang: yang sudah ditarik tidak ada lagi di daftarnya."""
    await periksa_batal_pesanan(order)
    for t in await _tagihan_pesanan(order["id"]):
        await batalkan(t["biaya_id"], t["baris_id"], f"Pesanan {order.get('number') or ''} dibatalkan: {alasan}"[:300], actor)
