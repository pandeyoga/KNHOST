"""G5-C (KK-1, permintaan pemilik N8 + N14; keputusan O7-1, O7-2, O7-6) — **pengeluaran kas kecil** (`petty_expenses`,
nomor `EXP-` per PT): belanja langsung dari rekening Kas Kecil, berkategori master LPJ, langsung terjurnal.

Rancangan: `docs/superpowers/plans/2026-11-29-g5-c-kas-kecil-bkk.md` (Tugas 1–2); audit sumber
`docs/audit/permintaan-pemilik-2026-11-29/14_keuangan_rekon_aset_kas_gaji.md` §3.7 KK-1, §3.8.

* **Satu pengeluaran = satu transaksi kas keluar satu kategori.** Belanja harian banyak nota = beberapa pengeluaran yang
  digabung ke satu Bukti Kas Keluar (BKK-1, `cash_voucher_service`). Kategori = master `expense_categories` PT yang sama
  dengan LPJ (O7-1); akun beban = akun kategori itu di PT dokumen (P9) — kosong, nonaktif, header, bukan beban, atau akun
  kontrol buku pembantu → ditolak berpesan (H4, P10). PPN yang termasuk di nota (kas kecil ber-PPN, E6 25 Nov) dicatat
  dan DITANDAI (`ppn_termasuk`), nominal penuh tetap ke beban.
* **Sumber dana hanya rekening Kas Kecil** (O7-6: kasir showroom membayar belanja kecil dari kas kecil, uang pelanggan
  disetor utuh). Lokasi rekening dipotret (`location_id`) untuk batas per lokasi (O7-2, Tugas 2) dan showroom.
* **Orang kedua (Tugas 2, O7-2 + O0-1):** `catat` menilai `kontrol.pengeluaran_kas_kecil` dengan batas LOKASI rekening
  (berlapis grup → PT → lokasi, bawaan Rp 1.000.000; "di atas" = lebih dari) → di atas batas / jumlah orang 2 =
  `menunggu_persetujuan` tanpa kas, berpotret keputusan (`kontrol_potret`, dibekukan). `setujui` (izin
  `petty_expense.approve` + Aturan Persetujuan `petty_expense`) menolak pengaju kecuali izin putus sendiri / satu-
  satunya pemegang izin (tercatat), PERIKSA ulang, lalu kas terbit atas nama PENGAJU. `tolak` beralasan (bukan
  pengaju); `batal` draf/pengajuan tanpa kas. Antrean Pusat Persetujuan "Pengeluaran kas kecil menunggu persetujuan".
* **Alur:** `draf` (isi + lampiran) → `catat` → `dicatat` (kas + jurnal). Kas lewat pintu tunggal
  `cash_ledger.create_cash(ref_type="petty_expense", ref_id=<id>, contra_account_code=<akun kategori>)`: jurnal kas
  tahan-gagal yang sudah ada (Dr beban / Cr kas kecil, P1/P5); id kas tetap dari rujukan → catat dua kali = satu kas.
  Jurnal gagal → kas tetap tercatat `failed` (Keuangan › Posting Gagal › Transaksi Kas), dokumen tetap `dicatat`.
  `anulir` (beralasan) = pembalik kas yang ada (`post_cash_void` di pintu tahan-gagal) lalu kas `void` → `dianulir`.
  Kas turunan dokumen ini tidak bisa dianulir dari Transaksi Kas (aturan lama: `ref_type` ≠ manual).
* **PERIKSA sebelum kas** (`02` §1 langkah 1, tanpa tulisan): periode tanggal pengeluaran, rekening aktif jenis kas kecil
  milik PT, kategori aktif + akun beban sah, lampiran (`kas.pengeluaran_lampiran`), batas biaya tanpa tagihan
  (`kas.batas_biaya_tanpa_tagihan` = F8, satu fungsi batas dengan catat dari mutasi), anggaran akun & kategori
  (`budget_service.enforce_budget`).
* **Nominal** — isian uang dokumen ini kelompok `kas_bank` (`nominal_registry`, status rencana).
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, next_doc_number, now_iso, rupiah, safe_doc
from db import db

logger = logging.getLogger(__name__)

COLL = "petty_expenses"
REF_TYPE = "petty_expense"
CASH_TYPE = "kas_kecil"
DRAF, MENUNGGU, DICATAT, DITOLAK, DIBATALKAN, DIANULIR = (
    "draf", "menunggu_persetujuan", "dicatat", "ditolak", "dibatalkan", "dianulir")
STATUS_LABEL = {DRAF: "Draf", MENUNGGU: "Menunggu persetujuan", DICATAT: "Dicatat", DITOLAK: "Ditolak",
                DIBATALKAN: "Dibatalkan", DIANULIR: "Dianulir"}
ALASAN_MIN = 5   # K-14 — alasan minimum seragam
EPS = 0.005
K_LAMPIRAN = "kas.pengeluaran_lampiran"
K_BATAS_F8 = "kas.batas_biaya_tanpa_tagihan"
LAMPIRAN_OPSI = ("tidak", "di_atas_batas", "selalu")

PESAN_TIDAK_ADA = "Pengeluaran kas kecil tidak ditemukan."
PESAN_BUKAN_KAS_KECIL = ("Pengeluaran kas kecil hanya dibayar dari rekening Kas Kecil. Rekening {nama} adalah rekening "
                         "{jenis}; uang pelanggan di kas kasir disetor utuh.")
PESAN_KATEGORI = "Pilih kategori pengeluaran yang aktif di {pt}."
PESAN_KATEGORI_AKUN = ("Kategori {kat} belum punya akun beban di {pt}. Minta Finance mengisi akunnya di Pengaturan › "
                       "Keuangan & Pajak › Kategori Beban.")
PESAN_AKUN_MATI = ("Akun beban {kode} kategori {kat} tidak aktif atau tidak bisa diposting di {pt}. Perbaiki akun "
                   "kategorinya dulu.")
PESAN_AKUN_BUKAN_BEBAN = "Akun {kode} kategori {kat} bukan akun beban. Kategori pengeluaran kas kecil harus berakun beban."
PESAN_AKUN_KONTROL = ("Akun {kode} kategori {kat} adalah akun kontrol buku pembantu dan tidak bisa dibebani langsung dari "
                      "kas kecil.")
PESAN_LAMPIRAN = "Lampirkan foto nota atau bukti belanja sebelum pengeluaran ini {aksi}."
# Gabung G4-fix I-3 × G5-C: penolakan F8 tidak pernah menyuruh menaikkan batas (kontrol pemilik O5-2); tunjuk jalurnya.
PESAN_F8 = ("Pengeluaran {nominal} di atas batas biaya tanpa tagihan ({batas}): biaya sebesar itu wajib dicatat sebagai "
            "tagihan biaya dengan pemasok tercatat (Keuangan › Hutang › Tagihan › Buat tagihan biaya), lalu dibayar lewat "
            "Bayar pemasok.")
PESAN_ALASAN = f"Alasan wajib diisi (minimal {ALASAN_MIN} huruf)."
PESAN_URAIAN = "Uraian pengeluaran wajib diisi (minimal 3 huruf)."
PESAN_NOMINAL = "Nominal pengeluaran harus lebih dari 0."
PESAN_PPN = "PPN yang termasuk di nota tidak boleh negatif atau lebih besar dari nominal pengeluaran."
PESAN_BUKAN_PENGAJU = "Hanya pembuat pengeluaran ini atau pemegang akses membatalkan pengeluaran kas kecil yang bisa {aksi}."
PESAN_TERCOCOK = ("Kas {nomor} pengeluaran ini sudah dicocokkan dengan mutasi bank — lepaskan pencocokannya dulu di "
                  "Rekonsiliasi Bank.")


def _galat(status: int, pesan: str) -> HTTPException:
    return HTTPException(status_code=status, detail=pesan)


def _f(x: Any) -> float:
    try:
        return round(float(x or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _nomor(doc: Dict[str, Any]) -> str:
    return doc.get("number") or "pengeluaran ini"


def _jejak(aksi: str, actor: Dict[str, Any], catatan: str = "") -> Dict[str, Any]:
    return {"aksi": aksi, "oleh": (actor or {}).get("name") or "", "oleh_id": (actor or {}).get("id") or "",
            "pada": now_iso(), "catatan": catatan}


def pengaju_sendiri(doc: Dict[str, Any], actor: Dict[str, Any]) -> bool:
    p = doc.get("pengaju") or {}
    if p.get("id"):
        return p["id"] == (actor or {}).get("id")
    return bool(p.get("name")) and p.get("name") == (actor or {}).get("name")


async def _nama_pt(entity_id: str) -> str:
    from services.cash_ledger import _nama_pt as nama
    return await nama(entity_id)


# ── Pengaturan (G5-C) ────────────────────────────────────────────────────────────────────────────────────────────────
async def _nilai(key: str, ctx: Dict[str, Any]) -> Any:
    """Nilai pengaturan berlapis; galat baca = bawaan registry (`02` §2.2, KF-06)."""
    import config_registry as registry
    from services.config_resolver import value_of
    try:
        return await value_of(key, ctx)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[petty_expense] %s gagal dibaca, pakai bawaan: %s", key, exc)
        return registry.require(key)["default"]


async def aturan_lampiran(entity_id: str) -> str:
    """`kas.pengeluaran_lampiran` PT: `tidak` · `di_atas_batas` (wajib bila butuh orang kedua) · `selalu`."""
    v = str(await _nilai(K_LAMPIRAN, {"entity_id": entity_id or ""}) or "tidak").strip()
    return v if v in LAMPIRAN_OPSI else "tidak"


AKSI = "pengeluaran_kas_kecil"


async def batas_lokasi(entity_id: str, location_id: str = "") -> float:
    """O7-2 — batas orang kedua pengeluaran kas kecil untuk LOKASI rekening kas kecil (berlapis grup → PT → lokasi;
    `kontrol.pengeluaran_kas_kecil.batas_nominal`, bawaan Rp 1.000.000; 0 = tidak dipakai)."""
    from config_catalog_kontrol import kunci_batas
    ctx: Dict[str, Any] = {"entity_id": entity_id or ""}
    if location_id:
        ctx["location_id"] = location_id
    return _f(await _nilai(kunci_batas(AKSI), ctx))


async def keputusan_orang_kedua(doc: Dict[str, Any], location_id: Optional[str] = None) -> Dict[str, Any]:
    """Potret keputusan "butuh orang kedua" (`02` §2.3) dengan batas LOKASI rekening; dipotret saat diajukan sehingga
    perubahan batas sesudahnya tidak menggeser dokumen yang menunggu. G5-C R1 (T2 M1) — `location_id` = lokasi rekening
    yang DIBACA saat Catat (bukan potret draf); None = lokasi tersimpan di dokumen."""
    from services import dual_control
    eid, amount = doc["entity_id"], _f(doc.get("amount"))
    loc = (doc.get("location_id") or "") if location_id is None else location_id
    batas = await batas_lokasi(eid, loc)
    dua = await dual_control.butuh_orang_kedua(AKSI, eid, amount, batas=batas)
    potret = await dual_control.potret_keputusan(AKSI, eid, amount, dua_orang=dua)
    potret["batas_nominal"] = batas
    potret["location_id"] = loc
    return potret


async def batas_tanpa_tagihan(entity_id: str) -> float:
    """F8 — `kas.batas_biaya_tanpa_tagihan` (G3-E1; 0 = tanpa batas). Satu kunci untuk biaya dari mutasi dan
    pengeluaran kas kecil."""
    return _f(await _nilai(K_BATAS_F8, {"entity_id": entity_id or ""}))


# ── PERIKSA (tanpa tulisan) ──────────────────────────────────────────────────────────────────────────────────────────
async def periksa_rekening(entity_id: str, account_id: str) -> Dict[str, Any]:
    """Rekening aktif milik PT berjenis Kas Kecil (kosong = rekening kas kecil tunggal PT). Lainnya → 409 berpesan."""
    from services import cash_ledger
    from services.cash_ledger import CASH_TYPE_LABEL
    try:
        rek = await cash_ledger.periksa_rekening(entity_id, account_id or "", CASH_TYPE)
    except cash_ledger.CashRejected as exc:
        raise _galat(exc.status_code, str(exc.detail)) from exc
    if rek["cash_type"] != CASH_TYPE:
        raise _galat(409, PESAN_BUKAN_KAS_KECIL.format(nama=(rek.get("account") or {}).get("name") or "itu",
                                                       jenis=CASH_TYPE_LABEL.get(rek["cash_type"], "lain")))
    return rek


async def kategori_pt(entity_id: str, code: str) -> Dict[str, Any]:
    """Kategori pengeluaran AKTIF yang efektif untuk PT (lapisan PT menang atas grup — sama dengan LPJ). Baris efektif
    dibaca termasuk yang nonaktif, supaya kategori yang dimatikan khusus PT ini tidak jatuh ke baris grupnya."""
    from services import cash_advance_service as cas
    for c in await cas.list_expense_categories(active_only=False, entity_id=entity_id):
        if c.get("code") == (code or "").strip() and c.get("active", True) is not False:
            return c
    raise _galat(400, PESAN_KATEGORI.format(pt=await _nama_pt(entity_id)))


async def akun_kategori(entity_id: str, kategori: Dict[str, Any]) -> Dict[str, Any]:
    """Akun beban kategori di PT dokumen (P9). Tidak ditebak: kosong / nonaktif / header / bukan beban / akun kontrol →
    409 berpesan (H4, P10). → `{"code", "name"}`."""
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    kat = kategori.get("label") or kategori.get("code") or "ini"
    pt = await _nama_pt(entity_id)
    kode = str(kategori.get("account_code") or "").strip()
    if not kode:
        raise _galat(409, PESAN_KATEGORI_AKUN.format(kat=kat, pt=pt))
    akun = (await gl.effective_accounts([kode], entity_id or None)).get(kode) or {}
    if not akun or akun.get("is_active") is False or akun.get("is_postable") is False:
        raise _galat(409, PESAN_AKUN_MATI.format(kode=kode, kat=kat, pt=pt))
    if (akun.get("type") or "") != "expense":
        raise _galat(409, PESAN_AKUN_BUKAN_BEBAN.format(kode=kode, kat=kat))
    if kode in await glm.control_accounts(entity_id):
        raise _galat(409, PESAN_AKUN_KONTROL.format(kode=kode, kat=kat))
    return {"code": kode, "name": akun.get("name") or ""}


PESAN_SALDO = ("Saldo buku {nama} tinggal {saldo}, kurang dari pengeluaran {nominal}. Isi ulang kas kecil dulu (Kas Kecil "
               "› Dana tetap) atau catat sebesar uang yang ada.")
PESAN_SALDO_PERINGATAN = ("Saldo buku {nama} hanya {saldo}, kurang dari pengeluaran {nominal}: saldo buku kas kecil jadi "
                          "minus. Periksa saldo di Rekening & Saldo atau isi ulang kas kecil.")
# G5-fix I-2 — kalimat yang sama untuk Bayar reimbursement dari rekening kas kecil (tidak bisa dibayar sebagian).
PESAN_SALDO_REIMBURSEMENT = ("Saldo buku {nama} tinggal {saldo}, kurang dari pembayaran reimbursement {nominal}. Isi ulang "
                             "kas kecil dulu (Kas Kecil › Dana tetap) atau bayar dari rekening kas/bank lain.")
PESAN_SALDO_PERINGATAN_REIMBURSEMENT = ("Saldo buku {nama} hanya {saldo}, kurang dari pembayaran reimbursement {nominal}: "
                                        "saldo buku kas kecil jadi minus. Periksa saldo di Rekening & Saldo atau isi ulang "
                                        "kas kecil.")
_PESAN_SALDO_JENIS = {"pengeluaran": (PESAN_SALDO, PESAN_SALDO_PERINGATAN),
                      "reimbursement": (PESAN_SALDO_REIMBURSEMENT, PESAN_SALDO_PERINGATAN_REIMBURSEMENT)}
K_SALDO_MINUS = "kas.kas_kecil_saldo_minus"


async def aturan_saldo_minus(entity_id: str) -> str:
    """G5-C R2 (N5) — `kas.kas_kecil_saldo_minus` PT: `tolak` (bawaan) · `peringatkan`."""
    v = str(await _nilai(K_SALDO_MINUS, {"entity_id": entity_id or ""}) or "tolak").strip()
    return v if v in ("tolak", "peringatkan") else "tolak"


async def saldo_rekening(account_id: str) -> float:
    """Saldo buku rekening kas kecil — aturan yang sama dengan Rekening & Saldo dan dana tetap (`bank_service._txns_for`,
    `_balance`: saldo awal + kas masuk − kas keluar, kas batal tidak dihitung)."""
    from services import bank_service as bs
    acc = await db.bank_accounts.find_one({"id": account_id}, {"_id": 0, "opening_balance": 1}) or {}
    return bs._balance(float(acc.get("opening_balance") or 0), await bs._txns_for(account_id))   # noqa: SLF001


async def _kunci_rekening(rek: Dict[str, Any], actor: Dict[str, Any], nomor: str = "", *,
                          jenis: str = "pengeluaran") -> str:
    """G5-C R2 (N2) — kunci per rekening kas kecil selama cek saldo + kas terbit: kunci dana tetap yang sudah ada
    (`petty_float_service._kunci`, `petty_float_locks`, ambil-alih kunci basi). Dua Catat/Setujui bersamaan dari satu
    rekening → yang kedua 409, sehingga saldo yang diperiksa = saldo saat kas terbit. → token. R3 (R2-n2) — kunci
    mencatat nomor pengeluaran pemegangnya; yang kalah diberi tahu pemegang sebenarnya (`pfs.pesan_pemegang`).
    G5-fix I-2 — `jenis="reimbursement"`: Bayar reimbursement dari rekening kas kecil memegang kunci yang sama."""
    from services import petty_float_service as pfs
    nama = (rek.get("account") or {}).get("name") or rek["account_id"]
    return await pfs._kunci(rek["account_id"], nama, actor, jenis=jenis, nomor=nomor)


async def _lepas_rekening(account_id: str, token: str) -> None:
    from services import petty_float_service as pfs
    if token:
        await pfs._lepas(account_id, token)


async def periksa_saldo_kas_kecil(rek: Dict[str, Any], nominal: float, entity_id: str, *,
                                  jenis: str = "pengeluaran") -> str:
    """SATU aturan "saldo kas kecil tidak boleh minus" (G5-C R1 T1 M2 + R2 N5; G5-fix I-2): uang keluar `nominal` di atas
    saldo buku rekening kas kecil → 409 berkalimat bila `kas.kas_kecil_saldo_minus` PT = `tolak` (bawaan), selain itu
    kalimat peringatan. → peringatan ("" bila saldo cukup). Pemanggil memegang kunci rekening (`_kunci_rekening`) supaya
    saldo yang diperiksa = saldo saat kas terbit. `jenis`: `pengeluaran` · `reimbursement` (kalimatnya)."""
    saldo = await saldo_rekening(rek["account_id"])
    if _f(nominal) <= saldo + EPS:
        return ""
    tolak_t, ingat_t = _PESAN_SALDO_JENIS.get(jenis, _PESAN_SALDO_JENIS["pengeluaran"])
    isi = {"nama": (rek.get("account") or {}).get("name") or "rekening ini", "saldo": rupiah(saldo),
           "nominal": rupiah(_f(nominal))}
    if await aturan_saldo_minus(entity_id) == "tolak":   # G5-C R2 (N5) — aturannya pengaturan per PT
        raise _galat(409, tolak_t.format(**isi))
    return ingat_t.format(**isi)


async def jaga_saldo_kas_kecil(rek: Dict[str, Any], nominal: float, entity_id: str, actor: Dict[str, Any], *,
                               jenis: str, nomor: str = "") -> Tuple[str, str]:
    """G5-fix I-2 — pintu uang keluar dari rekening kas kecil di luar Catat/Setujui pengeluaran (Bayar reimbursement):
    kunci rekening (sama dengan pengeluaran & isi ulang) + `periksa_saldo_kas_kecil`. → `(token kunci, peringatan)`;
    pemanggil melepas kunci dengan `lepas_kunci_rekening` sesudah kas terbit (sesudah klaim dokumennya dilepas — urutan
    sama dengan Catat). Saldo ditolak / galat → kunci dilepas di sini lalu galatnya diteruskan."""
    token = await _kunci_rekening(rek, actor, nomor, jenis=jenis)
    try:
        return token, await periksa_saldo_kas_kecil(rek, nominal, entity_id, jenis=jenis)
    except BaseException:
        await _lepas_rekening(rek["account_id"], token)
        raise


async def lepas_kunci_rekening(account_id: str, token: str) -> None:
    """Lepas kunci rekening kas kecil yang diambil `jaga_saldo_kas_kecil` (token kosong = tidak ada kunci)."""
    await _lepas_rekening(account_id, token)


async def _lepas_semua(doc_id: str, token: str, rek_id: str, kunci_rek: str) -> None:
    """G5-C R3 (R2-n4) — urutan `finally` Catat/Setujui: klaim dokumen DULU, lalu kunci rekening, masing-masing tetap
    dicoba walau yang lain melempar (galat basis data saat melepas kunci rekening tidak meninggalkan `saga_lock`)."""
    from services import atomic_claim as _saga
    try:
        await _saga.release(COLL, doc_id, token)
    finally:
        await _lepas_rekening(rek_id, kunci_rek)


async def _periksa_periode(entity_id: str, tanggal: str) -> None:
    from services import gl_service as gl
    try:
        await gl.preflight_posting(entity_id, tanggal)
    except gl.ClosedPeriodError as exc:
        raise _galat(409, str(exc)) from exc


def _isian(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Isian form dibersihkan (validasi bentuk, tanpa database)."""
    from services.book_date import tanggal_buku
    uraian = str(payload.get("uraian") or "").strip()
    if len(uraian) < 3:
        raise _galat(400, PESAN_URAIAN)
    amount = _f(payload.get("amount"))
    if amount <= EPS:
        raise _galat(400, PESAN_NOMINAL)
    ppn = _f(payload.get("ppn_termasuk"))
    if ppn < 0 or ppn > amount + EPS:
        raise _galat(400, PESAN_PPN)
    try:
        tanggal = tanggal_buku(payload.get("tanggal") or None)
    except ValueError as exc:
        raise _galat(400, "Tanggal pengeluaran tidak dikenali. Pilih tanggal dari kalender.") from exc
    return {"tanggal": tanggal, "uraian": uraian[:300], "amount": amount, "ppn_termasuk": ppn,
            "pihak": str(payload.get("pihak") or "").strip()[:120], "category": str(payload.get("category") or "").strip(),
            "account_id": str(payload.get("account_id") or "").strip()}


