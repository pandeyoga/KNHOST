"""Kas & Bank bagian 3 (C3) — **opname kas** (`cash_counts`, nomor `OPK-` per PT): hitung fisik uang di rekening tunai
lalu cocokkan dengan saldo buku rekening itu.

Rancangan: `docs/superpowers/specs/2026-11-28-kas-bank-3-kasir-dana-tetap-opname-design.md` §5.3, §6, §7 (butir 5, 6;
7.8 butir 2, 3, 6, 8).

* **Hitung** (`buat`, izin `cash.create`) — rekening `account_type="cash"` aktif (kas kasir, kas kecil, kas besar tunai;
  rekening bank → 400, dicocokkan lewat Rekonsiliasi Bank). Isian: jumlah fisik (≥ 0) dan/atau rincian pecahan
  (opsional; bila keduanya diisi harus sama), catatan. Sistem MEMOTRET saldo buku rekening saat dihitung (saldo awal +
  semua kas tidak-batal, sama dengan saldo di Rekening & Saldo) dan **selisih = fisik − buku**. Selisih 0 → `selesai`
  tanpa kas. G2-fix (keputusan pemilik M7 c) — |selisih| sampai toleransi PT (`kontrol.selisih_kas.batas_nominal` > 0,
  `min_orang` 1) → DIBUKUKAN penghitung sendiri saat itu juga sebagai selisih kas (`_bukukan_sendiri`: Aturan Persetujuan
  yang membatasi pemutus dihormati, kunci per rekening `cash_count_locks`, opname lain sesudah potret saldo → tidak; lalu
  `_bukukan`, jalur Setujui yang sama; `dibukukan_sendiri`, jejak `bukukan_sendiri`). Tidak dibukukan → menunggu orang
  kedua: alasan biasa di `alasan_menunggu`, kegagalan (periode, akun, galat) di `terbit_error`. Selisih lain →
  `menunggu_persetujuan`, pemegang `cash.approve` diberi tahu. Satu opname menunggu per rekening (hitung ulang sesudah
  diputus). Waktu potret saldo = `potret_pada`.
* **Potret basi** (G2-fix putaran 3–5) — opname yang menunggu tidak bisa disetujui/dibukukan bila keputusan opname lain
  di rekening itu (disetujui atau dibatalkan) tersimpan SESUDAH potret saldonya: Hitung mencatat URUTAN KEPUTUSAN rekening
  (`cash_count_urutan`) sebelum membaca saldo (`urutan_potret`); pembukuan sendiri, Setujui, dan Batal memegang kunci
  rekening yang sama (`cash_count_locks`), memajukan urutan dengan PAGAR compare-and-set pada nilai yang diperiksa
  SEBELUM kas/pembalikan ditulis (gagal → 409, tanpa tulisan — mis. kunci rekening basi sudah diambil alih proses lain),
  lalu menaikkannya lagi SESUDAH tulisan itu tersimpan (juga saat Batal diteruskan); `_potret_basi` → 409 "… sudah
  berubah sejak dihitung — tolak lalu hitung ulang" (opname lama tanpa urutan: cek stempel waktu). Kas opname itu sendiri
  sudah tercatat (saga terhenti) → Setujui ulang menuntaskannya. Opname lain di rekening itu yang SEDANG diputus (klaim
  Setujui/Batal), kasnya sudah tercatat tetapi belum tuntas, atau batal yang pembaliknya tertunda menahan Setujui,
  pembukuan sendiri, dan Batal (`_belum_tuntas_lain`, kalimat menyebut opname itu dan cara menuntaskannya). Layar
  menerima `potret_basi` untuk mematikan Setujui.
* **Setujui** (`cash.approve`; Aturan Persetujuan jenis `cash_count` dijaga rute) — bukan penghitung (kontrol
  `kontrol.selisih_kas`, juga Admin lewat `kontrol.admin_tetap_dua_orang`; G2-C1 / M7 c: |selisih| sampai toleransi
  `kontrol.selisih_kas.batas_nominal` — bawaan Rp 5.000 per PT — boleh diputus penghitungnya sendiri). Perlakuan:
    - `selisih_kas`: lebih → kas MASUK Dr kas / Cr `6-9200 Selisih Kas`; kurang → kas KELUAR Dr `6-9200` / Cr kas;
    - `piutang_karyawan` (kurang saja; karyawan HR PT itu wajib) → kas KELUAR Dr `1-1290 Piutang Karyawan – Kekurangan
      Kas` / Cr kas; karyawan disebut di keterangan kas (rujukan jurnal) dan di dokumen kas (`karyawan_*`).
  Kas lewat pintu kas tunggal `cash_ledger.create_cash(ref_type="cash_count", ref_id=<id opname>)` dengan akun lawan
  eksplisit (`contra_account_code` konstanta `gl_service`, dipetakan per PT oleh `_insert_entry`); akun kas dipilih pintu
  kas lewat `gl_service.akun_kas` (sub-akun rekening di PT mode akun per rekening). **Selisih yang dibukukan = selisih
  yang dipotret** (kas yang dicatat sesudah dihitung menggeser fisik dan buku sama besar, §7.8.3); tanggal kas = tanggal
  hitung; periode tertutup → 409 berkalimat, opname tetap menunggu. Opname yang sudah digantikan opname lebih baru
  (rekening sama, dihitung sesudahnya, belum ditolak) tidak bisa disetujui — selisih rekening diputus dari opname terbaru.
  Pembuat kas = penghitung, penyetuju di `disetujui_oleh`.
* **Tolak** (`cash.approve`, alasan ≥ 5 huruf) → `ditolak`, tanpa kas; penghitung menghitung ulang (opname baru).
  Kontrol `kontrol.selisih_kas` yang sama dengan Setujui (perbaikan putaran 1, ketetapan pengendali): penghitung — Admin
  juga — tidak menolak hitungannya sendiri, supaya selisih yang ia temukan tidak hilang dari antrean sebelum orang lain
  memutusnya. Salah hitung → orang kedua menolak beralasan, lalu penghitung menghitung ulang.
* **Batal** (`cash.approve` + Aturan Persetujuan `cash_count`, alasan ≥ 5 huruf; tinjauan akhir Important 2) — jalan
  balik putusan yang keliru (karyawan / perlakuan salah) lewat dokumen opname itu sendiri, bukan Transaksi Kas (FN-07)
  dan bukan jurnal manual. Hanya opname `disetujui`; kontrol `kontrol.selisih_kas` yang sama (penghitung — Admin juga —
  tidak membatalkan putusan atas hitungannya sendiri). Klaim berprasyarat status yang diperiksa; kas penyesuaian dibalik
  lewat pembalik kas yang ada (`gl_service.post_cash_void` di pintu tahan-gagal, tanggal
  `posting_registry.tanggal_pembalik`, periode & akun diperiksa dulu) lalu `void`. Pembalik gagal → opname tetap `batal`,
  `batal_gl_status: failed`, tampil di Posting Gagal (jenis `cash_count_cancel`); ulang (atau Batal lagi — layar Opname
  Kas: "Teruskan pembatalan" untuk `batal_tertunda`, juga yang masih `pending`) meneruskannya. Status `batal` bukan opname
  terhitung: rekening kembali jatuh tempo opname dan opname itu tidak menggantikan opname lain. Batal opname LAMA sesudah
  opname yang lebih baru diputus tetap boleh (koreksi; keputusan lead putaran 5) — rekening lalu LANGSUNG jatuh tempo
  hitung ulang dan jawaban Batal membawa kalimatnya (`hitung_ulang`). Penghitung diberi tahu.
* **Pengingat** (`jatuh_tempo`, antrean Meja Keuangan `opname_kas_jatuh_tempo`) — rekening tunai yang opname
  terakhirnya (selesai/menunggu/disetujui) lebih lama dari `kas.opname_*_hari` (`bank_service.hari_opname`), dihitung
  sejak fitur aktif (penanda sekali tulis `PENANDA_AKTIF`, pola F1) dan hanya rekening yang punya kas sesudah itu.
  Juga — tanpa menunggu jarak itu — rekening yang urutan keputusannya sekarang > `urutan_putus` opname terakhir yang
  diputus (saldo buku berubah lewat keputusan opname sesudahnya, mis. Batal opname lama).

Urutan tiap aksi (`02_STANDAR.md` §1): PERIKSA tanpa tulisan → KLAIM (`atomic_claim.claim` berprasyarat status) → EFEK
(kas ber-id tetap dari rujukan) → SELESAI (`finish_set`, kunci dicabut). Setujui ganda/bersamaan → satu kas.
"""
from __future__ import annotations

import logging
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso, rupiah, safe_doc
from db import db
from pagination import MAX_PAGE_SIZE

logger = logging.getLogger(__name__)

COLL = "cash_counts"
REF_TYPE = "cash_count"
SELESAI, MENUNGGU, DISETUJUI, DITOLAK, BATAL = "selesai", "menunggu_persetujuan", "disetujui", "ditolak", "batal"
STATUS_LABEL = {SELESAI: "Selesai", MENUNGGU: "Menunggu persetujuan", DISETUJUI: "Disetujui", DITOLAK: "Ditolak",
                BATAL: "Dibatalkan"}
#: Opname yang dianggap "sudah dihitung" (pengingat, penggantian opname lama). Ditolak / dibatalkan = harus dihitung
#: ulang (rekening kembali jatuh tempo).
TERHITUNG = (SELESAI, MENUNGGU, DISETUJUI)
P_SELISIH, P_PIUTANG = "selisih_kas", "piutang_karyawan"
PERLAKUAN_LABEL = {P_SELISIH: "Selisih kas", P_PIUTANG: "Piutang karyawan"}
ALASAN_MIN = 5   # K-14 (26 Okt) — alasan minimum seragam 5 huruf
EPS = 0.005
#: §7.8.8 — waktu aktif pengingat opname (sekali tulis, dokumen `system_settings.__migrations__`, pola F1).
PENANDA_AKTIF = "kb3_opname_kas_aktif_sejak"

PESAN_TIDAK_ADA = "Opname kas tidak ditemukan."
PESAN_REKENING_TIDAK_ADA = "Rekening yang dihitung tidak ditemukan."
PESAN_BUKAN_TUNAI = ("Opname kas hanya untuk rekening kas tunai. Saldo rekening bank dicocokkan lewat Rekonsiliasi "
                     "Bank.")
PESAN_FISIK_WAJIB = "Isi jumlah uang fisik yang dihitung (atau rincian pecahannya)."
PESAN_FISIK_NEGATIF = "Jumlah uang fisik tidak boleh negatif."
PESAN_PECAHAN = "Pecahan harus bernilai lebih dari 0 dengan jumlah lembar 0 atau lebih."
PESAN_PERLAKUAN = "Pilih perlakuan selisih: selisih kas atau piutang karyawan."
PESAN_PIUTANG_LEBIH = ("Piutang karyawan hanya untuk kekurangan kas (uang fisik kurang dari saldo buku). Kelebihan kas "
                       "dibukukan sebagai selisih kas.")
PESAN_KARYAWAN_WAJIB = "Pilih karyawan yang menanggung kekurangan kas."
PESAN_KARYAWAN_TIDAK_ADA = "Karyawan yang dipilih tidak ditemukan."
PESAN_ALASAN_TOLAK = f"Alasan penolakan wajib diisi (minimal {ALASAN_MIN} huruf)."
#: §7 butir 5 — tanpa jalan pintas: minta orang lain yang berizin; aturan bisa diubah Admin di Pusat Pengaturan.
PESAN_ORANG_KEDUA = ("Selisih opname kas ini harus diputuskan orang lain: Anda yang menghitungnya. Minta rekan yang "
                     "berizin menyetujui kas memutuskannya. Admin dapat mengubah aturan ini di Pengaturan › "
                     "Persetujuan › Kontrol dua orang.")
#: Perbaikan putaran 1 — Tolak juga diputus orang lain (selisih tidak bisa ditarik penghitungnya sendiri).
PESAN_TOLAK_SENDIRI = ("Opname kas ini Anda hitung sendiri, jadi tidak bisa Anda tolak sendiri. Minta rekan yang "
                       "berizin menyetujui kas menolaknya dengan alasan, lalu hitung ulang. Admin dapat mengubah aturan "
                       "ini di Pengaturan › Persetujuan › Kontrol dua orang.")
#: Tinjauan akhir Important 2 — Batal juga diputus orang lain (putusan dua orang tidak dibatalkan penghitungnya sendiri).
PESAN_BATAL_SENDIRI = ("Opname kas ini Anda hitung sendiri, jadi pembatalannya harus dilakukan orang lain. Minta rekan "
                       "yang berizin menyetujui kas membatalkannya dengan alasan. Admin dapat mengubah aturan ini di "
                       "Pengaturan › Persetujuan › Kontrol dua orang.")
PESAN_ALASAN_BATAL = f"Alasan pembatalan wajib diisi (minimal {ALASAN_MIN} huruf)."
_KATA_AKSI = {"setujui": "disetujui", "tolak": "ditolak"}


def _galat(status: int, pesan: str) -> HTTPException:
    return HTTPException(status_code=status, detail=pesan)


def _f(x: Any) -> float:
    return round(float(x or 0), 2)


def _isi(payload: Any) -> Dict[str, Any]:
    if hasattr(payload, "model_dump"):
        return payload.model_dump()
    return dict(payload or {})


