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
* Tahap barang (RQC-T3, spec §5.3): `expected_rolls`, `roll_goods_stage`, `compute_goods_stage`, `goods_open`,
  `return_pending_rolls` (RQC-T10), dan penulis tunggal `refresh_goods_stage` — lihat blok di bawah.
"""
from typing import Any, Dict, Iterable, List, Optional, Tuple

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
#: RQC-FIX I2 — pengganti "Buat SJ kirim balik" (penyelesaian per roll) untuk roll Diskon yang dipegang KN
PETUNJUK_KEMBALI = "roll Diskon yang dipegang KN dikembalikan lewat Kembalikan ke pelanggan (Meja Gudang)"
#: RQC-FIX Minor 3 — pengganti "Teruskan ke Supplier" (buat retur beli dari retur jual) untuk retur qc2
PETUNJUK_KLAIM = ("barang ke pemasok lewat Terapkan nasib (penyebab pemasok/makloon) sesudah QC Rancamalang, lalu "
                  "diteruskan dari tab Klaim Pemasok")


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


# ─── RQC-T3 — tahap barang `goods_stage` (spec §5.3) ────────────────────────────────────────────────────────────────
# Turunan dari `roll_locations` (satu penulis: `return_journey_service.scan`), keputusan Finance per roll
# (`roll_outcomes[rid].outcome == "discount"` = barang tidak kembali), roll tertolak (`items[].rejected_rolls`), status
# dokumen, hasil QC per roll di baris SPK QC retur (RQC-T7, `qc_done_rolls`), dan nasib (`return_roll_fates`, Task 8).
# Disimpan untuk saringan meja; SATU penulis: `refresh_goods_stage` (dipanggil sesudah dibuat, pindai, ambil,
# kembalikan, tolak, keputusan per roll, buang draf, isi baris / tutup SPK QC retur, dan oleh langkah tugas berikut).
# Invarian `INV-RQC-01` (`scripts/verify_data_integrity.py`) membandingkan simpanan dengan `compute_goods_stage` atas
# masukan yang sama (`goods_inputs`).
GOODS_ORDER = ("at_customer", "with_holder", "at_warehouse", "in_transit", "at_qc", "qc_done", "done")
GOODS_TERMINAL = ("done", "lost", "returned_to_customer", "not_returning")
#: status dokumen yang mengakhiri retur di sisi pelanggan: barang hanya perlu dikembalikan bila KN memegangnya
END_STATUSES = (st.REJECTED, st.CANCELLED)
#: lokasi roll yang berarti barang dipegang KN (pemegang / gudang / dalam kiriman)
HELD_STAGES = ("with_holder", "received", "arrived", "in_transit")


def _claimed(ret: Dict[str, Any]) -> List[str]:
    return list(dict.fromkeys(r for it in ret.get("items") or [] for r in (it.get("roll_ids") or [])))


def rejected_roll_ids(ret: Dict[str, Any]) -> List[str]:
    """Roll yang ditolak per roll sebelum ACC (`decide_rolls` → keluar dari `roll_ids`, jejak di `rejected_rolls`)."""
    return list(dict.fromkeys(e.get("roll_id") for it in ret.get("items") or []
                              for e in (it.get("rejected_rolls") or []) if e.get("roll_id")))


def _stage_of(ret: Dict[str, Any], roll_id: str) -> Optional[str]:
    return ((ret.get("roll_locations") or {}).get(roll_id) or {}).get("stage")


def _discount(ret: Dict[str, Any], roll_id: str) -> bool:
    return ((ret.get("roll_outcomes") or {}).get(roll_id) or {}).get("outcome") == "discount"


def expected_rolls(ret: Dict[str, Any]) -> List[str]:
    """Roll yang DITUNGGU kembali: roll klaim − roll diputus Finance "Diskon" (barang tetap di pelanggan) − roll tertolak."""
    ditolak = set(rejected_roll_ids(ret))
    return [r for r in _claimed(ret) if r not in ditolak and not _discount(ret, r)]


def roll_goods_stage(ret: Dict[str, Any], roll_id: str, fates: Dict[str, Dict[str, Any]],
                     qc_rolls: Iterable[str] = ()) -> str:
    """Tahap barang satu roll. Nasib QC `done` → `done`; lokasi `lost`/`returned_to_customer` apa adanya; nasib sedang
    diterapkan (baris `return_roll_fates` belum `done`) ATAU baris SPK QC retur roll ini sudah ber-`grade_after` tanpa
    nasib (`qc_rolls`, RQC-T7) → `qc_done`; lokasi gudang area QC → `at_qc`, gudang lain → `at_warehouse`;
    tanpa lokasi → `at_customer` (roll Diskon → `not_returning`)."""
    fate = (fates or {}).get(roll_id) or {}
    if fate.get("status") == "done":
        return "done"
    loc = (ret.get("roll_locations") or {}).get(roll_id) or {}
    stage = loc.get("stage")
    if stage in ("lost", "returned_to_customer"):
        return stage
    if fate or roll_id in qc_rolls:
        return "qc_done"
    if stage in ("with_holder", "in_transit"):
        return stage
    if stage in ("received", "arrived"):
        return "at_qc" if loc.get("is_qc_area") else "at_warehouse"
    return "not_returning" if _discount(ret, roll_id) else "at_customer"


def _tracked(ret: Dict[str, Any]) -> List[str]:
    """Roll yang dihitung tahapnya. Retur ditolak/dibatalkan: hanya roll (klaim atau tertolak) yang pernah dipindai —
    roll yang tidak pernah meninggalkan pelanggan tidak perlu dikembalikan. Selain itu: `expected_rolls`."""
    if ret.get("status") in END_STATUSES:
        return [r for r in dict.fromkeys(_claimed(ret) + rejected_roll_ids(ret)) if _stage_of(ret, r)]
    return expected_rolls(ret)


def compute_goods_stage(ret: Dict[str, Any], fates: Dict[str, Dict[str, Any]],
                        qc_rolls: Iterable[str] = ()) -> Tuple[str, Dict[str, int]]:
    """(tahap dokumen, hitungan per tahap) — spec §5.3. Tahap = tahap roll PALING BELAKANG (`GOODS_ORDER`) di antara roll
    yang belum akhir; semua akhir → `done` bila ada yang `done`, selain itu jenis akhir pertama menurut `GOODS_TERMINAL`.
    Tanpa roll yang dihitung: retur ditolak/dibatalkan → `done` (tidak ada barang dipegang KN = selesai); selain itu
    semua roll Diskon → `not_returning`. `qc_rolls` = roll ber-hasil QC SPK (`goods_inputs`, RQC-T7)."""
    qc_rolls = frozenset(qc_rolls)
    tahap = [roll_goods_stage(ret, r, fates, qc_rolls) for r in _tracked(ret)]
    counts: Dict[str, int] = {}
    for s in tahap:
        counts[s] = counts.get(s, 0) + 1
    if not tahap:
        return ("done" if ret.get("status") in END_STATUSES else "not_returning"), counts
    jalan = [s for s in tahap if s not in GOODS_TERMINAL]
    if jalan:
        return min(jalan, key=GOODS_ORDER.index), counts
    return next(s for s in GOODS_TERMINAL if s in counts), counts


def goods_open(ret: Optional[Dict[str, Any]]) -> bool:
    """Barang retur qc2 masih berjalan (pindai perjalanan boleh walau status dokumen sudah akhir): tahap tersimpan belum
    akhir, ATAU ada roll tertolak yang masih dipegang KN (harus dikembalikan). Draf / retur lama → False."""
    if not is_qc2(ret) or (ret or {}).get("status") == st.DRAFT:
        return False
    stage = ret.get("goods_stage") or compute_goods_stage(ret, {})[0]
    if stage not in GOODS_TERMINAL:
        return True
    # RQC-T4 — juga roll berputusan Diskon yang sudah dipegang KN (barang tetap milik pelanggan → dikembalikan)
    return any(_stage_of(ret, r) in HELD_STAGES for r in rejected_roll_ids(ret) + diskon_roll_ids(ret))


def return_pending_rolls(ret: Optional[Dict[str, Any]]) -> List[str]:
    """RQC-T10 — roll yang dipegang KN (`HELD_STAGES`) dan harus kembali ke pelanggan: retur ditolak/dibatalkan → semua roll
    (klaim + tertolak); selain itu roll tertolak per roll + roll berputusan Diskon. Draf / retur lama → []. Jumlahnya
    disimpan `refresh_goods_stage` sebagai `goods_return_pending` (saringan meja & tampilan operator di DB)."""
    if not is_qc2(ret) or (ret or {}).get("status") == st.DRAFT:
        return []
    if ret.get("status") in END_STATUSES:
        kandidat = _claimed(ret) + rejected_roll_ids(ret)
    else:
        kandidat = rejected_roll_ids(ret) + diskon_roll_ids(ret)
    return [r for r in dict.fromkeys(kandidat) if _stage_of(ret, r) in HELD_STAGES]


async def spk_lines(ret: Dict[str, Any], database: Any) -> Dict[str, Dict[str, Any]]:
    """RQC-T7 — baris SPK QC retur per roll (hasil QC Rancamalang, dibaca per roll tanpa menunggu SPK ditutup) dari SPK
    yang DITUNJUK retur: `inspection_id` (SPK terbaru yang memeriksanya — SPK baru memindahnya); cadangan: SPK
    `return_customer` terbaru retur ini. Satu definisi "hasil QC roll" untuk tahap barang dan langkah nasib."""
    q = ({"id": ret["inspection_id"]} if ret.get("inspection_id")
         else {"kind": "return_customer", "ref_doc_id": ret.get("id")})
    spk = await database.inspections.find_one(q, {"_id": 0, "lines": 1}, sort=[("created_at", -1)]) or {}
    return {ln["roll_id"]: ln for ln in spk.get("lines") or [] if ln.get("roll_id")}


async def qc_done_rolls(ret: Dict[str, Any], database: Any) -> frozenset:
    """RQC-T7 — roll yang baris SPK QC returnya (`spk_lines`) sudah ber-`grade_after`."""
    return frozenset(r for r, ln in (await spk_lines(ret, database)).items() if ln.get("grade_after"))


async def goods_inputs(ret: Dict[str, Any], database: Any) -> Tuple[Dict[str, Dict[str, Any]], frozenset]:
    """Masukan `compute_goods_stage` di luar dokumen retur: nasib per roll (`return_roll_fates`) dan roll ber-hasil QC
    SPK (`qc_done_rolls`). Satu definisi untuk penulis tunggal `refresh_goods_stage` dan invarian INV-RQC-01."""
    fates = {f["roll_id"]: f async for f in database.return_roll_fates.find(
        {"return_id": ret["id"]}, {"_id": 0, "roll_id": 1, "status": 1}) if f.get("roll_id")}
    return fates, await qc_done_rolls(ret, database)


async def nilai_tahap(ret: Dict[str, Any], database: Any) -> Dict[str, Any]:
    """Isi `goods_stage`/`goods_counts`/`goods_return_pending` menurut dokumen `ret`. Dipakai `refresh_goods_stage` dan
    pindai perjalanan (`return_journey_service.scan`), yang menulisnya bersama lokasi roll."""
    stage, counts = compute_goods_stage(ret, *await goods_inputs(ret, database))
    return {"goods_stage": stage, "goods_counts": counts,
            "goods_return_pending": len(return_pending_rolls(ret))}   # RQC-T10 — dipegang KN, harus kembali ke pelanggan


async def refresh_goods_stage(return_id: str) -> str:
    """Penulis `goods_stage`/`goods_counts`/`goods_return_pending` (RQC-T10). Retur lama / tidak ada → "" tanpa tulisan.
    Satu-satunya penulis lain = pindai perjalanan, dalam tulisan yang sama dengan lokasi rollnya (G6-C).

    CAS pada `goods_rev`: penyegar yang membaca dokumen/nasib sebelum penyegar lain menulis kalah lalu membaca ulang,
    jadi simpanan terakhir selalu dihitung dari data sesudah perubahan terakhir. `updated_at` sengaja tidak disentuh
    (CAS langkah lain — mis. putusan T2 — memakainya)."""
    import logging
    from db import db
    stage = ""
    for _ in range(5):
        ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
        if not is_qc2(ret):
            return ""
        baru = await nilai_tahap(ret, db)
        stage = baru["goods_stage"]
        if {**{k: ret.get(k) for k in baru}, "goods_return_pending": int(ret.get("goods_return_pending") or 0)} == baru:
            return stage
        rev = ret.get("goods_rev")
        res = await db.sales_returns.update_one(
            {"id": return_id, "goods_rev": rev if rev is not None else {"$exists": False}},
            {"$set": {**baru, "goods_rev": int(rev or 0) + 1}})
        if res.matched_count:
            return stage
    logging.getLogger(__name__).error("[rqc] tahap barang %s gagal ditulis (5× kalah balapan) — INV-RQC-01", return_id)
    return stage


# ─── RQC-T4 — Finance memproses uang pelanggan (spec §5.4, §5.5(3), §9) ─────────────────────────────────────────────
#: endpoint penyelesaian per roll (`/sales-returns/{id}/roll-settlement*`): gerbang pertama = salah satu izin; sesudah
#: dokumen dibaca, retur qc2 wajib `post` dan retur lama wajib `approve` (`wajib_izin_uang`, spec §11 M6).
IZIN_UANG = [("sales_return", "approve"), ("sales_return", "post")]
#: pindai yang membawa barang dari pelanggan ke tangan KN: roll yang diputus Finance "Diskon" (barang tetap di
#: pelanggan) ditolak 409 `ROLL_TIDAK_KEMBALI`.
STAGES_DISKON_DITOLAK = ("picked_up", "handover", "received")
PESAN_TIDAK_KEMBALI = "Roll {roll} diputus Diskon — barangnya tidak kembali, tidak di-QC."


def tolak_izin_uang(ret: Optional[Dict[str, Any]]) -> HTTPException:
    """403 penyelesaian per roll menurut alur dokumen: qc2 → kalimat Z6 "memproses uang retur" + header
    `sales_return.post`; retur lama / tidak ada → kalimat & header `sales_return.approve` PERSIS seperti sebelum RQC."""
    from access_modules import module_label_of
    from dependencies import denied
    if is_qc2(ret):
        return denied([("sales_return", "post")], detail=(
            "Anda belum punya akses untuk memproses uang retur ke pelanggan. "
            f"Minta Admin menambahkan akses '{module_label_of('sales_return')}'."))
    return denied([("sales_return", "approve")])


async def wajib_izin_uang(ret: Dict[str, Any], user: Dict[str, Any]) -> None:
    """Retur qc2 → `sales_return.post`; retur lama → `sales_return.approve` (perilaku & pesan lama). 403 kalimat Z6."""
    from dependencies import has_permission
    pair = ("sales_return", "post") if is_qc2(ret) else ("sales_return", "approve")
    if not await has_permission(user, *pair):
        raise tolak_izin_uang(ret)


def kondisi_dari_ack(ret: Dict[str, Any]) -> Dict[str, Any]:
    """Retur qc2: catatan kondisi hangtag/potong (KLR-08) TIDAK diminta lagi di Finance — sudah diputus pemutus di
    langkah persetujuan (`approval_ack`). Salinannya dicatat sebagai `decision.condition_decision`; tanpa tanda → {}."""
    ack = ret.get("approval_ack") or {}
    if not ack:
        return {}
    return {"checklist": ret.get("condition_flags") or {}, "flags": ack.get("flags") or [], "note": ack.get("note", ""),
            "decided_by": ack.get("by", ""), "decided_by_id": ack.get("by_id", ""), "decided_at": ack.get("at", ""),
            "source": "approval_ack"}


def diskon_roll_ids(ret: Dict[str, Any]) -> List[str]:
    """Roll klaim yang diputus Finance "Diskon" (barang tetap milik pelanggan): bila sempat dipegang KN, roll itu boleh
    dipindai `returned` (dikembalikan ke pelanggan) dan menjaga `goods_open` sampai dikembalikan."""
    return [r for r in _claimed(ret) if _discount(ret, r)]


def tolak_roll_diskon(ret: Dict[str, Any], roll_ids: Iterable[str], nos: Dict[str, str]) -> None:
    """Retur qc2: roll yang diputus "Diskon" tidak diambil/diterima (barangnya tetap di pelanggan, spec §5.5(3))."""
    for rid in roll_ids:
        if _discount(ret, rid):
            raise galat(409, "ROLL_TIDAK_KEMBALI", PESAN_TIDAK_KEMBALI.format(roll=nos.get(rid, rid)))
