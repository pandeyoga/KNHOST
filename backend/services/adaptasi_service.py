"""ADAPTASI P0 (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.2, §7) — kontrak MODE
ADAPTASI persediaan per PT.

Mode adaptasi = PT memakai modul persediaan tanpa transaksi beli/jual di sistem: Barang Masuk/Keluar Manual (BMM/BKM)
dan koreksi roll saat mode aktif tidak berjurnal dan mutasinya bertanda `adaptasi: True` (keputusan pemilik A-1).
  * `mode_aktif(entity_id)` — nilai pengaturan `inventory.mode_adaptasi` PT itu. Pengaturan gagal dibaca → `False`
    (pintu tulis BMM/BKM tetap tertutup, tidak pernah diam-diam terbuka).
  * `wajib_aktif(entity_id)` — penjaga endpoint tulis BMM/BKM: mode mati → 403 `MODE_ADAPTASI_MATI`.
  * `tujuan_keluar(entity_id)` — daftar tujuan Barang Keluar Manual `{kode, label, status_akhir, keterangan_wajib}`
    dari pengaturan `inventory.tujuan_keluar_manual` (gagal dibaca → 503, bukan bawaan registri).
"""
import logging
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from db import db

logger = logging.getLogger(__name__)

KUNCI_MODE = "inventory.mode_adaptasi"
KUNCI_TUJUAN = "inventory.tujuan_keluar_manual"
GALAT_MATI = {"code": "MODE_ADAPTASI_MATI", "message": "Mode adaptasi tidak aktif untuk PT ini"}
#: B-5 — pengganti peringatan selisih persediaan (pemantau harian & butir tutup buku `stok_cocok`) untuk PT bermode adaptasi.
INFO_BELUM_DIBUKUKAN = ("Mode adaptasi — persediaan belum dibukukan: stok dicatat tanpa jurnal, nilainya masuk sekali lewat "
                        "true-up saldo awal saat keuangan mulai dipakai.")
#: G1-I putaran 3 — mode sudah dimatikan (atau akan), tetapi saldo awal persediaannya belum dicatat: disebut penjelas
#: selisih, pemantau harian, butir tutup buku, dan kartu pengaturan modenya.
SALDO_AWAL_BELUM = ("Stok PT ini pernah dicatat dalam mode adaptasi (tanpa jurnal) dan saldo awal persediaannya belum "
                    "dicatat. Catat lewat Tutup Buku, bagian Persediaan vs buku besar.")
GALAT_MODE_TAK_TERBACA = {"code": "MODE_ADAPTASI_TAK_TERBACA",
                          "message": "Pengaturan mode adaptasi PT ini tidak bisa dibaca — coba lagi sebentar lagi."}
GALAT_TUJUAN = {"code": "TUJUAN_KELUAR_TAK_TERBACA",
                "message": "Daftar tujuan Barang Keluar Manual tidak bisa dibaca dari pengaturan — coba lagi."}


async def mode_aktif(entity_id: str) -> bool:
    """Mode adaptasi PT `entity_id` menyala? PT kosong / pengaturan tak terbaca → `False`."""
    if not entity_id:
        return False
    try:
        from services.config_resolver import value_of
        return bool(await value_of(KUNCI_MODE, {"entity_id": entity_id}))
    except Exception as exc:  # noqa: BLE001 — penyimpanan pengaturan rusak/tak terbaca: pintu tetap tertutup
        logger.warning("[adaptasi] %s tidak terbaca untuk %s: %s — dianggap mati", KUNCI_MODE, entity_id, exc)
        return False


async def mode_aktif_ketat(entity_id: str) -> bool:
    """Seperti `mode_aktif`, tetapi pengaturan yang TIDAK terbaca → 503 `MODE_ADAPTASI_TAK_TERBACA` (bukan `False`).
    Dipakai jalur yang menjurnal bila mode mati (koreksi roll): gagal baca tidak boleh diam-diam memposting jurnal di PT
    bermode adaptasi. PT kosong → `False`."""
    if not entity_id:
        return False
    try:
        from services.config_resolver import value_of
        return bool(await value_of(KUNCI_MODE, {"entity_id": entity_id}))
    except Exception as exc:  # noqa: BLE001 — penyimpanan pengaturan rusak/tak terbaca
        logger.warning("[adaptasi] %s tidak terbaca untuk %s: %s — koreksi ditolak", KUNCI_MODE, entity_id, exc)
        raise HTTPException(status_code=503, detail=dict(GALAT_MODE_TAK_TERBACA)) from exc


