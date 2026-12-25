"""RQC-T3 — pemegang barang retur qc2: ambil dari pelanggan, tanda terima (cetak/WA), kembalikan ke pelanggan.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.3, §5.4, §5.5(4), §6.1, §12.

* Lokasi roll berubah HANYA lewat `return_journey_service.scan` (satu penulis `roll_locations`, CAS `journey_rev`):
  `pickup` → tahap `picked_up` (dokumen `AMB`), `return_to_customer` → tahap `returned` (`KMB`). Dua pengambilan
  serentak atas roll yang sama: yang kalah 409 (CAS dokumen, atau roll sudah tidak di pelanggan →
  `BARANG_TIDAK_DI_TEMPAT`) — tepat satu kejadian `AMB`.
* Barang yang diambil BELUM masuk stok (roll tetap `delivered`); masuk karantina retur saat dipindai diterima di gudang.
* `receipt` dibangun dari kejadian `AMB` terakhir (`receipt_no` = `doc_no` kejadian itu); salurannya dicatat
  `log_receipt` (`receipt_log[]`).
* Semua fungsi menolak retur lama (409 `BUKAN_ALUR_QC2`). Galat berbentuk `HTTPException` (pola modul qc2).
"""
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services import return_journey_service as journey
from services import return_qc2_flow as qflow
from services import return_state as st
from services.return_qc2_flow import galat

HOLDER_TYPES = {"sales": "Sales", "armada": "Armada KN", "ekspedisi": "Ekspedisi"}
CHANNELS = ("cetak", "wa")
CATATAN_MIN = 5          # huruf, dihitung sesudah spasi tepi dibuang
PESAN_TIDAK_DI_TEMPAT = "Roll {roll} tidak berada di {tempat} — pindai di lokasi asal."
PESAN_ALASAN = "Tulis catatan pengembalian ke pelanggan (minimal 5 huruf)."
PESAN_DRAF = "Retur {nomor} masih draf — ajukan pemeriksaan awal dulu sebelum barangnya diambil."
PESAN_BELUM_DIAMBIL = "Retur {nomor} belum punya catatan barang diambil dari pelanggan."
PESAN_JENIS = "Pilih pemegang barang: Sales, Armada KN, atau Ekspedisi."
PESAN_NAMA = "Tulis nama sopir armada / nama ekspedisi yang membawa barang."
PESAN_SALURAN = "Saluran tanda terima harus cetak atau wa."


async def _retur(return_id: str) -> Dict[str, Any]:
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    qflow.wajib_qc2(ret)
    return ret


def _who(actor: Dict[str, Any]) -> str:
    return actor.get("name") or actor.get("email") or ""


