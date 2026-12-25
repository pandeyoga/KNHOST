"""P1-A (temuan IC1) — roll milik retur antar-PT dan jalan keluarnya selama barangnya belum berangkat.

Dulu persetujuan retur menerbitkan jurnal di dua buku tanpa menahan roll apa pun: roll yang diretur tetap bisa dijual, lalu
tugas gudangnya ditolak dan returnya tidak bisa dibatalkan. Sekarang, satu aturan untuk semua jalannya:

  * Retur yang disetujui SELALU menahan rollnya. Tahanannya adalah reservasi pindahan yang sama dengan tugas gudang antar-PT
    (`roll_service.reserve_rolls_for_transfer`, yang juga menghormati janji ke pesanan), dipasang sebelum statusnya berubah dan
    sebelum jurnal. Id pindahannya (`tahanan_transfer_id` di kedua dokumen) dipakai tugas gudangnya nanti, jadi roll yang
    ditahan persis roll yang dikirim. Rinciannya di `tahanan_rolls`.
  * Tugas gudang ditolak atau batal: rollnya ditahan lagi (`sesudah_tugas_gugur`).
  * Roll boleh diganti (`ganti_roll`): jumlah dan nilai returnya tetap, jadi jurnalnya tidak berubah.
  * Retur yang sudah disetujui boleh dibatalkan (`batal_disetujui`): jurnalnya dibalik di dua buku, tahanannya dilepas, tugas
    gudangnya ditutup, dan transaksi asalnya kembali seperti sebelum diretur.

Ketiganya memegang kunci dokumen retur DAN kunci transaksi asal, sama dengan `approve`; yang prosesnya mati diteruskan
`lanjutkan` dari `services/niat.PELANJUT_KUNCI`.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso, rupiah, timeline_entry
from db import db
from services import interco_service as ics

logger = logging.getLogger(__name__)
COLL = "interco_returns"
EPS = 0.01
AKSI_GANTI, AKSI_BATAL, AKSI_TAHAN = "interco_return_ganti_roll", "interco_return_batal_setuju", "interco_return_tahan_lagi"
AKSI = (AKSI_GANTI, AKSI_BATAL, AKSI_TAHAN)
SARAN = "Ganti rollnya, atau batalkan returnya."


def _irs():
    from services import interco_return_service
    return interco_return_service


# ── tahanan ──────────────────────────────────────────────────────────────────────────────────────
async def _sebab(product: Dict[str, Any], roll_ids: List[str], pemilik: str, asli: Any) -> str:
    """Kalimat untuk layar: roll mana yang tidak bisa ditahan dan kenapa. Tanpa roll bermasalah → kalimat pintu reservasinya."""
    from services import roll_state
    d = getattr(asli, "detail", None) or str(asli)
    pesan = str(d.get("message") if isinstance(d, dict) else d)
    sebutan = product.get("sku") or product.get("product_name") or product.get("product_id") or ""
    buruk = []
    async for r in db.inventory_rolls.find({"id": {"$in": roll_ids}}, {"_id": 0, "id": 1, "roll_no": 1, "status": 1, "owner_entity_id": 1}):
        if r.get("owner_entity_id") != pemilik:
            buruk.append(f"{r.get('roll_no') or r['id']} (sudah milik PT lain)")
        elif r.get("status") != "available":
            buruk.append(f"{r.get('roll_no') or r['id']} (sekarang {roll_state.label(r.get('status') or '')})")
    if not buruk:
        return f"{sebutan}: {pesan.rstrip('.')}. {SARAN}"
    return f"{sebutan}: roll {', '.join(buruk)} tidak bisa ditahan untuk retur ini. {SARAN}"


async def tahan(returner: Dict[str, Any], transfer_id: str, pilihan: Optional[Dict[int, List[str]]] = None,
                kurang: Optional[Dict[int, float]] = None) -> List[Dict[str, Any]]:
    """Tahan roll tiap baris retur untuk pindahan `transfer_id`. `pilihan` = roll per baris (bawaan: roll pilihan di dokumen;
    kosong → roll hasil retur pelanggan didahulukan); `kurang` = panjang yang masih harus ditahan per baris (bawaan: jumlah
    baris). Satu saja tidak bisa → semua yang sempat ditahan dilepas lagi dan 409. → baris `tahanan_rolls`."""
    from services.roll_service import reserve_rolls_for_transfer
    out: List[Dict[str, Any]] = []
    it: Dict[str, Any] = {}
    ids: List[str] = []
    try:
        for i, it in enumerate(returner.get("items") or []):
            qty = float(it.get("quantity") or 0) if kurang is None else float(kurang.get(i) or 0)
            if qty <= EPS:
                continue
            ids = list((pilihan or {}).get(i) or []) if pilihan is not None else list(it.get("roll_ids") or [])
            for r in await reserve_rolls_for_transfer(it["product_id"], returner["buyer_entity_id"], qty, transfer_id,
                                                      roll_ids=ids or None, prefer_origin_type="return"):
                out.append(_baris(i, r))
    except HTTPException as exc:
        await lepas(transfer_id)
        raise ics.IntercoConflict(await _sebab(it, ids, returner["buyer_entity_id"], exc)) from exc
    except Exception:
        await lepas(transfer_id)
        raise
    return out


async def lepas(transfer_id: str) -> None:
    """Lepas semua roll tahanan ini, termasuk potongan yang belum sempat lahir saat prosesnya mati (tanpa itu ia lahir belakangan
    dalam keadaan tertahan untuk pindahan yang sudah tidak ada)."""
    from services.roll_service import lanjutkan_belah, release_transfer_rolls
    if transfer_id:
        await lanjutkan_belah(transfer_id)
        await release_transfer_rolls(transfer_id)


def _baris(i: int, r: Dict[str, Any]) -> Dict[str, Any]:
    return {"baris": i, "product_id": r.get("product_id") or "", "roll_id": r["id"], "roll_no": r.get("roll_no") or "", "lot": r.get("lot") or "",
            "warehouse_id": r.get("warehouse_id") or "", "length": round(float(r.get("length_remaining") or 0), 4)}


def isian_tahanan(returner: Dict[str, Any], transfer_id: str, rolls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Kolom kedua dokumen sesudah rollnya ditahan. Baris yang rollnya dipilihkan aplikasi mencatat rollnya sekarang."""
    items = [dict(it) for it in returner.get("items") or []]
    for i, it in enumerate(items):
        mine = [r for r in rolls if r["baris"] == i]
        if mine and not it.get("roll_ids"):
            it.update(_roll_baris(mine))
    return {"tahanan_transfer_id": transfer_id, "tahanan_rolls": rolls, "items": items}


