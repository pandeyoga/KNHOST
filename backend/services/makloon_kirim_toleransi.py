"""GRG-T1 — toleransi kirim bahan ke mitra makloon
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §6; keputusan pemilik 16 Des 2026: bawaan 3 %,
di luar toleransi → persetujuan pemegang izin).

* `toleransi_pct(entity_id)` — angka toleransi PT, dibaca SAAT AKSI dari pengaturan `makloon.toleransi_kirim_pct`;
  penyimpanan pengaturan gagal dibaca → bawaan registri (bukan "tanpa batas").
* `batas`, `dalam_batas`, `selisih` — hitungan murni (2 desimal, ε 0,005).
* `periksa(...)` — penjaga `makloon_order_service.issue_step` untuk kiriman dari gudang sendiri. Di dalam batas →
  `None`. Di luar batas → dict `persetujuan` (sumber `daftar_kirim` bila persetujuan daftar kirim cocok roll & qty-nya,
  atau `langsung` bila pelaku memegang `makloon_order.approve_issue_deviation` dan menulis alasan sah) — selain itu
  409 `DI_LUAR_TOLERANSI`. Modul ini tidak menulis apa pun; pemanggil menilai SEBELUM klaim saga.
"""
import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

import config_registry
from core_utils import now_iso, qty_num_id
from input_rules import reason_problem

logger = logging.getLogger(__name__)

KUNCI = "makloon.toleransi_kirim_pct"
EPS = 0.005
#: Selisih qty yang masih dianggap "jumlah yang sama" dengan persetujuan daftar kirim (spec §6.2).
EPS_PERSETUJUAN = 0.01
LABEL_IZIN = "Setujui kirim bahan di luar toleransi"


async def toleransi_pct(entity_id: str) -> float:
    """Toleransi kirim PT (persen). Galat baca → bawaan registri, supaya penjaga tidak pernah diam-diam terbuka."""
    try:
        from services.config_resolver import value_of
        return float(await value_of(KUNCI, {"entity_id": entity_id or ""}))
    except Exception as exc:  # noqa: BLE001 — penyimpanan pengaturan rusak/tak terbaca
        logger.warning("[toleransi_kirim] %s tidak terbaca untuk %s: %s — memakai bawaan", KUNCI, entity_id, exc)
        return float(config_registry.require(KUNCI)["default"])


def batas(target: float, pct: float) -> Tuple[float, float]:
    """(bawah, atas) = target × (1 ∓ pct/100), 2 desimal."""
    t, p = float(target), float(pct)
    return round(t * (1 - p / 100), 2), round(t * (1 + p / 100), 2)


def dalam_batas(qty: float, bawah: float, atas: float) -> bool:
    return float(bawah) - EPS <= float(qty) <= float(atas) + EPS


def selisih(qty: float, target: float) -> Tuple[float, float]:
    """(qty − target, persen terhadap target), 2 desimal; target 0 → persen 0."""
    q, t = float(qty), float(target)
    return round(q - t, 2), (round((q - t) / t * 100, 2) if t else 0.0)


def _cocok_daftar(persetujuan_daftar: Optional[Dict[str, Any]], roll_ids: List[str], qty: float) -> bool:
    """Persetujuan daftar kirim berlaku hanya untuk roll yang sama persis dan jumlah yang sama (≤ 0,01)."""
    if not persetujuan_daftar:
        return False
    try:
        qty_setuju = float(persetujuan_daftar.get("qty"))
    except (TypeError, ValueError):
        return False
    return (sorted(str(x) for x in (persetujuan_daftar.get("roll_ids") or [])) == sorted(str(x) for x in roll_ids)
            and abs(float(qty) - qty_setuju) <= EPS_PERSETUJUAN)


#: GRG-T3 — dipakai tampilan daftar kirim (`perlu_persetujuan`): aturan cocok yang SAMA dengan penjaga.
cocok_daftar = _cocok_daftar


def _tanda(pct: float) -> str:
    return ("+" if pct > 0 else "-" if pct < 0 else "") + qty_num_id(abs(pct))


async def periksa(order: Dict[str, Any], step: Dict[str, Any], qty: float, *, roll_ids: List[str], actor_name: str,
                  can_approve: bool, alasan: str = "",
                  persetujuan_daftar: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Nilai kiriman `qty` (satuan dasar) terhadap `step.input_qty` (rencana SPK). Lihat docstring modul."""
    target = float(step.get("input_qty") or 0)
    if target <= 0:
        return None
    pct = await toleransi_pct(order.get("entity_id") or "")
    bawah, atas = batas(target, pct)
    qty = float(qty)
    if dalam_batas(qty, bawah, atas):
        return None
    _, sel_pct = selisih(qty, target)
    potret = {"toleransi_pct": pct, "bawah": bawah, "atas": atas, "qty": round(qty, 3), "rencana": round(target, 3),
              "selisih_pct": sel_pct}
    if _cocok_daftar(persetujuan_daftar, roll_ids, qty):
        # GRG-T3 (spec §6.1 "Persetujuan menyimpan potret angkanya", §7.3) — toleransi & batas SAAT DISETUJUI dari
        # potret persetujuan daftar; potret lama tanpa angka itu → angka saat kirim.
        saat_setuju = {k: persetujuan_daftar[k] for k in ("toleransi_pct", "bawah", "atas")
                       if persetujuan_daftar.get(k) is not None}
        return {"sumber": "daftar_kirim", "oleh": persetujuan_daftar.get("by") or "",
                "alasan": persetujuan_daftar.get("alasan") or "", "pada": persetujuan_daftar.get("at") or "", **potret,
                **saat_setuju}
    teks = str(alasan or "").strip()
    if can_approve and reason_problem(teks) is None:
        return {"sumber": "langsung", "oleh": actor_name, "alasan": teks, "pada": now_iso(), **potret}
    satuan = step.get("input_unit") or ""
    pesan = (f"Kiriman {qty_num_id(qty, 3)} {satuan} selisih {_tanda(sel_pct)}% dari SPK {qty_num_id(target, 3)} "
             f"{satuan} — di luar toleransi {qty_num_id(pct)}% ({qty_num_id(bawah)}–{qty_num_id(atas)} {satuan}). "
             f"Minta persetujuan pemegang izin \"{LABEL_IZIN}\".")
    if can_approve:
        pesan += " Anda memegang izin itu: isi alasan selisih (min. 5 huruf) lalu kirim lagi."
    raise HTTPException(status_code=409, detail={
        "code": "DI_LUAR_TOLERANSI", "message": pesan, "qty": round(qty, 3), "rencana": round(target, 3),
        "bawah": bawah, "atas": atas, "toleransi_pct": pct, "satuan": satuan, "bisa_setujui": bool(can_approve)})
