"""BSK-T4 (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §7.2, §12, §14; R5, R15) — turunkan
ke BS (regrading di gudang) dan jalur grade lain.

`turunkan_ke_bs` (layar Barang BS › Turunkan ke BS, izin `bs.create`; kontrak posting `02_STANDAR.md` §1):
  PERIKSA  seluruh roll SEBELUM tulisan pertama: ada & di PT aktor (404), satu PT, tidak menunggu hapus / diklaim ke
           pemasok / menunggu keputusan QC kedatangan (`qc_task_id`, BSK-T5) (`BARANG_BERUBAH`), tidak dipesan /
           dipindah (`ROLL_DIPESAN`), status asal sah (`ASAL_SAH`) dan sisa > 0 (`BARANG_BERUBAH`), belum BS untuk
           hasil roll (`SUDAH_BS`); hasil karung: isian karung, gudang, dan kunci; lalu baris jurnal penurunan nilai
           (`bs_nilai.periksa_jurnal`: periode buku terbuka, akun aktif → 409 `PERIODE_ATAU_AKUN`). Galat = tanpa
           tulisan apa pun (grade tidak berubah, tanpa dokumen).
  roll     grade → BS lewat `grade_service.set_roll_grade(source="regrade_bs")` (riwayat membawa `bs_regrade_kunci`),
           lalu `bs_nilai.turunkan_nilai(sumber="regrade")` ke `inventory.bs_nilai_sisa_pct` % nilai buku.
  karung   `turunkan_nilai(sumber="kiloan", pct=0)` (karung selalu bernilai 0, §7.2) → per roll mutasi `bs_jadi_kiloan`
           (id `mov_bsk_{kunci}_{roll}`) lalu roll `→ consumed` (sisa 0, `bs_jadi_karung = kunci`, CAS sisa) →
           `bs_karung.terima_karung(sumber="regrade", roll_asal=[nomor roll])` (id `krg_{kunci}_{i}`).
Kirim ulang dengan `kunci` yang sama meneruskan dari langkah tercatat: roll yang sudah diproses kunci ini dikenali
(riwayat grade / `bs_jadi_karung`) dan tidak diperiksa ulang; dokumen penurunan ber-id tetap (roll|sumber|kunci),
mutasi dan karung ber-id tetap — tidak ada konsumsi, karung, atau jurnal ganda. Proses yang mati di tengah
pembuatan karung juga diteruskan (karung yang ada = awalan `krg_{kunci}_0..k-1`, `bs_karung.karung_kunci`).

`turunkan_nilai_manual` (tombol Turunkan nilai, izin `bs.approve`): hanya roll "Masih bernilai" (§6.2).

Kait (mode kait; berjalan SESUDAH perubahan pemicunya tersimpan dan tidak pernah menggagalkannya):
  `kait_grade`  pintu grade: roll menjadi BS (sebelumnya bukan BS) → sumber `grade`. Dilewati: `quarantine_release`
                (retur punya penurunan nilainya sendiri, R15), `regrade_bs` (memanggil pintu sendiri), dan roll yang
                masih menunggu keputusan QC (karantina / tugas QC): grade finalnya diputus QC (`kait_qc`) — tanpa ini
                roll PO yang diklaim ke pemasok diturunkan nilainya lalu dikredit lagi oleh retur beli (persediaan
                dikredit dua kali).
  `kait_qc`     keputusan QC kedatangan: roll yang diterima ber-grade akhir BS → sumber `qc`.
Keduanya `ketat=False, cek_akses=False`: galat jurnal → dokumen `gl_status: failed` (panel Posting Gagal), roll utuh.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services import bs_karung, bs_nilai, hak_roll
from services.book_date import tanggal_buku

logger = logging.getLogger(__name__)

HASIL = ("roll", "karung")
#: Status asal roll yang boleh diturunkan ke BS (§7.2).
ASAL_SAH = ("available", "hold", "damaged", "blocked", "quarantine")
#: Status "sedang dipesan atau dipindah" (selain `length_reserved > 0` / `active_movement`) → `ROLL_DIPESAN`.
DIPESAN = ("reserved", "committed", "picked", "packed", "in_transit_transfer")
SUMBER_GRADE = "regrade_bs"
KAIT_GRADE_LEWAT = ("quarantine_release", SUMBER_GRADE)
MUTASI = "bs_jadi_kiloan"
PEGANG = "turun_bs"      # `bucket_ref.type` roll yang sedang diturunkan menjadi karung
REF_TYPE = "bs_regrade"
PESAN = {
    "ROLL_DIPESAN": "Roll {nomor} sedang dipesan atau dipindah — lepas dulu sebelum diproses.",
    "ROLL_DIPEGANG": "Roll {nomor} sedang dipegang dokumen lain.",
    "SUDAH_BS": "Roll {nomor} sudah BS.",
    "TIDAK_BERNILAI": "{nomor} sudah tidak bernilai — tidak ada yang diturunkan.",
    "BUKAN_BS": bs_nilai.PESAN["BUKAN_BS"],
    "BARANG_BERUBAH": bs_nilai.PESAN["BARANG_BERUBAH"],
    "ROLL_TIDAK_DITEMUKAN": bs_nilai.PESAN["ROLL_TIDAK_DITEMUKAN"],
    "HASIL_TIDAK_DIKENAL": "Pilih hasilnya: tetap roll BS atau jadi kiloan (karung).",
    "ROLL_WAJIB": "Pilih roll yang diturunkan.",
    "PT_BERBEDA": "Roll yang dipilih milik PT berbeda — proses per PT.",
    "KUNCI_WAJIB": "Kunci kirim wajib diisi.",
    "KUNCI_BENTROK": "Permintaan ini sudah dipakai untuk barang lain — muat ulang layar lalu simpan lagi.",
}


def _galat(status: int, kode: str, nomor: str = "", pesan: str = "") -> HTTPException:
    return HTTPException(status_code=status,
                         detail={"code": kode, "message": pesan or PESAN[kode].format(nomor=nomor)})


def _nomor(roll: Dict[str, Any]) -> str:
    return roll.get("roll_no") or roll["id"]


def _wajib(alasan: Any, kunci: Any) -> Tuple[str, str]:
    """Kunci dan alasan (K-14, ≥ 5 huruf; 400 `ALASAN_WAJIB` dengan teks `input_rules` yang ada)."""
    from input_rules import reason_problem
    kunci = str(kunci or "").strip()
    if not kunci:
        raise _galat(400, "KUNCI_WAJIB")
    masalah = reason_problem(alasan)
    if masalah:
        raise _galat(400, "ALASAN_WAJIB", pesan=masalah)
    return str(alasan).strip(), kunci


async def _muat(roll_ids: List[str], actor: Dict[str, Any]) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    """Roll permintaan (urutan dipertahankan, tanpa ganda). Tidak ada / di luar PT aktor → 404."""
    from entity_scope import allowed_entities_for
    ids = list(dict.fromkeys(str(r) for r in (roll_ids or []) if r))
    if not ids:
        raise _galat(400, "ROLL_WAJIB")
    boleh = set(await allowed_entities_for(actor or {}))
    rolls = {r["id"]: r for r in await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}).to_list(len(ids) + 1)}
    for rid in ids:
        if rid not in rolls or rolls[rid].get("owner_entity_id") not in boleh:
            raise _galat(404, "ROLL_TIDAK_DITEMUKAN")
    return ids, rolls


def _sudah_oleh(roll: Dict[str, Any], hasil: str, kunci: str) -> bool:
    """Roll sudah diproses permintaan `kunci` ini (kirim ulang / lanjutan sesudah proses mati)."""
    if hasil == "karung":
        return roll.get("bs_jadi_karung") == kunci
    return bs_nilai.adalah_bs(roll.get("grade")) and any(
        (h or {}).get("bs_regrade_kunci") == kunci for h in roll.get("grade_history") or [])


def _tolak(roll: Dict[str, Any], hasil: str, kunci: str = "") -> str:
    """Kode galat PERIKSA satu roll ("" = lolos)."""
    if roll.get("bs_hapus_id") or (roll.get("bs_po") or {}).get("keputusan") == "klaim":
        return "BARANG_BERUBAH"
    if (roll.get("bucket_ref") or {}).get("type") == PEGANG and roll["bucket_ref"].get("id") != kunci:
        return "BARANG_BERUBAH"      # sedang diturunkan permintaan lain
    from services import pemegang_roll
    if any(c["jenis"] in (*pemegang_roll.MENENTUKAN, "sisihan", "ember") for c in pemegang_roll.catatan(roll)):   # PP-06 — retur, perbaikan, sisihan, …
        return "ROLL_DIPEGANG"
    if roll.get("qc_task_id"):   # BSK-T5 — menunggu keputusan QC kedatangan: grade final diputus QC (`kait_qc`);
        return "BARANG_BERUBAH"  # turun nilai di sini lalu QC tolak + retur beli = persediaan dikredit dua kali
    if (roll.get("status") in DIPESAN or float(roll.get("length_reserved") or 0) > 0
            or (roll.get("active_movement") or {}).get("id")):
        return "ROLL_DIPESAN"
    if roll.get("status") not in ASAL_SAH or float(roll.get("length_remaining") or 0) <= 0:
        return "BARANG_BERUBAH"
    if roll.get("bentuk") == bs_karung.BENTUK_KARUNG or (hasil == "roll" and bs_nilai.adalah_bs(roll.get("grade"))):
        return "SUDAH_BS"
    return ""


async def _periksa_kunci_karung(kunci: str, eid: str, ids: List[str], rolls: Dict[str, Dict[str, Any]],
                                selesai: set, baris: List[Dict[str, Any]]) -> None:
    """Karung kunci ini sudah ada (langkah terakhir; boleh sebagian / setengah jadi bila proses mati di tengah
    pembuatannya) → hanya sah sebagai kirim ulang permintaan yang SAMA: awalan `krg_{kunci}_0..k-1` yang cocok dengan
    isian (`bs_karung.karung_kunci`: PT, jenis, berat awal), semua roll sudah dikonsumsi kunci ini, dan karung yang
    sudah utuh berasal dari roll permintaan (`bs_asal.roll_asal`). Selain itu 409 `KUNCI_BENTROK` sebelum ada
    tulisan."""
    ada = await bs_karung.karung_kunci(kunci, eid, baris)
    if not ada:
        return
    nomor = sorted(_nomor(rolls[r]) for r in ids)
    utuh = [k.get("bs_asal") or {} for k in ada.values() if k.get("bentuk") == bs_karung.BENTUK_KARUNG]
    if len(selesai) != len(ids) or any(
            a.get("sumber") != "regrade" or sorted(a.get("roll_asal") or []) != nomor for a in utuh):
        raise _galat(409, "KUNCI_BENTROK")


@hak_roll.fakta_sekali()   # G5-B — banyak roll, janjinya dihitung ulang sekali
async def turunkan_ke_bs(*, roll_ids: List[str], hasil: str, alasan: str, actor: Dict[str, Any], kunci: str,
                         karung: Optional[List[Dict[str, Any]]] = None, warehouse_id: str = "",
                         hari_ini: Optional[str] = None, niat_: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Turunkan roll ke BS (lihat docstring modul). `hasil` ∈ roll | karung; `karung=[{"berat_kg", "product_id"}]`
    untuk hasil karung (gudang karung = `warehouse_id`, kosong = gudang roll pertama). → `{rolls, karung, penurunan}`.
    `hari_ini` None = `tanggal_buku()`.
    PP-06 — isiannya disimpan sebagai niat (`niat_transaksi`) sebelum roll pertama disentuh: server yang mati di tengah diteruskan penyapu sampai
    karungnya jadi (`lanjutkan`), jadi tidak ada roll yang nilainya sudah turun tetapi masih dijual."""
    from services import niat as _niat, warehouse_scope_service as whscope
    if hasil not in HASIL:
        raise _galat(400, "HASIL_TIDAK_DIKENAL")
    alasan, kunci = _wajib(alasan, kunci)
    tanggal = (hari_ini or "")[:10] or tanggal_buku()
    ids, rolls = await _muat(roll_ids, actor)
    pt = {rolls[r].get("owner_entity_id") for r in ids}
    if len(pt) > 1:
        raise _galat(400, "PT_BERBEDA")
    eid = pt.pop()
    # ── PERIKSA (tanpa tulisan) ──
    selesai = {r for r in ids if _sudah_oleh(rolls[r], hasil, kunci)}
    for rid in ids:
        kode = "" if rid in selesai else _tolak(rolls[rid], hasil, kunci)
        if kode:
            from services import pemegang_roll   # PP-06 — kalimatnya menyebut dokumen yang memegangnya
            raise _galat(409, kode, _nomor(rolls[rid]), pesan="" if kode == "SUDAH_BS" else await pemegang_roll.alasan([rolls[rid]], abaikan=("tahanan",)))
    from services import registration_freeze as rfz   # PP-06 — gudang yang sedang didaftarkan beku untuk semua perubahan rollnya
    await rfz.assert_rolls_movable([rolls[r] for r in ids if r not in selesai], "menurunkan ke BS")
    if hasil == "roll":   # KODE Task 7 (P-13) — roll berkode-grade pindah ke varian `…-BS`: varian nonaktif → 409 di sini
        from services import grade_variant_service as gvs
        for rid in ids:
            if rid not in selesai:
                await gvs.periksa(rolls[rid], "BS")
    sumber, pct = ("kiloan", 0.0) if hasil == "karung" else ("regrade", None)
    wid = ""
    if hasil == "karung":
        baris = await bs_karung.periksa_isian(karung or [])
        wid = warehouse_id or rolls[ids[0]].get("warehouse_id") or ""
        await whscope.assert_usable(wid, eid, action="menyimpan karung BS")
        await _periksa_kunci_karung(kunci, eid, ids, rolls, selesai, baris)
    await bs_nilai.periksa_jurnal([rolls[r] for r in ids if r not in selesai], sumber=sumber, ref_id=kunci, pct=pct,
                                  hari_ini=tanggal)
    ref = {"type": REF_TYPE, "id": kunci, "number": ""}
    n = niat_ or await _niat_baru(kunci, eid, _nomor(rolls[ids[0]]), actor, {
        "roll_ids": ids, "hasil": hasil, "alasan": alasan, "karung": karung, "warehouse_id": warehouse_id, "hari_ini": tanggal})
    try:
        out = await _jalankan(ids, rolls, selesai, hasil, alasan, actor, kunci, karung, wid, eid, tanggal, sumber, pct, ref)
    except Exception as exc:
        if n and niat_ is None:      # belum ada yang berubah = tidak ada yang perlu diteruskan
            if await _belum_berubah(ids, hasil, kunci):
                await _niat.tutup(n, batal=True)
            else:
                await _niat.belum_jadi(n, exc)
        raise
    if n:
        await _niat.tutup(n)
    return out


