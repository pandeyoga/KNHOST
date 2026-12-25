"""RQC-T6 — kiriman retur ke Rancamalang: BERANGKAT dan TIBA (dipisah dari `return_manifest_service` supaya tiap berkas
≤ 400 baris; aturan & status lihat docstring modul itu, spec §5.5(4)).

* `dispatch` — per retur: roll di gudang → pindai `dispatched` (SJ, tujuan, ekspedisi/sopir, `doc_ref` = nomor kiriman);
  roll di pelanggan / pemegang → `handover` ke ekspedisi / armada (`holder.manifest_id`). Diperiksa dulu (masih ditunggu &
  masih di asal), lalu klaim kiriman; roll yang sudah berangkat dengan kiriman ini dilewati (ulang meneruskan).
* `receive` — di gudang tujuan: `in_transit` → `arrived`, dipegang ekspedisi/armada kiriman ini → `received` (nilai
  dalam perjalanan mendarat, Task 5); roll yang sudah ada di gudang tujuan diterima tanpa pindai; roll yang tidak akan
  tiba lewat kiriman ini (hilang, sudah dikembalikan, diterima di gudang lain, atau retur ditolak/dibatalkan / roll tidak
  lagi ditunggu selagi dipegang ekspedisi) DITUTUP tanpa pindai (`arrived_at` + `closed_reason`, perbaikan review 1);
  kunci `manifest_rolls` dilepas per baris selesai; status `partially_arrived` / `arrived` dihitung atas semua baris.
Lokasi hanya lewat `return_journey_service.scan` (CAS `journey_rev`) melalui `return_custody_service._pindai` (galat →
HTTP). Galat di tengah → kunci kiriman dilepas lalu dilempar ulang.
"""
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import now_iso
from db import db
from services import atomic_claim
from services import return_custody_service as custody
from services import return_manifest_service as rms
from services import return_qc2_flow as qflow
from services import status_history as sh
from services.return_qc2_flow import galat


