"""G4-B — jurnal ongkir retur yang tahan mati (`services/niat.py`).

Mengubah ongkir = membalik jurnal lama, menulis jurnal baru, lalu mencatatnya di returnya: tiga tulisan yang bisa terputus di tengah.
Karena itu rencananya diperiksa dan ditulis lebih dulu, dan langkahnya disusun dari KEADAAN jurnal sekarang (`rencana`), bukan dari
ingatan proses yang mati: diulang berapa kali pun hasilnya satu jurnal berlaku per jenis biaya. Semuanya di bawah kunci retur
(`return_logistics_service.pegang`), jadi niat yang belum tuntas di dalam kunci pasti milik proses yang sudah mati.

* Simpan lagi sesudah terputus → niat baru menggantikan yang lama (`_digantikan`): yang terakhir disimpan yang berlaku.
* Menolak retur (`penolakan`) → niatnya ditulis sebelum statusnya; penolakan yang tidak jadi tidak menyentuh ongkir.
* Ongkir truk yang sudah jalan tetap tercatat saat returnya ditolak, ditandai `tinjau` untuk Keuangan.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, Dict, Iterable, List, Optional

from core_utils import now_iso
from db import db
from services import gl_service, kas_ongkir_retur, niat
from services import return_logistics_service as rl
from services.book_date import tanggal_buku   # PK-37

logger = logging.getLogger(__name__)
JENIS = "ongkir_retur"
TINJAU = "Truknya sudah jalan saat retur ini ditolak, jadi ongkirnya tetap tercatat. Batalkan bila memang tidak dibayar."
DIPINDAH = ("in_transit", "received", "arrived", "dispatched", "handover", "picked_up", "returned")


async def berlaku(ret_id: str, t: str) -> List[Dict[str, Any]]:
    """Jurnal yang belum tuntas dibalik untuk satu jenis biaya, termasuk yang pembaliknya terputus di tengah. Seharusnya paling banyak
    satu; retur yang telanjur berjurnal ganda sebelum ada kunci membawa lebih, dan kelebihannya dibalik."""
    return await db.journal_entries.find(
        {"source_type": rl.SOURCE, "ref.return_id": ret_id, "ref.cost_type": t, "status": {"$ne": "void"}, "reversed": {"$ne": True},
         "$or": [{"reversed_by_entry_id": {"$exists": False}}, {"reversed_by_entry_id": "pending"}]}, {"_id": 0}).sort("created_at", 1).to_list(50)


async def rencana(ret: Dict[str, Any], rows: List[Dict[str, Any]], tetap: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """Yang harus dikerjakan per jenis biaya supaya jurnalnya sama dengan `rows`: jurnal yang dibalik, yang dipakai terus, dan yang
    baru. Jenis di `tetap` tidak disentuh."""
    from services import gl_mapping_service as glm
    per_jenis, out = {r["type"]: r for r in rows}, []
    for t in rl.TYPES:
        if t in tetap:
            continue
        r = per_jenis.get(t)
        kini, mau, sama = await berlaku(ret["id"], t), await rl._desired_lines(ret, r) if r else None, None
        if mau:
            baris = await glm.remap_lines(mau, r["charged_entity_id"], rl.SOURCE)
            for j in kini:
                if rl._sig(j["entity_id"], j["lines"]) == rl._sig(r["charged_entity_id"], baris) and not await gl_service.reversal_of(j):
                    sama = j
                    break
        out.append({"jenis": t, "r": r, "balik": [j for j in kini if j is not sama], "sama": sama, "baru": mau if mau and not sama else None})
    return out


async def periksa(langkah: List[Dict[str, Any]], ret: Dict[str, Any]) -> None:
    """Semua yang bisa ditolak (bulan terkunci, akun tidak aktif, pihak belum dikenal) ditolak di sini, sebelum ada yang ditulis."""
    hari = tanggal_buku()
    await kas_ongkir_retur.periksa_batal(rl.SOURCE, [j["id"] for x in langkah for j in x["balik"]])   # PP-15
    for x in langkah:
        for je in x["balik"]:
            if await gl_service.reversal_of(je):
                continue
            await gl_service.enforce_closed_period_guard(je["entity_id"], hari, source_type="reversal", can_backdate=False)
            await gl_service.preflight_entry(entity_id=je["entity_id"], date=hari, source_type="reversal", lines=[
                {"account_code": ln["account_code"], "debit": ln.get("credit") or 0, "credit": ln.get("debit") or 0} for ln in je["lines"]])
        if x["baru"]:
            pt = x["r"]["charged_entity_id"]
            await gl_service.preflight_entry(lines=x["baru"], entity_id=pt, date=hari, source_type=rl.SOURCE)
            from services import gl_mapping_service as glm
            await gl_service._cap_pihak(await glm.remap_lines(x["baru"], pt, rl.SOURCE), source_type=rl.SOURCE, source_id=f"{ret['id']}:{x['jenis']}",
                                        ref=rl.acuan(ret, x["jenis"]), entity_id=pt)


async def _lepas_klaim(je: Dict[str, Any], sejak: str) -> None:
    """Tanda "sedang dibalik" yang ditinggal proses mati (sejak `sejak`, atau sudah lama) dicabut. Milik proses lain yang masih jalan,
    mis. pembalikan manual di layar Jurnal → ditolak."""
    if je.get("reversed_by_entry_id") != "pending":
        return
    saat = je.get("reversed_claim_at") or je.get("updated_at") or ""
    if saat >= niat.batas_basi() and not (sejak and saat >= sejak):
        raise ValueError(f"Jurnal ongkir {je.get('number', '')} sedang dibalik orang lain. Coba lagi beberapa menit lagi.")
    await db.journal_entries.update_one({"id": je["id"], "reversed_by_entry_id": "pending", "reversed_claim_at": je.get("reversed_claim_at")},
                                        {"$unset": {"reversed_by_entry_id": "", "reversed_claim_at": ""}})


async def _balik(je: Dict[str, Any], alasan: str, actor: Dict[str, Any], sejak: str) -> None:
    """Balik tepat sekali; pembalik yang sudah terbit tetapi belum ditandai cukup ditandai."""
    ada = await gl_service.reversal_of(je)
    if ada:
        await gl_service._tandai_dibalik(je["id"], ada, alasan, actor.get("name", "system"), {"reversed": {"$ne": True}})
        return
    await _lepas_klaim(je, sejak)
    await rl._reverse(je, alasan, actor)


async def _batalkan_kas_terbalik(ret: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> None:
    """PP-15 — kas dari semua jurnal ongkir retur ini yang sudah dibalik ikut batal. Dibaca dari jurnalnya, jadi proses yang mati sesudah pembalik
    dan sebelum kasnya batal tetap dituntaskan simpanan berikutnya."""
    ids = [j["id"] async for j in db.journal_entries.find({"source_type": rl.SOURCE, "ref.return_id": ret["id"], "reversed": True}, {"_id": 0, "id": 1})]
    await kas_ongkir_retur.batalkan(rl.SOURCE, ids, alasan, actor.get("name", ""))


async def _kerjakan(ret: Dict[str, Any], rows: List[Dict[str, Any]], alasan: str, actor: Dict[str, Any], sejak: str, tetap: Iterable[str] = ()) -> None:
    for x in await rencana(ret, rows, tetap):
        for je in x["balik"]:
            await _balik(je, alasan, actor, sejak)
        if not x["r"]:
            continue
        if x["sama"]:
            await _lepas_klaim(x["sama"], sejak)
        je = await rl.sisip_jurnal(ret, x, actor) if x["baru"] else x["sama"] or {}
        if je and x["r"].get("pay_kas"):   # PP-15 — uangnya keluar lewat pintu kas, satu kas per jurnal
            await kas_ongkir_retur.catat(rl.SOURCE, je, x["r"]["pay_kas"], f"{x['r']['label']} · retur {ret.get('number', '')}", actor.get("name", ""))
        x["r"].update(journal_entry_id=je.get("id", ""), journal_entry_number=je.get("number", ""))
    await _batalkan_kas_terbalik(ret, alasan, actor)


# ── niatnya ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def terhenti(ret_id: str) -> List[Dict[str, Any]]:
    """Perubahan ongkir retur ini yang belum tuntas. Dibaca di bawah `pegang`, jadi yang menjalankannya pasti sudah mati."""
    return await db[niat.COLL].find({"jenis": JENIS, "doc_id": ret_id, "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 0}).sort("created_at", 1).to_list(20)


async def _mulai(ret: Dict[str, Any], actor: Dict[str, Any], lama: List[Dict[str, Any]], nominal: float, **isi: Any) -> Dict[str, Any]:
    sejak = min((x["isi"].get("sejak") or x["created_at"] for x in lama), default="")
    n = await niat.mulai(JENIS, ret["id"], entity_id=ret.get("entity_id", ""), number=ret.get("number", ""), amount=nominal, actor=actor,
                         isi={**isi, "return_id": ret["id"], "order_id": ret.get("order_id") or "", "sejak": sejak})
    for x in lama:
        await niat.tutup(x, batal=True)
    return n


async def _jalankan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    isi = n["isi"]
    ret = await db.sales_returns.find_one({"id": n["doc_id"]}, {"_id": 0})
    if not ret or await _digantikan(n) or (isi["aksi"] == "tolak" and ret.get("status") != "rejected"):
        await niat.tutup(n, batal=True)      # diganti simpanan yang lebih baru, atau penolakannya tidak jadi
        return (ret or {}).get("logistics_costs") or {}
    sejak = isi.get("sejak") or (n["created_at"] if n.get("percobaan") else "")
    if isi["aksi"] == "simpan":
        doc = {**isi["doc"], "costs": [dict(r) for r in isi["doc"]["costs"]]}
        await _kerjakan(ret, doc["costs"], f"Biaya logistik retur {ret.get('number', '')} diubah", actor, sejak)
    else:
        await _kerjakan(ret, [], isi["alasan"], actor, sejak, isi["tetap"])
        doc = {k: v for k, v in (ret.get("logistics_costs") or {}).items() if k != "tinjau"}
        doc.update({"tinjau": TINJAU} if isi["tetap"] else {"dibatalkan": {"pada": now_iso(), "oleh": actor.get("name", ""), "alasan": isi["alasan"]}})
    await db.sales_returns.update_one({"id": ret["id"]}, {"$set": {"logistics_costs": doc}})
    if await niat.tutup(n) and doc.get("tinjau"):
        from services import kabar_retur
        await kabar_retur.tinjau_ongkir({**ret, "logistics_costs": doc}, actor)
    return doc


async def _digantikan(n: Dict[str, Any]) -> bool:
    return bool(await db[niat.COLL].find_one({"jenis": JENIS, "doc_id": n["doc_id"], "id": {"$ne": n["id"]}, "created_at": {"$gt": n["created_at"]},
                                              "gl_status": {"$ne": "not_required"}}, {"_id": 1}))


async def _tuntaskan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    try:
        return await _jalankan(n, actor)
    except Exception as exc:
        await niat.gagal(n, exc)
        raise


async def lanjutkan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut (`niat.PELANJUT_NIAT`): penyapu atau tombol Lanjutkan."""
    async with rl.pegang({"id": n["doc_id"], "order_id": n["isi"].get("order_id")}, "meneruskan ongkir retur"):
        await niat.catat(n)      # 409 bila selama menunggu kuncinya sudah diteruskan orang lain
        return await _jalankan(n, n.get("actor") or actor)