JENIS = "turun_bs"


async def _niat_baru(kunci: str, eid: str, nomor: str, actor: Dict[str, Any], isi: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Niat permintaan ini. Kiriman yang sama: yang terhenti diambil alih, yang masih berjalan tidak dibuatkan niat kedua (None)."""
    from services import niat as _niat
    lama = await db[_niat.COLL].find_one({"jenis": JENIS, "doc_id": kunci, "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 0, "id": 1})
    if not lama:
        return await _niat.mulai(JENIS, kunci, entity_id=eid, number=nomor, isi=isi, actor=actor or {}, kunci=kunci)
    try:
        return await _niat.ambil(lama["id"], paksa=True)
    except HTTPException:
        return None


async def lanjutkan(n: Dict[str, Any], _aktor: Dict[str, Any]) -> None:
    """`niat.PELANJUT_NIAT`: teruskan penurunan yang terhenti dengan isian dan pelaku semula; langkah yang sudah jalan dikenali dari kuncinya."""
    from services import niat as _niat
    pelaku = await db.users.find_one({"id": (n.get("actor") or {}).get("id") or "-"}, {"_id": 0}) or n.get("actor") or {}
    await turunkan_ke_bs(**n["isi"], actor=pelaku, kunci=n["doc_id"], niat_=n)


async def _belum_berubah(ids: List[str], hasil: str, kunci: str) -> bool:
    """Belum ada roll yang grade, nilai, atau isinya berubah oleh permintaan ini."""
    dids = [bs_nilai.id_penurunan(r, "kiloan" if hasil == "karung" else "regrade", kunci) for r in ids]
    return not await db[bs_nilai.COLL].count_documents({"id": {"$in": dids}}) and not await db.inventory_rolls.count_documents(
        {"id": {"$in": ids}, "$or": [{"bs_jadi_karung": kunci}, {"grade_history.bs_regrade_kunci": kunci}]})


async def _jalankan(ids: List[str], rolls: Dict[str, Dict[str, Any]], selesai: set, hasil: str, alasan: str, actor: Dict[str, Any], kunci: str,
                    karung: Optional[List[Dict[str, Any]]], wid: str, eid: str, tanggal: str, sumber: str, pct: Optional[float],
                    ref: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah-langkah `turunkan_ke_bs` sesudah semuanya diperiksa. Aman diulang dengan `kunci` yang sama."""
    if hasil == "roll":
        from services import grade_service
        for rid in ids:
            if rid not in selesai:
                await grade_service.set_roll_grade(rid, "BS", source=SUMBER_GRADE, reason=alasan, actor=actor,
                                                   extra={"bs_regrade_kunci": kunci})
        penurunan = await bs_nilai.turunkan_nilai(ids, sumber=sumber, ref=ref, actor=actor, alasan=alasan,
                                                  hari_ini=tanggal)
        return {"rolls": await _segar(ids), "karung": [], "penurunan": penurunan}
    sisa, nama = [r for r in ids if r not in selesai], (actor or {}).get("name") or "Sistem"
    pegang = {}
    try:
        for rid in sisa:
            pegang[rid] = await _pegang(rolls[rid], kunci, alasan, nama)
        if sisa:
            await bs_nilai.turunkan_nilai(sisa, sumber=sumber, ref=ref, actor=actor, alasan=alasan, pct=pct,
                                          hari_ini=tanggal)
        for rid in sisa:
            await _konsumsi(pegang[rid], kunci, alasan, nama)
    except Exception:      # yang nilainya sudah diturunkan tetap dipegang: tidak dijual seharga nol, diteruskan lewat niatnya
        turun = await db[bs_nilai.COLL].distinct("roll_id", {"id": {"$in": [bs_nilai.id_penurunan(r, sumber, kunci) for r in sisa]}})
        await lepas_pegangan({"id": {"$in": [r for r in sisa if r not in turun]}, "bucket_ref.id": kunci}, "Turun ke BS tidak jadi", nama)
        raise
    await hak_roll.sesudah_fakta([rolls[r] for r in sisa if rolls[r].get("status") == "available"])
    # GRG-BSK-FIX (review akhir, M1) — roll yang jadi karung tidak boleh meninggalkan tag RFID aktif (label ikut ke
    # karung → gerbang OUT membaca "roll habis bertag hidup" = merah). Pola penghapusan BS (`retire_roll_tag`); untuk SEMUA
    # roll permintaan ini (juga yang dikonsumsi kiriman sebelumnya yang mati sebelum langkah ini) — idempoten.
    # PRN-ERP P8 — juga tag `pending_print` (job cetak yang masih antre), dilepas dari roll + riwayat tag, dan item cetak
    # `pending` roll itu dibatalkan (dulu printer tetap mencetak labelnya dan ERP mengaktifkan tagnya).
    from services.rfid_print_service import retire_roll_identity
    for rid in ids:
        kini = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0, "rfid_tag_id": 1, "bs_jadi_karung": 1}) or {}
        if kini.get("bs_jadi_karung") == kunci:
            await retire_roll_identity(rid, MUTASI, (actor or {}).get("name") or "Sistem",
                                       note=f"Roll jadi karung BS — {alasan}")
    hasil_karung = await bs_karung.terima_karung(
        entity_id=eid, sumber="regrade", karung=karung or [], warehouse_id=wid,
        roll_asal=[_nomor(rolls[r]) for r in ids], catatan=alasan, actor=actor, kunci=kunci)
    dids = [bs_nilai.id_penurunan(r, sumber, kunci) for r in ids]
    docs = {d["id"]: d for d in await db[bs_nilai.COLL].find({"id": {"$in": dids}}, {"_id": 0}).to_list(len(ids) + 1)}
    return {"rolls": await _segar(ids), "karung": hasil_karung, "penurunan": [docs[d] for d in dids if d in docs]}


