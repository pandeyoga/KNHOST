"""ADAPTASI P1b — Barang Keluar Manual (BKL, `manual_issues`; spec
`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §5, §6.2, §6.8 B-3/B-4, §7).

Roll keluar TANPA pesanan penjualan selama mode adaptasi PT menyala. Nomor `BKL-YYMM-####` dari Penomoran Dokumen (jenis
`manual_issue`, sisipan = bulan tanggal dokumen; `BKM-` sudah dipakai Bukti Kas Masuk). Status: `draft` → `posting`
(klaim) → `posted`; `draft` → `cancelled`. Draf TIDAK memesan roll — baris yang rollnya sudah tidak tersedia ditandai
(`tersedia`, `alasan_tidak_tersedia`) dan posting menolaknya dengan nama dokumen pemegangnya.

Kepala: PT, gudang, tanggal, tujuan (`inventory.tujuan_keluar_manual`: kode → status akhir `delivered` / `consumed`,
keterangan wajib bila tujuannya menuntut), penerima (teks / pelanggan master), kendaraan, sopir, keterangan. Baris: roll +
qty keluar (kosong atau ≥ panjang roll = utuh; sebagian = potong lewat `reserve_specific_rolls`, roll anak keluar, induk
tetap di gudang dan labelnya perlu dicetak ulang — `parents_needing_label`).

Posting = mesin bersama `services/doc_posting_claim.py` (klaim CAS + token, detak, pengambilalihan, kompensasi
terlindung). Khusus BKL:
  * periksa (tanpa tulisan, sebelum DAN sesudah klaim): mode adaptasi (403), isi draf, kontrol dua orang
    `barang_keluar_manual` (`dual_control.periksa`; pembuat/pengubah draf ≠ pemosting bila "2", B-3), ketersediaan tiap
    roll (dipegang SO/transfer/dokumen lain → 409 menyebut nomornya; ditahan → "lepas tahan dulu"), pembekuan pendaftaran,
    periode buku;
  * kerja: `dual_control.tolak_bila_pelaku_sama` (jejak putus sendiri) → `reserve_specific_rolls(…, ref={type:
    "manual_issue", id, number}, qty_places=4)` → mutasi `manual_issue` (−qty, `adaptasi: True`, id tetap per roll) →
    SATU transisi `reserved → <status akhir tujuan>` untuk semua roll dokumen (B-4) → saldo segmen dibangun ulang.
    Tag RFID roll yang keluar diperlakukan SAMA dengan pengiriman SO: `ship_order_rolls` dan POD (`deliver_*`) tidak
    mengubah tag, jadi tag tetap melekat pada roll yang `delivered`/`consumed` (gerbang U300 menilai dari status roll;
    keputusan gerbang untuk keluar BKL = spec §9, gerbang tidak diubah);
  * kompensasi: roll yang SUDAH berstatus akhir tidak dibalik (transisi terminal tidak mundur) → `posting_failed`,
    posting ulang menyelesaikan; selain itu mutasi dokumen dihapus, potongan digabung kembali ke induknya (`_gabung_ke_induk`
    — repo tidak punya pembatal potong roll: `_rollback_reserved`/`_release_rolls_by_ref_id` hanya melepas, potongan jadi
    roll tersendiri), sisa reservasi dilepas (`_release_rolls_by_ref_id`), dokumen kembali `draft` + `error` (potongan yang
    tidak bisa digabung disebut).
Tidak memanggil `gl_service` (A-1).
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, next_doc_number, now_iso
from db import db
from services import doc_posting_claim as dpc

logger = logging.getLogger(__name__)

COLL = "manual_issues"
SOURCE = "manual_issue"   # reserved_ref.type roll · jenis mutasi · source_doc_type
JENIS = "Barang Keluar Manual"
AKSI_KONTROL = "barang_keluar_manual"
STATUS_LABEL = dpc.STATUS_LABEL
KLAIM_BASI_MENIT = dpc.KLAIM_BASI_MENIT
#: Batas teknis satu dokumen (satu baris = satu roll; sama dengan batas cetak per dokumen).
MAKS_BARIS = 500
STATUS_KELUAR = ("delivered", "consumed")
PETUNJUK = ("Barang Keluar Manual mencatat roll yang keluar TANPA pesanan penjualan (mode adaptasi). Draf tidak memesan "
            "roll: roll yang keburu dipakai dokumen lain ditandai di baris dan ditolak saat posting. Keluar sebagian = roll "
            "dipotong, sisanya tetap di gudang dan labelnya perlu dicetak ulang. Bila gerbang RFID keluar aktif, keluarnya "
            "roll lewat dokumen ini perlu keputusan gerbang.")
_REF_DOK = {   # reserved_ref.type → (koleksi, field nomor, sebutan)
    "sales_order": ("sales_orders", "number", "pesanan"), "transfer": ("warehouse_transfers", "code", "transfer"),
    "wh_transfer": ("warehouse_transfers", "code", "transfer"), "manual_issue": (COLL, "number", "Barang Keluar Manual"),
    "makloon": ("makloon_orders", "mko_number", "SPK makloon"), "putaway": ("putaway_orders", "pa_number", "perintah simpan"),
}

_galat = dpc.galat
_aktor = dpc.aktor


def _mov_id(issue_id: str, roll_id: str) -> str:
    """Id mutasi keluar tetap per (dokumen, roll): posting yang diulang tidak menulis dua kali."""
    return "mov_" + hashlib.sha1(f"{issue_id}:bkl:{roll_id}".encode()).hexdigest()[:12]


def _pengaju(doc: Dict[str, Any]) -> List[str]:
    """Penyiap draf (pembuat + pengubah terakhir) — pemosting harus orang lain bila kontrol "2" (B-3)."""
    return [x for x in ((doc.get("created_by") or {}).get("id"), (doc.get("updated_by") or {}).get("id")) if x]


async def _pemegang(ref: Optional[Dict[str, Any]]) -> str:
    """"pesanan SO-…" / "transfer TRF-…" / "Barang Keluar Manual BKL-…" untuk `reserved_ref` / ref reservasi panjang."""
    ref = ref or {}
    t, rid = ref.get("type") or "", ref.get("id") or ""
    coll, field, sebut = _REF_DOK.get(t, ("", "", "dokumen"))
    nomor = ref.get("number") or ref.get("no") or ""
    if not nomor and coll and rid:
        nomor = ((await db[coll].find_one({"id": rid}, {"_id": 0, field: 1})) or {}).get(field, "")
    return f"{sebut} {nomor or rid}".strip()


async def alasan_tidak_tersedia(roll: Optional[Dict[str, Any]], *, warehouse_id: str = "", entity_id: str = "",
                                issue_id: str = "") -> str:
    """"" = roll bisa dikeluarkan lewat BKL (B-4: hanya roll `available` tanpa pegangan apa pun). Selain itu kalimat
    alasan yang menyebut pemegangnya. Roll yang dipegang dokumen `issue_id` sendiri (posting berjalan) dianggap
    tersedia."""
    from services import roll_state as rs
    from services.roll_service import _mlk_hold_text, _mlk_locked
    if not roll:
        return "Roll tidak ditemukan."
    if entity_id and roll.get("owner_entity_id") != entity_id:
        return "Roll milik PT lain."
    if warehouse_id and roll.get("warehouse_id") != warehouse_id:
        nama = ((await db.warehouses.find_one({"id": roll.get("warehouse_id")}, {"_id": 0, "name": 1})) or {}).get("name")
        return f"Roll ada di gudang lain ({nama or roll.get('warehouse_id') or '-'})."
    ref = roll.get("reserved_ref") or {}
    if issue_id and ref.get("id") == issue_id:
        return ""
    st = roll.get("status") or ""
    label = rs.STATUSES.get(st, {}).get("label", st)
    if st in ("delivered", "consumed", "returned_supplier"):
        return f"Roll sudah keluar ({label})."
    if ref.get("id") and st != "available":
        return f"Roll dicadangkan {await _pemegang(ref)} — lepas dulu dari dokumen itu."
    if st == "hold":
        return "Roll sedang ditahan — lepas tahan dulu."
    if st != "available":
        return f"Roll berstatus {label} — tidak bisa dikeluarkan lewat Barang Keluar Manual."
    if float(roll.get("length_reserved") or 0) > 0:
        if _mlk_locked(roll):
            return f"Sebagian panjang roll dipegang {_mlk_hold_text(roll)} — lepas dulu."
        rsv = next(iter(roll.get("length_reservations") or []), {})
        return f"Sebagian panjang roll sudah dipesan {await _pemegang(rsv.get('ref'))} (potong tertunda) — lepas dulu."
    if (roll.get("active_movement") or {}).get("id"):
        am = roll["active_movement"]
        return f"Roll sedang dalam perpindahan {am.get('number') or am.get('id')} — tunggu selesai."
    if (((roll.get("inspection") or {}).get("hold")) or {}).get("held"):
        return "Roll ditahan inspeksi — lepas tahan dulu."
    if (roll.get("earmarked_for") or {}).get("id"):
        return f"Roll disisihkan untuk {await _pemegang(roll['earmarked_for'])} — lepas dulu."
    if float(roll.get("length_remaining") or 0) <= 0:
        return "Roll sudah habis."
    return ""


async def _tujuan(entity_id: str, kode: str) -> Dict[str, Any]:
    from services import adaptasi_service
    daftar = await adaptasi_service.tujuan_keluar(entity_id)
    t = next((x for x in daftar if str(x.get("kode") or "") == (kode or "").strip()), None)
    if not t:
        raise _galat(400, "TUJUAN_TIDAK_DIKENAL", "Tujuan keluar tidak dikenal — pilih dari daftar tujuan "
                                                  f"({', '.join(str(x.get('label') or x.get('kode')) for x in daftar)}).")
    if t.get("status_akhir") not in STATUS_KELUAR:
        raise _galat(400, "TUJUAN_TIDAK_SAH", f"Tujuan '{t.get('label')}' berstatus akhir tidak dikenal — perbaiki "
                                              "pengaturan Tujuan Barang Keluar Manual.")
    return t


async def _normalisasi(body: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """Periksa + rapikan isi draf → field dokumen (ketersediaan roll TIDAK diperiksa di sini — draf tidak memesan)."""
    from services import warehouse_scope_service as whscope
    wh = await whscope.assert_usable(str(body.get("warehouse_id") or ""), entity_id,
                                     action="mengeluarkan Barang Keluar Manual dari sini")
    tanggal = dpc.tanggal_dokumen(body.get("date"), kata="barang keluar")
    t = await _tujuan(entity_id, str(body.get("tujuan") or ""))
    note = str(body.get("note") or "").strip()
    if t.get("keterangan_wajib") and not note:
        raise _galat(400, "KETERANGAN_WAJIB", f"Keterangan wajib diisi untuk tujuan '{t.get('label')}'.")
    cust_id = str(body.get("customer_id") or "").strip()
    penerima = str(body.get("recipient_name") or "").strip()
    if cust_id:
        c = await db.customers.find_one({"id": cust_id}, {"_id": 0, "id": 1, "name": 1, "entity_id": 1})
        if not c or c.get("entity_id") not in (None, "", "all", entity_id):
            raise _galat(400, "PELANGGAN_TIDAK_ADA", "Pelanggan tidak ditemukan untuk PT ini — pilih dari daftar atau "
                                                     "ketik nama penerima saja.")
        penerima = penerima or c.get("name") or ""
    lines_in = list(body.get("lines") or [])
    if len(lines_in) > MAKS_BARIS:
        raise _galat(400, "BARIS_TERLALU_BANYAK", f"Satu dokumen paling banyak {MAKS_BARIS} roll — pecah jadi dua dokumen.")
    ids = [str(ln.get("roll_id") or "").strip() for ln in lines_in]
    rolls = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": [i for i in ids if i]}}, {"_id": 0, "id": 1, "roll_no": 1, "owner_entity_id": 1,
                                                 "warehouse_id": 1})} if ids else {}
    lines: List[Dict[str, Any]] = []
    dipakai_roll, dipakai_baris = set(), set()
    for i, (ln, rid) in enumerate(zip(lines_in, ids), start=1):
        pfx = f"Baris {i}: "
        r = rolls.get(rid)
        if not r:
            raise _galat(400, "ROLL_TIDAK_ADA", pfx + "Roll tidak ditemukan — pindai/ketik nomor roll lagi.")
        nama = r.get("roll_no") or rid
        if rid in dipakai_roll:
            raise _galat(400, "ROLL_GANDA", pfx + f"Roll {nama} sudah ada di baris lain dokumen ini.")
        dipakai_roll.add(rid)
        if r.get("owner_entity_id") != entity_id:
            raise _galat(400, "ROLL_PT_LAIN", pfx + f"Roll {nama} milik PT lain.")
        if r.get("warehouse_id") != wh["id"]:
            raise _galat(400, "ROLL_GUDANG_LAIN", pfx + f"Roll {nama} ada di gudang lain — pilih gudang roll itu.")
        qty = ln.get("qty")
        if qty is not None:
            qty = float(qty)
            if not qty > 0:
                raise _galat(400, "QTY_TIDAK_SAH", pfx + f"Qty keluar roll {nama} harus lebih dari 0 — kosongkan untuk "
                                                        "roll utuh.")
            qty = round(qty, 4)
        line_id = str(ln.get("line_id") or "").strip()
        if not line_id or line_id in dipakai_baris:
            line_id = new_id("ln")
        dipakai_baris.add(line_id)
        lines.append({"line_id": line_id, "roll_id": rid, "qty": qty})
    return {"warehouse_id": wh["id"], "date": tanggal, "tujuan": t["kode"], "tujuan_label": t.get("label") or t["kode"],
            "status_akhir": t["status_akhir"], "recipient_name": penerima, "customer_id": cust_id,
            "vehicle": str(body.get("vehicle") or "").strip(), "driver": str(body.get("driver") or "").strip(),
            "note": note, "lines": lines, "line_count": len(lines)}


# ── Baca ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def get(issue_id: str) -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": issue_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Barang Keluar Manual tidak ditemukan")
    return doc


def petunjuk_posting(doc: Dict[str, Any]) -> str:
    return dpc.petunjuk_posting(doc, sebab_tertahan="sebagian roll sudah tercatat keluar",
                                ulang="roll yang sudah keluar tidak dikeluarkan dua kali")


async def _nama_gudang(ids: Any) -> Dict[str, str]:
    ids = sorted({i for i in ids if i})
    if not ids:
        return {}
    return {w["id"]: w.get("name") or w.get("code") or "" async for w in db.warehouses.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1, "code": 1})}


def _kepala(doc: Dict[str, Any], gudang: Dict[str, str]) -> Dict[str, Any]:
    out = dict(doc)
    out["status_label"] = STATUS_LABEL.get(doc.get("status") or "", doc.get("status") or "")
    out["petunjuk"] = PETUNJUK
    out["petunjuk_posting"] = petunjuk_posting(doc)
    out["warehouse_name"] = gudang.get(doc.get("warehouse_id") or "", "")
    return out


async def tampil_daftar(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    gudang = await _nama_gudang(r.get("warehouse_id") for r in rows)
    return [_kepala(r, gudang) for r in rows]


async def _info_roll(rolls: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    pids = sorted({r.get("product_id") for r in rolls if r.get("product_id")})
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": pids}}, {"_id": 0, "id": 1, "name": 1, "sku": 1})}
    return {r["id"]: {"roll_no": r.get("roll_no", ""), "product_id": r.get("product_id"),
                      "product_name": (prods.get(r.get("product_id")) or {}).get("name", ""),
                      "sku": (prods.get(r.get("product_id")) or {}).get("sku", ""),
                      "lot": r.get("dye_lot") or r.get("lot") or "", "length_remaining": r.get("length_remaining"),
                      "unit": r.get("unit") or "", "status": r.get("status") or "", "bin_code": r.get("bin_code") or ""}
            for r in rolls}


async def tampil(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Rincian: + nama gudang, label status, petunjuk; baris membawa data roll + `tersedia` / `alasan_tidak_tersedia`."""
    out = _kepala(doc, await _nama_gudang([doc.get("warehouse_id")]))
    ids = [ln.get("roll_id") for ln in doc.get("lines") or [] if ln.get("roll_id")]
    rolls = [r async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0})] if ids else []
    by_id = {r["id"]: r for r in rolls}
    info = await _info_roll(rolls)
    baris = []
    for ln in doc.get("lines") or []:
        r = by_id.get(ln.get("roll_id"))
        alasan = await alasan_tidak_tersedia(r, warehouse_id=doc.get("warehouse_id") or "",
                                             entity_id=doc.get("entity_id") or "", issue_id=doc.get("id") or "")
        baris.append({**ln, **info.get(ln.get("roll_id"), {}), "tersedia": not alasan, "alasan_tidak_tersedia": alasan})
    out["lines"] = baris
    return out


