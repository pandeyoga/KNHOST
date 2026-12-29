"""Grade governance service — Fase A · PS-09 · D-01/D-19/D-23.

SATU-SATUNYA pintu perubahan `inventory_rolls.grade` (R3/SSOT). Semua jalur
(inspeksi QC 4-point, release karantina retur, override manager/admin) WAJIB
lewat `set_roll_grade()` supaya:
  * nilai grade selalu berasal dari enum resmi (`domain_registry`),
  * setiap perubahan menulis `grade_history[]` (before → after, sumber, alasan, aktor),
  * override manual hanya untuk pemegang izin `inventory.override_grade` (G2-C1; dulu nama peran manager/admin) dan
    WAJIB beralasan (D-23),
  * jejak audit tercatat di koleksi `audit_logs`,
  * KODE Task 7 (P-13) — roll yang produknya berkode-grade pindah ke varian grade barunya (`grade_variant_service`).
PP-17 — penulis yang mengganti STATUS roll di tulisan yang sama (hasil perbaikan, lepas karantina retur, potongan retur) memakai `tulisan` untuk
kolomnya lalu `tuntaskan` untuk akibatnya; tidak ada tempat lain yang menulis mutu roll yang sudah ada (INV-MUTU-ROLL-01).
"""
import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

import domain_registry as dr
from core_utils import now_iso, safe_doc
from db import db

logger = logging.getLogger(__name__)
#: Orangnya sendiri yang memilih mengubah data: roll yang dipegang dokumen lain ditolak, sama dengan Ubah data roll dan Turunkan ke BS. Hasil
#: pemeriksaan (QC, perbaikan, potong) tetap diterima, dan sales pemakainya dikabari (`kabari_pemakai`).
KOREKSI = ("manager_override", "roll_correction", "regrade_bs")


def normalize_or_raise(raw: Any, field_label: str = "Grade") -> str:
    """Normalisasi grade ke enum resmi; lempar DomainValidationError bila tak sah."""
    norm = dr.normalize_grade(raw)
    if norm["value"] is None:
        raise dr.DomainValidationError(
            f"{field_label} '{raw}' tidak sah. Pilihan (terbaik→terburuk): "
            f"{', '.join(dr.active_grade_values())}.")
    return dr.assert_grade_active(norm["value"])


async def can_override(actor: Optional[Dict[str, Any]]) -> bool:
    """G2-C1 Fase 0 (audit 06 F4) — koreksi grade tanpa inspeksi = izin `inventory.override_grade` (bawaan Admin,
    Manajer, Finance). Dulu daftar nama peran `OVERRIDE_ROLES` + `SETARA_PERAN`: peran kustom tanpa acuan (dan peran
    kustom beracuan Manajer) selalu ditolak."""
    from dependencies import has_permission
    return await has_permission(actor or {}, "inventory", "override_grade")