async def penyesuaian_tanpa_jurnal(entity_id: str) -> bool:
    """G1-I — SATU keputusan untuk semua penyesuaian nilai persediaan (jurnal yang kedua sisinya hanya persediaan dan
    beban/pendapatan penyesuaian): opname, pendaftaran awal, koreksi roll, turun nilai & penghapusan BS, susut potong,
    potong MDQ, scrap / turun mutu / nasib barang retur, bahan sample. PT mode adaptasi → `True`: stok dan mutasinya
    tetap tercatat (mutasi bertanda `adaptasi`), buku besar tidak disentuh, supaya saldo awal masih bisa dicatat (K-06).
    Pemanggil membacanya SEKALI saat dokumen diputus, sebelum mengubah stok (tak terbaca → 503), dan menyimpannya di
    dokumen / rencana / mutasinya. Langkah yang diulang memakai keputusan tersimpan itu, dan pemosting `gl_service`
    tidak membaca mode: mode yang berubah di antaranya tidak mengubah keputusan.
    Biaya perbaikan, celup ulang, makloon, dan landed cost BUKAN penyesuaian: tetap berjurnal (keputusan pemilik), dan
    tidak menutup pencatatan saldo awal pertama (`saldo_awal_pertama`)."""
    return await mode_aktif_ketat(entity_id)


async def saldo_awal_dicatat(entity_id: str, sejak: str = "") -> bool:
    """Jurnal saldo awal persediaan (`inventory_opening`) PT ini yang masih berlaku sudah ada (`sejak` = hanya yang
    dicatat pada / sesudah waktu itu)? Yang dibatalkan (void / sudah dibalik) tidak dihitung."""
    q: Dict[str, Any] = {"entity_id": entity_id or "", "source_type": "inventory_opening",
                         "status": {"$ne": "void"}, "reversed": {"$ne": True}}
    if sejak:
        q["created_at"] = {"$gte": sejak}
    return bool(await db.journal_entries.find_one(q, {"_id": 0, "id": 1}))


async def saldo_awal_pertama(entity_id: str) -> bool:
    """PT ini masih berhak mencatat saldo awal persediaan PERTAMA walau sudah ada jurnal persediaan lain: punya mutasi
    bertanda `adaptasi` (stoknya dicatat tanpa jurnal) dan belum pernah bersaldo awal. Sesudah dicatat → `False`, aturan
    true-up biasa berlaku (`gl_service.assert_trueup_allowed`)."""
    if not entity_id or await saldo_awal_dicatat(entity_id):
        return False
    return bool(await db.inventory_movements.find_one({"owner_entity_id": entity_id, "adaptasi": True},
                                                      {"_id": 0, "id": 1}))


async def _catatan_sesudah_saldo_awal(entity_id: str) -> Dict[str, Any]:
    alasan = await alasan_tahan_nyala([entity_id])
    if alasan:
        return {"peringatan_ubah": {"nilai": True, "teks": alasan}}
    from services.gl_service import _pt_text
    e = await db.business_entities.find_one({"id": entity_id}, {"_id": 0, "name": 1, "legal_name": 1}) or {}
    nama = _pt_text(e.get("legal_name") or e.get("name") or entity_id)
    return {"catatan": (f"Saldo awal persediaan {nama} sudah dicatat, tetapi mode ini masih menyala: penyesuaian stok "
                        "berikutnya tidak masuk buku. Matikan bila keuangannya sudah berjalan."),
            "peringatan_ubah": {"nilai": False, "teks": (
                f"Sesudah dimatikan, mode ini tidak bisa dinyalakan lagi untuk {nama} karena saldo awal persediaannya "
                "sudah dicatat. Selesaikan dulu barang masuk dan keluar manual yang masih diposting.")}}


async def catatan_saldo_awal(entity_id: str) -> Dict[str, Any]:
    """Kartu pengaturan mode adaptasi satu PT: selama saldo awal persediaan belum dicatat → keterangan, tombol ke layar
    pencatatannya, dan peringatan di konfirmasi saat mode dimatikan (tidak menahan). Sesudah dicatat → akibat
    mematikan / alasan tidak bisa dinyalakan lagi (`alasan_tahan_nyala`). Tidak ada yang perlu disebut → `{}`."""
    if await saldo_awal_dicatat(entity_id):
        return await _catatan_sesudah_saldo_awal(entity_id)
    if not await saldo_awal_pertama(entity_id):
        return {}
    from services.gl_service import inventory_reconciliation
    baris = next(iter((await inventory_reconciliation([entity_id]))["rows"]), None)
    if not baris or baris["reconciled"]:
        return {}
    # Nominalnya tidak ditulis di sini (kartu pengaturan dibaca juga oleh yang tidak melihat keuangan); layar Tutup Buku
    # menampilkan nilai stok, saldo buku, dan yang akan dicatat sebelum disimpan.
    teks = f"Saldo awal persediaan {baris['entity_name']} belum dicatat."
    return {"catatan": f"{teks} Nilai stoknya belum masuk buku.",
            "catatan_aksi": {"label": "Catat saldo awal persediaan", "view": "closing",
                             "preset": {"seksi": "persediaan"}},
            "peringatan_ubah": {"nilai": False, "teks": (
                f"{teks} Bila mode dimatikan sekarang, catat saldo awalnya segera sesudahnya; sebelum itu nilai "
                "persediaan di neraca tidak sama dengan stok.")}}


