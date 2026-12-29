"""GQ-1 — QC yang diminta sales untuk satu pesanan: satu pintu dari permintaan sampai barangnya boleh berangkat.

ATURANNYA (INV-QC-PESANAN-01)
* SPK QC lahir sendiri begitu pesanannya dikerjakan gudang, satu per gudang, dan selalu mengikuti roll yang dipegang pesanan:
  roll pengganti dan barang Pending yang baru terisi ikut masuk, roll yang pergi keluar dari SPK.
* Petugas QC memutus Lolos atau Tidak lolos PER ROLL, lalu mengirim hasilnya sendiri. Tidak lolos wajib beralasan.
* Hasil terakhir satu roll menempel di roll itu. Memeriksa roll lain tidak menghapusnya: hasil jelek tidak bisa diundi ulang.
* Roll yang tidak lolos ditahan (`roll_ditolak_pesanan.tahan_gagal_qc`), keluar dari pesanan, dan gantinya diperiksa juga.
* Permintaan contoh: contohnya dipilih sekali dan disimpan. Satu saja tidak lolos → semua roll pesanan itu diperiksa
  (pengaturan `qc.pesanan_contoh_gagal_semua`).
* Yang berangkat dinilai per roll (`pastikan`), dan sudah ditahan sebelum masuk area muat (`qc.pesanan_sebelum_muat`).

BACA: `keadaan` (tidak menulis apa pun). TULIS: `selaraskan` (SPK dan ringkasannya), `putuskan` (hasil petugas), `ubah` (permintaan
sales). Keempatnya aman diulang. Layar, meja kerja, dan gerbang kirim membaca dari sini; tidak ada yang menghitung sendiri.

KUNCI: `qc_pesanan:<id>` diambil sebelum kunci pesanan, tidak pernah sebaliknya. `kunci_pesanan._lanjutkan` memanggil `susulkan`
sesudah kunci pesanannya lepas, jadi setiap perubahan isi pesanan (alokasi, ganti roll, potong, koreksi) sampai ke SPK-nya.
Proses yang mati di tengah diteruskan job "Barang Pending Siap".
"""
from __future__ import annotations

import logging
import math
import random
from contextvars import ContextVar
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from fastapi import HTTPException

from core_utils import now_iso, safe_doc
from db import db
from services import roll_ditolak_pesanan as rdt
from services.kunci_pesanan import kunci_pesanan

logger = logging.getLogger(__name__)

MODE = ("full", "sampling")
#: Pesanan yang barangnya sedang dikerjakan gudang.
AKTIF = ("confirmed", "partially_picked", "picked", "packing", "packed", "partially_shipped")
BERANGKAT_SEMUA = ("shipped", "dispatched", "delivered", "completed", "closed", "done")
MATI = ("cancelled", "expired", "rejected")
BUKA = ("draft", "assigned", "in_progress")
TUNDA = "qc_request.perlu_selaras"
KUNCI = "qc_pesanan:"
SEBUTAN = "Pemeriksaan QC pesanan ini"
RINGKAS = ("total", "wajib", "lulus", "ditolak", "belum")
#: Sedang mengirim hasil: kunci pesanan yang lepas di dalamnya tidak memulai putaran baru.
_diam: ContextVar[bool] = ContextVar("qc_pesanan_diam", default=False)


def diminta(so: Optional[Dict[str, Any]]) -> bool:
    return ((so or {}).get("qc_request") or {}).get("mode") in MODE


def sebutan_mode(qr: Dict[str, Any]) -> str:
    return "QC seluruh roll" if qr.get("mode") == "full" else f"QC contoh {float(qr.get('sample_pct') or 10):g}%"


# ── membaca ──────────────────────────────────────────────────────────────────────────────────────────────────
async def roll_pesanan(order_id: str) -> List[Dict[str, Any]]:
    """Roll yang dipegang pesanan ini dan belum berangkat, juga yang sudah diambil: roll utuh dan bagian yang belum dipotong."""
    from services.loading_check_service import EXPECTED_STATUSES
    return await db.inventory_rolls.find(
        {"$or": [{"reserved_ref.id": order_id, "status": {"$in": EXPECTED_STATUSES}},
                 {"length_reservations": {"$elemMatch": {"ref.id": order_id, "status": {"$in": ["reserved", "committed"]}}}}]}, {"_id": 0}).sort("roll_no", 1).to_list(None)


async def _hasil(order_id: str) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """({id roll: hasil terakhirnya}, semua tolakan dari yang terbaru, SPK terakhir yang selesai).
    SPK sebelum GQ-1 punya satu keputusan untuk semua barisnya; sejak GQ-1 (`per_roll`) tiap baris punya keputusannya."""
    per: Dict[str, Dict[str, Any]] = {}
    tolakan: List[Dict[str, Any]] = []
    akhir: Dict[str, Any] = {}
    async for d in db.inspections.find({"kind": "sales_order", "ref_doc_id": order_id, "status": "done"}, {
            "_id": 0, "id": 1, "number": 1, "decision": 1, "remark": 1, "per_roll": 1, "efek_pesanan": 1, "finished_at": 1, "decided_by": 1, "lines": 1}).sort("finished_at", 1):
        akhir = d
        for ln in d.get("lines") or []:
            rid, baris = ln.get("roll_id"), str(ln.get("decision") or "")
            if not rid or (d.get("per_roll") and not ln.get("qc_at")):
                continue
            tolak = d.get("decision") == "tolak" or baris == "tolak"
            lulus = not tolak and (bool(d.get("per_roll")) or d.get("decision") in ("terima", "turun_grade") or baris == "terima")
            per[rid] = {"lulus": lulus, "tolak": tolak, "per_roll": bool(d.get("per_roll")), "jalan": d.get("efek_pesanan") == "jalan"}
            if tolak:
                tolakan.insert(0, {"roll_id": rid, "roll_no": ln.get("roll_no") or "", "alasan": alasan_baris(ln, d.get("remark")), "at": d.get("finished_at") or "",
                                   "oleh": ln.get("qc_by") or d.get("decided_by") or "", "spk": d.get("number") or ""})
    return per, tolakan, akhir