def history_entry(grade_before: Optional[str], grade_after: str, source: str,
                  reason: str, actor: Optional[Dict[str, Any]] = None,
                  extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Bangun satu entri `grade_history` (dipakai juga oleh service lain)."""
    actor = actor or {}
    rank_before = dr.grade_rank(grade_before)
    rank_after = dr.grade_rank(grade_after)
    entry = {
        "grade_before": grade_before or "",
        "grade_after": grade_after,
        "rank_before": rank_before,
        "rank_after": rank_after,
        "direction": ("turun" if (rank_before is not None and rank_after is not None
                                  and rank_after > rank_before)
                      else "naik" if (rank_before is not None and rank_after is not None
                                      and rank_after < rank_before)
                      else "tetap"),
        "source": source,
        "source_label": dr.label_of("grade_change_source", source),
        "reason": (reason or "").strip(),
        "changed_by": actor.get("name", ""),
        "changed_by_id": actor.get("id", ""),
        "changed_by_role": actor.get("role", ""),
        "changed_at": now_iso(),
    }
    if extra:
        entry.update(extra)
    return entry


def tulisan(roll: Dict[str, Any], grade: Any, source: str, reason: str = "", actor: Optional[Dict[str, Any]] = None,
            extra: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """PP-17 — (kolom `$set`, baris `grade_history`) untuk tulisan yang sekaligus mengganti status rollnya. Mutu yang tidak berubah: kolomnya hanya
    `grade`, riwayatnya None. Sesudah tulisannya berhasil: `tuntaskan`."""
    lama = roll.get("grade") or ""
    if str(grade or "").strip().upper() == lama.upper() and lama:
        return {"grade": lama}, None
    baru = normalize_or_raise(grade)
    e = history_entry(lama, baru, source, reason, actor, {"roll_no": roll.get("roll_no", ""), **(extra or {})})
    return {"grade": baru, "grade_source": source, "grade_updated_at": e["changed_at"]}, e


async def tuntaskan(roll_id: str, riwayat: Optional[Dict[str, Any]], actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Akibat mutu yang tersimpan lewat `tulisan`: kode barang grade itu, nilai BS yang turun, kabar ke sales pemakainya. Aman diulang; tidak pernah
    menggagalkan pemanggilnya. → hasil `grade_variant_service.selaraskan_roll`."""
    from services import bs_regrade, grade_variant_service as gvs, hak_roll
    r = riwayat or {}
    out = await gvs.selaraskan_roll([roll_id], actor=actor, reason=r.get("reason") or "", source=r.get("source") or "")
    if out["pindah"]:      # barang di kode barunya bertambah: pesanan yang menunggu kode itu dihitung lagi (kode lamanya oleh pemanggil)
        await hak_roll.sesudah_fakta([roll_id])
    if r:
        await bs_regrade.kait_grade(roll_id, r["grade_before"], r["grade_after"], source=r["source"], actor=actor, changed_at=r["changed_at"], alasan=r["reason"])
        await kabari_pemakai(roll_id, r)
    return out


async def kabari_pemakai(roll_id: str, riwayat: Dict[str, Any]) -> None:
    """PG-336 — roll pesanan atau sisihan yang mutunya TURUN: salesnya tahu sebelum barangnya berangkat."""
    if riwayat.get("direction") != "turun":
        return
    try:
        from services.roll_ditolak_pesanan import kabari_turun_mutu
        await kabari_turun_mutu(roll_id, riwayat)
    except Exception:  # noqa: BLE001 — mutunya sudah tersimpan
        logger.exception("[grade] pemakai roll %s belum dikabari", roll_id)


class GradeChanged(LookupError):
    """`set_roll_grade(cas=…)`: roll sudah berubah (syarat tulis tidak cocok) — grade tidak disimpan."""


async def set_roll_grade(roll_id: str, new_grade: Any, *, source: str, reason: str = "",
                        actor: Optional[Dict[str, Any]] = None,
                        extra: Optional[Dict[str, Any]] = None,
                        write_audit: bool = True,
                        cas: Optional[Dict[str, Any]] = None, sejak: str = "") -> Dict[str, Any]:
    """Ubah grade sebuah roll dengan jejak lengkap (PS-09).

    `source` WAJIB salah satu enum `grade_change_source`. Untuk
    `manager_override`: aktor wajib pemegang `inventory.override_grade` DAN `reason` wajib diisi (D-23).
    Turun ke BS menurunkan nilai lewat `bs_nilai.turunkan_nilai`, yang membaca sendiri mode adaptasi PT roll (tanpa
    jurnal, A-1). ADAPTASI P4 (koreksi roll): `cas` = syarat tulis tambahan (kunci koreksi + grade yang dilihat); tidak
    cocok → `GradeChanged`, tanpa tulisan apa pun.
    `sejak` (G7-T2) = saat perbuatannya dimulai: grade yang sudah tersimpan sejak itu tidak ditulis lagi, hanya langkah
    lanjutannya (pindah varian, turun nilai BS) yang dituntaskan.
    KODE Task 7 (P-13) — produk yang kodenya membawa grade (kode baru `…-002-B`, varian lama bersumbu grade): roll
    PINDAH ke varian grade baru di tulisan yang sama (`grade_variant_service`; roll dicadangkan / varian nonaktif → 409
    sebelum tulisan apa pun; roll menunggu QC kedatangan dipindah saat keputusan QC). Hasil `varian` = ringkasan pindah
    (kode lama/baru, label perlu dicetak ulang, pesan) atau None.
    """
    if not dr.is_valid("grade_change_source", source):
        raise dr.DomainValidationError(
            f"Sumber perubahan grade '{source}' tidak sah. "
            f"Pilihan: {', '.join(dr.values_of('grade_change_source'))}.")
    grade_after = normalize_or_raise(new_grade)

    if source == "manager_override":
        if not await can_override(actor):
            raise PermissionError(
                "Anda belum punya akses untuk mengoreksi grade roll tanpa inspeksi. Minta Admin menambahkan akses "
                "“Koreksi grade roll tanpa inspeksi” di Peran & Hak Akses.")
        if not (reason or "").strip():
            raise dr.DomainValidationError(
                "Alasan wajib diisi saat override grade tanpa inspeksi (D-23).")

    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll:
        raise LookupError(f"Roll {roll_id} tidak ditemukan")

    # KODE Task 7 (P-13) — produk yang kodenya membawa grade: grade baru = PINDAH ke varian grade itu, ditulis BERSAMA
    # grade dalam satu tulisan ber-CAS (`grade_variant_service`); pindah sebelumnya yang terhenti diteruskan dulu.
    from services import grade_variant_service as gvs
    roll = await gvs.lanjutkan(roll)
    grade_before = roll.get("grade") or ""
    lama = (roll.get("grade_history") or [{}])[-1] if sejak else {}
    if (lama.get("grade_after"), lama.get("source")) == (grade_after, source) and (lama.get("changed_at") or "") >= sejak:
        from services import bs_regrade, hak_roll
        await bs_regrade.kait_grade(roll_id, lama.get("grade_before"), grade_after, source=source, actor=actor,
                                    changed_at=lama["changed_at"], alasan=lama.get("reason") or "")
        await hak_roll.sesudah_fakta([roll] if roll.get("status") == "available" else [])
        return {"roll": safe_doc(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})), "grade_before": lama.get("grade_before"),
                "grade_after": grade_after, "history_entry": lama, "varian": None}
    koreksi = source in KOREKSI and grade_after != grade_before
    if koreksi:
        from services import pemegang_roll
        if sebab := await pemegang_roll.alasan([roll], abaikan=("tahanan", "qc_datang", "sisihan")):
            raise HTTPException(status_code=409, detail={"code": "GRADE_ROLL_DIPEGANG", "message": sebab})
    pindah = await gvs.siapkan(roll, grade_after, actor=actor, reason=reason, source=source)
    entry = history_entry(grade_before, grade_after, source, reason, actor, {**(extra or {}), **gvs.riwayat(pindah)})
    sets = {"grade": grade_after, "grade_source": source, "grade_updated_at": entry["changed_at"], "updated_at": now_iso()}
    flt: Dict[str, Any] = {"id": roll_id, **(cas or {})}
    if pindah:
        flt["$and"] = [gvs.syarat(pindah)]
        sets.update(gvs.tulisan(pindah))
    if koreksi:      # dipesan, diajukan hapus, atau dikirim ke bengkel di sela membaca dan menulis: tidak ikut berubah
        from services.roll_state import TIDAK_DIPESAN
        flt["$and"] = [*(flt.get("$and") or []), {"status": roll.get("status")}, TIDAK_DIPESAN]
    updated = await db.inventory_rolls.find_one_and_update(
        flt, {"$set": sets, "$push": {"grade_history": entry}}, projection={"_id": 0}, return_document=True)
    if updated is None and cas:
        raise GradeChanged(f"Roll {roll_id} berubah sebelum grade disimpan")
    if updated is None and (pindah or koreksi):
        raise gvs.galat_berubah(roll)

    if write_audit:
        from dependencies import audit
        await audit((actor or {}).get("name", "system"), "roll_grade_changed",
                    "inventory_roll", roll_id,
                    {"grade_before": grade_before, "grade_after": grade_after,
                     "source": source, "reason": entry["reason"],
                     "roll_no": roll.get("roll_no", ""), "product_id": roll.get("product_id", ""),
                     **({"product_id_after": pindah["op"]["ke"], "sku_after": pindah["op"]["kode_baru"]}
                        if pindah else {})})

    varian = None
    lanjut_galat: Optional[Exception] = None
    if pindah:
        try:   # langkah lanjutan idempoten (mutasi, saldo, lot, tag, label, audit) — terhenti → diteruskan saat diulang
            varian = (await gvs.selesaikan(roll_id)   # None = sedang diselesaikan proses lain (sewa)
                      or gvs.ringkas(pindah["op"], bool(roll.get("rfid_tag_id"))))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — dilaporkan SESUDAH kait BS (grade & varian sudah tersimpan)
            lanjut_galat = exc
        updated = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or updated

    # BSK (spec §7.2, R15) — roll menjadi BS lewat pintu ini → nilai bukunya diturunkan (mode kait; sesudah grade
    # tersimpan, tidak pernah menggagalkannya). Aturan sumber & roll yang dilewati: `services/bs_regrade.kait_grade`.
    # Tetap dijalankan bila langkah lanjutan pindah varian terhenti: pengulangan melihat grade sudah BS dan tidak
    # menurunkan nilai lagi.
    from services import bs_regrade
    await bs_regrade.kait_grade(roll_id, grade_before, grade_after, source=source, actor=actor,
                                changed_at=entry["changed_at"], alasan=entry["reason"])
    await kabari_pemakai(roll_id, entry)
    if (updated or {}).get("status") == "available" and (grade_before != grade_after or pindah):
        from services import hak_roll   # G5-B — mutunya menentukan pesanan mana yang boleh memakainya
        await hak_roll.sesudah_fakta([roll, updated])
    if lanjut_galat is not None:
        raise gvs.galat_lanjutan(lanjut_galat) from lanjut_galat

    return {"roll": safe_doc(updated), "grade_before": grade_before,
            "grade_after": grade_after, "history_entry": entry, "varian": varian}