async def _segar(ids: List[str]) -> List[Dict[str, Any]]:
    rows = {r["id"]: r for r in await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}).to_list(len(ids) + 1)}
    return [rows[r] for r in ids if r in rows]


async def _pegang(roll: Dict[str, Any], kunci: str, alasan: str, nama: str) -> Dict[str, Any]:
    """PP-06 — roll bebas dipegang permintaan ini dulu, baru nilainya diturunkan dan rollnya dihabiskan: yang kalah cepat dari penyisihan, pesanan,
    atau pemakai lain ditolak sebelum satu rupiah pun berubah. → roll seperti sekarang."""
    from services import pemegang_roll, roll_state
    if roll.get("status") != "available":      # yang tidak tersedia tidak bisa diambil siapa pun; pemegangnya sudah diperiksa
        return roll
    if won := await roll_state.transition(
            roll["id"], "hold", from_="available", reason=f"Turun ke BS, jadi kiloan — {alasan}", actor=nama, action="bs_regrade_pegang",
            ref={"type": REF_TYPE, "id": kunci}, extra_filter={"length_remaining": roll.get("length_remaining"), **roll_state.TANPA_PEMEGANG},
            extra_set={"bucket_ref": {"type": PEGANG, "id": kunci}}, return_doc=True, projection={"_id": 0}):
        await hak_roll.sesudah_fakta([roll])      # yang dijanjikan ke pesanan pindah ke barang lain (dihitung sekali, sesudah semua rollnya)
        return won
    kini = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}) or roll
    if kini.get("status") == "hold" and (kini.get("bucket_ref") or {}).get("id") == kunci:   # kiriman yang sama, ditekan dua kali
        return kini
    raise _galat(409, "BARANG_BERUBAH", _nomor(roll), pesan=await pemegang_roll.alasan([kini], abaikan=("tahanan",)))