async def _lengkapi(entity_id: str, isi: Dict[str, Any]) -> Dict[str, Any]:
    """Isian + rekening & kategori yang diperiksa (PT dokumen)."""
    rek = await periksa_rekening(entity_id, isi["account_id"])
    kat = await kategori_pt(entity_id, isi["category"])
    acc = rek.get("account") or {}
    return {**isi, "account_id": rek["account_id"], "account_name": acc.get("name") or "",
            "location_id": acc.get("location_id") or "", "cash_type": CASH_TYPE,
            "category": kat["code"], "category_label": kat.get("label") or kat["code"]}


def _id_dari_kunci(entity_id: str, kunci: str) -> str:
    return "exp_" + hashlib.sha1(f"{entity_id}|{kunci}".encode("utf-8")).hexdigest()[:24]


def _bentuk(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = safe_doc(dict(doc))
    out["status_label"] = STATUS_LABEL.get(out.get("status"), out.get("status") or "")
    out["lampiran"] = [{k: v for k, v in a.items() if k != "path"} for a in (out.get("lampiran") or [])]
    return out


async def _ambil(doc_id: str) -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise _galat(404, PESAN_TIDAK_ADA)
    return doc


async def _kas(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    return await db.cash_transactions.find_one({"ref_type": REF_TYPE, "ref_id": doc["id"], "status": {"$ne": "void"}},
                                               {"_id": 0})


# ── Baca ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def rincian(doc_id: str) -> Dict[str, Any]:
    doc = await _ambil(doc_id)
    out = _bentuk(doc)
    kas = await db.cash_transactions.find_one({"id": doc.get("cash_id") or "__none__"}, {"_id": 0}) \
        if doc.get("cash_id") else await _kas(doc)
    if kas:
        je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"],
                                                "status": {"$ne": "void"}}, {"_id": 0, "id": 1, "number": 1})
        out["kas"] = {"id": kas["id"], "number": kas.get("number", ""), "status": kas.get("status", ""),
                      "gl_status": kas.get("gl_status", ""), "gl_error": kas.get("gl_error", ""),
                      "journal_entry_id": (je or {}).get("id", ""), "journal_entry_number": (je or {}).get("number", ""),
                      "bukti_kas_id": kas.get("bukti_kas_id", ""), "bukti_kas_number": kas.get("bukti_kas_number", ""),
                      "reconciled": float(kas.get("reconciled_amount") or 0) > 0}
    return out