async def roll_lookup(code: str, *, entity_id: str, warehouse_ids: Optional[List[str]] = None,
                      warehouse_id: str = "") -> Dict[str, Any]:
    """Kode pindai/ketik (nomor roll = isi QR label, EPC tag hidup, atau id) → roll + `tersedia` / `alasan`. Roll di
    luar PT aktif atau lokasi kerja → 404 (tidak dibocorkan)."""
    from services.epc import try_canonical
    from services.rfid_service import LIVE_TAG_STATUSES
    kode = str(code or "").strip()
    if not kode:
        raise HTTPException(status_code=400, detail="Isi kode roll (nomor roll, isi QR, atau EPC).")
    rid = ""
    epc = try_canonical(kode)
    if epc:
        tag = await db.rfid_tags.find_one({"epc": epc, "status": {"$in": list(LIVE_TAG_STATUSES)}}, {"_id": 0, "roll_id": 1})
        rid = (tag or {}).get("roll_id") or ""
    q = {"id": rid} if rid else {"$or": [{"roll_no": kode}, {"id": kode}]}
    roll = await db.inventory_rolls.find_one(q, {"_id": 0})
    if not roll or roll.get("owner_entity_id") != entity_id or \
            (warehouse_ids is not None and roll.get("warehouse_id") not in warehouse_ids):
        raise HTTPException(status_code=404, detail=f"Roll '{kode}' tidak ditemukan di PT ini.")
    info = (await _info_roll([roll]))[roll["id"]]
    alasan = await alasan_tidak_tersedia(roll, warehouse_id=warehouse_id, entity_id=entity_id)
    return {"roll_id": roll["id"], "roll_no": info["roll_no"], "product_name": info["product_name"], "sku": info["sku"],
            "lot": info["lot"], "qty": roll.get("length_remaining"), "unit": info["unit"], "status": info["status"],
            "warehouse_id": roll.get("warehouse_id"), "bin_code": info["bin_code"], "tersedia": not alasan,
            "alasan": alasan}