async def alasan_tahan_nyala(entity_ids: Optional[List[str]] = None) -> str:
    """G1-I putaran 4 — kalimat penolakan bila mode adaptasi hendak dinyalakan di PT yang saldo awal persediaannya sudah
    dicatat, atau "". Semua PT yang menahan disebut; `None` = semua PT aktif. Mode yang memang masih menyala tidak
    ditahan (tidak ada yang berubah). Sesudah saldo awal, penyesuaian tanpa jurnal membuat stok dan buku besar berbeda
    dan selisihnya menetap, karena saldo awal hanya dicatat sekali. Pintunya `config_resolver.set_value`, jadi berlaku
    untuk semua penulis pengaturan."""
    q: Dict[str, Any] = {"status": {"$in": [None, "active"]}} if entity_ids is None else {"id": {"$in": entity_ids}}
    bidang = {"_id": 0, "id": 1, "name": 1, "legal_name": 1}
    pts = await db.business_entities.find(q, bidang).sort("id", 1).to_list(None)
    from services.gl_service import _pt_text
    nama = [_pt_text(e.get("legal_name") or e.get("name") or e["id"]) for e in pts
            if await saldo_awal_dicatat(e["id"]) and not await mode_aktif(e["id"])]
    if not nama:
        return ""
    daftar = nama[0] if len(nama) == 1 else f"{', '.join(nama[:-1])} dan {nama[-1]}"
    return (f"Mode adaptasi tidak bisa dinyalakan lagi untuk {daftar}: saldo awal persediaannya sudah dicatat, jadi "
            "penyesuaian stok tanpa jurnal membuat nilai stok berbeda dari buku besar. Betulkan stoknya lewat Stock "
            "Opname biasa; selisihnya langsung masuk buku.")


async def periksa_nyala(entity_ids: Optional[List[str]], terjadwal: bool = False) -> None:
    """Sebelum nilai "menyala" disimpan (`config_resolver.set_value`, simpan beberapa PT sekaligus): ditahan →
    `ValueError` siap tampil. Menyalakan tidak bisa dijadwalkan: saldo awal bisa dicatat sebelum tanggalnya tiba."""
    alasan = await alasan_tahan_nyala(entity_ids)
    if alasan:
        raise ValueError(alasan)
    if terjadwal:
        raise ValueError("Mode adaptasi dinyalakan langsung saat dibutuhkan, tidak bisa dijadwalkan. Kosongkan tanggal "
                         "mulai berlakunya.")


async def pembatalan_tanpa_jurnal(entity_id: str, *, asli_tanpa_jurnal: bool, waktu_asli: str) -> bool:
    """G1-I putaran 3 — SATU keputusan untuk pembatalan dokumen penyesuaian persediaan (jenis di
    `penyesuaian_tanpa_jurnal`): melihat BUKU, bukan tanda dokumen atau mode saat ini.
      * dokumen asli berjurnal → `False`: jurnalnya selalu dibalik, juga saat mode adaptasi menyala;
      * asli tanpa jurnal, saldo awal persediaan PT itu dicatat SESUDAH `waktu_asli` → `False`: nilai barangnya sudah
        di luar saldo awal, jadi pembatalannya berjurnal dengan akun yang sama seperti dokumen biasa;
      * selain itu → `True`: buku belum pernah melihat kejadiannya.
    Pemakai sekarang: batal scrap retur (`return_service.reverse_writeoff`), satu-satunya jenis yang bisa dibatalkan
    sesudah diterapkan. Pembatalan baru untuk jenis lain wajib memakai fungsi ini."""
    return asli_tanpa_jurnal and not await saldo_awal_dicatat(entity_id, waktu_asli)


async def wajib_aktif(entity_id: str) -> None:
    """Tolak (403 `MODE_ADAPTASI_MATI`) bila mode adaptasi PT ini mati."""
    if not await mode_aktif(entity_id):
        raise HTTPException(status_code=403, detail=dict(GALAT_MATI))


async def tujuan_keluar(entity_id: str) -> List[Dict[str, Any]]:
    """Daftar tujuan Barang Keluar Manual untuk PT ini (urutan pengaturan). Pengaturan tak terbaca / rusak → 503
    `TUJUAN_KELUAR_TAK_TERBACA` (gagal tertutup: tujuan yang sudah dihapus pemilik tidak pernah ditawarkan lagi lewat
    bawaan registri)."""
    try:
        from services.config_resolver import value_of
        rows = await value_of(KUNCI_TUJUAN, {"entity_id": entity_id or ""})
    except Exception as exc:  # noqa: BLE001 — penyimpanan pengaturan rusak/tak terbaca
        logger.warning("[adaptasi] %s tidak terbaca untuk %s: %s", KUNCI_TUJUAN, entity_id, exc)
        raise HTTPException(status_code=503, detail=dict(GALAT_TUJUAN)) from exc
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        logger.warning("[adaptasi] %s untuk %s bukan daftar baris: %r", KUNCI_TUJUAN, entity_id, rows)
        raise HTTPException(status_code=503, detail=dict(GALAT_TUJUAN))
    return [dict(r) for r in rows]