async def grade_history(roll_id: str) -> List[Dict[str, Any]]:
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "grade_history": 1,
                                                              "grade": 1, "roll_no": 1})
    return list((roll or {}).get("grade_history", []) or [])


def resolve_expected_grade(payload_grade: Any, product: Optional[Dict[str, Any]] = None,
                           *, allow_derive: bool = False) -> Dict[str, Any]:
    """Resolusi `expected_grade` dokumen pembelian (D-19).

    * Jalur manusia (`allow_derive=False`): grade WAJIB dipilih — tidak ada default.
    * Jalur turunan sistem (PR→PO, call-off, award RFQ) boleh menurunkan dari master
      produk dengan penanda `source="derived_product"` supaya tetap dapat diaudit.
    """
    raw = str(payload_grade or "").strip()
    if raw:
        return {"grade": normalize_or_raise(raw, "Grade yang diharapkan"), "source": "input"}
    if allow_derive:
        derived = dr.normalize_grade((product or {}).get("grade"))["value"]
        if derived:
            return {"grade": derived, "source": "derived_product"}
        return {"grade": "", "source": "unset"}
    raise dr.DomainValidationError(
        "Grade yang diharapkan wajib dipilih untuk setiap item (tidak ada nilai default) — "
        f"pilihan: {', '.join(dr.values_of('grade'))}.")