def make_holder(holder: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """`{type, name, user_id, manifest_id}`; tipe `sales` → nama/id = pelaku (bukan isian bebas)."""
    t = str((holder or {}).get("type") or "").strip()
    if t not in HOLDER_TYPES:
        raise HTTPException(status_code=400, detail=PESAN_JENIS)
    if t == "sales":
        name, uid = _who(actor), actor.get("id", "")
    else:
        name, uid = str(holder.get("name") or "").strip()[:120], ""
        if not name:
            raise HTTPException(status_code=400, detail=PESAN_NAMA)
    return {"type": t, "name": name, "user_id": uid, "manifest_id": str(holder.get("manifest_id") or "")}


def holder_label(holder: Optional[Dict[str, Any]]) -> str:
    h = holder or {}
    jenis = HOLDER_TYPES.get(h.get("type") or "", "")
    return " · ".join(x for x in (jenis, h.get("name") or "") if x)


async def _pindai(return_id: str, stage: str, codes: List[str], actor: Dict[str, Any], warehouse_id: str = "",
                  **kw: Any) -> Dict[str, Any]:
    """`journey.scan` dengan galat dipetakan ke HTTP (409 tempat / balapan, 404, 400). `warehouse_id` = gudang pindai
    (RQC-T6: kiriman ke Rancamalang memindai berangkat/tiba di gudang)."""
    try:
        return await journey.scan(return_id, stage, list(codes or []), warehouse_id, _who(actor), **kw)
    except journey.BarangTidakDiTempat as e:
        raise galat(409, "BARANG_TIDAK_DI_TEMPAT", PESAN_TIDAK_DI_TEMPAT.format(roll=e.roll, tempat=e.tempat))
    except journey.JourneyConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


async def pickup(return_id: str, codes: List[str], holder: Dict[str, Any], actor: Dict[str, Any], *,
                 note: str = "", sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Roll diambil dari pelanggan oleh pemegang (sales / armada KN / ekspedisi) → `with_holder` (tanpa gudang).
    Retur draf → 400 (pengambilan sesudah diajukan, spec §5.1). → hasil `journey.scan` (+ `goods_stage`)."""
    ret = await _retur(return_id)
    if ret.get("status") == st.DRAFT:
        raise HTTPException(status_code=400, detail=PESAN_DRAF.format(nomor=ret.get("number") or return_id))
    h = make_holder(holder, actor)
    return await _pindai(return_id, "picked_up", codes, actor, note=note, holder=h, sekarang=sekarang)


async def return_to_customer(return_id: str, codes: List[str], note: str, actor: Dict[str, Any], *,
                             sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Barang yang dipegang KN (pemegang / gudang) dikembalikan ke pelanggan → `returned_to_customer`. Hanya untuk retur
    ditolak/dibatalkan atau roll tertolak (aturan di `journey.scan`); catatan wajib ≥ 5 huruf. G4-B — surat jalan kembalinya terbit
    bersama pindainya (`jemput_niat.kembalikan`)."""
    await _retur(return_id)
    catatan = str(note or "").strip()
    if len(catatan) < CATATAN_MIN:
        raise galat(400, "ALASAN_WAJIB", PESAN_ALASAN)
    from services import jemput_niat
    return await jemput_niat.kembalikan(return_id, actor, codes=codes, catatan=catatan, sekarang=sekarang)


def _last_pickup(ret: Dict[str, Any]) -> Dict[str, Any]:
    ev = next((e for e in reversed(ret.get("journey_events") or []) if e.get("stage") == "picked_up"), None)
    if not ev:
        raise HTTPException(status_code=404, detail=PESAN_BELUM_DIAMBIL.format(nomor=ret.get("number") or ret["id"]))
    return ev


def _roll_line(ret: Dict[str, Any], rid: str, roll_no: str) -> Dict[str, Any]:
    """Baris tanda terima satu roll: klaim (roll masih diklaim) atau qty jejak tolak (roll tertolak sesudah diambil)."""
    for it in ret.get("items") or []:
        rej = next((e for e in it.get("rejected_rolls") or [] if e.get("roll_id") == rid), None)
        if rid not in (it.get("roll_ids") or []) and not rej:
            continue
        d = (it.get("roll_details") or {}).get(rid) or {}
        qty = (it.get("roll_qtys") or {}).get(rid) if rej is None else rej.get("qty")
        cut = bool(d.get("cut_by_customer")) or d.get("est_length") is not None
        return {"roll_no": roll_no, "product_name": it.get("product_name", ""), "qty": float(qty or 0),
                "unit": it.get("unit", ""), "cut": cut, "est_length": d.get("est_length") if cut else None,
                "hangtag_missing": bool(d.get("hangtag_missing")), "label_missing": bool(d.get("label_missing"))}
    return {"roll_no": roll_no, "product_name": "", "qty": 0.0, "unit": "", "cut": False, "est_length": None,
            "hangtag_missing": False, "label_missing": False}


async def receipt(return_id: str) -> Dict[str, Any]:
    """Tanda terima pengambilan barang dari pelanggan (kejadian `AMB` terakhir)."""
    ret = await _retur(return_id)
    ev = _last_pickup(ret)
    toko = await db.customers.find_one({"id": ret.get("customer_id")}, {"_id": 0, "name": 1, "phone": 1}) or {}
    nos = list(ev.get("roll_nos") or [])
    rolls = [_roll_line(ret, rid, nos[i] if i < len(nos) else rid) for i, rid in enumerate(ev.get("roll_ids") or [])]
    return {"receipt_no": ev.get("doc_no", ""), "return_number": ret.get("number", ""),
            "customer_name": ret.get("customer_name") or toko.get("name", ""), "customer_phone": toko.get("phone") or "",
            "holder_label": holder_label(ev.get("holder")), "taken_at": ev.get("at", ""),
            "sales_name": (ret.get("precheck") or {}).get("by_name") or ret.get("created_by") or "", "rolls": rolls}


async def log_receipt(return_id: str, channel: str, actor: Dict[str, Any], *, sekarang: Optional[str] = None) -> None:
    """Catat saluran tanda terima (`cetak` / `wa`) untuk kejadian `AMB` terakhir → `receipt_log[]`."""
    if channel not in CHANNELS:
        raise HTTPException(status_code=400, detail=PESAN_SALURAN)
    ret = await _retur(return_id)
    ev = _last_pickup(ret)
    entry = {"receipt_no": ev.get("doc_no", ""), "channel": channel, "by": _who(actor), "at": sekarang or now_iso()}
    await db.sales_returns.update_one({"id": return_id}, {"$push": {"receipt_log": entry}})