def alasan_baris(ln: Dict[str, Any], umum: Any = "") -> str:
    return str(ln.get("qc_remark") or ln.get("remark") or umum or "").strip()


async def _wariskan(rolls: List[Dict[str, Any]], per: Dict[str, Dict[str, Any]]) -> None:
    """Potongan dari roll yang sudah lulus ikut lulus: kainnya kain yang sudah diperiksa. Potongan dari roll yang TIDAK lolos tidak
    mewarisi tolakannya (cacatnya bisa di bagian lain), jadi diperiksa sendiri."""
    cari = {r["id"]: r["parent_roll_id"] for r in rolls if r["id"] not in per and r.get("parent_roll_id")}
    for _ in range(4):
        for rid, induk in list(cari.items()):
            if induk in per:
                if per[induk]["lulus"]:
                    per[rid] = dict(per[induk])
                del cari[rid]
        if not cari:
            return
        naik = {r["id"]: r.get("parent_roll_id") async for r in db.inventory_rolls.find({"id": {"$in": list(set(cari.values()))}}, {"_id": 0, "id": 1, "parent_roll_id": 1})}
        cari = {rid: naik[i] for rid, i in cari.items() if naik.get(i)}


def _tidak_lolos(ln: Dict[str, Any]) -> bool:
    return bool(ln.get("qc_at")) and ln.get("decision") == "tolak"


async def spk_buka(order_id: str) -> List[Dict[str, Any]]:
    return await db.inspections.find({"kind": "sales_order", "ref_doc_id": order_id, "status": {"$in": list(BUKA)}}, {"_id": 0}).sort("created_at", 1).to_list(None)


async def _aturan(kunci: str, entity_id: str) -> bool:
    from services.config_resolver import value_of
    return bool(await value_of(kunci, {"entity_id": entity_id or ""}))


async def keadaan(so: Dict[str, Any], *, pilih: bool = False) -> Dict[str, Any]:
    """Keadaan pemeriksaan satu pesanan sekarang. `per` = {id roll: "lulus" | "ditolak" | "belum" | "" (tidak diminta)}.
    Permintaan contoh yang contohnya belum lengkap: `pilih` melengkapinya (hasilnya di `contoh`, disimpan oleh `selaraskan`);
    tanpa `pilih` kekurangannya dihitung sebagai belum diperiksa."""
    oid, qr = so["id"], so.get("qc_request") or {}
    rolls = await roll_pesanan(oid)
    per, tolakan, akhir = await _hasil(oid)
    await _wariskan(rolls, per)
    buka = await spk_buka(oid)
    ulang = {ln.get("roll_id") for d in buka if d.get("ulang") for ln in d.get("lines") or []}
    # sudah ditandai tidak lolos, hasilnya belum dikirim: menahan barangnya apa pun jenis permintaannya, juga bila bukan roll contoh
    ulang |= {ln.get("roll_id") for d in buka for ln in d.get("lines") or [] if _tidak_lolos(ln)}
    nilai: Dict[str, str] = {}
    for r in rolls:
        h = per.get(r["id"])
        if h and h["tolak"] and rdt.izin_sah(r, oid):
            nilai[r["id"]] = "lulus"                       # tidak lolos, tetapi orang berizin mengizinkannya dikirim
        elif not h or r["id"] in ulang or not (h["lulus"] or h["tolak"]):
            nilai[r["id"]] = "belum"
        elif h["lulus"]:
            nilai[r["id"]] = "lulus"
        else:                                              # tolakannya sudah dibereskan lalu rollnya kembali: diperiksa lagi
            nilai[r["id"]] = "ditolak" if h["jalan"] or rdt.tanda(r, oid) else "belum"
    naik = qr.get("mode") == "sampling" and any(h["tolak"] and h["per_roll"] for h in per.values()) and await _aturan("qc.pesanan_contoh_gagal_semua", so.get("entity_id") or "")
    wajib: Set[str] = {r["id"] for r in rolls}
    contoh, kurang = list(qr.get("contoh") or []), {}
    if qr.get("mode") == "sampling" and not naik:
        contoh, kurang = await _contoh(so, rolls, nilai, {ln.get("roll_id") for d in buka for ln in d.get("lines") or []}, pilih)
        wajib = {r["id"] for r in rolls if r["id"] in contoh or r["id"] in ulang or (r["id"] in per and nilai[r["id"]] != "lulus")}
    kosong = 0 if pilih else sum(kurang.values())
    hitung = {k: sum(1 for i in wajib if nilai[i] == k) for k in ("lulus", "ditolak", "belum")}
    return {"rolls": rolls, "per": {i: n if i in wajib or n != "belum" else "" for i, n in nilai.items()}, "wajib": wajib, "buka": buka, "contoh": contoh, "kurang": kurang,
            "naik": bool(naik), "tolakan": tolakan, "akhir": akhir, "ringkas": {
                "total": len(rolls), "wajib": len(wajib) + kosong, **hitung, "belum": hitung["belum"] + kosong}}


