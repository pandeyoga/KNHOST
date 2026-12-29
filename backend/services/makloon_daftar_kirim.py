"""GRG-T3 — daftar kirim bahan makloon, koleksi `makloon_issue_plans` (awalan `mip_`)
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §7, §6.2, §12 KP-3/KP-9).

Satu daftar AKTIF per (SPK, langkah) — indeks unik wajib `uq_mip_active` parsial `{aktif: true}`; field `aktif` dihapus
saat `issued`/`cancelled`. Simpan ulang wajib membawa `rev`. Roll TIDAK dikunci daftar (KP-3): saat kirim, roll
divalidasi ulang (nomor roll disebut) lalu `issue_step` + CAS `move_specific_rolls` memindahkannya semua-atau-tidak.

* `sinkron` — dibaca saat GET / aksi / C5: SPK batal atau langkah bukan `pending` → `cancelled` (sesi terbuka ikut
  `cancelled`). Keputusan pengendali R1: bila langkah sudah terkirim dengan roll PERSIS roll yang hendak dikirim daftar
  ini (`draft`/`checked`), daftar ditandai `issued` (lanjut aman: proses mati di antara `issue_step` dan penanda daftar)
  — dinilai SEBELUM pembatalan, jadi `kirim` yang memanggil `sinkron` lebih dulu tetap bisa lanjut aman.
* Target dan batas tidak disimpan: dihitung saat dibaca dari `step.input_qty` dan pengaturan
  `makloon.toleransi_kirim_pct` (§6.1). `approval` dan `check` menyimpan potret angka saat keputusan dibuat.
* Setiap perubahan menulis `history` (≤ 100) dan satu `audit(...)`.
"""
import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, now_iso, qty_num_id, safe_doc
from db import db
from dependencies import audit
from input_rules import require_reason
from services import hak_roll, makloon_kirim_toleransi as _tol
from services.makloon_issue_rolls import EPS, MAX_PICK, block_reason

logger = logging.getLogger(__name__)

KOLEKSI = "makloon_issue_plans"   # kueri memakai `db.makloon_issue_plans` (terbaca `verify_contract.py`)
AKTIF = ("draft", "loading", "checked")
SISTEM = "Sistem"
MAKS_RIWAYAT = 100
MAKS_RIWAYAT_CEK = 20
ALASAN_SINKRON = "Langkah sudah dikirim lewat jalur lain / SPK dibatalkan"
SUMBER_AUDIT = "makloon_issue_plan"

# Teks galat persis spec §7.2–§7.3.
T_BERUBAH = "Daftar kirim langkah ini baru saja diubah orang lain — muat ulang."
T_TIDAK_ADA = "Belum ada daftar kirim aktif untuk langkah ini."
T_CEK_BERJALAN = "Cek muat daftar ini masih berjalan di handheld — selesaikan atau batalkan dulu."
T_CEK_SIMULASI = "Cek muat hanya berisi pindaian simulasi — ulangi dengan handheld."
T_TIDAK_TERBACA = "Tidak ada roll daftar yang terbaca di cek muat — tidak ada yang bisa dikirim."
T_TIDAK_PERLU = "Kiriman ini di dalam toleransi — tidak perlu persetujuan."
T_TIDAK_LENGKAP = "Cek muat TIDAK BERSIH: pindaian tidak lengkap/meluap — ulangi cek muat."   # GRG-T4 R6


def _galat(http: int, kode: str, pesan: str) -> None:
    raise HTTPException(status_code=http, detail={"code": kode, "message": pesan})


def _berubah() -> None:
    _galat(409, "DAFTAR_KIRIM_BERUBAH", T_BERUBAH)


def _tidak_ada() -> None:
    _galat(404, "DAFTAR_KIRIM_TIDAK_ADA", T_TIDAK_ADA)


def _tidak_bersih(n: int) -> None:
    _galat(409, "CEK_MUAT_TIDAK_BERSIH",
           f"Cek muat TIDAK BERSIH: {n} roll bukan daftar harus dikembalikan — ulangi cek muat.")


def _langkah(order: Optional[Dict[str, Any]], seq: Any) -> Optional[Dict[str, Any]]:
    return next((s for s in (order or {}).get("steps") or [] if int(s.get("seq") or 0) == int(seq or 0)), None)


async def _spk_langkah(mko_id: str, seq: int) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    order = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    step = _langkah(order, seq)
    if not step:
        raise HTTPException(status_code=404, detail=f"Step {seq} tidak ada pada order")
    return order, step


def _riwayat(event: str, by: str, note: str = "") -> Dict[str, Any]:
    return {"$each": [{"at": now_iso(), "event": event, "by": by, "note": note}], "$slice": -MAKS_RIWAYAT}


def _nama(actor: Optional[Dict[str, Any]]) -> str:
    return (actor or {}).get("name") or SISTEM


async def _baca(plan_id: str) -> Optional[Dict[str, Any]]:
    return await db.makloon_issue_plans.find_one({"id": plan_id}, {"_id": 0})


async def aktif_untuk(mko_id: str, seq: int) -> Optional[Dict[str, Any]]:
    """Dokumen mentah daftar aktif langkah ini (tanpa sinkron)."""
    return await db.makloon_issue_plans.find_one({"mko_id": mko_id, "step_seq": int(seq), "aktif": True}, {"_id": 0})


