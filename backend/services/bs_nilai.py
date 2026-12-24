"""BSK (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.2, §6.4, §7.1–§7.2, §10, §11) —
nilai barang BS: pembagian nilai hasil makloon (roll BS lahir bernilai 0) dan SATU pintu turun mutu yang tahan-gagal.

Pintu turun mutu `turunkan_nilai` (kontrak posting `docs/blueprint/02_STANDAR.md` §1):
  PERIKSA  akses PT roll · roll ada, masih stok, sisa > 0 · grade BS (kecuali `sumber="kiloan"`) · baris jurnal lolos
           `gl_service.preflight_entry` (periode buku tanggal itu terbuka, akun aktif, pemetaan akun)
  NIAT     dokumen `bs_penurunan_nilai` ber-id tetap (`id_penurunan`), `$setOnInsert`
  EFEK     nilai roll diturunkan dengan tulisan bersyarat atas nilai lama (`unit_cost`, `base_unit_cost`, sisa) +
           penanda `bs_nilai`; jejak `roll_cost_history.record`
  JURNAL   `gl_service.post_durable` → `post_bs_penurunan_mutu` (Dr `persediaan.penurunan_mutu` / Cr persediaan)
  SELESAI  `status: done`
Mode ketat (layar): galat PERIKSA → 404/409 `detail={code, message}` tanpa tulisan apa pun. Mode kait
(`ketat=False`, pemanggil yang perubahan grade-nya sudah terjadi): galat periksa jurnal → dokumen `gl_status: failed`
tanpa mengubah roll (panel Posting Gagal mengulangnya); roll yang tidak memenuhi syarat dilewati dan tetap tampil
"Masih bernilai" (§6.2). Kait pintu grade/QC (`bs_regrade`) memanggil `cek_akses=False`: perubahan pemicunya sudah lolos
otorisasinya sendiri, jadi roll PT mana pun diproses (aktor QC/sistem bisa tidak memegang PT roll).
`periksa_jurnal` = langkah PERIKSA jurnal saja, untuk pemanggil yang harus menolak sebelum menulis hal lain dulu.
Roll yang nilainya sudah ≤ target, atau sudah bertanda `bs_nilai` kejadian lain (kecuali `kiloan`), selalu dilewati
tanpa dokumen — nilai tidak pernah diturunkan bertumpuk. `ulang_penurunan` meneruskan dari langkah tercatat; bila roll
belum turun, hitungan diulang dari roll sekarang dengan aturan yang sama (persen & tanggal buku = potret dokumen).
Akun hanya lewat pemetaan (`persediaan.penurunan_mutu`); modul ini tidak menulis kode akun.
ADAPTASI P4 — PT roll bermode adaptasi (keputusan A-1 "tanpa jurnal"; dibaca `_tanpa_jurnal`, G1-I X1-17): aturan &
hitungan SAMA (persen `inventory.bs_nilai_sisa_pct`, dokumen `bs_penurunan_nilai`, penanda `bs_nilai`, jejak HPP),
tetapi tanpa PERIKSA/JURNAL buku besar: dokumen `gl_status: not_required` + `tanpa_jurnal: true`, roll bertanda
`bs_nilai_turun_tanpa_jurnal` + tanggalnya (keuangan bisa menelusurinya saat true-up; penurunan manual berikutnya
dilewati karena penanda `bs_nilai`).
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services.book_date import tanggal_buku

K_MAKLOON_NOL = "inventory.bs_makloon_nilai_nol"
K_SISA_PCT = "inventory.bs_nilai_sisa_pct"

COLL = "bs_penurunan_nilai"
SOURCE_TYPE = "bs_penurunan_mutu"
GRADE_BS = "BS"
#: Asal kejadian turun mutu (spec §6.4; `retur` tersedia untuk topik retur, §16).
SUMBER = ("regrade", "kiloan", "po", "qc", "grade", "manual", "retur")
#: Alasan jejak `roll_cost_history` untuk penurunan nilai lewat pintu ini.
ALASAN_JEJAK = "bs_turun_mutu"
#: Galat berbentuk `detail={"code", "message"}`. Dua kode pertama = spec §14; `ROLL_TIDAK_DITEMUKAN` (404, roll tidak
#: ada atau di luar PT aktor) dan `PERIODE_ATAU_AKUN` (409, pemeriksaan jurnal ditolak: periode tertutup, akun nonaktif,
#: pemetaan; pesannya = teks galat buku besar) khusus pintu ini.
PESAN = {
    "BUKAN_BS": "{nomor} bukan barang BS — turunkan ke BS dulu.",
    "BARANG_BERUBAH": "{nomor} sudah berubah (dijual, dipindah, atau diproses) — muat ulang.",
    "ROLL_TIDAK_DITEMUKAN": "Roll tidak ditemukan.",
}
KODE_JURNAL = "PERIODE_ATAU_AKUN"
CATATAN_TANPA_TURUN = "Roll sudah berubah sebelum nilainya diturunkan — tidak ada yang dicatat di pembukuan."
CATATAN_TANPA_JURNAL = "Mode adaptasi — nilai diturunkan tanpa jurnal (persediaan belum dibukukan)."


class GagalTurun(RuntimeError):
    """Jalur ulang gagal di langkah tercatat; `kode` = `detail.code` bila diteruskan sebagai HTTP 409."""

    def __init__(self, kode: str, pesan: str) -> None:
        super().__init__(pesan)
        self.kode = kode


# ── Pengaturan (bertanggal, per PT) ──────────────────────────────────────────────────────────────────────────────────
async def makloon_nilai_nol(entity_id: str, tanggal: Optional[str] = None) -> bool:
    """`inventory.bs_makloon_nilai_nol` PT `entity_id` pada `tanggal` (kosong = sekarang): roll BS hasil makloon
    dinilai 0 dan biayanya dibebankan ke roll non-BS."""
    from services.config_resolver import nilai_pada
    return bool(await nilai_pada(K_MAKLOON_NOL, {"entity_id": entity_id}, tanggal))


async def nilai_sisa_pct(entity_id: str, tanggal: Optional[str] = None) -> float:
    """`inventory.bs_nilai_sisa_pct` PT `entity_id` pada `tanggal` (kosong = sekarang): persen nilai buku yang tersisa
    sesudah roll turun ke BS (0 = seluruh nilai dibebankan)."""
    from services.config_resolver import nilai_pada
    return float(await nilai_pada(K_SISA_PCT, {"entity_id": entity_id}, tanggal) or 0)


# ── Fungsi murni ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _grade(raw: Any) -> str:
    import domain_registry as dr
    return dr.normalize_grade(raw)["value"] or ""


def bagi_nilai_hasil(rolls: List[Dict[str, Any]], nilai: float, *, nol_bs: bool) -> Dict[str, Any]:
    """Bagi `nilai` hasil makloon per panjang ke roll `[{length, grade}]` (berurutan; panjang dibulatkan 2 desimal).

    Penanggung nilai = roll non-BS bila `nol_bs` dan ada roll non-BS berpanjang > 0; selain itu semua roll (cara lama).
    `unit_cost = round(nilai / basis, 4)`; penanggung terakhir berpanjang > 0 menampung pembulatan:
    `round((nilai − Σ round(panjang × uc, 2) penanggung lain) / panjang, 6)` → Σ nilai roll = `nilai` sampai sen.
    Roll BS yang tidak menanggung → 0.0 (`bs_nol` True). → `{unit_costs, bs_nol, basis, unit_cost}`."""
    pj = [round(float(r.get("length") or 0), 2) for r in rolls]
    bs = [_grade(r.get("grade")) == GRADE_BS for r in rolls]
    nol = bool(nol_bs) and any(not b and p > 0 for b, p in zip(bs, pj))
    tanggung = [i for i in range(len(rolls)) if not (nol and bs[i])]
    basis = round(sum(pj[i] for i in tanggung), 2)
    uc = round(float(nilai) / basis, 4) if basis > 0 else 0.0
    out = [uc if i in tanggung else 0.0 for i in range(len(rolls))]
    akhir = next((i for i in reversed(tanggung) if pj[i] > 0), None)
    if akhir is not None:
        lain = sum(round(pj[i] * uc, 2) for i in tanggung if i != akhir)
        out[akhir] = round((float(nilai) - lain) / pj[akhir], 6)
    return {"unit_costs": out, "bs_nol": [nol and b for b in bs], "basis": basis, "unit_cost": uc}


def penanda_bs(alasan: str, *, ref: Optional[Dict[str, Any]] = None, doc_id: str = "") -> Dict[str, Any]:
    """Penanda `bs_nilai` pada roll (§6.2): `alasan` ∈ makloon | karung | turun_mutu — "bernilai 0/turun dengan sengaja"
    (dikecualikan laporan roll berbiaya 0 dan saringan "Masih bernilai")."""
    return {"alasan": alasan, "pada": now_iso(), "ref": dict(ref or {}), "doc_id": doc_id}


def id_penurunan(roll_id: str, sumber: str, ref_id: str) -> str:
    """Id tetap satu penurunan nilai per (roll × kejadian) — kirim ulang/klik ganda jatuh ke dokumen yang sama."""
    return "bpn_" + hashlib.sha1(f"{roll_id}|{sumber}|{ref_id}".encode("utf-8")).hexdigest()[:16]


def saringan_bs_bernilai(entity_ids: List[str]) -> Dict[str, Any]:
    """Saringan Mongo "Masih bernilai" (§6.2): grade BS, sisa > 0, nilai > 0 (`unit_cost` atau `base_unit_cost`),
    tanpa penanda `bs_nilai`, dan bukan BS dari PO yang diklaim ke pemasok. BSK-T10 — juga bukan barang yang menunggu
    persetujuan hapus (`bs_hapus_id`): nilainya dipotret pengajuan hapus dan dibebankan saat disetujui."""
    return {"owner_entity_id": {"$in": [e for e in entity_ids if e]}, "grade": GRADE_BS,
            "length_remaining": {"$gt": 0}, "bs_nilai": {"$exists": False}, "bs_po.keputusan": {"$ne": "klaim"},
            "bs_hapus_id": {"$exists": False},   # BSK-T10
            "$or": [{"unit_cost": {"$gt": 0}}, {"base_unit_cost": {"$gt": 0}}]}


# ── Hasil makloon (§7.1) — dipakai `makloon_order_service.receive_step` dan `makloon_kiriman_service` ───────────────
def adalah_bs(grade: Any) -> bool:
    """Grade baris terima = BS (grade lama dinormalkan) → roll lahir ber-grade BS walau master produk punya grade
    (`create_inbound_roll(grade_paksa=True)`, R14)."""
    return _grade(grade) == GRADE_BS


async def potret_nilai_nol(wadah: Dict[str, Any], entity_id: str, *, sudah_ada_roll: bool = False) -> bool:
    """Potret `inventory.bs_makloon_nilai_nol` sekali di kemajuan terima/kiriman (`wadah["bs_nilai_nol"]`), supaya ulang
    sesudah proses mati memakai angka yang sama walau pengaturan berubah di sela. Kemajuan lama (sebelum fitur ini) yang
    sudah melahirkan roll → False (cara lama, roll yang sudah lahir dinilai rata). → True bila baru dipotret (simpan)."""
    if "bs_nilai_nol" in wadah:
        return False
    wadah["bs_nilai_nol"] = False if sudah_ada_roll else await makloon_nilai_nol(entity_id)
    return True


def catatan_nol(roll_ids: List[str], rolls: List[Dict[str, Any]], bagi: Dict[str, Any]) -> Dict[str, Any]:
    """`bs_nilai_nol` satu penerimaan/kiriman: roll BS yang lahir bernilai 0 (`bagi_nilai_hasil(...)["bs_nol"]`; urutan
    `rolls` = urutan `roll_ids`) dan Σ panjangnya. Tidak ada → `{"roll_ids": [], "panjang": 0.0}`."""
    pilih = [i for i, nol in enumerate(bagi["bs_nol"]) if nol]
    return {"roll_ids": [roll_ids[i] for i in pilih],
            "panjang": round(sum(round(float(rolls[i].get("length") or 0), 2) for i in pilih), 2)}


def gabung_nol(catatan: List[Optional[Dict[str, Any]]]) -> Dict[str, Any]:
    """Gabungan beberapa `bs_nilai_nol` (kiriman per kiriman + penerimaan akhir satu langkah)."""
    return {"roll_ids": [rid for c in catatan for rid in (c or {}).get("roll_ids") or []],
            "panjang": round(sum(float((c or {}).get("panjang") or 0) for c in catatan), 2)}


async def tandai_nol_makloon(roll_id: str, mko_id: str, seq: int) -> None:
    """Penanda `bs_nilai` (alasan `makloon`) pada roll BS hasil makloon yang lahir bernilai 0. Sekali: ulang sesudah
    proses mati tidak menimpa penanda yang sudah ada."""
    await db.inventory_rolls.update_one(
        {"id": roll_id, "bs_nilai": {"$exists": False}},
        {"$set": {"bs_nilai": penanda_bs("makloon", ref={"type": "makloon_order", "id": mko_id, "seq": int(seq)}),
                  "updated_at": now_iso()}})


def _galat(status: int, kode: str, nomor: str = "", pesan: str = "") -> HTTPException:
    return HTTPException(status_code=status,
                         detail={"code": kode, "message": pesan or PESAN[kode].format(nomor=nomor)})


def _tolak(roll: Dict[str, Any], sumber: str) -> str:
    """Kode galat PERIKSA roll ("" = lolos): bukan stok / sisa habis → BARANG_BERUBAH; bukan BS → BUKAN_BS."""
    from services import gl_service as gl
    if roll.get("status") not in gl.OWNED_ROLL_STATUSES or float(roll.get("length_remaining") or 0) <= 0:
        return "BARANG_BERUBAH"
    if sumber == "manual" and roll.get("bs_hapus_id"):   # BSK-T10 — menunggu persetujuan hapus (nilai dipotret)
        return "BARANG_BERUBAH"
    if sumber != "kiloan" and _grade(roll.get("grade")) != GRADE_BS:
        return "BUKAN_BS"
    return ""


def _sudah_turun(roll: Dict[str, Any], sumber: str, did: str) -> bool:
    """Roll sudah bertanda `bs_nilai` dari dokumen/kejadian LAIN (turun mutu, makloon, karung) → bukan calon penurunan
    BS lagi (§6.2: "BS bernilai = … tanpa `bs_nilai`"), supaya nilai tidak diturunkan bertumpuk. Kecuali `kiloan` (roll
    jadi karung): sisa nilainya tetap diturunkan habis."""
    tanda = roll.get("bs_nilai") or {}
    return sumber != "kiloan" and bool(tanda) and tanda.get("doc_id") != did


def _hitung(roll: Dict[str, Any], pct: float) -> Optional[Dict[str, Any]]:
    """Hitungan turun mutu satu roll — None bila tidak ada yang diturunkan (nilai buku sudah ≤ target).
    Nilai buku = sisa × (`unit_cost` atau `base_unit_cost`), sama dengan `roll_service.roll_value_cents`."""
    from services import gl_service as gl
    qty = float(roll.get("length_remaining") or 0)
    uc_lama, base_lama = roll.get("unit_cost"), roll.get("base_unit_cost")
    sebelum = round(qty * float(uc_lama or base_lama or 0), 2)
    sesudah = round(sebelum * pct / 100.0, 2)
    selisih = round(sebelum - sesudah, 2)
    if qty <= 0 or selisih <= gl.EPS:
        return None
    return {"qty": qty, "unit": roll.get("unit") or "", "unit_cost_sebelum": uc_lama,
            "base_unit_cost_sebelum": base_lama, "nilai_sebelum": sebelum, "pct": float(pct),
            "nilai_sesudah": sesudah, "selisih": selisih, "unit_cost_sesudah": round(sesudah / qty, 6),
            "base_unit_cost_sesudah": round(float(base_lama or 0) * pct / 100.0, 6)}


# ── Langkah posting ──────────────────────────────────────────────────────────────────────────────────────────────────
async def _ambil(did: str) -> Optional[Dict[str, Any]]:
    return await db[COLL].find_one({"id": did}, {"_id": 0})


async def _tandai_gagal(did: str, pesan: str) -> None:
    await db[COLL].update_one({"id": did}, {"$set": {"gl_status": "failed", "gl_error": pesan[:300],
                                                     "gl_failed_at": now_iso(), "updated_at": now_iso()}})


async def _periksa_jurnal(doc: Dict[str, Any]) -> str:
    """PERIKSA jurnal (baris yang sama dengan poster) → "" bila lolos, selain itu teks galatnya."""
    from services import gl_service as gl
    try:
        await gl.preflight_entry(lines=gl.baris_bs_penurunan_mutu(doc["selisih"], doc["roll_no"]),
                                 entity_id=doc["entity_id"], date=doc["tanggal"], source_type=SOURCE_TYPE)
    except ValueError as exc:   # JournalValidationError / ClosedPeriodError
        return str(exc)[:300] or exc.__class__.__name__
    return ""


def _efek_tercatat(doc: Dict[str, Any], roll: Dict[str, Any]) -> bool:
    return bool(doc.get("efek_pada")) or (roll.get("bs_nilai") or {}).get("doc_id") == doc["id"]


async def _catat_jejak(doc: Dict[str, Any], roll: Dict[str, Any]) -> None:
    """Jejak HPP + penanda EFEK di dokumen (sekali; dipakai juga memulihkan proses yang mati sesudah tulisan roll)."""
    from services import roll_cost_history
    if not await db[roll_cost_history.COLLECTION].count_documents({"roll_id": doc["roll_id"], "ref_id": doc["id"]}):
        sebelum = {**roll, "unit_cost": doc["unit_cost_sebelum"], "base_unit_cost": doc["base_unit_cost_sebelum"],
                   "length_remaining": doc["qty"]}
        await roll_cost_history.record(sebelum, doc["unit_cost_sesudah"], ALASAN_JEJAK,
                                       actor=(doc.get("created_by") or {}).get("name") or "sistem", ref_type=COLL,
                                       ref_id=doc["id"], ref_number=(doc.get("ref") or {}).get("number") or "",
                                       note=doc.get("alasan") or "")
    await db[COLL].update_one({"id": doc["id"]}, {"$set": {"efek_pada": now_iso(), "updated_at": now_iso()}})


async def _efek(doc: Dict[str, Any], roll: Dict[str, Any]) -> bool:
    """EFEK: turunkan nilai roll bila nilainya masih persis nilai saat dihitung. False = roll sudah berubah."""
    tanda = penanda_bs("turun_mutu", ref=doc.get("ref"), doc_id=doc["id"])
    lain: Dict[str, Any] = {}
    if doc.get("tanpa_jurnal"):   # ADAPTASI P4 — jejak untuk keuangan (true-up)
        tanda["tanpa_jurnal"] = True
        lain = {"bs_nilai_turun_tanpa_jurnal": True, "bs_nilai_turun_tanpa_jurnal_pada": doc.get("tanggal") or ""}
    res = await db.inventory_rolls.update_one(
        {"id": doc["roll_id"], "unit_cost": doc["unit_cost_sebelum"],
         "base_unit_cost": doc["base_unit_cost_sebelum"], "length_remaining": doc["qty"]},
        {"$set": {"unit_cost": doc["unit_cost_sesudah"], "base_unit_cost": doc["base_unit_cost_sesudah"],
                  "bs_nilai": tanda, **lain, "updated_at": now_iso()}})
    if not res.modified_count:   # kalah CAS — kecuali panggilan bersamaan dengan id yang sama sudah menurunkannya
        kini = await db.inventory_rolls.find_one({"id": doc["roll_id"]}, {"_id": 0, "bs_nilai": 1}) or {}
        if (kini.get("bs_nilai") or {}).get("doc_id") != doc["id"]:
            return False
    await _catat_jejak(doc, roll)
    return True


async def _teruskan(doc: Dict[str, Any], *, ketat: bool, ulang: bool) -> Dict[str, Any]:
    """EFEK (bila roll belum turun oleh dokumen ini) → JURNAL → SELESAI. `ulang` = jalur Posting Gagal: gagal lagi
    melempar (penanda galat diperbarui)."""
    from services import gl_service as gl
    roll = await db.inventory_rolls.find_one({"id": doc["roll_id"]}, {"_id": 0}) or {}
    if not _efek_tercatat(doc, roll):
        if not await _efek(doc, roll):
            pesan = PESAN["BARANG_BERUBAH"].format(nomor=doc["roll_no"])
            if ketat and not ulang:   # belum ada efek: niat dicabut supaya tidak ada tulisan sebagian
                from services import doc_refs_service as _refs
                await _refs.safe_unlink_all("bs_penurunan_nilai", doc["id"])   # BSK — INV-REF-04
                await db[COLL].delete_one({"id": doc["id"], "status": "pending", "efek_pada": {"$exists": False}})
                raise _galat(409, "BARANG_BERUBAH", doc["roll_no"])
            await _tandai_gagal(doc["id"], pesan)
            if ulang:
                raise GagalTurun("BARANG_BERUBAH", pesan)
            return await _ambil(doc["id"]) or doc
    elif not doc.get("efek_pada"):
        await _catat_jejak(doc, roll)
    if doc.get("tanpa_jurnal"):   # ADAPTASI P4 — mode adaptasi: nilai turun, buku besar tidak disentuh
        await db[COLL].update_one({"id": doc["id"]}, {"$set": {
            "status": "done", "gl_status": "not_required", "gl_error": "", "catatan": CATATAN_TANPA_JURNAL,
            "updated_at": now_iso()}})
        return await _ambil(doc["id"]) or doc
    hasil = await gl.post_durable(
        COLL, doc["id"], lambda: gl.post_bs_penurunan_mutu(doc_id=doc["id"], entity_id=doc["entity_id"],
                                                           amount=doc["selisih"], label=doc["roll_no"],
                                                           date=doc["tanggal"]),
        source_type=SOURCE_TYPE, source_id=doc["id"], raise_on_fail=ulang)
    if hasil["gl_status"] in ("posted", "not_required"):
        await db[COLL].update_one({"id": doc["id"]}, {"$set": {"status": "done", "updated_at": now_iso()}})
    return await _ambil(doc["id"]) or doc


async def _hitung_ulang(doc: Dict[str, Any], roll: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Roll belum turun: hitung dari roll sekarang (persen dokumen). Tidak ada lagi yang diturunkan (terjual, bukan BS,
    sudah diturunkan kejadian lain — penanda `bs_nilai` dokumen lain —, sudah bernilai ≤ target) → dokumen ditutup
    tanpa jurnal (`not_required`), None."""
    calon = roll and not _tolak(roll, doc["sumber"]) and not _sudah_turun(roll, doc["sumber"], doc["id"])
    hitung = _hitung(roll, float(doc.get("pct") or 0)) if calon else None
    if hitung is None:
        await db[COLL].update_one({"id": doc["id"]}, {"$set": {
            "status": "done", "gl_status": "not_required", "gl_error": "", "selisih": 0.0,
            "catatan": CATATAN_TANPA_TURUN, "updated_at": now_iso()}})
        return None
    berubah = {k: v for k, v in hitung.items() if doc.get(k) != v}
    if berubah:
        await db[COLL].update_one({"id": doc["id"]}, {"$set": {**berubah, "updated_at": now_iso()}})
    return {**doc, **hitung}