async def _contoh(so: Dict[str, Any], rolls: List[Dict[str, Any]], nilai: Dict[str, str], di_spk: Set[Any], pilih: bool) -> Tuple[List[str], Dict[str, int]]:
    """Contoh per gudang, paling sedikit satu roll. Yang sudah berangkat tetap terhitung, jadi pengiriman sebagian tidak meminta
    contoh baru. Yang dipilih lebih dulu: roll yang sudah lulus, lalu yang sudah ada di SPK, lalu diundi."""
    qr = so.get("qc_request") or {}
    pergi = await db.inventory_rolls.find({"reserved_ref.type": "sales_order", "reserved_ref.id": so["id"], "status": {"$in": list(rdt.BERANGKAT)}},
                                          {"_id": 0, "id": 1, "warehouse_id": 1}).to_list(None)
    ada = set(qr.get("contoh") or [])
    pct = min(max(float(qr.get("sample_pct") or 10), 0.0), 100.0)
    out, kurang = [], {}
    for gd in sorted({r.get("warehouse_id") or "" for r in rolls}):
        ini = [r for r in rolls if (r.get("warehouse_id") or "") == gd]
        lalu = [r["id"] for r in pergi if (r.get("warehouse_id") or "") == gd]
        punya = [r["id"] for r in ini if r["id"] in ada] + [i for i in lalu if i in ada]
        lagi = max(1, math.ceil((len(ini) + len(lalu)) * pct / 100 - 1e-9)) - len(punya)
        sisa = [r["id"] for r in ini if r["id"] not in ada]
        if pilih and lagi > 0:
            random.shuffle(sisa)
            sisa.sort(key=lambda i: 0 if nilai[i] == "lulus" else 1 if i in di_spk else 2)
            punya += sisa[:lagi]
        elif lagi > 0 and sisa:
            kurang[gd] = min(lagi, len(sisa))
        out += punya
    return out + [r["id"] for r in pergi if r["id"] in ada and r["id"] not in out], kurang


async def _pesanan(order_id: str) -> Dict[str, Any]:
    return await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}


# ── gerbang muat dan kirim ────────────────────────────────────────────────────────────────────────────────────────
def _sebut(rolls: List[Dict[str, Any]], kata: str) -> str:
    nos = ", ".join(r.get("roll_no") or r["id"] for r in rolls[:4]) + (f", dan {len(rolls) - 4} lagi" if len(rolls) > 4 else "")
    return f"{len(rolls)} roll {kata} ({nos})"


def _penghalang(so: Dict[str, Any], k: Dict[str, Any], berangkat: Iterable[Dict[str, Any]], warehouse_id: Optional[str]) -> str:
    """Kalimat kenapa barang yang hendak dimuat atau berangkat belum lulus QC yang diminta sales; "" = tidak ada halangan. Seluruh
    roll: tiap roll yang berangkat harus lulus. Contoh: contoh gudang itu harus lulus semua, dan tidak ada roll yang ditolak ikut naik."""
    ikut = {r["id"] for r in berangkat}
    di_gudang = [r for r in k["rolls"] if not warehouse_id or r.get("warehouse_id") == warehouse_id]
    semua = _semua(so, k)
    dinilai = [r for r in di_gudang if r["id"] in ikut or (not semua and r["id"] in k["wajib"])] if ikut else di_gudang
    ditolak = [r for r in dinilai if k["per"][r["id"]] == "ditolak"]
    belum = [r for r in dinilai if k["per"][r["id"]] == "belum"]
    kurang = 0 if semua else sum(n for gd, n in k["kurang"].items() if not warehouse_id or gd == warehouse_id)
    if not ditolak and not belum and not kurang and (dinilai or so["qc_request"].get("status") == "passed"):
        return ""
    kalimat = [x for x in (_sebut(belum, "belum diperiksa") if belum else "", f"{kurang} roll contoh belum diperiksa" if kurang else "",
                           _sebut(ditolak, "tidak lolos dan sedang diganti") if ditolak else "") if x]
    return f"Pesanan {so.get('number', '')} meminta QC sebelum dikirim. " + (f"{', '.join(kalimat)}." if kalimat else "Belum ada roll yang diperiksa.")


def _semua(so: Dict[str, Any], k: Dict[str, Any]) -> bool:
    return so["qc_request"]["mode"] == "full" or k["naik"]


async def pastikan(order_id: str, berangkat: Iterable[Dict[str, Any]], warehouse_id: Optional[str] = None) -> None:
    """400 bila barang yang hendak dimuat atau berangkat belum lulus QC yang diminta sales. Dipanggil setiap surat jalan pesanan hendak
    terbit. Pesanannya dibaca di sini: bacaan pemanggil yang tidak membawa `qc_request` akan terlihat seperti pesanan tanpa QC."""
    so = await _pesanan(order_id)
    if diminta(so) and (sebab := _penghalang(so, await keadaan(so), berangkat, warehouse_id)):
        raise HTTPException(status_code=400, detail=sebab)


