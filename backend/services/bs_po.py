"""BSK-T5 (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.2, §7.3, §14) — BS dari PO.

Keputusan pemilik 9: roll BS dari pemasok **bawaan diklaim ke pemasok**; diterima sebagai BS hanya dengan persetujuan.

Penerimaan barang (GRN, `goods_receipt_close_service`):
  `selisih`          baris tugas PO yang punya roll terhitung (`receiving`) ber-grade BS → selisih pemblokir `bs_po`.
                     Rincian memuat nomor roll, jadi persetujuan lama hanya terbawa bila roll BS-nya sama (KN-E11).
  `periksa_terima`   aksi `accept_bs`: izin `bs.approve` (403 `denied` baku) + alasan (400 `ALASAN_WAJIB`, teks
                     `input_rules`). Aksi `claim_supplier` memakai jalur klaim yang ada (catatan baris + pemberitahuan).
  `sesudah_posting`  dipanggil sesudah stok baris itu terposting (`_post_task` sukses; jurnal penerimaan sudah ada):
                     klaim  → roll BS baris itu `available → quarantine` (bila belum karantina) + `bs_po.keputusan =
                              "klaim"`; tanpa jurnal (nilai kembali lewat nota debit Retur ke Supplier).
                     terima → `bs_po.keputusan = "terima"` lalu turun mutu sumber `po` (mode kait: periode tertutup =
                              dokumen `gl_status: failed` di Posting Gagal, penutupan GRN tidak gagal). Roll yang masih
                              menunggu keputusan QC kedatangan (`qc_task_id`) belum diturunkan: grade finalnya diputus
                              QC (`bs_regrade.kait_qc`, sumber `qc`) — bila QC menolak + retur, retur beli mengkredit
                              persediaan sebesar harga PO, jadi menurunkan lebih dulu = kredit dua kali.
                     Idempoten: roll yang sudah bertanda keputusan yang sama dilewati; dokumen turun mutu ber-id tetap.
                     Tidak pernah melempar (galat dicatat di log; roll yang tertinggal tampil di Stok BS).
QC kedatangan PO (`qc_service.process_qc_decision`):
  `gerbang_qc`       terima ber-grade BS (grade terima atau grade per roll) pada tugas ber-PO → izin `bs.approve` +
                     alasan, selain itu 403 `BS_PO_PERLU_PERSETUJUAN` — sebelum tulisan apa pun. PP-17: roll yang dihitung BS
                     sama gerbangnya, grade apa pun yang dipilih saat menerimanya. Tolak (rusak / retur)
                     tidak terkena gerbang.
  `gerbang_spk`      gerbang yang sama untuk penutupan SPK penerimaan (`inspection_service.finish`), sebelum tulisan
                     apa pun. Alasannya hanya catatan pengguna — bukan teks keputusan otomatis "SPK …: Diterima…" yang
                     diteruskan SPK ke `process_qc_decision`.
  `tandai_qc`        sesudah keputusan: roll BS yang diterima ditandai `bs_po.keputusan = "terima"` (turun mutu oleh
                     `kait_qc`).
Penanda roll (§6.2): `bs_po = {keputusan, grn_id, po_id, oleh, pada, alasan}`.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services import bs_nilai

logger = logging.getLogger(__name__)

KIND = "bs_po"
AKSI = ["claim_supplier", "accept_bs"]
KEPUTUSAN = ("klaim", "terima")
DETAIL = "{k} roll BS dari pemasok ({nomor}) — bawaan diklaim ke pemasok; terima sebagai BS butuh persetujuan."
PESAN_QC = ("Ada roll BS, dan roll BS dari pemasok diklaim, bukan diterima. Tolak roll BS itu, atau minta Manajer yang "
            "memutuskan bila tetap mau diterima sebagai BS.")
PESAN_DIHITUNG_BS = ("{nomor} dihitung BS waktu datang, dan roll BS dari pemasok diklaim, bukan diterima. Tolak roll itu, atau minta Manajer yang "
                     "memutuskan bila ternyata bukan BS.")
ALASAN_KARANTINA = "BS diklaim ke pemasok — menunggu retur"


def _alasan(alasan: Any) -> str:
    """Alasan K-14 (≥ 5 huruf) → teks ter-strip; selain itu 400 `ALASAN_WAJIB` dengan teks `input_rules` yang ada."""
    from input_rules import reason_problem
    masalah = reason_problem(alasan)
    if masalah:
        raise HTTPException(status_code=400, detail={"code": "ALASAN_WAJIB", "message": masalah})
    return str(alasan).strip()


def _penanda(keputusan: str, *, grn_id: str, po_id: str, actor: Optional[Dict[str, Any]],
             alasan: str) -> Dict[str, Any]:
    return {"keputusan": keputusan, "grn_id": grn_id or "", "po_id": po_id or "",
            "oleh": (actor or {}).get("name") or "", "pada": now_iso(), "alasan": alasan or ""}


# ── Penerimaan barang (GRN) ──────────────────────────────────────────────────────────────────────────────────────────
async def selisih(grn: Dict[str, Any], lines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Selisih `bs_po` per baris tugas PO (diterima, bukan non-stok) yang punya roll `receiving` ber-grade BS."""
    out: List[Dict[str, Any]] = []
    for ln in lines:
        if ((ln.get("target") or {}).get("type") != "po_task" or ln.get("is_non_stock")
                or ln.get("decision") != "accept"):
            continue
        n = ln["line_no"]
        rolls = await db.inventory_rolls.find({"grn_id": grn["id"], "grn_line_no": n, "status": "receiving"},
                                              {"_id": 0, "id": 1, "roll_no": 1, "grade": 1}).to_list(None)
        nomor = sorted(r.get("roll_no") or r["id"] for r in rolls if bs_nilai.adalah_bs(r.get("grade")))
        if nomor:
            out.append({"key": f"L{n}:{KIND}", "line_no": n, "kind": KIND, "blocking": True,
                        "detail": DETAIL.format(k=len(nomor), nomor=", ".join(nomor)), "resolution": None})
    return out