async def lepas_pegangan(saring: Dict[str, Any], sebab: str, nama: str = "Sistem") -> int:
    """Roll yang dipegang `_pegang` tetapi tidak jadi menjadi karung kembali tersedia."""
    from services import roll_state
    rolls = await db.inventory_rolls.find({**saring, "status": "hold", "bucket_ref.type": PEGANG}, {"_id": 0}).to_list(None)
    n = 0
    for r in rolls:
        n += await roll_state.transition(r["id"], "available", from_="hold", reason=sebab, actor=nama, action="bs_regrade_dilepas",
                                         ref={"type": REF_TYPE, "id": r["bucket_ref"].get("id") or ""},
                                         extra_filter={"bucket_ref.id": r["bucket_ref"].get("id")}, extra_set={"bucket_ref": None})
    if rolls:
        await hak_roll.sesudah_fakta(rolls)
    return n


async def _konsumsi(roll: Dict[str, Any], kunci: str, alasan: str, nama: str) -> None:
    """Roll (seluruh sisanya) → `consumed` + mutasi `bs_jadi_kiloan`. Mutasi ber-id tetap ditulis lebih dulu
    (`$setOnInsert`), lalu status lewat `roll_state.transition` ber-CAS sisa; kalah CAS dari perubahan lain → mutasi
    dicabut, 409 `BARANG_BERUBAH`."""
    from services import roll_state
    qty = roll.get("length_remaining")
    mid = f"mov_bsk_{kunci}_{roll['id']}"
    await db.inventory_movements.update_one({"id": mid}, {"$setOnInsert": {
        "id": mid, "product_id": roll.get("product_id"), "warehouse_id": roll.get("warehouse_id"),
        "owner_entity_id": roll.get("owner_entity_id"), "movement_type": MUTASI, "direction": "out",
        "quantity": round(float(qty or 0), 2), "unit": roll.get("unit") or "", "lot": roll.get("lot", ""),
        "roll_id": roll["id"], "qty_rolls": 1, "ref_type": REF_TYPE, "ref_id": kunci, "source_document": kunci,
        "note": alasan, "created_by": nama, "timestamp": now_iso()}}, upsert=True)
    ok = await roll_state.transition(
        roll["id"], "consumed", from_=roll["status"], reason=f"Turun ke BS, jadi kiloan — {alasan}", actor=nama,
        action=MUTASI, ref={"type": REF_TYPE, "id": kunci},
        # GUDANG-1 — nilainya sudah diturunkan habis; harga yang baru diisi di selanya diturunkan dulu, bukan hilang bersama rollnya
        extra_filter={"length_remaining": qty, "bs_jadi_karung": {"$exists": False}, "unit_cost": {"$in": [0, None]}, **roll_state.TANPA_PEMEGANG},
        extra_set={"length_remaining": 0, "bs_jadi_karung": kunci, "bucket_ref": None})
    if not ok:
        kini = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0, "bs_jadi_karung": 1}) or {}
        if kini.get("bs_jadi_karung") != kunci:   # bukan panggilan bersamaan berkunci sama → roll berubah di sela
            await db.inventory_movements.delete_one({"id": mid})
            raise _galat(409, "BARANG_BERUBAH", _nomor(roll))


