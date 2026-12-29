"""RQC-T6 — biaya kiriman retur ke Rancamalang: dijurnal sekali per kiriman (per revisi biaya), dibagi per roll ke tiap
retur; bagian retur ber-penanggung pelanggan menjadi `ongkir_pelanggan` (spec §5.5(4), §7, §14 P9/P11). Dipisah dari
`return_manifest_service` (urusan barang) karena ini urusan uang: izin `sales_return.post_logistics`, kontrak posting
`02_STANDAR` §1.

`set_cost`:
  1. PERIKSA — kiriman sudah berangkat dan tidak batal (roll sudah pasti, alokasi tidak berubah lagi); nominal > 0; PPN
     hanya bila `returns.logistics_vat_enabled` (selain itu 0, pola `return_logistics_service`); akun bayar ∈
     `return_logistics_service.pay_accounts` (kalimat `_pesan_akun_bayar`); tanpa pilihan → `retur.ongkir_pembayaran`
     yang bukan akun kontrol; periode PT terbuka → tanpa tulisan apa pun bila gagal.
  2. Klaim kiriman (`atomic_claim`, prasyarat revisi biaya yang dibaca).
  3. Biaya diubah → jurnal revisi lama dibalik (`reverse_document` di dalam `post_durable`, field `reversal_gl_status`;
     gagal = berhenti, biaya lama tetap berlaku).
  4. Biaya + alokasi per retur (`split_by_rolls` atas roll di kiriman) ditulis; jurnal revisi baru lewat `post_durable`
     (`source_id = <kiriman>:<rev>`; gagal → `gl_status=failed`, panel Posting Gagal jenis `return_manifest`, ulang
     `retry_cost`).
  5. Bagian pelanggan per retur → `return_qc2_ongkir.sync_share`; kelebihan potong (biaya turun sesudah dipotong) dicatat
     di alokasi (`kelebihan`).
  6. `finish_set` (lepas kunci). Galat di tengah → kunci dilepas; ulang aman (pembalik & jurnal idempoten per sumber,
     entri ongkir disesuaikan ke bagian terkini). Biaya sama dikirim ulang = tanpa revisi baru (jurnal yang belum terbit
     diulang).
"""
import math
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import now_iso
from db import db
from services import kas_ongkir_retur
from services import return_manifest_service as rms
from services import return_qc2_ongkir as ong

SOURCE = "return_manifest"
JENIS = "biaya kiriman retur"


async def _akun_bayar(entity_id: str, code: str) -> str:
    """Kode akun bayar pilihan Finance ("" = lawan bawaan `retur.ongkir_pembayaran`); tidak sah → 400."""
    from services import gl_mapping_service as glm
    from services import return_logistics_service as rl
    code = str(code or "").strip()
    if code:
        if code not in {a["code"] for a in await rl.pay_accounts(entity_id)}:
            raise HTTPException(status_code=400, detail=await rl._pesan_akun_bayar(entity_id, code))
        return code
    bawaan = await glm.account_for("retur.ongkir_pembayaran", entity_id or None)
    if bawaan in await glm.control_accounts(entity_id or None):
        raise HTTPException(status_code=400, detail=await rl._pesan_akun_bayar(entity_id, bawaan)
                            + " (akun bawaan dari Pemetaan Akun 'Lawan ongkir bawaan')")
    return ""


async def allocations(m: Dict[str, Any], amount: float) -> List[Dict[str, Any]]:
    """Bagian biaya per retur menurut jumlah roll di kiriman (P11) + penanggung yang dipotret di retur."""
    counts: Dict[str, int] = {}
    for x in m.get("rolls") or []:
        counts[x["return_id"]] = counts.get(x["return_id"], 0) + 1
    bagi = rms.split_by_rolls(amount, counts)
    rets = {r["id"]: r async for r in db.sales_returns.find({"id": {"$in": list(counts)}},
                                                            {"_id": 0, "id": 1, "number": 1, "ongkir_bearer": 1})}
    return [{"return_id": rid, "return_number": (rets.get(rid) or {}).get("number", ""), "rolls": n,
             "amount": bagi[rid], "bearer": ong.bearer_of(rets.get(rid) or {}), "kelebihan": 0.0}
            for rid, n in counts.items()]


async def post_cost(m: Dict[str, Any], *, raise_on_fail: bool = False) -> Dict[str, Any]:
    """Jurnal biaya revisi terkini lewat pintu tahan-gagal (idempoten per `<kiriman>:<rev>`)."""
    from services import gl_service as gl
    rev = int((m.get("cost") or {}).get("rev") or 0)
    return await gl.post_durable(rms.COLL, m["id"], lambda: gl.post_return_manifest_cost(manifest=m, rev=rev),
                                 source_type=SOURCE, source_id=f"{m['id']}:{rev}", raise_on_fail=raise_on_fail)


async def retry_cost(doc: Dict[str, Any], actor: Optional[Dict[str, Any]] = None) -> None:
    """Ulang panel Posting Gagal: PERIKSA periode dulu (tertutup → galat tanpa tulisan); klaim kiriman (serentak dengan
    `set_cost` → 409, bukan jurnal revisi basi); revisi TERKINI dibaca ulang dari basis data (salinan panel bisa basi) dan
    dijurnal hanya bila belum terbit."""
    from services import atomic_claim
    from services.return_qc2_transit import periode_tertutup
    tutup = await periode_tertutup(doc.get("entity_id", ""), JENIS)
    if tutup:
        raise RuntimeError(tutup)
    await atomic_claim.claim(rms.COLL, doc["id"], "return_manifest_cost_retry",
                             actor=(actor or {}).get("name") or "Ulang posting")
    try:
        m = await rms.get(doc["id"])
        if m.get("gl_status") != "posted":
            await post_cost(m, raise_on_fail=True)
        await _catat_kas(m)
    finally:
        await atomic_claim.release(rms.COLL, doc["id"])


