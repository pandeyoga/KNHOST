"""G6-B putaran 5 — PPN di faktur = PPN di buku sesudah harga dikoreksi lewat nota.

Nota koreksi berdiri di luar pesanannya (`sales_orders.grand_total` tidak berubah), jadi faktur yang memotret pesanan apa adanya
memuat harga lama sedangkan bukunya sudah memakai harga baru. Satu tempat untuk menjawab "berapa PPN yang seharusnya di faktur ini":

  belum terbit   faktur per pesanan (`pada_pesanan`) dan draf per surat jalan (`pada_surat_jalan`) dibangun dari nilai sesudah koreksi
  sudah terbit   harga turun, barangnya sudah dikirim → dokumen pajak retur (cara lama, `tax_invoice_service._draf_retur`)
                 selebihnya → fakturnya ditandai `perlu_diganti` {ppn_seharusnya, selisih_ppn, nota, sejak}; Ganti Faktur membangun
                 penggantinya dengan pembuat yang sama, dan tandanya hilang

Bentuk ini keputusan bawaan sampai ditanyakan ke konsultan pajak (`docs/gelombang-besar/hasil/G6-B.md`). Nota yang dimuat dicatat di
`nota_koreksi_ids`, seperti `nota_ongkir_ids`: nota yang sudah dimuat faktur tidak mendapat dokumen retur lagi.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

from core_utils import now_iso, rupiah
from db import db
from services import gl_service as gl
from services import tax_invoice_service as tis

logger = logging.getLogger(__name__)
EPS = 0.005
RECEH = 1.0          # selisih PPN sampai satu rupiah = pembulatan
BUKAN_RETUR = ("amendment", "od_item_cancel")      # nota kredit yang mengubah nilai pesanan; retur barang punya dokumennya sendiri
MENGUBAH_NILAI = (*BUKAN_RETUR, "perubahan_pesanan")


def _tanda(nota: Dict[str, Any]) -> int:
    return -1 if (nota.get("kind") or "credit_note") == "credit_note" else 1


async def _nota(order_id: str) -> List[Dict[str, Any]]:
    """Nota koreksi yang ikut nilai efektif pesanan (saringan yang sama dengan `gl_service.order_effective_totals`)."""
    return await db.credit_notes.find({"order_id": order_id, "source": "amendment", "status": {"$ne": "void"}},
                                      {"_id": 0}).sort([("created_at", 1), ("id", 1)]).to_list(1000)


async def _dokumen_retur(order_id: str) -> Dict[str, Dict[str, Any]]:
    """Dokumen pajak retur hidup dari nota yang mengubah nilai pesanan: {nota: dokumennya}."""
    dok = {d["credit_note_id"]: d async for d in db.tax_invoices.find(
        {"order_id": order_id, "doc_kind": "retur", "status": {"$in": list(tis.STATUS_HIDUP)}}, {"_id": 0}) if d.get("credit_note_id")}
    sah = {n["id"] async for n in db.credit_notes.find({"id": {"$in": list(dok)}, "source": {"$in": list(BUKAN_RETUR)}}, {"_id": 0, "id": 1})}
    return {k: d for k, d in dok.items() if k in sah}


async def sudah_dimuat(nota_id: str, order_id: str) -> Optional[Dict[str, Any]]:
    """Faktur hidup pesanan ini yang memuat nota koreksinya."""
    return await db.tax_invoices.find_one({"order_id": order_id, "nota_koreksi_ids": nota_id, "status": {"$in": list(tis.STATUS_HIDUP)}, "replaced_by_id": None},
                                          {"_id": 0, "id": 1, "trigger": 1, "order_id": 1, "order_number": 1, "shipment_no": 1})


# ── Faktur per pesanan ──────────────────────────────────────────────────────────────────────────────────────────────
async def _selisih_pesanan(order: Dict[str, Any], retur: Dict[str, Dict[str, Any]]) -> Tuple[float, float]:
    """(bersih, PPN) yang ditambahkan pada pesanan mentahnya. Yang sudah dikurangkan dokumen retur ditambahkan lagi: dokumen itu
    tetap berdiri di samping fakturnya."""
    eff = await gl.order_effective_totals(order)
    ppn0 = float(order.get("ppn_amount") or 0)
    ppn = eff["ppn"] - ppn0 + sum(float(d.get("ppn_amount") or 0) for d in retur.values())
    bersih = eff["net"] - (float(order.get("grand_total") or 0) - ppn0) + sum(float(d.get("net_subtotal") or 0) for d in retur.values())
    return round(bersih, 2), round(ppn, 2)


def _per_barang(nota: Dict[str, Any], order: Dict[str, Any], isian: Tuple[str, ...]) -> Dict[str, float]:
    """Nilai bersih bertanda nota ini per barang. Nota dari sebelum rincian dicatat: barang yang disebut notanya, sebanding nilainya."""
    if nota.get("rincian"):
        return {x["product_id"]: sum(x[k] for k in isian) for x in nota["rincian"]}
    nilai = {"sekarang": float(nota.get("net_amount") or 0) - float(nota.get("deferred_net") or 0), "nanti": float(nota.get("deferred_net") or 0)}
    kena = {ln.get("product_id") for ln in nota.get("lines") or [] if ln.get("product_id")}
    bobot = {it.get("product_id"): float(it.get("line_total") or 0) for it in order.get("items") or [] if not kena or it.get("product_id") in kena}
    total = sum(bobot.values())
    return {p: _tanda(nota) * sum(nilai[k] for k in isian) * b / total for p, b in bobot.items()} if total else {}


async def pada_pesanan(snap: Dict[str, Any], order: Dict[str, Any]) -> Dict[str, Any]:
    """Potret pesanan (`_snapshot_from_order`) pada nilai sesudah koreksi. Tanpa nota koreksi → potretnya apa adanya."""
    nota, retur = await _nota(order["id"]), await _dokumen_retur(order["id"])
    bersih, ppn = await _selisih_pesanan(order, retur)
    if not nota or (abs(bersih) < EPS and abs(ppn) < EPS):
        return snap
    per: Dict[str, float] = {}
    for n in nota:   # nota yang punya dokumen retur: hanya bagian yang belum diakui (belum dikirim) yang dimuat di sini
        for p, v in _per_barang(n, order, ("nanti",) if n["id"] in retur else ("sekarang", "nanti")).items():
            per[p] = per.get(p, 0.0) + v
    from services.tax_config_service import round_money
    potret = snap.get("tax_snapshot") or {}
    satuan = potret.get("pembulatan_satuan") or "dua_desimal"
    faktor = int(potret["dpp_pembilang"]) / int(potret["dpp_penyebut"]) if potret.get("dpp_nilai_lain") and int(potret.get("dpp_penyebut") or 0) else 1.0
    nilai = round(bersih + ppn, 2) if snap["ppn_mode"] == "included" else bersih      # harga termasuk PPN: barisnya juga
    skala = nilai / bersih if abs(bersih) > EPS else 1.0
    items, sisa = [dict(x) for x in snap["items"]], nilai
    for x, it in zip(items, order.get("items") or []):
        d = round(per.pop(it.get("product_id"), 0.0) * skala, 2)
        if abs(d) > EPS:
            _ubah_baris(x, d)
            sisa = round(sisa - d, 2)
    if abs(sisa) > RECEH:    # tidak bisa ditunjuk barangnya (mis. barang yang batal dan dokumen returnya masih berdiri)
        items.append({"product_name": "Penyesuaian harga", "sku": "", "quantity": 1.0, "unit": "", "price": sisa, "subtotal": sisa,
                      "discount_amount": 0.0, "line_total": sisa})
    elif abs(sisa) > EPS and items:
        _ubah_baris(max(items, key=lambda x: abs(x["line_total"])), sisa)
    out = {**snap, "items": items, "nota_koreksi_ids": [n["id"] for n in nota if n["id"] not in retur]}
    for k, v in (("total_amount", nilai), ("net_subtotal", nilai), ("dpp", round_money(bersih * faktor, satuan)), ("ppn_amount", ppn),
                 ("grand_total", bersih + ppn)):
        out[k] = round(out[k] + v, 2)
    return out


def _ubah_baris(baris: Dict[str, Any], tambah: float) -> None:
    """Harga satuan di faktur = harga sesudah koreksi; potongan barisnya tetap."""
    baris["line_total"] = round(float(baris["line_total"]) + tambah, 2)
    baris["subtotal"] = round(baris["line_total"] + float(baris.get("discount_amount") or 0), 2)
    if float(baris.get("quantity") or 0):
        baris["price"] = round(baris["subtotal"] / float(baris["quantity"]), 2)


# ── Faktur per surat jalan ──────────────────────────────────────────────────────────────────────────────────────────
def _bagi_ke_surat_jalan(nota: Dict[str, Any], order: Dict[str, Any], kirim: List[Dict[str, Any]]) -> Dict[str, Tuple[float, float]]:
    """{surat jalan: (bersih, PPN)} bagian nota yang sudah diakui saat terbit, ke surat jalan yang mengirim barangnya, sebanding
    jumlahnya. Barang yang dikirim sesudah notanya sudah memakai harga baru di jurnal surat jalannya sendiri."""
    awal = "revenue_added" if _tanda(nota) > 0 else "revenue_reversed"
    bersih, ppn = float(nota.get(f"{awal}_net") or 0), float(nota.get(f"{awal}_ppn") or 0)
    if abs(bersih) < EPS:
        return {}
    lalu = [s for s in kirim if str(s.get("created_at") or "") <= str(nota.get("created_at") or "")] or kirim
    bobot: Dict[str, float] = {}
    for p, v in _per_barang(nota, order, ("sekarang",)).items():
        milik = [s for s in lalu if s.get("product_id") == p]
        qty = sum(float(s.get("qty") or 0) for s in milik)
        for s in milik:
            bobot[s["id"]] = bobot.get(s["id"], 0.0) + (v * float(s.get("qty") or 0) / qty if qty else 0.0)
    total, out, sisa = sum(bobot.values()), {}, [_tanda(nota) * bersih, _tanda(nota) * ppn]
    if abs(total) < EPS:
        return {}
    for i, (sid, b) in enumerate(bobot.items()):
        ambil = tuple(sisa) if i == len(bobot) - 1 else (round(_tanda(nota) * bersih * b / total, 2), round(_tanda(nota) * ppn * b / total, 2))
        out[sid], sisa = ambil, [round(s - a, 2) for s, a in zip(sisa, ambil)]
    return out


async def pada_surat_jalan(order: Dict[str, Any], shipment_no: str) -> Dict[str, Any]:
    """Koreksi yang menjadi bagian faktur satu surat jalan: {net, ppn, ids, per_ship}. Nota yang punya dokumen retur tidak ikut."""
    nota, retur = await _nota(order["id"]), await _dokumen_retur(order["id"])
    out: Dict[str, Any] = {"net": 0.0, "ppn": 0.0, "ids": [], "per_ship": {}}
    if not nota:
        return out
    kirim = await db.shipments.find({"order_id": order["id"], "status": {"$nin": list(tis._SJ_MATI)}},
                                    {"_id": 0, "id": 1, "product_id": 1, "qty": 1, "created_at": 1, "shipment_no": 1}).sort("created_at", 1).to_list(1000)
    milik = {s["id"] for s in kirim if s.get("shipment_no") == shipment_no}
    for n in nota:
        bagian = {s: v for s, v in _bagi_ke_surat_jalan(n, order, kirim).items() if s in milik} if n["id"] not in retur else {}
        for sid, (net, ppn) in bagian.items():
            out["per_ship"][sid] = round(out["per_ship"].get(sid, 0.0) + net, 2)
            out["net"], out["ppn"] = round(out["net"] + net, 2), round(out["ppn"] + ppn, 2)
        out["ids"] += [n["id"]] if bagian else []
    return out


# ── Tanda "Perlu diganti" ───────────────────────────────────────────────────────────────────────────────────────────
async def ppn_seharusnya(fkt: Dict[str, Any], order: Dict[str, Any]) -> Optional[float]:
    """PPN yang seharusnya di faktur terbit ini; None = bukan faktur atas barang pesanan, atau sumbernya sudah batal."""
    if order.get("status") in ("cancelled", "expired") or fkt.get("doc_kind") == "retur" or fkt.get("trigger") == tis.ONGKIR \
            or fkt.get("interco_pair_id"):
        return None
    if fkt.get("trigger") == "surat_jalan":
        sj = [s["id"] async for s in db.shipments.find({"order_id": order["id"], "shipment_no": fkt.get("shipment_no"),
                                                        "status": {"$nin": list(tis._SJ_MATI)}}, {"_id": 0, "id": 1})]
        jr = await tis._jurnal_surat_jalan(sj, order.get("entity_id") or "") if sj else {}
        return round(jr["ppn"] + (await pada_surat_jalan(order, fkt["shipment_no"]))["ppn"], 2) if jr.get("ids") else None
    ongkir = sum([float(n.get("ppn_amount") or 0) async for n in db.credit_notes.find({"id": {"$in": fkt.get("nota_ongkir_ids") or []}}, {"_id": 0, "ppn_amount": 1})])
    return round(float(order.get("ppn_amount") or 0) + (await _selisih_pesanan(order, await _dokumen_retur(order["id"])))[1] + ongkir, 2)


async def nilai_tanda(fkt: Dict[str, Any], order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Isi `perlu_diganti` menurut keadaan sekarang; None = fakturnya sudah benar."""
    if fkt.get("status") not in tis.STATUS_TERBIT or fkt.get("replaced_by_id"):
        return None
    harus = await ppn_seharusnya(fkt, order)
    beda = round((harus or 0.0) - float(fkt.get("ppn_amount") or 0), 2)
    if harus is None or abs(beda) <= RECEH:
        return None
    # sebabnya: koreksi harga yang belum dimuat faktur ini, dan nota atas perubahan isi pesanan sesudah fakturnya terbit
    dok = await _dokumen_retur(order["id"])
    nota = [n["number"] async for n in db.credit_notes.find(
        {"order_id": order["id"], "status": {"$ne": "void"}, "id": {"$nin": [*(fkt.get("nota_koreksi_ids") or []), *dok]}, "$or": [
            {"source": "amendment"}, {"source": {"$in": list(MENGUBAH_NILAI)}, "created_at": {"$gt": fkt.get("created_at") or ""}}]},
        {"_id": 0, "number": 1}).sort("created_at", 1)]
    return {"ppn_seharusnya": harus, "selisih_ppn": beda, "nota": nota[-5:]}