async def turunkan_nilai_manual(roll_ids: List[str], *, alasan: str, actor: Dict[str, Any], kunci: str,
                                hari_ini: Optional[str] = None) -> List[Dict[str, Any]]:
    """Turunkan nilai roll BS yang masih bernilai (sumber `manual`). Hanya roll yang lolos `saringan_bs_bernilai`
    (atau yang sudah diturunkan permintaan `kunci` ini — kirim ulang); bukan BS → 409 `BUKAN_BS`, selain itu 409
    `TIDAK_BERNILAI`. Tanpa tulisan bila satu roll ditolak."""
    from entity_scope import allowed_entities_for
    alasan, kunci = _wajib(alasan, kunci)
    ids, rolls = await _muat(roll_ids, actor)
    boleh = list(await allowed_entities_for(actor or {}))
    q = {"$and": [{"id": {"$in": ids}}, bs_nilai.saringan_bs_bernilai(boleh)]}
    bernilai = {r["id"] for r in await db.inventory_rolls.find(q, {"_id": 0, "id": 1}).to_list(len(ids) + 1)}
    for rid in ids:
        if rid in bernilai or await db[bs_nilai.COLL].find_one(
                {"id": bs_nilai.id_penurunan(rid, "manual", kunci)}, {"_id": 1}):
            continue
        if rolls[rid].get("bs_hapus_id"):   # BSK-T10 — menunggu persetujuan hapus (nilainya dipotret pengajuan)
            raise _galat(409, "BARANG_BERUBAH", _nomor(rolls[rid]))
        raise _galat(409, "TIDAK_BERNILAI" if bs_nilai.adalah_bs(rolls[rid].get("grade")) else "BUKAN_BS",
                     _nomor(rolls[rid]))
    return await bs_nilai.turunkan_nilai(ids, sumber="manual",
                                         ref={"type": "bs_turun_nilai", "id": kunci, "number": ""},
                                         actor=actor, alasan=alasan, hari_ini=hari_ini)


