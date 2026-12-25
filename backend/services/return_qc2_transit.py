"""RQC-T5 — nilai dalam perjalanan roll retur qc2 SESUDAH nota kredit: mendarat saat barang tiba, ditandai hilang,
dibalik bersama penyelesaiannya; stok "akan datang" retur qc2. Spesifikasi
`docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.5(3) (pembalikan), §5.5(5), §6.2, §7, §11 M5, §12,
§14 P8/P14.

Buku pembantu akun Persediaan Retur Dalam Perjalanan = `return_transit_values` (baris dibuat
`return_qc2_stock.value_at_credit`, Task 4). Status baris (CAS pada status asal):

    open ─roll masuk karantina retur─▶ landed   (`return_qc2_stock.land_transit`: Dr persediaan / Cr transit)
    open ─Tandai hilang─▶ lost                  (`mark_lost`: Dr beban penghapusan / Cr transit)
    lost ─Batalkan hilang─▶ open                (`batal_hilang`: jurnal penghapusannya dibalik)
    open | landed | lost ─pembalikan penyelesaian─▶ reversed   (`reverse_settlement_stock`: jurnalnya dibalik)

* `land_after_receive` — kait pindai TERIMA retur qc2 (`return_journey_service.scan`, dicek dua arah bersama langkah stok
  Finance, keputusan pelaksanaan 4). Kontrak posting `02_STANDAR` §1 (PERIKSA sebelum tulisan pertama): periode PT
  tertutup → pindai fisik TETAP tercatat (fakta lapangan), tetapi nilai roll & jurnal TIDAK ditulis; baris tetap `open`
  berpenanda `gl_status=failed` + pesan periode → panel Posting Gagal; ulang (`posting_registry`) memeriksa periode lagi.
* `mark_lost` — "Tandai hilang" (izin `sales_return.post` di router, P8): hanya baris `open` roll yang belum pernah tiba;
  alasan ≥ 5 huruf; periode diperiksa; klaim retur (`atomic_claim`) → lokasi `lost` (pindai HLG, CAS `journey_rev`: menang
  atau kalah melawan pindai terima) → CAS baris `open → lost` → jurnal lewat `post_durable(field="loss_gl_status")` (gagal →
  panel, ulang `post_loss`) → `refresh_goods_stage` → klaim dilepas. Ulang sesudah henti di tengah meneruskan (lokasi
  yang sudah `lost` tidak dipindai lagi).
* `batal_hilang` — "Batalkan hilang" (P2-C, izin yang sama): roll yang ternyata ketemu. Jurnal penghapusannya dibalik, barisnya
  `lost → open` lagi, dan lokasinya kembali seperti sebelum hilang, lalu dipindai terima seperti biasa. Lokasi ditulis
  terakhir: selama itu pindai terima masih ditolak. Hilang lagi sesudahnya berjurnal sendiri (`loss_source_id`).
* `reverse_settlement_stock` — cabang qc2 `return_roll_settlement_service.reverse_all`, per penyelesaian, sesudah uang
  dibalik dan TIDAK PERNAH melempar karena balapan: status baris diklaim `reversed` dengan CAS pada status yang BERLAKU
  (dibaca ulang tiap percobaan — pendaratan bersamaan `open → landed` tidak menggagalkan pembalikan), lalu jurnal
  pendaratan/penghapusannya dibalik (`balik_jurnal`: `reverse_document` di dalam
  `post_durable(field="reversal_gl_status")`; gagal → `failed` + panel Posting Gagal jenis `return_transit_reversal`,
  pembalikan tetap selesai); roll yang mendarat kembali bernilai nol (`return_qc2_stock.unvalue_landed`; barangnya tetap
  di gudang KN). Pendaratan yang masih berjalan saat baris dibalik membatalkan nilainya sendiri dan membalik jurnal yang
  sempat terbit (`return_qc2_stock._value_landed` / `land_transit`).
* `assert_reversible` — PERIKSA sebelum klaim pembalikan (tanpa tulisan): 409 `PEMBALIKAN_SUDAH_ADA_NASIB` bila ada nasib
  QC untuk retur ini dalam status apa pun (RQC-T8: nasib yang berhenti di tengah sudah bisa mengubah roll/jurnal);
  periode hari ini tertutup → 409.
* `incoming_settled` — baris stok "akan datang" retur qc2 yang uangnya sudah diproses (spec §11 M5).
"""
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import now_iso
from db import db
from services import return_intake_service as _intake
from services import return_qc2_flow as qflow
from services import return_qc2_stock as rq2
from services import return_state as st
from services.return_qc2_flow import galat