def akan_dikirim(plan: Dict[str, Any]) -> Tuple[List[str], float]:
    """(roll_ids, qty) yang akan dikirim: `checked` → hasil cek (`check.shipped_*`); selain itu semua roll daftar."""
    if plan.get("status") == "checked":
        c = plan.get("check") or {}
        return [str(x) for x in c.get("shipped_roll_ids") or []], round(float(c.get("shipped_qty") or 0), 2)
    rolls = plan.get("rolls") or []
    return [r["roll_id"] for r in rolls], round(sum(float(r.get("length") or 0) for r in rolls), 2)


def _sudah_terkirim_sama(plan: Dict[str, Any], step: Optional[Dict[str, Any]]) -> bool:
    """R1 — langkah sudah bukan `pending` dan roll kiriman langkah = roll yang hendak dikirim daftar ini."""
    if plan.get("status") not in ("draft", "checked") or not step or step.get("status") == "pending":
        return False
    ids, _ = akan_dikirim(plan)
    return bool(ids) and set(step.get("issued_roll_ids") or []) == set(ids)


async def _tutup_sesi(plan: Dict[str, Any], alasan: str, by: str) -> None:
    """Sesi cek muat C5 yang masih terbuka ikut `cancelled` (daftar mati)."""
    sid = plan.get("session_id")
    if sid:
        await db.rfid_verify_sessions.update_one({"id": sid, "status": "open"}, {"$set": {
            "status": "cancelled", "cancel_reason": alasan, "cancelled_by": by, "completed_at": now_iso()}})


