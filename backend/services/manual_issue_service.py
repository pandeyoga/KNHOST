"""ADAPTASI P1b — Barang Keluar Manual (BKL, `manual_issues`; spec
`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §5, §6.2, §6.8 B-3/B-4, §7).

Roll keluar TANPA pesanan penjualan selama mode adaptasi PT menyala. Nomor `BKL-YYMM-####` dari Penomoran Dokumen (jenis
`bkl`, sisipan = bulan tanggal dokumen; `BKM-` sudah dipakai Bukti Kas Masuk). Status: `draft` → `posting` (klaim) →
`posted`; `draft` → `cancelled`. Draf TIDAK memesan roll — baris yang rollnya sudah tidak tersedia ditandai
(`tersedia`, `alasan_tidak_tersedia`) dan posting menolaknya dengan nama dokumen pemegangnya.

Kepala: PT, gudang, tanggal, tujuan (`inventory.tujuan_keluar_manual`: kode → status akhir `delivered` / `consumed`,
keterangan wajib bila tujuannya menuntut), penerima (teks / pelanggan master), kendaraan, sopir, keterangan. Baris: roll +
qty keluar (kosong atau ≥ panjang roll = utuh; sebagian = potong lewat `reserve_specific_rolls`, roll anak keluar, induk
tetap di gudang dan labelnya perlu dicetak ulang — `parents_needing_label`).

Posting = mesin bersama `services/doc_posting_claim.py` (klaim CAS + token, detak, pengambilalihan, kompensasi
terlindung; batal = `batalkan` bersama BMM). Khusus BKL:
  * periksa (tanpa tulisan, sebelum DAN sesudah klaim): mode adaptasi (403), isi draf, kontrol dua orang
    `barang_keluar_manual` (`dual_control.periksa`; pembuat/pengubah draf ≠ pemosting bila "2", B-3), ketersediaan tiap
    roll (dipegang SO/transfer/dokumen lain → 409 menyebut nomornya; ditahan → "lepas tahan dulu"), pembekuan pendaftaran,
    periode buku. Lanjutan posting yang SUDAH mengeluarkan roll (`_lanjutan`) memakai isi tersimpan dan tidak memeriksa
    ulang ketersediaan/gudang roll baris (induk potongan boleh sudah dipakai) — hanya bisa diselesaikan;
  * kerja: `dual_control.tolak_bila_pelaku_sama` (jejak putus sendiri) → SATU `reserve_specific_rolls(semua baris,
    ref={type: "manual_issue", id, number}, qty_places=4, rollback=False)` → mutasi `manual_issue` (−qty,
    `adaptasi: True`, id tetap per roll) → SATU transisi `reserved → <status akhir>` untuk semua roll dokumen (B-4) →
    saldo segmen dibangun ulang. Lanjutan: status akhir = status roll yang sudah keluar; setiap baris wajib tercakup roll
    yang dipegang (`_pastikan_cakupan`, selain itu gagal keras tanpa posting pendek). Tag RFID: roll `delivered`
    diperlakukan SAMA dengan kirim SO (`ship_order_rolls`/POD tidak mengubah tag; gerbang U300 menilai status roll,
    keputusan gerbang untuk keluar BKL = spec §9, gerbang tidak diubah); roll `consumed` (terpakai/rusak) dicabut tagnya
    seperti roll yang habis lewat opname (`stock_count_roll_service.retire_tags_of_roll`);
  * kompensasi: roll yang SUDAH berstatus akhir tidak dibalik (transisi terminal tidak mundur) → `posting_failed`,
    posting ulang menyelesaikan; selain itu mutasi dokumen dihapus, potongan digabung kembali ke induknya (`_gabung_ke_induk`
    — kebalikan tanpa mutasi dari potong tanpa mutasi; `_rollback_reserved`/`_release_rolls_by_ref_id` hanya melepas,
    potongan jadi roll tersendiri), sisa reservasi dilepas (`_release_rolls_by_ref_id`), dokumen kembali `draft` + `error`
    (potongan yang tidak bisa digabung disebut).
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
from services import harga_roll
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
    if st in ("hold", "blocked"):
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
    if rs.ditahan(roll):
        return "Roll sedang ditahan — lepas tahan dulu."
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
    ship_to: Dict[str, Any] = {}
    if cust_id:
        c = await db.customers.find_one({"id": cust_id}, {"_id": 0, "id": 1, "name": 1, "entity_id": 1, "addresses": 1,
                                                          "pic_name": 1, "phone": 1, "contacts": 1})
        if not c or c.get("entity_id") not in (None, "", "all", entity_id):
            raise _galat(400, "PELANGGAN_TIDAK_ADA", "Pelanggan tidak ditemukan untuk PT ini — pilih dari daftar atau "
                                                     "ketik nama penerima saja.")
        penerima = penerima or c.get("name") or ""
        from services.alamat_cetak import potret_alamat
        ship_to = potret_alamat(None, c)   # potret alamat utama → surat jalan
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
            "ship_to": ship_to, "vehicle": str(body.get("vehicle") or "").strip(), "driver": str(body.get("driver") or "").strip(),
            "note": note, "lines": lines, "line_count": len(lines)}


# ── Baca ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def get(issue_id: str) -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": issue_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Barang Keluar Manual tidak ditemukan")
    return doc


#: Panduan admin untuk BKL yang macet (baris dilepas, mode dimatikan / periode ditutup sesudah roll keluar).
PANDUAN_MACET = "docs/operasional/MODE_ADAPTASI.md › BKL macet"


def petunjuk_posting(doc: Dict[str, Any]) -> str:
    """Keadaan `posting` yang terbaca manusia. Lanjutan yang TERBLOKIR (`posting_blocked`, baris yang rollnya dilepas
    proses lain) tidak selesai dengan Posting ulang → petunjuknya menyuruh menghubungi admin dengan nomor rollnya."""
    blok = (doc.get("posting_blocked") or {}) if doc.get("status") == "posting" else {}
    if blok.get("code") == "BARIS_TIDAK_DIPEGANG":
        return (f"Posting terhenti: roll {', '.join(blok.get('rolls') or []) or '-'} tidak lagi dipegang dokumen ini "
                "(dilepas proses lain sesudah sebagian roll keluar). Posting ulang tidak menyelesaikannya dan dokumen "
                f"tidak bisa dibatalkan — hubungi admin gudang dengan nomor roll itu (panduan: {PANDUAN_MACET}).")
    return dpc.petunjuk_posting(doc, sebab_tertahan="sebagian roll sudah tercatat keluar",
                                ulang="roll yang sudah keluar tidak dikeluarkan dua kali")


def _kepala(doc: Dict[str, Any], gudang: Dict[str, str]) -> Dict[str, Any]:
    out = dict(doc)
    out["status_label"] = STATUS_LABEL.get(doc.get("status") or "", doc.get("status") or "")
    out["petunjuk"] = PETUNJUK
    out["petunjuk_posting"] = petunjuk_posting(doc)
    out["warehouse_name"] = gudang.get(doc.get("warehouse_id") or "", "")
    return out


async def tampil_daftar(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    gudang = await dpc.nama_gudang(r.get("warehouse_id") for r in rows)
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
    out = _kepala(doc, await dpc.nama_gudang([doc.get("warehouse_id")]))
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
    out["peringatan_lot"] = ((await aturan_lot(doc.get("entity_id") or "", doc.get("customer_id") or "", ids))["pesan"]
                             if doc.get("status") == "draft" else "")
    return out


async def roll_lookup(code: str, *, entity_ids: List[str], warehouse_ids: Optional[List[str]] = None,
                      warehouse_id: str = "") -> Dict[str, Any]:
    """Kode pindai/ketik (nomor roll = isi QR label, EPC tag hidup, atau id) → roll + `tersedia` / `alasan`.
    `entity_ids` = PT yang dicari: PT aktif, atau — tampilan "Semua PT" — semua PT penugasan pengguna (tinjauan 1;
    ketersediaan dinilai terhadap PT pemilik roll itu). Roll di luar PT itu atau lokasi kerja → 404 (tidak dibocorkan)."""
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
    if not roll or not roll.get("owner_entity_id") or roll.get("owner_entity_id") not in set(entity_ids or ()) or \
            (warehouse_ids is not None and roll.get("warehouse_id") not in warehouse_ids):
        di = "PT yang bisa Anda akses" if len(entity_ids or ()) > 1 else "PT ini"
        raise HTTPException(status_code=404, detail=f"Roll '{kode}' tidak ditemukan di {di}.")
    info = (await _info_roll([roll]))[roll["id"]]
    alasan = await alasan_tidak_tersedia(roll, warehouse_id=warehouse_id, entity_id=roll["owner_entity_id"])
    return {"roll_id": roll["id"], "roll_no": info["roll_no"], "product_name": info["product_name"], "sku": info["sku"],
            "lot": info["lot"], "qty": roll.get("length_remaining"), "unit": info["unit"], "status": info["status"],
            "warehouse_id": roll.get("warehouse_id"), "bin_code": info["bin_code"],
            "owner_entity_id": roll["owner_entity_id"], "tersedia": not alasan, "alasan": alasan}


# ── Tulis draf ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def create(body: Dict[str, Any], actor: Dict[str, Any], entity_id: str,
                 asal: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Buat draf. `asal` (C5-BKL) = penanda saluran pembuat, mis. `{"channel": "c5", "client_ref": "<alat>:<kunci>"}`
    dari `handheld_manual_issue` — disimpan apa adanya di dokumen (kirim ulang C5 memakai draf yang sama)."""
    isi = await _normalisasi(body, entity_id)
    tgl = isi["date"]
    yymm = tgl[2:4] + tgl[5:7]   # sisipan = bulan TANGGAL DOKUMEN, pola BKK/BKM/BMM
    # tinjauan akhir m3 — PT dokumen ikut: pilihan per PT di Penomoran Dokumen berlaku (tanpa pilihan = deret bersama)
    number = await next_doc_number(COLL, "number", f"BKL-{yymm}-", width=4, entity_id=entity_id, scheme="shared",
                                   at=datetime.strptime(tgl, "%Y-%m-%d"))
    doc = {"id": new_id("bkl"), "number": number, "entity_id": entity_id, **isi, "status": "draft", "issued": [],
           "parents_needing_label": [], "adaptasi": True, "error": None, "created_by": _aktor(actor),
           "created_at": now_iso(), "updated_at": now_iso(), "posted_by": None, "posted_at": None,
           **{k: v for k, v in (asal or {}).items() if k in ("channel", "client_ref", "device_code")}}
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
    ada roll yang sudah tercatat keluar → 409 `ROLL_SUDAH_KELUAR` (selesaikan dengan Posting). Alur bersama BMM:
    `doc_posting_claim.batalkan`."""
    return await dpc.batalkan(coll=COLL, doc_id=issue_id, reason=reason, actor=actor, muat=get,
                              kompensasi=_kompensasi, petunjuk=petunjuk_posting, kode_tertahan="ROLL_SUDAH_KELUAR",
                              log=logger, tag="bkl")


# ── Posting ──────────────────────────────────────────────────────────────────────────────────────────────────────────
#: Kepala dokumen yang dipakai posting. Lanjutan posting yang sudah mengeluarkan roll memakai nilai TERSIMPAN ini (sudah
#: diperiksa saat posting dimulai), bukan pengaturan / keadaan roll sekarang.
_KUNCI_ISI = ("warehouse_id", "date", "tujuan", "tujuan_label", "recipient_name", "customer_id", "ship_to", "vehicle",
              "driver", "note")


async def _milik(issue_id: str) -> List[Dict[str, Any]]:
    """Roll yang dipegang dokumen ini (reservasi / sudah keluar lewat dokumen ini)."""
    return await db.inventory_rolls.find({"reserved_ref.id": issue_id, "reserved_ref.type": SOURCE},
                                         {"_id": 0}).to_list(MAKS_BARIS * 2)


async def _lanjutan(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Posting yang SUDAH mengeluarkan roll (dokumen `posting`, ada roll dokumen ini berstatus keluar — tidak bisa
    dibalik, hanya bisa diselesaikan) → `{"dipegang": roll dokumen ini, "akhir": status keluar roll itu}`; selain itu
    None. Status akhir diambil dari roll yang SUDAH keluar, bukan dari pengaturan tujuan sekarang (tinjauan 1 temuan 5:
    tujuan yang diubah sesudahnya tidak boleh membuat lanjutan menganggap belum ada roll keluar lalu menghapus mutasinya)."""
    if doc.get("status") != "posting":
        return None
    dipegang = await _milik(doc["id"])
    keluar = [r for r in dipegang if r.get("status") in STATUS_KELUAR]
    if not keluar:
        return None
    return {"dipegang": dipegang, "akhir": keluar[0]["status"]}