def _jejak(aksi: str, actor: Dict[str, Any], catatan: str = "") -> Dict[str, Any]:
    return {"aksi": aksi, "oleh": (actor or {}).get("name", ""), "oleh_id": (actor or {}).get("id", ""),
            "pada": now_iso(), "catatan": catatan}


def _nomor(doc: Dict[str, Any]) -> str:
    return doc.get("number") or doc.get("id") or ""


def _penghitung(doc: Dict[str, Any]) -> List[str]:
    """Pembanding kontrol dua orang = penghitung (id; nama hanya bila id kosong — nama bisa kembar)."""
    p = doc.get("penghitung") or {}
    return [p.get("id") or p.get("name") or ""]


def _nominal(doc: Dict[str, Any]) -> float:
    """G2-C1 (M7 c) — nominal kontrol `selisih_kas` = |selisih yang dipotret| (toleransi
    `kontrol.selisih_kas.batas_nominal`: sampai nilai itu penghitung boleh memutus sendiri)."""
    return _f(doc.get("selisih_nominal") if doc.get("selisih_nominal") is not None else abs(_f(doc.get("selisih"))))


def _pesan_status(doc: Dict[str, Any], aksi: str) -> str:
    """Aksi `setujui` | `tolak` atas opname yang tidak lagi menunggu."""
    kata = _KATA_AKSI[aksi]
    label = STATUS_LABEL.get(doc.get("status"), doc.get("status") or "").lower()
    lagi = " lagi" if kata == label else ""
    return f"Opname kas {_nomor(doc)} sudah {label}, jadi tidak bisa {kata}{lagi}."


def _pesan_berubah(doc: Dict[str, Any]) -> str:
    """Kalah klaim (keadaan berubah di antara PERIKSA dan KLAIM, mis. sedang diputus orang lain)."""
    return f"Opname kas {_nomor(doc)} baru saja diubah orang lain. Muat ulang lalu periksa."


async def _ambil(cid: str) -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": cid or "__none__"}, {"_id": 0})
    if not doc:
        raise _galat(404, PESAN_TIDAK_ADA)
    return doc


async def saldo_buku(acc: Dict[str, Any]) -> float:
    """Saldo buku rekening SEKARANG = saldo awal + semua kas tidak-batal rekening itu (termasuk kas tanpa rekening yang
    ikut rekening tunggal jenisnya) — angka yang sama dengan saldo di Rekening & Saldo (`bank_service.list_accounts`)."""
    from services import bank_service as bs
    return bs._balance(float(acc.get("opening_balance") or 0), await bs._txns_for(acc.get("id") or ""))


# ── Pembentuk jawaban ────────────────────────────────────────────────────────────────────────────────────────────────
def _bentuk(doc: Dict[str, Any]) -> Dict[str, Any]:
    from services.cash_ledger import CASH_TYPE_LABEL
    d = safe_doc(dict(doc))
    d.pop("saga_lock", None)
    d["status_label"] = STATUS_LABEL.get(d.get("status"), d.get("status") or "")
    d["cash_type_label"] = {"kas_besar": "Kas besar"}.get(d.get("cash_type") or "") or \
        CASH_TYPE_LABEL.get(d.get("cash_type") or "", "")
    d["perlakuan_label"] = PERLAKUAN_LABEL.get(d.get("perlakuan") or "", "")
    d.setdefault("alasan_menunggu", "")   # putaran 3 — opname lama tanpa bidang ini
    d["boleh_piutang"] = _f(d.get("selisih")) < -EPS
    d["dalam_proses"] = bool(doc.get("saga_lock"))
    # PP-41 (PG-550) — kurang kas yang ditanggung karyawan: sisa yang belum dibayarnya.
    d["sisa_piutang"] = sisa_piutang(d)
    # Batal yang jurnal pembaliknya belum tuntas (Posting Gagal) → layar menawarkan "teruskan pembatalan".
    d["batal_tertunda"] = d.get("status") == BATAL and d.get("batal_gl_status") in ("pending", "failed")
    return d


def sisa_piutang(doc: Dict[str, Any]) -> float:
    """Kekurangan kas yang masih harus dibayar karyawannya (0 bila bukan piutang karyawan atau putusannya batal). Murni."""
    if doc.get("status") != DISETUJUI or doc.get("perlakuan") != P_PIUTANG:
        return 0.0
    return round(max(abs(_f(doc.get("selisih"))) - _f(doc.get("piutang_dibayar")), 0.0), 2)