_log = logging.getLogger(__name__)

COLL = rq2.COLL
SOURCE_LOSS = "return_transit_loss"
ALASAN_MIN = 5
PESAN_HILANG_BELUM_BISA = ("Roll {roll} belum punya nilai dalam perjalanan — proses uang pelanggan dulu, atau roll sudah "
                           "tiba.")
PESAN_ALASAN_KETEMU = "Tulis alasan roll batal ditandai hilang (minimal 5 huruf)."
PESAN_TIDAK_HILANG = "Roll {roll} tidak tercatat hilang."
PESAN_BERAKHIR = "Retur {nomor} sudah ditolak atau dibatalkan. Ajukan retur baru untuk roll yang ketemu."
PESAN_JURNAL_HILANG = ("Jurnal penghapusan roll {roll} belum terbit. Tuntaskan dulu di Posting Gagal, lalu batalkan hilangnya.")
PESAN_ALASAN_HILANG = "Tulis alasan roll ditandai hilang (minimal 5 huruf)."
PESAN_SUDAH_NASIB = "Penyelesaian tidak bisa dibalik otomatis: roll {roll} sudah diberi nasib QC. Koreksi lewat jurnal."
JENIS_PENDARATAN = "nilai barang retur yang tiba"
JENIS_HILANG = "penghapusan barang retur yang hilang"
JENIS_PEMBALIKAN = "pembalikan nota kredit retur"
LABEL_AKAN_DATANG = "Retur sudah dinota-kredit, belum diterima"
#: lokasi roll yang boleh ditandai hilang: masih di pelanggan / dipegang orang (belum pernah tiba di gudang KN), atau sudah
#: tercatat `lost` (penyelesaian dibalik lalu diproses ulang, atau henti di tengah → tanpa pindai HLG kedua)
LOKASI_BISA_HILANG = (None, "with_holder", "lost")
#: lokasi roll yang belum diterima gudang KN (stok "akan datang")
LOKASI_BELUM_TIBA = (None, "with_holder")


def _ringkas(tr: Dict[str, Any]) -> Dict[str, Any]:
    """Baris transit untuk respons pindai/aksi — TANPA nilai (biaya hanya untuk pemegang `costing.view`, S-10)."""
    return {k: tr.get(k, "") for k in ("id", "roll_id", "roll_no", "status", "value_state", "gl_status",
                                       "loss_gl_status")}


async def _roll_no(code: str) -> str:
    r = await db.inventory_rolls.find_one({"$or": [{"id": code}, {"roll_no": code}]}, {"_id": 0, "roll_no": 1})
    return (r or {}).get("roll_no") or code


async def periode_tertutup(entity_id: str, jenis: str) -> str:
    """Langkah PERIKSA (`02_STANDAR` §1 P2) untuk jurnal bertanggal hari ini: pesan periode tertutup, atau "" bila
    terbuka. Tanpa tulisan."""
    from services import gl_service as gl
    from services.book_date import periksa_periode_dokumen
    try:
        await periksa_periode_dokumen(entity_id or "", None, jenis=jenis)
    except gl.ClosedPeriodError as exc:
        return str(exc)
    return ""