async def simpan(ret: Dict[str, Any], doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Ongkir retur ini menjadi `doc` (sudah tervalidasi), jurnalnya ikut. Di bawah `pegang`."""
    await periksa(await rencana(ret, doc["costs"]), ret)
    n = await _mulai(ret, actor, await terhenti(ret["id"]), round(doc["customer_total"] + doc["company_total"], 2), aksi="simpan", doc=doc)
    return await _tuntaskan(n, actor)


async def batalkan(ret: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Ongkir yang ditinjau sesudah returnya ditolak dan ternyata tidak dibayar. Di bawah `pegang`."""
    await periksa(await rencana(ret, []), ret)
    n = await _mulai(ret, actor, await terhenti(ret["id"]), 0.0, aksi="tolak", tetap=[], alasan=alasan)
    return await _tuntaskan(n, actor)


# ── retur ditolak ───────────────────────────────────────────────────────────────────────────────────────────────────
async def _sudah_jalan(ret: Dict[str, Any]) -> List[str]:
    """Jenis ongkir yang truknya sudah jalan, jadi biayanya nyata walau returnya ditolak."""
    out = []
    barang = bool(ret.get("shipped_to_store_at") or ret.get("goods_arrived_at") or any(e.get("stage") in DIPINDAH for e in ret.get("journey_events") or [])
                  or any((x or {}).get("stage") in (*DIPINDAH, "with_holder") for x in (ret.get("roll_locations") or {}).values()))
    if barang or await db.perjalanan_kirim.find_one({"jemput.return_id": ret["id"], "status": {"$in": ["berangkat", "selesai"]}}, {"_id": 1}):
        out += ["customer_return", "qc_trip"]
    if ret.get("replacement_order_id") and await db.shipments.find_one({"order_id": ret["replacement_order_id"], "status": {"$nin": ["cancelled", "void", "draft"]}}, {"_id": 1}):
        out.append("replacement_shipping")
    return out


@asynccontextmanager
async def penolakan(ret: Dict[str, Any], alasan: str, actor: Dict[str, Any]):
    """Bungkus perubahan status retur menjadi ditolak: ongkirnya ikut dibatalkan, kecuali truknya sudah jalan. Yang tidak bisa dibalik
    (bulan terkunci) ditolak di depan, sebelum statusnya berubah. Barang yang terjadwal atau di truk ikut diurus (`jemput_niat`)."""
    from services import jemput_niat
    async with rl.pegang(ret, "menolak retur"):
        for x in await terhenti(ret["id"]):      # yang terputus dituntaskan dulu, baru dibatalkan
            await niat.lanjutkan(x["id"], actor, paksa=True)
        ret = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0}) or ret
        ada = [t for t in rl.TYPES if await berlaku(ret["id"], t)]
        n: Optional[Dict[str, Any]] = None
        if ada:
            tetap = [t for t in await _sudah_jalan(ret) if t in ada]
            await periksa(await rencana(ret, [], tetap), ret)
            n = await _mulai(ret, actor, [], 0.0, aksi="tolak", tetap=tetap, alasan=alasan)
        truk = await jemput_niat.siapkan_tolak(ret, actor)
        try:
            yield
        except Exception as exc:
            # G6-C — galatnya bisa datang SESUDAH penolakannya tersimpan (membereskan rollnya gagal): ongkir dan truknya tetap diurus
            jadi = ret.get("status") != "rejected" and await db.sales_returns.find_one({"id": ret["id"], "status": "rejected"}, {"_id": 1})
            for x in (n, truk):
                if x:
                    await (niat.gagal(x, exc) if jadi else niat.tutup(x, batal=True))
            raise
        for x, kerja in ((n, _tuntaskan), (truk, jemput_niat.jalankan)):
            try:
                if x:
                    await kerja(x, actor)
            except Exception as exc:  # noqa: BLE001 — returnya sudah ditolak; sisanya menunggu di daftar proses terhenti
                logger.warning("[ongkir_retur] %s retur %s belum dituntaskan: %s", x["label"], ret.get("number"), exc)