def _cas(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Saringan tulisan akhir (daftar → `issued`/`cancelled`): keadaan yang DIBACA — aktif, status, sesi, rev. Sesi cek
    muat yang dimulai (atau daftar yang diubah) sesudah dibaca → tulisan meleset → baca ulang lalu nilai lagi, jadi sesi
    yang ditutup selalu sesi dokumen yang benar-benar ditulis (tidak ada sesi `open` pada daftar mati)."""
    return {"id": plan["id"], "aktif": True, "status": plan.get("status"), "session_id": plan.get("session_id"),
            "rev": plan.get("rev")}


async def _tandai_terkirim(plan: Dict[str, Any], step: Dict[str, Any], by: str, *,
                           lanjut_aman: bool = False) -> Optional[Dict[str, Any]]:
    """Daftar → `issued` (CAS `_cas`), `issued` = roll & qty yang benar-benar tercatat di langkah. Bahan SUDAH keluar,
    jadi bila daftar berubah sejak dibaca (mis. sesi C5 dimulai → `loading`), penanda tetap ditulis atas keadaan terkini
    — tidak diam-diam: Riwayat & audit mencatat perubahannya, dan sesi terbuka daftar itu ditutup."""
    ids = [x for x in step.get("issued_roll_ids") or [] if x]
    issued: Dict[str, Any] = {"at": now_iso(), "by": by, "qty": round(float(step.get("input_qty") or 0), 2),
                              "roll_ids": ids}
    if lanjut_aman:
        issued["lanjut_aman"] = True
    awal = plan
    for _ in range(3):
        berubah = ""
        if (awal.get("status"), awal.get("session_id"), awal.get("rev")) != (
                plan.get("status"), plan.get("session_id"), plan.get("rev")):
            berubah = (f" · daftar berubah saat kirim (status {awal.get('status')} → {plan.get('status')}, rev "
                       f"{awal.get('rev')} → {plan.get('rev')})")
        catatan = (f"{len(ids)} roll · {qty_num_id(issued['qty'])} {plan.get('unit') or ''}".strip()
                   + (" · lanjut aman (langkah sudah terkirim dengan roll yang sama)" if lanjut_aman else "") + berubah)
        res = await db.makloon_issue_plans.update_one(_cas(plan), {
            "$set": {"status": "issued", "issued": issued, "updated_at": issued["at"]}, "$unset": {"aktif": ""},
            "$push": {"history": _riwayat("lanjut_aman" if lanjut_aman else "kirim", by, catatan)}})
        if res.modified_count:
            break
        baru = await _baca(plan["id"])
        if not baru or baru.get("status") not in AKTIF:
            logger.warning("[daftar_kirim] %s tidak lagi aktif saat ditandai terkirim (langkah sudah tercatat)",
                           plan["id"])
            return baru
        plan = baru
    else:
        logger.error("[daftar_kirim] %s gagal ditandai terkirim (berubah terus) — langkah sudah tercatat", plan["id"])
        return await _baca(plan["id"])
    if berubah:
        logger.warning("[daftar_kirim] %s%s", plan["id"], berubah)
    await _tutup_sesi(plan, "Bahan sudah dikirim dari daftar ini — sesi cek muat ditutup.", by)
    await audit(by, "makloon_issue_plan_issued", SUMBER_AUDIT, plan["id"], {
        "nomor": plan.get("nomor"), "mko_id": plan.get("mko_id"), "step_seq": plan.get("step_seq"),
        "qty": issued["qty"], "roll_count": len(ids), "lanjut_aman": lanjut_aman,
        "status_sebelum": plan.get("status"), "berubah_saat_kirim": bool(berubah)},
        scope_entity_id=plan.get("entity_id") or "")
    return await _baca(plan["id"])


async def sinkron(plan: Optional[Dict[str, Any]], *, oleh: str = SISTEM, _ulang: int = 2) -> Optional[Dict[str, Any]]:
    """Daftar aktif yang basi: lanjut aman (R1) → `issued`; SPK batal / langkah bukan `pending` → `cancelled` dengan
    alasan `ALASAN_SINKRON` + sesi terbuka `cancelled`. Tulisan CAS status (`_cas`); meleset → baca ulang dan nilai
    lagi (paling banyak `_ulang` kali), lalu dokumen terkini."""
    if not plan or plan.get("status") not in AKTIF:
        return plan
    order = await db.makloon_orders.find_one({"id": plan.get("mko_id")}, {"_id": 0, "status": 1, "steps": 1})
    step = _langkah(order, plan.get("step_seq"))
    if order and step and order.get("status") != "cancelled" and step.get("status") == "pending":
        return plan
    if _sudah_terkirim_sama(plan, step):
        return await _tandai_terkirim(plan, step, oleh, lanjut_aman=True)
    now = now_iso()
    res = await db.makloon_issue_plans.update_one(_cas(plan), {
        "$set": {"status": "cancelled", "updated_at": now,
                 "cancel": {"at": now, "by": SISTEM, "alasan": ALASAN_SINKRON, "otomatis": True}},
        "$unset": {"aktif": ""}, "$push": {"history": _riwayat("sinkron_batal", SISTEM, ALASAN_SINKRON)}})
    if not res.modified_count:
        baru = await _baca(plan["id"])
        return await sinkron(baru, oleh=oleh, _ulang=_ulang - 1) if _ulang > 0 else baru
    await _tutup_sesi(plan, ALASAN_SINKRON, SISTEM)
    await audit(SISTEM, "makloon_issue_plan_cancelled", SUMBER_AUDIT, plan["id"], {
        "nomor": plan.get("nomor"), "status_sebelum": plan.get("status"), "otomatis": True},
        reason=ALASAN_SINKRON, scope_entity_id=plan.get("entity_id") or "")
    return await _baca(plan["id"])


def _target(step: Dict[str, Any]) -> float:
    """Jumlah SPK langkah. Sesudah terkirim `input_qty` = qty terkirim, jadi rencana dibaca dari `issue_deviation`."""
    dev = step.get("issue_deviation") or {}
    if step.get("status") != "pending" and dev.get("planned_qty") is not None:
        return round(float(dev["planned_qty"]), 3)
    return round(float(step.get("input_qty") or 0), 3)


async def _progres(plan: Dict[str, Any]) -> Dict[str, Any]:
    sid = plan.get("session_id")
    sess = await db.rfid_verify_sessions.find_one(
        {"id": sid}, {"_id": 0, "status": 1, "expected": 1, "scanned_epcs": 1}) if sid else None
    if not sess:
        return {"open": False, "matched": 0, "expected": 0}
    harap = {e.get("epc") for e in sess.get("expected") or [] if e.get("epc")}
    return {"open": sess.get("status") == "open", "matched": len(harap & set(sess.get("scanned_epcs") or [])),
            "expected": len(harap)}


async def tampilan(plan: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Dokumen + angka saat dibaca. Selisih, toleransi, dan perlu-persetujuan dinilai atas qty yang AKAN dikirim
    (`kirim.qty`: hasil cek untuk `checked`, total daftar untuk lainnya) — angka yang sama dengan penjaga
    `issue_step`."""
    if not plan:
        return plan
    order = await db.makloon_orders.find_one({"id": plan.get("mko_id")}, {"_id": 0, "steps": 1})
    target = _target(_langkah(order, plan.get("step_seq")) or {})
    pct = await _tol.toleransi_pct(plan.get("entity_id") or "")
    bawah, atas = _tol.batas(target, pct)
    rolls = plan.get("rolls") or []
    ids, qty = akan_dikirim(plan)
    sel_qty, sel_pct = _tol.selisih(qty, target)
    dalam = target <= 0 or _tol.dalam_batas(qty, bawah, atas)
    cocok = _tol.cocok_daftar(plan.get("approval"), ids, qty)
    from services.loading_check_service import wajib_cek
    draf = plan.get("status") == "draft"
    izin = draf and await _izin_berlaku(plan)
    return {**safe_doc(dict(plan)), "target_qty": target, "toleransi_pct": pct, "bawah": bawah, "atas": atas,
            "total_qty": round(sum(float(r.get("length") or 0) for r in rolls), 2), "roll_count": len(rolls),
            "selisih_qty": sel_qty, "selisih_pct": sel_pct, "dalam_toleransi": dalam,
            "perlu_persetujuan": plan.get("status") in AKTIF and not dalam and not cocok,
            "izin_muat": plan["izin_muat"] if izin else None, "wajib_cek": draf and not izin and await wajib_cek(plan.get("warehouse_id")),
            "kirim": {"roll_count": len(ids), "qty": qty}, "cek": await _progres(plan)}


async def ambil(mko_id: str, seq: int) -> Optional[Dict[str, Any]]:
    """GET: daftar aktif sesudah sinkron (bisa baru saja `cancelled`/`issued` oleh sinkron) + angka; tidak ada →
    None."""
    plan = await aktif_untuk(mko_id, seq)
    return await tampilan(await sinkron(plan)) if plan else None


async def _galat_tidak_aktif(mko_id: str, seq: int) -> None:
    """Daftar mati sesudah sinkron: langkah sudah dikirim → 409; selain itu (SPK batal) → 404."""
    order = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "steps": 1})
    st = (_langkah(order, seq) or {}).get("status")
    if st and st != "pending":
        _galat(409, "LANGKAH_SUDAH_DIKIRIM", f"Langkah {int(seq)} sudah dikirim atau selesai — daftar kirim tidak bisa "
                                             "diubah.")
    _tidak_ada()


