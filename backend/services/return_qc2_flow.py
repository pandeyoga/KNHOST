"""RQC — penanda alur retur pemeriksaan dua tahap (`sales_returns.flow = "qc2"`) dan gerbang bersama alur itu.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §4 (pendekatan A), §8, §11 (M1, M2), §12.

* Penanda DIPOTRET saat retur dibuat (`flow_for_new`, sakelar `returns.alur_dua_tahap` per PT) lewat semua jalur buat
  (`return_service.create_return`) dan tidak pernah diubah. Retur tanpa `flow` = alur lama sampai selesai (M1): setiap
  cabang qc2 di modul lain dijaga `is_qc2(ret)`.
* `galat()` — bentuk galat alur ini: `HTTPException(status, detail={"code", "message", …})`; teks persis spec §12
  (layar membaca lewat `apiErrorText`).
* `wajib_qc2()` — endpoint khusus qc2 (`/sales-returns/{id}/qc2/...`, kiriman) menolak retur lama (409 `BUKAN_ALUR_QC2`).
* `wajib_alur_nyala()` — pemeriksaan awal HP hanya untuk PT yang sakelarnya nyala (409 `ALUR_QC2_MATI`).
* `wajib_roll()` — retur qc2 wajib menunjuk roll Surat Jalan (400 `QC2_BUTUH_ROLL`).
* `gerbang_ajukan()` — retur qc2 yang diajukan (tombol Ajukan / `submit_now`) menuntut pemeriksaan awal lengkap
  (`return_qc2_precheck.assert_precheck_complete`); retur lama tidak tersentuh.
* `tolak_jalur_lama()` — endpoint alur lama yang maknanya berbeda untuk qc2 (`/settle`, `/settle-preview`,
  `/inspect/start|complete`, `/quarantine/release`, `/return-shipment`, `/milestone`) menolak retur qc2 dengan 409
  `ALUR_QC2_JALUR_LAIN` + petunjuk langkah pengganti (spec §11 M3); retur lama tidak tersentuh.
"""
from typing import Any, Dict, Iterable, Optional

from fastapi import HTTPException

from services import return_state as st

QC2 = st.FLOW_QC2

PESAN_BUKAN_QC2 = "Retur {nomor} memakai alur lama — langkah ini hanya untuk retur pemeriksaan dua tahap."
PESAN_ALUR_MATI = "Pemeriksaan dua tahap belum dinyalakan untuk PT ini. Pakai form retur biasa."
PESAN_BUTUH_ROLL = "Retur alur baru harus menunjuk roll yang dikirim. Pilih roll dari Surat Jalan."
PESAN_JALUR_LAIN = "Retur {nomor} memakai alur pemeriksaan dua tahap: {petunjuk}"
#: petunjuk langkah pengganti untuk `tolak_jalur_lama` (spec §11 M3)
PETUNJUK_UANG = "uang diproses di Penyelesaian per roll (Finance)"
PETUNJUK_QC = "QC diisi di SPK QC retur Rancamalang"
PETUNJUK_KIRIM = "pengiriman lewat Kiriman ke Rancamalang"
PETUNJUK_NASIB = "lepas karantina lewat Terapkan nasib di panel Nasib barang sesudah QC Rancamalang"
PETUNJUK_ONGKIR = "ongkir retur dicatat di biaya Kiriman ke Rancamalang"


def galat(status: int, kode: str, pesan: str, **data: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": kode, "message": pesan, **data})


def ctx_pt(entity_id: str) -> Optional[Dict[str, Any]]:
    """Konteks pembaca pengaturan untuk PT dokumen (kosong / "all" = lapisan global)."""
    return {"entity_id": entity_id} if entity_id and entity_id != "all" else None


def is_qc2(ret: Optional[Dict[str, Any]]) -> bool:
    return str((ret or {}).get("flow") or "") == QC2


async def flow_for_new(entity_id: str) -> str:
    """Penanda alur retur BARU untuk PT ini: `"qc2"` bila `returns.alur_dua_tahap` nyala, selain itu `""`."""
    from services import config_resolver
    return QC2 if await config_resolver.value_of("returns.alur_dua_tahap", ctx_pt(entity_id)) else ""


def wajib_qc2(ret: Dict[str, Any]) -> None:
    if not is_qc2(ret):
        raise galat(409, "BUKAN_ALUR_QC2", PESAN_BUKAN_QC2.format(nomor=ret.get("number") or ret.get("id") or ""))


async def wajib_alur_nyala(entity_id: str) -> None:
    if not await flow_for_new(entity_id):
        raise galat(409, "ALUR_QC2_MATI", PESAN_ALUR_MATI)


def wajib_roll(items: Iterable[Dict[str, Any]]) -> None:
    if any(not (it.get("roll_ids") or []) for it in items or []):
        raise galat(400, "QC2_BUTUH_ROLL", PESAN_BUTUH_ROLL)


async def gerbang_ajukan(ret: Dict[str, Any]) -> None:
    if is_qc2(ret):
        from services.return_qc2_precheck import assert_precheck_complete
        await assert_precheck_complete(ret)


def pesan_jalur_lain(ret: Dict[str, Any], petunjuk: str) -> str:
    return PESAN_JALUR_LAIN.format(nomor=ret.get("number") or ret.get("id") or "", petunjuk=petunjuk)


def tolak_jalur_lama(ret: Dict[str, Any], petunjuk: str) -> None:
    """Retur qc2 → 409 `ALUR_QC2_JALUR_LAIN` (teks menunjuk langkah pengganti); retur lama → tidak berbuat apa-apa."""
    if is_qc2(ret):
        raise galat(409, "ALUR_QC2_JALUR_LAIN", pesan_jalur_lain(ret, petunjuk))