async def _kas(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Kas penyesuaian opname (dibaca langsung: status & jurnal terkini, termasuk ulang dari Posting Gagal)."""
    t = None
    if doc.get("cash_id"):
        t = await db.cash_transactions.find_one({"id": doc["cash_id"]}, {"_id": 0})
    if t is None:
        t = await db.cash_transactions.find_one({"ref_type": REF_TYPE, "ref_id": doc.get("id") or "__none__",
                                                 "status": {"$ne": "void"}}, {"_id": 0})
    if not t:
        return None
    jids = [x for x in (t.get("journal_entry_id"), t.get("void_journal_entry_id")) if x]
    nomor_je = {j["id"]: j.get("number", "") async for j in db.journal_entries.find(
        {"id": {"$in": jids}}, {"_id": 0, "id": 1, "number": 1})} if jids else {}
    return {"id": t["id"], "number": t.get("number", ""), "txn_date": t.get("txn_date", ""),
            "direction": t.get("direction", ""), "amount": _f(t.get("amount")), "status": t.get("status", ""),
            "gl_status": t.get("gl_status", ""), "gl_error": t.get("gl_error", ""),
            "journal_entry_id": t.get("journal_entry_id", ""),
            "journal_number": nomor_je.get(t.get("journal_entry_id") or "", ""),
            # Batal opname: kas dibalik (`status: void`) dengan jurnal pembalik ini.
            "void_journal_entry_id": t.get("void_journal_entry_id", ""),
            "void_journal_number": nomor_je.get(t.get("void_journal_entry_id") or "", "")}


#: Status yang membawa penilaian kontrol dua orang di rincian/daftar: menunggu (Setujui/Tolak), disetujui (Batal).
_BERKONTROL = (MENUNGGU, DISETUJUI)


async def _kontrol(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Penilaian kontrol dua orang untuk `actor` (tombol Setujui jujur, kalimat sama dengan penolakan server)."""
    from services import dual_control
    out = await dual_control.periksa("selisih_kas", doc, actor, doc.get("entity_id") or "", nominal=_nominal(doc),
                                     pengaju=_penghitung(doc))
    if out.get("ditolak"):
        out["pesan"] = PESAN_ORANG_KEDUA
    # Tombol Tolak / Batal nonaktif untuk penghitung dengan kalimat yang sama dengan penolakan server (`tolak`, `batal`).
    out["tolak_pesan"] = PESAN_TOLAK_SENDIRI if out.get("ditolak") else ""
    out["batal_pesan"] = PESAN_BATAL_SENDIRI if out.get("ditolak") else ""
    return out


async def rincian(count_id: str, actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Opname + kas penyesuaian (`kas`, None bila belum/tanpa kas) + penilaian kontrol dua orang untuk `actor` (bila
    diberi dan opname menunggu — Setujui/Tolak — atau disetujui — Batal)."""
    doc = await _ambil(count_id)
    out = _bentuk(doc)
    out["kas"] = await _kas(doc)
    out["potret_basi"] = await _potret_basi(doc) if doc.get("status") == MENUNGGU else ""   # putaran 3
    if actor is not None and doc.get("status") in _BERKONTROL:
        out["kontrol"] = await _kontrol(doc, actor)
    return out


async def daftar(entity_ids: List[str], *, status: str = "", account_id: str = "", perlakuan: str = "", q: str = "",
                 page: int = 1, page_size: int = 25, actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`GET /api/cash-counts` — opname PT dalam cakupan (terbaru dulu), berhalaman. `perlakuan=piutang_karyawan` = daftar
    piutang karyawan dari opname (§7.8.6). `q` = nomor / rekening / penghitung / karyawan / catatan. Baris menunggu
    dan disetujui membawa penilaian kontrol untuk `actor`."""
    query: Dict[str, Any] = {"entity_id": {"$in": list(entity_ids or [])}}
    if status:
        query["status"] = status
    if account_id:
        query["account_id"] = account_id
    if perlakuan:
        query["perlakuan"] = perlakuan
    teks = (q or "").strip()
    if teks:
        rx = {"$regex": re.escape(teks), "$options": "i"}
        query["$or"] = [{"number": rx}, {"account_name": rx}, {"penghitung.name": rx}, {"karyawan_nama": rx},
                        {"catatan": rx}]
    page, page_size = max(1, int(page or 1)), max(1, min(int(page_size or 25), MAX_PAGE_SIZE))
    total = await db[COLL].count_documents(query)
    rows = await db[COLL].find(query, {"_id": 0}).sort([("dihitung_pada", -1), ("id", -1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    items = []
    for r in rows:
        d = _bentuk(r)
        d["potret_basi"] = await _potret_basi(r) if r.get("status") == MENUNGGU else ""   # putaran 3
        if actor is not None and r.get("status") in _BERKONTROL:
            d["kontrol"] = await _kontrol(r, actor)
        items.append(d)
    return {"items": items, "total": total, "page": page, "page_size": page_size,
            "has_more": page * page_size < total,
            "statuses": [{"value": k, "label": v} for k, v in STATUS_LABEL.items()],
            "perlakuan": [{"value": k, "label": v} for k, v in PERLAKUAN_LABEL.items()]}


# ── Hitung ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def rekening_tunai(account_id: str) -> Dict[str, Any]:
    """Rekening yang dihitung: ada, tunai, aktif — selain itu 400 berkalimat. Pemeriksaan PT dalam penugasan di rute."""
    from services import bank_service as bs
    from services.cash_entity_service import assert_owned
    acc = await db.bank_accounts.find_one({"id": (account_id or "").strip() or "__none__"}, {"_id": 0})
    if not acc:
        raise _galat(400, PESAN_REKENING_TIDAK_ADA)
    assert_owned(acc.get("entity_id"), what="Opname kas")   # kas tingkat grup sudah dihapus (E7.4) → 409 berkalimat
    if acc.get("account_type") != "cash":
        raise _galat(400, PESAN_BUKAN_TUNAI)
    if not bs._aktif(acc):
        raise _galat(400, f"Rekening {acc.get('name') or acc['id']} tidak aktif. Aktifkan dulu di Rekening & Saldo atau "
                          "pilih rekening lain.")
    return acc


def _pecahan(isian: Any) -> List[Dict[str, Any]]:
    out = []
    for p in isian or []:
        p = _isi(p)
        nilai, lembar = _f(p.get("nilai")), p.get("lembar")
        try:
            lembar = int(lembar or 0)
        except (TypeError, ValueError):
            raise _galat(400, PESAN_PECAHAN) from None
        if nilai <= EPS or lembar < 0:
            raise _galat(400, PESAN_PECAHAN)
        out.append({"nilai": nilai, "lembar": lembar, "subtotal": _f(nilai * lembar)})
    return out


def _jumlah_fisik(p: Dict[str, Any], pecahan: List[Dict[str, Any]]) -> float:
    total = _f(sum(x["subtotal"] for x in pecahan))
    if p.get("jumlah_fisik") is None or str(p.get("jumlah_fisik")).strip() == "":
        if not pecahan:
            raise _galat(400, PESAN_FISIK_WAJIB)
        return total
    try:
        fisik = _f(p.get("jumlah_fisik"))
    except (TypeError, ValueError):
        raise _galat(400, PESAN_FISIK_WAJIB) from None
    if fisik < 0:
        raise _galat(400, PESAN_FISIK_NEGATIF)
    if pecahan and abs(fisik - total) > EPS:
        raise _galat(400, f"Jumlah fisik {rupiah(fisik)} tidak sama dengan total rincian pecahan {rupiah(total)}. "
                          "Periksa lagi hitungannya.")
    return fisik


async def _tolak_bila_masih_menunggu(acc: Dict[str, Any]) -> None:
    lama = await db[COLL].find_one({"account_id": acc["id"], "status": MENUNGGU}, {"_id": 0, "number": 1, "id": 1})
    if lama:
        raise _galat(409, f"Opname {_nomor(lama)} untuk rekening {acc.get('name') or acc['id']} masih menunggu "
                          "keputusan selisih. Putuskan dulu (setujui atau tolak) sebelum menghitung ulang.")


async def buat(payload: Any, actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST /api/cash-counts` — catat hitungan fisik; saldo buku dipotret sekarang. Selisih 0 → `selesai`; selain itu
    `menunggu_persetujuan` (pemegang `cash.approve` PT itu diberi tahu). PT = PT rekening (rute memastikan PT dalam
    penugasan)."""
    from core_utils import next_doc_number
    from services import bank_service as bs
    from services.book_date import tanggal_buku
    p = _isi(payload)
    # ── PERIKSA ──
    acc = await rekening_tunai(p.get("account_id"))
    pecahan = _pecahan(p.get("pecahan"))
    fisik = _jumlah_fisik(p, pecahan)
    await _tolak_bila_masih_menunggu(acc)
    eid = acc.get("entity_id") or ""
    # Temuan tangkapan A (R7) — PT punya ≥ 2 rekening jenis ini DAN kas lama tanpa rekening jenis ini: saldo buku belum
    # pasti, potretnya akan salah → ditahan (Setujui memakai potret ini, jadi cukup di sini).
    belum_pasti = await bs.pesan_saldo_belum_pasti(eid, bs.account_cash_type(acc))
    if belum_pasti:
        raise _galat(409, belum_pasti)
    # G2-fix putaran 4 — urutan keputusan rekening dibaca SEBELUM saldo (lihat `COLL_URUTAN`); waktu potret = cadangan.
    urutan_potret = await _urutan(acc["id"])
    potret_pada = now_iso()                 # G2-fix (tinjauan ulang Z-I3) — waktu potret, SEBELUM saldo dibaca
    buku = await saldo_buku(acc)            # POTRET saldo buku saat dihitung (§7.8.3)
    selisih = _f(fisik - buku)
    if abs(selisih) <= EPS:
        selisih = 0.0
    now = now_iso()
    penghitung = {"id": (actor or {}).get("id") or "", "name": (actor or {}).get("name") or ""}
    status = SELESAI if selisih == 0 else MENUNGGU
    toleransi = await _toleransi_sendiri(eid, _f(abs(selisih))) if selisih else None
    if selisih == 0:
        catat = "tanpa selisih"
    elif toleransi:
        catat = f"selisih {rupiah(selisih)} dalam toleransi {rupiah(toleransi)}"
    else:
        catat = f"selisih {rupiah(selisih)} menunggu persetujuan orang kedua"
    doc: Dict[str, Any] = {
        "id": new_id("opk"), "number": "", "entity_id": eid, "status": status,
        "account_id": acc["id"], "account_name": acc.get("name") or "", "cash_type": bs.account_cash_type(acc),
        "tanggal": tanggal_buku(), "dihitung_pada": now, "potret_pada": potret_pada, "urutan_potret": urutan_potret,
        # Putaran 5 (keputusan lead) — urutan rekening yang SAMA dengan uang fisik opname ini sesudah diputus: selesai =
        # potretnya; disetujui = urutan sesudah kasnya tersimpan (`_bukukan`). Urutan sekarang lebih besar → hitung ulang.
        "urutan_putus": urutan_potret if status == SELESAI else None,
        "saldo_buku": _f(buku),
        "jumlah_fisik": fisik,
        "pecahan": pecahan, "selisih": selisih, "selisih_nominal": _f(abs(selisih)),
        "arah_selisih": "" if selisih == 0 else ("lebih" if selisih > 0 else "kurang"),
        "catatan": str(p.get("catatan") or "").strip()[:500], "penghitung": penghitung,
        "perlakuan": "", "karyawan_id": "", "karyawan_nama": "", "karyawan_kode": "",
        "cash_id": "", "cash_number": "", "terbit_error": "", "alasan_menunggu": "", "alasan_tolak": "",
        "created_by": penghitung["name"], "created_by_id": penghitung["id"], "created_at": now, "updated_at": now,
        "jejak": [_jejak("hitung", actor, catat)],
    }
    # ── NIAT ──
    doc["number"] = await next_doc_number(COLL, "number", "OPK-", entity_id=eid)
    await db[COLL].insert_one(dict(doc))
    if status == MENUNGGU and toleransi:
        # G2-fix (M7 c) — dibukukan penghitung sendiri (`_bukukan_sendiri`: Aturan Persetujuan, kunci per rekening,
        # opname lain sesudah potret, lalu jalur Setujui yang sama), perlakuan selisih kas. Tidak terjadi → tanpa kas,
        # opname menunggu orang kedua seperti sebelum paket ini: alasan biasa di `alasan_menunggu`, kegagalan (periode,
        # akun, galat) di `terbit_error`.
        jenis, alasan = await _bukukan_sendiri(doc, actor, toleransi)
        if not jenis:
            return await rincian(doc["id"])
        logger.warning("[cash_count] %s tidak dibukukan sendiri (%s): %s", doc["number"], jenis, alasan)
        # Putaran 3 — alasan biasa (aturan, rekening sibuk, potret basi) BUKAN kegagalan terbit kas: bidang sendiri,
        # supaya layar tidak menawarkan "Setujui lagi" untuknya.
        bidang = "alasan_menunggu" if jenis == MENUNGGU_ALASAN else "terbit_error"
        await db[COLL].update_one({"id": doc["id"], "status": MENUNGGU}, {
            "$set": {bidang: str(alasan)[:300], "updated_at": now_iso()},
            "$push": {"jejak": _jejak("hitung", actor, f"tidak dibukukan sendiri — {str(alasan)[:200]} "
                                                       "Menunggu persetujuan orang kedua.")}})
    if status == MENUNGGU:
        from services import notification_service as ns
        await _beritahu(ns.notify_opname_selisih_menunggu, doc)
    return await rincian(doc["id"])


# ── Pemberitahuan ────────────────────────────────────────────────────────────────────────────────────────────────────
async def _beritahu(coro_fn, *args, **kw) -> None:
    """Pemberitahuan sesudah keadaan tercatat: gagal apa pun hanya dicatat, tidak pernah menggagalkan tindakannya."""
    try:
        await coro_fn(*args, **kw)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[cash_count] pemberitahuan gagal: %s", exc)


async def _beritahu_diputus(doc: Dict[str, Any], hasil: str, actor: Dict[str, Any], alasan: str = "",
                            kas_number: str = "") -> None:
    from services import notification_service as ns
    await _beritahu(ns.notify_opname_diputus, doc, hasil=hasil, oleh=actor or {}, alasan=alasan,
                    kas_number=kas_number)


# ── Setujui ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _karyawan(entity_id: str, karyawan_id: str) -> Dict[str, Any]:
    """Karyawan HR PT pemilik rekening (§7.8.6) — selain itu 400 berkalimat."""
    from services.cash_ledger import _nama_pt
    kid = (karyawan_id or "").strip()
    if not kid:
        raise _galat(400, PESAN_KARYAWAN_WAJIB)
    emp = await db.hr_employees.find_one({"id": kid}, {"_id": 0, "id": 1, "code": 1, "name": 1, "entity_id": 1})
    if not emp:
        raise _galat(400, PESAN_KARYAWAN_TIDAK_ADA)
    if (emp.get("entity_id") or "") != entity_id:
        raise _galat(400, f"{emp.get('name') or kid} bukan karyawan {await _nama_pt(entity_id)}. Pilih karyawan PT "
                          "pemilik rekening.")
    return emp


def _perlakuan(doc: Dict[str, Any], isian: Dict[str, Any]) -> str:
    pilih = str(isian.get("perlakuan") or "").strip()
    if pilih not in PERLAKUAN_LABEL:
        raise _galat(400, PESAN_PERLAKUAN)
    if pilih == P_PIUTANG and _f(doc.get("selisih")) > 0:
        raise _galat(400, PESAN_PIUTANG_LEBIH)
    return pilih


async def _pengganti(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Opname LEBIH BARU untuk rekening yang sama (dihitung sesudahnya, belum ditolak) — bila ada, opname `doc` sudah
    digantikan: selisih rekening diputus dari opname terbaru (dua opname menunggu tidak pernah dibukukan dua kali)."""
    kunci = (doc.get("dihitung_pada") or "", _nomor(doc))
    rows = await db[COLL].find({"account_id": doc.get("account_id") or "__none__", "id": {"$ne": doc["id"]},
                                "status": {"$in": list(TERHITUNG)},
                                "dihitung_pada": {"$gte": doc.get("dihitung_pada") or ""}},
                               {"_id": 0, "id": 1, "number": 1, "dihitung_pada": 1}).to_list(50)
    baru = [r for r in rows if (r.get("dihitung_pada") or "", _nomor(r)) > kunci]
    return max(baru, key=lambda r: (r.get("dihitung_pada") or "", _nomor(r))) if baru else None


def _rencana(doc: Dict[str, Any], perlakuan: str, emp: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Kas penyesuaian dari selisih YANG DIPOTRET. Murni."""
    from services import gl_service as gl
    selisih = _f(doc.get("selisih"))
    nomor, rek = _nomor(doc), doc.get("account_name") or ""
    if selisih > 0:
        arah, kata = "in", "Kelebihan"
    else:
        arah, kata = "out", "Kekurangan"
    ket = f"{kata} kas opname {nomor} ({rek})"
    if perlakuan == P_PIUTANG:
        lawan, kategori = gl.ACC_PIUTANG_KURANG_KAS, "piutang karyawan"
        ket += f" — piutang karyawan {(emp or {}).get('name') or ''} ({(emp or {}).get('code') or ''})"
    else:
        lawan, kategori = gl.ACC_SELISIH_KAS, "selisih kas"
    return {"direction": arah, "amount": _f(abs(selisih)), "contra": lawan, "category": kategori, "description": ket}


async def _periksa_terbit(doc: Dict[str, Any], rencana: Dict[str, Any]) -> None:
    """PERIKSA ulang tanpa tulisan sebelum kas terbit: rekening masih aktif milik PT, jurnal (akun aktif, periode tanggal
    hitung) lolos pemeriksa yang sama dengan `_insert_entry`. Gagal → 409 berkalimat; opname tetap menunggu."""
    from services import cash_ledger as cl
    from services import gl_service as gl
    eid, nomor, tgl = doc.get("entity_id") or "", _nomor(doc), doc.get("tanggal") or ""
    tetap = "Opname tetap menunggu."
    try:
        rek = await cl.periksa_rekening(eid, doc.get("account_id") or "", doc.get("cash_type") or "")
    except cl.CashRejected as exc:
        raise _galat(409, f"{exc.detail} {tetap}") from exc
    kas = rek["account_code"]
    dr, cr = (kas, rencana["contra"]) if rencana["direction"] == "in" else (rencana["contra"], kas)
    lines = [{"account_code": dr, "debit": rencana["amount"], "credit": 0.0, "description": rencana["description"]},
             {"account_code": cr, "debit": 0.0, "credit": rencana["amount"], "description": rencana["description"]}]
    try:
        await gl.preflight_entry(lines=lines, entity_id=eid, date=tgl, source_type="cash_transaction")
    except gl.ClosedPeriodError as exc:
        raise _galat(409, f"{exc} Selisih opname {nomor} dibukukan pada tanggal hitung ({tgl}); buka kembali periode "
                          f"itu atau tolak opname ini lalu hitung ulang. {tetap}") from exc
    except ValueError as exc:   # JournalValidationError dkk.
        raise _galat(409, f"Jurnal selisih opname {nomor} belum bisa diterbitkan: {exc} {tetap}") from exc


async def _tolak_bila_kas_lain(doc: Dict[str, Any], perlakuan: str, emp: Optional[Dict[str, Any]]) -> None:
    """Persetujuan yang terhenti SESUDAH kas penyesuaian tercatat (kunci dilepas admin) diteruskan dengan Setujui ulang
    (kas yang sama, id tetap dari rujukan). Perlakuan/karyawan yang berbeda dari kas itu → 409: kas yang ada tidak
    diubah diam-diam dan dokumen tidak mencatat perlakuan yang berbeda dari jurnalnya."""
    kas = await db.cash_transactions.find_one({"ref_type": REF_TYPE, "ref_id": doc["id"], "status": {"$ne": "void"}},
                                              {"_id": 0, "number": 1, "perlakuan": 1, "karyawan_id": 1})
    if not kas:
        return
    if (kas.get("perlakuan") or "") != perlakuan or (kas.get("karyawan_id") or "") != ((emp or {}).get("id") or ""):
        lama = PERLAKUAN_LABEL.get(kas.get("perlakuan") or "", kas.get("perlakuan") or "-").lower()
        raise Menunggu409( f"Kas penyesuaian {kas.get('number', '')} dari opname {_nomor(doc)} sudah tercatat dengan "
                          f"perlakuan {lama}. Setujui ulang dengan perlakuan (dan karyawan) yang sama untuk menuntaskan "
                          f"opname ini, lalu pakai Batalkan opname {_nomor(doc)} di Opname Kas bila perlakuannya "
                          "keliru.")


async def _tolak_bila_digantikan(doc: Dict[str, Any]) -> None:
    baru = await _pengganti(doc)
    if baru:
        raise Menunggu409( f"Opname {_nomor(doc)} sudah digantikan opname {_nomor(baru)} yang dihitung sesudahnya. "
                          "Tolak opname ini; selisih rekening diputus dari opname terbaru.")


async def _klaim(doc: Dict[str, Any], aksi: str, langkah: str, actor: Dict[str, Any],
                 niat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """KLAIM berprasyarat status `menunggu_persetujuan`. Kalah karena status sudah berubah → 409 yang menyebut keadaan
    barunya; sedang diproses orang lain → 409 `SAGA_IN_PROGRESS` dari `atomic_claim`."""
    from services import atomic_claim as _saga
    try:
        return await _saga.claim(COLL, doc["id"], langkah, precondition={"status": MENUNGGU},
                                 actor=(actor or {}).get("name") or "", detail=_pesan_berubah(doc), niat=niat)
    except HTTPException as exc:
        segar = await db[COLL].find_one({"id": doc["id"]}, {"_id": 0}) or {}
        if isinstance(exc.detail, str) and segar.get("status") in (DISETUJUI, DITOLAK, SELESAI, BATAL):
            raise _galat(409, _pesan_status(segar, aksi)) from exc
        raise


async def _toleransi_sendiri(entity_id: str, nominal: float) -> Optional[float]:
    """G2-fix (tinjauan akhir izin Important 3; keputusan pemilik M7 c) — toleransi selisih opname yang DIBUKUKAN
    penghitung sendiri saat hitungan disimpan: `kontrol.selisih_kas.batas_nominal` PT (> 0) bila `min_orang` = 1 dan
    |selisih| tidak butuh orang kedua (`dual_control.butuh_orang_kedua`, satu penilai). → batas (Rp), atau None (di atas
    toleransi, toleransi 0 = tidak dipakai, atau dua orang untuk semua selisih → menunggu orang kedua)."""
    from services import dual_control
    try:
        n = await dual_control.nilai_aksi("selisih_kas", entity_id)
        batas = _f(n["batas_nominal"])   # nilai efektif (galat baca → bawaan registry, `dual_control._nilai`)
        if str(n.get("min_orang")) != "1" or batas <= EPS or nominal <= EPS:
            return None
        if await dual_control.butuh_orang_kedua("selisih_kas", entity_id, nominal):
            return None
        return batas
    except Exception as exc:  # noqa: BLE001 — ragu → jalur dua orang (yang paling aman)
        logger.warning("[cash_count] toleransi selisih %s gagal dibaca: %s", entity_id, exc)
        return None


#: G2-fix (tinjauan ulang Z-I3; putaran 4) — kunci per REKENING untuk SEMUA jalur yang mengubah saldo buku rekening lewat
#: opname: pembukuan sendiri (`_bukukan_sendiri`), Setujui, dan Batal (`_pegang_rekening`). Dua keputusan opname satu
#: rekening tidak pernah berjalan bersamaan. Pola `petty_float_locks` (PK-11): satu dokumen ber-`_id` = id rekening,
#: kunci basi (proses mati) diambil alih sesudah `KUNCI_BASI_DETIK`, dilepas dengan token — bukan `saga_lock` di dokumen
#: rekening.
COLL_KUNCI = "cash_count_locks"
KUNCI_BASI_DETIK = 300
#: G2-fix putaran 4 (keputusan lead) — URUTAN KEPUTUSAN per rekening (`_id` = id rekening, bidang `urutan`): dinaikkan
#: SESUDAH kas penyesuaian opname tersimpan (`_bukukan`) dan SESUDAH pembalikannya (`_batal`), di bawah kunci rekening.
#: Hitung membaca urutan SEBELUM membaca saldo buku (`urutan_potret`); `_bukukan` menolak 409 potret basi bila urutan
#: sekarang ≠ `urutan_potret`. Karena urutan dibaca sebelum saldo dan dinaikkan sesudah kas tersimpan, salah-POSITIF
#: mungkin (opname dinilai basi padahal saldonya sudah memuat kas itu → orang kedua menolak, hitung ulang), salah-NEGATIF
#: tidak: bila potret saldo tidak memuat kas X, urutan pun dibaca sebelum X menaikkannya. Dulu (putaran 3) dibandingkan
#: dengan stempel waktu kas yang diambil SEBELUM kas tersimpan — jendela itu meloloskan kas ganda. Opname lama tanpa
#: `urutan_potret` memakai cek stempel waktu (`_potret_basi_stempel`) sebagai cadangan.
#: Putaran 5 (N4) — kunci rekening yang basi (> `KUNCI_BASI_DETIK`) bisa diambil alih selagi pemegang pertama masih hidup
#: dan sudah memeriksa urutan. Karena itu tiap keputusan memajukan urutan dengan PAGAR compare-and-set pada nilai yang
#: diperiksanya (`_majukan_urutan`) SEBELUM kas/pembalikan ditulis — gagal → 409 tanpa tulisan — lalu menaikkannya lagi
#: SESUDAH tulisan tersimpan (`_naikkan_urutan`; Hitung yang membaca urutan di antara keduanya tetap basi). Jendela di
#: antara pagar dan tulisan itu sendiri ditutup klaim opname yang sedang diputus: `_belum_tuntas_lain` menahan keputusan
#: lain selama klaim Setujui/Batal opname lain di rekening ini masih terpasang (klaim `saga_lock` tidak kedaluwarsa
#: sendiri; dilepas admin di Kunci Saga).
COLL_URUTAN = "cash_count_urutan"
#: Langkah klaim opname (`atomic_claim`) yang mengubah saldo buku rekening — klaim yang masih terpasang = sedang diputus.
LANGKAH_KEPUTUSAN = ("cash_count_approve", "cash_count_cancel")
PESAN_ATURAN = ("Aturan Persetujuan selisih opname kas di PT ini menyebut pemutus tertentu untuk nilai selisih ini — "
                "selisih diputus pemutus itu, tidak dibukukan sendiri.")
PESAN_REKENING_SIBUK = "Opname lain pada rekening ini sedang dibukukan bersamaan — selisih ini diputus orang kedua."
PESAN_REKENING_DIPROSES = ("Opname lain pada rekening ini sedang dibukukan, disetujui, atau dibatalkan — tunggu sebentar "
                           "lalu coba lagi.")
#: Keadaan sementara (PK-12): jawaban 409 ini tidak disimpan penyimpan idempotensi — kirim ulang berjalan.
HEADER_ULANG = {"X-Idempotency-Retry": "true"}
#: Hasil `_bukukan_sendiri` (selain "" = dibukukan): alasan biasa → `alasan_menunggu`; kegagalan → `terbit_error`.
MENUNGGU_ALASAN, MENUNGGU_GAGAL = "alasan", "gagal"
#: Putaran 3 — potret saldo opname yang menunggu sudah basi.
PESAN_POTRET_BASI = ("Saldo buku opname {nomor} sudah berubah sejak dihitung ({sebab} sesudahnya) — tolak lalu hitung "
                     "ulang.")
SEBAB_URUTAN = "opname lain di rekening ini disetujui atau dibatalkan"
#: Putaran 5 (N3) — kalimat penahan `_belum_tuntas_lain` menyebut opname penahan dan TINDAKAN yang menuntaskannya.
PESAN_SEDANG_DIPUTUS = ("Opname {lain} pada rekening ini sedang {kata} — tunggu sebentar lalu {aksi} opname {nomor} "
                        "lagi. Bila beberapa menit kemudian masih tertahan, minta admin melepas kunci opname {lain} di "
                        "Pengaturan › Kunci Saga.")
PESAN_KAS_BELUM_TUNTAS = ("Opname {lain} pada rekening ini belum tuntas: kas penyesuaiannya {kas} sudah tercatat. "
                          "Setujui ulang opname {lain} di Opname Kas untuk menuntaskannya, lalu {aksi} opname {nomor}.")
PESAN_BATAL_TERTUNDA = ("Pembatalan opname {lain} pada rekening ini belum tuntas (kas penyesuaiannya belum selesai "
                        "dibalik). Pakai Teruskan pembatalan pada opname {lain} di Opname Kas, lalu {aksi} opname "
                        "{nomor}.")
PESAN_BATAL_GAGAL = ("Pembatalan opname {lain} pada rekening ini belum tuntas: jurnal pembalik kasnya gagal{galat}. "
                     "Ulangi dari Keuangan › Posting Gagal (jenis Pembatalan Opname Kas) atau pakai Teruskan pembatalan "
                     "pada opname {lain} di Opname Kas, lalu {aksi} opname {nomor}.")


class Menunggu409(HTTPException):
    """409 yang BUKAN kegagalan terbit kas (opname digantikan / berubah / sedang diproses, kas lain, potret basi, opname
    lain belum tuntas atau sedang diputus, rekening sedang diproses, pagar urutan gagal). Pembukuan sendiri mencatatnya di
    `alasan_menunggu`; Setujui/Batal menjawab 409 seperti biasa."""

    def __init__(self, detail: Any, headers: Optional[Dict[str, str]] = None) -> None:
        super().__init__(status_code=409, detail=detail, headers=headers)

    @classmethod
    def dari(cls, exc: HTTPException) -> "Menunggu409":
        return cls(exc.detail, getattr(exc, "headers", None))


class PotretBasi(Menunggu409):
    """409 potret basi dari `_bukukan` (Setujui maupun pembukuan sendiri)."""

    def __init__(self, pesan: str) -> None:
        super().__init__(pesan)


async def _urutan_baris(account_id: str) -> Dict[str, Any]:
    return await db[COLL_URUTAN].find_one({"_id": account_id or "__none__"}) or {}


async def _urutan(account_id: str) -> int:
    """Urutan keputusan opname rekening saat ini (0 = belum pernah)."""
    return int((await _urutan_baris(account_id)).get("urutan") or 0)


async def _naikkan_urutan(account_id: str, sebab: str) -> int:
    """Naikkan urutan keputusan rekening — dipanggil di bawah kunci rekening, SESUDAH kas/pembalikan tersimpan.
    `sebab` = kalimat keputusan terakhir ("opname X disetujui" / "… dibatalkan") untuk pesan potret basi. → urutan baru
    (putaran 5: dicatat sebagai `urutan_putus` opname yang disetujui)."""
    from pymongo import ReturnDocument
    baris = await db[COLL_URUTAN].find_one_and_update(
        {"_id": account_id or "__none__"},
        {"$inc": {"urutan": 1}, "$set": {"diubah_pada": now_iso(), "sebab": sebab[:120]}},
        upsert=True, return_document=ReturnDocument.AFTER)
    return int((baris or {}).get("urutan") or 0)


async def _majukan_urutan(account_id: str, dari: int, sebab: str) -> bool:
    """Putaran 5 (N4) — PAGAR sebelum kas/pembalikan ditulis: urutan rekening naik HANYA bila masih `dari` (nilai yang
    diperiksa pemanggil di bawah kunci rekening). False = keputusan lain tercatat sesudah pemeriksaan itu (mis. kunci
    rekening basi diambil alih proses lain selagi pemanggil macet) → pemanggil menjawab 409 tanpa menulis apa pun."""
    from pymongo.errors import DuplicateKeyError
    acc = account_id or "__none__"
    ubah = {"$inc": {"urutan": 1}, "$set": {"diubah_pada": now_iso(), "sebab": sebab[:120]}}
    if int(dari or 0) > 0:
        res = await db[COLL_URUTAN].update_one({"_id": acc, "urutan": int(dari)}, ubah)
        return res.matched_count == 1
    try:   # urutan 0 = baris belum ada: sisip (baris yang sudah ada dengan urutan lain → kunci ganda = gagal)
        await db[COLL_URUTAN].update_one({"_id": acc, "urutan": {"$in": [0, None]}}, ubah, upsert=True)
    except DuplicateKeyError:
        return False
    return True


async def _kas_sendiri(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Kas penyesuaian opname `doc` sendiri (tidak batal) — ada = Setujui/pembukuan terhenti sesudah kas tercatat."""
    return await db.cash_transactions.find_one({"ref_type": REF_TYPE, "ref_id": doc.get("id") or "__none__",
                                                "status": {"$ne": "void"}}, {"_id": 0, "id": 1, "number": 1})


async def _potret_basi_stempel(doc: Dict[str, Any]) -> str:
    """CADANGAN untuk opname lama tanpa `urutan_potret` (putaran 3): opname LAIN di rekening yang sama yang disetujui
    atau dibatalkan, atau kas opname lain yang terbit, SESUDAH saldo buku `doc` dipotret (`potret_pada`; lama tanpanya:
    `dihitung_pada` / `created_at`). Stempel diambil sebelum kas tersimpan, jadi ada jendela kecil — opname baru memakai
    urutan keputusan (`COLL_URUTAN`)."""
    batas = doc.get("potret_pada") or doc.get("dihitung_pada") or doc.get("created_at") or ""
    acc = doc.get("account_id") or "__none__"
    if not batas:
        return ""
    lain = await db[COLL].find_one(
        {"account_id": acc, "id": {"$ne": doc.get("id")},
         "$or": [{"disetujui_pada": {"$gte": batas}}, {"dibatalkan_pada": {"$gte": batas}},
                 {"batal_selesai_pada": {"$gte": batas}}]},
        {"_id": 0, "number": 1, "id": 1, "dibatalkan_pada": 1, "batal_selesai_pada": 1}, sort=[("updated_at", -1)])
    if lain:
        batal = str(lain.get("dibatalkan_pada") or lain.get("batal_selesai_pada") or "") >= batas
        sebab = f"opname {_nomor(lain)} {'dibatalkan' if batal else 'disetujui'}"
    else:
        kas = await db.cash_transactions.find_one(
            {"ref_type": REF_TYPE, "account_id": acc, "ref_id": {"$ne": doc.get("id")}, "created_at": {"$gte": batas}},
            {"_id": 0, "number": 1, "cash_count_number": 1})
        if not kas:
            return ""
        sebab = f"kas {kas.get('number') or ''} opname {kas.get('cash_count_number') or ''} terbit".replace("  ", " ")
    return PESAN_POTRET_BASI.format(nomor=_nomor(doc), sebab=sebab)


def _pagar_sendiri(doc: Dict[str, Any], baris: Dict[str, Any]) -> bool:
    """G7-T3 — Setujui yang prosesnya mati sesudah PAGAR dan sebelum kas: urutan yang sekarang adalah kenaikan opname ini
    sendiri (belum ada keputusan lain sesudahnya), jadi potretnya masih berlaku saat dilanjutkan. Hanya untuk dokumen yang
    klaim Setujunya masih terpasang."""
    return (_langkah_klaim(doc) == "cash_count_approve" and doc.get("urutan_potret") is not None
            and int(baris.get("urutan") or 0) == int(doc["urutan_potret"]) + 1
            and baris.get("sebab") == f"opname {_nomor(doc)} disetujui"[:120])


async def _potret_basi(doc: Dict[str, Any]) -> str:
    """Kalimat potret basi, "" bila potret saldo `doc` masih berlaku. Kas `doc` sendiri sudah tercatat (Setujui terhenti
    sesudah kas — putaran 4 P3) → "" (meneruskan saga tidak menerbitkan kas baru, Setujui ulang harus bisa menuntaskannya).
    Opname ber-`urutan_potret` → urutan keputusan rekening (`COLL_URUTAN`); opname lama → `_potret_basi_stempel`."""
    if await _kas_sendiri(doc):
        return ""
    if doc.get("urutan_potret") is None:
        return await _potret_basi_stempel(doc)
    baris = await _urutan_baris(doc.get("account_id") or "")
    if int(baris.get("urutan") or 0) != int(doc["urutan_potret"]) and not _pagar_sendiri(doc, baris):
        return PESAN_POTRET_BASI.format(nomor=_nomor(doc), sebab=baris.get("sebab") or SEBAB_URUTAN)
    return ""


def _langkah_klaim(doc: Dict[str, Any]) -> str:
    from services import atomic_claim as _saga
    return str((doc.get(_saga.LOCK) or {}).get("action") or "")


async def _belum_tuntas_lain(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Opname LAIN di rekening yang sama yang keputusannya belum tuntas: SEDANG diputus (klaim Setujui/Batal masih
    terpasang — putaran 5 N4: menutup jendela di antara pagar urutan dan tulisan kas/pembalikan), menunggu tetapi kasnya
    sudah tercatat (`kas_sendiri` diisi), atau batal dengan pembalik tertunda. Urutan keputusan mungkin belum naik
    untuknya (proses mati di sela), jadi opname `doc` tidak diputus/dibatalkan sampai yang itu dituntaskan."""
    from services import atomic_claim as _saga
    acc = doc.get("account_id") or "__none__"
    async for o in db[COLL].find({"account_id": acc, "id": {"$ne": doc.get("id")},
                                  "$or": [{"status": MENUNGGU},
                                          {"status": BATAL, "batal_gl_status": {"$in": ["pending", "failed"]}},
                                          {f"{_saga.LOCK}.action": {"$in": list(LANGKAH_KEPUTUSAN)}}]},
                                 {"_id": 0, "id": 1, "number": 1, "status": 1, "batal_gl_status": 1,
                                  "batal_gl_error": 1, _saga.LOCK: 1}):
        if _langkah_klaim(o) in LANGKAH_KEPUTUSAN:
            return o
        if o.get("status") == BATAL and o.get("batal_gl_status") in ("pending", "failed"):
            return o
        if o.get("status") == MENUNGGU:
            kas = await _kas_sendiri(o)
            if kas:
                return {**o, "kas_sendiri": kas}
    return None


def _pesan_belum_tuntas(lain: Dict[str, Any], doc: Dict[str, Any], aksi: str) -> str:
    """Putaran 5 (N3) — kalimat penahan yang menyebut opname penahan dan tindakan yang menuntaskannya. `aksi` = kata
    kerja keputusan yang tertahan ("putuskan" / "batalkan")."""
    isi = {"lain": _nomor(lain), "nomor": _nomor(doc), "aksi": aksi}
    langkah = _langkah_klaim(lain)
    if langkah in LANGKAH_KEPUTUSAN:
        kata = "dibatalkan" if langkah == "cash_count_cancel" else "diputus"
        return PESAN_SEDANG_DIPUTUS.format(kata=kata, **isi)
    if lain.get("status") == BATAL:
        if lain.get("batal_gl_status") == "failed":
            galat = str(lain.get("batal_gl_error") or "").strip()
            return PESAN_BATAL_GAGAL.format(galat=f" ({galat[:160]})" if galat else "", **isi)
        return PESAN_BATAL_TERTUNDA.format(**isi)
    return PESAN_KAS_BELUM_TUNTAS.format(kas=(lain.get("kas_sendiri") or {}).get("number") or "", **isi)


async def _tolak_bila_belum_tuntas(doc: Dict[str, Any], aksi: str) -> None:
    """Opname lain di rekening ini belum tuntas → 409 (`Menunggu409`). Sedang diputus = keadaan sementara → jawaban tidak
    disimpan penyimpan idempotensi (`HEADER_ULANG`), kirim ulang berjalan."""
    lain = await _belum_tuntas_lain(doc)
    if lain:
        ulang = dict(HEADER_ULANG) if _langkah_klaim(lain) in LANGKAH_KEPUTUSAN else None
        raise Menunggu409(_pesan_belum_tuntas(lain, doc, aksi), ulang)


async def _tolak_bila_potret_basi(doc: Dict[str, Any]) -> None:
    """Dipanggil `_bukukan` (di bawah kunci rekening) sebelum dan sesudah klaim opname. Kas opname ini sendiri sudah
    tercatat → lolos (Setujui ulang menuntaskan saganya). Putaran 5 (N3): penahan DULU — selama opname lain belum tuntas,
    tolak-lalu-hitung-ulang sia-sia (potret baru ikut basi saat opname itu dituntaskan), jadi kalimatnya menunjuk tindakan
    yang menuntaskan opname penahan; baru sesudah itu potret basi."""
    if await _kas_sendiri(doc):
        return
    await _tolak_bila_belum_tuntas(doc, "putuskan")
    pesan = await _potret_basi(doc)
    if pesan:
        raise PotretBasi(pesan)


async def _berubah_sesudah_potret(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Opname LAIN pada rekening yang sama (kecuali yang ditolak) yang disimpan atau berubah (dibukukan, dibatalkan)
    SESUDAH saldo buku opname `doc` dipotret — bila ada, `doc` mungkin bukan hitungan terbaru, jadi selisihnya tidak
    dibukukan otomatis (pembukuan sendiri saja; Setujui memakai `_tolak_bila_potret_basi`). Terbaru dulu."""
    batas = doc.get("potret_pada") or doc.get("dihitung_pada") or ""
    return await db[COLL].find_one(
        {"account_id": doc.get("account_id") or "__none__", "id": {"$ne": doc["id"]}, "status": {"$ne": DITOLAK},
         "$or": [{"updated_at": {"$gte": batas}}, {"dihitung_pada": {"$gte": batas}}]},
        {"_id": 0, "id": 1, "number": 1, "status": 1}, sort=[("updated_at", -1)])


async def _kunci_rekening(account_id: str, actor: Dict[str, Any]) -> str:
    """Kunci keputusan opname satu rekening. Kunci basi diambil alih; kunci hidup → "" (kalah). → token pemilik."""
    from pymongo.errors import DuplicateKeyError
    sekarang = datetime.now(timezone.utc)
    await db[COLL_KUNCI].delete_one({"_id": account_id,
                                     "mulai": {"$lt": (sekarang - timedelta(seconds=KUNCI_BASI_DETIK)).isoformat()}})
    token = new_id("lk")
    try:
        await db[COLL_KUNCI].insert_one({"_id": account_id, "token": token, "oleh": (actor or {}).get("name") or "",
                                         "mulai": sekarang.isoformat()})
    except DuplicateKeyError:
        return ""
    return token


async def _lepas_rekening(account_id: str, token: str) -> None:
    await db[COLL_KUNCI].delete_one({"_id": account_id, "token": token})


async def _lepas_rekening_aman(account_id: str, token: str) -> None:
    """Putaran 4 (P2) — galat melepas kunci tidak menggagalkan keputusan yang sudah tercatat: dicatat di log; kunci yang
    tertinggal diambil alih sesudah `KUNCI_BASI_DETIK`."""
    try:
        await _lepas_rekening(account_id, token)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[cash_count] kunci rekening %s gagal dilepas (diambil alih sesudah %s dtk): %s", account_id,
                       KUNCI_BASI_DETIK, exc)


@asynccontextmanager
async def _pegang_rekening(account_id: str, actor: Dict[str, Any]):
    """Kunci rekening untuk Setujui & Batal: kunci hidup milik proses lain → 409 sementara (`HEADER_ULANG`)."""
    token = await _kunci_rekening(account_id, actor)
    if not token:
        raise Menunggu409(PESAN_REKENING_DIPROSES, dict(HEADER_ULANG))
    try:
        yield token
    finally:
        await _lepas_rekening_aman(account_id, token)


def _teks_galat(exc: Exception) -> str:
    if isinstance(exc, HTTPException):
        d = exc.detail
        if isinstance(d, dict):
            return str(d.get("message") or d)
        return str(d)
    return str(exc)


async def _bukukan_sendiri(doc: Dict[str, Any], actor: Dict[str, Any], toleransi: float) -> Tuple[str, str]:
    """G2-fix (M7 c; tinjauan ulang Z-I3) — bukukan selisih opname `doc` (baru disimpan, menunggu, dalam toleransi) oleh
    penghitungnya sendiri sebagai selisih kas. → `("", "")` bila dibukukan; selain itu `(jenis, alasan)` dan opname tetap
    menunggu orang kedua — `MENUNGGU_ALASAN` (bukan kegagalan, `alasan_menunggu`) atau `MENUNGGU_GAGAL` (`terbit_error`):
      1. Aturan Persetujuan `cash_count` PT yang membatasi pemutus untuk nilai itu tetap dihormati (alasan);
      2. KUNCI per rekening (`COLL_KUNCI`) — kalah = opname lain sedang diputus (alasan); galat DB → gagal;
      3. di bawah kunci: opname lain di rekening itu disimpan/berubah sesudah potret `doc` → tidak dibukukan (alasan);
      4. jalur Setujui yang sama (`_bukukan`): 409 bukan-kegagalan (`Menunggu409`: digantikan, klaim kalah, kas lain,
         opname lain belum tuntas / sedang diputus, potret basi, pagar urutan gagal) → alasan; lainnya (periode, akun,
         kas ditolak, galat) → gagal.
    Kunci rekening selalu dilepas (`_lepas_rekening_aman`)."""
    from services import approval_policy_service as aps
    eid, acc_id = doc.get("entity_id") or "", doc.get("account_id") or ""
    try:
        if await aps.pemutus_tertentu("cash_count", eid, _nominal(doc)):
            return MENUNGGU_ALASAN, PESAN_ATURAN
    except Exception as exc:  # noqa: BLE001 — ragu → jalur orang kedua
        return MENUNGGU_GAGAL, f"Aturan Persetujuan selisih opname belum terbaca ({exc})."
    token = ""
    try:
        token = await _kunci_rekening(acc_id, actor)
        if not token:
            return MENUNGGU_ALASAN, PESAN_REKENING_SIBUK
        lain = await _berubah_sesudah_potret(doc)
        if lain:
            return MENUNGGU_ALASAN, (f"Opname {_nomor(lain)} pada rekening ini disimpan atau berubah sesudah saldo buku "
                                     f"opname {_nomor(doc)} dipotret — selisihnya diputus orang kedua.")
        await _bukukan(doc, P_SELISIH, None, actor, sendiri=True, toleransi=toleransi)
        return "", ""
    except Menunggu409 as exc:
        return MENUNGGU_ALASAN, _teks_galat(exc)
    except Exception as exc:  # noqa: BLE001 — hitungan tetap tercatat; putusan jatuh ke orang kedua
        return MENUNGGU_GAGAL, _teks_galat(exc)
    finally:
        if token:
            await _lepas_rekening_aman(acc_id, token)


async def _bukukan(doc: Dict[str, Any], perlakuan: str, emp: Optional[Dict[str, Any]], actor: Dict[str, Any], *,
                   sendiri: bool = False, toleransi: float = 0.0) -> Dict[str, Any]:
    """Bukukan selisih opname `doc` (status menunggu) — satu jalur untuk Setujui orang kedua dan dibukukan sendiri
    dalam toleransi (G2-fix M7 c). WAJIB dipanggil di bawah kunci rekening (`_pegang_rekening` / `_bukukan_sendiri`).
    PERIKSA (digantikan, potret basi & opname lain belum tuntas, kas lain, rekening, jurnal) → KLAIM berprasyarat status
    → periksa ulang → PAGAR urutan (compare-and-set pada `urutan_potret`; putaran 5) → kas penyesuaian lewat pintu kas
    tunggal (id tetap dari rujukan) → urutan keputusan rekening naik lagi (`urutan_putus`) → SELESAI. → kas."""
    from services import atomic_claim as _saga
    from services import cash_ledger
    from services import niat
    count_id, eid = doc["id"], doc.get("entity_id") or ""
    # ── PERIKSA ──
    await _tolak_bila_digantikan(doc)
    await _tolak_bila_potret_basi(doc)   # G2-fix putaran 3/4 — Setujui & pembukuan sendiri
    await _tolak_bila_kas_lain(doc, perlakuan, emp)
    rencana = _rencana(doc, perlakuan, emp)
    await _periksa_terbit(doc, rencana)
    # ── KLAIM ──
    try:
        lk = await _klaim(doc, "setujui", "cash_count_approve", actor, {
            "perlakuan": perlakuan, "karyawan": {k: (emp or {}).get(k) or "" for k in ("id", "name", "code")} if emp else None,
            "sendiri": sendiri, "toleransi": toleransi, "pelaku": niat.pelaku(actor)})
    except HTTPException as exc:   # status berubah / sedang diproses — bukan kegagalan terbit kas
        raise Menunggu409.dari(exc) from exc
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    nama, nama_id = (actor or {}).get("name") or "", (actor or {}).get("id") or ""
    try:
        await _tolak_bila_digantikan(lk)   # opname baru di sela PERIKSA dan KLAIM (kunci dilepas di `finally`)
        await _tolak_bila_potret_basi(lk)  # putaran 3/4 — keputusan lain di sela itu
        await _tolak_bila_kas_lain(lk, perlakuan, emp)
        acc_id = lk.get("account_id") or ""
        if not await _kas_sendiri(lk):
            # Putaran 5 (N4) — PAGAR: urutan dimajukan HANYA bila masih nilai yang baru diperiksa (`urutan_potret`; opname
            # lama tanpanya: urutan saat ini). Gagal = keputusan lain tercatat sejak pemeriksaan (mis. kunci rekening
            # basi diambil alih selagi proses ini macet) → 409 potret basi, tanpa kas. Kas opname ini sendiri sudah ada
            # (Setujui ulang sesudah saga terhenti) → tanpa pagar: tidak ada kas baru, create_cash memakai kas yang sama.
            # Galat SESUDAH pagar dan sebelum kas tersimpan meninggalkan urutan maju (salah-positif: potret yang membaca
            # urutan lama, termasuk opname ini, dinilai basi → tolak lalu hitung ulang), tidak pernah salah-negatif.
            dicek = int(lk["urutan_potret"]) if lk.get("urutan_potret") is not None else await _urutan(acc_id)
            if not _pagar_sendiri(lk, await _urutan_baris(acc_id)) and not await _majukan_urutan(
                    acc_id, dicek, f"opname {_nomor(lk)} disetujui"):
                raise PotretBasi(await _potret_basi(lk) or
                                 PESAN_POTRET_BASI.format(nomor=_nomor(lk), sebab=SEBAB_URUTAN))
        now = now_iso()
        karyawan = {"karyawan_id": (emp or {}).get("id") or "", "karyawan_nama": (emp or {}).get("name") or "",
                    "karyawan_kode": (emp or {}).get("code") or ""}
        try:
            kas = await cash_ledger.create_cash(
                entity_id=eid, direction=rencana["direction"], amount=rencana["amount"], ref_type=REF_TYPE,
                ref_id=lk["id"], account_id=lk.get("account_id") or "", cash_type=lk.get("cash_type") or "",
                txn_date=lk.get("tanggal") or "", category=rencana["category"], description=rencana["description"],
                actor=(lk.get("penghitung") or {}).get("name") or "system",   # pembuat kas = penghitung
                contra_account_code=rencana["contra"],
                extra={"cash_count_number": _nomor(lk), "perlakuan": perlakuan, **karyawan,
                       "disetujui_oleh": nama, "disetujui_oleh_id": nama_id, "disetujui_pada": now,
                       **({"dibukukan_sendiri": True} if sendiri else {})})
        except cash_ledger.CashPostingError as exc:
            kas = exc.txn   # kas TETAP tercatat (jurnal gagal → Posting Gagal); opname tetap disetujui
        except cash_ledger.CashRejected as exc:
            await db[COLL].update_one({"id": count_id, f"{_saga.LOCK}.token": token}, {"$set": {
                "terbit_error": str(exc.detail)[:300], "updated_at": now_iso()}})
            # Putaran 5 — urutan sudah dimajukan pagar di atas (salah-positif yang disengaja): potret opname ini ikut basi,
            # jadi jalan lanjutnya tolak lalu hitung ulang (kecuali kas opname ini sudah ada — tanpa pagar, Setujui ulang).
            lanjutan = ("ulangi lewat Setujui atau tolak opname ini" if await _kas_sendiri(lk)
                        else "tolak opname ini lalu hitung ulang")
            raise _galat(409, f"Kas penyesuaian opname {_nomor(lk)} belum terbit: {exc.detail} Opname tetap menunggu; "
                              f"{lanjutan}.") from exc
        # Putaran 4 — kas SUDAH tersimpan → urutan keputusan rekening naik (sebelum tulisan akhir: proses mati di sela →
        # opname menunggu berkas kas, `_belum_tuntas_lain` menahan opname lain; Setujui ulang menaikkannya lagi).
        # Putaran 5 — urutan baru = `urutan_putus` (uang fisik opname ini = saldo buku pada urutan itu; lebih besar
        # kelak → rekening jatuh tempo hitung ulang).
        urutan_putus = await _naikkan_urutan(acc_id, f"opname {_nomor(lk)} disetujui")
        upd = _saga.finish_set({
            "status": DISETUJUI, "perlakuan": perlakuan, **karyawan, "cash_id": kas.get("id") or "",
            "cash_number": kas.get("number") or "", "disetujui_oleh": nama, "disetujui_oleh_id": nama_id,
            "disetujui_pada": now, "terbit_error": "", "alasan_menunggu": "", "urutan_putus": urutan_putus,
            "updated_at": now_iso(),
            **({"dibukukan_sendiri": True, "toleransi_sendiri": _f(toleransi)} if sendiri else {})})
        catatan = f"{PERLAKUAN_LABEL[perlakuan].lower()} · kas {kas.get('number') or ''}".strip()
        if sendiri:
            catatan = (f"dibukukan sendiri — selisih {rupiah(doc.get('selisih'))} dalam toleransi {rupiah(toleransi)} "
                       f"· {catatan}")
        upd["$push"] = {"jejak": _jejak("bukukan_sendiri" if sendiri else "setujui", actor, catatan)}
        await db[COLL].update_one({"id": count_id, f"{_saga.LOCK}.token": token}, upd)
    finally:
        await _saga.release(COLL, count_id, token)
    return kas


async def setujui(count_id: str, payload: Any, actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST /api/cash-counts/{id}/approve` — orang kedua memilih perlakuan selisih; kas penyesuaian terbit sebesar
    selisih yang dipotret. Juga meneruskan opname yang kasnya gagal terbit (`terbit_error`)."""
    from services import dual_control
    isian = _isi(payload)
    doc = await _ambil(count_id)
    if doc.get("status") != MENUNGGU:
        raise _galat(409, _pesan_status(doc, "setujui"))
    eid = doc.get("entity_id") or ""
    try:
        await dual_control.tolak_bila_pelaku_sama("selisih_kas", doc, actor, eid, nominal=_nominal(doc),
                                                  pengaju=_penghitung(doc))
    except HTTPException as exc:
        if exc.status_code == 403:
            raise _galat(403, PESAN_ORANG_KEDUA) from exc
        raise
    # ── PERIKSA (isian) ──
    perlakuan = _perlakuan(doc, isian)
    emp = await _karyawan(eid, isian.get("karyawan_id")) if perlakuan == P_PIUTANG else None
    async with _pegang_rekening(doc.get("account_id") or "", actor):   # putaran 4 — kunci yang sama dengan Batal
        kas = await _bukukan(doc, perlakuan, emp, actor)
    await _beritahu_diputus(doc, DISETUJUI, actor, kas_number=kas.get("number") or "")
    return await rincian(count_id)


async def lanjutkan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut Setujui dan Batal opname yang prosesnya mati: jalur yang sama di bawah kunci rekening yang sama.
    Kas penyesuaian dan pembaliknya ber-id tetap, jadi yang sudah tercatat tidak diulang."""
    from services import atomic_claim as _saga
    from services import niat
    aksi = doc[_saga.LOCK]["action"]

    async def kerja(d: Dict[str, Any], n: Dict[str, Any]) -> Any:
        if aksi == "cash_count_cancel":
            return await batal(d["id"], n["alasan"], n["pelaku"])
        async with _pegang_rekening(d.get("account_id") or "", n["pelaku"]):
            kas = await _bukukan(d, n["perlakuan"], n.get("karyawan"), n["pelaku"], sendiri=bool(n.get("sendiri")),
                                 toleransi=_f(n.get("toleransi")))
        if not n.get("sendiri"):
            await _beritahu_diputus(d, DISETUJUI, n["pelaku"], kas_number=kas.get("number") or "")
        return kas
    return await niat.teruskan(COLL, doc, aksi, kerja)


# ── Tolak ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _tolak_bila_kas_terbit(doc: Dict[str, Any]) -> None:
    """Opname yang kas penyesuaiannya sudah ada (persetujuan terhenti sesudah kas tercatat) tidak ditolak: Setujui ulang
    menuntaskannya (kas yang sama), lalu Batal opname membalik kasnya bila perlu (kas opname tidak dibatalkan dari
    Transaksi Kas — FN-07)."""
    kas = await db.cash_transactions.find_one({"ref_type": REF_TYPE, "ref_id": doc["id"], "status": {"$ne": "void"}},
                                              {"_id": 0, "number": 1})
    if kas:
        raise _galat(409, f"Kas {kas.get('number', '')} dari opname {_nomor(doc)} sudah tercatat. Setujui ulang untuk "
                          f"menuntaskan opname ini, lalu pakai Batalkan opname {_nomor(doc)} di Opname Kas bila perlu.")


async def tolak(count_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST /api/cash-counts/{id}/reject` — alasan ≥ 5 huruf; tanpa kas; bukan penghitung (kontrol `selisih_kas`, sama
    dengan Setujui). PERIKSA (belum ada kas) → KLAIM status menunggu → kas dibaca ulang SESUDAH klaim → selesai."""
    from services import atomic_claim as _saga
    from services import dual_control
    teks = (alasan or "").strip()
    if len(teks) < ALASAN_MIN:
        raise _galat(400, PESAN_ALASAN_TOLAK)
    doc = await _ambil(count_id)
    if doc.get("status") != MENUNGGU:
        raise _galat(409, _pesan_status(doc, "tolak"))
    try:
        await dual_control.tolak_bila_pelaku_sama("selisih_kas", doc, actor, doc.get("entity_id") or "",
                                                  nominal=_nominal(doc), pengaju=_penghitung(doc), tindakan="reject")
    except HTTPException as exc:
        if exc.status_code == 403:
            raise _galat(403, PESAN_TOLAK_SENDIRI) from exc
        raise
    await _tolak_bila_kas_terbit(doc)
    lk = await _klaim(doc, "tolak", "cash_count_reject", actor)
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    try:
        await _tolak_bila_kas_terbit(lk)   # selama kunci dipegang tidak ada kas baru untuk opname ini
        upd = _saga.finish_set({
            "status": DITOLAK, "alasan_tolak": teks[:500], "ditolak_oleh": (actor or {}).get("name") or "",
            "ditolak_oleh_id": (actor or {}).get("id") or "", "ditolak_pada": now_iso(), "updated_at": now_iso()})
        upd["$push"] = {"jejak": _jejak("tolak", actor, teks[:500])}
        await db[COLL].update_one({"id": count_id, f"{_saga.LOCK}.token": token}, upd)
    finally:
        await _saga.release(COLL, count_id, token)
    await _beritahu_diputus(doc, DITOLAK, actor, teks[:500])
    return await rincian(count_id)


# ── Batal ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _pesan_batal_status(doc: Dict[str, Any]) -> str:
    """Batal atas opname yang tidak `disetujui` (dan bukan batal yang pembaliknya tertunda)."""
    nomor, st = _nomor(doc), doc.get("status")
    if st == MENUNGGU:
        return (f"Opname kas {nomor} masih menunggu keputusan selisih, jadi belum ada yang bisa dibatalkan. Tolak opname "
                "ini dengan alasan bila hitungannya keliru.")
    if st == SELESAI:
        return (f"Opname kas {nomor} selesai tanpa selisih dan tanpa kas penyesuaian, jadi tidak ada yang "
                "dibatalkan.")
    if st == BATAL:
        return f"Opname kas {nomor} sudah dibatalkan."
    return f"Opname kas {nomor} sudah {STATUS_LABEL.get(st, st or '').lower()}, jadi tidak bisa dibatalkan."


async def _kas_hidup(count_id: str) -> List[Dict[str, Any]]:
    """Kas penyesuaian opname yang belum dibalik (tidak `void`)."""
    return [t async for t in db.cash_transactions.find({"ref_type": REF_TYPE, "ref_id": count_id or "__none__",
                                                        "status": {"$ne": "void"}}, {"_id": 0}).sort("created_at", 1)]


def _tolak_bila_tercocok(kas: List[Dict[str, Any]], nomor: str) -> None:
    """Kas yang sudah dicocokkan dengan mutasi bank (`reconciled_amount` > 0, PK-21) tidak dibalik dari sini."""
    for t in kas:
        if _f(t.get("reconciled_amount")) > 0:
            raise _galat(409, f"Kas {t.get('number', '')} dari opname {nomor} sudah dicocokkan dengan mutasi bank — "
                              "lepas dulu di Rekonsiliasi, lalu batalkan.")


async def _periksa_pembalik(doc: Dict[str, Any], kas: List[Dict[str, Any]]) -> None:
    """PERIKSA tanpa tulisan sebelum kas dibalik (pola `fund_transfer_service._periksa_pembalik`): belum tercocok mutasi
    bank; periode tanggal pembalik terbuka; baris pembaliknya (akun kas dialihkan seperti `_reverse_once_ex`, akun lawan
    aktif) lolos pemeriksa jurnal. Gagal → 409 berkalimat; opname tetap disetujui."""
    from services import gl_service as gl
    from services.book_date import tanggal_buku
    from services.posting_registry import tanggal_pembalik
    eid, nomor, tetap = doc.get("entity_id") or "", _nomor(doc), "Opname tetap disetujui."
    _tolak_bila_tercocok(kas, nomor)
    for t in kas:
        tgl = tanggal_pembalik(t.get("txn_date"))
        je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": t["id"],
                                                "status": {"$ne": "void"}}, {"_id": 0})
        try:
            if not je:
                await gl.preflight_posting(eid, tgl or now_iso())
                continue
            alih = await gl.baris_kas_rekening(je)
            lines = [{"account_code": (alih.get(i) or {}).get("akun") or ln["account_code"],
                      "debit": float(ln.get("credit") or 0), "credit": float(ln.get("debit") or 0),
                      "description": ln.get("description", "")} for i, ln in enumerate(je.get("lines") or [])]
            await gl.preflight_entry(lines=lines, entity_id=je.get("entity_id") or eid, date=tgl or now_iso(),
                                     source_type="cash_transaction_void")
        except gl.ClosedPeriodError as exc:
            raise _galat(409, f"{exc} Kas penyesuaian {t.get('number', '')} dari opname {nomor} dibalik pada tanggal "
                              f"{tgl or tanggal_buku()}; buka kembali periode itu lalu batalkan lagi. {tetap}") from exc
        except ValueError as exc:   # JournalValidationError dkk. (mis. akun lawan nonaktif)
            raise _galat(409, f"Jurnal pembalik kas {t.get('number', '')} dari opname {nomor} belum bisa diterbitkan: "
                              f"{exc} {tetap}") from exc


async def _balik_kas(doc: Dict[str, Any], kas: List[Dict[str, Any]], actor: Dict[str, Any]) -> List[str]:
    """Balik tiap kas penyesuaian lewat pembalik kas yang ada (pintu tahan-gagal) lalu tandai `void`. Gagal →
    `batal_gl_status: failed` di opname + 409 (kas yang sudah dibalik tetap dibalik; ulang meneruskan sisanya)."""
    from services.kas_void_klaim import batal_kas
    from services.posting_registry import tanggal_pembalik
    alasan, nomor = doc.get("alasan_batal") or "", _nomor(doc)
    label = f"batal opname {nomor}"
    hasil: List[str] = []
    for t in kas:
        cid = t["id"]
        try:
            # P1-F — satu pintu batal kas: jurnal asal dipastikan, pembalik, lalu `void`, bersyarat belum tercocok
            batal = await batal_kas(cid, alasan=alasan, pelaku=actor or {}, tgl=tanggal_pembalik(t.get("txn_date")),
                                    label=label, dokumen=COLL, pemilik=doc["id"])
            if not batal:
                raise RuntimeError("kas ini sedang dibatalkan proses lain. Coba lagi beberapa menit lagi")
            hasil.append(batal.get("void_journal_entry_id") or "")
        except Exception as exc:  # noqa: BLE001 — jurnal pembalik gagal: opname tetap batal, sisa kas diteruskan nanti
            pesan = getattr(exc, "error", None) or str(exc) or exc.__class__.__name__
            await db[COLL].update_one({"id": doc["id"]}, {"$set": {
                "batal_gl_status": "failed", "batal_gl_error": f"{t.get('number', '')}: {pesan}"[:300],
                "batal_gl_failed_at": now_iso(), "updated_at": now_iso()}})
            raise _galat(409, f"Opname kas {nomor} sudah dibatalkan, tetapi jurnal pembalik kas {t.get('number', '')} "
                              f"gagal: {pesan}. Ulangi dari Keuangan › Posting Gagal.") from exc
    return hasil


# ── PP-41 (PG-550) — karyawan membayar kekurangan kasnya ───────────────────────────────────────────
async def terima_pelunasan(count_id: str, payload: Any, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Karyawan membayar (sebagian) kekurangan kas dari opname ini: satu kas masuk, Dr Kas / Cr piutang karyawan yang sama dengan jurnal
    opnamenya. Salah catat → Batalkan pelunasan (`pembatalan`)."""
    import hashlib

    from core_utils import new_id
    from services import atomic_claim as _saga
    from services import cash_ledger as cl
    from services import gl_service as gl
    from services import niat
    doc = await _ambil(count_id)
    kunci = niat.kunci_niat("pelunasan_kurang_kas", [count_id, payload.amount, payload.account_id])   # kiriman ulang = pembayaran yang sama
    pid = f"plk_{hashlib.sha1(kunci.encode()).hexdigest()[:20]}" if kunci else new_id("plk")
    if any(p["id"] == pid for p in doc.get("pelunasan") or []):
        return await rincian(count_id, actor)
    sisa, jumlah = sisa_piutang(doc), _f(payload.amount)
    if sisa <= EPS:
        raise _galat(409, f"Opname {_nomor(doc)} tidak punya piutang karyawan yang belum dibayar.")
    if jumlah <= 0 or jumlah > sisa + EPS:
        raise _galat(400, f"Isi nominal antara Rp1 dan sisa piutangnya, {rupiah(sisa)}.")
    tgl = payload.txn_date or now_iso()
    try:
        await gl.preflight_posting(doc.get("entity_id") or "", tgl)
    except gl.ClosedPeriodError as exc:
        raise _galat(409, str(exc)) from exc
    acc = await db.bank_accounts.find_one({"id": payload.account_id or "__none__"}, {"_id": 0, "cash_type": 1}) or {}
    rek = await cl.periksa_rekening(doc.get("entity_id") or "", payload.account_id or "", acc.get("cash_type") or "kas_besar")
    lk = await _saga.claim(COLL, count_id, "pelunasan_kurang_kas", precondition={"status": DISETUJUI, "piutang_dibayar": doc.get("piutang_dibayar")},
                           actor=(actor or {}).get("name") or "", detail=_pesan_berubah(doc),
                           niat={"id": pid, "amount": jumlah, "txn_date": tgl, "account_id": rek["account_id"], "cash_type": rek["cash_type"], "pelaku": niat.pelaku(actor)})
    await niat.jalankan(COLL, lk, _catat_pelunasan)
    return await rincian(count_id, actor)


async def lanjutkan_pelunasan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Any:
    from services import niat
    return await niat.teruskan(COLL, doc, "pelunasan_kurang_kas", _catat_pelunasan)


async def _catat_pelunasan(doc: Dict[str, Any], n: Dict[str, Any]) -> None:
    from services import cash_ledger as cl
    from services import gl_service as gl
    oleh = n["pelaku"].get("name") or ""
    try:
        txn = await cl.create_cash(entity_id=doc["entity_id"], direction="in", amount=n["amount"], ref_type="cash_count_repay", ref_id=n["id"], account_id=n["account_id"],
                                   cash_type=n["cash_type"], txn_date=n["txn_date"], category="piutang karyawan", contra_account_code=gl.ACC_PIUTANG_KURANG_KAS, actor=oleh,
                                   description=f"Pelunasan kurang kas opname {_nomor(doc)}, {doc.get('karyawan_nama') or ''}", extra={"karyawan_id": doc.get("karyawan_id") or ""})
    except cl.CashPostingError as exc:
        raise _galat(409, f"Kas {exc.txn.get('number', '')} tercatat tetapi jurnalnya belum terbit: {exc.error}. Diteruskan otomatis, atau tekan Ulang di Posting Gagal.") from exc
    await db[COLL].update_one({"id": doc["id"], "pelunasan.id": {"$ne": n["id"]}}, {
        "$push": {"pelunasan": {"id": n["id"], "amount": n["amount"], "cash_txn_id": txn["id"], "cash_txn_number": txn.get("number", ""), "txn_date": n["txn_date"], "oleh": oleh,
                                "oleh_id": n["pelaku"].get("id") or "", "at": now_iso()},
                  "jejak": _jejak("pelunasan", n["pelaku"], f"{rupiah(n['amount'])} diterima")},
        "$inc": {"piutang_dibayar": n["amount"]}, "$set": {"updated_at": now_iso()}})


async def batal(count_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST /api/cash-counts/{id}/batal` — `_batal` di bawah kunci rekening (G2-fix putaran 4: kunci yang sama dengan
    pembukuan sendiri dan Setujui; urutan keputusan rekening naik sesudah pembalikan)."""
    doc = await _ambil(count_id)
    async with _pegang_rekening(doc.get("account_id") or "", actor):
        return await _batal(count_id, alasan, actor)


async def _batal(count_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Batalkan putusan opname `disetujui` beralasan: kas penyesuaiannya dibalik.
    Opname batal yang pembaliknya belum tuntas → diteruskan (tanpa kontrol ulang: putusannya sudah tercatat).

    Urutan (pola `fund_transfer_service.batal`): PERIKSA (alasan, status, kontrol `selisih_kas` — bukan penghitung —,
    opname lain di rekening ini belum tuntas, rekonsiliasi, periode & jurnal pembalik) → KLAIM berprasyarat status YANG
    DIPERIKSA (Batal bersamaan / putusan lain di sela → 409 muat ulang) → kas dibaca ulang SESUDAH klaim (himpunan
    berbeda → 409) dan penahan diperiksa ulang → PAGAR urutan (compare-and-set pada urutan yang diperiksa; putaran 5) →
    NIAT `batal` (alasan, oleh, `batal_gl_status: pending`) → EFEK pembalik tiap kas → urutan naik lagi → SELESAI
    (`finish_set`, `batal_gl_status: posted`). Diteruskan (batal tertunda): putusan sudah tercatat dan opname lain
    tertahan olehnya, jadi tanpa penahan & pagar; urutan tetap naik sesudah pembalikan."""
    from services import atomic_claim as _saga
    from services import dual_control
    from services import niat
    teks = (alasan or "").strip()
    if len(teks) < ALASAN_MIN:
        raise _galat(400, PESAN_ALASAN_BATAL)
    doc = await _ambil(count_id)
    eid, acc_id = doc.get("entity_id") or "", doc.get("account_id") or ""
    lanjut = doc.get("status") == BATAL and doc.get("batal_gl_status") in ("pending", "failed")
    # ── PERIKSA ──
    if doc.get("status") != DISETUJUI and not lanjut:
        raise _galat(409, _pesan_batal_status(doc))
    dicek = 0
    if not lanjut and _f(doc.get("piutang_dibayar")) > EPS:   # PP-41 — mundurnya berurutan
        raise _galat(409, f"Karyawannya sudah membayar {rupiah(_f(doc.get('piutang_dibayar')))}. Tekan Batalkan pelunasan di opname ini dulu, lalu batalkan putusannya.")
    if not lanjut:
        try:
            await dual_control.tolak_bila_pelaku_sama("selisih_kas", doc, actor, eid, nominal=_nominal(doc),
                                                      pengaju=_penghitung(doc), tindakan="cancel")
        except HTTPException as exc:
            if exc.status_code == 403:
                raise _galat(403, PESAN_BATAL_SENDIRI) from exc
            raise
        # Putaran 5 (N2) — penahan yang sama dengan Setujui: opname lain di rekening ini sedang diputus, kasnya sudah
        # tercatat tetapi belum tuntas, atau batal yang pembaliknya tertunda → tuntaskan dulu (saldo akhir = uang fisik
        # opname terakhir yang diputus, bukan campuran setengah jalan).
        await _tolak_bila_belum_tuntas(doc, "batalkan")
        dicek = await _urutan(acc_id)   # nilai yang dipagari sebelum pembalikan (N4)
    kas = await _kas_hidup(count_id)
    await _periksa_pembalik(doc, kas)
    # ── KLAIM (status persis seperti yang diperiksa) ──
    nama, nama_id = (actor or {}).get("name") or "", (actor or {}).get("id") or ""
    syarat = ({"status": BATAL, "batal_gl_status": doc.get("batal_gl_status")} if lanjut
              else {"status": DISETUJUI, "piutang_dibayar": {"$in": [0, None]}})
    try:
        lk = await _saga.claim(COLL, count_id, "cash_count_cancel", precondition=syarat, actor=nama,
                               detail=_pesan_berubah(doc), niat={"alasan": teks, "pelaku": niat.pelaku(actor)})
    except HTTPException as exc:
        segar = await db[COLL].find_one({"id": count_id}, {"_id": 0}) or {}
        if isinstance(exc.detail, str) and segar.get("status") == BATAL and not lanjut:
            raise _galat(409, _pesan_batal_status(segar)) from exc   # batal lain menang lebih dulu
        raise
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    gagal: Optional[HTTPException] = None
    baru = False
    try:
        segar = await _kas_hidup(count_id)
        if {t["id"] for t in segar} != {t["id"] for t in kas}:
            raise _galat(409, _pesan_berubah(doc))   # kunci dilepas di `finally`; belum ada yang ditulis
        _tolak_bila_tercocok(segar, _nomor(doc))
        kas = segar
        from services import kas_void_klaim as _kvk
        if not lanjut:
            await _tolak_bila_belum_tuntas(lk, "batalkan")   # keputusan lain di sela PERIKSA dan KLAIM
            if kas and not await _majukan_urutan(acc_id, dicek, f"opname {_nomor(lk)} dibatalkan"):
                # Putaran 5 (N4) — keputusan lain tercatat sejak diperiksa (mis. kunci rekening basi diambil alih):
                # tanpa niat batal dan tanpa pembalik; kirim ulang memeriksa keadaan baru.
                raise Menunggu409(PESAN_REKENING_DIPROSES, dict(HEADER_ULANG))
            try:   # P1-F — kasnya ditahan dulu: yang dicocokkan di sela menolak sebelum opnamenya berstatus batal
                await _kvk.tahan([t["id"] for t in kas], pemilik=count_id, dokumen=COLL)
            except _kvk.KasTidakDibatalkan as exc:
                raise _galat(409, str(exc)) from exc
            isi = {"status": BATAL, "status_sebelum_batal": lk.get("status"), "alasan_batal": teks[:500],
                   "dibatalkan_oleh": nama, "dibatalkan_oleh_id": nama_id, "dibatalkan_pada": now_iso(),
                   "batal_gl_status": "pending" if kas else "", "batal_gl_error": "", "updated_at": now_iso()}
            await db[COLL].update_one({"id": count_id, f"{_saga.LOCK}.token": token},
                                      {"$set": isi, "$push": {"jejak": _jejak("batal", actor, teks[:500])}})
            lk = {**lk, **isi}
            baru = True
        balik: List[str] = []
        try:
            balik = await _balik_kas(lk, kas, actor)
        except HTTPException as exc:
            gagal = exc   # opname tetap batal, `batal_gl_status: failed` (Posting Gagal); kunci dilepas di `finally`
        if kas or lanjut:
            # G2-fix putaran 4 — pembalikan (atau percobaannya) sudah tercatat → potret opname lain di rekening ini basi.
            # Naik SEBELUM tulisan akhir. Putaran 5 (N1): DITERUSKAN juga selalu naik, walau kas yang tersisa kosong —
            # proses yang terhenti sesudah kas dibalik tetapi sebelum urutan naik (galat sesaat, proses mati) tidak
            # meninggalkan jejak lain; tanpa kenaikan ini potret yang dibaca di sela itu (memuat kas yang sudah dibalik)
            # lolos. Naik ganda saat percobaan pertama sudah menaikkannya = salah-positif saja.
            await _naikkan_urutan(acc_id, f"opname {_nomor(lk)} dibatalkan")
        if gagal is None:
            upd = _saga.finish_set({"batal_gl_status": "posted" if (kas or lanjut) else "", "batal_gl_error": "",
                                    "batal_selesai_pada": now_iso(), "updated_at": now_iso()})
            if balik:
                upd["$push"] = {"void_journal_entry_ids": {"$each": [j for j in balik if j]}}
            if lanjut:
                upd.setdefault("$push", {})["jejak"] = _jejak("batal_diteruskan", actor)
            await db[COLL].update_one({"id": count_id}, upd)
    finally:
        await _saga.release(COLL, count_id, token)
    if baru:   # putusan batal sudah tercatat (juga bila pembaliknya masih harus diulang)
        await _beritahu_diputus(lk, "dibatalkan", actor, teks[:500],
                                kas_number=", ".join(t.get("number") or "" for t in kas))
    if gagal is not None:
        raise gagal
    out = await rincian(count_id)
    # Keputusan lead (putaran 5) — saldo buku berubah (kas dibalik, kini atau di percobaan sebelumnya) → hitung ulang.
    out["hitung_ulang"] = await _pesan_hitung_ulang(lk) if (kas or lanjut) else ""
    return out


async def _pesan_hitung_ulang(doc: Dict[str, Any]) -> str:
    """Putaran 5 (keputusan lead) — kalimat sesudah Batal tuntas: saldo buku rekening berubah, hitung ulang sekarang;
    bila rekening kini jatuh tempo karena urutan keputusan (`_perlu_hitung_ulang`), sebut opname terakhir yang uang
    fisiknya tidak lagi sama dengan saldo buku."""
    rek = doc.get("account_name") or "ini"
    pesan = f"Saldo buku rekening {rek} berubah oleh pembatalan ini — hitung ulang rekening ini sekarang."
    try:
        perlu = await _perlu_hitung_ulang(doc.get("account_id") or "")
    except Exception as exc:  # noqa: BLE001 — kalimat bantu; pembatalan sudah tuntas
        logger.warning("[cash_count] status hitung ulang %s gagal dibaca: %s", doc.get("account_id"), exc)
        return pesan
    if perlu:
        t = perlu.get("terakhir")
        pesan += (f" Uang fisik opname {_nomor(t)} tidak lagi sama dengan saldo buku; " if t else " ") + \
            "rekening masuk antrean Opname kas jatuh tempo di Meja Keuangan."
    return pesan


async def lanjut_batal(count_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Panel Posting Gagal jenis `cash_count_cancel`: teruskan pembalik kas opname batal yang belum tuntas."""
    doc = await _ambil(count_id)
    return await batal(count_id, doc.get("alasan_batal") or "diteruskan dari Posting Gagal", actor)


# ── Pemilih karyawan (piutang karyawan) ──────────────────────────────────────────────────────────────────────────────
#: Status karyawan yang tidak ditawarkan sebagai penanggung kekurangan kas (sudah keluar). Publik: juga dipakai pemegang
#: uang muka (`cash_advance_service`, Kas & Bank 4).
KARYAWAN_KELUAR = ("resigned", "terminated", "inactive", "keluar", "nonaktif")


async def karyawan(entity_id: str, q: str = "", limit: int = 50) -> List[Dict[str, Any]]:
    """`GET /api/cash-counts/karyawan` — karyawan HR PT pemilik rekening (id, kode, nama) untuk perlakuan piutang
    karyawan; tanpa data pribadi lain (penyetuju kas tidak harus memegang izin SDM)."""
    query: Dict[str, Any] = {"entity_id": entity_id or "__none__", "status": {"$nin": list(KARYAWAN_KELUAR)}}
    teks = (q or "").strip()
    if teks:
        rx = {"$regex": re.escape(teks), "$options": "i"}
        query["$or"] = [{"name": rx}, {"code": rx}]
    rows = await db.hr_employees.find(query, {"_id": 0, "id": 1, "code": 1, "name": 1}) \
        .sort([("name", 1), ("id", 1)]).to_list(max(1, min(int(limit or 50), MAX_PAGE_SIZE)))
    return [{"id": r["id"], "code": r.get("code") or "", "name": r.get("name") or ""} for r in rows]


# ── Pengingat opname (antrean Meja Keuangan) ─────────────────────────────────────────────────────────────────────────
async def ensure_aktif_sejak() -> str:
    """§7.8.8 — tulis waktu aktif pengingat opname SEKALI (saat backend pertama menyala); panggilan berikutnya tidak
    menimpa. Pola `bank_auto_receipt_service.ensure_aktif_sejak`: dibaca dulu, ditulis hanya bila kuncinya belum ada,
    pada dokumen `__migrations__` (tanpa dokumen penanda kedua)."""
    penanda = {"scope": "__migrations__"}
    doc = await db.system_settings.find_one(penanda, {"_id": 0, PENANDA_AKTIF: 1})
    if doc is None:
        await db.system_settings.update_one(penanda, {"$set": {PENANDA_AKTIF: now_iso()}}, upsert=True)
    elif not doc.get(PENANDA_AKTIF):
        await db.system_settings.update_one({**penanda, PENANDA_AKTIF: {"$in": [None, ""]}},
                                            {"$set": {PENANDA_AKTIF: now_iso()}})
    return await aktif_sejak()


async def aktif_sejak() -> str:
    """Waktu aktif pengingat opname (ISO); kosong bila belum pernah ditulis (pengingat tidak berjalan)."""
    doc = await db.system_settings.find_one({"scope": "__migrations__"}, {"_id": 0, PENANDA_AKTIF: 1}) or {}
    return doc.get(PENANDA_AKTIF) or ""


def _waktu(iso: Any) -> Optional[datetime]:
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


async def _opname_terakhir(account_id: str) -> Optional[Dict[str, Any]]:
    """Opname terhitung (selesai / menunggu / disetujui) terbaru rekening itu."""
    return await db[COLL].find_one({"account_id": account_id or "__none__", "status": {"$in": list(TERHITUNG)}},
                                   {"_id": 0, "id": 1, "number": 1, "dihitung_pada": 1, "status": 1,
                                    "urutan_putus": 1}, sort=[("dihitung_pada", -1)])


async def _perlu_hitung_ulang(account_id: str) -> Optional[Dict[str, Any]]:
    return await _perlu_hitung_ulang_dari(account_id, await _opname_terakhir(account_id))


async def _perlu_hitung_ulang_dari(account_id: str, terakhir: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Putaran 5 (keputusan lead) — rekening yang saldo bukunya berubah lewat keputusan opname SESUDAH opname terakhir
    yang diputus (mis. Batal opname lama sesudah opname lebih baru disetujui): urutan keputusan rekening sekarang >
    `urutan_putus` opname terakhir `terakhir` (selesai/disetujui). Tanpa opname terhitung tetapi urutan > 0 (semua putusan
    dibatalkan) juga. Opname terakhir masih menunggu, atau opname lama tanpa `urutan_putus` → None (tidak dinilai dari
    urutan). → `{"terakhir", "urutan", "sebab", "diubah_pada"}` atau None."""
    if terakhir:
        if terakhir.get("status") not in (SELESAI, DISETUJUI) or terakhir.get("urutan_putus") is None:
            return None
        acuan = int(terakhir["urutan_putus"])
    else:
        acuan = 0
    baris = await _urutan_baris(account_id)
    urutan = int(baris.get("urutan") or 0)
    if urutan <= acuan:
        return None
    return {"terakhir": terakhir, "urutan": urutan, "sebab": baris.get("sebab") or SEBAB_URUTAN,
            "diubah_pada": baris.get("diubah_pada") or ""}


def _kalimat_hitung_ulang(perlu: Dict[str, Any]) -> str:
    t = perlu.get("terakhir")
    sesudah = f"sesudah opname {_nomor(t)}" if t else "sesudah opname terakhir"
    return f"Saldo buku berubah {sesudah} ({perlu.get('sebab') or SEBAB_URUTAN}) — hitung ulang rekening ini."


async def jatuh_tempo(entity_ids: List[str]) -> List[Dict[str, Any]]:
    """Rekening tunai aktif PT dalam cakupan yang opnamenya jatuh tempo: opname terakhir yang terhitung (selesai /
    menunggu / disetujui) — atau, bila belum pernah, waktu fitur aktif — lebih lama dari jarak opname jenis kasnya
    (`bank_service.hari_opname`), dan rekening itu punya kas yang dicatat sesudah fitur aktif. Putaran 5 (keputusan lead):
    juga LANGSUNG — tanpa menunggu jarak itu — rekening yang perlu dihitung ulang (`_perlu_hitung_ulang`: saldo buku
    berubah lewat keputusan opname sesudah opname terakhir yang diputus), dengan kalimat `hitung_ulang`. Urut paling lama
    dulu. → `[{account, cash_type, jarak_hari, saldo_buku, dasar, jatuh_tempo, hari_lewat, opname_terakhir,
    hitung_ulang}]`."""
    from services import bank_service as bs
    aktif = _waktu(await aktif_sejak())
    if aktif is None or not entity_ids:
        return []
    sekarang = datetime.now(timezone.utc)
    out: List[Dict[str, Any]] = []
    async for acc in db.bank_accounts.find({"entity_id": {"$in": list(entity_ids)}, "account_type": "cash"},
                                           {"_id": 0}).sort("created_at", 1):
        if not bs._aktif(acc):
            continue
        txns = await bs._txns_for(acc["id"])
        ct = bs.account_cash_type(acc)
        jarak = await bs.hari_opname(acc.get("entity_id") or "", ct, acc.get("location_id") or "")   # G3-B lokasi
        terakhir = await _opname_terakhir(acc["id"])
        perlu = await _perlu_hitung_ulang_dari(acc["id"], terakhir)
        if perlu:
            # Saldo buku tidak lagi sama dengan uang fisik opname terakhir yang diputus → jatuh tempo sejak keputusan itu.
            tempo = min(sekarang, _waktu(perlu.get("diubah_pada")) or sekarang)
            dasar = tempo
        else:
            if not any((_waktu(t.get("created_at")) or aktif) >= aktif for t in txns if t.get("created_at")):
                continue   # rekening tanpa kas sesudah fitur aktif tidak diingatkan
            dasar = max(aktif, _waktu((terakhir or {}).get("dihitung_pada")) or aktif)
            tempo = dasar + timedelta(days=jarak)
            if sekarang <= tempo:
                continue
        out.append({"account": acc, "cash_type": ct, "jarak_hari": jarak,
                    "saldo_buku": bs._balance(float(acc.get("opening_balance") or 0), txns),
                    "dasar": dasar.isoformat(), "jatuh_tempo": tempo.isoformat(),
                    "hari_lewat": max(0, (sekarang - tempo).days), "opname_terakhir": terakhir,
                    "hitung_ulang": _kalimat_hitung_ulang(perlu) if perlu else ""})
    return sorted(out, key=lambda r: r["jatuh_tempo"])