def _nominal(v: Any, nama: str) -> float:
    try:
        x = round(float(v or 0), 2)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{nama} harus angka.")
    if not math.isfinite(x) or x < 0:
        raise HTTPException(status_code=400, detail=f"{nama} tidak boleh negatif.")
    return x


async def _jurnal_id(m: Dict[str, Any], rev: int) -> List[str]:
    return [j["id"] async for j in db.journal_entries.find({"source_type": SOURCE, "source_id": f"{m['id']}:{rev}", "status": {"$ne": "void"}}, {"_id": 0, "id": 1})]


async def _catat_kas(m: Dict[str, Any]) -> None:
    """PP-15 (PG-367) — kas untuk jurnal revisi terkini; aman diulang, juga dari Posting Gagal."""
    cost = m.get("cost") or {}
    if not cost.get("pay_kas"):
        return
    async for je in db.journal_entries.find({"source_type": SOURCE, "source_id": f"{m['id']}:{cost.get('rev')}", "status": {"$ne": "void"}}, {"_id": 0}):
        await kas_ongkir_retur.catat(SOURCE, je, cost["pay_kas"], f"Ongkir kiriman retur {m.get('number', '')}", cost.get("set_by") or "")


async def set_cost(manifest_id: str, amount: float, vat_amount: float, pay_account_code: str, actor: Dict[str, Any],
                   *, pay_account_id: str = "", sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Biaya kiriman (izin `sales_return.post_logistics` di router) — lihat docstring modul. → dokumen kiriman."""
    from services import atomic_claim as saga
    from services import gl_service as gl
    from services import return_logistics_service as rl
    from services.book_date import periksa_periode_dokumen_409
    m = await rms.get(manifest_id)
    if m.get("status") in (rms.DRAFT, rms.CANCELLED):
        raise HTTPException(status_code=409, detail=(
            f"Kiriman {m['number']} {rms.STATUS_LABEL[m['status']]} — biaya dicatat sesudah kiriman berangkat "
            "(roll sudah pasti)." if m["status"] == rms.DRAFT else f"Kiriman {m['number']} sudah dibatalkan."))
    amount, vat = _nominal(amount, "Biaya kiriman"), _nominal(vat_amount, "PPN ongkir")
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Biaya kiriman harus lebih dari 0.")
    eid = m["entity_id"]
    if not await rl.vat_enabled(eid):
        vat = 0.0
    code = await _akun_bayar(eid, pay_account_code)
    cur = m.get("cost") or {}
    try:   # PP-15 — rekening yang membayar jelas, dan kas revisi lama belum dicocokkan, sebelum apa pun ditulis
        kas = await kas_ongkir_retur.rekening(eid, code, pay_account_id, round(amount + vat, 2), actor, m)
        sama = bool(cur) and (float(cur.get("amount") or 0), float(cur.get("vat_amount") or 0), cur.get("pay_account_code") or "") == (amount, vat, code) \
            and (cur.get("pay_kas") or {}) == kas
        if cur and not sama:
            await kas_ongkir_retur.periksa_batal(SOURCE, await _jurnal_id(m, int(cur.get("rev") or 0)))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await periksa_periode_dokumen_409(eid, None, jenis=JENIS)
    who, at, old = actor.get("name") or actor.get("email") or "", sekarang or now_iso(), int(cur.get("rev") or 0)
    await saga.claim(rms.COLL, m["id"], "return_manifest_cost",
                     precondition={"cost.rev": old if cur else {"$exists": False}}, actor=who, niat=rms.niat_isian(
                         actor, amount=amount, vat_amount=vat, pay_account_code=pay_account_code, pay_account_id=pay_account_id))
    try:
        rev = old if sama else old + 1
        if not sama and old:
            await gl.post_durable(
                rms.COLL, m["id"], lambda: gl.reverse_document(SOURCE, f"{m['id']}:{old}", actor_name=who,
                                                               reason=f"Biaya kiriman {m['number']} diubah"),
                source_type=f"{SOURCE}_reversal", source_id=f"{m['id']}:{old}", field="reversal_gl_status",
                raise_on_fail=True)
            await kas_ongkir_retur.batalkan(SOURCE, await _jurnal_id(m, old), f"Biaya kiriman {m['number']} diubah", who)
        alok = await allocations(m, amount)   # selalu dihitung ulang: penanggung retur bisa berubah sejak biaya lalu
        ops: Dict[str, Any] = {"$set": {"allocations": alok, "updated_at": at}}
        if not sama:
            cost = {"amount": amount, "vat_amount": vat, "pay_account_code": code, "pay_kas": kas, "rev": rev, "set_by": who,
                    "set_by_id": actor.get("id", ""), "set_at": at}
            ops["$set"].update(cost=cost, gl_status="pending")
            ops["$push"] = {"cost_history": cost}
        await db[rms.COLL].update_one({"id": m["id"]}, ops)
        m = await rms.get(m["id"])
        if m.get("gl_status") != "posted":
            await post_cost(m)   # gagal → `gl_status=failed` + panel; biaya & bagian pelanggan tetap ditulis
        await _catat_kas(m)
        for a in alok:   # SEMUA retur: penanggung KN → bagian pelanggan 0 (entri yang masih bisa diubah dihapus)
            a.update(await ong.sync_share(m, a["return_id"], a["amount"], rev=rev, sekarang=at))
        return await db[rms.COLL].find_one_and_update(
            {"id": m["id"]}, saga.finish_set({"allocations": alok, "updated_at": at}), projection={"_id": 0},
            return_document=ReturnDocument.AFTER)
    except Exception:
        await saga.release(rms.COLL, m["id"])
        raise