async def _samakan(f: Dict[str, Any], baru: Optional[Dict[str, Any]]) -> None:
    """Tanda faktur `f` dijadikan `baru` (None = dilepas); dikabarkan sekali saat pertama bertanda."""
    lama = f.get("perlu_diganti")
    if {k: v for k, v in (lama or {}).items() if k != "sejak"} == (baru or {}):
        return
    await db.tax_invoices.update_one({"id": f["id"]}, {"$set": {"perlu_diganti": {**baru, "sejak": (lama or {}).get("sejak") or now_iso()}}}
                                     if baru else {"$unset": {"perlu_diganti": ""}})
    if baru and not lama:
        await _kabari(f, baru)


async def _samakan_nota(order_id: str) -> None:
    """P2-C — dokumen pajak dari sebuah nota (retur, ongkir) mengikuti notanya: nota yang batal membuang drafnya, dan yang sudah terbit
    bertanda "Perlu dibatalkan" (`perlu_diganti.batal`) sampai Finance membatalkannya."""
    async for f in db.tax_invoices.find({"order_id": order_id, "credit_note_id": {"$nin": ["", None]}, "$or": [
            {"status": {"$in": list(tis.STATUS_HIDUP)}}, {"perlu_diganti": {"$exists": True}}]}, {"_id": 0}):
        batal = await tis.sumber_batal(f)
        if batal and f.get("status") == "draf":
            await tis.buang(f["id"], f"{batal} dibatalkan", "system")
            continue
        terbit = f.get("status") in tis.STATUS_TERBIT and not f.get("replaced_by_id")
        await _samakan(f, {"ppn_seharusnya": 0.0, "selisih_ppn": -round(float(f.get("ppn_amount") or 0), 2), "nota": [], "batal": batal}
                       if batal and terbit else None)


