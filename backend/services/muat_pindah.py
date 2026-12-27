"""PP-03 (PG-918) — pindah gudang: hanya roll yang tercatat dimuat yang berangkat; yang tertinggal disebut dan tetap di rak asal.

    ubah(...)     roll yang naik truk pindah gudang, dipindai HP atau dipilih di komputer. Tersimpan di `warehouse_transfers.muat`,
                  jadi dua petugas dan dua alat mengisi daftar yang sama.
    rancang(...)  saat diberangkatkan: roll yang dilihat penekan tombol → isi surat jalannya dan roll yang tertinggal, `{}` bila semuanya naik
    tinggalkan    roll yang tertinggal lepas dari dokumennya: tersedia lagi di gudang asal, atau tetap milik pesanannya

Belum ada yang mencatat muatannya: semua roll dokumen itu yang ditawarkan, sama dengan yang tampil di layar. Gudang yang mewajibkan cek
muat (`loading_check_policy`) mewajibkannya juga di sini (PG-987).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services import rencana_kirim as rk
from services.kunci_pesanan import kunci_pesanan

COLL = "warehouse_transfers"
BELUM_JALAN = ("approved", "picking", "staging")


def _isi(t: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """{id roll: rujukannya di dokumen}."""
    return {x["roll_id"]: x for it in t.get("items") or [] for x in it.get("rolls") or [] if x.get("roll_id")}


def dimuat(t: Dict[str, Any]) -> Optional[List[str]]:
    """Id roll yang tercatat naik truk; None = belum ada yang mencatat."""
    m = t.get("muat")
    if m is None:
        return None
    ada = _isi(t)
    return [x["roll_id"] for x in m.get("rolls") or [] if x["roll_id"] in ada]


def ringkas(t: Dict[str, Any]) -> Dict[str, Any]:
    ids = dimuat(t)
    return {"tercatat": ids is not None, "roll_ids": ids if ids is not None else list(_isi(t))}


async def ubah(transfer_id: str, actor: Dict[str, Any], *, tambah: Iterable[str] = (), lepas: Iterable[str] = (), kosongkan: bool = False, cara: str = "pilih") -> Dict[str, Any]:
    async with kunci_pesanan(f"pindah:{transfer_id}", "memuat truk", tunggu=30.0, sebutan="Pindah gudang ini"):
        t = await db[COLL].find_one({"id": transfer_id}, {"_id": 0}) or {}
        if t.get("transfer_kind") == "inter_entity" or t.get("status") not in BELUM_JALAN:
            raise rk.galat("SUDAH_BERANGKAT", f"Isi {t.get('code', 'pindah gudang ini')} tidak bisa diubah lagi: belum disetujui, sudah berangkat, atau batal.", 409)
        ada = _isi(t)
        no = {str(x.get("roll_no") or "").upper(): i for i, x in ada.items()}
        kini = [x for x in (t.get("muat") or {}).get("rolls") or [] if x["roll_id"] in ada and not kosongkan]
        if t.get("muat") is None and not kosongkan and lepas and not tambah:      # mengeluarkan satu roll dari "semuanya naik"
            kini = [{"roll_id": i, "oleh": actor.get("name", ""), "pada": now_iso(), "cara": "semua"} for i in ada]
        punya = {x["roll_id"] for x in kini}
        epc = {}
        asing = [str(k).strip() for k in tambah if str(k).strip() not in ada and str(k).strip().upper() not in no]
        if asing:
            from services.epc import try_canonical
            epc = {(try_canonical(k) or k): k for k in asing}
            async for g in db.rfid_tags.find({"epc": {"$in": list(epc)}, "status": "active"}, {"_id": 0, "epc": 1, "roll_id": 1}):
                if g.get("roll_id") in ada:
                    no[epc[g["epc"]].upper()] = g["roll_id"]
        ditambah, ditolak = [], []
        for k in (str(x).strip() for x in tambah):
            rid = k if k in ada else no.get(k.upper())
            if not rid or rid in punya:
                ditolak.append({"kode": k, "ganda": bool(rid), "sebab": f"{(ada.get(rid) or {}).get('roll_no') or k} " + ("sudah dimuat." if rid else f"bukan bagian {t.get('code', 'pindah gudang ini')}. Turunkan dari truk.")})
                continue
            punya.add(rid)
            ditambah.append(rid)
            kini.append({"roll_id": rid, "oleh": actor.get("name", ""), "pada": now_iso(), "cara": cara})
        buang = {k if k in ada else no.get(k.upper()) for k in (str(x).strip() for x in lepas)} & punya
        kini = [x for x in kini if x["roll_id"] not in buang]
        res = await db[COLL].update_one({"id": transfer_id, "status": {"$in": list(BELUM_JALAN)}, "saga_lock": {"$exists": False}},
                                        {"$set": {"muat": {"rolls": kini, "updated_at": now_iso()}, "updated_at": now_iso()}})
        if not res.matched_count:
            raise rk.galat("SUDAH_BERANGKAT", "Pindah gudang ini baru saja diberangkatkan. Muat ulang layarnya.", 409)
    hasil = {"ditambah": [ada[i].get("roll_no") or i for i in ditambah], "dilepas": [ada[i].get("roll_no") or i for i in buang], "ditolak": ditolak,
             "roll_ids": [x["roll_id"] for x in kini], "total": len(ada)}
    if hasil["ditambah"] or hasil["dilepas"]:
        from dependencies import audit
        await audit(actor.get("name", ""), "transfer_loaded", "transfer", transfer_id, {
            "code": t.get("code"), "ditambah": hasil["ditambah"][:50], "dilepas": hasil["dilepas"][:50], "dimuat": len(kini), "dari": len(ada)})
    return hasil


async def rancang(t: Dict[str, Any], roll_ids: Optional[Iterable[str]], setuju_kurang: bool) -> Dict[str, Any]:
    """→ `{items: barang yang berangkat, tertinggal: [roll]}`, atau `{}` bila tidak ada yang tertinggal. Dipanggil sebelum kuncinya; belum
    menulis apa pun."""
    from services.loading_check_service import wajib_cek
    ada, catat = _isi(t), dimuat(t)
    if await wajib_cek(t.get("source_warehouse_id")) and catat is None:
        raise rk.galat("WAJIB_CEK_MUAT", "Gudang ini mewajibkan cek muat sebelum barang keluar. Pindai dulu roll yang naik ke truk.", 409)
    pilih = list(dict.fromkeys(str(x) for x in roll_ids)) if roll_ids is not None else catat if catat is not None else list(ada)
    if catat is not None and set(pilih) != set(catat):
        raise rk.galat("DAFTAR_BERUBAH", "Daftar roll yang dimuat baru saja berubah. Periksa lagi sebelum berangkat.", 409)
    if [i for i in pilih if i not in ada]:
        raise rk.galat("DAFTAR_BERUBAH", "Ada roll yang bukan bagian pindah gudang ini. Muat ulang daftarnya.", 409)
    if not pilih and ada:
        raise rk.galat("TIDAK_ADA_MUATAN", "Belum ada roll yang dimuat. Pindai roll yang naik ke truk dulu.", 409)
    naik = set(pilih)
    tinggal = [x for i, x in ada.items() if i not in naik]
    if tinggal and not setuju_kurang:
        sebut = ", ".join(str(x.get("roll_no") or x["roll_id"]) for x in tinggal[:6]) + (f", dan {len(tinggal) - 6} lagi" if len(tinggal) > 6 else "")
        raise rk.galat("KURANG_MUAT", f"{len(tinggal)} roll belum dimuat: {sebut}. Bila tetap berangkat, roll itu tetap di gudang asal.", 409, kurang=tinggal)
    if not tinggal:
        return {}
    barang = []
    for it in t.get("items") or []:
        rolls = it.get("rolls") or []
        ikut = [x for x in rolls if x.get("roll_id") in naik]
        if not rolls:
            barang.append(it)            # dokumen lama tanpa daftar roll
        elif ikut:
            barang.append({**it, "rolls": ikut, "qty": round(sum(float(x.get("length") or 0) for x in ikut), 2), "qty_rolls": len(ikut),
                           "roll_ids": [x["roll_id"] for x in ikut] if it.get("roll_ids") else it.get("roll_ids"),
                           "lots": sorted({x["lot"] for x in ikut if x.get("lot")})} if len(ikut) < len(rolls) else it)
    return {"items": barang, "tertinggal": tinggal}