def _roll_baris(rolls: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"roll_ids": [r["roll_id"] for r in rolls], "roll_qtys": {r["roll_id"]: r["length"] for r in rolls},
            "roll_nos": {r["roll_id"]: r["roll_no"] for r in rolls}, "qty_rolls": len(rolls)}


async def yang_ditahan(transfer_id: str) -> List[Dict[str, Any]]:
    if not transfer_id:
        return []
    return await db.inventory_rolls.find({"reserved_ref.id": transfer_id, "reserved_ref.type": "transfer", "status": "reserved"},
                                         {"_id": 0}).to_list(None)


def id_tahanan(returner: Dict[str, Any]) -> str:
    """Pindahan yang sedang menahan roll retur ini. Dokumen dari sebelum aturan ini menahannya baru sejak tugas gudangnya dibuat."""
    return returner.get("tahanan_transfer_id") or returner.get("warehouse_transfer_id") or ""


async def id_tugas_baru(doc: Dict[str, Any]) -> str:
    """Id untuk tugas gudang berikutnya: id yang sudah menahan rollnya, kecuali id itu sudah pernah menjadi tugas."""
    t = doc.get("tahanan_transfer_id") or ""
    return new_id("trn") if not t or await db.warehouse_transfers.find_one({"id": t}, {"_id": 0, "id": 1}) else t


async def siap_dikirim(returner: Dict[str, Any], transfer_id: str) -> List[Dict[str, Any]]:
    """Roll untuk tugas gudang `transfer_id` (di bawah kunci transaksi asal): yang sudah ditahan sejak disetujui, atau, untuk
    dokumen dari sebelum aturan ini, ditahan sekarang. Yang ditahan sudah berkurang → 409, tahanannya tetap."""
    minta = sum(float(i.get("quantity") or 0) for i in returner.get("items") or [])
    # tahanannya masih bernama tugas gudang yang sudah ditutup (ganti roll yang tidak jadi) → berganti nama dulu
    await _pindah_tahanan([b["roll_id"] for b in returner.get("tahanan_rolls") or []], returner.get("tahanan_transfer_id") or "", transfer_id)
    ada = {r["id"]: r for r in await yang_ditahan(transfer_id)}
    rolls = [_baris(b["baris"], ada[b["roll_id"]]) for b in returner.get("tahanan_rolls") or [] if b["roll_id"] in ada]
    panjang = sum(b["length"] for b in rolls)
    if rolls and panjang < minta - EPS:
        raise ics.IntercoConflict(f"Roll yang ditahan untuk retur ini tinggal {panjang:g} dari {minta:g}. {SARAN}")
    if panjang > minta + EPS:   # rollnya dihitung ulang dan ternyata lebih panjang: dipotong lagi sesuai jumlah returnya
        await lepas(transfer_id)
        rolls = []
    rolls = rolls or await tahan(returner, transfer_id)
    try:
        await db[COLL].update_many({"return_pair_id": returner["return_pair_id"], "status": "approved"},
                                   {"$set": {**isian_tahanan(returner, transfer_id, rolls), "updated_at": now_iso()}})
    except Exception:
        await lepas(transfer_id)
        raise
    return rolls