async def periksa_terima(actor: Dict[str, Any], alasan: Any) -> str:
    """PERIKSA aksi `accept_bs`: `bs.approve` (403 `denied` baku), lalu alasan wajib (400 `ALASAN_WAJIB`)."""
    from dependencies import denied, has_permission
    if not await has_permission(actor or {}, "bs", "approve"):
        raise denied([("bs", "approve")])
    return _alasan(alasan)


async def tandai(roll_ids: List[str], keputusan: str, *, grn_id: str = "", po_id: str = "",
                 actor: Dict[str, Any], alasan: str = "") -> None:
    """Penanda `bs_po` pada roll. Roll yang sudah bertanda keputusan yang sama dilewati (penanda pertama dipertahankan);
    keputusan lain ditimpa (klaim GRN → terima oleh QC berizin)."""
    if keputusan not in KEPUTUSAN:
        raise ValueError(f"keputusan bs_po tidak dikenal: {keputusan}")
    ids = [r for r in dict.fromkeys(roll_ids or []) if r]
    if ids:
        await db.inventory_rolls.update_many(
            {"id": {"$in": ids}, "bs_po.keputusan": {"$ne": keputusan}},
            {"$set": {"bs_po": _penanda(keputusan, grn_id=grn_id, po_id=po_id, actor=actor, alasan=alasan),
                      "updated_at": now_iso()}})


