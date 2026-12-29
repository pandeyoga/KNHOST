"""L08 LN-081 — satu timeline kasus retur dengan jalur terpisah: izin · perjalanan masuk ·
QC per roll · disposisi stok · penyelesaian uang · pengiriman pengganti (jalur keluar, tidak
dicampur dengan kedatangan retur). Ringkasan qty dipisah per satuan; uang memakai basis nilai.

G4-B — linimasa yang sama dipakai komputer dan HP, retur jual (`timeline`) dan retur beli (`timeline_beli`): kejadiannya
dilengkapi penjemputan sopir, pemegang barang, keputusan barang per roll, dan surat jalan kirim balik; `tahap` = tujuh
langkahnya (`tahap_retur`) dan `posisi` = barangnya sekarang di mana (`posisi_retur`). Tiap kejadian menyebut langkahnya di
`tahap`."""
from typing import Any, Dict, List, Optional

from db import db
from services import posisi_retur as pr
from services import tahap_retur

LANES = {
    "approval": "Pengajuan & izin",
    "inbound": "Perjalanan masuk",
    "qc": "QC per roll",
    "disposition": "Disposisi stok",
    "settlement": "Penyelesaian uang",
    "replacement": "Pengiriman pengganti",
}
OUTCOME_LABEL = {"refund": "Refund", "store_credit": "Saldo pelanggan", "nego": "Nego (diskon)", "reject": "Ditolak"}
ROLL_STATUS_LABEL = {"quarantine": "Karantina", "available": "Tersedia", "scrapped": "Dibuang/BS",
                     "delivered": "Di pelanggan", "reserved": "Dipesan"}


#: langkah linimasa (`tahap_retur`) tiap jalur kejadian, bila kejadiannya tidak menyebut sendiri
_TAHAP_JALUR = {"approval": "disetujui", "inbound": "dibawa", "qc": "diperiksa", "disposition": "keputusan", "settlement": "hasil",
                "replacement": "hasil"}
_TAHAP_PINDAI = {"received": "tiba", "dispatched": "tiba", "arrived": "tiba", "lost": "tiba", "found": "dibawa", "returned": "hasil"}


def _ev(lane: str, at: str, title: str, by: str = "", detail: str = "", doc_no: str = "", tahap: str = "") -> Dict[str, Any]:
    return {"lane": lane, "tahap": tahap or _TAHAP_JALUR[lane], "at": at or "", "title": title, "by": by or "", "detail": detail,
            "doc_no": doc_no}