# ─── Pendaratan saat pindai terima ──────────────────────────────────────────────────────────────────────────────────
async def tandai_terima(return_id: str, roll_ids: List[str]) -> str:
    """G6-C — sebelum pindai diterima, stok, dan nilainya ditulis, baris transit rollnya diberi penanda "sedang diproses"
    (`return_qc2_stock.penanda_mulai`): penerimaan yang terputus di tengah tampil di Posting Gagal. → waktu penandanya."""
    at = now_iso()
    async for tr in db[COLL].find({"return_id": return_id, "roll_id": {"$in": roll_ids}, "status": "open"},
                                  {"_id": 0, "id": 1, "roll_no": 1}):
        await db[COLL].update_one({"id": tr["id"], "status": "open"}, {"$set": rq2.penanda_mulai(tr.get("roll_no", ""), at)})
    return at


async def batal_tandai(return_id: str, roll_ids: List[str], at: str) -> None:
    """Pindainya tidak jadi tercatat: penanda `tandai_terima` itu dilepas."""
    if at:
        await db[COLL].update_many(
            {"return_id": return_id, "roll_id": {"$in": roll_ids}, "status": "open", "gl_status": "pending", "gl_failed_at": at},
            {"$set": {"gl_status": "", "gl_error": "", "gl_failed_at": "", "updated_at": now_iso()}})


async def tuntaskan_terima(ret: Dict[str, Any], transit: Dict[str, Any], actor: str) -> bool:
    """G6-C — "Lanjutkan" di Posting Gagal untuk baris `open`: roll yang sudah dipindai diterima/tiba tetapi belum sempat
    masuk karantina retur diterima ulang dulu di gudang pindainya (cara yang sama dengan pindai terima ulang). → False bila
    servernya mati sebelum pindainya tercatat: rollnya memang belum diterima, jadi penandanya dilepas saja."""
    from services import return_intake_service as _intake
    from services import return_journey_service as journey
    if transit.get("status") != "open":
        return True
    rid = transit.get("roll_id") or ""
    lokasi = ret.get("roll_locations") or {}
    if transit.get("gl_status") == "pending" and (lokasi.get(rid) or {}).get("stage") not in ("received", "arrived"):
        await batal_tandai(ret["id"], [rid], transit.get("gl_failed_at") or "")
        return False
    sudah = await _intake.find_open(ret["id"], rid)
    if sudah:
        await _intake.lengkapi_mutasi_masuk(ret, sudah)
    gudang = (lokasi.get(rid) or {}).get("warehouse_id") or ""
    if await journey._perlu_terima_ulang(ret, lokasi.get(rid), gudang, rid):
        hasil = await journey._terima_ulang(ret, [rid], lokasi, gudang, actor, {rid: transit.get("roll_no") or rid}, None)
        if hasil.get("stock_intake_error"):
            raise RuntimeError(hasil["stock_intake_error"])
    return True


async def land_after_receive(ret: Dict[str, Any], received: List[Dict[str, Any]], actor: str, *,
                             sekarang: Optional[str] = None) -> List[Dict[str, Any]]:
    """Untuk tiap roll yang BARU masuk karantina retur (`return_intake_service.receive(...)["received"]`), baris transit
    `open` roll klaimnya (`source_roll_id`) didaratkan (`return_qc2_stock.land_transit`). Periode tertutup → tanpa nilai &
    jurnal, penanda gagal di baris (panel). Tidak pernah melempar: pindai fisik sudah tercatat. → baris yang mendarat
    (ringkas, tanpa nilai)."""
    at = sekarang or now_iso()
    out: List[Dict[str, Any]] = []
    for it in received or []:
        rows = await db[COLL].find({"return_id": ret["id"], "roll_id": it.get("source_roll_id") or "",
                                    "status": "open"}, {"_id": 0}).to_list(10)
        for tr in rows:
            why = await periode_tertutup(ret.get("entity_id", ""), JENIS_PENDARATAN)
            res = None
            if not why:
                try:
                    res = await rq2.land_transit(ret, tr, actor, sekarang=at)
                except Exception as exc:  # noqa: BLE001 — pindai tetap sah; baris masih `open` → penanda panel
                    _log.error("[rqc] pendaratan transit %s gagal: %s", tr["id"], exc)
                    why = f"Pendaratan gagal: {exc}"
            if why:   # nilai & jurnal ditunda; baris `open` tampil di panel Posting Gagal (ulang = pendaratan)
                await db[COLL].update_one({"id": tr["id"], "status": "open"}, {"$set": {
                    "gl_status": "failed", "gl_error": why[:300], "gl_failed_at": at, "updated_at": at}})
            if res:
                out.append(_ringkas(res))
    return out