async def daftar(entity_ids: List[str], *, status: str = "", q: str = "", page: int = 1,
                 page_size: int = 25) -> Dict[str, Any]:
    from pagination import build_search, envelope, merge_query
    query: Dict[str, Any] = {"entity_id": {"$in": list(entity_ids or [])}}
    if status:
        query["status"] = status
    query = merge_query(query, build_search(q, ("number", "uraian", "pihak", "category_label", "pengaju.name")))
    total = await db[COLL].count_documents(query)
    rows = await db[COLL].find(query, {"_id": 0}).sort([("tanggal", -1), ("created_at", -1), ("id", -1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    counts: Dict[str, int] = {}
    base = {"entity_id": {"$in": list(entity_ids or [])}}
    for st in STATUS_LABEL:
        counts[st] = await db[COLL].count_documents({**base, "status": st})
    res = envelope([_bentuk(r) for r in rows], total, page, page_size)
    res["status_counts"] = counts
    return res


async def aturan(entity_id: str, account_id: str = "") -> Dict[str, Any]:
    """Untuk layar SEBELUM dikirim (catatan form). Keputusan tetap di `catat`."""
    out: Dict[str, Any] = {"lampiran": await aturan_lampiran(entity_id),
                           "batas_tanpa_tagihan": await batas_tanpa_tagihan(entity_id)}
    from services import dual_control
    loc = ""
    if account_id:
        rek = await periksa_rekening(entity_id, account_id)
        loc = (rek.get("account") or {}).get("location_id") or ""
        out["account_id"] = rek["account_id"]
        out["location_id"] = loc
    nilai = await dual_control.nilai_aksi(AKSI, entity_id)
    out["min_orang"] = nilai["min_orang"]
    out["batas_orang_kedua"] = await batas_lokasi(entity_id, loc)
    return out


# ── Draf ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def buat(payload: Dict[str, Any], actor: Dict[str, Any], entity_id: str, idem_key: str = "") -> Dict[str, Any]:
    """Draf pengeluaran (belum ada kas). Kunci idempotensi sama → draf yang sama (id turunan PT + kunci). G5-C R1 (T1 M1)
    — kunci dicari SEBELUM isian divalidasi ulang: kirim ulang sesudah rekening/kategori dimatikan tetap mendapat draf
    yang sudah ada (pola `reimbursement_service.buat`)."""
    kunci = (idem_key or "").strip()[:120]
    doc_id = _id_dari_kunci(entity_id, kunci) if kunci else new_id("exp")
    if kunci:
        ada = await db[COLL].find_one({"id": doc_id}, {"_id": 0})
        if ada:
            return _bentuk(ada)
    isi = await _lengkapi(entity_id, _isian(payload))
    now = now_iso()
    nomor = await next_doc_number(COLL, "number", "EXP-", entity_id=entity_id)
    doc = {"id": doc_id, "number": nomor, "entity_id": entity_id, **isi, "status": DRAF, "lampiran": [],
           "pengaju": {"id": (actor or {}).get("id") or "", "name": (actor or {}).get("name") or ""},
           "idempotency_key": kunci, "cash_id": "", "cash_number": "", "jejak": [_jejak("buat", actor)],
           "created_at": now, "updated_at": now}
    await db[COLL].update_one({"id": doc_id}, {"$setOnInsert": doc}, upsert=True)
    return _bentuk(await _ambil(doc_id))


async def ubah(doc_id: str, payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    doc = await _ambil(doc_id)
    if doc.get("status") != DRAF:
        raise _galat(409, f"Pengeluaran {_nomor(doc)} sudah {STATUS_LABEL.get(doc.get('status'), '').lower()}, jadi "
                          "isinya tidak bisa diubah.")
    if not pengaju_sendiri(doc, actor):
        raise _galat(403, "Hanya pembuat pengeluaran ini yang bisa mengubah drafnya.")
    _tolak_bila_diklaim(doc)
    await _tolak_bila_kas_terbit(doc)
    isi = await _lengkapi(doc["entity_id"], _isian({**doc, **{k: v for k, v in payload.items() if v is not None}}))
    # G5-C R1 (T1 I1) — draf yang sedang dicatat/diajukan (berklaim) tidak boleh berubah: nominal yang diperiksa = nominal
    # yang menjadi kas.
    res = await db[COLL].find_one_and_update(
        {"id": doc_id, "status": DRAF, "saga_lock": {"$exists": False}},
        {"$set": {**isi, "updated_at": now_iso()}, "$push": {"jejak": _jejak("ubah", actor)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not res:
        _tolak_bila_diklaim(await _ambil(doc_id))
        raise _galat(409, f"Pengeluaran {_nomor(doc)} berubah saat disimpan. Muat ulang.")
    return _bentuk(res)


PESAN_DIKLAIM = ("Pengeluaran {nomor} sedang diproses (dicatat atau diajukan), jadi isi dan buktinya tidak bisa diubah "
                 "sekarang. Muat ulang sebentar lagi.")


def _tolak_bila_diklaim(doc: Dict[str, Any]) -> None:
    """G5-C R1 (T1 I1) — draf berklaim (`saga_lock`: Catat/Setujui sedang berjalan) tidak boleh diubah isi/buktinya."""
    if doc.get("saga_lock"):
        raise _galat(409, PESAN_DIKLAIM.format(nomor=_nomor(doc)))


# ── Lampiran (hanya saat draf) ────────────────────────────────────────────────────────────────────────────────────────
def _lampiran_aktif(doc: Dict[str, Any], att_id: str) -> Dict[str, Any]:
    att = next((a for a in (doc.get("lampiran") or []) if a.get("id") == att_id), None)
    if not att:
        raise _galat(404, "Lampiran tidak ditemukan")
    return att


async def tambah_lampiran(doc_id: str, filename: str, content_type: str, data: bytes,
                          actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import storage_service as storage
    doc = await _ambil(doc_id)
    if doc.get("status") != DRAF:
        raise _galat(409, f"Pengeluaran {_nomor(doc)} sudah dikirim, jadi lampirannya tidak bisa diubah.")
    _tolak_bila_diklaim(doc)
    await _tolak_bila_kas_terbit(doc)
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
        raise _galat(409, f"Pengeluaran {_nomor(doc)} sudah dikirim, jadi lampirannya tidak bisa diubah.")
    return {k: v for k, v in att.items() if k != "path"}


async def ambil_lampiran(doc_id: str, att_id: str):
    from services import storage_service as storage
    att = _lampiran_aktif(await _ambil(doc_id), att_id)
    try:
        data, _ = await storage.get_object(att["path"])
    except (FileNotFoundError, ValueError) as exc:
        raise _galat(404, "Berkas lampiran tidak ditemukan di penyimpanan.") from exc
    return att, data


async def hapus_lampiran(doc_id: str, att_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import storage_service as storage
    doc = await _ambil(doc_id)
    att = _lampiran_aktif(doc, att_id)
    _tolak_bila_diklaim(doc)
    await _tolak_bila_kas_terbit(doc)
    res = await db[COLL].update_one({"id": doc_id, "status": DRAF, "saga_lock": {"$exists": False}},
                                    {"$pull": {"lampiran": {"id": att_id}}, "$set": {"updated_at": now_iso()}})
    if not res.modified_count:
        _tolak_bila_diklaim(await _ambil(doc_id))
        raise _galat(409, f"Pengeluaran {_nomor(doc)} sudah dikirim, jadi lampirannya tidak bisa diubah.")
    try:
        await storage.delete_object(att.get("path", ""))
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True}


# ── Catat ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _periksa_catat(doc: Dict[str, Any], actor: Dict[str, Any], *, aksi: str = "dicatat",
                         wajib_lampiran: bool = False) -> Dict[str, Any]:
    """PERIKSA tanpa tulisan sebelum kas terbit. → `{"rek", "akun", "budget_check"}`. Gagal → 4xx berkalimat."""
    from services import budget_service as bs
    eid = doc["entity_id"]
    await _periksa_periode(eid, doc.get("tanggal") or "")
    rek = await periksa_rekening(eid, doc.get("account_id") or "")
    kat = await kategori_pt(eid, doc.get("category") or "")
    akun = await akun_kategori(eid, kat)
    amount = _f(doc.get("amount"))
    if wajib_lampiran and not (doc.get("lampiran") or []):
        raise _galat(400, PESAN_LAMPIRAN.format(aksi=aksi))
    # G5-C R1 (T1 M2) — uang fisik kas kecil tidak bisa minus: pengeluaran di atas saldo buku rekening ditolak berkalimat
    # (dinilai saat Catat dan lagi saat Setujui). Satu aturan dengan Bayar reimbursement dari kas kecil (G5-fix I-2);
    # pintu kas lain (kas manual, PD/LPJ, opname) belum memeriksa saldo — pertanyaan pemilik.
    saldo_peringatan = await periksa_saldo_kas_kecil(rek, amount, eid)
    batas = await batas_tanpa_tagihan(eid)
    if batas > EPS and amount > batas + EPS:
        raise _galat(409, PESAN_F8.format(nominal=rupiah(amount), batas=rupiah(batas)))
    targets = [{"dimension": bs.DIM_ACCOUNT, "key": akun["code"], "amount": amount},
               {"dimension": bs.DIM_CATEGORY, "key": kat["code"], "amount": amount}]
    try:
        budget_check = await bs.enforce_budget(eid, targets, when="cash_out", date=doc.get("tanggal") or "",
                                               actor=actor)
    except ValueError as exc:
        raise _galat(400, str(exc)) from exc
    return {"rek": rek, "akun": akun, "kategori": kat, "budget_check": budget_check,
            "saldo_peringatan": saldo_peringatan}


async def _terbitkan_kas(doc: Dict[str, Any], periksa: Dict[str, Any], *, pembuat: str,
                         extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """EFEK + JURNAL lewat pintu kas tunggal. Jurnal gagal → kas tetap tercatat (`failed`, Posting Gagal) dan
    dikembalikan; ditolak di PERIKSA kas → `CashRejected` (pemanggil melepas klaim)."""
    from services import cash_ledger
    uraian = doc.get("uraian") or ""
    pihak = doc.get("pihak") or ""
    try:
        return await cash_ledger.create_cash(
            entity_id=doc["entity_id"], direction="out", amount=_f(doc.get("amount")), ref_type=REF_TYPE,
            ref_id=doc["id"], account_id=periksa["rek"]["account_id"], cash_type=CASH_TYPE,
            txn_date=doc.get("tanggal") or "", category=doc.get("category_label") or doc.get("category") or "",
            description=f"{uraian} — {pihak}" if pihak else uraian, actor=pembuat or "system",
            contra_account_code=periksa["akun"]["code"],
            extra={"petty_expense_number": doc.get("number") or "", "budget_check": periksa.get("budget_check"),
                   **(extra or {})})
    except cash_ledger.CashPostingError as exc:
        return exc.txn


async def catat(doc_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST /api/kas-kecil/pengeluaran/{id}/catat` — draf → kas + jurnal (`dicatat`), atau — bila butuh orang kedua
    (`kontrol.pengeluaran_kas_kecil`: jumlah orang 2, atau nominal di atas batas LOKASI rekening, O7-2) — pengajuan
    `menunggu_persetujuan` tanpa kas, berpotret keputusan. Panggilan ulang untuk dokumen yang sudah `dicatat` /
    `menunggu_persetujuan` mengembalikan dokumennya (kas/pengajuan yang sama)."""
    from services import atomic_claim as _saga
    from services import cash_ledger
    doc = await _ambil(doc_id)
    if doc.get("status") in (DICATAT, MENUNGGU):
        return await rincian(doc_id)
    if doc.get("status") != DRAF:
        raise _galat(409, f"Pengeluaran {_nomor(doc)} sudah {STATUS_LABEL.get(doc.get('status'), '').lower()}.")
    if not pengaju_sendiri(doc, actor):
        raise _galat(403, "Hanya pembuat pengeluaran ini yang bisa mencatatnya. Rekan lain cukup membuka rinciannya.")
    # G5-C R1 (T2 C1 + T1 I1) — KLAIM DULU, lalu keputusan orang kedua + PERIKSA atas dokumen YANG DIKLAIM (`lk`): isi
    # draf tidak bisa berubah lagi (`ubah`/lampiran menolak dokumen berklaim), jadi nominal yang dinilai = nominal kas.
    # PERIKSA gagal → klaim dilepas (finally), tanpa tulisan lain.
    lk = await _saga.claim(COLL, doc_id, "petty_expense_catat", precondition={"status": DRAF},
                           actor=(actor or {}).get("name") or "",
                           detail=f"Pengeluaran {_nomor(doc)} sedang diproses atau sudah berubah. Muat ulang.",
                           niat={"pelaku": _pelaku(actor)})
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    kunci_rek, rek_id = "", ""
    try:
        kas_ada = await _kas(lk)
        if kas_ada:   # G5-C R2 (N1) — kas sudah terbit oleh Catat sebelumnya yang mati sebelum SELESAI
            await _tuntaskan_dari_kas(lk, kas_ada, token, actor, "catat")
            return await rincian(doc_id)
        eid = lk["entity_id"]
        lampiran = await aturan_lampiran(eid)
        rek = await periksa_rekening(eid, lk.get("account_id") or "")
        loc = (rek.get("account") or {}).get("location_id") or ""   # T2 M1 — lokasi rekening saat Catat
        potret = await keputusan_orang_kedua(lk, location_id=loc)
        dua = bool(potret.get("dua_orang"))
        wajib = lampiran == "selalu" or (lampiran == "di_atas_batas" and dua)
        if not dua:   # G5-C R2 (N2) — cek saldo + kas terbit di bawah kunci rekening
            rek_id = rek["account_id"]
            kunci_rek = await _kunci_rekening(rek, actor, _nomor(lk))
        periksa = await _periksa_catat(lk, actor, aksi="diajukan" if dua else "dicatat", wajib_lampiran=wajib)
        if dua:   # ── pengajuan: tanpa kas, tanpa jurnal ──
            upd = _saga.finish_set({"status": MENUNGGU, "kontrol_potret": potret, "location_id": loc,
                                    "budget_check": periksa.get("budget_check"), "diajukan_pada": now_iso(),
                                    "updated_at": now_iso()})
            upd["$push"] = {"jejak": _jejak("ajukan", actor, f"di atas batas {rupiah(potret.get('batas_nominal'))}"
                                            if potret.get("sebab") == "batas_nominal" else "harus dua orang")}
            await db[COLL].update_one({"id": doc_id, f"{_saga.LOCK}.token": token}, upd)
            return await rincian(doc_id)
        isi = {"account_code": periksa["akun"]["code"], "account_code_name": periksa["akun"]["name"],
               "budget_check": periksa.get("budget_check"), "kontrol_potret": potret,
               "saldo_peringatan": periksa.get("saldo_peringatan") or "", "location_id": loc}
        await _simpan_niat_kas(doc_id, token, isi)   # G5-C R3 (R2-n3) — dipakai Catat ulang bila mati sesudah kas
        try:
            kas = await _terbitkan_kas(lk, periksa, pembuat=(actor or {}).get("name") or "")
        except cash_ledger.CashRejected as exc:
            raise _galat(exc.status_code, str(exc.detail)) from exc
        upd = _saga.finish_set({**isi, "status": DICATAT, "cash_id": kas.get("id") or "",
                                "cash_number": kas.get("number") or "", "dicatat_pada": now_iso(), "updated_at": now_iso()})
        upd["$unset"][NIAT_KAS] = ""
        upd["$push"] = {"jejak": _jejak("catat", actor, f"kas {kas.get('number') or ''}".strip())}
        await db[COLL].update_one({"id": doc_id, f"{_saga.LOCK}.token": token}, upd)
    finally:
        await _lepas_semua(doc_id, token, rek_id, kunci_rek)
    return await rincian(doc_id)


# ── Orang kedua: setujui / tolak ─────────────────────────────────────────────────────────────────────────────────────
PESAN_ORANG_KEDUA = ("Pengeluaran kas kecil ini harus disetujui orang lain: Anda yang mengajukannya. Minta orang lain "
                     "yang berizin menyetujui pengeluaran kas kecil. Admin dapat mengubah batas atau aturan ini di "
                     "Pengaturan › Persetujuan › Kontrol dua orang.")
PESAN_TOLAK_SENDIRI = "Pengeluaran ini Anda ajukan sendiri, jadi tidak bisa Anda tolak. Pakai Batal bila tidak jadi."


def _pengaju(doc: Dict[str, Any]) -> List[str]:
    p = doc.get("pengaju") or {}
    return [x for x in (p.get("id"), p.get("name")) if x]


PESAN_KAS_TERBIT = ("Kas {kas} pengeluaran {nomor} sudah terbit, jadi pengeluaran ini tidak bisa diubah atau dibatalkan "
                    "lagi. Tekan {tombol} lagi untuk menuntaskannya tanpa kas baru, lalu Anulir bila tidak jadi.")


async def _tolak_bila_kas_terbit(doc: Dict[str, Any]) -> None:
    """G5-C R2 (N1) — draf/pengajuan yang kasnya sudah terbit (proses Catat/Setujui mati sebelum SELESAI): isi, bukti,
    Batal, Tolak, dan Anulir ditolak dengan jalan keluarnya — Catat lagi (draf) / Setujui lagi (pengajuan)."""
    kas = await _kas(doc)
    if kas:
        raise _galat(409, PESAN_KAS_TERBIT.format(kas=kas.get("number", ""), nomor=_nomor(doc),
                                                  tombol="Setujui" if doc.get("status") == MENUNGGU else "Catat"))


NIAT_KAS = "niat_kas"


async def _simpan_niat_kas(doc_id: str, token: str, isi: Dict[str, Any]) -> None:
    """G5-C R3 (R2-n3) — NIAT di bawah klaim dokumen, tepat sebelum kas terbit: isi dokumen hasil PERIKSA. Dibaca
    `_tuntaskan_dari_kas` bila proses mati sesudah kas terbit; dicabut saat SELESAI."""
    from services import atomic_claim as _saga
    await db[COLL].update_one({"id": doc_id, f"{_saga.LOCK}.token": token}, {"$set": {NIAT_KAS: isi}})


async def _tuntaskan_dari_kas(lk: Dict[str, Any], kas: Dict[str, Any], token: str, actor: Dict[str, Any],
                              aksi: str) -> None:
    """G5-C R2 (N1) — kas dokumen ini sudah terbit (Catat/Setujui sebelumnya mati sesudah kas, sebelum SELESAI): dokumen
    dituntaskan dari kas itu, tanpa kas baru dan tanpa PERIKSA ulang (saldo, F8, anggaran sudah dinilai saat kas terbit;
    menilai lagi akan ikut menghitung kas ini sendiri). Pemanggil memegang klaim (`token`)."""
    from services import atomic_claim as _saga
    now = now_iso()
    nama, nama_id = (actor or {}).get("name") or "", (actor or {}).get("id") or ""
    # G5-C R3 (R2-n3) — isi = NIAT yang disimpan tepat sebelum kas terbit (hasil PERIKSA saat itu: nama akun, cek
    # anggaran, potret kontrol, lokasi; penyetuju yang menerbitkan kas), sama dengan jalur normal.
    niat = dict(lk.get(NIAT_KAS) or {})
    if not niat.get("account_code_name"):   # tanpa niat (mis. kas terbit sebelum niat ada): nama akun dari kategori
        try:
            akun = await akun_kategori(lk["entity_id"], await kategori_pt(lk["entity_id"], lk.get("category") or ""))
            niat.setdefault("account_code", akun["code"])
            niat["account_code_name"] = akun["name"]
        except HTTPException:
            pass
    fields: Dict[str, Any] = {**niat, "status": DICATAT, "cash_id": kas["id"], "cash_number": kas.get("number") or "",
                              "account_code": kas.get("contra_account_code") or niat.get("account_code")
                              or lk.get("account_code") or "",
                              "dicatat_pada": now, "updated_at": now}
    if aksi == "setujui":
        fields.update({"disetujui_oleh": kas.get("disetujui_oleh") or niat.get("disetujui_oleh") or nama,
                       "disetujui_oleh_id": kas.get("disetujui_oleh_id") or niat.get("disetujui_oleh_id") or nama_id,
                       "disetujui_pada": kas.get("disetujui_pada") or niat.get("disetujui_pada") or now,
                       "terbit_error": ""})
    upd = _saga.finish_set(fields)
    upd["$unset"][NIAT_KAS] = ""
    upd["$push"] = {"jejak": _jejak(aksi, actor, f"dituntaskan dari kas {kas.get('number') or ''} yang sudah terbit")}
    await db[COLL].update_one({"id": lk["id"], f"{_saga.LOCK}.token": token}, upd)


async def setujui(doc_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST …/{id}/approve` — orang kedua menyetujui pengajuan; kas + jurnal terbit atas nama PENGAJU. Penilaian dua
    orang DIBEKUKAN dari potret saat diajukan (batas tidak dinilai ulang). PERIKSA ulang tanpa tulisan (periode,
    rekening, kategori & akun, F8, anggaran); gagal → 409, pengajuan tetap menunggu. Kas ditolak di tengah → tetap
    menunggu dengan `terbit_error` (Setujui lagi = kas yang sama, id tetap)."""
    from services import atomic_claim as _saga
    from services import cash_ledger
    from services import dual_control
    doc = await _ambil(doc_id)
    if doc.get("status") == DICATAT:
        return await rincian(doc_id)
    if doc.get("status") != MENUNGGU:
        raise _galat(409, f"Pengeluaran {_nomor(doc)} tidak menunggu persetujuan "
                          f"({STATUS_LABEL.get(doc.get('status'), '').lower()}).")
    eid = doc["entity_id"]
    try:
        # literal aksi di baris pemanggilan: dikenali penjaga titik pasang KF-T6 (U15)
        await dual_control.tolak_bila_pelaku_sama("pengeluaran_kas_kecil", doc, actor, eid,
                                                  nominal=_f(doc.get("amount")), pengaju=_pengaju(doc),
                                                  dua_orang=dual_control.dua_orang_dari(doc.get("kontrol_potret")))
    except HTTPException as exc:
        if exc.status_code == 403:
            raise _galat(403, PESAN_ORANG_KEDUA) from exc
        raise
    # G5-C R1 (T2 C1) — klaim dulu, PERIKSA ulang atas dokumen yang diklaim (gagal → klaim dilepas, tetap menunggu).
    lk = await _saga.claim(COLL, doc_id, "petty_expense_setujui", precondition={"status": MENUNGGU},
                           actor=(actor or {}).get("name") or "",
                           detail=f"Pengeluaran {_nomor(doc)} sedang diproses atau sudah berubah. Muat ulang.",
                           niat={"pelaku": _pelaku(actor)})
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    nama, nama_id = (actor or {}).get("name") or "", (actor or {}).get("id") or ""
    kunci_rek, rek_id = "", ""
    try:
        kas_ada = await _kas(lk)
        if kas_ada:   # G5-C R2 (N1) — kas sudah terbit oleh Setujui sebelumnya yang mati sebelum SELESAI
            await _tuntaskan_dari_kas(lk, kas_ada, token, actor, "setujui")
            return await rincian(doc_id)
        try:
            rek = await periksa_rekening(lk["entity_id"], lk.get("account_id") or "")
            rek_id = rek["account_id"]
            kunci_rek = await _kunci_rekening(rek, actor, _nomor(lk))   # G5-C R2 (N2) — cek saldo + kas terbit berkunci
            periksa = await _periksa_catat(lk, actor)
        except HTTPException as exc:
            raise _galat(exc.status_code, f"{exc.detail} Pengajuan {_nomor(doc)} tetap menunggu.") from exc
        now = now_iso()
        isi = {"account_code": periksa["akun"]["code"], "account_code_name": periksa["akun"]["name"],
               "budget_check_setuju": periksa.get("budget_check"), "saldo_peringatan": periksa.get("saldo_peringatan") or "",
               "disetujui_oleh": nama, "disetujui_oleh_id": nama_id, "disetujui_pada": now}
        await _simpan_niat_kas(doc_id, token, isi)   # G5-C R3 (R2-n3) — dipakai Setujui ulang bila mati sesudah kas
        try:
            kas = await _terbitkan_kas(lk, periksa, pembuat=(lk.get("pengaju") or {}).get("name") or "system",
                                       extra={"disetujui_oleh": nama, "disetujui_oleh_id": nama_id,
                                              "disetujui_pada": now})
        except cash_ledger.CashRejected as exc:
            await db[COLL].update_one({"id": doc_id, f"{_saga.LOCK}.token": token}, {"$set": {
                "terbit_error": str(exc.detail)[:300], "updated_at": now_iso()}})
            raise _galat(409, f"Kas pengeluaran {_nomor(lk)} belum terbit: {exc.detail} Pengajuan tetap menunggu; "
                              "ulangi lewat Setujui atau batalkan pengajuan ini.") from exc
        upd = _saga.finish_set({**isi, "status": DICATAT, "cash_id": kas.get("id") or "",
                                "cash_number": kas.get("number") or "", "terbit_error": "", "dicatat_pada": now,
                                "updated_at": now_iso()})
        upd["$unset"][NIAT_KAS] = ""
        upd["$push"] = {"jejak": _jejak("setujui", actor, f"kas {kas.get('number') or ''}".strip())}
        await db[COLL].update_one({"id": doc_id, f"{_saga.LOCK}.token": token}, upd)
    finally:
        await _lepas_semua(doc_id, token, rek_id, kunci_rek)
    return await rincian(doc_id)


def _pelaku(actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat
    return niat.pelaku(actor)


async def lanjutkan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut Catat dan Setujui: kas yang sudah terbit dituntaskan, yang belum terbit diperiksa lagi dari awal."""
    from services import atomic_claim as _saga
    from services import niat
    aksi = doc[_saga.LOCK]["action"]
    pintu = catat if aksi == "petty_expense_catat" else setujui
    return await niat.teruskan(COLL, doc, aksi, lambda d, n: pintu(d["id"], n["pelaku"]))


async def tolak(doc_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST …/{id}/reject` — alasan ≥ 5 huruf; bukan pengaju (pengaju memakai Batal)."""
    teks = (alasan or "").strip()
    if len(teks) < ALASAN_MIN:
        raise _galat(400, PESAN_ALASAN)
    doc = await _ambil(doc_id)
    if doc.get("status") != MENUNGGU:
        raise _galat(409, f"Pengeluaran {_nomor(doc)} tidak menunggu persetujuan.")
    if pengaju_sendiri(doc, actor):
        raise _galat(403, PESAN_TOLAK_SENDIRI)
    await _tolak_bila_kas_terbit(doc)
    res = await db[COLL].find_one_and_update(
        {"id": doc_id, "status": MENUNGGU, "saga_lock": {"$exists": False}},
        {"$set": {"status": DITOLAK, "alasan_tolak": teks[:500], "ditolak_oleh": (actor or {}).get("name") or "",
                  "ditolak_oleh_id": (actor or {}).get("id") or "", "ditolak_pada": now_iso(), "updated_at": now_iso()},
         "$push": {"jejak": _jejak("tolak", actor, teks[:500])}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not res:
        raise _galat(409, f"Pengeluaran {_nomor(doc)} berubah saat ditolak. Muat ulang.")
    return _bentuk(res)


# ── Batal (draf / pengajuan) ─────────────────────────────────────────────────────────────────────────────────────────
async def batal(doc_id: str, actor: Dict[str, Any], alasan: str = "") -> Dict[str, Any]:
    """Draf atau pengajuan yang menunggu dibatalkan (tanpa kas). Siapa yang boleh (pembuat atau pemegang
    `petty_expense.void`) dijaga rute."""
    doc = await _ambil(doc_id)
    if doc.get("status") not in (DRAF, MENUNGGU):
        raise _galat(409, f"Pengeluaran {_nomor(doc)} sudah {STATUS_LABEL.get(doc.get('status'), '').lower()}, jadi "
                          "tidak bisa dibatalkan dari sini.")
    await _tolak_bila_kas_terbit(doc)
    teks = (alasan or "").strip()[:500]
    res = await db[COLL].find_one_and_update(
        {"id": doc_id, "status": doc.get("status"), "saga_lock": {"$exists": False}},
        {"$set": {"status": DIBATALKAN, "alasan_batal": teks, "dibatalkan_oleh": (actor or {}).get("name") or "",
                  "dibatalkan_oleh_id": (actor or {}).get("id") or "", "dibatalkan_pada": now_iso(),
                  "updated_at": now_iso()}, "$push": {"jejak": _jejak("batal", actor, teks)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not res:
        raise _galat(409, f"Pengeluaran {_nomor(doc)} berubah saat dibatalkan. Muat ulang.")
    return _bentuk(res)


# ── Anulir (dicatat) ─────────────────────────────────────────────────────────────────────────────────────────────────
async def anulir(doc_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """`POST …/{id}/anulir` — pengeluaran yang sudah dicatat: jurnal balik kas (tanggal pembalik = tanggal kas bila di
    depan hari ini) lalu kas `void` → `dianulir`. Kas tercocok mutasi bank → 409 (lepas dulu). Pembalik gagal → kas
    tidak di-void, dokumen tetap `dicatat` (ulangi)."""
    from services import gl_service as gl
    from services.posting_registry import tanggal_pembalik
    teks = (alasan or "").strip()
    if len(teks) < ALASAN_MIN:
        raise _galat(400, PESAN_ALASAN)
    doc = await _ambil(doc_id)
    if doc.get("status") == DIANULIR:
        return await rincian(doc_id)
    if doc.get("status") != DICATAT:
        if doc.get("status") in (DRAF, MENUNGGU):
            await _tolak_bila_kas_terbit(doc)   # G5-C R2 (N1) — kas terbit tanpa SELESAI: tuntaskan dulu
        raise _galat(409, f"Pengeluaran {_nomor(doc)} belum dicatat, jadi tidak ada kas yang dianulir.")
    kas = await db.cash_transactions.find_one({"id": doc.get("cash_id") or "__none__"}, {"_id": 0}) or await _kas(doc)
    nama = (actor or {}).get("name") or ""
    if kas and kas.get("status") != "void":
        if float(kas.get("reconciled_amount") or 0) > 0:
            raise _galat(409, PESAN_TERCOCOK.format(nomor=kas.get("number", "")))
        tgl = tanggal_pembalik(kas.get("txn_date"))
        try:
            await gl.preflight_posting(doc["entity_id"], tgl or now_iso())
        except gl.ClosedPeriodError as exc:
            raise _galat(409, str(exc)) from exc
        # G7-T (GJ-04) — niat anulir ditulis dulu: proses yang mati sesudah kasnya batal tetap tampil dan bisa diteruskan.
        await db[COLL].update_one({"id": doc_id, "status": DICATAT}, {"$set": {"anulir_niat": {
            "alasan": teks, "pelaku": {k: (actor or {}).get(k) for k in ("id", "name", "role")}},
            "updated_at": now_iso()}})
        from services.kas_void_klaim import batal_kas
        try:
            batal = await batal_kas(kas["id"], alasan=teks, pelaku=actor or {}, tgl=tgl,
                                    label=f"anulir {doc.get('number', '')}", dokumen=COLL)
        except Exception as exc:  # noqa: BLE001 — kas TIDAK di-void
            await db[COLL].update_one({"id": doc_id}, {"$unset": {"anulir_niat": ""}})
            pesan = getattr(exc, "error", None) or str(exc) or exc.__class__.__name__
            raise _galat(409, f"Jurnal pembalik kas {kas.get('number', '')} gagal, pengeluaran tidak dianulir: "
                              f"{pesan}") from exc
        if not batal:
            raise _galat(409, f"Kas {kas.get('number', '')} sedang atau sudah dibatalkan. Muat ulang.")
    res_doc = await db[COLL].find_one_and_update(
        {"id": doc_id, "status": DICATAT},
        {"$set": {"status": DIANULIR, "alasan_anulir": teks[:500], "dianulir_oleh": nama,
                  "dianulir_oleh_id": (actor or {}).get("id") or "", "dianulir_pada": now_iso(), "updated_at": now_iso()},
         "$unset": {"anulir_niat": ""}, "$push": {"jejak": _jejak("anulir", actor, teks[:500])}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not res_doc:
        return await rincian(doc_id)
    return await rincian(doc_id)