# ── Tulis draf ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def create(body: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    isi = await _normalisasi(body, entity_id)
    tgl = isi["date"]
    yymm = tgl[2:4] + tgl[5:7]   # sisipan = bulan TANGGAL DOKUMEN, pola BKK/BKM/BMM
    number = await next_doc_number(COLL, "number", f"BKL-{yymm}-", width=4, scheme="shared",
                                   at=datetime.strptime(tgl, "%Y-%m-%d"))
    doc = {"id": new_id("bkl"), "number": number, "entity_id": entity_id, **isi, "status": "draft", "issued": [],
           "parents_needing_label": [], "adaptasi": True, "error": None, "created_by": _aktor(actor),
           "created_at": now_iso(), "updated_at": now_iso(), "posted_by": None, "posted_at": None}
    await db[COLL].insert_one(dict(doc))
    return doc


async def update(issue_id: str, body: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    lama = await get(issue_id)
    if lama.get("status") != "draft":
        raise _galat(409, "BUKAN_DRAF", "Hanya draf yang bisa diubah — dokumen ini "
                                        f"{STATUS_LABEL.get(lama.get('status'), lama.get('status'))}.")
    isi = await _normalisasi(body, lama["entity_id"])
    doc = await db[COLL].find_one_and_update(
        {"id": issue_id, "status": "draft"}, {"$set": {**isi, "updated_at": now_iso(), "updated_by": _aktor(actor)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not doc:
        raise _galat(409, "BUKAN_DRAF", "Dokumen ini baru saja diposting/dibatalkan orang lain — muat ulang.")
    return doc


async def cancel(issue_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Batalkan draf. Posting tertinggal (`bisa_diambil_alih`) juga boleh: diambil alih, dikompensasi, lalu `cancelled`;
    ada roll yang sudah tercatat keluar → 409 (selesaikan dengan Posting)."""
    akhir = {"status": "cancelled", "cancelled_by": _aktor(actor), "cancelled_at": now_iso(),
             "cancel_reason": (reason or "").strip()}
    batal = {"id": issue_id, "status": "draft"}
    doc = await db[COLL].find_one_and_update(batal, {"$set": {**akhir, "updated_at": now_iso()}},
                                             projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if doc:
        return doc
    cur = await get(issue_id)
    if not dpc.bisa_diambil_alih(cur):
        raise _galat(409, "BUKAN_DRAF", "Hanya draf yang bisa dibatalkan — dokumen ini "
                                        f"{STATUS_LABEL.get(cur.get('status'), cur.get('status'))}. "
                                        f"{petunjuk_posting(cur)}".strip())
    klaimed, tok = await dpc.ambil_alih(COLL, cur, actor)
    hasil = await dpc.terlindung(_kompensasi(klaimed, tok, akhir=akhir), log=logger, tag="bkl")
    if hasil.get("diabaikan"):
        raise _galat(409, "SUDAH_DIPOSTING", "Dokumen ini baru saja diambil alih / diposting proses lain — muat ulang.")
    if hasil.get("tertahan"):
        raise _galat(409, "ROLL_SUDAH_KELUAR", hasil["pesan"])
    return await get(issue_id)


# ── Posting ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _rencana(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """PERIKSA posting tanpa tulisan apa pun (sebelum dan sesudah klaim)."""
    from services import adaptasi_service, dual_control, registration_freeze
    from services.book_date import periksa_periode_dokumen_409
    eid = doc["entity_id"]
    await adaptasi_service.wajib_aktif(eid)
    isi = await _normalisasi(doc, eid)
    if not isi["lines"]:
        raise _galat(400, "TANPA_ROLL", "Belum ada roll — pindai/pilih minimal satu roll.")
    nilai = await dual_control.periksa(AKSI_KONTROL, doc, actor, eid, pengaju=_pengaju(doc))
    if nilai["ditolak"]:
        raise HTTPException(status_code=403, detail=nilai["pesan"])
    rolls = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": [ln["roll_id"] for ln in isi["lines"]]}}, {"_id": 0})}
    for ln in isi["lines"]:
        r = rolls.get(ln["roll_id"])
        alasan = await alasan_tidak_tersedia(r, warehouse_id=isi["warehouse_id"], entity_id=eid, issue_id=doc["id"])
        if alasan:
            raise _galat(409, "ROLL_TIDAK_TERSEDIA", f"Roll {(r or {}).get('roll_no') or ln['roll_id']}: {alasan}")
    await registration_freeze.assert_rolls_movable(list(rolls.values()), "mengeluarkan Barang Keluar Manual")
    await periksa_periode_dokumen_409(eid, isi["date"], jenis=JENIS)
    return isi


async def _milik(issue_id: str) -> List[Dict[str, Any]]:
    """Roll yang dipegang dokumen ini (reservasi / sudah keluar lewat dokumen ini)."""
    return await db.inventory_rolls.find({"reserved_ref.id": issue_id, "reserved_ref.type": SOURCE},
                                         {"_id": 0}).to_list(MAKS_BARIS * 2)


async def _masih_milik(issue_id: str, tok: str) -> bool:
    return await dpc.masih_milik(COLL, issue_id, tok)


async def _detak(issue_id: str, tok: str) -> None:
    if not await _masih_milik(issue_id, tok):
        raise dpc.galat_diambil_alih()


async def _pesan_tolak_reservasi(isi: Dict[str, Any], eid: str, issue_id: str, exc: HTTPException) -> HTTPException:
    """Balapan (Review Focus 2): roll keburu dicadangkan di antara periksa dan reservasi → 409 menyebut pemegangnya."""
    ids = [ln["roll_id"] for ln in isi["lines"]]
    async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}):
        alasan = await alasan_tidak_tersedia(r, warehouse_id=isi["warehouse_id"], entity_id=eid, issue_id=issue_id)
        if alasan:
            return _galat(409, "ROLL_TIDAK_TERSEDIA", f"Roll {r.get('roll_no') or r['id']}: {alasan}")
    return exc


async def _kode_rak(warehouse_id: str) -> Dict[str, str]:
    """bin_id → kode rak dari struktur gudang (roll lama tanpa `bin_code` tetap tercatat asal raknya di mutasi)."""
    from services import placement_rules
    wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0}) or {}
    return {n["bin"]["id"]: n["bin"].get("code") or "" for n in placement_rules.flatten_nodes(wh) if n["bin"].get("id")}


async def _kerja(doc: Dict[str, Any], isi: Dict[str, Any], tok: str, pulih: bool,
                 actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import dual_control, roll_service
    from services import roll_state as rs
    from services.movement_service import record_movement
    eid, akhir = doc["entity_id"], isi["status_akhir"]
    # titik pasang kontrol dua orang (literal aksi: penjaga `test_KFT6_pengalihan` U15 mencari pemanggilnya)
    await dual_control.tolak_bila_pelaku_sama("barang_keluar_manual", doc, actor, eid, pengaju=_pengaju(doc))
    ref = {"type": SOURCE, "id": doc["id"], "number": doc["number"]}
    dipegang = await _milik(doc["id"]) if pulih else []
    if pulih and not any(r.get("status") == akhir for r in dipegang):
        # posting terputus SEBELUM roll keluar: sisa reservasi/potong dibatalkan dulu, lalu diulang dari awal
        await _urungkan(doc, tok)
        dipegang = []
    if not dipegang:
        panjang = {r["id"]: float(r.get("length_remaining") or 0) async for r in db.inventory_rolls.find(
            {"id": {"$in": [ln["roll_id"] for ln in isi["lines"]]}}, {"_id": 0, "id": 1, "length_remaining": 1})}
        # ≥ panjang roll (atau kosong) = utuh (take 0); sebagian = potong dengan presisi 4 desimal (roll BMM)
        baris = [{"roll_id": ln["roll_id"],
                  "take_qty": 0 if ln["qty"] is None or ln["qty"] >= panjang.get(ln["roll_id"], 0) - 1e-9 else ln["qty"]}
                 for ln in isi["lines"]]
        # SATU panggilan per baris: rollback bawaan `reserve_specific_rolls` (`_rollback_reserved`) melepas potongan
        # baris lain sebagai roll tersendiri tanpa menggabungkannya lagi; per baris, kegagalan baris k tidak menyentuh
        # baris sebelumnya — yang sudah dipegang dibereskan kompensasi dokumen ini (`_urungkan` menggabung potongan).
        dipegang = []
        for b in baris:
            try:
                dipegang += await roll_service.reserve_specific_rolls([b], ref, qty_places=4)
            except HTTPException as exc:
                raise await _pesan_tolak_reservasi(isi, eid, doc["id"], exc) from exc
            await _detak(doc["id"], tok)
    await _detak(doc["id"], tok)
    baris_roll = {ln["roll_id"] for ln in isi["lines"]}
    pelaku = _aktor(actor)
    kode_rak = await _kode_rak(isi["warehouse_id"])
    issued: List[Dict[str, Any]] = []
    induk: List[str] = []
    segmen: set = set()
    for r in dipegang:
        qty = round(float(r.get("length_remaining") or 0), 4)
        anak_dari = r.get("parent_roll_id") if r["id"] not in baris_roll else None
        await record_movement(
            movement_type=SOURCE, quantity=-qty, unit=r.get("unit") or "", product_id=r["product_id"],
            warehouse_id=r["warehouse_id"], owner_entity_id=r["owner_entity_id"], roll_id=r["id"],
            lot=r.get("lot") or "", lot_id=r.get("lot_id") or "", source_document=doc["number"],
            source_doc_type=SOURCE, source_doc_id=doc["id"], actor=pelaku, adaptasi=True, tanggal=isi["date"],
            from_warehouse_id=r["warehouse_id"], from_bin_id=r.get("bin_id") or "",
            from_bin_code=r.get("bin_code") or kode_rak.get(r.get("bin_id") or "", ""),
            reason=" · ".join(x for x in (isi["tujuan_label"], isi["note"]) if x),
            extra={"tujuan": isi["tujuan"], "recipient_name": isi["recipient_name"]},
            movement_id=_mov_id(doc["id"], r["id"]))
        issued.append({"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "qty": qty, "unit": r.get("unit") or "",
                       "status_akhir": akhir, "child_of": anak_dari})
        if anak_dari:
            induk.append(anak_dari)
        segmen.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
        await _detak(doc["id"], tok)
    tanda = "delivered_at" if akhir == "delivered" else "consumed_at"
    belum = [r["id"] for r in dipegang if r.get("status") != akhir]
    if belum:   # SATU transisi untuk semua roll dokumen (B-4: reserved → status akhir tujuan)
        await rs.transition(
            belum, akhir, from_="reserved", reason=f"Barang Keluar Manual {doc['number']} — {isi['tujuan_label']}",
            actor=pelaku["name"], action=SOURCE, ref=ref, extra_filter={"reserved_ref.id": doc["id"]},
            extra_set={tanda: now_iso(), "manual_issue": {"id": doc["id"], "number": doc["number"], "date": isi["date"],
                                                         "tujuan": isi["tujuan"], "tujuan_label": isi["tujuan_label"],
                                                         "recipient_name": isi["recipient_name"]},
                       **({"consumed_ref": doc["id"]} if akhir == "consumed" else {})},
            rebuild=False)
    keluar = await db.inventory_rolls.count_documents({"id": {"$in": [r["id"] for r in dipegang]},
                                                      "reserved_ref.id": doc["id"], "status": akhir})
    if keluar != len(dipegang):
        raise _galat(409, "ROLL_BERUBAH", "Sebagian roll berubah bersamaan saat dikeluarkan — muat ulang lalu posting lagi.")
    for p, w, o in sorted(segmen):
        await roll_service.rebuild_balance(p, w, o)
    return {**isi, "issued": issued, "parents_needing_label": sorted(set(induk)), "total_rolls": len(issued),
            "total_qty": round(sum(x["qty"] for x in issued), 4)}


async def post(issue_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Posting BKL lewat mesin bersama `doc_posting_claim.jalankan` (titik kontrol dua orang `barang_keluar_manual`)."""
    return await dpc.jalankan(
        coll=COLL, doc_id=issue_id, actor=actor, muat=get,
        periksa=lambda d: _rencana(d, actor),
        kerja=lambda d, isi, tok, pulih: _kerja(d, isi, tok, pulih, actor),
        kompensasi=_kompensasi, petunjuk=petunjuk_posting, kode_gagal="BKL_GAGAL_DIPOSTING",
        pesan_dibatalkan=("Posting gagal di tengah — reservasi & potongan roll dibatalkan lagi dan dokumen kembali draf. "
                          "Coba lagi; bila berulang hubungi admin."),
        log=logger, tag="bkl")


# ── Kompensasi ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def _gabung_ke_induk(anak: Dict[str, Any], issue_id: str) -> bool:
    """Batalkan potongan milik posting yang gagal: panjang anak dikembalikan ke induknya lalu anak dihapus. Hanya bila
    induk masih `available` tanpa pegangan dan anak belum tersentuh (dipegang dokumen ini, tanpa tag, tanpa mutasi lain).
    Idempoten (`merged_children` di induk); False = tidak bisa digabung (anak dibiarkan, dilepas sebagai roll sendiri)."""
    from services.roll_service import NO_LENGTH_RESERVED
    if anak.get("rfid_tag_id") or await db.inventory_movements.count_documents({"roll_id": anak["id"]}):
        return False
    L, Li = float(anak.get("length_remaining") or 0), float(anak.get("length_initial") or 0)
    prov = anak.get("weight_provenance") or {}
    cw = float(anak.get("weight_kg") or 0) if prov.get("from_roll_id") == anak.get("parent_roll_id") else 0.0
    tahap: Dict[str, Any] = {
        "length_remaining": {"$round": [{"$add": ["$length_remaining", L]}, 4]},
        "length_initial": {"$round": [{"$add": ["$length_initial", Li]}, 4]},
        "merged_children": {"$concatArrays": [{"$ifNull": ["$merged_children", []]}, [anak["id"]]]},
        "updated_at": now_iso()}
    if cw > 0:
        tahap["weight_kg"] = {"$round": [{"$add": [{"$ifNull": ["$weight_kg", 0]}, cw]}, 3]}
        tahap["weight_split_children"] = {"$filter": {"input": {"$ifNull": ["$weight_split_children", []]},
                                                      "as": "c", "cond": {"$ne": ["$$c", anak["id"]]}}}
    sudah = await db.inventory_rolls.find_one({"id": anak.get("parent_roll_id"), "merged_children": anak["id"]},
                                              {"_id": 1})
    if not sudah:
        res = await db.inventory_rolls.update_one(
            {"id": anak.get("parent_roll_id"), "status": "available", "reserved_ref": None,
             "length_reserved": NO_LENGTH_RESERVED, "active_movement": None, "merged_children": {"$ne": anak["id"]}},
            [{"$set": tahap}])
        if not res.modified_count:
            return False
    d = await db.inventory_rolls.delete_one({"id": anak["id"], "status": "reserved", "reserved_ref.id": issue_id,
                                             "rfid_tag_id": None})
    return bool(d.deleted_count)


async def _urungkan(doc: Dict[str, Any], tok: str) -> List[Dict[str, Any]]:
    """Batalkan jejak posting yang BELUM mengeluarkan roll: mutasi dokumen dihapus, potongan digabung ke induk, sisa
    reservasi dilepas. → potongan yang tidak bisa digabung (dilepas sebagai roll tersendiri)."""
    from services import roll_service
    await db.inventory_movements.delete_many({"movement_type": SOURCE, "source_doc_id": doc["id"]})
    baris_roll = {ln.get("roll_id") for ln in doc.get("lines") or []}
    gagal: List[Dict[str, Any]] = []
    segmen: set = set()
    for r in await _milik(doc["id"]):
        segmen.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
        if r["id"] in baris_roll or r.get("status") != "reserved" or r.get("parent_roll_id") not in baris_roll:
            continue
        if not await _masih_milik(doc["id"], tok):
            raise dpc.galat_diambil_alih()
        if not await _gabung_ke_induk(r, doc["id"]):
            gagal.append(r)
    await roll_service._release_rolls_by_ref_id(doc["id"])
    for p, w, o in sorted(segmen):
        await roll_service.rebuild_balance(p, w, o)
    return gagal


async def _kompensasi(doc: Dict[str, Any], tok: str, *, akhir: Dict[str, Any],
                      isi: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Batalkan posting milik token `tok` (dokumen masih `posting` dengan token itu; selain itu tidak disentuh). Roll yang
    sudah berstatus keluar → tidak dibalik: `posting_failed` + error menyebut rollnya (posting ulang menyelesaikan)."""
    if not await _masih_milik(doc["id"], tok):
        return {"diabaikan": True, "tertahan": []}
    keluar = [r for r in await _milik(doc["id"]) if r.get("status") in STATUS_KELUAR]
    if keluar:
        nos = [r.get("roll_no") or r["id"] for r in keluar]
        lagi = f" (+{len(nos) - 10} roll lain)" if len(nos) > 10 else ""
        pesan = (f"Posting terhenti sesudah roll {', '.join(nos[:10])}{lagi} tercatat keluar — status keluar tidak bisa "
                 "dibalik, jadi dokumen tidak dikembalikan ke draf. Tekan Posting lagi untuk menyelesaikan dokumen ini.")
        await dpc.tandai_tertahan(COLL, doc["id"], tok, pesan=pesan, ids=[r["id"] for r in keluar])
        return {"tertahan": nos, "pesan": pesan}
    try:
        gagal = await _urungkan(doc, tok)
    except HTTPException as exc:
        if (exc.detail or {}).get("code") == "POSTING_DIAMBIL_ALIH":
            return {"diabaikan": True, "tertahan": []}
        raise
    if gagal:
        nos = ", ".join(r.get("roll_no") or r["id"] for r in gagal[:10])
        akhir = {**akhir, "error": ((akhir.get("error") or "") + f" Potongan roll {nos} tidak bisa digabung lagi ke "
                                    "induknya (induk sudah dipakai) — kini roll tersendiri berstatus Tersedia; cetak "
                                    "labelnya atau ubah draf.").strip()}
    await dpc.tutup(COLL, doc["id"], tok, {**akhir, "issued": [], "parents_needing_label": []})
    return {"tertahan": [], "potongan_lepas": [r["id"] for r in gagal]}
