"""G5-C (KK-1, permintaan pemilik N14; keputusan O7-1, O7-5) — **klaim reimbursement karyawan tanpa uang muka**
(`reimbursement_claims`, nomor `RMB-` per PT): uang karyawan keluar dulu → klaim berbukti → disetujui → hutang ke
karyawan → dibayar Finance (kas) atau lewat slip gaji (Tugas 4), dipilih per klaim.

Rancangan: `docs/superpowers/plans/2026-11-29-g5-c-kas-kecil-bkk.md` (Tugas 3–4); audit sumber
`docs/audit/permintaan-pemilik-2026-11-29/14_keuangan_rekon_aset_kas_gaji.md` §3.2, §3.7 KK-1, §3.8.

* **Isi:** karyawan (pengguna pembuat, atau karyawan HR aktif PT), baris `{tanggal, category, uraian, amount}` berkategori
  master LPJ (O7-1), cara bayar (`finance` | `slip_gaji`, O7-5; pilihan yang boleh = `kas.reimbursement_cara_bayar`),
  bukti (`kas.reimbursement_lampiran`).
* **Alur:** `draf` → `ajukan` (`diajukan`, potret kontrol dua orang `kontrol.reimbursement`) → `setujui` (izin
  `reimbursement.approve` + Aturan Persetujuan `reimbursement`) → jurnal pengakuan lewat pintu tahan-gagal
  `post_durable(gl_service.post_reimbursement_claim)`: Dr beban per kategori (akun kategori PT, sama dengan LPJ) / Cr
  hutang reimburse (pemetaan `kas_bank.hutang_reimburse`) → `hutang.status = open`. Jurnal gagal → `gl_status` failed
  (Keuangan › Posting Gagal › Klaim reimbursement; ulang = `repost`). `tolak` beralasan; `batal` draf/diajukan.
* **Bayar Finance:** kas keluar `create_cash(ref_type="reimbursement_claim", contra_account_code=<hutang reimburse PT>)`
  Dr hutang / Cr kas → `hutang.status = paid`. Kas tercatat tetapi jurnal kasnya gagal → tetap `paid` (uang sudah
  keluar), jurnal kas diulang di Posting Gagal › Transaksi Kas.
* **Lewat slip gaji (Tugas 4, O7-5):** disetujui → SATU masukan gaji disahkan (`hr_pay_inputs.enqueue_input`, kunci
  `reimbursement:<id>`) ke komponen gaji PT yang akunnya = hutang reimburse (`komponen_gaji`; dibuat HR — tidak ditebak:
  tidak ada / ganda / kena pajak → 409) → `hutang.status = lewat_gaji`. Jurnal gaji mendebit hutang reimburse (komponen
  berakun, `gl_service.payroll_journal_lines`) → beban tidak dua kali. Status masukan dibaca (`status_gaji`).
* **Anulir** (izin `reimbursement.void`) selama hutang belum dibayar: masukan gaji dibatalkan lebih dulu (ditolak bila
  sudah dipakai penggajian yang diajukan), lalu jurnal pengakuan dibalik (`reverse_document`).
* **PERIKSA tanpa tulisan** sebelum setiap efek: periode tanggal jurnal (tanggal pengeluaran terakhir), akun kategori
  aktif/beban/bukan akun kontrol (H4, P9, P10), akun hutang reimburse aktif, anggaran akun & kategori.
* **Cakupan baca:** pemegang `reimbursement.approve` / `pay` / `void` melihat semua klaim PT; selain itu hanya klaim yang
  ia buat atau atas namanya.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, next_doc_number, now_iso, safe_doc
from db import db

logger = logging.getLogger(__name__)

COLL = "reimbursement_claims"
SOURCE_TYPE = "reimbursement_claim"   # jurnal pengakuan & rujukan kas bayar
AKSI = "reimbursement"
DRAF, DIAJUKAN, DISETUJUI, DITOLAK, DIBATALKAN, DIANULIR = (
    "draf", "diajukan", "disetujui", "ditolak", "dibatalkan", "dianulir")
STATUS_LABEL = {DRAF: "Draf", DIAJUKAN: "Diajukan", DISETUJUI: "Disetujui", DITOLAK: "Ditolak",
                DIBATALKAN: "Dibatalkan", DIANULIR: "Dianulir"}
HUTANG_LABEL = {"open": "Belum dibayar", "paid": "Dibayar", "lewat_gaji": "Dibayar lewat slip gaji",
                "batal": "Dibatalkan"}
CARA_BAYAR = ("finance", "slip_gaji")
CARA_LABEL = {"finance": "Dibayar Finance", "slip_gaji": "Lewat slip gaji"}
K_CARA_BAYAR = "kas.reimbursement_cara_bayar"
K_LAMPIRAN = "kas.reimbursement_lampiran"
ALASAN_MIN = 5
EPS = 0.005
MAKS_BARIS = 50
IZIN_LIHAT_SEMUA = (("reimbursement", "approve"), ("reimbursement", "pay"), ("reimbursement", "void"))

PESAN_TIDAK_ADA = "Klaim reimbursement tidak ditemukan."
PESAN_BARIS = "Isi minimal satu baris pengeluaran (tanggal, kategori, uraian, nominal)."
PESAN_BARIS_MAKS = f"Satu klaim paling banyak {MAKS_BARIS} baris pengeluaran."
PESAN_NOMINAL = "Nominal tiap baris pengeluaran harus lebih dari 0."
PESAN_URAIAN = "Uraian tiap baris pengeluaran wajib diisi (minimal 3 huruf)."
PESAN_CARA = "Pilih cara bayar: dibayar Finance atau lewat slip gaji."
PESAN_CARA_TUTUP = "Cara bayar {cara} tidak dipakai di {pt}. Pilih cara bayar yang tersedia."
PESAN_KARYAWAN_JENIS = "Klaim atas nama pembuat sendiri atau karyawan PT ini."
PESAN_KARYAWAN_PENGGUNA = "Klaim atas nama pengguna hanya untuk pembuatnya sendiri. Untuk orang lain, pilih karyawan."
PESAN_KARYAWAN_KOSONG = "Pilih karyawan yang mengeluarkan uang."
PESAN_KARYAWAN_TIDAK_ADA = "Karyawan tidak ditemukan."
PESAN_LAMPIRAN = "Lampirkan foto nota atau bukti pengeluaran sebelum klaim ini diajukan."
PESAN_ALASAN = f"Alasan wajib diisi (minimal {ALASAN_MIN} huruf)."
PESAN_ORANG_KEDUA = ("Klaim reimbursement ini harus disetujui orang lain: Anda yang mengajukannya. Minta orang lain yang "
                     "berizin menyetujui reimbursement. Admin dapat mengubah aturan ini di Pengaturan › Persetujuan › "
                     "Kontrol dua orang.")
PESAN_TOLAK_SENDIRI = "Klaim ini Anda ajukan sendiri, jadi tidak bisa Anda tolak. Pakai Batal bila tidak jadi."
PESAN_BUKAN_PENGAJU = "Hanya pembuat klaim ini atau pemegang akses membatalkan reimbursement yang bisa {aksi}."
PESAN_HUTANG_AKUN = ("Akun hutang reimburse karyawan {kode} di Pemetaan Akun {pt} tidak aktif atau tidak bisa diposting. "
                     "Perbaiki pemetaannya dulu.")


def _galat(status: int, pesan: str) -> HTTPException:
    return HTTPException(status_code=status, detail=pesan)


def _f(x: Any) -> float:
    try:
        return round(float(x or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _nomor(doc: Dict[str, Any]) -> str:
    return doc.get("number") or "klaim ini"


def _jejak(aksi: str, actor: Dict[str, Any], catatan: str = "") -> Dict[str, Any]:
    return {"aksi": aksi, "oleh": (actor or {}).get("name") or "", "oleh_id": (actor or {}).get("id") or "",
            "pada": now_iso(), "catatan": catatan}


def pengaju_sendiri(doc: Dict[str, Any], actor: Dict[str, Any]) -> bool:
    p = doc.get("pengaju") or {}
    if p.get("id"):
        return p["id"] == (actor or {}).get("id")
    return bool(p.get("name")) and p.get("name") == (actor or {}).get("name")


def _pengaju(doc: Dict[str, Any]) -> List[str]:
    """Pembanding kontrol dua orang: pengaju dan akun login orang yang diganti uangnya (penerima tidak menyetujui
    klaimnya sendiri bila aturannya dua orang)."""
    p, k = doc.get("pengaju") or {}, doc.get("karyawan") or {}
    out = [p.get("id"), p.get("name")]
    if k.get("jenis") == "pengguna":
        out.append(k.get("id"))
    elif k.get("user_id"):
        out.append(k.get("user_id"))
    return [x for x in out if x]


async def _nama_pt(entity_id: str) -> str:
    from services.cash_ledger import _nama_pt as nama
    return await nama(entity_id)


async def _nilai(key: str, entity_id: str) -> Any:
    from services.petty_expense_service import _nilai as nilai
    return await nilai(key, {"entity_id": entity_id or ""})


# ── Pengaturan ──────────────────────────────────────────────────────────────────────────────────────────────────────
async def cara_bayar_boleh(entity_id: str) -> List[str]:
    """O7-5 — cara bayar yang boleh dipilih per klaim di PT ini (`kas.reimbursement_cara_bayar`: keduanya · finance ·
    slip_gaji; bawaan keduanya)."""
    v = str(await _nilai(K_CARA_BAYAR, entity_id) or "keduanya").strip()
    return list(CARA_BAYAR) if v not in CARA_BAYAR else [v]


async def aturan_lampiran(entity_id: str) -> str:
    """`kas.reimbursement_lampiran`: `tidak` (bawaan) · `selalu` (bukti wajib saat diajukan)."""
    v = str(await _nilai(K_LAMPIRAN, entity_id) or "tidak").strip()
    return v if v in ("tidak", "selalu") else "tidak"


# ── Isian ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _karyawan_isian(isian: Any, entity_id: str, pembuat: Dict[str, Any]) -> Dict[str, str]:
    """Orang yang mengeluarkan uang → `{jenis, id, nama}` (+ `user_id` karyawan bertaut akun). Kosong / "pengguna" =
    pembuat klaim; "karyawan" = karyawan HR aktif PT dokumen (nama dari master, bukan dari klien)."""
    from services.cash_count_service import KARYAWAN_KELUAR
    d = dict(isian or {})
    jenis = str(d.get("jenis") or "pengguna").strip()
    pid = str(d.get("id") or "").strip()
    if jenis == "pengguna":
        if pid and pid != (pembuat.get("id") or ""):
            raise _galat(400, PESAN_KARYAWAN_PENGGUNA)
        return {"jenis": "pengguna", "id": pembuat.get("id") or "", "nama": pembuat.get("name") or ""}
    if jenis != "karyawan":
        raise _galat(400, PESAN_KARYAWAN_JENIS)
    if not pid:
        raise _galat(400, PESAN_KARYAWAN_KOSONG)
    emp = await db.hr_employees.find_one({"id": pid}, {"_id": 0, "id": 1, "name": 1, "entity_id": 1, "status": 1,
                                                       "user_id": 1})
    if not emp:
        raise _galat(400, PESAN_KARYAWAN_TIDAK_ADA)
    nama = emp.get("name") or pid
    if not await _karyawan_di_pt(emp, entity_id):
        raise _galat(400, f"{nama} bukan karyawan PT ini. Pilih karyawan PT klaim ini.")
    if (emp.get("status") or "") in KARYAWAN_KELUAR:
        raise _galat(400, f"{nama} sudah tidak aktif sebagai karyawan.")
    out = {"jenis": "karyawan", "id": emp["id"], "nama": nama}
    if emp.get("user_id"):
        out["user_id"] = str(emp["user_id"])
    return out


async def _baris_isian(entity_id: str, raw: Any) -> Dict[str, Any]:
    """Baris pengeluaran dibersihkan + kategori efektif PT (aktif). → `{lines, category_totals, total}`."""
    from services.book_date import tanggal_buku
    from services.petty_expense_service import kategori_pt
    rows = list(raw or [])
    if not rows:
        raise _galat(400, PESAN_BARIS)
    if len(rows) > MAKS_BARIS:
        raise _galat(400, PESAN_BARIS_MAKS)
    lines: List[Dict[str, Any]] = []
    totals: Dict[str, float] = {}
    for r in rows:
        d = r.model_dump() if hasattr(r, "model_dump") else dict(r or {})
        uraian = str(d.get("uraian") or "").strip()
        if len(uraian) < 3:
            raise _galat(400, PESAN_URAIAN)
        amt = _f(d.get("amount"))
        if amt <= EPS:
            raise _galat(400, PESAN_NOMINAL)
        try:
            tgl = tanggal_buku(d.get("tanggal") or None)
        except ValueError as exc:
            raise _galat(400, "Tanggal pengeluaran tidak dikenali. Pilih tanggal dari kalender.") from exc
        kat = await kategori_pt(entity_id, str(d.get("category") or ""))
        lines.append({"tanggal": tgl, "category": kat["code"], "category_label": kat.get("label") or kat["code"],
                      "uraian": uraian[:300], "amount": amt})
        totals[kat["code"]] = _f(totals.get(kat["code"], 0) + amt)
    return {"lines": lines, "category_totals": totals, "total": _f(sum(ln["amount"] for ln in lines))}


async def _cara_isian(entity_id: str, cara: Any, periode: Any) -> Dict[str, Any]:
    from services import hr_pay_inputs
    c = str(cara or "finance").strip()
    if c not in CARA_BAYAR:
        raise _galat(400, PESAN_CARA)
    if c not in await cara_bayar_boleh(entity_id):
        raise _galat(400, PESAN_CARA_TUTUP.format(cara=CARA_LABEL[c].lower(), pt=await _nama_pt(entity_id)))
    per = ""
    if c == "slip_gaji":
        try:
            per = hr_pay_inputs.check_period(str(periode or "").strip())
        except ValueError as exc:
            raise _galat(400, f"Pilih periode slip gaji yang memuat reimbursement ini. {exc}") from exc
    return {"cara_bayar": c, "periode_gaji": per}


def tanggal_jurnal(doc: Dict[str, Any]) -> str:
    """Tanggal buku jurnal pengakuan = tanggal pengeluaran TERAKHIR (pola LPJ PK-22)."""
    from services.book_date import tanggal_buku
    tanggal = [str(ln.get("tanggal") or "") for ln in (doc.get("lines") or []) if ln.get("tanggal")]
    return max(tanggal) if tanggal else tanggal_buku()


def _id_dari_kunci(entity_id: str, kunci: str) -> str:
    return "rmb_" + hashlib.sha1(f"{entity_id}|{kunci}".encode("utf-8")).hexdigest()[:24]


def _bentuk(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = safe_doc(dict(doc))
    out["status_label"] = STATUS_LABEL.get(out.get("status"), out.get("status") or "")
    out["cara_bayar_label"] = CARA_LABEL.get(out.get("cara_bayar"), "")
    h = out.get("hutang") or {}
    if h:
        out["hutang_label"] = HUTANG_LABEL.get(h.get("status"), h.get("status") or "")
    out["lampiran"] = [{k: v for k, v in a.items() if k != "path"} for a in (out.get("lampiran") or [])]
    return out


async def _ambil(doc_id: str) -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise _galat(404, PESAN_TIDAK_ADA)
    return doc


async def boleh_lihat_semua(actor: Dict[str, Any]) -> bool:
    from dependencies import has_permission
    for res, act in IZIN_LIHAT_SEMUA:
        if await has_permission(actor or {}, res, act):
            return True
    return False


def milik(doc: Dict[str, Any], actor: Dict[str, Any]) -> bool:
    uid = (actor or {}).get("id") or ""
    k = doc.get("karyawan") or {}
    return bool(uid) and uid in ((doc.get("pengaju") or {}).get("id"), k.get("user_id"),
                                 k.get("id") if k.get("jenis") == "pengguna" else None)


def _saring_milik(actor: Dict[str, Any]) -> Dict[str, Any]:
    uid = (actor or {}).get("id") or "__none__"
    return {"$or": [{"pengaju.id": uid}, {"karyawan.user_id": uid},
                    {"karyawan.jenis": "pengguna", "karyawan.id": uid}]}


# ── Baca ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def rincian(doc_id: str) -> Dict[str, Any]:
    doc = await _ambil(doc_id)
    out = _bentuk(doc)
    je = await db.journal_entries.find_one({"source_type": SOURCE_TYPE, "source_id": doc_id,
                                            "status": {"$ne": "void"}}, {"_id": 0, "id": 1, "number": 1})
    out["journal_entry_id"] = (je or {}).get("id", "")
    out["journal_entry_number"] = (je or {}).get("number", "")
    h = doc.get("hutang") or {}
    gaji = await status_gaji(doc)
    if gaji:
        out["gaji"] = gaji
    if h.get("cash_id"):
        kas = await db.cash_transactions.find_one({"id": h["cash_id"]}, {"_id": 0}) or {}
        out["kas"] = {"id": kas.get("id", ""), "number": kas.get("number", ""), "status": kas.get("status", ""),
                      "gl_status": kas.get("gl_status", ""), "bukti_kas_id": kas.get("bukti_kas_id", ""),
                      "bukti_kas_number": kas.get("bukti_kas_number", "")}
    return out


async def daftar(entity_ids: List[str], actor: Dict[str, Any], *, status: str = "", q: str = "", page: int = 1,
                 page_size: int = 25) -> Dict[str, Any]:
    from pagination import build_search, envelope, merge_query
    base: Dict[str, Any] = {"entity_id": {"$in": list(entity_ids or [])}}
    if not await boleh_lihat_semua(actor):
        base = merge_query(base, _saring_milik(actor))
    query = dict(base)
    if status == "belum_dibayar":
        query.update({"status": DISETUJUI, "hutang.status": "open"})
    elif status:
        query["status"] = status
    query = merge_query(query, build_search(q, ("number", "karyawan.nama", "lines.uraian", "pengaju.name")))
    total = await db[COLL].count_documents(query)
    rows = await db[COLL].find(query, {"_id": 0}).sort([("created_at", -1), ("id", -1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    counts = {st: await db[COLL].count_documents({**base, "status": st}) for st in STATUS_LABEL}
    counts["belum_dibayar"] = await db[COLL].count_documents({**base, "status": DISETUJUI, "hutang.status": "open"})
    res = envelope([_bentuk(r) for r in rows], total, page, page_size)
    res["status_counts"] = counts
    return res


async def aturan(entity_id: str) -> Dict[str, Any]:
    from services import dual_control
    n = await dual_control.nilai_aksi(AKSI, entity_id)
    return {"cara_bayar": await cara_bayar_boleh(entity_id), "lampiran": await aturan_lampiran(entity_id),
            "min_orang": n["min_orang"], "batas_orang_kedua": n["batas_nominal"]}


# ── Draf ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def buat(payload: Dict[str, Any], actor: Dict[str, Any], entity_id: str, idem_key: str = "") -> Dict[str, Any]:
    kunci = (idem_key or "").strip()[:120]
    doc_id = _id_dari_kunci(entity_id, kunci) if kunci else new_id("rmb")
    if kunci:
        ada = await db[COLL].find_one({"id": doc_id}, {"_id": 0})
        if ada:
            return _bentuk(ada)
    karyawan = await _karyawan_isian(payload.get("karyawan"), entity_id, actor)
    baris = await _baris_isian(entity_id, payload.get("lines"))
    cara = await _cara_isian(entity_id, payload.get("cara_bayar"), payload.get("periode_gaji"))
    now = now_iso()
    nomor = await next_doc_number(COLL, "number", "RMB-", entity_id=entity_id)
    doc = {"id": doc_id, "number": nomor, "entity_id": entity_id, "karyawan": karyawan, **baris, **cara,
           "catatan": str(payload.get("catatan") or "").strip()[:500], "status": DRAF, "lampiran": [],
           "pengaju": {"id": (actor or {}).get("id") or "", "name": (actor or {}).get("name") or ""},
           "idempotency_key": kunci, "gl_status": "", "jejak": [_jejak("buat", actor)],
           "created_at": now, "updated_at": now}
    await db[COLL].update_one({"id": doc_id}, {"$setOnInsert": doc}, upsert=True)
    return _bentuk(await _ambil(doc_id))


PESAN_DIKLAIM = ("Klaim {nomor} sedang diproses (diajukan atau disetujui), jadi isi dan buktinya tidak bisa diubah "
                 "sekarang. Muat ulang sebentar lagi.")


def _tolak_bila_diklaim(doc: Dict[str, Any]) -> None:
    """G5-C R1 (T3 M1) — klaim berklaim (`saga_lock`: Ajukan/Setujui/Bayar/Anulir sedang berjalan) tidak boleh diubah
    isi/buktinya."""
    if doc.get("saga_lock"):
        raise _galat(409, PESAN_DIKLAIM.format(nomor=_nomor(doc)))


async def ubah(doc_id: str, payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    doc = await _ambil(doc_id)
    if doc.get("status") != DRAF:
        raise _galat(409, f"Klaim {_nomor(doc)} sudah diajukan, jadi isinya tidak bisa diubah.")
    if not pengaju_sendiri(doc, actor):
        raise _galat(403, "Hanya pembuat klaim ini yang bisa mengubah drafnya.")
    _tolak_bila_diklaim(doc)
    eid = doc["entity_id"]
    upd: Dict[str, Any] = {}
    if payload.get("karyawan") is not None:
        upd["karyawan"] = await _karyawan_isian(payload["karyawan"], eid, actor)
    if payload.get("lines") is not None:
        upd.update(await _baris_isian(eid, payload["lines"]))
    if payload.get("cara_bayar") is not None or payload.get("periode_gaji") is not None:
        upd.update(await _cara_isian(eid, payload.get("cara_bayar") or doc.get("cara_bayar"),
                                     payload.get("periode_gaji") if payload.get("periode_gaji") is not None
                                     else doc.get("periode_gaji")))
    if payload.get("catatan") is not None:
        upd["catatan"] = str(payload["catatan"]).strip()[:500]
    res = await db[COLL].find_one_and_update(
        {"id": doc_id, "status": DRAF, "saga_lock": {"$exists": False}},
        {"$set": {**upd, "updated_at": now_iso()}, "$push": {"jejak": _jejak("ubah", actor)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not res:
        _tolak_bila_diklaim(await _ambil(doc_id))
        raise _galat(409, f"Klaim {_nomor(doc)} berubah saat disimpan. Muat ulang.")
    return _bentuk(res)


# ── Lampiran (hanya saat draf) ────────────────────────────────────────────────────────────────────────────────────────
async def tambah_lampiran(doc_id: str, filename: str, content_type: str, data: bytes,
                          actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import storage_service as storage
    doc = await _ambil(doc_id)
    if doc.get("status") != DRAF:
        raise _galat(409, f"Klaim {_nomor(doc)} sudah diajukan, jadi lampirannya tidak bisa diubah.")
    _tolak_bila_diklaim(doc)
    try:
        ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    except ValueError as exc:
        raise _galat(400, str(exc)) from exc
    att_id = new_id("att")
    path = f"{COLL}/{doc_id}/{att_id}.{storage.ext_of(filename)}"
    await storage.put_object(path, data, ct)
    att = {"id": att_id, "filename": filename or "lampiran", "content_type": ct, "size": len(data), "path": path,
           "uploaded_by": (actor or {}).get("name") or "", "uploaded_by_id": (actor or {}).get("id") or "",
           "uploaded_at": now_iso()}
    res = await db[COLL].update_one({"id": doc_id, "status": DRAF, "saga_lock": {"$exists": False}},
                                    {"$push": {"lampiran": att}, "$set": {"updated_at": now_iso()}})
    if not res.modified_count:
        try:
            await storage.delete_object(path)
        except Exception:  # noqa: BLE001
            pass
        _tolak_bila_diklaim(await _ambil(doc_id))
        raise _galat(409, f"Klaim {_nomor(doc)} sudah diajukan, jadi lampirannya tidak bisa diubah.")
    return {k: v for k, v in att.items() if k != "path"}


async def ambil_lampiran(doc_id: str, att_id: str):
    from services import storage_service as storage
    att = next((a for a in ((await _ambil(doc_id)).get("lampiran") or []) if a.get("id") == att_id), None)
    if not att:
        raise _galat(404, "Lampiran tidak ditemukan")
    try:
        data, _ = await storage.get_object(att["path"])
    except (FileNotFoundError, ValueError) as exc:
        raise _galat(404, "Berkas lampiran tidak ditemukan di penyimpanan.") from exc
    return att, data


async def hapus_lampiran(doc_id: str, att_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import storage_service as storage
    doc = await _ambil(doc_id)
    att = next((a for a in (doc.get("lampiran") or []) if a.get("id") == att_id), None)
    if not att:
        raise _galat(404, "Lampiran tidak ditemukan")
    _tolak_bila_diklaim(doc)
    res = await db[COLL].update_one({"id": doc_id, "status": DRAF, "saga_lock": {"$exists": False}},
                                    {"$pull": {"lampiran": {"id": att_id}}, "$set": {"updated_at": now_iso()}})
    if not res.modified_count:
        _tolak_bila_diklaim(await _ambil(doc_id))
        raise _galat(409, f"Klaim {_nomor(doc)} sudah diajukan, jadi lampirannya tidak bisa diubah.")
    try:
        await storage.delete_object(att.get("path", ""))
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True}


# ── Ajukan ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def ajukan(doc_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST …/{id}/ajukan` — G5-C R1 (T3 M1): KLAIM DULU, lalu bukti wajib, cara bayar, jalur gaji, dan potret dua
    orang dinilai atas dokumen YANG DIKLAIM (`ubah`/lampiran menolak klaim berklaim) → `diajukan`. Gagal → klaim
    dilepas tanpa tulisan."""
    from services import atomic_claim as _saga
    from services import dual_control
    doc = await _ambil(doc_id)
    if doc.get("status") == DIAJUKAN:
        return await rincian(doc_id)
    if doc.get("status") != DRAF:
        raise _galat(409, f"Klaim {_nomor(doc)} sudah {STATUS_LABEL.get(doc.get('status'), '').lower()}.")
    if not pengaju_sendiri(doc, actor):
        raise _galat(403, "Hanya pembuat klaim ini yang bisa mengajukannya.")
    lk = await _saga.claim(COLL, doc_id, "reimbursement_ajukan", precondition={"status": DRAF},
                           actor=(actor or {}).get("name") or "",
                           detail=f"Klaim {_nomor(doc)} sedang diproses atau sudah berubah. Muat ulang.")
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    try:
        eid = lk["entity_id"]
        if await aturan_lampiran(eid) == "selalu" and not (lk.get("lampiran") or []):
            raise _galat(400, PESAN_LAMPIRAN)
        if lk.get("cara_bayar") not in await cara_bayar_boleh(eid):
            raise _galat(409, PESAN_CARA_TUTUP.format(cara=CARA_LABEL.get(lk.get("cara_bayar"), "").lower(),
                                                      pt=await _nama_pt(eid)))
        await _periksa_jalur_gaji(lk)
        potret = await dual_control.potret_keputusan(AKSI, eid, _f(lk.get("total")))
        upd = _saga.finish_set({"status": DIAJUKAN, "kontrol_potret": potret, "diajukan_pada": now_iso(),
                                "updated_at": now_iso()})
        upd["$push"] = {"jejak": _jejak("ajukan", actor)}
        await db[COLL].update_one({"id": doc_id, f"{_saga.LOCK}.token": token}, upd)
    finally:
        await _saga.release(COLL, doc_id, token)
    return await rincian(doc_id)