async def _klaim(grn: Dict[str, Any], rolls: List[Dict[str, Any]], po_id: str, actor: Dict[str, Any],
                 alasan: str) -> None:
    from services import roll_state
    for r in rolls:
        if (r.get("bs_po") or {}).get("keputusan") == "klaim":
            continue
        tanda = _penanda("klaim", grn_id=grn["id"], po_id=po_id, actor=actor, alasan=alasan)
        if r.get("status") == "available" and await roll_state.transition(
                r["id"], "quarantine", from_="available", reason=ALASAN_KARANTINA,
                actor=(actor or {}).get("name") or "Sistem", action="bs_po_klaim",
                ref={"type": "goods_receipt", "id": grn["id"], "no": grn.get("number", "")},
                extra_set={"bs_po": tanda, "earmarked_for": None}, extra_filter={"bs_po.keputusan": {"$ne": "klaim"}},
                sisihan=[(r.get("earmarked_for") or {}).get("id")]):   # PP-06 — barang cacat yang diklaim tidak lagi disisihkan untuk siapa pun
            continue
        # Sudah karantina (QC kedatangan) atau berubah di sela → keputusan tetap dicatat (roll tidak bisa dijual).
        await tandai([r["id"]], "klaim", grn_id=grn["id"], po_id=po_id, actor=actor, alasan=alasan)


async def _terima(grn: Dict[str, Any], rolls: List[Dict[str, Any]], po_id: str, actor: Dict[str, Any], alasan: str,
                  hari_ini: Optional[str]) -> None:
    await tandai([r["id"] for r in rolls], "terima", grn_id=grn["id"], po_id=po_id, actor=actor, alasan=alasan)
    turun = [r["id"] for r in rolls if not r.get("qc_task_id")]   # menunggu QC → diturunkan kait QC (docstring)
    if turun:
        await bs_nilai.turunkan_nilai(turun, sumber="po", ref={"type": "goods_receipt", "id": grn["id"],
                                                               "number": grn.get("number", "")},
                                      actor=actor or {}, alasan=alasan, ketat=False, cek_akses=False,
                                      hari_ini=hari_ini)


async def sesudah_posting(grn: Dict[str, Any], lines: List[Dict[str, Any]], actor: Dict[str, Any], *,
                          hari_ini: Optional[str] = None) -> None:
    """Jalankan keputusan `bs_po` baris `lines` yang stoknya baru terposting (lihat docstring modul). `hari_ini` None =
    `tanggal_buku()` (tanggal jurnal turun mutu)."""
    putusan = {d["line_no"]: d["resolution"] for d in grn.get("discrepancies") or []
               if d.get("kind") == KIND and d.get("resolution") and not d.get("superseded")}
    for ln in lines:
        res = putusan.get(ln.get("line_no"))
        if not res or res.get("action") not in AKSI:
            continue
        try:
            rolls = [r for r in await db.inventory_rolls.find(
                {"grn_id": grn["id"], "grn_line_no": ln["line_no"], "status": {"$ne": "receiving"}},
                {"_id": 0}).to_list(None) if bs_nilai.adalah_bs(r.get("grade"))]
            po_id = (ln.get("target") or {}).get("po_id") or ""
            if res["action"] == "claim_supplier":
                await _klaim(grn, rolls, po_id, actor, res.get("reason") or "")
            else:
                await _terima(grn, rolls, po_id, actor, res.get("reason") or "", hari_ini)
        except Exception:  # noqa: BLE001 — stok & jurnal penerimaan sudah terposting; jangan gagalkan penutupan GRN
            logger.exception("[bs_po.sesudah_posting] GRN %s baris %s gagal", grn.get("id"), ln.get("line_no"))


# ── QC kedatangan PO ─────────────────────────────────────────────────────────────────────────────────────────────────
async def _dihitung_bs(roll: Dict[str, Any]) -> bool:
    """Roll ini dihitung BS waktu datang: gradenya masih BS, atau pernah BS dan yang menggantinya tidak berwenang memutus barang BS."""
    from dependencies import has_permission
    if bs_nilai.adalah_bs(roll.get("grade")):
        return True
    for h in roll.get("grade_history") or []:
        if bs_nilai.adalah_bs(h.get("grade_before")) and not bs_nilai.adalah_bs(h.get("grade_after")):
            orang = await db.users.find_one({"id": h.get("changed_by_id") or ""}, {"_id": 0, "hashed_password": 0, "password": 0})
            if not orang or not await has_permission(orang, "bs", "approve"):
                return True
    return False