async def stamp_expected_grade(items: List[Dict[str, Any]], *, allow_derive: bool = True,
                               context: str = "dokumen") -> List[Dict[str, Any]]:
    """Isi/validasi `expected_grade` pada baris item dokumen pembelian (D-19).

    * `allow_derive=False` (jalur manusia): setiap baris WAJIB sudah memilih grade.
    * `allow_derive=True` (jalur turunan sistem: PR→PO, call-off, award RFQ):
      grade diturunkan dari master produk dan ditandai `expected_grade_source`.
    """
    pids = [str(it.get("product_id") or "") for it in items if it.get("product_id")]
    prods: Dict[str, Any] = {}
    if pids:
        prods = {p["id"]: p for p in await db.products.find(
            {"id": {"$in": pids}}, {"_id": 0, "id": 1, "grade": 1}).to_list(1000)}
    for idx, it in enumerate(items, start=1):
        try:
            res = resolve_expected_grade(it.get("expected_grade"),
                                        prods.get(str(it.get("product_id") or "")),
                                        allow_derive=allow_derive)
        except dr.DomainValidationError as exc:
            raise dr.DomainValidationError(f"Item #{idx} {context}: {exc.message}")
        it["expected_grade"] = res["grade"]
        it["expected_grade_source"] = res["source"]
    return items