# ── Setujui (berjurnal) ──────────────────────────────────────────────────────────────────────────────────────────────
async def _baris_jurnal(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Baris beban per kategori dengan akun kategori PT (diperiksa: aktif, beban, bukan akun kontrol)."""
    from services.petty_expense_service import akun_kategori, kategori_pt
    eid = doc["entity_id"]
    out = []
    for cat, amt in (doc.get("category_totals") or {}).items():
        if _f(amt) <= EPS:
            continue
        kat = await kategori_pt(eid, cat)
        akun = await akun_kategori(eid, kat)
        out.append({"account_code": akun["code"], "amount": _f(amt), "category": cat,
                    "desc": f"Reimbursement {kat.get('label') or cat} — {(doc.get('karyawan') or {}).get('nama', '')}"})
    if not out:
        raise _galat(400, PESAN_BARIS)
    return out


async def akun_hutang(entity_id: str) -> str:
    """Akun hutang reimburse karyawan PT (pemetaan `kas_bank.hutang_reimburse`, kunci LPJ yang sudah ada). Nonaktif →
    409 berpesan."""
    from services import gl_service as gl
    kode = await gl.account_for("kas_bank.hutang_reimburse", entity_id or None)
    akun = (await gl.effective_accounts([kode], entity_id or None)).get(kode) or {}
    if not kode or not akun or akun.get("is_active") is False or akun.get("is_postable") is False:
        raise _galat(409, PESAN_HUTANG_AKUN.format(kode=kode or "(kosong)", pt=await _nama_pt(entity_id)))
    return kode


async def _periksa_setujui(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """PERIKSA tanpa tulisan sebelum jurnal pengakuan. → `{"lines", "budget_check"}`."""
    from services import budget_service as bs
    from services.petty_expense_service import _periksa_periode
    eid = doc["entity_id"]
    tgl = tanggal_jurnal(doc)
    await _periksa_periode(eid, tgl)
    lines = await _baris_jurnal(doc)
    await akun_hutang(eid)
    if doc.get("cara_bayar") not in await cara_bayar_boleh(eid):
        raise _galat(409, PESAN_CARA_TUTUP.format(cara=CARA_LABEL.get(doc.get("cara_bayar"), "").lower(),
                                                  pt=await _nama_pt(eid)))
    await _periksa_jalur_gaji(doc)
    targets = [{"dimension": bs.DIM_ACCOUNT, "key": ln["account_code"], "amount": ln["amount"]} for ln in lines] + \
              [{"dimension": bs.DIM_CATEGORY, "key": ln["category"], "amount": ln["amount"]} for ln in lines]
    try:
        budget_check = await bs.enforce_budget(eid, targets, when="cash_out", date=tgl, actor=actor)
    except ValueError as exc:
        raise _galat(400, str(exc)) from exc
    return {"lines": lines, "budget_check": budget_check}


PESAN_KOMPONEN_TIDAK_ADA = (
    "Komponen gaji untuk reimbursement belum ada di {pt}. Minta HR membuat komponen pendapatan bercara Masukan, tidak "
    "kena pajak, berakun Hutang reimburse karyawan {kode} di SDM › Penggajian › Komponen Gaji, atau pilih dibayar "
    "Finance.")
PESAN_KOMPONEN_GANDA = ("Ada lebih dari satu komponen gaji berakun Hutang reimburse karyawan {kode} di {pt} ({kode_komp}). "
                        "Nonaktifkan yang tidak dipakai supaya reimbursement masuk ke satu komponen.")
PESAN_KOMPONEN_PAJAK = ("Komponen gaji {kode_komp} berakun Hutang reimburse tetapi bertanda kena pajak, dasar BPJS, dasar "
                        "upah lembur, atau dipotong prorata. Reimbursement bukan penghasilan: minta HR mematikan tanda "
                        "itu dulu.")
PESAN_KARYAWAN_HR = ("{nama} belum tercatat sebagai karyawan HR di {pt}, jadi reimbursement-nya tidak bisa lewat slip "
                     "gaji. Pilih dibayar Finance.")
PESAN_KARYAWAN_KELUAR = ("{nama} sudah tidak aktif sebagai karyawan, jadi reimbursement-nya tidak bisa lewat slip gaji. "
                         "Pilih dibayar Finance.")
PESAN_NOMINAL_BULAT = "Reimbursement lewat slip gaji harus bernominal rupiah bulat (tanpa sen)."
PESAN_PERIODE = "Pilih periode slip gaji yang memuat reimbursement ini."


async def komponen_gaji(entity_id: str) -> Dict[str, Any]:
    """O7-5 — komponen gaji PT yang menerima reimbursement lewat slip: komponen PENDAPATAN bercara `masukan` yang akunnya
    = akun hutang reimburse PT (jurnal gaji mendebit hutang itu → beban tidak tercatat dua kali; `gl_service.
    payroll_journal_lines`). Tidak ditebak/dibuat otomatis: tidak ada / lebih dari satu / kena pajak → 409 berpesan."""
    from services import hr_pay_components as comps
    hutang = await akun_hutang(entity_id)
    cocok = [c for c in await comps.list_components(entity_id, active_only=True)
             if c.get("kind") == "pendapatan" and c.get("calc") == "masukan" and c.get("bucket") != "commission"
             and (c.get("account_code") or "").strip() == hutang]
    pt = await _nama_pt(entity_id)
    if not cocok:
        raise _galat(409, PESAN_KOMPONEN_TIDAK_ADA.format(pt=pt, kode=hutang))
    if len(cocok) > 1:
        raise _galat(409, PESAN_KOMPONEN_GANDA.format(pt=pt, kode=hutang,
                                                      kode_komp=", ".join(c.get("code", "") for c in cocok)))
    k = cocok[0]
    # G5-C R1 (T4 M3) — juga dasar upah lembur & potongan harian (prorata): reimbursement tidak boleh ikut `basis`.
    if k.get("taxable") or k.get("in_bpjs_base") or k.get("in_overtime_base") or k.get("prorate"):
        raise _galat(409, PESAN_KOMPONEN_PAJAK.format(kode_komp=k.get("code", "")))
    return k


async def _karyawan_di_pt(emp: Dict[str, Any], entity_id: str) -> bool:
    """Karyawan PT itu: master `entity_id` = PT itu, ATAU penugasan sah di PT itu (`hr_employee_assignments` disahkan) —
    aturan yang sama dengan `hr_pay_inputs._employee` (G5-C R1, T4 M4)."""
    if (emp.get("entity_id") or "") == entity_id:
        return True
    return bool(await db.hr_employee_assignments.find_one(
        {"employee_id": emp.get("id"), "entity_id": entity_id, "status": "approved"}, {"_id": 1}))


async def karyawan_hr(doc: Dict[str, Any]) -> str:
    """Id karyawan HR penerima reimbursement di PT klaim: karyawan yang dipilih, atau karyawan yang bertaut akun login
    pengguna pembuat klaim. Tidak ada → 400 (jalur slip gaji butuh data karyawan). G5-C R1 (T4 M4) — karyawan PT
    lewat master ATAU penugasan sah (sama dengan masukan gaji); berstatus keluar → 400."""
    from services.cash_count_service import KARYAWAN_KELUAR
    eid = doc["entity_id"]
    k = doc.get("karyawan") or {}
    pt = await _nama_pt(eid)
    proj = {"_id": 0, "id": 1, "name": 1, "entity_id": 1, "status": 1}
    if k.get("jenis") == "karyawan" and k.get("id"):
        calon = [e for e in [await db.hr_employees.find_one({"id": k["id"]}, proj)] if e]
    else:
        calon = await db.hr_employees.find({"user_id": k.get("id") or "__none__"}, proj).to_list(20)
    emp = None
    for e in sorted(calon, key=lambda e: (e.get("entity_id") != eid, e.get("id") or "")):
        if await _karyawan_di_pt(e, eid):
            emp = e
            break
    if not emp:
        raise _galat(400, PESAN_KARYAWAN_HR.format(nama=k.get("nama") or "Pengguna ini", pt=pt))
    if (emp.get("status") or "") in KARYAWAN_KELUAR:
        raise _galat(400, PESAN_KARYAWAN_KELUAR.format(nama=emp.get("name") or k.get("nama") or "Karyawan ini"))
    return emp["id"]


async def _periksa_jalur_gaji(doc: Dict[str, Any]) -> None:
    """Tugas 4 (O7-5) — jalur slip gaji diperiksa SEBELUM diajukan dan disetujui (tanpa tulisan): komponen gaji PT
    berakun hutang reimburse, karyawan HR, nominal rupiah bulat, periode."""
    if doc.get("cara_bayar") != "slip_gaji":
        return
    await komponen_gaji(doc["entity_id"])
    await karyawan_hr(doc)
    if abs(_f(doc.get("total")) - int(_f(doc.get("total")))) > EPS:
        raise _galat(400, PESAN_NOMINAL_BULAT)
    if not doc.get("periode_gaji"):
        raise _galat(400, PESAN_PERIODE)


async def setujui(doc_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST …/{id}/approve` — KLAIM → PERIKSA (atas dokumen yang diklaim) → NIAT (`diajukan → disetujui`, `gl_status`
    pending) → JURNAL pintu tahan-gagal → SELESAI (`hutang` terbuka / lewat gaji) → klaim dilepas. G5-C R1 (T3 C1):
    klaim dipegang sampai jurnal & hutang selesai, jadi Anulir/Bayar tidak bisa menyelip di tengah. Jurnal gagal → tetap
    `disetujui` + `gl_status=failed` (Posting Gagal; ulang = `repost`). Klaim yang sudah disetujui: Setujui lagi
    menuntaskan jurnal yang tertinggal (pending/failed) atau kiriman slip gaji yang tertunda."""
    from services import atomic_claim as _saga
    from services import dual_control
    doc = await _ambil(doc_id)
    if doc.get("status") == DISETUJUI:
        if doc.get("gl_status") != "posted":
            return await repost(doc_id, actor, http=True)
        await _teruskan_gaji(doc_id, actor)   # Tugas 4 — meneruskan kiriman ke slip gaji yang tertunda
        return await rincian(doc_id)
    if doc.get("status") != DIAJUKAN:
        raise _galat(409, f"Klaim {_nomor(doc)} tidak menunggu persetujuan "
                          f"({STATUS_LABEL.get(doc.get('status'), '').lower()}).")
    eid = doc["entity_id"]
    try:
        # literal aksi di baris pemanggilan: dikenali penjaga titik pasang KF-T6 (U15)
        await dual_control.tolak_bila_pelaku_sama("reimbursement", doc, actor, eid,
                                                  nominal=_f(doc.get("total")), pengaju=_pengaju(doc),
                                                  dua_orang=dual_control.dua_orang_dari(doc.get("kontrol_potret")))
    except HTTPException as exc:
        if exc.status_code == 403:
            raise _galat(403, PESAN_ORANG_KEDUA) from exc
        raise
    lk = await _saga.claim(COLL, doc_id, "reimbursement_setujui", precondition={"status": DIAJUKAN},
                           actor=(actor or {}).get("name") or "",
                           detail=f"Klaim {_nomor(doc)} sedang diproses atau sudah berubah. Muat ulang.")
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    nama, nama_id = (actor or {}).get("name") or "", (actor or {}).get("id") or ""
    try:
        periksa = await _periksa_setujui(lk, actor)
        await db[COLL].update_one(
            {"id": doc_id, f"{_saga.LOCK}.token": token},
            {"$set": {"status": DISETUJUI, "gl_status": "pending", "gl_error": "",
                      "budget_check": periksa["budget_check"], "jurnal_baris": periksa["lines"],
                      "tanggal_jurnal": tanggal_jurnal(lk), "disetujui_oleh": nama, "disetujui_oleh_id": nama_id,
                      "disetujui_pada": now_iso(), "updated_at": now_iso()},
             "$push": {"jejak": _jejak("setujui", actor)}})
        return await _jurnal_dan_selesai(await _ambil(doc_id), actor)
    finally:
        await _saga.release(COLL, doc_id, token)


async def _jurnal_dan_selesai(doc: Dict[str, Any], actor: Dict[str, Any], *, raise_on_fail: bool = False
                              ) -> Dict[str, Any]:
    """JURNAL → SELESAI. Dipanggil HANYA oleh pemegang klaim dokumen (Setujui / `repost`)."""
    from services import gl_service as gl
    doc_id = doc["id"]
    lines = doc.get("jurnal_baris") or await _baris_jurnal(doc)
    res = await gl.post_durable(
        COLL, doc_id, lambda: gl.post_reimbursement_claim(
            claim_id=doc_id, entity_id=doc["entity_id"], category_lines=lines,
            actor_name=(actor or {}).get("name") or "system", date=doc.get("tanggal_jurnal") or tanggal_jurnal(doc),
            label=f"{doc.get('number', '')} · {(doc.get('karyawan') or {}).get('nama', '')}".strip(" ·")),
        source_type=SOURCE_TYPE, source_id=doc_id, raise_on_fail=raise_on_fail)
    if res["gl_status"] != "posted":
        return await rincian(doc_id)
    hutang = {"amount": _f(doc.get("total")), "status": "open", "cash_id": "", "cash_number": "",
              "dibuka_pada": now_iso()}
    await db[COLL].update_one({"id": doc_id, "status": DISETUJUI, "hutang": {"$exists": False}},
                              {"$set": {"hutang": hutang, "updated_at": now_iso()}})
    await _kirim_ke_gaji(await _ambil(doc_id), actor)
    return await rincian(doc_id)


def _kunci_masukan(doc: Dict[str, Any]) -> str:
    """Kunci sumber masukan gaji klaim. G5-C R1 (T4 M1) — bergenerasi: masukan yang dibatalkan HR lalu dikirim ulang
    memakai `reimbursement:<id>#<n>` (generasi 0 = bentuk lama)."""
    gen = int((doc.get("hutang") or {}).get("gaji_gen") or 0)
    return f"reimbursement:{doc['id']}" if gen <= 0 else f"reimbursement:{doc['id']}#{gen}"


def _semua_kunci_masukan(doc: Dict[str, Any]) -> List[str]:
    """Kunci sumber masukan gaji klaim untuk SEMUA generasi (`reimbursement:<id>`, `…#1` … `…#gaji_gen`)."""
    gen = int((doc.get("hutang") or {}).get("gaji_gen") or 0)
    return [f"reimbursement:{doc['id']}"] + [f"reimbursement:{doc['id']}#{n}" for n in range(1, gen + 1)]


async def _masukan_hidup(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """G5-C R3 (R2-B1) — masukan gaji klaim yang BELUM dibatalkan, dicari dari kunci sumber semua generasi, bukan dari
    `hutang.pay_input_id` saja: kiriman yang mati sesudah masukan terbit tetapi sebelum hutang ditandai `lewat_gaji`
    meninggalkan masukan hidup tanpa tautan (gaji tetap akan membayarnya)."""
    return await db.hr_pay_inputs.find({"source_key": {"$in": _semua_kunci_masukan(doc)},
                                        "status": {"$ne": "cancelled"}}, {"_id": 0}).to_list(None)


PESAN_MASUKAN_HIDUP = ("Klaim {nomor} masih punya masukan gaji yang belum dibatalkan ({label}, periode {periode}, "
                       "{status}), jadi tidak bisa dibayar Finance — uangnya akan keluar dua kali. Tekan Kirim ulang ke "
                       "slip gaji agar klaim tersambung ke masukan itu, atau minta HR membatalkannya di SDM › Penggajian › "
                       "Masukan Bulanan lalu Bayar lagi.")


async def _tolak_bila_masukan_hidup(doc: Dict[str, Any]) -> None:
    """R2-B1 — klaim jalur slip yang masih punya masukan gaji hidup tidak boleh dibayar Finance (409 berkalimat)."""
    from services import hr_pay_inputs
    hidup = await _masukan_hidup(doc) if doc.get("cara_bayar") == "slip_gaji" else []
    if hidup:
        m = hidup[0]
        raise _galat(409, PESAN_MASUKAN_HIDUP.format(
            nomor=_nomor(doc), label=m.get("label") or "masukan gaji", periode=m.get("pay_period") or "",
            status=hr_pay_inputs.STATUS_LABEL.get(m.get("status", ""), m.get("status", "")).lower()))


async def _boleh_alih_finance(doc: Dict[str, Any]) -> bool:
    """G5-C R1 (T4 M1) + R2 (N4) — klaim jalur slip gaji yang hutangnya TIDAK akan dilunasi gaji, jadi boleh dibayar
    Finance: masukan gajinya dibatalkan (`lewat_gaji` + masukan batal), atau kirimannya ke slip gaji belum pernah berhasil
    (`open` tanpa masukan — gagal saat disetujui atau saat dikirim ulang). R3 (R2-B1): "tanpa masukan" dibaca dari kunci
    sumber semua generasi (`_masukan_hidup`), bukan dari `pay_input_id` saja."""
    h = doc.get("hutang") or {}
    if doc.get("cara_bayar") != "slip_gaji":
        return False
    if h.get("status") == "open":
        boleh = not h.get("pay_input_id")
    else:
        boleh = await _masukan_dibatalkan(doc)
    return boleh and not await _masukan_hidup(doc)


PESAN_KIRIM_ULANG_GAGAL = ("Klaim {nomor} belum bisa dikirim ke slip gaji: {sebab} Hutangnya tetap terbuka — bayar lewat "
                           "Finance, atau Anulir klaim ini.")


async def _masukan_dibatalkan(doc: Dict[str, Any]) -> bool:
    """Klaim jalur slip yang masukan gajinya sudah dibatalkan (mis. oleh HR di SDM › Masukan): hutang masih terbuka di
    2-1650 dan tidak akan dilunasi gaji → boleh dikirim ulang (Setujui lagi) atau dibayar Finance."""
    h = doc.get("hutang") or {}
    if doc.get("cara_bayar") != "slip_gaji" or h.get("status") != "lewat_gaji":
        return False
    return ((await status_gaji(doc)) or {}).get("status") == "cancelled"


async def _kirim_ke_gaji(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Tugas 4 (O7-5) — klaim lewat slip gaji yang hutangnya terbuka: SATU masukan gaji DISAHKAN (`hr_pay_inputs.
    enqueue_input`, kunci sumber per klaim → tidak ganda) ke komponen berakun hutang reimburse untuk periode yang
    dipilih → `hutang.status = lewat_gaji`. Jurnal gaji melunasi hutangnya (Dr hutang reimburse / Cr hutang gaji).
    Gagal (mis. karyawan pindah PT) → `hutang.gaji_error`; Setujui lagi meneruskannya."""
    from services import hr_pay_inputs
    h = doc.get("hutang") or {}
    if doc.get("cara_bayar") != "slip_gaji" or h.get("status") != "open":
        return
    try:
        komp = await komponen_gaji(doc["entity_id"])
        emp_id = await karyawan_hr(doc)
        inp = await hr_pay_inputs.enqueue_input(
            entity_id=doc["entity_id"], employee_id=emp_id, pay_period=doc.get("periode_gaji") or "",
            component_code=komp["code"], label=f"Reimbursement {doc.get('number', '')}",
            amount=int(_f(doc.get("total"))), source_type="reimbursement", source_key=_kunci_masukan(doc),
            source_ref={"type": SOURCE_TYPE, "id": doc["id"], "number": doc.get("number", "")}, actor=actor)
    except (HTTPException, ValueError) as exc:
        pesan = exc.detail if isinstance(exc, HTTPException) else str(exc)
        await db[COLL].update_one({"id": doc["id"], "hutang.status": "open"},
                                  {"$set": {"hutang.gaji_error": str(pesan)[:300], "updated_at": now_iso()}})
        return
    await db[COLL].update_one({"id": doc["id"], "hutang.status": "open"}, {"$set": {
        "hutang.status": "lewat_gaji", "hutang.pay_input_id": inp.get("id", ""), "hutang.komponen_gaji": komp["code"],
        "hutang.periode_gaji": doc.get("periode_gaji") or "", "hutang.gaji_error": "", "updated_at": now_iso()},
        "$push": {"jejak": _jejak("ke_slip_gaji", actor, f"masukan gaji {doc.get('periode_gaji') or ''}".strip())}})


async def status_gaji(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Keadaan masukan gaji klaim jalur slip (dibaca, bukan disimpan): menunggu proses gaji / terpakai di penggajian /
    dibatalkan."""
    from services import hr_pay_inputs
    h = doc.get("hutang") or {}
    pid = h.get("pay_input_id") or ""
    if pid:
        inp = await hr_pay_inputs.get_input(pid) or {}
    else:
        # G5-C R3 (R2-B1) — kiriman yang mati sesudah masukan terbit (sebelum `lewat_gaji`): masukannya tetap terbaca
        # lewat kunci sumber generasi ini → terlihat di rincian, dihormati Bayar, dibatalkan Anulir.
        if doc.get("cara_bayar") != "slip_gaji" or not h:
            return None
        inp = safe_doc(await db.hr_pay_inputs.find_one({"source_key": _kunci_masukan(doc)}, {"_id": 0}))
        if not inp:
            return None
        pid = inp["id"]
    run = {}
    if inp.get("used_run_id"):
        run = await db.hr_payroll_runs.find_one({"id": inp["used_run_id"]}, {"_id": 0, "number": 1, "status": 1}) or {}
    return {"input_id": pid, "status": inp.get("status", ""),
            "status_label": hr_pay_inputs.STATUS_LABEL.get(inp.get("status", ""), inp.get("status", "")),
            "periode": inp.get("pay_period", ""), "run_number": run.get("number", ""),
            "run_status": run.get("status", ""), "tersambung": bool(h.get("pay_input_id"))}


PESAN_BERUBAH_SETUJUI = ("Klaim {nomor} sudah berubah ({keadaan}) saat disetujui lagi, jadi tidak ada yang diproses. Muat "
                         "ulang untuk melihat keadaannya.")


async def repost(doc_id: str, actor: Dict[str, Any], *, http: bool = False) -> Dict[str, Any]:
    """Jalur ulang Posting Gagal (dan Setujui lagi): klaim `disetujui` yang jurnalnya gagal/tertinggal diteruskan dari
    langkah JURNAL — di bawah klaim dokumen (G5-C R1, T3 C1), sehingga tidak bersilang dengan Anulir/Bayar. `http` =
    dipanggil dari Setujui (jurnal gagal → jawaban berisi `gl_status=failed`, bukan galat)."""
    from services import atomic_claim as _saga
    doc = await db[COLL].find_one({"id": doc_id}, {"_id": 0})
    if not doc or doc.get("status") != DISETUJUI or doc.get("gl_status") == "posted":
        if http:   # G5-C R2 (N6) — berubah di antara baca Setujui dan baca ini (mis. Anulir selesai) → 409, bukan 500
            raise _galat(409, PESAN_BERUBAH_SETUJUI.format(
                nomor=_nomor(doc or {"id": doc_id}),
                keadaan=(STATUS_LABEL.get((doc or {}).get("status"), "") or "tidak ditemukan").lower()
                + (", jurnalnya sudah terbit" if (doc or {}).get("gl_status") == "posted" else "")))
        raise RuntimeError("Klaim reimbursement ini tidak menunggu jurnal.")
    lk = await _saga.claim(COLL, doc_id, "reimbursement_jurnal",
                           precondition={"status": DISETUJUI, "gl_status": {"$ne": "posted"}},
                           actor=(actor or {}).get("name") or "",
                           detail=f"Klaim {_nomor(doc)} sedang diproses atau sudah berubah. Muat ulang.")
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    try:
        return await _jurnal_dan_selesai(lk, actor, raise_on_fail=not http)
    finally:
        await _saga.release(COLL, doc_id, token)


async def _teruskan_gaji(doc_id: str, actor: Dict[str, Any]) -> None:
    """Setujui lagi pada klaim disetujui berjurnal: kiriman slip gaji yang tertunda diteruskan di bawah klaim dokumen.
    G5-C R1 (T4 M1) — masukan yang dibatalkan HR → hutang dibuka lagi (generasi kunci berikutnya) lalu dikirim ulang."""
    from services import atomic_claim as _saga
    doc = await _ambil(doc_id)
    h = doc.get("hutang") or {}
    batal = await _masukan_dibatalkan(doc)
    if doc.get("cara_bayar") != "slip_gaji" or (h.get("status") != "open" and not batal):
        return
    lk = await _saga.claim(COLL, doc_id, "reimbursement_ke_gaji",
                           precondition={"status": DISETUJUI, "hutang.status": h.get("status")},
                           actor=(actor or {}).get("name") or "",
                           detail=f"Klaim {_nomor(doc)} sedang diproses atau sudah berubah. Muat ulang.")
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    try:
        if batal and await _masukan_dibatalkan(lk):
            # G5-C R2 (N4) — PERIKSA jalur gaji SEBELUM hutang dibuka lagi: gagal (mis. karyawan sudah keluar) → 409
            # menyebut sebabnya, hutang tetap `lewat_gaji` + masukan batal (Bayar Finance tetap boleh).
            try:
                await komponen_gaji(lk["entity_id"])
                await karyawan_hr(lk)
            except HTTPException as exc:
                raise _galat(409, PESAN_KIRIM_ULANG_GAGAL.format(nomor=_nomor(lk), sebab=exc.detail)) from exc
            gen = int((lk.get("hutang") or {}).get("gaji_gen") or 0) + 1
            await db[COLL].update_one(
                {"id": doc_id, f"{_saga.LOCK}.token": token, "hutang.status": "lewat_gaji"},
                {"$set": {"hutang.status": "open", "hutang.gaji_gen": gen, "hutang.pay_input_id": "",
                          "hutang.gaji_error": "", "updated_at": now_iso()},
                 "$push": {"jejak": _jejak("kirim_ulang_gaji", actor, "masukan gaji sebelumnya dibatalkan")}})
            lk = await _ambil(doc_id)
        await _kirim_ke_gaji(lk, actor)
        h2 = (await _ambil(doc_id)).get("hutang") or {}
        if h2.get("status") == "open" and h2.get("gaji_error"):   # N4 — kiriman tetap gagal: sebutkan sebabnya
            raise _galat(409, PESAN_KIRIM_ULANG_GAGAL.format(nomor=_nomor(lk), sebab=h2["gaji_error"]))
    finally:
        await _saga.release(COLL, doc_id, token)


# ── Tolak / batal ───────────────────────────────────────────────────────────────────────────────────────────────────
async def tolak(doc_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    teks = (alasan or "").strip()
    if len(teks) < ALASAN_MIN:
        raise _galat(400, PESAN_ALASAN)
    doc = await _ambil(doc_id)
    if doc.get("status") != DIAJUKAN:
        raise _galat(409, f"Klaim {_nomor(doc)} tidak menunggu persetujuan.")
    if pengaju_sendiri(doc, actor):
        raise _galat(403, PESAN_TOLAK_SENDIRI)
    res = await db[COLL].find_one_and_update(
        {"id": doc_id, "status": DIAJUKAN, "saga_lock": {"$exists": False}},
        {"$set": {"status": DITOLAK, "alasan_tolak": teks[:500], "ditolak_oleh": (actor or {}).get("name") or "",
                  "ditolak_oleh_id": (actor or {}).get("id") or "", "ditolak_pada": now_iso(), "updated_at": now_iso()},
         "$push": {"jejak": _jejak("tolak", actor, teks[:500])}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not res:
        raise _galat(409, f"Klaim {_nomor(doc)} berubah saat ditolak. Muat ulang.")
    return _bentuk(res)


async def batal(doc_id: str, actor: Dict[str, Any], alasan: str = "") -> Dict[str, Any]:
    doc = await _ambil(doc_id)
    if doc.get("status") not in (DRAF, DIAJUKAN):
        raise _galat(409, f"Klaim {_nomor(doc)} sudah {STATUS_LABEL.get(doc.get('status'), '').lower()}, jadi tidak "
                          "bisa dibatalkan dari sini.")
    teks = (alasan or "").strip()[:500]
    res = await db[COLL].find_one_and_update(
        {"id": doc_id, "status": doc.get("status"), "saga_lock": {"$exists": False}},
        {"$set": {"status": DIBATALKAN, "alasan_batal": teks, "dibatalkan_oleh": (actor or {}).get("name") or "",
                  "dibatalkan_oleh_id": (actor or {}).get("id") or "", "dibatalkan_pada": now_iso(),
                  "updated_at": now_iso()}, "$push": {"jejak": _jejak("batal", actor, teks)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not res:
        raise _galat(409, f"Klaim {_nomor(doc)} berubah saat dibatalkan. Muat ulang.")
    return _bentuk(res)


# ── Bayar Finance ───────────────────────────────────────────────────────────────────────────────────────────────────
async def bayar(doc_id: str, payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST …/{id}/bayar` (`reimbursement.pay`) — hutang klaim jalur Finance dibayar: kas keluar Dr hutang reimburse /
    Cr kas-bank lewat pintu kas tunggal (id kas tetap dari rujukan klaim: bayar dua kali = satu kas).

    G5-fix I-2 — rekening pembayar berjenis Kas Kecil: aturan yang sama dengan pengeluaran kas kecil
    (`petty_expense_service.jaga_saldo_kas_kecil`): kunci rekening kas kecil selama cek saldo + kas terbit, saldo buku
    kurang → 409 tanpa kas bila `kas.kas_kecil_saldo_minus` = `tolak`, selain itu kas terbit dan
    `hutang.saldo_peringatan` diisi. Kas bayar yang sudah terbit (Bayar sebelumnya mati sebelum SELESAI) dituntaskan
    tanpa menilai saldo atas kas itu sendiri. Rekening bank/kas besar tidak diperiksa saldonya (perilaku lama)."""
    from services import atomic_claim as _saga
    from services import cash_ledger
    from services import gl_service as gl
    from services import niat
    from services import petty_expense_service as pes
    doc = await _ambil(doc_id)
    h = doc.get("hutang") or {}
    if doc.get("status") == DISETUJUI and h.get("status") == "paid":
        return await rincian(doc_id)
    # G5-C R1 (T4 M1) — klaim slip yang masukan gajinya dibatalkan HR boleh dibayar Finance (tidak macet). Masukan yang
    # masih hidup → 409 (uang tidak keluar dua kali: gaji + kas).
    await _tolak_bila_masukan_hidup(doc)   # G5-C R3 (R2-B1) — uang tidak keluar dua kali (gaji + kas)
    alih = await _boleh_alih_finance(doc)
    if doc.get("cara_bayar") != "finance" and not alih:
        raise _galat(409, f"Klaim {_nomor(doc)} dibayar lewat slip gaji, bukan oleh Finance.")
    status_hutang = h.get("status") if alih else "open"
    if doc.get("status") != DISETUJUI or h.get("status") != status_hutang:
        raise _galat(409, f"Klaim {_nomor(doc)} tidak punya hutang reimburse terbuka"
                          + (" (jurnal pengakuannya belum terbit — ulangi dari Posting Gagal)."
                             if doc.get("status") == DISETUJUI and doc.get("gl_status") != "posted" else "."))
    eid = doc["entity_id"]
    # G5-C R1 (T3 M3) — tanggal bayar = tanggal buku WIB (teks klien dinormalisasi; bentuk tak dikenal → 400).
    from services.book_date import tanggal_buku
    try:
        tanggal = tanggal_buku(payload.get("tanggal") or None)
    except ValueError as exc:
        raise _galat(400, "Tanggal bayar tidak dikenali. Pilih tanggal dari kalender.") from exc
    try:
        rek = await cash_ledger.periksa_rekening(eid, str(payload.get("account_id") or ""), "")
    except cash_ledger.CashRejected as exc:
        raise _galat(exc.status_code, str(exc.detail)) from exc
    try:
        await gl.preflight_posting(eid, tanggal)
    except gl.ClosedPeriodError as exc:
        raise _galat(409, str(exc)) from exc
    hutang_acc = await akun_hutang(eid)
    lk = await _saga.claim(COLL, doc_id, "reimbursement_bayar",
                           precondition={"status": DISETUJUI, "hutang.status": status_hutang},
                           actor=(actor or {}).get("name") or "",
                           detail=f"Klaim {_nomor(doc)} sedang diproses atau sudah berubah. Muat ulang.",
                           niat={"account_id": rek["account_id"], "tanggal": tanggal, "pelaku": niat.pelaku(actor)})
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    kunci_rek, rek_kk, saldo_peringatan = "", "", ""
    try:
        await _tolak_bila_masukan_hidup(lk)   # R2-B1 — diperiksa ulang di bawah klaim (masukan terbit di jendela)
        if alih and not await _boleh_alih_finance(lk):
            raise _galat(409, f"Klaim {_nomor(lk)} dibayar lewat slip gaji, bukan oleh Finance.")
        if rek["cash_type"] == pes.CASH_TYPE and not await _kas_bayar_terbit(doc_id):
            # G5-fix I-2 — kunci rekening kas kecil + cek saldo + `kas.kas_kecil_saldo_minus` (satu aturan dengan
            # pengeluaran kas kecil); gagal → 409, klaim dilepas (finally), tanpa kas.
            kunci_rek, saldo_peringatan = await pes.jaga_saldo_kas_kecil(
                rek, _f(h.get("amount")), eid, actor, jenis="reimbursement", nomor=_nomor(lk))
            rek_kk = rek["account_id"]
        try:
            kas = await cash_ledger.create_cash(
                entity_id=eid, direction="out", amount=_f(h.get("amount")), ref_type=SOURCE_TYPE, ref_id=doc_id,
                account_id=rek["account_id"], cash_type=rek["cash_type"], txn_date=tanggal,
                category="reimburse karyawan", contra_account_code=hutang_acc,
                description=f"Bayar reimbursement {doc.get('number', '')} — {(doc.get('karyawan') or {}).get('nama', '')}",
                actor=(actor or {}).get("name") or "system",
                extra={"reimbursement_number": doc.get("number") or ""})
        except cash_ledger.CashPostingError as exc:
            kas = exc.txn   # uang sudah keluar: hutang dibayar; jurnal kas diulang di Posting Gagal › Transaksi Kas
        except cash_ledger.CashRejected as exc:
            raise _galat(exc.status_code, str(exc.detail)) from exc
        upd = _saga.finish_set({"hutang.status": "paid", "hutang.cash_id": kas.get("id") or "",
                                "hutang.cash_number": kas.get("number") or "", "hutang.account_id": rek["account_id"],
                                "hutang.paid_at": now_iso(), "hutang.paid_by": (actor or {}).get("name") or "",
                                "hutang.paid_by_id": (actor or {}).get("id") or "", "hutang.dialihkan_finance": alih,
                                "hutang.status_sebelum_bayar": status_hutang,   # PP-41 — kembali ke sini bila pembayarannya dibatalkan
                                "hutang.saldo_peringatan": saldo_peringatan, "updated_at": now_iso()})
        upd["$push"] = {"jejak": _jejak("bayar", actor, f"kas {kas.get('number') or ''}".strip()
                                        + (" — masukan gaji dibatalkan, dibayar Finance" if alih else ""))}
        await db[COLL].update_one({"id": doc_id, f"{_saga.LOCK}.token": token}, upd)
    finally:
        try:   # urutan sama dengan Catat pengeluaran: klaim dokumen dulu, lalu kunci rekening kas kecil
            await _saga.release(COLL, doc_id, token)
        finally:
            await pes.lepas_kunci_rekening(rek_kk, kunci_rek)
    return await rincian(doc_id)


async def lanjutkan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut Bayar, Anulir, dan jurnal pembaliknya. Kas bayar ber-id tetap dan pembaliknya tepat sekali."""
    from services import atomic_claim as _saga
    from services import niat
    aksi = doc[_saga.LOCK]["action"]

    async def kerja(d: Dict[str, Any], n: Dict[str, Any]) -> Any:
        if aksi == "reimbursement_bayar":
            return await bayar(d["id"], n, n["pelaku"])
        if d.get("status") == DIANULIR:   # tinggal jurnal pembaliknya, di bawah kunci yang sama
            return await ulang_pembalik(d["id"], n["pelaku"], http=True, aksi=aksi)
        return await anulir(d["id"], n["alasan"], n["pelaku"])
    return await niat.teruskan(COLL, doc, aksi, kerja)


async def _kas_bayar_terbit(doc_id: str) -> bool:
    """G5-fix I-2 — kas bayar klaim ini sudah terbit (bukan batal)? Bayar yang mati sesudah kas terbit dituntaskan dari
    kas itu (id tetap rujukan klaim) tanpa menilai saldo lagi — menilai lagi ikut menghitung kas itu sendiri."""
    return bool(await db.cash_transactions.find_one(
        {"ref_type": SOURCE_TYPE, "ref_id": doc_id, "direction": "out", "status": {"$ne": "void"}}, {"_id": 1}))


# ── Anulir (disetujui, belum dibayar) ────────────────────────────────────────────────────────────────────────────────
async def _boleh_anulir_gaji(doc: Dict[str, Any]) -> None:
    """Tugas 4 — klaim lewat slip gaji hanya bisa dianulir selama masukan gajinya belum dipakai penggajian yang sudah
    diajukan/disahkan/diposting (proses gaji yang masih draf: masukan dibatalkan, prosesnya ditandai hitung ulang)."""
    g = await status_gaji(doc)
    if not g or g["status"] in ("pending", "approved", "cancelled"):
        return
    if g["status"] == "used" and g["run_status"] == "draft":
        return
    raise _galat(409, PESAN_SUDAH_PENGGAJIAN.format(nomor=_nomor(doc), run=g["run_number"] or g["periode"]))


PESAN_SUDAH_PENGGAJIAN = ("Reimbursement {nomor} sudah masuk penggajian {run}, keluarkan dulu dari penggajian (batalkan "
                          "atau hitung ulang proses gajinya), lalu Anulir lagi.")


PESAN_JURNAL_PENDING = ("Jurnal pengakuan klaim {nomor} sedang terbit, jadi belum bisa dianulir. Muat ulang sebentar "
                        "lagi; bila tetap tertahan, tuntaskan dengan Setujui lagi.")


async def anulir(doc_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST …/{id}/anulir` (`reimbursement.void`) — klaim disetujui yang hutangnya belum dibayar → `dianulir` + jurnal
    pengakuan dibalik. Sudah dibayar → 409.

    G5-C R1 (T3 C1) — PERIKSA tanpa tulisan → KLAIM atomik (syarat: `disetujui`, hutang belum dibayar, jurnal pengakuan
    tidak sedang terbit); Bayar/Setujui yang memegang klaim membuat Anulir 409 (dan sebaliknya).

    G5-C R2 (N3, ruling lead — uang keluar dua kali lebih buruk daripada keadaan tertahan yang bisa diulang):
      1. masukan gaji dibatalkan LEBIH DULU, atomik bersyarat (`hr_pay_inputs._cancel`: masih menunggu/disahkan, atau
         terambil proses gaji yang masih draf). Sudah terambil proses gaji yang diajukan → 409 "keluarkan dulu dari
         penggajian", TANPA tulisan apa pun;
      2. NIAT: `dianulir` + hutang `batal` + `anulir_gl_status=pending` (klaim dokumen masih dipegang);
      3. JURNAL pembalik lewat `post_durable` (`post_reimbursement_claim_reversal`). Gagal → `anulir_gl_status=failed`,
         tampil di Posting Gagal (jenis `reimbursement_claim_anulir`); Anulir lagi / ulang Posting Gagal menerbitkannya
         tepat sekali (`ulang_pembalik`)."""
    from services import atomic_claim as _saga
    from services import gl_service as gl
    from services import niat
    from services.posting_registry import tanggal_pembalik
    teks = (alasan or "").strip()
    if len(teks) < ALASAN_MIN:
        raise _galat(400, PESAN_ALASAN)
    doc = await _ambil(doc_id)
    if doc.get("status") == DIANULIR:
        if doc.get("anulir_gl_status") in ("pending", "failed"):   # N3 — pembalik yang tertinggal diulang
            return await ulang_pembalik(doc_id, actor, http=True)
        return await rincian(doc_id)
    if doc.get("status") != DISETUJUI:
        raise _galat(409, f"Klaim {_nomor(doc)} belum disetujui, jadi tidak ada jurnal yang dianulir. Pakai Batal.")
    if (doc.get("hutang") or {}).get("status") == "paid":
        raise _galat(409, f"Klaim {_nomor(doc)} sudah dibayar ({(doc.get('hutang') or {}).get('cash_number', '')}), "
                          "jadi tidak bisa dianulir.")
    if doc.get("gl_status") == "pending":
        raise _galat(409, PESAN_JURNAL_PENDING.format(nomor=_nomor(doc)))
    await _boleh_anulir_gaji(doc)
    tgl = tanggal_pembalik(doc.get("tanggal_jurnal"))
    try:
        await gl.preflight_posting(doc["entity_id"], tgl or now_iso())
    except gl.ClosedPeriodError as exc:
        raise _galat(409, str(exc)) from exc
    lk = await _saga.claim(COLL, doc_id, "reimbursement_anulir",
                           precondition={"status": DISETUJUI, "hutang.status": {"$ne": "paid"},
                                         "gl_status": {"$ne": "pending"}},
                           actor=(actor or {}).get("name") or "",
                           detail=f"Klaim {_nomor(doc)} sedang diproses atau sudah berubah (mungkin baru dibayar). "
                                  "Muat ulang.", niat={"alasan": teks, "pelaku": niat.pelaku(actor)})
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    try:
        await _boleh_anulir_gaji(lk)
        # 1. masukan gaji dibatalkan atomik bersyarat (gagal → 409 tanpa tulisan; finally melepas klaim)
        await _batalkan_masukan_gaji(lk, actor, teks)
        # 2. NIAT di bawah klaim
        await db[COLL].update_one(
            {"id": doc_id, f"{_saga.LOCK}.token": token},
            {"$set": {"status": DIANULIR, "hutang.status": "batal", "alasan_anulir": teks[:500],
                      "dianulir_oleh": (actor or {}).get("name") or "", "dianulir_oleh_id": (actor or {}).get("id") or "",
                      "dianulir_pada": now_iso(), "anulir_tanggal": tgl or "", "anulir_gl_status": "pending",
                      "updated_at": now_iso()},
             "$push": {"jejak": _jejak("anulir", actor, teks[:500])}})
        # 3. JURNAL pembalik tahan-gagal (gagal → Posting Gagal; Anulir lagi / ulang = tepat sekali)
        await _jurnal_pembalik(doc_id, actor, teks, tgl, raise_on_fail=False)
    finally:
        await _saga.release(COLL, doc_id, token)
    return await rincian(doc_id)


async def _jurnal_pembalik(doc_id: str, actor: Dict[str, Any], alasan: str, tgl: str, *,
                           raise_on_fail: bool) -> Dict[str, Any]:
    """Jurnal pembalik Anulir lewat pintu tahan-gagal (`anulir_gl_status` posted/failed). Pemanggil memegang klaim."""
    from services import gl_service as gl
    return await gl.post_durable(
        COLL, doc_id, lambda: gl.post_reimbursement_claim_reversal(
            claim_id=doc_id, reason=(alasan or "")[:200], actor_name=(actor or {}).get("name") or "system", date=tgl),
        source_type=f"{SOURCE_TYPE}_reversal", source_id=doc_id, field="anulir_gl_status",
        raise_on_fail=raise_on_fail)


async def ulang_pembalik(doc_id: str, actor: Dict[str, Any], *, http: bool = False,
                         aksi: str = "reimbursement_pembalik") -> Dict[str, Any]:
    """G5-C R2 (N3) — klaim `dianulir` yang jurnal pembaliknya belum terbit (`anulir_gl_status` pending/failed):
    diterbitkan lagi di bawah klaim dokumen, tepat sekali (`reverse_document` idempoten). Jalur Posting Gagal
    (`http=False`: gagal → melempar) dan Anulir lagi (`http=True`: gagal → rincian bertanda `failed`)."""
    from services import atomic_claim as _saga
    from services import niat
    from services.posting_registry import tanggal_pembalik
    doc = await _ambil(doc_id)
    if doc.get("status") != DIANULIR or doc.get("anulir_gl_status") not in ("pending", "failed"):
        if http:
            return await rincian(doc_id)
        raise RuntimeError("Klaim reimbursement ini tidak menunggu jurnal pembalik.")
    lk = await _saga.claim(COLL, doc_id, aksi,
                           precondition={"status": DIANULIR, "anulir_gl_status": {"$in": ["pending", "failed"]}},
                           actor=(actor or {}).get("name") or "",
                           detail=f"Klaim {_nomor(doc)} sedang diproses atau sudah berubah. Muat ulang.",
                           niat={"alasan": doc.get("alasan_anulir") or "anulir klaim", "pelaku": niat.pelaku(actor)})
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    try:
        await _jurnal_pembalik(doc_id, actor, lk.get("alasan_anulir") or "anulir klaim",
                               lk.get("anulir_tanggal") or tanggal_pembalik(lk.get("tanggal_jurnal")),
                               raise_on_fail=not http)
    finally:
        await _saga.release(COLL, doc_id, token)
    return await rincian(doc_id)


async def _batalkan_masukan_gaji(doc: Dict[str, Any], actor: Dict[str, Any], alasan: str) -> None:
    """Tugas 4 — masukan gaji klaim yang dianulir dibatalkan (`hr_pay_inputs.cancel_input`); sudah batal → dilewati;
    dipakai penggajian yang sudah diajukan → 409."""
    from services import hr_pay_inputs
    g = await status_gaji(doc)
    if not g or g["status"] == "cancelled":
        return
    try:
        await hr_pay_inputs.cancel_input(_kunci_masukan(doc), actor=actor or {},
                                         reason=f"Reimbursement {doc.get('number', '')} dianulir: {alasan}"[:300])
    except hr_pay_inputs.InputConflict as exc:
        # G5-C R2 (N3) — terambil proses gaji yang sudah diajukan (di jendela sesudah pemeriksaan): tanpa tulisan apa pun
        g = await status_gaji(doc) or {}
        raise _galat(409, PESAN_SUDAH_PENGGAJIAN.format(nomor=_nomor(doc), run=g.get("run_number") or g.get("periode")
                                                        or "")) from exc


# ── Laporan hutang reimburse (dipakai `cash_advance_service.reimburse_payables`) ───────────────────────────────────
async def hutang_terbuka(query_scope: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Klaim yang hutang reimburse-nya (2-1650) masih terbuka: jalur Finance belum dibayar, dan jalur slip gaji yang
    masukan gajinya belum masuk penggajian yang diposting/dibayar (jurnal gaji yang melunasi hutangnya belum terbit)."""
    q = {**(query_scope or {}), "status": DISETUJUI, "hutang.status": {"$in": ["open", "lewat_gaji"]}}
    out = []
    for d in await db[COLL].find(q, {"_id": 0}).to_list(None):
        if (d.get("hutang") or {}).get("status") == "lewat_gaji":
            g = await status_gaji(d) or {}
            if g.get("status") == "used" and g.get("run_status") in ("posting", "posted", "paying", "paid"):
                continue
        out.append(d)
    return out