# ── Kait (mode kait) ─────────────────────────────────────────────────────────────────────────────────────────────────
def _menunggu_qc(roll: Dict[str, Any]) -> bool:
    return bool(roll.get("qc_task_id")) or roll.get("status") == "quarantine"


async def kait_grade(roll_id: str, grade_before: Any, grade_after: Any, *, source: str, actor: Optional[Dict[str, Any]],
                     changed_at: str, alasan: str = "", hari_ini: Optional[str] = None) -> List[Dict[str, Any]]:
    """Kait `grade_service.set_roll_grade` (sesudah grade tersimpan): roll menjadi BS → turun mutu sumber `grade`,
    ref `{"type": "grade_change", "id": "{roll_id}:{changed_at}"}`. Tidak pernah melempar."""
    if (not bs_nilai.adalah_bs(grade_after) or bs_nilai.adalah_bs(grade_before) or source in KAIT_GRADE_LEWAT):
        return []
    try:
        roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "qc_task_id": 1, "status": 1}) or {}
        if not roll or _menunggu_qc(roll):
            return []
        return await bs_nilai.turunkan_nilai(
            [roll_id], sumber="grade", ref={"type": "grade_change", "id": f"{roll_id}:{changed_at}", "number": ""},
            actor=actor or {}, alasan=alasan or "Grade dikoreksi menjadi BS", ketat=False, cek_akses=False,
            hari_ini=hari_ini)
    except Exception:  # noqa: BLE001 — grade sudah tersimpan; roll tetap tampil "Masih bernilai" (§6.2)
        logger.exception("[bs_regrade.kait_grade] turun mutu roll %s gagal", roll_id)
        return []