async def segarkan(order_id: str) -> None:
    """Draf per surat jalan dihitung ulang, dokumen pajak nota yang batal dibuang, dan tanda "Perlu diganti" disamakan dengan keadaan
    sekarang. Diulang tidak mengubah apa pun."""
    await _samakan_nota(order_id)
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    dok = await db.tax_invoices.find({"order_id": order_id, "doc_kind": {"$ne": "retur"}, **tis.BUKAN_ONGKIR}, {"_id": 0}).to_list(200)
    if not order or not dok:
        return
    for f in dok:
        if f.get("status") == "draf" and f.get("trigger") == "surat_jalan":
            await tis._draf_surat_jalan(order_id, f["shipment_no"])
            continue
        await _samakan(f, await nilai_tanda(f, order))


async def _kabari(fkt: Dict[str, Any], tanda: Dict[str, Any]) -> None:
    from services import notification_service as ns
    arah = "kurang" if tanda["selisih_ppn"] > 0 else "lebih"
    izin, kata, isi = "replace", "diganti", (f"Nilai {fkt.get('order_number') or 'pesanannya'} dikoreksi sesudah fakturnya terbit. PPN di "
                                             f"faktur {arah} {rupiah(abs(tanda['selisih_ppn']))}.")
    if tanda.get("batal"):
        izin, kata, isi = "cancel", "dibatalkan", (f"{tanda['batal']} sudah dibatalkan sesudah dokumen pajaknya terbit. Batalkan dokumen ini "
                                                   "di sini dan di Coretax.")
    try:
        await ns.create_addressed(
            permission=("tax_invoice", izin), entity_id=fkt.get("entity_id") or None, notif_type="faktur_perlu_diganti",
            ref=f"faktur_perlu_diganti:{fkt['id']}", title=f"Faktur Pajak {fkt.get('number')} perlu {kata}", body=isi, severity="warning",
            link="tax-invoices")
    except Exception as exc:  # noqa: BLE001 — tandanya sudah tersimpan dan tampil di daftar
        logger.warning("[faktur_koreksi] kabar faktur %s gagal: %s", fkt.get("number"), exc)


