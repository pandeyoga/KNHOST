"""RQC — putusan boleh retur untuk retur pemeriksaan dua tahap (spec `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md`
§5.5(2), §6.1, §12).

* `flagged_rolls(ret, nos)` — roll yang masih diklaim dan bertanda hangtag hilang / label hilang (dipilih manual dari
  daftar SJ = label hilang). Pemutus wajib mencentang "Sudah saya periksa" + catatan ≥ 5 huruf.
* `cut_rolls(ret, nos)` — roll berperkiraan panjang (dipotong pelanggan, atau klaim form web di bawah panjang SJ):
  perkiraannya boleh diubah pemutus, 0 < x ≤ panjang SJ.
* `roll_numbers(ret)` — peta id → nomor roll untuk dua fungsi di atas (dokumen retur tidak menyimpan nomor roll).
* `before_approve(...)` — dipasang di `POST /sales-returns/{id}/approve` SESUDAH `decide_rolls` (roll yang ditolak sudah
  keluar dari klaim) dan SEBELUM `return_service.approve_return`. Retur lama (tanpa `flow`) dan retur yang tidak sedang
  menunggu persetujuan dikembalikan apa adanya (galat transisinya tetap dari `approve_return`). Retur qc2: tanda →
  `approval_ack`; perkiraan diubah → `roll_qtys`, `roll_details.est_length`, `quantity_returned` baris (Σ klaim roll),
  `estimate_history[]` (batas per roll & per produk dicek ulang di bawah kunci SO); penanggung ongkir dikunci
  (`ongkir_bearer_locked`, dibaca Task 6). Tulisan CAS pada status `pending_approval` + `updated_at` yang dibaca: dua
  pemutus yang membaca dokumen yang sama tidak bisa sama-sama menulis centang/perkiraan (yang kalah 409).
"""
import copy
import math
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import now_iso
from db import db
from services import return_qc2_flow as qflow
from services import return_state as st
from services.return_qc2_flow import galat
from services.return_qc2_precheck import PESAN_PERKIRAAN
from services.return_rolls_service import EPS, order_lock, returnable

PESAN_TANDA = ('Ada roll tanpa hangtag atau label ({rolls}). Centang "Sudah saya periksa" dan tulis catatan sebelum '
               'menyetujui.')
PESAN_BUKAN_KLAIM = "Roll {roll} tidak termasuk klaim retur ini (atau sudah ditolak)."
PESAN_BERUBAH = "Retur baru saja berubah oleh pengguna lain — muat ulang lalu ulangi."
CATATAN_MIN = 5          # huruf, dihitung sesudah spasi tepi dibuang
CATATAN_MAKS = 500


def _klaim(ret: Dict[str, Any]) -> Iterator[Tuple[int, Dict[str, Any], str, Dict[str, Any]]]:
    """(indeks baris, baris, roll_id, roll_details) untuk setiap roll yang masih diklaim."""
    for i, it in enumerate(ret.get("items") or []):
        det = it.get("roll_details") or {}
        for rid in it.get("roll_ids") or []:
            yield i, it, rid, det.get(rid) or {}


def _dipotong(d: Dict[str, Any]) -> bool:
    return bool(d.get("cut_by_customer")) or d.get("est_length") is not None