async def ulang_penurunan(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Teruskan dokumen penurunan nilai dari langkah tercatat (panel Posting Gagal, kiriman ulang): roll belum turun →
    PERIKSA lagi lalu EFEK; kemudian JURNAL (idempoten per dokumen). Masih gagal → melempar."""
    doc = await _ambil(doc["id"])
    if not doc or doc.get("status") == "done":
        return
    roll = await db.inventory_rolls.find_one({"id": doc["roll_id"]}, {"_id": 0}) or {}
    if not _efek_tercatat(doc, roll):
        doc = await _hitung_ulang(doc, roll)
        if doc is None:
            return
        galat = "" if doc.get("tanpa_jurnal") else await _periksa_jurnal(doc)
        if galat:
            await _tandai_gagal(doc["id"], galat)
            raise GagalTurun(KODE_JURNAL, galat)
    await _teruskan(doc, ketat=False, ulang=True)


async def _kiriman_ulang(doc: Dict[str, Any], actor: Dict[str, Any], ketat: bool) -> Dict[str, Any]:
    """Kejadian yang sama dikirim ulang: dokumen selesai dikembalikan apa adanya; yang belum diteruskan."""
    if doc.get("status") != "done":
        try:
            await ulang_penurunan(doc, actor)
        except (RuntimeError, ValueError) as exc:   # GagalTurun, galat buku besar (ValueError), jurnal gagal
            if ketat:
                raise _galat(409, getattr(exc, "kode", KODE_JURNAL),
                             pesan=str(exc)[:300] or exc.__class__.__name__) from exc
    return await _ambil(doc["id"]) or doc


def _dokumen(did: str, roll: Dict[str, Any], hitung: Dict[str, Any], *, sumber: str, ref: Dict[str, Any],
             alasan: str, actor: Dict[str, Any], tanggal: str, tanpa_jurnal: bool = False) -> Dict[str, Any]:
    return {"id": did, "kunci": did, "entity_id": roll["owner_entity_id"], "roll_id": roll["id"],
            "roll_no": roll.get("roll_no") or roll["id"], "product_id": roll.get("product_id") or "", **hitung,
            "sumber": sumber, "ref": {"type": ref.get("type") or "", "id": str(ref["id"]),
                                      "number": ref.get("number") or ""},
            "alasan": alasan, "tanggal": tanggal, "status": "pending", "gl_status": "pending", "gl_error": "",
            "journal_entry_id": "", "created_by": {"id": actor.get("id") or "", "name": actor.get("name") or ""},
            "created_at": now_iso(), "updated_at": now_iso(), **({"tanpa_jurnal": True} if tanpa_jurnal else {})}


async def _tanpa_jurnal(entity_id: str, mode: Dict[str, bool]) -> bool:
    """G1-I (X1-17) — PT pemilik roll bermode adaptasi → turun nilai tanpa jurnal (A-1). Dibaca DI SINI untuk semua
    pintu (menu BS, ganti grade, karung, QC, PO, Ubah data roll). Pengaturan tak terbaca → 503, bukan diam-diam berjurnal.
    `mode` = hasil baca per PT selama satu panggilan."""
    from services import adaptasi_service
    if entity_id not in mode:
        mode[entity_id] = await adaptasi_service.penyesuaian_tanpa_jurnal(entity_id)
    return mode[entity_id]


async def periksa_jurnal(rolls: List[Dict[str, Any]], *, sumber: str, ref_id: str, pct: Optional[float] = None,
                         hari_ini: Optional[str] = None) -> None:
    """PERIKSA jurnal turun mutu TANPA menulis apa pun, untuk pemanggil yang mengubah roll lebih dulu (`bs_regrade`:
    grade/konsumsi terjadi sebelum `turunkan_nilai`). Hitungan sama dengan `turunkan_nilai`: roll yang dokumen
    kejadiannya sudah ada, bertanda `bs_nilai` kejadian lain, atau bernilai ≤ target dilewati. Grade tidak diperiksa
    (roll baru menjadi BS sesudah ini). Galat → 409 `PERIODE_ATAU_AKUN`."""
    tanggal = (hari_ini or "")[:10] or tanggal_buku()
    persen: Dict[str, float] = {}
    mode: Dict[str, bool] = {}
    for roll in rolls:
        did = id_penurunan(roll["id"], sumber, str(ref_id))
        if await _ambil(did) or _sudah_turun(roll, sumber, did):
            continue
        eid = roll.get("owner_entity_id") or ""
        if await _tanpa_jurnal(eid, mode):
            continue
        if pct is None and eid not in persen:
            persen[eid] = await nilai_sisa_pct(eid, tanggal)
        hitung = _hitung(roll, float(pct) if pct is not None else persen[eid])
        if hitung is None:
            continue
        galat = await _periksa_jurnal({"selisih": hitung["selisih"], "roll_no": roll.get("roll_no") or roll["id"],
                                       "entity_id": eid, "tanggal": tanggal})
        if galat:
            raise _galat(409, KODE_JURNAL, pesan=galat)


async def turunkan_nilai(roll_ids: List[str], *, sumber: str, ref: Dict[str, Any], actor: Dict[str, Any],
                         alasan: str = "", pct: Optional[float] = None, ketat: bool = True, cek_akses: bool = True,
                         hari_ini: Optional[str] = None) -> List[Dict[str, Any]]:
    """Pintu turun mutu (lihat docstring modul). `ref` = `{type, id, number}` kejadian (id wajib). `pct` None =
    `nilai_sisa_pct(PT roll, hari_ini)`. → dokumen `bs_penurunan_nilai` per roll yang nilainya > target (urutan
    `roll_ids`); roll bernilai ≤ target atau bertanda `bs_nilai` lain dilewati tanpa dokumen. `hari_ini` None =
    `tanggal_buku()`. `cek_akses=False` (kait): PT roll tidak dicocokkan dengan PT aktor. PT roll bermode adaptasi →
    tanpa jurnal (`_tanpa_jurnal`; lihat docstring modul)."""
    from entity_scope import allowed_entities_for
    if sumber not in SUMBER:
        raise ValueError(f"sumber turun mutu tidak dikenal: {sumber}")
    if not (ref or {}).get("id"):
        raise ValueError("ref.id (kejadian turun mutu) wajib diisi")
    if pct is not None and not 0 <= float(pct) <= 100:
        raise ValueError("pct harus 0–100")
    actor = actor or {}
    tanggal = (hari_ini or "")[:10] or tanggal_buku()
    boleh = set(await allowed_entities_for(actor)) if cek_akses else None

    def _boleh(eid: Any) -> bool:
        return boleh is None or eid in boleh
    persen: Dict[str, float] = {}
    mode: Dict[str, bool] = {}
    rencana: List[tuple] = []
    # ── PERIKSA semua roll dulu: mode ketat menolak sebelum ada tulisan apa pun ──
    for rid in dict.fromkeys(roll_ids):
        did = id_penurunan(rid, sumber, str(ref["id"]))
        lama = await _ambil(did)
        if lama and _boleh(lama.get("entity_id")):
            rencana.append(("lama", lama))
            continue
        roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})
        if lama or not roll or not _boleh(roll.get("owner_entity_id")):
            if ketat:
                raise _galat(404, "ROLL_TIDAK_DITEMUKAN")
            continue
        kode = _tolak(roll, sumber)
        if kode:
            if ketat:
                raise _galat(409, kode, roll.get("roll_no") or rid)
            continue
        if _sudah_turun(roll, sumber, did):   # sudah diturunkan/dinilai 0 oleh kejadian lain → seperti nilai ≤ target
            continue
        eid = roll["owner_entity_id"]
        if pct is None and eid not in persen:
            persen[eid] = await nilai_sisa_pct(eid, tanggal)
        hitung = _hitung(roll, float(pct) if pct is not None else persen[eid])
        if hitung is None:
            continue
        tanpa_jurnal = await _tanpa_jurnal(eid, mode)
        doc = _dokumen(did, roll, hitung, sumber=sumber, ref=ref, alasan=alasan, actor=actor, tanggal=tanggal,
                       tanpa_jurnal=tanpa_jurnal)
        galat = "" if tanpa_jurnal else await _periksa_jurnal(doc)
        if galat:
            if ketat:
                raise _galat(409, KODE_JURNAL, pesan=galat)
            doc.update(gl_status="failed", gl_error=galat, gl_failed_at=now_iso())
        rencana.append(("baru", doc))
    # ── NIAT → EFEK → JURNAL → SELESAI per roll ──
    out: List[Dict[str, Any]] = []
    for jenis, doc in rencana:
        if jenis == "baru":
            res = await db[COLL].update_one({"id": doc["id"]},
                                            {"$setOnInsert": {k: v for k, v in doc.items() if k != "id"}}, upsert=True)
            if res.upserted_id is not None:
                out.append(await _ambil(doc["id"]) if doc["gl_status"] == "failed"   # kait: tercatat gagal, roll utuh
                           else await _teruskan(doc, ketat=ketat, ulang=False))
                continue
            doc = await _ambil(doc["id"]) or doc   # dicatat panggilan bersamaan dengan kejadian yang sama
        out.append(await _kiriman_ulang(doc, actor, ketat))
    return out