async def _aktif_tersinkron(mko_id: str, seq: int, oleh: str) -> Dict[str, Any]:
    plan = await aktif_untuk(mko_id, seq)
    if not plan:
        _tidak_ada()
    plan = await sinkron(plan, oleh=oleh)
    if (plan or {}).get("status") not in AKTIF:
        await _galat_tidak_aktif(mko_id, seq)
    return plan


def _tolak_roll(x: Dict[str, Any], rows: Dict[str, Dict[str, Any]], step: Dict[str, Any]) -> None:
    """Roll ditolak `pilah_roll` → galat spec §7.2 (kode `pilah_roll` → `code`)."""
    no, kode = x.get("roll_no") or x["roll_id"], x.get("kode")
    if kode == "TANPA_TAG":
        _galat(400, "ROLL_TANPA_TAG",
               f"Roll {no} belum bertag RFID aktif — cetak/tulis tag dulu (daftar kirim dicek dengan handheld).")
    if kode in ("PANJANG_BELUM_TERVERIFIKASI", "PANJANG_KOSONG"):
        _galat(400, "PANJANG_BELUM_TERVERIFIKASI",
               f"Roll {no} panjangnya belum terverifikasi — ukur dulu sebelum masuk daftar kirim.")
    if kode == "SATUAN_BERBEDA":
        unit = (rows.get(x["roll_id"]) or {}).get("unit") or "—"
        _galat(400, "SATUAN_ROLL_BERBEDA", f"Roll {no} bersatuan {unit}, bahan memakai {step.get('input_unit') or '—'} "
                                           "— tidak bisa masuk daftar kirim.")
    _galat(int(x.get("http") or 409), "ROLL_TIDAK_BISA_DIKIRIM", x.get("alasan") or f"Roll {no} tidak bisa dikirim.")


async def _potret_saran(mko_id: str, seq: int, wh: str) -> Optional[Dict[str, Any]]:
    """Saran asli (jejak "diubah dari saran"). Saran tidak bisa dihitung (mis. jumlah SPK kosong) → None."""
    from services.makloon_roll_saran import saran_untuk_langkah
    try:
        s = await saran_untuk_langkah(mko_id, seq, wh)
    except HTTPException:
        return None
    return {"roll_ids": [x["id"] for x in s["rolls"]], "total_qty": s["total_qty"], "status": s["status"],
            "dibuat_pada": now_iso()}