# ─── Tandai hilang ──────────────────────────────────────────────────────────────────────────────────────────────────
async def _transit_hilang(ret: Dict[str, Any], roll_code: str) -> Tuple[Dict[str, Any], str]:
    """Baris transit `open` roll klaim ini yang boleh ditandai hilang (belum pernah tiba di gudang KN); selain itu 409
    `HILANG_BELUM_BISA`. `roll_code` = id roll atau nomor roll."""
    tr = await db[COLL].find_one({"return_id": ret["id"], "status": "open",
                                  "$or": [{"roll_id": roll_code}, {"roll_no": roll_code}]}, {"_id": 0})
    rid = (tr or {}).get("roll_id") or roll_code
    stage = ((ret.get("roll_locations") or {}).get(rid) or {}).get("stage")
    if not tr or stage not in LOKASI_BISA_HILANG or await _intake.find_open(ret["id"], rid):
        no = (tr or {}).get("roll_no") or await _roll_no(rid)
        raise galat(409, "HILANG_BELUM_BISA", PESAN_HILANG_BELUM_BISA.format(roll=no))
    return tr, stage or ""


def _sumber_hilang(tr: Dict[str, Any]) -> str:
    return tr.get("loss_source_id") or tr["id"]


async def post_loss(transit: Dict[str, Any], *, raise_on_fail: bool = False) -> Dict[str, Any]:
    """Jurnal penghapusan nilai dalam perjalanan roll yang ditandai hilang (Dr `persediaan.penghapusan` / Cr
    `retur.persediaan_perjalanan`) lewat `post_durable(field="loss_gl_status")`; idempoten per id transit. Hanya baris
    berstatus `lost` (baris yang sudah dibalik tidak dijurnal)."""
    from services import gl_service as gl
    cur = await db[COLL].find_one({"id": transit.get("id") or ""}, {"_id": 0}) or {}
    if cur.get("status") != "lost":
        raise ValueError(f"Nilai dalam perjalanan roll {cur.get('roll_no') or transit.get('roll_no', '')} tidak "
                         "berstatus hilang — tidak dijurnal.")
    return await gl.post_durable(COLL, cur["id"], lambda: gl.post_return_transit_loss(transit=cur),
                                 source_type=SOURCE_LOSS, source_id=_sumber_hilang(cur), field="loss_gl_status",
                                 raise_on_fail=raise_on_fail)


