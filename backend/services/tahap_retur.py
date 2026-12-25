"""G4-B — tujuh langkah satu retur untuk linimasanya: diajukan → disetujui → dibawa → tiba → diperiksa → keputusan → hasil.

Dipakai `return_timeline_service` untuk retur jual dan retur beli. Keadaan tiap langkah diturunkan dari dokumennya; kejadian di
bawah tiap langkah adalah kejadian linimasa yang sama (`event["tahap"]`), bukan catatan kedua.

Keadaan: `selesai` · `sekarang` · `nanti` · `batal` (berhenti di sini) · `lewat` (tidak perlu, mis. barang tetap di pelanggan).
Sesudah berhenti, langkah berikutnya hanya tampil bila memang ada kejadiannya (barang yang telanjur diterima lalu dikembalikan).
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from services import purchase_return_state as prs
from services import return_qc2_flow as qflow
from services import return_state as st
from services.posisi_retur import kunci_beli, kunci_jual

DIBAWA = {"dijemput": "Dijemput", "pickup_fleet": "Dijemput", "dikirim_toko": "Dikirim toko", "customer_courier": "Dikirim toko",
          "diantar_sales": "Diantar sales"}


def _baris(kunci: str, label: str, keadaan: str, events: List[Dict[str, Any]], catatan: str = "") -> Dict[str, Any]:
    milik = [e for e in events if e.get("tahap") == kunci]
    pada = [e for e in milik if e.get("at")] if keadaan in ("selesai", "batal") else []
    akhir = pada[-1] if pada else {}
    return {"kunci": kunci, "label": label, "keadaan": keadaan, "pada": akhir.get("at", ""), "oleh": akhir.get("by", ""),
            "catatan": catatan}


def _urutkan(langkah: List[tuple], events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`langkah` = (kunci, label, sudah, catatan); `sudah` None = tidak perlu, "batal" = berhenti di sini."""
    out, sekarang, berhenti = [], False, False
    for kunci, label, sudah, catatan in langkah:
        if berhenti:
            if not any(e.get("tahap") == kunci for e in events):
                continue
            keadaan = "selesai"
        elif sudah is None:
            keadaan = "lewat"
        elif sudah == "batal":
            keadaan, berhenti = "batal", True
        elif sudah:
            keadaan = "selesai"
        else:
            keadaan, sekarang = "nanti" if sekarang else "sekarang", True
        out.append(_baris(kunci, label, keadaan, events, catatan))
    return out


def _sebagian(ret: Dict[str, Any], lewat: tuple) -> str:
    """"2 dari 3 roll" bila rollnya terpencar; `lewat` = tahap barang yang sudah melampaui langkah ini. Roll yang hilang tidak lagi
    ditunggu di langkah mana pun, jadi tidak mengubah langkah yang sudah terjadi."""
    c = ret.get("goods_counts") or {}
    semua, sudah = sum(int(n or 0) for k, n in c.items() if k != "lost"), sum(int(c.get(k) or 0) for k in lewat)
    return f"{sudah} dari {semua} roll" if 0 < sudah < semua else ""