async def simpan(mko_id: str, seq: int, *, warehouse_id: str, roll_ids: List[str], rev: Optional[int],
                 actor: Dict[str, Any]) -> Dict[str, Any]:
    """Buat daftar (`rev` 1) atau ganti roll daftar aktif (`rev` wajib sama). `checked` → `draft` (cek gugur, hasil lama
    ke `checks_riwayat`); `loading` → harapan sesi ikut berubah; `approval` selalu dihapus."""
    seq = int(seq)
    order, step = await _spk_langkah(mko_id, seq)
    if order.get("status") == "cancelled":
        _galat(409, "SPK_DIBATALKAN", "SPK sudah dibatalkan — daftar kirim tidak bisa dibuat atau diubah.")
    if step.get("status") != "pending":
        _galat(409, "LANGKAH_SUDAH_DIKIRIM",
               f"Langkah {seq} sudah dikirim atau selesai — daftar kirim tidak bisa diubah.")
    from services.makloon_persetujuan import tahan_langkah
    await tahan_langkah(order, seq, "Bahan bisa disiapkan")   # G1-H
    wh = (warehouse_id or "").strip()
    if not wh:
        raise HTTPException(status_code=400, detail="Gudang sumber bahan wajib diisi")
    ids = list(dict.fromkeys(str(x).strip() for x in roll_ids or [] if str(x or "").strip()))
    if not ids:
        raise HTTPException(status_code=400, detail="Pilih minimal satu roll bahan.")
    if len(ids) > MAX_PICK:
        raise HTTPException(status_code=400, detail=f"Maksimal {MAX_PICK} roll per daftar kirim.")
    rows = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0})}
    hilang = [i for i in ids if i not in rows]
    if hilang:
        _galat(400, "ROLL_TIDAK_BISA_DIKIRIM", f"Roll {hilang[0]} tidak ditemukan.")
    from services import material_reservation_service as _mres
    from services.makloon_roll_saran import pilah_roll
    own = await _mres.own_lock_ids(order["id"], step.get("input_product_id") or "") if seq == 1 else []
    layak, ditolak = await pilah_roll(order, step, wh, [rows[i] for i in ids], own)
    if ditolak:
        tolak = {x["roll_id"]: x for x in ditolak}
        _tolak_roll(next(tolak[i] for i in ids if i in tolak), rows, step)

    aktif = await aktif_untuk(order["id"], seq)
    if aktif and (rev is None or int(rev) != int(aktif.get("rev") or 0)):
        _berubah()
    if aktif and aktif.get("status") == "loading" and aktif.get("warehouse_id") != wh:
        _galat(409, "CEK_MUAT_BERJALAN", T_CEK_BERJALAN)
    saran = (aktif or {}).get("saran")
    if not aktif or aktif.get("warehouse_id") != wh:
        saran = await _potret_saran(order["id"], seq, wh)
    dari_saran = set((saran or {}).get("roll_ids") or [])
    rolls = sorted(({"roll_id": x["id"], "roll_no": x["roll_no"], "epc": x["epc"], "length": x["length"],
                     "lot": x.get("lot") or "", "bin_code": x.get("bin_code") or "",
                     "grade": x.get("grade") or "",   # GRG-BSK-FIX (I1) — kolom grade layar (roll BS terlihat)
                     "asal": "saran" if x["id"] in dari_saran else "tambahan"} for x in layak),
                   key=lambda r: (r["bin_code"] or "", r["roll_no"] or ""))
    by, now = _nama(actor), now_iso()
    unit = step.get("input_unit") or ""
    total = round(sum(r["length"] for r in rolls), 2)
    catatan = f"{len(rolls)} roll · {qty_num_id(total)} {unit}".strip()
    jejak = {"rev": 1, "roll_ids": [r["roll_id"] for r in rolls], "total_qty": total, "warehouse_id": wh}

    if not aktif:
        doc = {"id": new_id("mip"), "nomor": f"{order.get('mko_number') or order['id']}/L{seq}", "mko_id": order["id"],
               "mko_number": order.get("mko_number") or "", "step_seq": seq, "entity_id": order.get("entity_id") or "",
               "warehouse_id": wh, "product_id": step.get("input_product_id") or "",
               "product_name": step.get("input_name") or "", "unit": unit, "makloon_id": step.get("makloon_id") or "",
               "makloon_name": step.get("makloon_name") or "", "rolls": rolls, "saran": saran, "status": "draft",
               "aktif": True, "rev": 1, "session_id": None, "check": None, "checks_riwayat": [], "approval": None,
               "issued": None, "cancel": None, "created_at": now, "created_by": by,
               "created_by_id": (actor or {}).get("id") or "", "updated_at": now,
               "history": [{"at": now, "event": "simpan", "by": by, "note": catatan}]}
        try:
            await db.makloon_issue_plans.insert_one(dict(doc))
        except DuplicateKeyError:   # `uq_mip_active` — simpan bersamaan untuk langkah yang sama
            _berubah()
        await audit(by, "makloon_issue_plan_saved", SUMBER_AUDIT, doc["id"], {"nomor": doc["nomor"], **jejak},
                    scope_entity_id=doc["entity_id"])
        return await tampilan(doc)

    st = aktif.get("status")
    ubah: Dict[str, Any] = {"rolls": rolls, "warehouse_id": wh, "saran": saran, "approval": None,
                            "rev": int(aktif.get("rev") or 0) + 1, "updated_at": now}
    dorong: Dict[str, Any] = {"history": _riwayat("ubah", by, catatan)}
    if st == "checked":
        ubah.update({"status": "draft", "check": None, "session_id": None})
        if aktif.get("check"):
            dorong["checks_riwayat"] = {"$each": [aktif["check"]], "$slice": -MAKS_RIWAYAT_CEK}
    res = await db.makloon_issue_plans.update_one(
        {"id": aktif["id"], "aktif": True, "rev": aktif.get("rev"), "status": st}, {"$set": ubah, "$push": dorong})
    if not res.modified_count:
        _berubah()
    baru = await _baca(aktif["id"])
    if st == "loading":
        from services import makloon_cek_muat
        await makloon_cek_muat.segarkan_harapan(baru)
    await audit(by, "makloon_issue_plan_saved", SUMBER_AUDIT, aktif["id"],
                {"nomor": aktif.get("nomor"), **jejak, "rev": ubah["rev"], "status_sebelum": st},
                before={"rev": aktif.get("rev"), "roll_ids": [r["roll_id"] for r in aktif.get("rolls") or []]},
                scope_entity_id=aktif.get("entity_id") or "")
    return await tampilan(baru)