async def dispatch(manifest_id: str, actor: Dict[str, Any], *, isian: Optional[Dict[str, Any]] = None,
                   sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Berangkatkan kiriman draf (lihat docstring modul). `isian` = ekspedisi / resi / sopir / kendaraan terakhir."""
    m = await rms.get(manifest_id)
    if m.get("status") != rms.DRAFT:
        raise HTTPException(status_code=409, detail=f"Kiriman {m['number']} sudah {rms._label(m)}.")
    if not m.get("rolls"):
        raise HTTPException(status_code=400, detail="Kiriman belum berisi roll — pindai roll dulu.")
    m = {**m, **rms._isian({**m, **{k: v for k, v in (isian or {}).items() if v is not None}})}
    nama = m["carrier"] if m["mode"] == "third_party" else m["driver"]
    if not nama:
        raise HTTPException(status_code=400, detail="Isi nama ekspedisi (pihak ketiga) atau sopir armada KN dulu.")
    for ret_id, rr in rms._kelompok(m["rolls"]).items():
        ret = await rms._retur(ret_id)
        for r in rr:
            if not rms._berangkat(m, ret, r["roll_id"]):
                rms._periksa_roll(m, ret, r["roll_id"], r["roll_no"])   # masih ditunggu kembali & masih di asal
    at, who = sekarang or now_iso(), rms._who(actor)
    await atomic_claim.claim(rms.COLL, m["id"], "return_manifest_dispatch", precondition={"status": rms.DRAFT},
                             actor=who, niat=rms.niat_isian(actor, isian=isian))
    try:
        for ret_id, rr in rms._kelompok(m["rolls"]).items():
            ret = await rms._retur(ret_id)
            ids = [r["roll_id"] for r in rr if not rms._berangkat(m, ret, r["roll_id"])]
            if not ids:
                continue
            kw = {"doc_ref": m["number"], "note": f"Kiriman {m['number']}", "sekarang": sekarang}
            if m["origin"]["kind"] == "gudang":
                await custody._pindai(ret_id, "dispatched", ids, actor, warehouse_id=m["origin"]["warehouse_id"],
                                      to_warehouse_id=m["destination_warehouse_id"], carrier=nama, **kw)
            else:
                holder = {"type": "ekspedisi" if m["mode"] == "third_party" else "armada", "name": nama,
                          "manifest_id": m["id"]}
                await custody._pindai(ret_id, "handover", ids, actor, holder=holder, **kw)
        return await db[rms.COLL].find_one_and_update(
            {"id": m["id"], "status": rms.DRAFT},
            {**atomic_claim.finish_set({"status": rms.DISPATCHED, **rms._isian(m), "dispatched_by": who,
                                        "dispatched_at": at, "updated_at": at}),
             "$push": {"status_history": sh.entry(rms.DISPATCHED, user=who, at=at)}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    except Exception:
        await atomic_claim.release(rms.COLL, m["id"])
        raise


async def _baris_kode(m: Dict[str, Any], codes: List[str]) -> List[Dict[str, Any]]:
    """Kode pindai (id / nomor roll / "Roll <nomor>" / tag RFID) → baris roll kiriman ini; kode lain → 400."""
    from services.return_qc2_precheck import _roll_dikenal, parse_kode
    idx: Dict[str, Dict[str, Any]] = {}
    for r in m.get("rolls") or []:
        idx[r["roll_id"]] = r
        idx[parse_kode(r.get("roll_no") or "")] = r
    out: Dict[str, Dict[str, Any]] = {}
    for c in codes or []:
        r = idx.get(str(c or "").strip()) or idx.get(parse_kode(c))
        if not r:   # tag RFID / EPC → roll yang dikenal (404 bila asing)
            r = idx.get((await _roll_dikenal(c))[1][0]["id"])
        if not r:
            raise HTTPException(status_code=400, detail=f"Kode {c} tidak termasuk kiriman {m['number']}.")
        out.setdefault(r["roll_id"], r)
    return list(out.values())


#: aksi baris kiriman saat diterima: pindai tiba / pindai terima / sudah di tujuan / tutup tanpa pindai / tidak dikenali
PINDAI_TIBA, PINDAI_TERIMA, SUDAH_TIBA, TUTUP, ASING = "arrived", "received", "tiba", "tutup", "asing"


def _aksi(m: Dict[str, Any], ret: Dict[str, Any], rid: str) -> Tuple[str, str]:
    """(aksi, alasan tutup) satu baris roll kiriman. Roll yang tidak akan pernah diterima lewat kiriman ini (hilang di
    perjalanan, sudah dikembalikan, diterima di gudang lain, atau masih di ekspedisi/armada padahal returnya sudah
    ditolak/dibatalkan atau rollnya tidak lagi ditunggu) DITUTUP tanpa pindai — kiriman tetap bisa tuntas. Roll dalam
    perjalanan selalu bisa dicatat tiba (journey menerima `arrived` juga untuk retur berakhir / roll tertolak)."""
    loc = rms._lokasi(ret, rid)
    stage = loc.get("stage")
    if rms._tiba(m, ret, rid):
        return SUDAH_TIBA, ""
    if stage == "lost":
        return TUTUP, "Ditandai hilang di perjalanan."
    if stage == "returned_to_customer":
        return TUTUP, "Sudah dikembalikan ke pelanggan."
    if stage in ("received", "arrived"):
        return TUTUP, f"Diterima di gudang lain ({loc.get('warehouse_name') or loc.get('warehouse_id') or '-'})."
    if not rms._berangkat(m, ret, rid):
        return ASING, ""
    if stage == "in_transit":
        return PINDAI_TIBA, ""
    if ret.get("status") in qflow.END_STATUSES:
        return TUTUP, "Retur ditolak/dibatalkan — barang dikembalikan ke pelanggan dari pemegang."
    if rid not in qflow.expected_rolls(ret):
        return TUTUP, "Roll tidak lagi ditunggu kembali (diputus Diskon / ditolak per roll)."
    return PINDAI_TERIMA, ""


async def receive(manifest_id: str, codes: List[str], warehouse_id: str, actor: Dict[str, Any], *,
                  sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Terima roll kiriman di gudang tujuan (lihat docstring modul). Baris lain kiriman yang tidak akan tiba (`_aksi`
    TUTUP) ikut ditutup saat ini juga; kemajuan ditulis per retur (ulang meneruskan)."""
    m = await rms.get(manifest_id)
    if m.get("status") not in (rms.DISPATCHED, rms.PARTIAL):
        raise HTTPException(status_code=409, detail=(
            f"Kiriman {m['number']} berstatus {rms._label(m)} — hanya kiriman yang sudah berangkat yang diterima."))
    if warehouse_id != m["destination_warehouse_id"]:
        raise HTTPException(status_code=400, detail=(
            f"Kiriman {m['number']} menuju {m.get('destination_warehouse_name') or 'gudang tujuan'} — terima di sana."))
    if not codes:
        raise HTTPException(status_code=400, detail="Pindai minimal satu roll.")
    minta = {r["roll_id"] for r in await _baris_kode(m, codes) if not r.get("arrived_at")}
    tiba = [bool(r.get("arrived_at")) for r in m["rolls"]]
    if not minta and m["status"] == (rms.ARRIVED if all(tiba) else rms.PARTIAL):
        return m   # G7-T2 — status yang tertinggal dari rollnya (server mati di antaranya) tetap diselesaikan di bawah
    for ret_id, rr in rms._kelompok([r for r in m["rolls"] if r["roll_id"] in minta]).items():
        ret = await rms._retur(ret_id)
        asing = next((r for r in rr if _aksi(m, ret, r["roll_id"])[0] == ASING), None)
        if asing:
            raise galat(409, "BARANG_TIDAK_DI_TEMPAT", custody.PESAN_TIDAK_DI_TEMPAT.format(
                roll=asing["roll_no"], tempat=f"kiriman {m['number']}"))
    at, who = sekarang or now_iso(), rms._who(actor)
    await atomic_claim.claim(rms.COLL, m["id"], "return_manifest_receive",
                             precondition={"status": {"$in": [rms.DISPATCHED, rms.PARTIAL]}}, actor=who,
                             niat=rms.niat_isian(actor, codes=codes, warehouse_id=warehouse_id))
    try:
        rolls = [dict(r) for r in m["rolls"]]
        for ret_id, rr in rms._kelompok([r for r in rolls if not r.get("arrived_at")]).items():
            ret = await rms._retur(ret_id)
            aksi = {r["roll_id"]: _aksi(m, ret, r["roll_id"]) for r in rr}
            kw = {"warehouse_id": warehouse_id, "doc_ref": m["number"], "note": f"Kiriman {m['number']}",
                  "sekarang": sekarang}
            for stage in (PINDAI_TIBA, PINDAI_TERIMA):
                ids = [rid for rid, (a, _) in aksi.items() if a == stage and rid in minta]
                if ids:
                    await custody._pindai(ret_id, stage, ids, actor, **kw)
            selesai = [r for r in rr if aksi[r["roll_id"]][0] in (SUDAH_TIBA, TUTUP)
                       or (r["roll_id"] in minta and aksi[r["roll_id"]][0] in (PINDAI_TIBA, PINDAI_TERIMA))]
            for r in selesai:
                r["arrived_at"] = at
                if aksi[r["roll_id"]][0] == TUTUP:
                    r["closed_reason"] = aksi[r["roll_id"]][1]
            await rms._lepas_roll(ret_id, [r["roll_id"] for r in selesai], m["id"])
            await db[rms.COLL].update_one({"id": m["id"]}, {"$set": {"rolls": rolls, "updated_at": at}})   # kemajuan
        status = rms.ARRIVED if all(r.get("arrived_at") for r in rolls) else rms.PARTIAL
        ops: Dict[str, Any] = atomic_claim.finish_set({"rolls": rolls, "status": status, "updated_at": at})
        if status != m["status"]:
            ops["$push"] = {"status_history": sh.entry(status, user=who, at=at)}
        return await db[rms.COLL].find_one_and_update({"id": m["id"]}, ops, projection={"_id": 0},
                                                  return_document=ReturnDocument.AFTER)
    except Exception:
        await atomic_claim.release(rms.COLL, m["id"])
        raise