async def lanjutkan_hilang(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Any:
    """G7-T2 — "Tandai hilang" yang servernya mati di tengah: barisnya sudah hilang → tinggal jurnal dan tahap barangnya."""
    from services import niat as _niat

    async def kerja(ret: Dict[str, Any], n: Dict[str, Any]) -> Any:
        row = await db[COLL].find_one({"return_id": ret["id"], "status": "lost",
                                       "$or": [{"roll_id": n["roll_id"]}, {"roll_no": n["roll_id"]}]}, {"_id": 0})
        if not row:
            return await mark_lost(ret["id"], n["roll_id"], n["alasan"], n["pelaku"])
        await post_loss(row)
        return await qflow.refresh_goods_stage(ret["id"])
    return await _niat.teruskan("sales_returns", doc, "sales_return_qc2_lost", kerja)


async def mark_lost(return_id: str, roll_id: str, reason: str, actor: Dict[str, Any], *,
                    sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Roll yang tidak pernah tiba sesudah nota kredit → nilai dalam perjalanannya dihapus ke beban (lihat docstring
    modul). Izin `sales_return.post` diperiksa router. → `{transit, goods_stage, journal_entry_id, loss_gl_status}`."""
    from services import atomic_claim as saga
    from services import return_journey_service as journey
    from services.book_date import periksa_periode_dokumen_409
    at = sekarang or now_iso()
    who = actor.get("name") or actor.get("email") or ""
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    qflow.wajib_qc2(ret)
    alasan = str(reason or "").strip()
    if len(alasan) < ALASAN_MIN:
        raise galat(400, "ALASAN_WAJIB", PESAN_ALASAN_HILANG)
    await _transit_hilang(ret, roll_id)
    await periksa_periode_dokumen_409(ret.get("entity_id") or "", None, jenis=JENIS_HILANG)
    await saga.claim("sales_returns", return_id, "sales_return_qc2_lost", precondition={"status": ret["status"]},
                     actor=who, niat={"roll_id": roll_id, "alasan": alasan,   # G7-T2 — mati di tengah diteruskan
                                      "pelaku": {k: actor.get(k) for k in ("id", "name", "email", "role")}})
    try:
        cur = await db.sales_returns.find_one({"id": return_id}, {"_id": 0}) or ret
        tr, lokasi = await _transit_hilang(cur, roll_id)   # dibaca ulang di bawah klaim
        if lokasi != "lost":   # lokasi dulu: pindai terima yang menyusul ditolak (roll sudah `lost`), atau kita kalah
            try:
                await journey.scan(return_id, "lost", [tr["roll_id"]], "", who, note=alasan, sekarang=at,
                                   internal=True)
            except journey.BarangTidakDiTempat:
                raise galat(409, "HILANG_BELUM_BISA", PESAN_HILANG_BELUM_BISA.format(roll=tr.get("roll_no", "")))
            except (journey.JourneyConflict, ValueError) as e:   # pindai bersamaan / keadaan retur berubah
                raise HTTPException(status_code=409, detail=str(e))
        row = await db[COLL].find_one_and_update(
            {"id": tr["id"], "status": "open"},
            {"$set": {"status": "lost", "lost_at": at, "lost_by": who, "lost_reason": alasan[:500], "updated_at": at}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if not row:   # didaratkan pindai terima bersamaan — ulang membaca keadaan baru
            raise galat(409, "HILANG_BELUM_BISA", PESAN_HILANG_BELUM_BISA.format(roll=tr.get("roll_no", "")))
        jr = await post_loss(row)   # gagal → `loss_gl_status=failed` (panel Posting Gagal), tidak melempar
        stage = await qflow.refresh_goods_stage(return_id)
    finally:
        await saga.release("sales_returns", return_id)
    row = await db[COLL].find_one({"id": row["id"]}, {"_id": 0}) or row
    return {"transit": _ringkas(row), "goods_stage": stage, "journal_entry_id": jr.get("journal_entry_id", ""),
            "loss_gl_status": row.get("loss_gl_status", "")}


# ─── Batalkan hilang (P2-C) ─────────────────────────────────────────────────────────────────────────────────────────
async def _periksa_ketemu(ret: Dict[str, Any], roll_code: str) -> Tuple[str, Optional[Dict[str, Any]]]:
    """(roll, baris transit `lost`-nya atau None); selain itu 409. Baris None = uangnya sudah dibalik atau diproses ulang:
    tidak ada yang dihapusbukukan, tinggal lokasinya."""
    r = await db.inventory_rolls.find_one({"$or": [{"id": roll_code}, {"roll_no": roll_code}]}, {"_id": 0, "id": 1, "roll_no": 1}) or {}
    rid, no = r.get("id") or roll_code, r.get("roll_no") or roll_code
    if ret.get("status") in qflow.END_STATUSES:
        raise galat(409, "RETUR_BERAKHIR", PESAN_BERAKHIR.format(nomor=ret.get("number", "")))
    if ((ret.get("roll_locations") or {}).get(rid) or {}).get("stage") != "lost":
        raise galat(409, "TIDAK_HILANG", PESAN_TIDAK_HILANG.format(roll=no))
    tr = await db[COLL].find_one({"return_id": ret["id"], "roll_id": rid, "status": "lost"}, {"_id": 0})
    if tr and tr.get("loss_gl_status") not in ("posted", "not_required"):
        raise galat(409, "JURNAL_BELUM_TERBIT", PESAN_JURNAL_HILANG.format(roll=no))
    return rid, tr


async def _ketemu(ret: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Isi `batal_hilang`; diulang dari awal bila servernya mati di tengah."""
    from services import gl_service as gl
    from services import return_journey_service as journey
    who, rid = n["pelaku"].get("name") or n["pelaku"].get("email") or "", n["roll_id"]
    tr = await db[COLL].find_one({"return_id": ret["id"], "roll_id": rid, "status": "lost"}, {"_id": 0})
    if tr:
        sumber, at = _sumber_hilang(tr), now_iso()
        await gl.post_durable(
            COLL, tr["id"], lambda: gl.reverse_document(SOURCE_LOSS, sumber, reason=f"Roll ketemu: {n['alasan']}", actor_name=who),
            source_type=f"{SOURCE_LOSS}_reversal", source_id=sumber, field="found_gl_status", raise_on_fail=True)
        await db[COLL].update_one({"id": tr["id"], "status": "lost"}, {"$set": {
            "status": "open", "loss_source_id": f"{tr['id']}:h{int(tr.get('loss_seq') or 0) + 1}", "loss_seq": int(tr.get("loss_seq") or 0) + 1,
            "loss_gl_status": "", "loss_journal_entry_id": "", "found_at": at, "found_by": who, "found_reason": n["alasan"][:500],
            "updated_at": at}})
    cur = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0, "roll_locations": 1}) or {}
    if ((cur.get("roll_locations") or {}).get(rid) or {}).get("stage") == "lost":
        await journey.scan(ret["id"], "found", [rid], "", who, note=n["alasan"], internal=True)
    return {"roll_id": rid, "roll_no": await _roll_no(rid), "goods_stage": await qflow.refresh_goods_stage(ret["id"])}