async def tugas_tidak_jadi(return_pair_id: str, transfer_id: str) -> None:
    """Penerbitan tugas gudang yang mati sebelum tugasnya tersimpan: tahanan returnya kembali seperti di dokumennya, dan roll yang
    baru ditahan untuk tugas itu saja yang dilepas."""
    returner, _ = await _irs()._pair_docs(return_pair_id)
    lama = returner.get("tahanan_transfer_id") or ""
    if lama and returner["status"] == "approved":
        await _pindah_tahanan([b["roll_id"] for b in returner.get("tahanan_rolls") or []], transfer_id, lama)
    if lama != transfer_id:
        await lepas(transfer_id)


# ── kunci bersama dan pelanjutnya ────────────────────────────────────────────────────────────────
@asynccontextmanager
async def _pegang(returner: Dict[str, Any], aksi: str, actor: str, *, syarat: Optional[Dict[str, Any]] = None, niat: Optional[Dict[str, Any]] = None,
                  lanjut: bool = False):
    """Kunci dokumen retur, lalu transaksi asalnya (urutan yang sama dengan `approve`). Gagal SESUDAH keputusannya tertulis
    (`lk["berubah"]`) dan sebelum tuntas (`lk["tuntas"]`) → kunci returnya dibiarkan beserta sebabnya, terlihat dan bisa
    diteruskan di Kunci Saga."""
    from services import atomic_claim as _saga
    from services import niat as _niat
    lk = await _niat.ambil_kunci(COLL, returner, aksi) if lanjut else \
        await _saga.claim(COLL, returner["id"], aksi, precondition=syarat, actor=actor, niat=niat or {})
    token = lk[_saga.LOCK]["token"]
    try:
        async with ics.kunci_pasangan(lk["origin_pair_id"], aksi, actor, niat={"return_pair_id": lk["return_pair_id"]}):
            yield lk
    except Exception as exc:
        if lk.get("berubah") and not lk.get("tuntas"):
            await _saga.mark_failed(COLL, lk["id"], str(getattr(exc, "detail", None) or exc), token)
        raise
    finally:
        if not lk.get("berubah") or lk.get("tuntas"):
            await _saga.release(COLL, lk["id"], token)


async def lanjutkan(returner: Dict[str, Any], aksi: str, actor: str = "") -> None:
    """Teruskan ganti roll, batal, atau tahan lagi yang prosesnya mati. Batal yang belum sempat tertulis dijalankan dari awal;
    ditolak aturan → tidak jadi, dan tahanan rollnya tetap."""
    from services import atomic_claim as _saga
    from services import niat as _niat
    rp, lama = returner["return_pair_id"], returner.get("saga_lock") or {}
    oleh, niat = actor or lama.get("by") or "system", lama.get("niat") or {}
    if lama.get("action") != aksi:   # kunci returnya sudah dilepas orang: yang tersisa hanya kunci transaksi asalnya
        seller, _ = await ics._pair_docs(returner["origin_pair_id"])
        lk = await _niat.ambil_kunci(ics.COLL_ICT, seller, aksi)
        await _saga.release(ics.COLL_ICT, seller["id"], lk[_saga.LOCK]["token"])
    elif aksi == AKSI_GANTI:
        async with _pegang(returner, AKSI_GANTI, oleh, lanjut=True) as lk:
            rencana = (lk[_saga.LOCK].get("langkah") or {}).get("rencana")
            if rencana and lk.get("tahanan_transfer_id") != niat["baru"]:
                await _berlakukan_ganti(lk, niat, rencana["rolls"], oleh)
            else:
                lk["berubah"] = True
                await _tuntaskan_ganti(rp, niat)
                lk["tuntas"] = True
    elif aksi == AKSI_TAHAN:
        async with _pegang(returner, AKSI_TAHAN, oleh, lanjut=True) as lk:
            await _tahan_lagi(lk, niat)
    else:
        async with _pegang(returner, AKSI_BATAL, oleh, lanjut=True) as lk:
            if lk["status"] == "cancelled":
                lk["berubah"] = True
                await _tuntaskan_batal(rp, oleh, lk)
            else:
                await _batalkan(rp, oleh, niat["alasan"], lk)


async def tutup_tugas(returner: Dict[str, Any], alasan: str) -> str:
    """Tutup tugas gudang retur ini yang masih menunggu. → kodenya ("" bila tidak ada). Sedang/sudah diproses gudang → 409."""
    kode = await ics.tutup_tugas_menunggu({"interco_return_pair_id": returner["return_pair_id"]}, alasan,
                                          "jadi retur ini tidak diubah. Muat ulang untuk melihat hasilnya.")
    await _samakan_status_tugas(returner)
    return kode