def _tiba_pertama(ret: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    """(pindai yang pertama kali menerima barangnya, kelanjutannya bila sesudah itu dipindah). Tempat, waktu, dan orang di
    langkah "Tiba di …" harus dari satu kejadian; gudang sesudahnya disebut di catatan."""
    pindai = [e for e in ret.get("journey_events") or [] if e.get("stage") in ("received", "arrived", "dispatched")]
    awal = next((e for e in pindai if e["stage"] != "dispatched"), {})
    akhir = pindai[-1] if pindai else {}
    if not awal or akhir is awal:
        return awal, ""
    if akhir["stage"] == "dispatched":
        return awal, f"lalu dikirim ke {akhir['to_warehouse_name']}" if akhir.get("to_warehouse_name") else ""
    pindah = akhir.get("warehouse_name") and akhir["warehouse_name"] != awal.get("warehouse_name")
    return awal, f"lalu tiba di {akhir['warehouse_name']}" if pindah else ""


def jual(ret: Dict[str, Any], events: List[Dict[str, Any]], hasil: str = "") -> List[Dict[str, Any]]:
    status, tahap, kunci, qc2 = ret.get("status"), ret.get("goods_stage") or "at_customer", kunci_jual(ret), qflow.is_qc2(ret)
    plan, kirim = ret.get("return_plan") or {}, ret.get("return_shipment") or {}
    selesai, diputus = status in st.SETTLED_STATES, status not in (st.DRAFT, st.PENDING_APPROVAL)
    dibalik = status == st.CANCELLED and bool(ret.get("approved_at"))
    batal = status in qflow.END_STATUSES and not dibalik
    tak_kembali = (qc2 and tahap == "not_returning") or (not qc2 and selesai and not ret.get("goods_arrived_at") and not ret.get("inspected_at"))
    urut = qflow.GOODS_ORDER.index(tahap) if tahap in qflow.GOODS_ORDER else len(qflow.GOODS_ORDER)
    if qc2:
        dibawa, tiba, periksa, putus = urut >= 1, urut >= 2, urut >= 5, urut >= 6
        dibawa = dibawa or kunci == "jalan"
        if tahap == "in_transit":   # pernah diterima gudang lalu dipindah, atau langsung dari toko naik kiriman
            tiba = any(e.get("stage") == "received" for e in ret.get("journey_events") or [])
    else:
        dibawa, tiba = kunci != "pelanggan", kunci in ("gudang", "periksa", "tuntas") or bool(ret.get("goods_arrived_at"))
        periksa, putus = bool(ret.get("inspected_at")) or status == st.INSPECTED or selesai, selesai
    if tahap == "lost":
        tiba = periksa = putus = None
    if tak_kembali:
        dibawa = tiba = periksa = putus = None
    if dibalik:   # langkah barang yang belum terjadi tidak lagi ditunggu
        dibawa, tiba, periksa, putus = (x or None for x in (dibawa, tiba, periksa, putus))
    awal, lanjut = _tiba_pertama(ret)
    gudang = awal.get("warehouse_name") or ""
    setuju: Any = "batal" if status == st.REJECTED or (batal and not ret.get("approved_at")) else diputus
    out = _urutkan([
        ("diajukan", "Diajukan", "batal" if batal and not ret.get("submitted_at") and not ret.get("approved_at") and status == st.CANCELLED
         else status != st.DRAFT, ""),
        ("disetujui", "Ditolak" if status == st.REJECTED else "Dibatalkan" if batal else "Disetujui", setuju, ret.get("reject_reason") or "" if status == st.REJECTED else ""),
        ("dibawa", DIBAWA.get(plan.get("cara") or kirim.get("method") or "", "Dibawa ke gudang"), dibawa,
         _sebagian(ret, qflow.GOODS_ORDER[1:]) if qc2 else ""),
        ("tiba", f"Tiba di {gudang}" if gudang else "Tiba di gudang", tiba,
         ", ".join(x for x in (_sebagian(ret, qflow.GOODS_ORDER[2:]) if qc2 else "", lanjut) if x)),
        ("diperiksa", "Diperiksa", periksa, _sebagian(ret, ("qc_done", "done")) if qc2 else ""),
        ("keputusan", "Keputusan barang", putus, _sebagian(ret, ("done",)) if qc2 else ""),
        ("hasil", "Dibatalkan" if dibalik else hasil or "Uang atau barang pengganti", "batal" if dibalik else selesai, ""),
    ], events)
    for x in out:
        if x["kunci"] == "tiba" and x["keadaan"] == "selesai" and awal.get("at"):
            x.update(pada=awal["at"], oleh=awal.get("by") or "")
    return out


def beli(ret: Dict[str, Any], events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    status, s, kunci = ret.get("status"), ret.get("supplier_status") or "", kunci_beli(ret)
    batal, setuju = status in ("rejected", "cancelled"), status == "approved"
    dibalik = status == "cancelled" and bool(ret.get("approved_at"))
    langsung = not ret.get("supplier_flow")   # pemasok sudah menerima di tempat: tidak ada kiriman yang dicatat
    dijawab = s in (prs.ACCEPTED, prs.REJECTED, prs.GOODS_BACK)
    nota = ret.get("debit_note_number") or ""
    kembali = bool(ret.get("supplier_partial")) or s in (prs.REJECTED, prs.GOODS_BACK)
    return _urutkan([
        ("diajukan", "Diajukan", "batal" if batal and not ret.get("submitted_at") and not ret.get("approved_at") and status == "cancelled"
         else status != "draft", ""),
        ("disetujui", "Ditolak" if status == "rejected" else "Dibatalkan" if batal and not dibalik else "Disetujui", "batal" if batal and not dibalik else setuju or dibalik,
         ret.get("reject_reason") or "" if status == "rejected" else ""),
        ("dibawa", "Dikirim ke pemasok", None if langsung else bool(ret.get("shipped_at")), ""),
        ("keputusan", {prs.REJECTED: "Ditolak pemasok", prs.GOODS_BACK: "Ditolak pemasok"}.get(s, "Jawaban pemasok"),
         dijawab or dibalik, f"{len(ret.get('supplier_rejected_rolls') or [])} roll ditolak" if ret.get("supplier_partial") else ""),
        *([("tiba", "Barang kembali ke gudang", kunci == "tuntas", "")] if kembali else []),
        ("hasil", "Dibatalkan" if dibalik else f"Nota debit {nota}" if nota else "Nota debit",
         "batal" if dibalik else None if s in (prs.REJECTED, prs.GOODS_BACK) else bool(nota) and setuju, ""),
    ], events)