def _isi_tersimpan(doc: Dict[str, Any], akhir: str) -> Dict[str, Any]:
    lines = [{"line_id": ln.get("line_id"), "roll_id": ln.get("roll_id"), "qty": ln.get("qty")}
             for ln in doc.get("lines") or []]
    return {**{k: doc.get(k) or "" for k in _KUNCI_ISI}, "status_akhir": akhir, "lines": lines,
            "line_count": len(lines)}


async def _peringatan_versi(roll_ids: List[str]) -> str:
    """VP-3 — barang keluar ke pelanggan yang memuat dua versi warna yang sama: diingatkan. Persetujuan tokonya dicatat di pesanan; dokumen ini tidak
    punya pesanan."""
    from services import versi_warna
    ids = await db.inventory_rolls.distinct("product_id", {"id": {"$in": roll_ids}}) if len(roll_ids) > 1 else []
    kel = versi_warna.campuran([{"product_id": p} for p in ids], await db.products.find({"id": {"$in": ids}}, {"_id": 0}).to_list(None)) if len(ids) > 1 else {}
    return "" if not kel else (f"{'; '.join(g.nama for g in kel.values())}: dokumen ini memuat lebih dari satu versi warna, warnanya bisa sedikit beda. "
                               "Pastikan toko sudah setuju.")