async def segarkan_aman(order_id: str) -> None:
    """Sesudah nota atau faktur pesanan ini berubah. Gagal tidak membatalkan nota atau fakturnya: job harian mengulang."""
    if not order_id:
        return
    try:
        await segarkan(order_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[faktur_koreksi] tanda faktur pesanan %s belum disegarkan: %s", order_id, getattr(exc, "detail", None) or exc)


async def pesanan_berfaktur(entity_id: str = "") -> List[str]:
    """Pesanan yang faktur terbitnya mungkin tidak lagi sama dengan nilainya: PPN-nya berbeda dari pesanannya, sudah bertanda, atau
    pesanannya punya nota yang mengubah nilai. Dibaca per 500 faktur; yang sama persis tidak dihitung satu per satu."""
    q = {"status": {"$in": list(tis.STATUS_TERBIT)}, "replaced_by_id": None, "doc_kind": {"$ne": "retur"}, "order_id": {"$nin": [None, ""]},
         **tis.BUKAN_ONGKIR, **({"entity_id": entity_id} if entity_id else {})}
    out, tumpuk = set(), []

    async def saring() -> None:
        ids = list({f["order_id"] for f in tumpuk})
        ppn = {o["id"]: float(o.get("ppn_amount") or 0) async for o in db.sales_orders.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "ppn_amount": 1})}
        nota = set(await db.credit_notes.distinct("order_id", {"order_id": {"$in": ids}, "source": {"$in": list(MENGUBAH_NILAI)}, "status": {"$ne": "void"}}))
        out.update(f["order_id"] for f in tumpuk if f.get("perlu_diganti") or f["order_id"] in nota or (
            f.get("trigger") != "surat_jalan" and abs(ppn.get(f["order_id"], 0.0) - float(f.get("ppn_amount") or 0)) > EPS))
        tumpuk.clear()

    async for f in db.tax_invoices.find(q, {"_id": 0, "order_id": 1, "ppn_amount": 1, "trigger": 1, "perlu_diganti": 1}):
        tumpuk.append(f)
        if len(tumpuk) >= 500:
            await saring()
    if tumpuk:
        await saring()
    return sorted(out | set(await _nota_batal(entity_id)))