async def lanjutkan_ketemu(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Any:
    from services import niat as _niat
    return await _niat.teruskan("sales_returns", doc, "sales_return_qc2_found", _ketemu)


async def batal_hilang(return_id: str, roll_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Roll yang ditandai hilang ternyata ada (lihat docstring modul). Izin `sales_return.post` diperiksa router."""
    from services import atomic_claim as saga
    from services import niat as _niat
    from services.book_date import periksa_periode_dokumen_409
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    qflow.wajib_qc2(ret)
    alasan = str(reason or "").strip()
    if len(alasan) < ALASAN_MIN:
        raise galat(400, "ALASAN_WAJIB", PESAN_ALASAN_KETEMU)
    rid, tr = await _periksa_ketemu(ret, roll_id)
    if tr:
        await periksa_periode_dokumen_409(ret.get("entity_id") or "", None, jenis=JENIS_HILANG)

    async def kerja(doc: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
        try:
            await _periksa_ketemu(doc, rid)   # dibaca ulang di bawah kunci
        except HTTPException as exc:
            raise _niat.belum_berubah(exc)
        return await _ketemu(doc, n)
    lk = await saga.claim("sales_returns", return_id, "sales_return_qc2_found", precondition={"status": ret["status"]},
                          actor=actor.get("name") or actor.get("email") or "", niat={
                              "roll_id": rid, "alasan": alasan, "pelaku": {k: actor.get(k) for k in ("id", "name", "email", "role")}})
    return await _niat.jalankan("sales_returns", lk, kerja)


# ─── Pembalikan penyelesaian qc2 ────────────────────────────────────────────────────────────────────────────────────
async def assert_reversible(ret: Dict[str, Any]) -> None:
    """PERIKSA pembalikan qc2 (tanpa tulisan, sebelum klaim): roll yang sudah diberi nasib QC → 409
    `PEMBALIKAN_SUDAH_ADA_NASIB` (P14) — RQC-T8: dokumen nasib status APA PUN (`pending`/`failed` bisa sudah menulis
    koreksi panjang, pelepasan, atau pecah roll yang tidak ikut dibalik); periode buku hari ini tertutup untuk PT
    retur → 409 (`02_STANDAR` §1 P2 — jurnal pembalik bertanggal hari ini)."""
    from services.book_date import periksa_periode_dokumen_409
    fate = await db.return_roll_fates.find_one({"return_id": ret["id"]}, {"_id": 0, "roll_id": 1, "roll_no": 1})
    if fate:
        no = fate.get("roll_no") or await _roll_no(fate.get("roll_id") or "")
        raise galat(409, "PEMBALIKAN_SUDAH_ADA_NASIB", PESAN_SUDAH_NASIB.format(roll=no))
    await periksa_periode_dokumen_409(ret.get("entity_id") or "", None, jenis=JENIS_PEMBALIKAN)


async def balik_jurnal(tr: Dict[str, Any], actor: str, why: str, *, raise_on_fail: bool = False) -> None:
    """Jurnal pendaratan (`reversed_from = landed`) / penghapusan (`lost`) baris transit yang sudah `reversed` dibalik lewat
    `post_durable(field="reversal_gl_status")`; idempoten (`reverse_document` sekali per jurnal). Gagal → `failed` (panel
    Posting Gagal `return_transit_reversal`; lempar hanya bila `raise_on_fail`, dipakai ulang panel). Jurnal belum pernah
    terbit → `not_required`. Baris dari `open` tidak punya jurnal sendiri (nilainya ikut jurnal nota kredit)."""
    from services import gl_service as gl
    tid, dari = tr["id"], tr.get("reversed_from") or ""
    if dari == "landed":
        await gl.post_durable(
            COLL, tid, lambda: gl.reverse_document("return_transit_landing", tid, reason=why, actor_name=actor),
            source_type="return_transit_landing_reversal", source_id=tid, field="reversal_gl_status",
            raise_on_fail=raise_on_fail)
    elif dari == "lost":
        await gl.post_durable(
            COLL, tid, lambda: gl.reverse_document("return_transit_loss", _sumber_hilang(tr), reason=why, actor_name=actor),
            source_type="return_transit_loss_reversal", source_id=_sumber_hilang(tr), field="reversal_gl_status",
            raise_on_fail=raise_on_fail)


async def _baris_penyelesaian(return_id: str, settlement_id: str) -> List[Dict[str, Any]]:
    return await db[COLL].find({"return_id": return_id, "settlement_id": settlement_id}, {"_id": 0}).to_list(500)


async def _klaim_balik(tr: Dict[str, Any], actor: str, why: str, at: str) -> Optional[Dict[str, Any]]:
    """CAS status → `reversed` pada status yang BERLAKU (dibaca ulang tiap percobaan): pendaratan bersamaan
    (`open → landed`) tidak menggagalkan pembalikan. Status hanya maju (`open → landed | lost → reversed`; Tandai hilang
    tertahan kunci saga pembalikan) → cukup ≤ 3 percobaan. → baris `reversed`, atau None (status lain / tak terduga)."""
    for _ in range(3):
        asal = tr.get("status")
        if asal == "reversed":
            return tr
        if asal not in ("open", "landed", "lost"):
            return None
        res = await db[COLL].find_one_and_update(
            {"id": tr["id"], "status": asal},
            {"$set": {"status": "reversed", "reversed_from": asal, "reversed_at": at, "reversed_by": actor,
                      "reversal_reason": why, "updated_at": at}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if res:
            return res
        tr = await db[COLL].find_one({"id": tr["id"]}, {"_id": 0}) or {}
    _log.error("[rqc] baris transit %s tidak bisa dibalik (status terus berubah) — INV-RQC-02", tr.get("id"))
    return None


async def reverse_settlement_stock(ret: Dict[str, Any], settlement_id: str, actor: str, reason: str) -> Dict[str, Any]:
    """Nilai dalam perjalanan satu penyelesaian ikut dibalik (lihat docstring modul): `open` → `reversed`; `landed` →
    `reversed` + jurnal pendaratan dibalik + roll mendarat kembali bernilai nol; `lost` → `reversed` + jurnal
    penghapusan dibalik (lokasi `lost` tetap: fakta fisik). Idempoten (baris `reversed` yang pembaliknya belum terbit
    diteruskan). Tidak melempar karena balapan atau jurnal gagal. → `{"reversed": [...], "unvalued": [roll id]}`."""
    at, why = now_iso(), reason or "Koreksi penyelesaian retur"
    out: Dict[str, Any] = {"reversed": [], "unvalued": []}
    for tr in await _baris_penyelesaian(ret["id"], settlement_id):
        tr = await _klaim_balik(tr, actor, why, at)
        if not tr:
            continue
        if tr.get("reversal_gl_status") not in ("posted", "not_required"):
            await balik_jurnal(tr, actor, why)
        if tr.get("reversed_from") == "landed" and await rq2.unvalue_landed(tr, actor, why):
            out["unvalued"].append(tr.get("landed_roll_id"))
        out["reversed"].append(_ringkas(tr))
    return out


# ─── Stok "akan datang" ─────────────────────────────────────────────────────────────────────────────────────────────
async def incoming_settled(item_q: Dict[str, Any], ok: Callable[[Optional[str]], bool]) -> List[Dict[str, Any]]:
    """Spec §11 M5 — retur qc2 yang uangnya SUDAH diproses (status selesai uang): roll yang ditunggu (tanpa Diskon /
    tertolak) dan belum diterima gudang KN (lokasi kosong / dipegang orang) tetap pasokan yang akan datang. Retur qc2
    `approved` sudah terhitung di jalur lama (`stock_figures.incoming_rows`)."""
    rows: List[Dict[str, Any]] = []
    async for rt in db.sales_returns.find(
            {"flow": qflow.QC2, "status": {"$in": sorted(st.SETTLED_STATES)}, **item_q},
            {"_id": 0, "id": 1, "number": 1, "status": 1, "entity_id": 1, "warehouse_id": 1, "items": 1,
             "expected_date": 1, "roll_locations": 1, "roll_outcomes": 1}):
        locs, tunggu = rt.get("roll_locations") or {}, set(qflow.expected_rolls(rt))
        for it in rt.get("items") or []:
            if not ok(it.get("product_id")):
                continue
            qty = sum(float((it.get("roll_qtys") or {}).get(r) or 0) for r in it.get("roll_ids") or []
                      if r in tunggu and (locs.get(r) or {}).get("stage") in LOKASI_BELUM_TIBA)
            if qty <= 0.01:
                continue
            rows.append({"source": "return", "label": LABEL_AKAN_DATANG, "number": rt.get("number", ""),
                         "doc_id": rt.get("id", ""), "status": rt.get("status", ""), "product_id": it["product_id"],
                         "owner_entity_id": rt.get("entity_id") or "", "warehouse_id": rt.get("warehouse_id") or "",
                         "eta": rt.get("expected_date") or "", "qty": round(qty, 2),
                         "condition": it.get("condition") or "", "in_atp": False,
                         "in_global": True, "tentative": False})
    return rows