async def kait_qc(task_id: str, roll_ids: List[str], actor: Optional[Dict[str, Any]], *, nomor: str = "",
                  hari_ini: Optional[str] = None) -> List[Dict[str, Any]]:
    """Kait keputusan QC kedatangan (sesudah grade terima tersimpan): roll diterima ber-grade akhir BS → turun mutu
    sumber `qc`, ref `{"type": "qc_inspection", "id": task_id}`. Tidak pernah melempar."""
    try:
        ids = [r for r in dict.fromkeys(roll_ids or []) if r]
        grade = {r["id"]: r.get("grade") for r in await db.inventory_rolls.find(
            {"id": {"$in": ids}}, {"_id": 0, "id": 1, "grade": 1}).to_list(len(ids) + 1)}
        bs = [r for r in ids if bs_nilai.adalah_bs(grade.get(r))]
        if not bs:
            return []
        return await bs_nilai.turunkan_nilai(
            bs, sumber="qc", ref={"type": "qc_inspection", "id": task_id, "number": nomor or ""}, actor=actor or {},
            alasan="Diterima QC kedatangan dengan grade BS", ketat=False, cek_akses=False, hari_ini=hari_ini)
    except Exception:  # noqa: BLE001 — keputusan QC sudah tersimpan; roll tetap tampil "Masih bernilai" (§6.2)
        logger.exception("[bs_regrade.kait_qc] turun mutu tugas QC %s gagal", task_id)
        return []