async def _nota_batal(entity_id: str = "") -> List[str]:
    """P2-C — pesanan yang nota batalnya masih punya dokumen pajak yang belum disamakan (`_samakan_nota`)."""
    batal = await db.credit_notes.distinct("id", {"status": "void", **({"entity_id": entity_id} if entity_id else {})})
    return await db.tax_invoices.distinct("order_id", {
        "credit_note_id": {"$in": batal}, "$or": [{"status": "draf"}, {
            "status": {"$in": list(tis.STATUS_TERBIT)}, "replaced_by_id": None, "perlu_diganti.batal": {"$exists": False}}]}) if batal else []


async def periksa() -> Dict[str, Any]:
    """INV-TAX-OUT-02 (`verify_data_integrity`): PPN faktur setiap pesanan = PPN bukunya, atau selisihnya ditandai "Perlu diganti".
    → {diperiksa, salah[], ditandai[]}."""
    out: Dict[str, Any] = {"diperiksa": 0, "salah": [f"Pesanan {o}: nota yang batal masih punya dokumen pajak" for o in await _nota_batal()],
                           "ditandai": []}
    async for f in db.tax_invoices.find({"status": {"$in": list(tis.STATUS_TERBIT)}, "replaced_by_id": None, "doc_kind": {"$ne": "retur"},
                                         "order_id": {"$nin": [None, ""]}, **tis.BUKAN_ONGKIR}, {"_id": 0}):
        order = await db.sales_orders.find_one({"id": f["order_id"]}, {"_id": 0})
        harus = await ppn_seharusnya(f, order) if order else None
        if harus is None:
            continue
        out["diperiksa"] += 1
        tanda = float((f.get("perlu_diganti") or {}).get("selisih_ppn") or 0)
        beda = round(harus - float(f.get("ppn_amount") or 0) - tanda, 2)
        if abs(beda) > RECEH:
            out["salah"].append(f"{f.get('number')} ({order.get('number')}): PPN faktur {rupiah(f.get('ppn_amount') or 0)}, seharusnya {rupiah(harus)}, "
                                f"tanda {rupiah(tanda)}")
        elif tanda:
            out["ditandai"].append(f"{f.get('number')} selisih {rupiah(tanda)}")
        if f.get("trigger") != "surat_jalan" and order.get("status") in gl.FULLY_SHIPPED_STATUSES:
            buku, nilai = (await gl.order_revenue_recognized(order["id"]))["ppn"], (await gl.order_effective_totals(order))["ppn"]
            if buku and abs(buku - nilai) > RECEH:
                out["salah"].append(f"{order.get('number')}: PPN di buku {rupiah(buku)}, PPN nilai pesanan {rupiah(nilai)}")
    return out