async def aturan_lot(entity_id: str, customer_id: str, roll_ids: List[str]) -> Dict[str, Any]:
    """G1-D — aturan lot toko (`customers.lot_policy`) untuk barang keluar ke pelanggan: satu dokumen = satu kiriman. Barang
    yang sama dari lebih dari satu lot → {"pesan", "tolak"}: toko wajib satu lot = ditolak, toko yang mengutamakan satu lot
    = diperingatkan. Tanpa pelanggan, atau toko boleh campur → pesan kosong."""
    from services.config_service import get_allocation_policy
    from services.field_visibility import pelaku_boleh_lihat
    from services.roll_service import kelompok_lot, wajib_satu_lot
    kosong = {"pesan": await _peringatan_versi(roll_ids) if customer_id else "", "tolak": False}   # VP-3
    toko = await db.customers.find_one({"id": customer_id}, {"_id": 0}) if customer_id and len(roll_ids) > 1 else None
    if not toko:
        return kosong
    aturan = await get_allocation_policy(entity_id, toko)
    wajib = wajib_satu_lot(aturan)
    if not wajib and aturan.get("lot_mode") != "prefer_single":
        return kosong
    per: Dict[str, List[str]] = {}
    async for r in db.inventory_rolls.find({"id": {"$in": roll_ids}}, {"_id": 0, "product_id": 1, "lot": 1, "dye_lot": 1}):
        per.setdefault(r.get("product_id") or "", []).append(kelompok_lot(r, aturan))
    campur = {pid: list(dict.fromkeys(x)) for pid, x in per.items() if len(set(x)) > 1}
    if not campur:
        return kosong
    versi = f" {kosong['pesan']}" if kosong["pesan"] else ""
    nama = {p["id"]: p.get("name") or p["id"] async for p in db.products.find({"id": {"$in": list(campur)}}, {"_id": 0, "id": 1, "name": 1})}
    sebut = await pelaku_boleh_lihat("lot")
    barang = "; ".join(f"{nama.get(pid, pid)}{' (' + ', '.join(lots) + ')' if sebut else ''}"
                       for pid, lots in campur.items())
    if wajib:
        return {"tolak": True, "pesan": f"{toko.get('name') or 'Toko ini'} wajib satu lot per kiriman, sedangkan barang ini "
                                        f"diambil dari lot berbeda: {barang}. Buat dokumen terpisah untuk tiap lot."}
    return {"tolak": False, "pesan": f"{toko.get('name') or 'Toko ini'} mengutamakan satu lot, sedangkan barang ini diambil dari "
                                     f"lot berbeda: {barang}. Pastikan toko sudah tahu.{versi}"}