async def _samakan_status_tugas(returner: Dict[str, Any]) -> None:
    """Status tugas gudang di kedua dokumen retur = status tugasnya sekarang (juga sesudah prosesnya mati di antaranya)."""
    tugas = await db.warehouse_transfers.find_one({"id": returner.get("warehouse_transfer_id") or "-"}, {"_id": 0, "status": 1})
    if tugas:
        await db[COLL].update_many({"return_pair_id": returner["return_pair_id"], "warehouse_transfer_status": {"$ne": tugas["status"]}},
                                   {"$set": {"warehouse_transfer_status": tugas["status"], "updated_at": now_iso()}})


# ── tugas gudang ditolak/batal → rollnya ditahan lagi ───────────────────────────────────────────
async def sesudah_tugas_gugur(transfer: Dict[str, Any]) -> None:
    """Gudang menolak atau membatalkan tugas retur: rollnya dilepas pintu pindahan, padahal returnya masih berlaku. Ditahan lagi
    di permintaan yang sama, sebelum barangnya dibagikan (`pembagian`). Tidak pernah menggagalkan keputusan gudangnya."""
    try:
        returner, _ = await _irs()._pair_docs(transfer["interco_return_pair_id"])
        if returner["status"] != "approved" or returner.get("warehouse_transfer_id") != transfer["id"] \
                or returner.get("warehouse_transfer_status") == transfer["status"]:   # sudah pernah ditangani
            return
        niat = {"transfer_id": new_id("trn"), "tugas": transfer["id"]}
        async with _pegang(returner, AKSI_TAHAN, "system", niat=niat,
                           syarat={"status": "approved", "warehouse_transfer_id": transfer["id"]}) as lk:
            await _tahan_lagi(lk, niat)
    except Exception as exc:  # noqa: BLE001 — saat tugas gudangnya dibuat lagi rollnya diperiksa dan ditahan (`siap_dikirim`)
        logger.warning("[retur antar-PT] roll %s belum ditahan lagi: %s", transfer.get("interco_return_number"), exc)


async def sapu_tugas_gugur(sejak: str, sebelum: str) -> int:
    """Penyapu berkala (`niat.sapu`): tugas gudang retur yang sudah ditolak atau batal, tetapi servernya mati sebelum rollnya ditahan
    lagi. → jumlah tugas yang diperiksa ulang."""
    n = 0
    async for t in db.warehouse_transfers.find({"interco_return_pair_id": {"$nin": [None, ""]}, "status": {"$in": ["rejected", "cancelled"]},
                                                "updated_at": {"$gt": sejak, "$lt": sebelum}}, {"_id": 0}):
        if await db[COLL].find_one({"return_pair_id": t["interco_return_pair_id"], "status": "approved", "warehouse_transfer_id": t["id"],
                                    "warehouse_transfer_status": {"$ne": t["status"]}, "saga_lock": {"$exists": False}}, {"_id": 1}):
            await sesudah_tugas_gugur(t)
            n += 1
    return n


async def _tahan_lagi(returner: Dict[str, Any], niat: Dict[str, Any]) -> None:
    baru = niat["transfer_id"]
    if returner["status"] != "approved" or returner.get("tahanan_transfer_id") == baru:
        return
    tugas = await db.warehouse_transfers.find_one({"id": niat["tugas"]}, {"_id": 0, "code": 1, "status": 1, "items": 1}) or {}
    dulu = returner.get("tahanan_rolls") or [
        {"baris": i, "roll_id": r["roll_id"]} for i, it in enumerate(tugas.get("items") or []) for r in it.get("rolls") or []]
    try:
        rolls = await _tahan_kembali(returner, baru, dulu)
        ubah: Dict[str, Any] = {"tahanan_transfer_id": baru if rolls else "", "tahanan_rolls": rolls}
        catatan = "Rollnya tetap ditahan untuk retur ini." if rolls else f"Rollnya sudah dipakai orang lain. {SARAN}"
        await db[COLL].update_many({"return_pair_id": returner["return_pair_id"]}, {
            "$set": {**ubah, "warehouse_transfer_status": tugas.get("status") or "rejected", "updated_at": now_iso()},
            "$push": {"timeline": timeline_entry(
                "warehouse_task", f"Tugas gudang {tugas.get('code') or ''} {'ditolak' if tugas.get('status') == 'rejected' else 'dibatalkan'}",
                "system", catatan)}})
    except Exception:
        await lepas(baru)
        raise