async def gerbang_qc(task: Dict[str, Any], *, accept_qty: float, accept_grade: Any,
                     roll_grades: Optional[Dict[str, Any]], alasan: Any, actor: Dict[str, Any],
                     rolls: Optional[List[Dict[str, Any]]] = None) -> bool:
    """Gerbang keputusan QC (sebelum tulisan apa pun). True = tugas ber-PO menerima grade BS dan aktor berizin (sesudah
    keputusan: `tandai_qc`); False = gerbang tidak berlaku. `rolls` = roll yang diterima, dengan grade hitungannya."""
    from dependencies import has_permission
    if not task.get("po_id") or float(accept_qty or 0) <= 0.01:
        return False
    dihitung = [r.get("roll_no") or r["id"] for r in rolls or [] if await _dihitung_bs(r)]
    if not dihitung and not any(bs_nilai.adalah_bs(g) for g in [accept_grade, *(roll_grades or {}).values()]):
        return False
    if not await has_permission(actor or {}, "bs", "approve"):
        jadi_lain = [r for r in rolls or [] if (r.get("roll_no") or r["id"]) in dihitung and not bs_nilai.adalah_bs((roll_grades or {}).get(r["id"]))]
        raise HTTPException(status_code=403, detail={"code": "BS_PO_PERLU_PERSETUJUAN", "message": (
            PESAN_DIHITUNG_BS.format(nomor=", ".join(sorted(r.get("roll_no") or r["id"] for r in jadi_lain)[:10])) if jadi_lain else PESAN_QC)})
    _alasan(alasan)
    return True


async def gerbang_spk(doc: Dict[str, Any], keputusan: str, catatan: Any, rejected_roll_ids: Optional[List[str]],
                      actor: Dict[str, Any]) -> None:
    """`gerbang_qc` untuk penutupan SPK penerimaan (`doc` = SPK ber-`task_id`, `keputusan` = keputusan SPK), dengan
    `catatan` pengguna sebagai alasan. Roll yang diterima = roll karantina tugas itu selain yang ditolak (`tolak` =
    semua; selain itu baris bertanda tolak, + `rejected_roll_ids` untuk `terima_sebagian`), grade = `grade_after` baris
    SPK, kosong → grade roll — pembagian yang sama dengan `inspection_service._release_quarantine`."""
    if keputusan == "tolak" or not doc.get("task_id"):
        return
    task = await db.wms_tasks.find_one({"id": doc["task_id"]}, {"_id": 0})
    if not task or not task.get("po_id") or task.get("status") != "qc_pending":
        return
    from services.qc_service import get_quarantine_rolls
    baris = {ln["roll_id"]: ln for ln in doc.get("lines") or [] if ln.get("roll_id")}
    tolak = {rid for rid, ln in baris.items() if ln.get("decision") == "tolak"}
    if keputusan == "terima_sebagian":
        tolak |= set(rejected_roll_ids or [])
    terima = [r for r in await get_quarantine_rolls(task["id"]) if r["id"] not in tolak]
    await gerbang_qc(task, accept_qty=sum(float(r.get("length_remaining") or 0) for r in terima), accept_grade="",
                     roll_grades={r["id"]: (baris.get(r["id"]) or {}).get("grade_after") or r.get("grade") or "A"
                                  for r in terima}, alasan=catatan, actor=actor, rolls=terima)


async def tandai_qc(task: Dict[str, Any], roll_ids: List[str], actor: Dict[str, Any], alasan: str) -> None:
    """Roll BS yang diterima keputusan QC ini (`roll_ids` keputusan; yang diterima = kini `available`) → `terima`."""
    ids = [r for r in dict.fromkeys(roll_ids or []) if r]
    terima = [r["id"] for r in await db.inventory_rolls.find(
        {"id": {"$in": ids}, "status": "available"}, {"_id": 0, "id": 1, "grade": 1}).to_list(len(ids) + 1)
        if bs_nilai.adalah_bs(r.get("grade"))]
    await tandai(terima, "terima", po_id=task.get("po_id") or "", actor=actor, alasan=str(alasan or "").strip())