def flagged_rolls(ret: Dict[str, Any], nos: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    nos = nos or {}
    return [{"roll_id": rid, "roll_no": nos.get(rid) or rid, "hangtag_missing": bool(d.get("hangtag_missing")),
             "label_missing": bool(d.get("label_missing"))}
            for _, _, rid, d in _klaim(ret) if d.get("hangtag_missing") or d.get("label_missing")]


def cut_rolls(ret: Dict[str, Any], nos: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    nos = nos or {}
    out: List[Dict[str, Any]] = []
    for _, it, rid, d in _klaim(ret):
        if not _dipotong(d):
            continue
        est = d.get("est_length")
        out.append({"roll_id": rid, "roll_no": nos.get(rid) or rid,
                    "est_length": est if est is not None else (it.get("roll_qtys") or {}).get(rid),
                    "shipped_qty": float(d.get("shipped_qty") or 0), "unit": it.get("unit") or ""})
    return out


async def roll_numbers(ret: Dict[str, Any], extra: Iterable[str] = ()) -> Dict[str, str]:
    rids = list(dict.fromkeys([rid for _, _, rid, _ in _klaim(ret)] + [str(x) for x in extra]))
    return {r["id"]: r.get("roll_no") or r["id"] async for r in db.inventory_rolls.find(
        {"id": {"$in": rids}}, {"_id": 0, "id": 1, "roll_no": 1})}


def _perkiraan_baru(ret: Dict[str, Any], overrides: Dict[str, float], nos: Dict[str, str], who: str, at: str,
                    note: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(items baru, riwayat) — validasi semua override dulu; roll yang nilainya sama tidak dicatat."""
    items = copy.deepcopy(ret.get("items") or [])
    letak = {rid: i for i, it in enumerate(items) for rid in it.get("roll_ids") or []}
    riwayat: List[Dict[str, Any]] = []
    for rid, nilai in (overrides or {}).items():
        if rid not in letak:
            raise HTTPException(status_code=400, detail=PESAN_BUKAN_KLAIM.format(roll=nos.get(rid) or rid))
        it = items[letak[rid]]
        d = (it.get("roll_details") or {}).get(rid) or {}
        maks = float(d.get("shipped_qty") or 0)
        x = float(nilai)
        if not _dipotong(d) or not math.isfinite(x) or x <= 0 or x > maks + EPS:
            raise galat(400, "PERKIRAAN_DI_LUAR_BATAS", PESAN_PERKIRAAN.format(
                roll=nos.get(rid) or rid, maks=f"{maks:g}", satuan=it.get("unit") or ""))
        x = round(x, 2)
        qtys = it.setdefault("roll_qtys", {})
        lama = round(float(qtys.get(rid) or 0), 2)
        if abs(x - lama) < 1e-9:
            continue
        qtys[rid] = x
        it["roll_details"][rid]["est_length"] = x
        it["quantity_returned"] = round(sum(float(qtys.get(r) or 0) for r in it.get("roll_ids") or []), 2)
        for k in ("quantity_returned_input", "unit_input"):
            it.pop(k, None)
        riwayat.append({"roll_id": rid, "from": lama, "to": x, "by": who, "at": at, "note": note})
    return items, riwayat


async def _cek_batas(ret: Dict[str, Any], items: List[Dict[str, Any]], diubah: List[str]) -> None:
    """Klaim roll yang dinaikkan ≤ sisa roll itu (retur aktif lain ikut dihitung), lalu batas per produk SO."""
    from services import return_service
    sisa = {r["roll_id"]: r for r in (await returnable(ret["order_id"], exclude_id=ret["id"]))["rolls"]}
    for it in items:
        for rid in it.get("roll_ids") or []:
            r = sisa.get(rid)
            q = float((it.get("roll_qtys") or {}).get(rid) or 0)
            if rid in diubah and r and q > r["remaining"] + EPS:
                raise ValueError(f"Roll {r['roll_no'] or rid}: klaim {q:g} melebihi sisa yang bisa diretur "
                                 f"{r['remaining']:g} {r['unit']}.")
    await return_service.assert_return_within_limits(ret["order_id"], items, exclude_id=ret["id"])


async def _tulis(ret: Dict[str, Any], ops: Dict[str, Any]) -> Dict[str, Any]:
    fresh = await db.sales_returns.find_one_and_update(
        {"id": ret["id"], "status": st.PENDING_APPROVAL, "updated_at": ret.get("updated_at")}, ops,
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not fresh:
        raise HTTPException(status_code=409, detail=PESAN_BERUBAH)
    return fresh


async def before_approve(ret: Dict[str, Any], *, ack_flags: bool, ack_note: str,
                         roll_qty_overrides: Dict[str, float], actor: Dict[str, Any],
                         sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Langkah putusan qc2 sebelum status ditulis `approved`. → dokumen segar (retur lama: `ret` apa adanya)."""
    if not qflow.is_qc2(ret) or ret.get("status") != st.PENDING_APPROVAL:
        return ret
    nos = await roll_numbers(ret, extra=roll_qty_overrides or {})
    flags = flagged_rolls(ret, nos)
    note = str(ack_note or "").strip()[:CATATAN_MAKS]
    if flags and (not ack_flags or len(note) < CATATAN_MIN):
        raise galat(400, "TANDA_BELUM_DIPERIKSA", PESAN_TANDA.format(rolls=", ".join(f["roll_no"] for f in flags)))
    at = sekarang or now_iso()
    who = actor.get("name") or actor.get("email") or ""
    items, riwayat = _perkiraan_baru(ret, roll_qty_overrides or {}, nos, who, at, note)
    upd: Dict[str, Any] = {"ongkir_bearer_locked": True, "updated_at": at}
    if flags:
        upd["approval_ack"] = {"flags": flags, "note": note, "by": who, "by_id": actor.get("id", ""), "at": at}
    ops: Dict[str, Any] = {"$set": upd}
    if not riwayat:
        return await _tulis(ret, ops)
    upd["items"] = items
    ops["$push"] = {"estimate_history": {"$each": riwayat}}
    try:
        async with order_lock(ret["order_id"]):   # klaim retur lain atas SO ini tidak bisa menyusup di antara cek & tulis
            await _cek_batas(ret, items, [h["roll_id"] for h in riwayat])
            return await _tulis(ret, ops)
    except ValueError as e:   # batas klaim per roll / per produk, atau kunci SO sedang dipakai
        raise HTTPException(status_code=400, detail=str(e))