async def _tahan_kembali(returner: Dict[str, Any], baru: str, dulu: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Roll yang dilepas penolakan tugas gudang barusan ditahan lagi, utuh dan yang itu juga. Tidak bertanya ke janji pesanan:
    haknya tidak pernah pindah (`hak_roll.json`). Satu saja sudah dipakai orang → semuanya dilepas, daftar kosong."""
    from services import roll_state
    from services.roll_service import NO_LENGTH_RESERVED
    out = []
    ref = {"type": "transfer", "id": baru}
    for b in dulu:
        r = await db.inventory_rolls.find_one({"id": b["roll_id"], "status": "reserved", "reserved_ref.id": baru}, {"_id": 0}) or \
            await roll_state.transition(
                b["roll_id"], "reserved", from_="available", reason="tugas gudang retur antar-PT gugur, rollnya tetap untuk retur itu",
                action="reserve", ref=ref, return_doc=True, extra_set={"reserved_ref": ref, "earmarked_for": None},
                extra_filter={"owner_entity_id": returner["buyer_entity_id"], **roll_state.TIDAK_DITAHAN,
                              "length_reserved": NO_LENGTH_RESERVED, "active_movement": None})
        if not r:
            await lepas(baru)
            return []
        out.append(_baris(b["baris"], r))
    return out


# ── ganti roll ───────────────────────────────────────────────────────────────────────────────────
def _pilihan_baris(returner: Dict[str, Any], items: List[Dict[str, Any]]) -> Dict[int, List[str]]:
    """Isian layar (`[{product_id, roll_ids}]`) → roll per baris. Baris yang tidak dikirim tetap memakai rollnya sekarang."""
    irs = _irs()
    sisa: Dict[str, List[List[str]]] = {}
    for row in items or []:
        sisa.setdefault(str(row.get("product_id") or ""), []).append([str(x) for x in dict.fromkeys(row.get("roll_ids") or []) if x])
    out: Dict[int, List[str]] = {}
    for i, it in enumerate(returner.get("items") or []):
        if float(it.get("quantity") or 0) > EPS and sisa.get(it["product_id"]):
            out[i] = sisa[it["product_id"]].pop(0)
            if not out[i]:
                raise irs.IntercoReturnError(f"Pilih roll pengganti untuk {it.get('sku') or it.get('product_name')}.")
    if not out or any(sisa.values()):
        raise irs.IntercoReturnError("Pilih roll pengganti untuk barang yang ada di retur ini.")
    semua = [x for ids in out.values() for x in ids]
    if len(semua) != len(set(semua)):
        raise irs.IntercoReturnError("Roll yang sama dipilih dua kali.")
    return out


async def _cukup(it: Dict[str, Any], tetap: float, tambahan: List[str]) -> float:
    """Panjang yang masih harus diambil dari `tambahan`; pilihan yang kurang atau berlebih ditolak dengan angkanya."""
    irs, minta, satuan = _irs(), float(it.get("quantity") or 0), it.get("unit") or ""
    sebut = it.get("sku") or it.get("product_name") or it["product_id"]
    kurang = round(minta - tetap, 4)
    if kurang <= EPS and tambahan:
        raise irs.IntercoReturnError(f"{sebut}: roll yang dipertahankan sudah cukup {minta:g} {satuan}. Kurangi pilihannya, atau lepas roll yang "
                                     "ingin diganti.")
    baru = [r async for r in db.inventory_rolls.find({"id": {"$in": tambahan}}, {"_id": 0, "length_remaining": 1})]
    ada = round(tetap + sum(float(r.get("length_remaining") or 0) for r in baru), 2)
    if ada + EPS < minta:
        raise irs.IntercoReturnError(f"{sebut}: roll yang dipilih {ada:g} {satuan}, sedangkan yang diretur {minta:g} {satuan}. Tambah rollnya.")
    return max(kurang, 0.0)


async def pilihan_roll(ret_id: str) -> List[Dict[str, Any]]:
    """Isi dialog Ganti roll: per barang, roll yang sekarang ditahan retur ini (`dipakai`) dan yang masih tersedia di gudang PT yang
    mengembalikan. Yang sudah dijanjikan ke pesanan membawa nomor pesanannya."""
    from services import hak_roll
    irs = _irs()
    doc = await db[COLL].find_one({"id": ret_id}, {"_id": 0})
    if not doc:
        raise irs.IntercoReturnError("Dokumen retur tidak ditemukan.")
    returner, _ = await irs._pair_docs(doc["return_pair_id"])
    ditahan = await yang_ditahan(id_tahanan(returner)) if returner["status"] == "approved" else []
    di_baris = {b["roll_id"]: b["baris"] for b in returner.get("tahanan_rolls") or []}
    out = []
    for i, it in enumerate(returner.get("items") or []):
        if float(it.get("quantity") or 0) <= EPS:
            continue
        ids = [r["roll_id"] for r in await irs._candidate_rolls(returner["buyer_entity_id"], it["product_id"])]
        bebas = await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}).to_list(None)
        await hak_roll.tandai(bebas)
        bebas.sort(key=lambda r: ids.index(r["id"]))
        punya = [r for r in ditahan if r["product_id"] == it["product_id"] and di_baris.get(r["id"], i) == i]
        out.append({**{k: it.get(k) for k in ("product_id", "sku", "product_name", "unit", "quantity")}, "rolls": [
            {"roll_id": r["id"], "roll_no": r.get("roll_no") or "", "lot": r.get("lot") or "", "grade": r.get("grade") or "", "unit": r.get("unit") or "",
             "qty": round(float(r.get("length_remaining") or 0), 2), "dijanjikan_ke": r.get("dijanjikan_ke") or [],
             "dipakai": r in punya or (not ditahan and r["id"] in (it.get("roll_ids") or []))} for r in punya + bebas]})
    return out


async def ganti_roll(ret_id: str, items: List[Dict[str, Any]], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Ganti roll retur yang barangnya belum berangkat. Jumlah dan nilainya tetap, jadi tidak ada jurnal yang berubah. Draf: hanya
    pilihannya yang berganti. Sudah disetujui: roll baru ditahan DULU, baru yang lama dilepas; tugas gudang yang masih menunggu
    ditutup dan dibuat lagi dengan roll barunya."""
    irs = _irs()
    doc = await db[COLL].find_one({"id": ret_id}, {"_id": 0})
    if not doc:
        raise irs.IntercoReturnError("Dokumen retur tidak ditemukan.")
    if doc["status"] not in ("draft", "approved"):
        raise irs.IntercoReturnError(f"Roll hanya bisa diganti selama barangnya belum berangkat (retur ini sudah "
                                     f"“{irs.STATUS_LABEL.get(doc['status'], doc['status'])}”).")
    rp, nama = doc["return_pair_id"], actor.get("name", "")
    returner, _ = await irs._pair_docs(rp)
    if doc["status"] == "draft":
        async with irs._kunci_draf(rp, "interco_return_decide_rolls", nama):
            returner, _ = await irs._pair_docs(rp)
            pilihan = _pilihan_baris(returner, items)
            await _simpan_ganti(returner, await _periksa_draf(returner, pilihan), "", nama, "")
        return {**await irs.get_pair(rp), "tugas_ditutup": ""}
    lama = id_tahanan(returner)
    niat = {"baru": new_id("trn"), "lama": lama}
    async with _pegang(returner, AKSI_GANTI, nama, syarat={"status": "approved"}, niat=niat) as lk:
        if id_tahanan(lk) != lama:
            raise ics.IntercoConflict("Retur ini baru saja diubah orang lain. Muat ulang lalu coba lagi.")
        pilihan = _pilihan_baris(lk, items)
        ditahan = {r["id"]: r for r in await yang_ditahan(lama)}
        for i, it in enumerate(lk["items"]):   # baris yang tidak diganti memakai yang sudah ditahan
            if i not in pilihan and float(it.get("quantity") or 0) > EPS:
                pilihan[i] = [b["roll_id"] for b in lk.get("tahanan_rolls") or [] if b["baris"] == i and b["roll_id"] in ditahan] \
                    or list(it.get("roll_ids") or [])
        tetap = {i: [x for x in ids if x in ditahan] for i, ids in pilihan.items()}
        tambah = {i: [x for x in ids if x not in ditahan] for i, ids in pilihan.items()}
        kurang = {i: await _cukup(lk["items"][i], sum(float(ditahan[x]["length_remaining"]) for x in tetap[i]), tambah[i]) for i in pilihan}
        rolls = await tahan(lk, niat["baru"], tambah, kurang)
        kode = await _berlakukan_ganti(lk, niat, rolls + [_baris(i, ditahan[x]) for i, ids in tetap.items() for x in ids], nama)
    return {**await irs.get_pair(rp), "tugas_ditutup": kode}


async def _berlakukan_ganti(lk: Dict[str, Any], niat: Dict[str, Any], rolls: List[Dict[str, Any]], nama: str) -> str:
    """Roll barunya sudah ditahan → tugas gudang ditutup, dokumennya disimpan, tahanan lama dilepas. Pilihannya ditulis di kunci
    dulu, jadi yang prosesnya mati di tengah diteruskan (`lanjutkan`). Ditolak (barangnya keburu berangkat) → tidak jadi."""
    from services import atomic_claim as _saga
    try:
        await _saga.rencanakan(COLL, lk, {"rolls": rolls})
        kode = await tutup_tugas(lk, f"Roll retur {lk.get('number', '')} diganti")
        await _simpan_ganti(lk, rolls, niat["baru"], nama, kode)
    except Exception:
        await lepas(niat["baru"])
        raise
    lk["berubah"] = True
    await _tuntaskan_ganti(lk["return_pair_id"], niat)
    lk["tuntas"] = True
    return kode


async def _periksa_draf(returner: Dict[str, Any], pilihan: Dict[int, List[str]]) -> List[Dict[str, Any]]:
    """Draf belum menahan apa pun: rollnya cukup masih tersedia di gudang PT yang mengembalikan (daftar yang sama dengan layarnya)."""
    irs, out = _irs(), []
    for i, ids in pilihan.items():
        it = returner["items"][i]
        ada = {r["roll_id"]: r for r in await irs._candidate_rolls(returner["buyer_entity_id"], it["product_id"])}
        if any(x not in ada for x in ids):
            raise ics.IntercoConflict(await _sebab(it, ids, returner["buyer_entity_id"], "Roll yang dipilih tidak tersedia"))
        await _cukup(it, 0.0, ids)
        out += [{"baris": i, "roll_id": x, "roll_no": ada[x].get("roll_no") or "", "length": ada[x]["qty"]} for x in ids]
    return out


async def _simpan_ganti(lk: Dict[str, Any], rolls: List[Dict[str, Any]], baru: str, nama: str, kode: str) -> None:
    """Satu tulisan yang membuat gantinya berlaku; yang sesudahnya (`_tuntaskan_ganti`) hanya merapikan tahanannya."""
    from services.return_rolls_service import normalize_roll_details
    items = [dict(it) for it in lk["items"]]
    for i in {r["baris"] for r in rolls}:
        mine = [r for r in rolls if r["baris"] == i]
        items[i].update(_roll_baris(mine))
        normalize_roll_details(items[i])
    ubah: Dict[str, Any] = {"items": items, "updated_at": now_iso(), "updated_by": nama}
    if lk["status"] == "approved":
        ubah.update(tahanan_transfer_id=baru, tahanan_rolls=sorted(rolls, key=lambda r: r["baris"]))
    dulu = ", ".join(dict.fromkeys(str(n) for it in lk["items"] for n in (it.get("roll_nos") or {}).values())) or "dipilihkan aplikasi"
    kini = ", ".join(dict.fromkeys(r["roll_no"] for r in rolls))
    await db[COLL].update_many({"return_pair_id": lk["return_pair_id"], "status": lk["status"]}, {"$set": ubah, "$push": {"timeline": timeline_entry(
        "ganti_roll", "Roll retur diganti", nama, f"{dulu} → {kini}" + (f". Tugas gudang {kode} ditutup, buat lagi." if kode else ""))}})


async def _pindah_tahanan(roll_ids: List[str], lama: str, baru: str) -> None:
    """Roll yang tetap dipakai berganti nama tahanan tanpa pernah bebas di antaranya."""
    from services import roll_state
    if roll_ids and lama and lama != baru:
        await roll_state.transition(roll_ids, "reserved", from_="reserved", reason="roll retur antar-PT tetap ditahan", action="reserve",
                                    ref={"type": "transfer", "id": baru}, extra_filter={"reserved_ref.id": lama, "reserved_ref.type": "transfer"},
                                    extra_set={"reserved_ref": {"type": "transfer", "id": baru}}, rebuild=False)


async def _tuntaskan_ganti(rp: str, niat: Dict[str, Any]) -> None:
    """Sudah berlaku → roll yang dipertahankan pindah ke tahanan baru dan sisanya dilepas. Belum → yang baru ditahan dilepas,
    tahanan lama tetap. Aman diulang."""
    returner, _ = await _irs()._pair_docs(rp)
    if returner.get("tahanan_transfer_id") != niat["baru"]:
        await lepas(niat["baru"])
        await _samakan_status_tugas(returner)
        return
    if niat.get("lama"):
        await _pindah_tahanan([b["roll_id"] for b in returner["tahanan_rolls"]], niat["lama"], niat["baru"])
        await lepas(niat["lama"])


# ── batal sesudah disetujui ─────────────────────────────────────────────────────────────────────
async def _sisi_balik(rp: str, reason: str) -> List[Any]:
    returner, receiver = await _irs()._pair_docs(rp)
    return await ics.sisi_pembalik("interco_return", rp, COLL, (("seller", receiver), ("buyer", returner)), reason)


async def _periksa_dana(returner: Dict[str, Any]) -> None:
    """Dana retur yang sudah dikembalikan penjual tidak boleh kehilangan returnya."""
    seller, _ = await ics._pair_docs(returner["origin_pair_id"])
    sisa = round(float(seller.get("returned_amount") or 0) - float(returner.get("grand_total") or 0), 2)
    dibayar = float(seller.get("refund_paid") or 0)
    if dibayar > ics.refund_due_of({**seller, "returned_amount": max(sisa, 0.0)}) + EPS:
        raise ics.IntercoConflict(
            f"Dana retur ini sudah dikembalikan {rupiah(dibayar)} oleh {seller.get('seller_entity_name') or 'PT penjual'}, jadi returnya tidak bisa "
            "dibatalkan. Bila barangnya tidak jadi kembali, terbitkan transaksi antar-PT baru.")


async def batal_disetujui(doc: Dict[str, Any], actor: str, reason: str) -> Dict[str, Any]:
    from services import twin_journal as _twin
    irs, rp = _irs(), doc["return_pair_id"]
    returner, _ = await irs._pair_docs(rp)
    async with _pegang(returner, AKSI_BATAL, actor, syarat={"status": "approved"}, niat={"alasan": reason}) as lk:
        gl_res = await _batalkan(rp, actor, reason, lk)
        lk["tuntas"] = True
    out = await irs.get_pair(rp)
    out["gl"] = gl_res
    out["warning"] = await _twin.warning_for(gl_res, await _sisi_balik(rp, reason)) if gl_res else ""
    return out


async def _batalkan(rp: str, actor: str, reason: str, lk: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    from services import twin_journal as _twin
    await _periksa_dana(lk)
    # PERIKSA bulan & akun pembalik di KEDUA PT sebelum satu tulisan pun.
    await _twin.preflight_twin(source_type="interco_return", base_id=rp, date=now_iso(), sides=await _sisi_balik(rp, reason))
    kode = await tutup_tugas(lk, f"Retur antar-PT dibatalkan: {reason}")
    ts = now_iso()
    await db[COLL].update_many({"return_pair_id": rp, "status": "approved"}, {
        "$set": {"status": "cancelled", "cancel_reason": reason, "cancelled_by": actor, "cancelled_at": ts, "updated_at": ts, "updated_by": actor,
                 "gl_status_batal": "pending"},   # niat jurnal pembalik; terhenti di tengah → Posting Gagal (`interco_return_cancel`)
        "$push": {"timeline": timeline_entry("cancelled", "Retur dibatalkan, jurnalnya dibalik di dua buku", actor,
                                             reason + (f". Tugas gudang {kode} ditutup." if kode else ""))}})
    lk["berubah"] = True
    return await _tuntaskan_batal(rp, actor, lk)


async def _tuntaskan_batal(rp: str, actor: str, lk: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, str]]:
    """Langkah sesudah status `cancelled` tertulis, aman diulang: tahanan roll dilepas, jurnal dibalik per sisi, transaksi asal
    dihitung ulang."""
    from services import twin_journal as _twin
    from services.gl_service import _already_posted
    irs = _irs()
    returner, receiver = await irs._pair_docs(rp)
    pindahan = {returner.get("tahanan_transfer_id")} | {t["id"] async for t in db.warehouse_transfers.find(
        {"interco_return_pair_id": rp, "status": "cancelled"}, {"_id": 0, "id": 1})}
    for t in sorted(pindahan - {None, ""}):
        await lepas(t)
    for d, kunci in ((receiver, "seller"), (returner, "buyer")):   # sisi yang jurnalnya belum pernah terbit tidak ditunggu lagi
        ada = await _already_posted("interco_return", f"{rp}:{kunci}")
        await db[COLL].update_one({"id": d["id"], "gl_status": {"$in": ["pending", "failed"]}}, {"$set": {
            "gl_status": "posted" if ada else "not_required", "gl_error": ""}})
    await db[COLL].update_many({"return_pair_id": rp}, {"$set": {"tahanan_transfer_id": "", "updated_at": now_iso()}})
    await irs._refresh_origin(returner)
    sides = await _sisi_balik(rp, returner.get("cancel_reason") or "retur dibatalkan")
    await db[COLL].update_many({"return_pair_id": rp, "id": {"$nin": [s.status_doc[1] for s in sides]}}, {"$set": {"gl_status_batal": "not_required"}})
    res = await _twin.post_twin(source_type="interco_return", base_id=rp, date=returner.get("cancelled_at") or now_iso(), sides=sides,
                                created_by=actor or "system")
    if lk is not None:
        lk["tuntas"] = True
    return res


async def ulang_batal(return_pair_id: str, actor: str = "") -> Dict[str, Dict[str, str]]:
    """Posting Gagal (`interco_return_cancel`) — jurnal pembalik yang gagal, atau pembatalan yang mati di tengah."""
    returner, _ = await _irs()._pair_docs(return_pair_id)
    from services import atomic_claim as _saga
    lama = returner.get(_saga.LOCK) or {}
    lanjut = lama.get("action") == AKSI_BATAL and _saga.terhenti(lama)
    async with _pegang(returner, AKSI_BATAL, actor, syarat={"status": "cancelled"}, niat={"alasan": returner.get("cancel_reason") or ""},
                       lanjut=lanjut) as lk:
        return await _tuntaskan_batal(return_pair_id, actor, lk)