async def _rencana(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """PERIKSA posting tanpa tulisan apa pun (sebelum dan sesudah klaim).

    Lanjutan posting yang sudah mengeluarkan roll (`_lanjutan`) hanya bisa DISELESAIKAN: baris & tujuan = isi dokumen
    yang tersimpan, dan ketersediaan / gudang / pembekuan roll baris TIDAK diperiksa ulang — roll baris sebagian (induk
    potongan) bukan milik dokumen ini lagi dan boleh sudah dicadangkan, dipindah, atau dipakai (tinjauan 1 temuan 2:
    dulu 409 di sini + batal 409 `ROLL_SUDAH_KELUAR` = dokumen macet `posting` selamanya). Kecocokan baris ↔ roll yang
    dipegang dinilai `_kerja` (`_pastikan_cakupan`, temuan 6). Mode adaptasi, kontrol dua orang, dan periode tetap
    diperiksa."""
    from services import adaptasi_service, dual_control, registration_freeze
    from services.book_date import periksa_periode_dokumen_409
    eid = doc["entity_id"]
    await adaptasi_service.wajib_aktif(eid)
    lanjut = await _lanjutan(doc)
    if lanjut:
        isi = _isi_tersimpan(doc, lanjut["akhir"])
    else:
        isi = await _normalisasi(doc, eid)
        if not isi["lines"]:
            raise _galat(400, "TANPA_ROLL", "Belum ada roll — pindai/pilih minimal satu roll.")
    nilai = await dual_control.periksa(AKSI_KONTROL, doc, actor, eid, pengaju=_pengaju(doc))
    if nilai["ditolak"]:
        raise HTTPException(status_code=403, detail=nilai["pesan"])
    if not lanjut:
        rolls = {r["id"]: r async for r in db.inventory_rolls.find(
            {"id": {"$in": [ln["roll_id"] for ln in isi["lines"]]}}, {"_id": 0})}
        for ln in isi["lines"]:
            r = rolls.get(ln["roll_id"])
            alasan = await alasan_tidak_tersedia(r, warehouse_id=isi["warehouse_id"], entity_id=eid,
                                                 issue_id=doc["id"])
            if alasan:
                raise _galat(409, "ROLL_TIDAK_TERSEDIA", f"Roll {(r or {}).get('roll_no') or ln['roll_id']}: {alasan}")
        lot = await aturan_lot(eid, isi["customer_id"], list(rolls))
        if lot["tolak"]:
            raise _galat(409, "LOT_CAMPUR", lot["pesan"])
        await registration_freeze.assert_rolls_movable(list(rolls.values()), "mengeluarkan Barang Keluar Manual")
    await periksa_periode_dokumen_409(eid, isi["date"], jenis=JENIS)
    return isi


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


def _cakupan(lines: List[Dict[str, Any]], dipegang: List[Dict[str, Any]]):
    """Baris → roll yang dipegang dokumen ini untuknya: roll baris itu sendiri (keluar utuh) atau SATU potongannya
    (keluar sebagian). → (tercakup {line_id: roll}, baris tanpa / dengan lebih dari satu roll, roll dipegang tanpa baris)."""
    baris_roll = {ln["roll_id"] for ln in lines}
    per_id = {r["id"]: r for r in dipegang}
    anak: Dict[str, List[Dict[str, Any]]] = {}
    for r in dipegang:
        if r["id"] not in baris_roll and r.get("parent_roll_id") in baris_roll:
            anak.setdefault(r["parent_roll_id"], []).append(r)
    tercakup: Dict[str, Dict[str, Any]] = {}
    salah: List[Dict[str, Any]] = []
    for ln in lines:
        calon = ([per_id[ln["roll_id"]]] if ln["roll_id"] in per_id else []) + anak.get(ln["roll_id"], [])
        if len(calon) == 1:
            tercakup[ln["line_id"]] = calon[0]
        else:
            salah.append(ln)
    dipakai = {r["id"] for r in tercakup.values()}
    return tercakup, salah, [r for r in dipegang if r["id"] not in dipakai]


async def _pastikan_cakupan(doc: Dict[str, Any], isi: Dict[str, Any],
                            dipegang: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tinjauan 1 temuan 6 — lanjutan wajib menemukan TEPAT satu roll yang dipegang dokumen ini untuk SETIAP baris → roll
    itu urut baris. Ada baris yang rollnya dilepas proses lain → GAGAL KERAS (409 `BARIS_TIDAK_DIPEGANG`): tidak ada
    posting pendek, dan mutasi dokumen ini untuk roll yang TIDAK lagi dipegang dihapus (roll itu tidak keluar lewat
    dokumen ini; mutasinya yatim dari percobaan yang terputus) supaya Σ mutasi = Σ fisik. Dipanggil di bawah token."""
    tercakup, salah, lebih = _cakupan(isi["lines"], dipegang)
    if not salah and not lebih:
        return [tercakup[ln["line_id"]] for ln in isi["lines"]]
    await db.inventory_movements.delete_many({"movement_type": SOURCE, "source_doc_id": doc["id"],
                                              "roll_id": {"$nin": [r["id"] for r in dipegang]}})
    ids = [ln["roll_id"] for ln in salah]
    nomor = {r["id"]: r.get("roll_no") or r["id"] async for r in db.inventory_rolls.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1})} if ids else {}
    nos = [nomor.get(i, i) for i in ids] + [r.get("roll_no") or r["id"] for r in lebih]
    lagi = f" (+{len(nos) - 10} roll lain)" if len(nos) > 10 else ""
    isi["_blokir"] = {"code": "BARIS_TIDAK_DIPEGANG", "rolls": nos[:50]}   # → `posting_blocked` (petunjuk layar)
    raise _galat(409, "BARIS_TIDAK_DIPEGANG",
                 f"Posting tidak bisa diselesaikan: roll {', '.join(nos[:10])}{lagi} tidak lagi dipegang dokumen ini "
                 "(dilepas proses lain sesudah sebagian roll keluar). Dokumen tidak diposting sebagian — hubungi admin "
                 f"gudang untuk memeriksa roll itu (panduan: {PANDUAN_MACET}).")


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
    eid = doc["entity_id"]
    # titik pasang kontrol dua orang (literal aksi: penjaga `test_KFT6_pengalihan` U15 mencari pemanggilnya)
    await dual_control.tolak_bila_pelaku_sama("barang_keluar_manual", doc, actor, eid, pengaju=_pengaju(doc))
    ref = {"type": SOURCE, "id": doc["id"], "number": doc["number"]}
    lanjut = await _lanjutan(doc) if pulih else None
    if lanjut:
        # sebagian roll SUDAH keluar: diselesaikan maju dengan status keluar roll itu; setiap baris wajib tercakup
        akhir = lanjut["akhir"]
        try:
            dipegang = await _pastikan_cakupan(doc, isi, lanjut["dipegang"])
        except HTTPException as exc:
            isi["_gagal_keras"] = dpc.pesan_galat(exc)   # kompensasi menulis sebab ini, bukan "Tekan Posting lagi"
            raise
    else:
        if pulih:   # posting terputus SEBELUM roll keluar: sisa reservasi/potong dibatalkan dulu, lalu diulang dari awal
            await _urungkan(doc, tok)
        akhir = isi["status_akhir"]
        panjang = {r["id"]: float(r.get("length_remaining") or 0) async for r in db.inventory_rolls.find(
            {"id": {"$in": [ln["roll_id"] for ln in isi["lines"]]}}, {"_id": 0, "id": 1, "length_remaining": 1})}
        # ≥ panjang roll (atau kosong) = utuh (take 0); sebagian = potong dengan presisi 4 desimal (roll BMM)
        baris = [{"roll_id": ln["roll_id"],
                  "take_qty": 0 if ln["qty"] is None or ln["qty"] >= panjang.get(ln["roll_id"], 0) - 1e-9 else ln["qty"]}
                 for ln in isi["lines"]]
        # Tinjauan 1 temuan 9 — SATU panggilan untuk semua baris: saldo segmen dibangun ulang per segmen, bukan per
        # baris. `rollback=False`: baris ke-k kalah → jejak baris sebelumnya TETAP dipegang dokumen ini dan dibereskan
        # kompensasi dokumen (`_urungkan` menggabung potongan ke induknya); `_rollback_reserved` bawaan akan melepas
        # potongan sebagai roll tersendiri.
        try:
            dipegang = await roll_service.reserve_specific_rolls(baris, ref, qty_places=4, rollback=False)
        except HTTPException as exc:
            raise await _pesan_tolak_reservasi(isi, eid, doc["id"], exc) from exc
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
    belum = [r["id"] for r in dipegang if r.get("status") not in STATUS_KELUAR]
    if belum:   # SATU transisi untuk semua roll dokumen yang belum keluar (B-4: reserved → status akhir tujuan)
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
    if akhir == "consumed":
        # Tinjauan 1 temuan 7 — roll yang habis TERPAKAI (pemakaian internal / rusak) tidak kembali ke rak: tagnya dicabut
        # seperti roll yang habis lewat opname. `delivered` mengikuti kirim SO (`ship_order_rolls`/POD: tag tetap pada
        # roll, gerbang U300 menilai status roll). Idempoten (hanya tag hidup) — aman diulang saat lanjutan.
        from services.stock_count_roll_service import retire_tags_of_roll
        for r in dipegang:
            await retire_tags_of_roll(r["id"], f"Barang Keluar Manual {doc['number']} — {isi['tujuan_label']}")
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
    """Batalkan SATU potongan milik posting yang gagal sebelum roll keluar: anak dihapus, panjang (dan berat perkiraan)
    kembali ke induk. → True = tergabung; False = tidak bisa digabung (anak dibiarkan → dilepas sebagai roll tersendiri).

    Ini kebalikan TANPA MUTASI yang DISENGAJA dari potong TANPA MUTASI: CUT `reserve_specific_rolls` menulis induk − q dan
    anak q tanpa baris mutasi (keduanya fisik di gudang, Σ panjang tetap); gabung menulis anak dihapus dan induk + q, juga
    tanpa mutasi → Σ panjang dan Σ mutasi = Σ fisik tetap. Mutasi `manual_issue` anak sudah dihapus `_urungkan` lebih dulu.

    Urutan aman (tinjauan 1 temuan 4):
      1. anak DIPEGANG lebih dulu lewat CAS — masih `reserved` milik dokumen ini, anak induk ini, tanpa tag, belum
         dipegang penggabung lain (`merge_into`). Anak yang punya baris `rfid_tags` apa pun (mis. `pending_print` dari
         tugas cetak) atau mutasi lain tidak digabung (menghapusnya meninggalkan tag/mutasi yatim);
      2. induk ditambah — CAS induk `available` tanpa pegangan, idempoten per anak (`merged_children`); berat, ukuran kg
         kedua, `weight_split_children`, dan `weight_estimated` dikembalikan bila induk dikurangi untuk anak ini. Induk
         sudah dipakai → pegangan anak dilepas, tidak ada yang berubah;
      3. anak dihapus (hanya yang dipegang langkah 1). Proses mati di antara 2 dan 3: diulang → induk sudah memuat anak →
         tinggal hapus."""
    from services.roll_service import NO_LENGTH_RESERVED
    induk_id = anak.get("parent_roll_id")
    if not induk_id:
        return False
    if await db.inventory_rolls.find_one({"id": induk_id, "merged_children": anak["id"]}, {"_id": 1}):
        await db.inventory_rolls.delete_one({"id": anak["id"], "merge_into": induk_id})
        return True
    if await db.rfid_tags.find_one({"roll_id": anak["id"]}, {"_id": 1}) or \
            await db.inventory_movements.find_one({"roll_id": anak["id"]}, {"_id": 1}):
        await _lepas_pegangan(anak["id"], induk_id)   # pegangan sisa percobaan terputus tidak terbawa (tinjauan 2)
        return False
    pegang = await db.inventory_rolls.find_one_and_update(
        {"id": anak["id"], "status": "reserved", "reserved_ref.id": issue_id, "parent_roll_id": induk_id,
         "rfid_tag_id": None, "merge_into": {"$in": [None, induk_id]}},
        {"$set": {"merge_into": induk_id, "updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not pegang:
        await _lepas_pegangan(anak["id"], induk_id)
        return False
    L, Li = float(pegang.get("length_remaining") or 0), float(pegang.get("length_initial") or 0)
    saring: Dict[str, Any] = {"id": induk_id, "status": "available", "reserved_ref": None,
                              "length_reserved": NO_LENGTH_RESERVED, "active_movement": None,
                              "merged_children": {"$ne": anak["id"]},
                              **harga_roll.syarat(pegang)}   # GUDANG-1 — beda harga: dilepas sebagai roll tersendiri, nilainya tetap
    tahap: Dict[str, Any] = {
        "length_remaining": {"$round": [{"$add": ["$length_remaining", L]}, 4]},
        "length_initial": {"$round": [{"$add": ["$length_initial", Li]}, 4]},
        "merged_children": {"$concatArrays": [{"$ifNull": ["$merged_children", []]}, [anak["id"]]]},
        "updated_at": now_iso()}
    prov = pegang.get("weight_provenance") or {}
    cw = float(pegang.get("weight_kg") or 0) if prov.get("from_roll_id") == induk_id else 0.0
    ind = await db.inventory_rolls.find_one({"id": induk_id}, {"_id": 0, "secondary_measures": 1,
                                                                "weight_split_children": 1}) or {}
    if cw > 0 and anak["id"] in (ind.get("weight_split_children") or []):
        # kebalikan `roll_service.apply_parent_split_weight` untuk anak ini
        sisa = {"$filter": {"input": {"$ifNull": ["$weight_split_children", []]}, "as": "c",
                            "cond": {"$ne": ["$$c", anak["id"]]}}}
        saring["weight_split_children"] = anak["id"]
        tahap["weight_kg"] = {"$round": [{"$add": [{"$ifNull": ["$weight_kg", 0]}, cw]}, 3]}
        tahap["weight_split_children"] = sisa
        tahap["weight_estimated"] = {"$gt": [{"$size": sisa}, 0]}
        if isinstance(ind.get("secondary_measures"), dict) and "kg" in ind["secondary_measures"]:
            tahap["secondary_measures.kg"] = {"$round": [{"$add": [{"$ifNull": ["$secondary_measures.kg", 0]}, cw]}, 3]}
    res = await db.inventory_rolls.update_one(saring, [{"$set": tahap}])
    if not res.modified_count:
        await _lepas_pegangan(anak["id"], induk_id)
        return False
    d = await db.inventory_rolls.delete_one({"id": anak["id"], "merge_into": induk_id})
    if not d.deleted_count:   # tidak terjadi: hanya langkah 1 yang memasang `merge_into`
        logger.error("[bkl] potongan %s sudah digabung ke induk %s tetapi tidak terhapus", anak["id"], induk_id)
    return bool(d.deleted_count)


async def _lepas_pegangan(anak_id: str, induk_id: str) -> None:
    """Cabut `merge_into` milik penggabung ini (gabung batal): potongan yang dilepas sebagai roll tersendiri tidak
    membawa pegangan basi."""
    await db.inventory_rolls.update_one({"id": anak_id, "merge_into": induk_id}, {"$unset": {"merge_into": ""}})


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
    sudah berstatus keluar → tidak dibalik: `posting_failed` + error menyebut rollnya (posting ulang menyelesaikan;
    lanjutan yang gagal keras — `_pastikan_cakupan` — menulis sebabnya sebagai error)."""
    if not await _masih_milik(doc["id"], tok):
        return {"diabaikan": True, "tertahan": []}
    keluar = [r for r in await _milik(doc["id"]) if r.get("status") in STATUS_KELUAR]
    if keluar:
        nos = [r.get("roll_no") or r["id"] for r in keluar]
        daftar = ", ".join(nos[:10]) + (f" (+{len(nos) - 10} roll lain)" if len(nos) > 10 else "")
        keras = (isi or {}).get("_gagal_keras")
        if keras:
            pesan = f"Roll {daftar} sudah tercatat keluar dan tidak dibalik."
            await dpc.tandai_tertahan(COLL, doc["id"], tok, pesan=f"{keras} {pesan}", ids=[r["id"] for r in keluar],
                                      blokir=(isi or {}).get("_blokir"))
        else:
            pesan = (f"Posting terhenti sesudah roll {daftar} tercatat keluar — status keluar tidak bisa dibalik, jadi "
                     "dokumen tidak dikembalikan ke draf. Tekan Posting lagi untuk menyelesaikan dokumen ini.")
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
