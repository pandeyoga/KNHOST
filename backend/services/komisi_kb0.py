"""G2-B (paket komisi KB-0) — aturan bersama mesin komisi, KPI sales, dan Capaian yang memperbaiki cacat berjalan.

Rencana: `docs/superpowers/plans/2026-11-29-g2-b-komisi-kb0.md`. Sumber: `docs/audit/permintaan-pemilik-2026-11-29/
11_peta_dampak_komisi.md` (D-05, D-09, D-15, D-16, D-26, D-27), keputusan pemilik M2, M26 (b), M28/O0-3, M29, M33.

**Versi aturan per (PT, sales, bulan).** Aturan KB-0 hanya berlaku untuk bulan komisi yang BELUM final. Bulan yang
sudah final dihitung dengan aturan lama (`VERSI_LAMA`, persis mesin sebelum paket ini) kecuali catatan finalisasinya
(`commission_carry_balances.versi_aturan`) menyebut versi lain — angka yang difinalkan sesudah rilis dihitung dengan
aturan KB-0, dan catatannya menyimpan versi itu. Pembaca: `commission_rules.penilai_versi`. Jadi bulan yang sudah
dibayar/diakru tidak pernah berubah karena paket ini (`02_STANDAR.md` §5 D3).

**Uang dibayar klien (D-26, M28/O0-3).** Satu daftar jenis sumber dana (`ar_allocation_service.PAYMENT_KINDS`) di
pengaturan `insentif.jenis_uang_dibayar` (bawaan: tunai/transfer `kas`, titipan yang dipakai `deposit`, titipan bank
`titipan_bank`). Nota kredit, hapus sisa, saldo kredit, dan kasus tidak dihitung. Dibaca mesin komisi, KPI sales, dan
Capaian.

**Bulan bayar (D-27, M26 b).** Satu pembaca `bulan_bayar`: bulan tanggal kwitansi (`date`, cadangan `created_at`).
Baris bayar yang dicatat (`recorded_at`) SESUDAH bulan tanggalnya final dihitung di bulan pencatatannya. Bulan yang
beraturan lama tetap memakai pembaca lama (`created_at` lalu `date`).
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, FrozenSet, Iterable, List, Optional, Tuple

VERSI_LAMA = 0
VERSI_KB0 = 1
#: Versi aturan yang dipakai kode ini untuk bulan yang belum final (ditulis ke catatan finalisasi).
VERSI_KINI = VERSI_KB0

KUNCI_JENIS_UANG = "insentif.jenis_uang_dibayar"


def _bulan(v: Any) -> str:
    from services.analytics_time import to_wib_date
    return (to_wib_date(v) or "")[:7] if v else ""


def bulan_lama(p: Dict[str, Any]) -> str:
    """Bulan bayar pembaca LAMA mesin & KPI (`created_at` lalu `date`, jam WIB)."""
    return _bulan(p.get("created_at") or p.get("date"))


def bulan_tanggal(p: Dict[str, Any]) -> str:
    """Bulan tanggal kwitansi (`date` lalu `created_at`, jam WIB) — sama dengan fakta pencairan Capaian."""
    return _bulan(p.get("date") or p.get("created_at"))


async def jenis_uang_dibayar(entity_id: Optional[str]) -> FrozenSet[str]:
    """Jenis sumber dana yang dihitung "dibayar klien" untuk PT itu (pengaturan global → PT)."""
    from config_registry import require
    from services.config_resolver import value_of
    eid = entity_id if entity_id and entity_id != "all" else ""
    try:
        v = await value_of(KUNCI_JENIS_UANG, {"entity_id": eid})
    except Exception:  # noqa: BLE001 — cadangan = bawaan registri (02 §2.2), bukan konstanta lain
        v = require(KUNCI_JENIS_UANG)["default"]
    return frozenset(str(x) for x in (v or ()))


def dihitung_bayar(p: Dict[str, Any], versi: int, jenis: Iterable[str]) -> bool:
    """Baris `payments[]` ikut "dibayar" untuk komisi/KPI: versi lama = semua baris; KB-0 = jenis di daftar."""
    if versi == VERSI_LAMA:
        return True
    from services.ar_allocation_service import payment_kind
    return payment_kind(p) in jenis


class PembacaBayar:
    """Satu pembaca baris bayar untuk satu proses hitung (sales, PT): bulan bayar, versi aturan bulan itu, dan apakah
    baris itu dihitung. Penilai versi & final dimuat sekali (cache per proses)."""

    def __init__(self, sales_id: str, entity_id: Optional[str]):
        from services.commission_rules import penilai_final, penilai_versi
        self.versi_of: Callable[[str, str], Awaitable[int]] = penilai_versi(sales_id, entity_id)
        self.final_sebelum: Callable[[str, str, str], Awaitable[bool]] = penilai_final(sales_id, entity_id)
        self._jenis: Dict[str, FrozenSet[str]] = {}

    async def jenis(self, ent: str) -> FrozenSet[str]:
        if ent not in self._jenis:
            self._jenis[ent] = await jenis_uang_dibayar(ent)
        return self._jenis[ent]

    async def bulan(self, p: Dict[str, Any], ent: str) -> str:
        """Bulan komisi baris bayar (lihat docstring modul)."""
        tgl = bulan_tanggal(p)
        rec = p.get("recorded_at")
        if rec and tgl and await self.final_sebelum(ent, tgl, str(rec)):
            return _bulan(rec)   # M26 (b) — bertanggal bulan yang sudah final saat dicatat → bulan pencatatan
        lama = bulan_lama(p)
        if lama and await self.versi_of(ent, lama) == VERSI_LAMA:
            return lama
        if tgl and tgl != lama and await self.versi_of(ent, tgl) == VERSI_LAMA:
            return lama
        return tgl or lama

    async def baca(self, p: Dict[str, Any], ent: str) -> Tuple[str, int, bool]:
        """`(bulan, versi, dihitung)` satu baris bayar."""
        b = await self.bulan(p, ent)
        v = await self.versi_of(ent, b) if b else VERSI_KINI
        return b, v, dihitung_bayar(p, v, await self.jenis(ent))


def bulan_dalam(bulan: str, period: Optional[str]) -> bool:
    """`YYYY-MM` termasuk periode mesin (bulan / triwulan / tahun; kosong = semua)."""
    if not period:
        return True
    if not bulan:
        return False
    from services.sales_force_service import _in_period
    return _in_period(f"{bulan}-01", period)


async def bayar_dalam_periode(pembaca: PembacaBayar, payments: List[Dict[str, Any]], ent: str,
                              period: Optional[str]) -> float:
    """Σ baris bayar yang dihitung dan berbulan di `period` (bulan bayar & versi per baris)."""
    total = 0.0
    for p in payments or []:
        b, _v, ikut = await pembaca.baca(p, ent)
        if ikut and bulan_dalam(b, period):
            total += float(p.get("amount", 0) or 0)
    return total