async def untuk_muat(order_id: str, berangkat: List[Dict[str, Any]], warehouse_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Keadaan QC untuk layar muat: `sebab` = kalimat yang sama dengan penolakan `pastikan`, juga sebelum ada roll yang dipilih, `semua` =
    tiap roll dinilai sendiri (bukan contoh), `tahan_muat` = cek muat pun menunggu. None = pesanan ini tidak meminta QC."""
    so = await _pesanan(order_id)
    if not diminta(so):
        return None
    k = await keadaan(so)
    return {"sebab": _penghalang(so, k, berangkat, warehouse_id), "semua": _semua(so, k), "per": {r["id"]: k["per"].get(r["id"], "") for r in berangkat},
            "tahan_muat": await _aturan("qc.pesanan_sebelum_muat", so.get("entity_id") or "")}


async def pastikan_muat(order_id: str, warehouse_id: Optional[str] = None, rencana_id: str = "", task_id: str = "",
                        rolls: Optional[List[Dict[str, Any]]] = None) -> None:
    """Sebelum barang dipindah ke area muat atau dicek muat (`qc.pesanan_sebelum_muat`); surat jalannya selalu dijaga `pastikan`.
    `rolls` = isi truk yang hendak dicek, bila sudah diketahui."""
    so = await _pesanan(order_id)
    if not diminta(so) or not await _aturan("qc.pesanan_sebelum_muat", so.get("entity_id") or ""):
        return
    from services.loading_check_service import roll_siap
    await pastikan(order_id, rolls if rolls is not None else await roll_siap(order_id, warehouse_id, rencana_id, task_id, so), warehouse_id)


async def untuk_layar(so: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Keadaan untuk daftar ambil, muat, dan rincian pesanan; None = pesanan ini tidak meminta QC."""
    if not diminta(so):
        return None
    k, qr = await keadaan(so), so["qc_request"]
    return {"mode": qr["mode"], "sebutan": sebutan_mode(qr), "status": _status(k["ringkas"], qr), "ringkas": k["ringkas"], "naik": k["naik"], "per": k["per"],
            "tolakan": k["tolakan"][:10], "spk": [{x: d.get(x) or "" for x in ("id", "number", "status", "assigned_name", "warehouse_id")} | {
                "roll": len(d.get("lines") or []), "diperiksa": sum(1 for ln in d.get("lines") or [] if ln.get("qc_at"))} for d in k["buka"]],
            "rolls": [{"roll_id": r["id"], "roll_no": r.get("roll_no") or "", "warehouse_id": r.get("warehouse_id") or "", "panjang": r.get("length_remaining") or 0,
                       "unit": r.get("unit") or "", "qc": k["per"][r["id"]]} for r in k["rolls"]]}


def ringkas_simpanan(so: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Untuk daftar panjang: ringkasan yang tersimpan di pesanannya, tanpa kueri tambahan."""
    qr = (so or {}).get("qc_request") or {}
    return {"mode": qr["mode"], "sebutan": sebutan_mode(qr), "status": qr.get("status") or "required", "ringkas": qr.get("ringkas") or {}, "naik": bool(qr.get("naik")),
            "tolakan": qr.get("tolakan") or []} if diminta(so) else None


def kalimat_antrean(so: Dict[str, Any], spk: Optional[Dict[str, Any]]) -> str:
    qr = so.get("qc_request") or {}
    r = qr.get("ringkas") or {}
    sampai = f"{r['lulus']} dari {r['wajib']} roll sudah lulus" if r.get("wajib") else ""
    return " · ".join(x for x in (sebutan_mode(qr), sampai, (spk or {}).get("number", ""), (spk or {}).get("assigned_name", "")) if x)


def _status(r: Dict[str, int], qr: Dict[str, Any]) -> str:
    """Kosakata lama yang dibaca semua layar: required | passed | failed."""
    if r["ditolak"]:
        return "failed"
    if r["belum"]:
        return "required"
    return "passed" if r["wajib"] or qr.get("status") == "passed" else "required"


# ── SPK mengikuti pesanannya ───────────────────────────────────────────────────────────────────────────────────────
async def selaraskan(order_id: str, *, tunggu: Optional[float] = None) -> None:
    """Samakan SPK QC dan ringkasannya dengan roll yang dipegang pesanan sekarang. Bila pemeriksaannya sedang dikerjakan orang lain,
    permintaannya dititipkan dan pemegang kuncinya yang meneruskan."""
    from services.atomic_claim import sedang_dikunci
    for coba in range(6):
        try:
            async with kunci_pesanan(KUNCI + order_id, "menyiapkan SPK QC", tunggu=tunggu, sebutan=SEBUTAN):
                await db.sales_orders.update_one({"id": order_id, TUNDA: True}, {"$unset": {TUNDA: ""}})
                await _selaraskan(order_id)
        except HTTPException as exc:
            if not sedang_dikunci(exc):
                raise
            await db.sales_orders.update_one({"id": order_id, "qc_request.mode": {"$in": list(MODE)}}, {"$set": {TUNDA: True}})
            if coba:
                return                       # masih dipegang sesudah titipannya tertulis: pemegangnya pasti melihatnya
            tunggu = 0
            continue
        if not await db.sales_orders.find_one({"id": order_id, TUNDA: True}, {"_id": 1}):
            return


async def _selaraskan(order_id: str) -> None:
    from services import inspection_service as ins
    so = await _pesanan(order_id)
    if not diminta(so):
        return
    if so.get("status") not in AKTIF:
        if so.get("status") in BERANGKAT_SEMUA:
            await _tutup(await spk_buka(order_id), "Barang pesanan ini sudah berangkat semua.", {"name": "Sistem"})
        return
    k = await keadaan(so, pilih=True)
    rolls = {r["id"]: r for r in k["rolls"]}
    perlu = {i for i in k["wajib"] if k["per"][i] == "belum"}
    sudah: Set[str] = set()
    for d in k["buka"]:
        buang = []
        for ln in d.get("lines") or []:
            rid = ln.get("roll_id")
            if rid not in rolls or rid in sudah or not (d.get("ulang") or rid in perlu or ln.get("qc_at")):
                buang.append(ln)
            else:
                sudah.add(rid)
        keluar = await _keluarkan(d, buang)
        d["lines"] = [ln for ln in d.get("lines") or [] if ln["id"] not in keluar]
    per_gudang: Dict[str, List[Dict[str, Any]]] = {}
    for i in sorted(perlu - sudah):
        per_gudang.setdefault(rolls[i].get("warehouse_id") or "", []).append(rolls[i])
    for gd, isi in sorted(per_gudang.items()):
        lines = await ins._lines_from_rolls(isi)
        d = next((x for x in k["buka"] if not x.get("ulang") and _gudang(x, rolls) in (gd, "")), None)
        if d and await _tambahkan(d, lines):
            d["lines"] += lines
            continue
        await _terbitkan(so, gd, lines)
    await _tutup([d for d in k["buka"] if not d["lines"]], "Tidak ada roll yang perlu diperiksa lagi.", {"name": "Sistem"})
    for d in await spk_buka(order_id):
        if d["status"] == "draft" and not d.get("kabar_qc"):
            await _kabari_petugas(so, d)
    await _tulis_ringkas(so, await keadaan({**so, "qc_request": {**so["qc_request"], "contoh": k["contoh"]}}))


def _gudang(doc: Dict[str, Any], rolls: Dict[str, Dict[str, Any]]) -> str:
    return doc.get("warehouse_id") or next((rolls[ln["roll_id"]].get("warehouse_id") or "" for ln in doc.get("lines") or [] if ln.get("roll_id") in rolls), "")


async def _terbitkan(so: Dict[str, Any], gudang: str, lines: List[Dict[str, Any]], *, aktor: Optional[Dict[str, Any]] = None, ulang: bool = False) -> Dict[str, Any]:
    from services import inspection_service as ins
    doc = await ins._new_doc(kind=ins.KIND_SALES_ORDER, entity_id=so.get("entity_id") or "", actor=aktor or {"name": "Sistem"}, ref_doc_type="sales_order",
                             ref_doc_id=so["id"], ref_doc_number=so.get("number", ""), customer=(so.get("customer_id", ""), so.get("customer_name", "")),
                             lines=lines, remark=f"{sebutan_mode(so['qc_request'])}, diminta {so['qc_request'].get('requested_by') or 'sales'}.")
    lain = {"warehouse_id": gudang, "per_roll": True, **({"ulang": True} if ulang else {})}
    await db.inspections.update_one({"id": doc["id"]}, {"$set": lain})
    return {**doc, **lain}


async def _tambahkan(doc: Dict[str, Any], lines: List[Dict[str, Any]]) -> bool:
    """Roll baru masuk ke SPK yang masih berjalan, satu kali per roll. False = SPK-nya keburu selesai."""
    from services import inspection_service as ins
    from services.inspection_state import cas_filter
    ada = 0
    for ln in lines:
        res = await db.inspections.update_one({**cas_filter(doc["id"], "edit", BUKA), "lines.roll_id": {"$ne": ln["roll_id"]}}, {
            "$push": {"lines": ln, "history": ins.timeline_entry("roll_masuk", f"Roll {ln.get('roll_no') or ''} ikut diperiksa", "Sistem", "Roll pesanannya bertambah atau diganti.")},
            "$set": {"updated_at": now_iso()}})
        ada += res.modified_count
    if ada:
        await ins._ringkas(doc["id"])
    return bool(ada)


async def _keluarkan(doc: Dict[str, Any], lines: List[Dict[str, Any]]) -> Set[str]:
    """Baris yang keluar dari SPK. Yang terbaca belum diperiksa tetapi baru saja diisi petugas TIDAK keluar: putusannya jangan hilang.
    → id baris yang benar-benar keluar."""
    from services import inspection_service as ins
    from services.inspection_state import cas_filter
    keluar: Set[str] = set()
    for ln in lines:
        baris = {"id": ln["id"], **({} if ln.get("qc_at") else {"qc_at": {"$in": [None, ""]}})}
        res = await db.inspections.update_one({**cas_filter(doc["id"], "edit", BUKA), "lines": {"$elemMatch": baris}}, {
            "$pull": {"lines": {"id": ln["id"]}}, "$set": {"updated_at": now_iso()},
            "$push": {"excluded_lines": {**ln, "excluded_at": now_iso(), "excluded_reason": "tidak dipegang pesanan ini lagi, atau tidak perlu diperiksa"}}})
        if res.modified_count:
            keluar.add(ln["id"])
    if lines:
        await ins._ringkas(doc["id"])
    return keluar


async def _tutup(docs: Iterable[Dict[str, Any]], alasan: str, aktor: Dict[str, Any]) -> None:
    from services import inspection_service as ins
    for d in docs:
        kini = await db.inspections.find_one({"id": d["id"], "status": {"$in": list(BUKA)}}, {"_id": 0})
        if kini:
            await ins._save(kini, "closed", "Ditutup tanpa hasil", aktor, alasan, status=ins.STATUS_CLOSED, closed_reason=alasan, closed_at=now_iso())


async def _tulis_ringkas(so: Dict[str, Any], k: Dict[str, Any]) -> None:
    qr, akhir = so["qc_request"], k["akhir"]
    status = _status(k["ringkas"], qr)
    baru = {"status": status, "ringkas": k["ringkas"], "naik": k["naik"], "tolakan": k["tolakan"][:5], **({"contoh": k["contoh"]} if qr["mode"] == "sampling" else {}),
            **({"inspection_id": akhir["id"], "inspection_number": akhir.get("number") or "", "decided_at": akhir.get("finished_at") or ""} if akhir else {})}
    if all(qr.get(x) == v for x, v in baru.items()):
        return
    if status == "passed" and qr.get("status") != "passed":
        await _kabari_lulus(so, k)
    await db.sales_orders.update_one({"id": so["id"], "qc_request.mode": qr["mode"]}, {"$set": {f"qc_request.{x}": v for x, v in baru.items()}})


# ── hasil petugas ──────────────────────────────────────────────────────────────────────────────────────────────────
async def putuskan(ins_id: str, decision: str, remark: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Petugas QC mengirim hasil satu SPK pesanan. Keputusannya diturunkan dari putusan tiap roll; `tolak` untuk seluruh SPK berarti
    semua rollnya tidak lolos. Sesudah hasilnya tersimpan, akibatnya (tahan, ganti, SPK untuk gantinya) dikerjakan di sini juga; yang
    putus di tengah diteruskan `susulkan`."""
    from services import inspection_service as ins
    order_id = (await ins._load(ins_id)).get("ref_doc_id") or ""
    penanda = _diam.set(True)
    try:
        async with kunci_pesanan(KUNCI + order_id, "mengirim hasil QC", sebutan=SEBUTAN):
            doc = await ins._load(ins_id)
            ins._assert_status(doc, (ins.STATUS_ASSIGNED, ins.STATUS_IN_PROGRESS), "ditutup")
            lines, note, dec = doc.get("lines") or [], (remark or "").strip(), str(decision or "").strip().lower()
            if dec not in ins.DECISIONS:
                raise ins.InspectionError(f"Keputusan harus salah satu: {', '.join(ins.DECISIONS)}.")
            belum = [ln for ln in lines if not ln.get("qc_at")]
            if belum or not lines:
                raise ins.InspectionError(f"{_sebut([{'id': '', 'roll_no': ln.get('roll_no')} for ln in belum], 'belum diperiksa')}. Isi hasilnya dulu, baru kirim.")
            tolak = [ln for ln in lines if dec == "tolak" or ln.get("decision") == "tolak"]
            minim = await ins.min_reason_len()
            tanpa = [ln.get("roll_no") or "-" for ln in tolak if len(alasan_baris(ln, note)) < minim]
            if tanpa:
                raise ins.InspectionError(f"Tulis alasan roll yang tidak lolos ({', '.join(tanpa[:5])}), minimal {minim} huruf. Sales dan gudang membaca alasan ini.")
            await _simpan_hasil(doc, "turun_grade" if dec == "turun_grade" else "terima", len(tolak), note, actor)
            await _teruskan(order_id)
    finally:
        _diam.reset(penanda)
    return safe_doc(await db.inspections.find_one({"id": ins_id}, {"_id": 0}))


async def _simpan_hasil(doc: Dict[str, Any], lolos: str, n_tolak: int, note: str, actor: Dict[str, Any], keterangan: str = "") -> None:
    """Tulis hasil per roll satu SPK; akibatnya dikerjakan `_teruskan`, atau `susulkan` bila prosesnya mati sesudah ini."""
    from services import inspection_service as ins
    n, waktu = len(doc.get("lines") or []), now_iso()
    dec = "tolak" if n_tolak == n else "terima_sebagian" if n_tolak else lolos
    await ins._save(doc, "finished", f"Hasil dikirim: {n - n_tolak} lolos, {n_tolak} tidak lolos", actor, keterangan or note, status=ins.STATUS_DONE,
                    decision=dec, decision_label=ins.DECISIONS[dec], remark=note, reject_reason=note if dec == "tolak" else "", finished_at=waktu,
                    decided_by=actor.get("name", ""), decided_at=waktu, per_roll=True, efek_pesanan="jalan")


async def _kirim_tolakan(order_id: str, keterangan: str) -> None:
    """Permintaan QC hendak dibatalkan, padahal ada roll yang sudah dinyatakan tidak lolos dan hasilnya belum dikirim: hasil itu dikirim
    atas nama petugasnya, supaya roll cacatnya ditahan dan diganti. Roll yang belum diperiksa keluar dari SPK dan tetap milik pesanan.
    Dikerjakan SEBELUM permintaannya dihapus: bila putus di tengah, gerbang kirim masih menahan dan `susulkan` meneruskannya.
    Mengganti roll bisa beberapa detik dan petugas masih bisa menandai roll lain, jadi diulang sampai tidak ada tolakan baru."""
    from services import inspection_service as ins
    while True:
        terkirim = 0
        for d in await spk_buka(order_id):
            if any(_tidak_lolos(ln) for ln in d.get("lines") or []):
                await _keluarkan(d, [ln for ln in d["lines"] if not ln.get("qc_at")])
                kini = await ins._load(d["id"])
                tolak = [ln for ln in kini["lines"] if _tidak_lolos(ln)]
                await _simpan_hasil(kini, "terima", len(tolak), "", {"name": tolak[0].get("qc_by") or "QC"}, keterangan)
                terkirim += 1
        async for d in _belum_tuntas(order_id):            # termasuk sisa percobaan sebelumnya yang putus
            await _efek(d)
        if not terkirim:
            return


def _belum_tuntas(order_id: str) -> Any:
    return db.inspections.find({"kind": "sales_order", "ref_doc_id": order_id, "status": "done", "efek_pesanan": "jalan"}, {"_id": 0}).sort("finished_at", 1)


async def _teruskan(order_id: str) -> None:
    """Akibat hasil yang sudah tersimpan. Tidak menggagalkan hasilnya: yang belum tuntas tetap menahan barangnya dan diulang job."""
    try:
        async for doc in _belum_tuntas(order_id):
            await _efek(doc)
        await _selaraskan(order_id)
    except Exception:  # noqa: BLE001 — lihat docstring
        logger.exception("[qc_pesanan] akibat hasil QC pesanan %s belum tuntas", order_id)


async def _efek(doc: Dict[str, Any]) -> None:
    from services import inspection_service as ins
    aktor = {"name": doc.get("decided_by") or "QC"}
    tolak = [ln for ln in doc.get("lines") or [] if doc.get("decision") == "tolak" or ln.get("decision") == "tolak"]
    for ln in tolak:
        if ln.get("hasil_pesanan") or not ln.get("roll_id"):
            continue
        hasil = await rdt.tahan_gagal_qc(ln["roll_id"], alasan_baris(ln, doc.get("remark")), aktor, doc.get("number") or "", pesanan=doc.get("ref_doc_id") or "")
        await rdt.tangani(ln["roll_id"], aktor)            # `pasang` mendiamkan kegagalan mengurus pemakainya; di sini tidak
        await ins._set_baris(doc["id"], "close_lines", ln["id"], {"hold": True, "decision": "tolak", "hasil_pesanan": hasil})
    n = len(doc.get("lines") or [])
    kini = await ins._load(doc["id"])
    await ins._save(kini, "qc_pesanan_closed", f"Selesai: {n - len(tolak)} lolos, {len(tolak)} ditahan dan diganti" if tolak else f"Selesai: {n} roll lolos", aktor, efek_pesanan="selesai")


async def susulkan(order_ids: Optional[Iterable[str]] = None) -> int:
    """Pesanan-pesanan ini baru saja berubah (kosong = semua yang masih berjalan, dari job). Tidak pernah melempar. → jumlahnya."""
    if _diam.get():
        return 0
    n = 0
    try:
        q: Dict[str, Any] = {"qc_request.mode": {"$in": list(MODE)}}
        if order_ids is not None:
            q["id"] = {"$in": list(order_ids)}
        else:
            putus = await db.inspections.distinct("ref_doc_id", {"kind": "sales_order", "status": "done", "efek_pesanan": "jalan"})
            for oid in putus:
                await _ulang_efek(oid)
            q["status"] = {"$in": list(AKTIF)}
        for oid in [o["id"] async for o in db.sales_orders.find(q, {"_id": 0, "id": 1})]:
            try:
                await selaraskan(oid, tunggu=0.5 if order_ids is not None else 1.0)
                n += 1
            except Exception:  # noqa: BLE001 — satu pesanan yang datanya bermasalah tidak menghentikan pesanan sesudahnya
                logger.exception("[qc_pesanan] SPK QC pesanan %s belum mengikuti pesanannya", oid)
    except Exception:  # noqa: BLE001 — dicoba lagi pada putaran berikutnya
        logger.exception("[qc_pesanan] belum semua SPK QC pesanan mengikuti pesanannya")
    return n


async def siapkan_data_lama() -> int:
    """Saat server menyala: permintaan QC dari versi sebelum GQ-1 belum punya ringkasan dan daftar roll contoh, jadi pesanan yang contohnya
    sudah lulus terbaca "belum diperiksa" dan tertahan. Sekali per pesanan; putaran berikutnya tidak menemukan apa-apa. → jumlahnya."""
    ids = [o["id"] async for o in db.sales_orders.find({"qc_request.mode": {"$in": list(MODE)}, "qc_request.ringkas": {"$exists": False}, "status": {"$in": list(AKTIF)}}, {"_id": 0, "id": 1})]
    return await susulkan(ids) if ids else 0


async def _ulang_efek(order_id: str) -> None:
    penanda = _diam.set(True)
    try:
        async with kunci_pesanan(KUNCI + order_id, "meneruskan hasil QC", tunggu=1.0, sebutan=SEBUTAN):
            await _teruskan(order_id)
    finally:
        _diam.reset(penanda)


# ── SPK yang diminta orang ───────────────────────────────────────────────────────────────────────────────────────────
async def buat(order_id: str, payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """"Buat SPK Inspeksi" untuk pesanan. Biasanya SPK-nya sudah lahir sendiri dan nomornya disebut; bila semua rollnya sudah lulus,
    yang terbit adalah SPK periksa ulang, dan barangnya menunggu hasilnya."""
    from services import inspection_service as ins
    so = await _pesanan(order_id)
    if not so:
        raise ins.InspectionError("Pesanan (SO) tidak ditemukan.")
    if not diminta(so):
        raise ins.InspectionError("Pesanan ini tidak meminta QC. Sales menambahkannya dari rincian pesanan, tombol Minta QC.")
    if so.get("status") not in AKTIF:
        raise ins.InspectionError("SPK QC terbit sendiri begitu pesanan ini dikonfirmasi dan barangnya dikerjakan gudang."
                                  if so.get("status") not in (*BERANGKAT_SEMUA, *MATI) else "Pesanan ini sudah selesai atau batal, jadi tidak ada yang diperiksa.")
    async with kunci_pesanan(KUNCI + order_id, "menyiapkan SPK QC", sebutan=SEBUTAN):
        lama = await spk_buka(order_id)
        if lama:
            raise ins.InspectionError(f"SPK QC pesanan {lama[0].get('number')} masih berjalan. Lanjutkan SPK itu.")
        await _selaraskan(order_id)
        kini = await spk_buka(order_id)
        if not kini:
            so = await _pesanan(order_id)
            k = await keadaan(so)
            isi = [r for r in k["rolls"] if r["id"] in k["wajib"]] or k["rolls"]
            if not isi:
                raise ins.InspectionError("Belum ada roll yang dipegang pesanan ini. SPK QC terbit sendiri begitu barangnya ada.")
            gd = isi[0].get("warehouse_id") or ""
            await _terbitkan(so, gd, await ins._lines_from_rolls([r for r in isi if (r.get("warehouse_id") or "") == gd]), aktor=actor, ulang=True)
            await _selaraskan(order_id)
            kini = await spk_buka(order_id)
    doc = kini[0]
    if payload.get("assigned_to"):
        doc = await ins.assign(doc["id"], payload, actor)
    return safe_doc(await db.inspections.find_one({"id": doc["id"]}, {"_id": 0}))


# ── permintaan sales ─────────────────────────────────────────────────────────────────────────────────────────────────
def tak_bisa_diubah(so: Dict[str, Any]) -> str:
    """Sebab permintaan QC-nya tidak bisa diubah lagi; kosong = bisa."""
    if so.get("status") in MATI:
        return "Pesanan ini sudah batal, jadi permintaan QC-nya tidak bisa diubah."
    if so.get("status") in BERANGKAT_SEMUA:
        return "Barang pesanan ini sudah berangkat semua, jadi permintaan QC-nya tidak bisa diubah."
    return ""


async def ubah(order_id: str, mode: str, sample_pct: float, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Sales menambah, mengubah, atau membatalkan permintaan QC sampai barangnya berangkat. Roll yang sudah ditolak tetap ditolak."""
    from input_rules import require_reason
    if mode not in (*MODE, "none"):
        raise HTTPException(status_code=400, detail="Pilih QC seluruh roll, QC contoh, atau tanpa QC.")
    if mode == "sampling" and not 1 <= float(sample_pct or 0) <= 100:
        raise HTTPException(status_code=400, detail="Besar contoh antara 1% dan 100%.")
    penanda = _diam.set(True)
    try:
        async with kunci_pesanan(KUNCI + order_id, "mengubah permintaan QC", sebutan=SEBUTAN):
            so = await _pesanan(order_id)
            if sebab := tak_bisa_diubah(so):
                raise HTTPException(status_code=409, detail=sebab)
            lama = so.get("qc_request") or {"mode": "none"}
            sama = lama.get("mode") == mode and (mode != "sampling" or float(lama.get("sample_pct") or 10) == float(sample_pct))
            if sama:
                return so
            siapa = {"oleh": actor.get("name") or "", "at": now_iso()}
            if mode == "none":
                why = require_reason(alasan, label="Alasan membatalkan QC")
                await _kirim_tolakan(order_id, f"Permintaan QC dibatalkan sales: {why}")
                so = await _pesanan(order_id)              # mengganti roll bisa mengubah keadaan pesanannya
                baru = {**{k: lama[k] for k in ("tolakan", "naik") if lama.get(k)}, "mode": "none", "status": "not_required", "dibatalkan": {**siapa, "alasan": why, "semula": sebutan_mode(lama)}}
            else:
                why = (alasan or "").strip()
                baru = {k: v for k, v in lama.items() if k in ("contoh", "tolakan", "naik", "inspection_id", "inspection_number", "decided_at")}
                baru.update({"mode": mode, "sample_pct": float(sample_pct or 10), "status": "required", "requested_by": siapa["oleh"], "requested_at": siapa["at"]})
            res = await db.sales_orders.update_one({"id": order_id, "status": so.get("status"), "qc_request.mode": lama.get("mode") if so.get("qc_request") else None},
                                                   {"$set": {"qc_request": baru, "updated_at": now_iso()}})
            if not res.matched_count:
                raise HTTPException(status_code=409, detail="Pesanan ini baru saja berubah. Muat ulang lalu coba lagi.")
            if mode == "none":
                await _tutup(await spk_buka(order_id), f"Permintaan QC dibatalkan: {why}", actor)
            else:
                await _selaraskan(order_id)
            dari = sebutan_mode(lama) if lama.get("mode") in MODE else "Tanpa QC"
            ke = sebutan_mode(baru) if mode != "none" else "Tanpa QC"
            await rdt._catat(so, "Permintaan QC diubah", f"{dari} menjadi {ke}" + (f": {why}" if why else ""), actor)
    finally:
        _diam.reset(penanda)
    return await _pesanan(order_id)


# ── kabar ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _kabari_petugas(so: Dict[str, Any], doc: Dict[str, Any]) -> None:
    """SPK QC baru: petugas QC di gudang itu dikabari satu kali."""
    from services.notification_service import create_addressed
    n, qr = len(doc.get("lines") or []), so["qc_request"]
    try:
        await create_addressed(permission=("qc", "inspect"), entity_id=so.get("entity_id"), warehouse_id=doc.get("warehouse_id") or "", notif_type="so_qc_requested",
                               ref=f"so_qc:{so['id']}:{doc['id']}", severity="warning", link="inspections", doc_type="inspection", doc_id=doc["id"],
                               title=f"Periksa {n} roll untuk pesanan {so.get('number', '')}",
                               body=f"{doc.get('number', '')} · {so.get('customer_name') or 'Pelanggan'} · {sebutan_mode(qr)}, diminta {qr.get('requested_by') or 'sales'}. "
                                    "Barangnya menunggu hasil Anda sebelum dimuat.")
        await db.inspections.update_one({"id": doc["id"]}, {"$set": {"kabar_qc": True}})
    except Exception as exc:  # noqa: BLE001 — diulang pada penyelarasan berikutnya
        logger.warning("[qc_pesanan] kabar SPK %s gagal: %s", doc.get("number"), exc)


async def _kabari_lulus(so: Dict[str, Any], k: Dict[str, Any]) -> None:
    from services.alert_ops_service import _sales_pesanan
    from services.notification_service import create_notification
    r, nomor, akhir = k["ringkas"], so.get("number", ""), k["akhir"]
    isi = f"{r['lulus']} roll lulus QC" + (f" dari {r['total']} roll pesanan ini." if r["total"] != r["lulus"] else ".")
    ref = f"so_qc_lulus:{so['id']}:{akhir.get('id') or ''}"
    umum = {"notif_type": "so_qc_lulus", "dedupe_scope": "ever", "severity": "info", "entity_id": so.get("entity_id"), "doc_type": "sales_order", "doc_id": so["id"]}
    try:
        for uid in await _sales_pesanan(so):
            await create_notification(**umum, title=f"Pesanan {nomor} lulus QC", body=f"{isi} Gudang bisa memuat dan mengirimnya.", link="orders", recipient_role="", recipient_user=uid, ref=f"{ref}#{uid}")
        await create_notification(**umum, title=f"Pesanan {nomor} lulus QC", body=f"{isi} Barangnya boleh dimuat.", link="wms-outbound", recipient_role="warehouse_admin", ref=f"{ref}#gudang",
                                  warehouse_id=next((x.get("warehouse_id") or "" for x in k["rolls"]), ""))
    except Exception as exc:  # noqa: BLE001 — kabar tidak menggagalkan hasilnya
        logger.warning("[qc_pesanan] kabar lulus %s gagal: %s", nomor, exc)
    await rdt._catat(so, "QC lulus", f"{isi} {akhir.get('number') or ''}".strip(), {"name": akhir.get("decided_by") or "QC"})