def _approval_events(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = [_ev("approval", ret.get("created_at"), "Retur dibuat", ret.get("created_by"),
               doc_no=ret.get("number", ""), tahap="diajukan")]
    if ret.get("submitted_at"):
        out.append(_ev("approval", ret["submitted_at"], "Diajukan untuk persetujuan", ret.get("submitted_by"), tahap="diajukan"))
    if ret.get("approved_at"):
        out.append(_ev("approval", ret["approved_at"], "Disetujui (izin retur)", ret.get("approved_by")))
    if ret.get("rejected_at"):
        out.append(_ev("approval", ret["rejected_at"], "Ditolak", ret.get("rejected_by"), ret.get("reject_reason", "")))
    return out


def _inbound_events(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for m in ret.get("milestones") or []:
        if m.get("milestone") in ("shipped_to_store", "goods_arrived"):
            out.append(_ev("inbound", m.get("at"), m.get("label", ""), m.get("by"), m.get("note", ""),
                           tahap="tiba" if m["milestone"] == "goods_arrived" else "dibawa"))
    for e in ret.get("journey_events") or []:
        where = (f"{e.get('warehouse_name')} → {e.get('to_warehouse_name')}" if e["stage"] == "dispatched"
                 else e.get("warehouse_name", ""))
        pengantar = pr.sebut_pengantar(e["holder"]) if e.get("holder") else ""
        extra = " · ".join(x for x in (where, pengantar and f"dibawa {pengantar}", f"{len(e.get('roll_ids') or [])} roll",
                                         e.get("carrier", ""), e.get("note", "")) if x)
        out.append(_ev("inbound", e.get("at"), e.get("label", ""), e.get("by"), extra, e.get("doc_no", ""),
                       _TAHAP_PINDAI.get(e["stage"], "dibawa")))
    return out


async def _jemput_events(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Penjemputan sopir dari perjalanannya sendiri: dijadwalkan, sopir berangkat, dibawa / tidak terambil. "Dibawa" yang sudah
    tercatat sebagai pindai pengambilan (dokumen perjalanan yang sama) tidak disebut dua kali."""
    terpindai = {e.get("doc_ref") for e in ret.get("journey_events") or [] if e.get("stage") in ("picked_up", "handover")}
    out: List[Dict[str, Any]] = []
    async for p in db.perjalanan_kirim.find({"jemput.return_id": ret["id"], "status": {"$ne": "batal"}},
                                            {"_id": 0, "number": 1, "tanggal": 1, "driver_name": 1, "jemput": 1, "created_at": 1,
                                             "created_by": 1, "berangkat_pada": 1}).sort("created_at", 1):
        j = next(x for x in p["jemput"] if x["return_id"] == ret["id"])
        sopir, no = f"sopir {p.get('driver_name') or ''}".strip(), p.get("number", "")
        out.append(_ev("inbound", j.get("dijadwalkan_pada") or p.get("created_at"), "Penjemputan dijadwalkan",
                       j.get("dijadwalkan_oleh") or p.get("created_by"), f"{sopir} · tanggal {_tanggal(p.get('tanggal'))}", no))
        if p.get("berangkat_pada"):
            out.append(_ev("inbound", p["berangkat_pada"], "Sopir berangkat", p.get("driver_name"), "", no))
        if j.get("status") == "gagal":
            out.append(_ev("inbound", j.get("pada"), "Barang tidak terambil", j.get("oleh"), j.get("catatan", ""), no))
        elif j.get("status") == "dibawa" and no not in terpindai:
            out.append(_ev("inbound", j.get("pada"), "Dibawa sopir", j.get("oleh"), j.get("catatan", ""), no))
    return out


def _tanggal(iso: Any) -> str:
    from services.pdf_resolvers import fmt_date
    return fmt_date(iso) if iso else "belum ditentukan"


async def _nasib_events(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    from services.return_qc2_bandung import FATES
    return [_ev("disposition", f.get("done_at"), f"Roll {f.get('roll_no', '')}: {FATES.get(f.get('fate'), 'diputus')}", f.get("by"))
            async for f in db.return_roll_fates.find({"return_id": ret["id"], "status": "done"},
                                                     {"_id": 0, "roll_no": 1, "fate": 1, "by": 1, "done_at": 1})]


async def _kirim_balik_events(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Barang yang dikirim balik ke pelanggan: surat jalannya sendiri (yang juga tampil di riwayat pesanan asalnya)."""
    return [_ev("replacement", s.get("created_at"), "Dikirim balik ke pelanggan", s.get("created_by"),
                f"{len(s.get('rolls') or [])} roll", s.get("shipment_no", ""))
            async for s in db.shipments.find({"return_id": ret["id"], "status": {"$ne": "cancelled"}},
                                             {"_id": 0, "created_at": 1, "created_by": 1, "rolls.roll_id": 1, "shipment_no": 1})]


def _replacement_events(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [_ev("replacement", m.get("at"), m.get("label", "Kirim ke pelanggan"), m.get("by"), m.get("note", ""))
            for m in ret.get("milestones") or [] if m.get("milestone") == "shipped_to_customer"]


def _location_text(loc: Dict[str, Any]) -> str:
    if not loc:
        return "Di pelanggan (belum diterima)"
    if loc.get("stage") == "in_transit":
        return f"Dalam perjalanan {loc.get('from_warehouse_name')} → {loc.get('to_warehouse_name')}"
    return ("Area QC · " if loc.get("is_qc_area") else "") + (loc.get("warehouse_name") or "")


async def _roll_rows(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    ids = [r for it in ret.get("items", []) for r in (it.get("roll_ids") or [])]
    docs = {r["id"]: r async for r in db.inventory_rolls.find(
        {"$or": [{"id": {"$in": ids}}, {"return_id": ret["id"]}]}, {"_id": 0})}
    whs = {w["id"]: w.get("name", "") async for w in db.warehouses.find({}, {"_id": 0, "id": 1, "name": 1})}
    locs = ret.get("roll_locations") or {}
    rows = []
    for it in ret.get("items", []):
        insp = it.get("inspection") or {}
        actuals = insp.get("roll_actuals") or {}
        # B3 (keputusan pemilik 26 Okt 2026) — grade PER ROLL dari hasil QC SPK (`roll_results`, ditulis
        # `return_service.complete_inspection_from_spk`); grade baris (terburuk) hanya cadangan untuk QC lama tanpa
        # hasil per roll — sumbernya disebut (`qc_grade_source`) supaya layar tidak menyamakan keduanya.
        per_roll = insp.get("roll_results") or {}
        for rid in it.get("roll_ids") or []:
            orig = docs.get(rid, {})
            rres = per_roll.get(rid) or {}
            # Disposisi: roll asli yang diaktifkan lagi, atau child potongan retur dari roll ini.
            disp = orig if orig.get("return_id") == ret["id"] else next(
                (d for d in docs.values() if d.get("return_id") == ret["id"] and d.get("parent_roll_id") == rid), {})
            claimed = float((it.get("roll_qtys") or {}).get(rid) or 0)
            rows.append({
                "roll_id": rid, "roll_no": orig.get("roll_no", rid), "product_name": it.get("product_name", ""),
                "unit": it.get("unit") or orig.get("unit", ""), "qty_claimed": round(claimed, 2),
                "location": _location_text(locs.get(rid) or {}), "location_stage": (locs.get(rid) or {}).get("stage", ""),
                "location_doc": (locs.get(rid) or {}).get("doc_no", ""),
                "qc_done": bool(insp), "qc_grade": rres.get("grade") or insp.get("grade", ""),
                "qc_grade_source": ("roll" if rres.get("grade") else ("line" if insp.get("grade") else "")),
                "qc_line_grade": insp.get("grade", ""),
                "qc_condition": rres.get("condition") or "",
                "qc_points": rres.get("points"),
                "qc_actual": (round(float(actuals[rid]), 2) if rid in actuals
                              else (round(claimed, 2) if insp else None)),
                "qc_disposition": insp.get("disposition", ""),
                "stock_roll_no": disp.get("roll_no", ""),
                "stock_status": ROLL_STATUS_LABEL.get(disp.get("status"), disp.get("status", "")),
                "stock_warehouse": whs.get(disp.get("warehouse_id"), ""),
            })
    return rows


def _summary(ret: Dict[str, Any], rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_unit: Dict[str, Dict[str, float]] = {}
    for it in ret.get("items", []):
        u = it.get("unit") or "-"
        g = by_unit.setdefault(u, {"unit": u, "claimed": 0.0, "accepted": 0.0, "settled": 0.0, "rolls": 0})
        g["claimed"] = round(g["claimed"] + float(it.get("quantity_returned") or 0), 2)
        insp = it.get("inspection") or {}
        if insp:
            acc = insp.get("accepted_qty")
            g["accepted"] = round(g["accepted"] + float(it.get("quantity_returned") if acc in (None, -1) else acc), 2)
        g["settled"] = round(g["settled"] + float(it.get("settled_qty") or 0), 2)
        g["rolls"] += len(it.get("roll_ids") or [])
    return {"per_unit": list(by_unit.values()),
            "value_basis": "Rupiah dari harga SO × qty per baris (bukan menjumlah satuan berbeda)"}


async def _settlement_events(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    if ret.get("settled_at"):
        cn = await db.credit_notes.find_one({"id": ret.get("credit_note_id")}, {"_id": 0}) if ret.get("credit_note_id") else None
        amt = float((cn or {}).get("gross_amount") or 0)
        detail = OUTCOME_LABEL.get(ret.get("outcome"), ret.get("outcome", ""))
        if cn:
            detail += f" · Nota Kredit Rp {amt:,.0f}".replace(",", ".")
        dec = ret.get("decision") or {}
        if dec.get("note"):
            detail += f" · Bukti keputusan: {dec['note']}"
        out.append(_ev("settlement", ret["settled_at"], "Diselesaikan", ret.get("settled_by"), detail,
                       ret.get("credit_note_number", "")))
    if ret.get("reversed_at"):
        out.append(_ev("settlement", ret["reversed_at"], "Penyelesaian dibalik", ret.get("reversed_by"),
                       ret.get("reversal_reason", "")))
    return out


def _hasil(ret: Dict[str, Any]) -> str:
    """Sebutan langkah terakhir: dokumen yang lahir dari retur ini."""
    beli = ret.get("linked_purchase_returns") or []
    return ", ".join(x for x in (
        f"Nota kredit {ret['credit_note_number']}" if ret.get("credit_note_number") else "",
        f"Ganti barang {ret['replacement_order_number']}" if ret.get("replacement_order_number") else "",
        "Kembali ke pemasok " + ", ".join(str(x.get("number") or "") for x in beli) if beli else "") if x)


async def timeline(ret: Dict[str, Any], *, posisi: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    rows = await _roll_rows(ret)
    events = _approval_events(ret) + _inbound_events(ret) + _replacement_events(ret) + await _jemput_events(ret)
    qc2 = ret.get("flow") == "qc2"
    if qc2:
        events += await _nasib_events(ret)
    events += await _kirim_balik_events(ret)
    if ret.get("inspected_at"):
        events.append(_ev("qc", ret["inspected_at"], "QC selesai", ret.get("inspected_by"),
                          f"{sum(1 for r in rows if r['qc_done'])} roll diperiksa",
                          ret.get("inspection_number", "")))
    elif (ret.get("qc2_summary") or {}).get("at"):
        q = ret["qc2_summary"]
        events.append(_ev("qc", q["at"], "QC selesai", "", f"{q.get('rolls_done') or 0} roll diperiksa", q.get("inspection_number", "")))
    for r in rows:
        if r["stock_roll_no"] and ret.get("settled_at") and not qc2:   # qc2: barangnya diputus per roll (`_nasib_events`)
            events.append(_ev("disposition", ret["settled_at"], f"Roll {r['stock_roll_no']} masuk stok",
                              ret.get("settled_by"), f"{r['stock_status']} · {r['stock_warehouse']}"))
    if ret.get("quarantine_released_at"):
        events.append(_ev("disposition", ret["quarantine_released_at"], "Karantina dilepas",
                          ret.get("quarantine_released_by"), ret.get("quarantine_release_notes", "")))
    events += await _settlement_events(ret)
    events.sort(key=lambda e: e["at"] or "")
    return {"lanes": LANES, "events": events, "rolls": rows, "summary": _summary(ret, rows),
            "status": ret.get("status"), "posisi": posisi or await pr.satu(pr.JUAL, ret),
            "tahap": tahap_retur.jual(ret, events, _hasil(ret))}


# ─── Retur beli ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def timeline_beli(ret: Dict[str, Any]) -> Dict[str, Any]:
    """Linimasa retur ke pemasok, bentuknya sama dengan retur jual (tanpa jalur dan tabel roll)."""
    from services.purchase_return_service import CARA_KIRIM
    asal = ret.get("origin_sales_return_number") or ""
    ev = [_ev("approval", ret.get("created_at"), "Retur dibuat", ret.get("created_by"), f"Dari retur jual {asal}" if asal else "",
              ret.get("number", ""), "diajukan")]
    tambah = lambda at, *a, **kw: ev.append(_ev(a[0], at, *a[1:], **kw)) if at else None   # noqa: E731
    tambah(ret.get("submitted_at"), "approval", "Diajukan untuk persetujuan", ret.get("submitted_by"), tahap="diajukan")
    for r in ret.get("harga_riwayat") or [{"at": ret.get("harga_diisi_at"), "by": ret.get("harga_diisi_oleh")}]:
        tambah(r.get("at"), "approval", f"Harganya mengikuti tagihan {r['tagihan']}" if r.get("tagihan") else "Harga beli diisi", r.get("by"))
    tambah(ret.get("approved_at"), "approval", "Disetujui", ret.get("approved_by"), ret.get("decision_notes") or "")
    tambah(ret.get("rejected_at"), "approval", "Ditolak", ret.get("rejected_by"), ret.get("reject_reason") or "")
    kirim = " · ".join(x for x in (CARA_KIRIM.get(ret.get("ship_method") or "", ""), ret.get("carrier"),
                                  ret.get("tracking_no") and f"resi {ret['tracking_no']}", ret.get("ship_notes")) if x)
    tambah(ret.get("shipped_at"), "inbound", "Dikirim ke pemasok", ret.get("shipped_by"), kirim)
    if ret.get("supplier_flow") and ret.get("accepted_at"):
        tolak = ret.get("supplier_rejected_rolls") or []
        tambah(ret["accepted_at"], "disposition", "Diterima pemasok", ret.get("accepted_by"),
               "Ditolak: " + "; ".join(f"{x.get('roll_no', '')} {x.get('reason', '')}".strip() for x in tolak) if tolak else "")
    tambah(ret.get("supplier_rejected_at"), "disposition", "Ditolak pemasok", ret.get("supplier_rejected_by"),
           ret.get("supplier_reject_reason") or "")
    tambah(ret.get("goods_back_at"), "inbound", "Barang kembali ke gudang", ret.get("goods_back_by"), ret.get("goods_back_notes") or "",
           tahap="tiba")
    tambah(ret.get("partial_goods_back_at"), "inbound", "Roll yang ditolak kembali ke gudang", ret.get("partial_goods_back_by"),
           ret.get("partial_goods_back_notes") or "", tahap="tiba")
    if ret.get("debit_note_number"):
        tambah(ret.get("accepted_at") or ret.get("approved_at"), "settlement", "Nota debit terbit",
               ret.get("accepted_by") or ret.get("approved_by"), doc_no=ret["debit_note_number"])
    tambah(ret.get("reversed_at"), "settlement", "Dibatalkan", ret.get("reversed_by"), ret.get("reversal_reason") or "")
    ev.sort(key=lambda e: e["at"] or "")
    return {"events": ev, "status": ret.get("status"), "posisi": await pr.satu(pr.BELI, ret), "tahap": tahap_retur.beli(ret, ev)}