async def batal(mko_id: str, seq: int, *, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Batalkan daftar aktif (alasan wajib); sesi cek muat terbuka ikut `cancelled`."""
    alasan = require_reason(alasan, label="Alasan batal daftar kirim")
    by = _nama(actor)
    plan = await _aktif_tersinkron(mko_id, int(seq), by)
    for _ in range(3):   # CAS status (`_cas`): sesi yang dimulai sesudah dibaca ikut ditutup, bukan tertinggal `open`
        now = now_iso()
        res = await db.makloon_issue_plans.update_one(_cas(plan), {
            "$set": {"status": "cancelled", "cancel": {"at": now, "by": by, "alasan": alasan}, "updated_at": now},
            "$unset": {"aktif": ""}, "$push": {"history": _riwayat("batal", by, alasan)}})
        if res.modified_count:
            break
        plan = await _baca(plan["id"])
        if (plan or {}).get("status") not in AKTIF:
            await _galat_tidak_aktif(mko_id, int(seq))
    else:
        _berubah()
    await _tutup_sesi(plan, alasan, by)
    await audit(by, "makloon_issue_plan_cancelled", SUMBER_AUDIT, plan["id"], {
        "nomor": plan.get("nomor"), "status_sebelum": plan.get("status"), "alasan": alasan},
        reason=alasan, scope_entity_id=plan.get("entity_id") or "")
    return await tampilan(await _baca(plan["id"]))


def _cocok_rev(plan: Dict[str, Any], rev: Optional[int]) -> None:
    """`rev` yang dilihat pengguna (opsional; kosong = perilaku lama, spec §7.4) harus sama dengan daftar sekarang."""
    if rev is not None and int(rev) != int(plan.get("rev") or 0):
        _berubah()


async def setujui(mko_id: str, seq: int, *, alasan: str, actor: Dict[str, Any],
                  rev: Optional[int] = None) -> Dict[str, Any]:
    """Setujui selisih (spec §7.3): hanya bila qty yang akan dikirim DI LUAR batas. Potret angka disimpan; persetujuan
    berlaku hanya untuk roll & qty yang sama (`makloon_kirim_toleransi.periksa`). `rev` diisi → harus sama."""
    alasan = require_reason(alasan, label="Alasan persetujuan selisih")
    seq, by = int(seq), _nama(actor)
    plan = await _aktif_tersinkron(mko_id, seq, by)
    _cocok_rev(plan, rev)
    if plan.get("status") == "loading":
        _galat(409, "CEK_MUAT_BERJALAN", T_CEK_BERJALAN)
    _, step = await _spk_langkah(mko_id, seq)
    target = round(float(step.get("input_qty") or 0), 3)
    ids, qty = akan_dikirim(plan)
    pct = await _tol.toleransi_pct(plan.get("entity_id") or "")
    bawah, atas = _tol.batas(target, pct)
    if target <= 0 or _tol.dalam_batas(qty, bawah, atas):
        _galat(409, "PERSETUJUAN_TIDAK_PERLU", T_TIDAK_PERLU)
    _, sel_pct = _tol.selisih(qty, target)
    approval = {"by": by, "by_id": (actor or {}).get("id") or "", "at": now_iso(), "alasan": alasan, "qty": qty,
                "rencana": target, "bawah": bawah, "atas": atas, "toleransi_pct": pct, "selisih_pct": sel_pct,
                "roll_ids": ids, "session_id": plan.get("session_id") if plan.get("status") == "checked" else None}
    tanda = "+" if sel_pct > 0 else ""
    catatan = f"{qty_num_id(qty)} {plan.get('unit') or ''} ({tanda}{qty_num_id(sel_pct)}%) — {alasan}"
    res = await db.makloon_issue_plans.update_one(
        _cas(plan), {"$set": {"approval": approval, "updated_at": approval["at"]},
                     "$push": {"history": _riwayat("setujui", by, catatan)}})
    if not res.modified_count:
        _berubah()
    await audit(by, "makloon_issue_plan_approved", SUMBER_AUDIT, plan["id"], {
        "nomor": plan.get("nomor"),
        **{k: approval[k] for k in ("qty", "rencana", "bawah", "atas", "toleransi_pct", "selisih_pct", "alasan")},
        "roll_count": len(ids)}, reason=alasan, scope_entity_id=plan.get("entity_id") or "")
    return await tampilan(await _baca(plan["id"]))


async def izinkan_tanpa_cek(mko_id: str, seq: int, *, alasan: str, actor: Dict[str, Any], rev: Optional[int] = None) -> Dict[str, Any]:
    """PP-03 — izin mengirim tanpa cek muat, sama dengan pesanan (`loading_check_service.override`): bahan yang belum bertag tidak bisa dibaca
    alat, jadi di gudang yang wajib cek muat ia perlu jalan yang beralasan. Berlaku untuk roll dan panjang di daftar ini saja; daftar yang
    diubah sesudahnya perlu izin baru."""
    from services.loading_check_service import wajib_cek
    alasan = require_reason(alasan, label="Alasan mengirim tanpa cek muat")
    seq, by = int(seq), _nama(actor)
    plan = await _aktif_tersinkron(mko_id, seq, by)
    _cocok_rev(plan, rev)
    if plan["status"] == "loading":
        _galat(409, "CEK_MUAT_BERJALAN", T_CEK_BERJALAN)
    if plan["status"] == "draft" and not await wajib_cek(plan.get("warehouse_id")):
        _galat(409, "IZIN_TIDAK_PERLU", "Gudang ini tidak mewajibkan cek muat, jadi bahannya bisa langsung dikirim menurut daftar.")
    rolls = plan.get("rolls") or []
    izin = {"by": by, "by_id": (actor or {}).get("id") or "", "at": now_iso(), "alasan": alasan, "rev": plan.get("rev"),
            "manifest": [{"roll_id": r["roll_id"], "length": round(float(r.get("length") or 0), 2)} for r in rolls]}
    dorong: Dict[str, Any] = {"history": _riwayat("izin_muat", by, f"{len(rolls)} roll tanpa cek muat: {alasan}")}
    if plan.get("check"):
        dorong["checks_riwayat"] = {"$each": [plan["check"]], "$slice": -MAKS_RIWAYAT_CEK}
    res = await db.makloon_issue_plans.update_one(_cas(plan), {
        "$set": {"status": "draft", "session_id": None, "check": None, "izin_muat": izin, "updated_at": izin["at"]}, "$push": dorong})
    if not res.modified_count:
        _berubah()
    await audit(by, "makloon_issue_plan_check_overridden", SUMBER_AUDIT, plan["id"], {
        "nomor": plan.get("nomor"), "roll_count": len(rolls), "status_sebelum": plan["status"]}, reason=alasan, scope_entity_id=plan.get("entity_id") or "")
    return await tampilan(await _baca(plan["id"]))


async def _izin_berlaku(plan: Dict[str, Any]) -> bool:
    """Izin tanpa cek muat masih untuk daftar ini: revisi, roll, dan panjangnya sama dengan yang disetujui."""
    izin = plan.get("izin_muat") or {}
    if not izin or izin.get("rev") != plan.get("rev"):
        return False
    setuju = {m["roll_id"]: m["length"] for m in izin.get("manifest") or []}
    kini = {r["id"]: round(float(r.get("length_remaining") or 0), 2) async for r in db.inventory_rolls.find({"id": {"$in": list(setuju)}}, {"_id": 0, "id": 1, "length_remaining": 1})}
    return {r["roll_id"] for r in plan.get("rolls") or []} == set(setuju) and all(abs(kini.get(i, -1) - q) <= EPS for i, q in setuju.items())


async def _simulasi_menyala(entity_id: str) -> bool:
    """`wms.rfid_simulation` PT (pembaca yang sama dengan modul RFID); galat baca = mati (aman)."""
    try:
        from services import rfid_service
        return await rfid_service.simulation_on(entity_id or "")
    except Exception:  # noqa: BLE001 — registri/pengaturan tak terbaca: simulasi dianggap mati
        return False


async def tolak_kirim_langsung(mko_id: str, seq: int, warehouse_id: str) -> None:
    """PP-03 (PG-410, A23) — kirim langsung hanya bila belum ada daftar kirim. Daftarnya sudah dicek muat, jadi memilih roll lain di
    sini membuat catatan dan isi truk berbeda. Gudang yang mewajibkan cek muat selalu lewat daftar kirim (PG-987)."""
    plan = await aktif_untuk(mko_id, seq)
    plan = await sinkron(plan) if plan else None
    if (plan or {}).get("status") in AKTIF:
        ids, qty = akan_dikirim(plan)
        tahap = {"loading": "sedang dicek muat", "checked": "sudah dicek muat"}.get(plan["status"], "sudah disusun")
        _galat(409, "ADA_DAFTAR_KIRIM", f"Langkah ini punya daftar kirim {plan.get('nomor') or ''} yang {tahap}: {len(ids)} roll, {qty_num_id(qty)} {plan.get('unit') or ''}. "
                                        "Kirim bahan menurut daftar itu, atau batalkan daftarnya dulu.")
    await _wajib_dicek(warehouse_id)


async def _wajib_dicek(warehouse_id: str) -> None:
    from services.loading_check_service import wajib_cek
    if await wajib_cek(warehouse_id):
        _galat(409, "WAJIB_CEK_MUAT", "Gudang ini mewajibkan cek muat sebelum barang keluar. Susun daftar kirimnya, cek muat dengan alat pindai, lalu kirim menurut daftar itu. "
                                      "Bila rollnya belum bertag, minta izin Kepala Gudang di daftar kirimnya.")


async def _periksa_cek(plan: Dict[str, Any]) -> None:
    """Daftar `checked` (spec §7.3, nama field `check` §8.1): hasil sah, ada roll terbaca, roll tidak berubah."""
    c = plan.get("check") or {}
    hasil = c.get("result")
    kembali = list(c.get("kembalikan") or [])
    ids = [str(x) for x in c.get("shipped_roll_ids") or []]
    if not (hasil == "clean" or (hasil == "simulated" and await _simulasi_menyala(plan.get("entity_id") or ""))):
        if kembali:
            _tidak_bersih(len(kembali))
        if hasil == "simulated":
            _galat(409, "CEK_MUAT_SIMULASI", T_CEK_SIMULASI)
        if not ids:
            _galat(409, "TIDAK_ADA_ROLL_TERBACA", T_TIDAK_TERBACA)
        _galat(409, "CEK_MUAT_TIDAK_BERSIH", T_TIDAK_LENGKAP)   # R6 — tanpa roll asing (mis. luap): bukan "0 roll"
    if kembali:   # simulasi sah tetapi ada roll asing
        _tidak_bersih(len(kembali))
    if not ids:
        _galat(409, "TIDAK_ADA_ROLL_TERBACA", T_TIDAK_TERBACA)
    manifest = {str(m.get("roll_id")): m for m in c.get("manifest") or [] if m.get("roll_id")}
    rows = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1, "length_remaining": 1, "status": 1})}
    nomor = {r.get("roll_id"): r.get("roll_no") for r in plan.get("rolls") or []}
    for rid in ids:
        m, r = manifest.get(rid), rows.get(rid)
        if (not m or not r or abs(float(r.get("length_remaining") or 0) - float(m.get("length") or 0)) > EPS
                or str(r.get("status") or "") != str(m.get("status") or "available")):
            no = (r or {}).get("roll_no") or nomor.get(rid) or rid
            _galat(409, "ROLL_BERUBAH_SESUDAH_CEK", f"Roll {no} berubah sesudah cek muat — ulangi cek muat.")


async def _periksa_roll(order: Dict[str, Any], step: Dict[str, Any], plan: Dict[str, Any], ids: List[str]) -> None:
    """Validasi ulang roll sebelum `issue_step` (KP-3: roll tidak dikunci daftar) — galat bernomor roll ber-`code`.
    `issue_step` (`pick_rolls` + CAS `move_specific_rolls`) tetap memvalidasi lagi, semua-atau-tidak."""
    rows = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0})}
    nomor = {r.get("roll_id"): r.get("roll_no") for r in plan.get("rolls") or []}
    from services import material_reservation_service as _mres
    own = await _mres.own_lock_ids(order["id"], step.get("input_product_id") or "") \
        if int(step.get("seq") or 0) == 1 else []
    await hak_roll.tandai(rows.values())
    for rid in ids:
        r = rows.get(rid)
        if not r:
            _galat(400, "ROLL_TIDAK_BISA_DIKIRIM", f"Roll {nomor.get(rid) or rid} tidak ditemukan.")
        bad = block_reason(r, product_id=step.get("input_product_id"), warehouse_id=plan.get("warehouse_id") or "",
                           owner_entity_id=order.get("entity_id"), own_lock_ids=own)
        if bad:
            from services import pemegang_roll
            _galat(bad[0], "ROLL_TIDAK_BISA_DIKIRIM", (await pemegang_roll.alasan([r], milik=own) if bad[0] == 409 else "") or bad[1])


async def _jawaban_terkirim(plan: Optional[Dict[str, Any]], mko_id: str) -> Dict[str, Any]:
    return {"plan": await tampilan(plan),
            "order": safe_doc(await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0}))}


async def kirim(mko_id: str, seq: int, *, actor: Dict[str, Any], can_approve: bool, alasan_selisih: str = "",
                rev: Optional[int] = None) -> Dict[str, Any]:
    """Kirim bahan dari daftar (spec §7.3) → `{plan, order}`. `draft` = semua roll daftar; `checked` = roll terbaca
    cek muat (hasil sah, roll tidak berubah). Lanjut aman (R1): langkah sudah terkirim dengan roll yang sama → daftar
    ditandai `issued` tanpa kiriman kedua — dinilai di `sinkron` (sebelum pembatalan) dan sesudah `issue_step` 409.
    `rev` diisi (yang dilihat pengguna) → harus sama dengan daftar sekarang, selain itu 409 `DAFTAR_KIRIM_BERUBAH`."""
    seq, by = int(seq), _nama(actor)
    plan = await aktif_untuk(mko_id, seq)
    if not plan:
        _tidak_ada()
    plan = await sinkron(plan, oleh=by)
    if (plan or {}).get("status") == "issued":
        return await _jawaban_terkirim(plan, mko_id)
    if (plan or {}).get("status") not in AKTIF:
        await _galat_tidak_aktif(mko_id, seq)
    _cocok_rev(plan, rev)
    if plan["status"] == "loading":
        _galat(409, "CEK_MUAT_BERJALAN", T_CEK_BERJALAN)
    order, step = await _spk_langkah(mko_id, seq)
    if plan["status"] == "checked":
        await _periksa_cek(plan)
    elif not await _izin_berlaku(plan):
        await _wajib_dicek(plan.get("warehouse_id") or "")
    ids, _ = akan_dikirim(plan)
    if not ids:
        _galat(409, "TIDAK_ADA_ROLL_TERBACA", T_TIDAK_TERBACA)
    await _periksa_roll(order, step, plan, ids)
    from services.makloon_order_service import issue_step
    try:
        order = await issue_step(mko_id, seq, from_warehouse_id=plan.get("warehouse_id") or "", roll_ids=ids,
                                 actor_name=by, can_approve_deviation=bool(can_approve),
                                 deviation_reason=alasan_selisih or "", pre_approval=plan.get("approval"), dari_daftar=True)
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        _, step2 = await _spk_langkah(mko_id, seq)   # R1 — balapan: langkah baru saja terkirim permintaan lain
        if not _sudah_terkirim_sama(plan, step2):
            raise
        return await _jawaban_terkirim(await _tandai_terkirim(plan, step2, by, lanjut_aman=True), mko_id)
    plan = await _tandai_terkirim(plan, _langkah(order, seq) or {}, by)
    return {"plan": await tampilan(plan), "order": order}
