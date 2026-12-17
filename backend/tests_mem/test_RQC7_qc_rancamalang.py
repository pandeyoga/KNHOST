"""RQC-T7 — QC Rancamalang lewat SPK QC retur: gerbang area QC, isian usulan nasib & penyebab, tutup SPK tanpa mengubah
status retur.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.3 (`qc_done`), §5.5(6), §6.1
`qc2_summary`, §12 (`BELUM_TIBA_DI_QC`, `ROLL_TIDAK_KEMBALI`), §14 P7. Dunia uji `pembantu_rqc.dunia_rqc` (ent_ksc,
sakelar `returns.alur_dua_tahap` nyala; GDJ = gudang simpan, RCM = Gedung Retur Rancamalang ber-peran area QC).

Keadaan bersambung:
  * `retur_r1` (U1 → U2 → U3): retur R1 (utuh 100 yd) disetujui, SPK lahir otomatis dan ditugaskan, R1 diambil sales.
  * `retur_r2` (U4 → U7 → U9): retur R2 (dipotong, perkiraan 50 yd) disetujui, diambil sales, diterima langsung di RCM;
    uang BELUM diproses (P7: QC boleh mendahului Finance).
  * `retur_b` (U6 → U12): retur B1 + B2 dunia pertama, B2 diputus Diskon, B1 diterima di RCM; U12 menerbitkan SPK kedua
    sesudah SPK pertama diputus.
  * U5 (dunia kedua: R1 + R2), U8 (retur lama RX), U10/U11 (dunia ketiga: B1 hilang / B2 Diskon) berdiri sendiri.
  * Isian MD Quality (warna/handfeel) retur qc2 kena gerbang yang sama: U1 (belum tiba), U3 (sudah tiba → boleh), U6
    (Diskon), U9 (nasib berjalan); retur lama tetap bebas (U8).

Hitung tangan:
  U5  roll ditunggu = {R1, R2}; R2 ditandai hilang → roll wajib diperiksa = {R1} → `rolls_done` 1; tahap barang
      R1 `qc_done`, R2 `lost` (akhir, diabaikan) → `qc_done`; hitungan {qc_done: 1, lost: 1}.
  U6  roll klaim {B1, B2}, B2 diputus Diskon → roll ditunggu {B1} → `rolls_done` 1.
  U10 roll ditunggu {B1}, B1 hilang → roll wajib ∅, tidak ada baris ber-grade → SPK `closed`, `rolls_done` 0.
  U11 roll klaim {B2}, B2 Diskon → roll ditunggu ∅ → SPK (masih draf) `closed`, `rolls_done` 0, tahap `not_returning`.
  U12 SPK kedua menunjuk baris kosong → B1 (di RCM) kembali `at_qc`.
"""
from typing import Any, Dict

import pytest

from pembantu_rqc import (KSC, ambil, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, pindai, proses_uang, setujui,
                          tandai_hilang, vdi)
from pembantu_rqc_qc import baris_spk, isi_baris, retur_lama_disetujui, spk_retur, tugaskan, tutup_spk

BELUM_TIBA = "Roll {roll} belum tiba di area QC Rancamalang."
TIDAK_KEMBALI = "Roll {roll} diputus Diskon — barangnya tidak kembali, tidak di-QC."
STOK_B = {"grade": "B", "actual_qty": 100, "fate": "stok", "cause": "pemasok"}
POTONG = {"grade": "A", "actual_qty": 48, "fate": "potong", "cause": "pemasok"}
RENTANG_WAJIB = "Usulan Potong bagian cacat butuh rentang cacat dari–sampai (yard)."
TEMUAN_WAJIB = ("Penyebab Kesalahan pelanggan wajib disertai catatan temuan (minimal 5 huruf) — dicatat di kartu "
                "pelanggan.")
#: isian MD Quality (warna/handfeel) satu baris
MDQ = {"part": "md_quality", "color_result": "sesuai", "handfeel_result": "sesuai"}
TANPA_ROLL = ("Tidak ada roll retur yang ditunggu di Rancamalang (diputus Diskon, hilang, dikembalikan ke pelanggan, "
              "atau retur ditolak/dibatalkan).")


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # tulisan baris SPK & `_apply` memakai `array_filters` (tidak didukung mongomock)
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


async def retur(db, rid: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": rid}, {"_id": 0})


def galat(r, kode: str, pesan: str) -> None:
    assert r.status_code == 409 and r.json()["detail"] == {"code": kode, "message": pesan}, r.text


def galat_400(r, pesan: str) -> None:
    assert r.status_code == 400 and r.json()["detail"] == pesan, r.text


@pytest.fixture(scope="module")
async def retur_r1(klien, h_sales, kepala_admin, dunia):
    """Retur R1 (utuh 100 yd) disetujui — SPK QC retur lahir otomatis lalu ditugaskan — R1 diambil sales."""
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "R1"}])
    await setujui(klien, kepala_admin, ret["id"])
    spk = await tugaskan(klien, kepala_admin, (await spk_retur(ret["id"]))["id"])
    await ambil(klien, h_sales, ret["id"], dunia["rolls"]["R1"]["roll_no"])
    return {"id": ret["id"], "spk": spk["id"]}


@pytest.fixture(scope="module")
async def retur_r2(klien, h_sales, kepala_admin, dunia):
    """Retur R2 (dipotong, perkiraan 50 yd) disetujui, diambil sales, diterima langsung di RCM; uang belum diproses."""
    r2 = dunia["rolls"]["R2"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "R2", "cut": True, "est": 50}])
    await setujui(klien, kepala_admin, ret["id"])
    spk = await tugaskan(klien, kepala_admin, (await spk_retur(ret["id"]))["id"])
    await ambil(klien, h_sales, ret["id"], r2["roll_no"])
    await pindai(klien, kepala_admin, ret["id"], "received", r2["roll_no"], dunia["rcm"])
    return {"id": ret["id"], "spk": spk["id"]}


# ═══ U1 — roll masih dibawa pemegang → baris SPK tidak bisa diisi (carry Task 3: `with_holder` bukan siap QC) ═══════
async def test_RQC7_U1_belum_tiba_ditolak(klien, kepala_admin, db, dunia, retur_r1):
    r1 = dunia["rolls"]["R1"]
    assert (await retur(db, retur_r1["id"]))["roll_locations"][r1["id"]]["stage"] == "with_holder"
    r = await isi_baris(klien, kepala_admin, retur_r1["spk"], r1["id"], **STOK_B)
    galat(r, "BELUM_TIBA_DI_QC", BELUM_TIBA.format(roll=r1["roll_no"]))
    r = await isi_baris(klien, kepala_admin, retur_r1["spk"], r1["id"], **MDQ)   # MD Quality: gerbang yang sama
    galat(r, "BELUM_TIBA_DI_QC", BELUM_TIBA.format(roll=r1["roll_no"]))
    doc = await retur(db, retur_r1["id"])
    assert doc["status"] == "approved", doc["status"]   # tanpa `mark_inspecting`
    ln = await baris_spk(retur_r1["spk"], r1["id"])
    assert not ln["grade_after"] and not ln["inspected_at"] and "qc2" not in ln, ln


# ═══ U2 — diterima di gudang terdekat (bukan area QC) → tetap ditolak ═══════════════════════════════════════════════
async def test_RQC7_U2_di_gudang_terdekat_ditolak(klien, kepala_admin, db, dunia, retur_r1):
    r1 = dunia["rolls"]["R1"]
    await pindai(klien, kepala_admin, retur_r1["id"], "received", r1["roll_no"], dunia["gdj"])
    loc = (await retur(db, retur_r1["id"]))["roll_locations"][r1["id"]]
    assert (loc["stage"], loc["is_qc_area"]) == ("received", False), loc
    r = await isi_baris(klien, kepala_admin, retur_r1["spk"], r1["id"], **STOK_B)
    galat(r, "BELUM_TIBA_DI_QC", BELUM_TIBA.format(roll=r1["roll_no"]))
    assert (await retur(db, retur_r1["id"]))["status"] == "approved"
    assert not (await baris_spk(retur_r1["spk"], r1["id"]))["grade_after"]


# ═══ U3 — R1 tiba di RCM sesudah Finance (credit_settled) → baris terisi, status tetap, tahap `qc_done` ══════════════
async def test_RQC7_U3_isi_baris_qc2(klien, kepala_admin, db, dunia, retur_r1):
    r1 = dunia["rolls"]["R1"]
    r = await proses_uang(klien, kepala_admin, retur_r1["id"], {r1["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    await pindai(klien, kepala_admin, retur_r1["id"], "dispatched", r1["roll_no"], dunia["gdj"],
                 to_warehouse_id=dunia["rcm"])
    r = await isi_baris(klien, kepala_admin, retur_r1["spk"], r1["id"], **STOK_B)   # masih dalam kiriman
    galat(r, "BELUM_TIBA_DI_QC", BELUM_TIBA.format(roll=r1["roll_no"]))
    await pindai(klien, kepala_admin, retur_r1["id"], "arrived", r1["roll_no"], dunia["rcm"])
    awal = await retur(db, retur_r1["id"])
    assert (awal["status"], awal["goods_stage"]) == ("credit_settled", "at_qc"), awal
    r = await isi_baris(klien, kepala_admin, retur_r1["spk"], r1["id"], **STOK_B)
    assert r.status_code == 200, r.text
    ln = await baris_spk(retur_r1["spk"], r1["id"])
    assert (ln["grade_after"], ln["actual_qty"]) == ("B", 100), ln
    assert ln["qc2"] == {"fate": "stok", "grade": "B", "cut_from": None, "cut_to": None, "cut_treatment": "",
                         "cause": "pemasok", "finding": ""}, ln["qc2"]
    r = await isi_baris(klien, kepala_admin, retur_r1["spk"], r1["id"], **MDQ)   # roll sudah di area QC → boleh
    assert r.status_code == 200, r.text
    assert (await baris_spk(retur_r1["spk"], r1["id"]))["color_result"] == "sesuai"
    doc = await retur(db, retur_r1["id"])
    assert doc["status"] == "credit_settled" and doc["status_history"] == awal["status_history"], doc["status"]
    assert (doc["goods_stage"], doc["goods_counts"]) == ("qc_done", {"qc_done": 1}), doc["goods_counts"]
    assert "qc2_summary" not in doc   # ringkasan baru ditulis saat SPK ditutup
    assert await vdi().inv_rqc_01(db) == []


# ═══ U4 — usulan potong wajib rentang 0 ≤ dari < sampai ≤ qty aktual + perlakuan ═════════════════════════════════════
async def test_RQC7_U4_potong_butuh_rentang(klien, kepala_admin, db, dunia, retur_r2):
    r2 = dunia["rolls"]["R2"]
    spk = retur_r2["spk"]
    galat_400(await isi_baris(klien, kepala_admin, spk, r2["id"], **POTONG), RENTANG_WAJIB)
    galat_400(await isi_baris(klien, kepala_admin, spk, r2["id"], **POTONG, cut_from=40, cut_to=50, cut_treatment="bs"),
              "Rentang cacat harus 0 ≤ dari < sampai ≤ panjang aktual (48).")
    galat_400(await isi_baris(klien, kepala_admin, spk, r2["id"], **POTONG, cut_from=48, cut_to=40, cut_treatment="bs"),
              "Rentang cacat harus 0 ≤ dari < sampai ≤ panjang aktual (48).")
    galat_400(await isi_baris(klien, kepala_admin, spk, r2["id"], **POTONG, cut_from=40, cut_to=48),
              "Pilih perlakuan potongan cacat: Potongan jadi BS atau Potongan dibuang.")
    assert not (await baris_spk(spk, r2["id"]))["grade_after"]   # galat → baris tidak tersentuh
    r = await isi_baris(klien, kepala_admin, spk, r2["id"], **POTONG, cut_from=40, cut_to=48, cut_treatment="bs")
    assert r.status_code == 200, r.text
    ln = await baris_spk(spk, r2["id"])
    assert (ln["grade_after"], ln["actual_qty"]) == ("A", 48), ln
    assert ln["qc2"] == {"fate": "potong", "grade": "A", "cut_from": 40, "cut_to": 48, "cut_treatment": "bs",
                         "cause": "pemasok", "finding": ""}, ln["qc2"]
    doc = await retur(db, retur_r2["id"])
    assert (doc["status"], doc["goods_stage"]) == ("approved", "qc_done"), doc   # P7: QC sebelum Finance, status tetap


# ═══ U5 — roll hilang tidak ditunggu SPK; tutup SPK → ringkasan, status tetap ══════════════════════════════════════
async def test_RQC7_U5_tutup_spk_tanpa_roll_hilang(klien, sesi, kepala_admin, db):
    d2 = await dunia_rqc(db)
    r1, r2 = d2["rolls"]["R1"], d2["rolls"]["R2"]
    h2 = await sesi(d2["sales"])
    [ret] = await buat_qc2(klien, h2, d2, [{"kode": "R1"}, {"kode": "R2", "cut": True, "est": 50}])
    rid = ret["id"]
    await setujui(klien, kepala_admin, rid)
    spk = await tugaskan(klien, kepala_admin, (await spk_retur(rid))["id"])
    await ambil(klien, h2, rid, [r1["roll_no"], r2["roll_no"]], holder_type="ekspedisi", holder_name="JNE")
    await pindai(klien, kepala_admin, rid, "received", r1["roll_no"], d2["rcm"])
    r = await proses_uang(klien, kepala_admin, rid, {r1["id"]: "store_credit", r2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    r = await isi_baris(klien, kepala_admin, spk["id"], r1["id"], **STOK_B)
    assert r.status_code == 200, r.text
    r = await tutup_spk(klien, kepala_admin, spk["id"])   # R2 masih dibawa ekspedisi → masih ditunggu
    assert r.status_code == 400 and r2["roll_no"] in r.json()["detail"], r.text
    r = await tandai_hilang(klien, kepala_admin, rid, r2["id"])
    assert r.status_code == 200, r.text
    galat(await isi_baris(klien, kepala_admin, spk["id"], r2["id"], **STOK_B), "BELUM_TIBA_DI_QC",
          BELUM_TIBA.format(roll=r2["roll_no"]))
    awal = await retur(db, rid)
    r = await tutup_spk(klien, kepala_admin, spk["id"])
    assert r.status_code == 200, r.text
    tutup = await spk_retur(rid)
    assert tutup["status"] == "done" and not tutup.get("return_writeback_error"), tutup
    doc = await retur(db, rid)
    assert doc["status"] == "credit_settled" and doc["status_history"] == awal["status_history"], doc["status"]
    assert doc["qc2_summary"] == {"inspection_number": tutup["number"], "rolls_done": 1, "at": tutup["finished_at"]}
    assert (doc["goods_stage"], doc["goods_counts"]) == ("qc_done", {"qc_done": 1, "lost": 1}), doc["goods_counts"]
    assert not any(it.get("inspection") for it in doc["items"]), doc["items"]   # bukan `complete_inspection_from_spk`
    assert await vdi().inv_rqc_01(db) == []


async def diskon(db, rid: str, roll_id: str) -> None:
    """Penyelesaian memutus roll ini "Diskon" (barang tetap di pelanggan; pola test_RQC4_U9) + tahap barang."""
    from services import return_qc2_flow as qflow
    await db.sales_returns.update_one({"id": rid}, {"$set": {f"roll_outcomes.{roll_id}": {
        "settlement_id": "rst_uji", "seq": 1, "outcome": "discount", "outcome_label": "Diskon",
        "credit_amount": 100_000, "qty_stock": 0.0, "qty_cut": 0.0, "qty_back": 0.0, "back_pending": False}}})
    await qflow.refresh_goods_stage(rid)


@pytest.fixture(scope="module")
async def retur_b(klien, h_sales, kepala_admin, db, dunia):
    """Retur B1 + B2 disetujui (SPK ditugaskan), B2 diputus Diskon, B1 diambil sales lalu diterima di RCM."""
    b1 = dunia["rolls"]["B1"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "B1"}, {"kode": "B2"}])
    rid = ret["id"]
    await setujui(klien, kepala_admin, rid)
    spk = await tugaskan(klien, kepala_admin, (await spk_retur(rid))["id"])
    await diskon(db, rid, dunia["rolls"]["B2"]["id"])
    await ambil(klien, h_sales, rid, b1["roll_no"])
    await pindai(klien, kepala_admin, rid, "received", b1["roll_no"], dunia["rcm"])
    return {"id": rid, "spk": spk["id"]}


# ═══ U6 — roll diputus Diskon: baris ditolak, SPK tidak menuntutnya ════════════════════════════════════════════════
async def test_RQC7_U6_roll_diskon_dikecualikan(klien, kepala_admin, db, dunia, retur_b):
    b1, b2 = dunia["rolls"]["B1"], dunia["rolls"]["B2"]
    rid, spk = retur_b["id"], retur_b["spk"]
    galat(await isi_baris(klien, kepala_admin, spk, b2["id"], grade="A", actual_qty=10, fate="stok",
                          cause="tidak_cacat"), "ROLL_TIDAK_KEMBALI", TIDAK_KEMBALI.format(roll=b2["roll_no"]))
    galat(await isi_baris(klien, kepala_admin, spk, b2["id"], **MDQ), "ROLL_TIDAK_KEMBALI",
          TIDAK_KEMBALI.format(roll=b2["roll_no"]))
    r = await isi_baris(klien, kepala_admin, spk, b1["id"], grade="A", actual_qty=10, fate="stok",
                        cause="tidak_cacat")
    assert r.status_code == 200, r.text
    r = await tutup_spk(klien, kepala_admin, spk)
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert doc["status"] == "approved" and doc["qc2_summary"]["rolls_done"] == 1, doc.get("qc2_summary")
    assert (doc["goods_stage"], doc["goods_counts"]) == ("qc_done", {"qc_done": 1}), doc["goods_counts"]
    assert not (await baris_spk(spk, b2["id"]))["grade_after"]
    assert await vdi().inv_rqc_01(db) == []


# ═══ U7 — penyebab wajib; "Kesalahan pelanggan" wajib catatan temuan ≥ 5 huruf ═════════════════════════════════════
async def test_RQC7_U7_pelanggan_butuh_temuan(klien, kepala_admin, dunia, retur_r2):
    r2 = dunia["rolls"]["R2"]
    spk = retur_r2["spk"]
    dasar = {"grade": "B", "actual_qty": 48, "fate": "stok"}
    galat_400(await isi_baris(klien, kepala_admin, spk, r2["id"], **dasar),
              "Pilih penyebab: Cacat dari pemasok, Cacat dari makloon, Kesalahan pelanggan, Rusak di pengiriman, "
              "Tidak cacat, atau Belum diketahui.")
    galat_400(await isi_baris(klien, kepala_admin, spk, r2["id"], **{**dasar, "fate": "jual"}, cause="pemasok"),
              "Pilih usulan nasib barang: Masuk stok, Potong bagian cacat, atau Dibuang.")
    galat_400(await isi_baris(klien, kepala_admin, spk, r2["id"], **dasar, cause="pelanggan"), TEMUAN_WAJIB)
    galat_400(await isi_baris(klien, kepala_admin, spk, r2["id"], **dasar, cause="pelanggan", finding=" noda "),
              TEMUAN_WAJIB)
    ln = await baris_spk(spk, r2["id"])
    assert ln["qc2"]["cause"] == "pemasok", ln["qc2"]   # galat → isian U4 tetap
    r = await isi_baris(klien, kepala_admin, spk, r2["id"], **dasar, cause="pelanggan",
                        finding="  Noda tinta pulpen di 3 titik  ")
    assert r.status_code == 200, r.text
    qc2 = (await baris_spk(spk, r2["id"]))["qc2"]
    assert (qc2["fate"], qc2["grade"], qc2["cut_from"], qc2["cause"], qc2["finding"]) == (
        "stok", "B", None, "pelanggan", "Noda tinta pulpen di 3 titik"), qc2


# ═══ U8 — retur lama: SPK tetap jalur lama (inspecting → inspected lewat `complete_inspection_from_spk`) ════════════
async def test_RQC7_U8_retur_lama_tetap(klien, kepala_admin, db, dunia):
    rx = dunia["rolls"]["RX"]
    sr = await retur_lama_disetujui(db, dunia)
    r = await klien.post(f"/api/sales-returns/{sr}/spk", headers=kepala_admin)
    assert r.status_code == 200, r.text
    spk = await tugaskan(klien, kepala_admin, (await spk_retur(sr))["id"])
    # roll di GDJ (bukan area QC) tetap boleh diperiksa; isian qc2 diabaikan
    r = await isi_baris(klien, kepala_admin, spk["id"], rx["id"], grade="A", actual_qty=50, fate="buang",
                        cause="pelanggan")
    assert r.status_code == 200, r.text
    assert "qc2" not in await baris_spk(spk["id"], rx["id"])
    assert (await retur(db, sr))["status"] == "inspecting"   # `mark_inspecting` jalur lama
    r = await isi_baris(klien, kepala_admin, spk["id"], rx["id"], **MDQ)   # MD Quality retur lama: tanpa gerbang qc2
    assert r.status_code == 200, r.text
    r = await tutup_spk(klien, kepala_admin, spk["id"])
    assert r.status_code == 200, r.text
    doc = await retur(db, sr)
    assert doc["status"] == "inspected", doc["status"]
    assert doc["items"][0]["inspection"]["roll_results"][rx["id"]]["grade"] == "A", doc["items"][0]["inspection"]
    assert not any(k in doc for k in ("qc2_summary", "goods_stage", "flow")), sorted(doc)


# ═══ U9 — nasib sudah diterapkan/berjalan → baris SPK roll itu terkunci ═══════════════════════════════════════════
async def test_RQC7_U9_baris_terkunci_sesudah_nasib(klien, kepala_admin, db, dunia, retur_r2):
    from services import return_qc2_flow as qflow
    r2 = dunia["rolls"]["R2"]
    fid = f"{retur_r2['id']}:{r2['id']}"
    await db.return_roll_fates.insert_one({"id": fid, "return_id": retur_r2["id"], "roll_id": r2["id"],
                                           "fate": "potong", "status": "pending"})
    try:
        pesan = f"Nasib roll {r2['roll_no']} sudah diterapkan (Potong bagian cacat)."
        r = await isi_baris(klien, kepala_admin, retur_r2["spk"], r2["id"], **{**STOK_B, "actual_qty": 48})
        galat(r, "NASIB_SUDAH_DITERAPKAN", pesan)
        galat(await isi_baris(klien, kepala_admin, retur_r2["spk"], r2["id"], **MDQ), "NASIB_SUDAH_DITERAPKAN", pesan)
    finally:
        await db.return_roll_fates.delete_one({"id": fid})
        await qflow.refresh_goods_stage(retur_r2["id"])


@pytest.fixture(scope="module")
async def dunia3(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


# ═══ U10 — semua roll hilang sesudah nota kredit → SPK ditutup "QC tidak diperlukan" (review focus #3) ═════════════
async def test_RQC7_U10_semua_roll_hilang_spk_ditutup(klien, sesi, kepala_admin, db, dunia3):
    b1 = dunia3["rolls"]["B1"]
    h3 = await sesi(dunia3["sales"])
    [ret] = await buat_qc2(klien, h3, dunia3, [{"kode": "B1"}])
    rid = ret["id"]
    await setujui(klien, kepala_admin, rid)
    spk = await tugaskan(klien, kepala_admin, (await spk_retur(rid))["id"])
    await ambil(klien, h3, rid, b1["roll_no"], holder_type="ekspedisi", holder_name="JNE")
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    r = await tutup_spk(klien, kepala_admin, spk["id"])   # B1 masih ditunggu → belum bisa ditutup
    assert r.status_code == 400 and "Belum ada satu baris pun" in r.json()["detail"], r.text
    r = await tandai_hilang(klien, kepala_admin, rid, b1["id"])
    assert r.status_code == 200, r.text
    awal = await retur(db, rid)
    r = await tutup_spk(klien, kepala_admin, spk["id"])
    assert r.status_code == 200, r.text
    tutup = await spk_retur(rid)
    assert (tutup["status"], tutup["closed_reason"], tutup["decision"]) == ("closed", TANPA_ROLL, ""), tutup
    doc = await retur(db, rid)
    assert doc["status"] == "credit_settled" and doc["status_history"] == awal["status_history"], doc["status"]
    assert doc["qc2_summary"] == {"inspection_number": tutup["number"], "rolls_done": 0, "at": tutup["closed_at"]}
    assert (doc["goods_stage"], doc["goods_counts"]) == ("lost", {"lost": 1}), doc["goods_counts"]
    assert await vdi().inv_rqc_01(db) == []


# ═══ U11 — semua roll diputus Diskon → SPK (masih draf) ditutup "QC tidak diperlukan" ══════════════════════════════
async def test_RQC7_U11_semua_roll_diskon_spk_ditutup(klien, sesi, kepala_admin, db, dunia3):
    b2 = dunia3["rolls"]["B2"]
    [ret] = await buat_qc2(klien, await sesi(dunia3["sales"]), dunia3, [{"kode": "B2"}])
    rid = ret["id"]
    await setujui(klien, kepala_admin, rid)
    await diskon(db, rid, b2["id"])
    spk = await spk_retur(rid)
    assert spk["status"] == "draft", spk["status"]   # belum ditugaskan: tidak perlu ditugaskan hanya untuk ditutup
    r = await tutup_spk(klien, kepala_admin, spk["id"])
    assert r.status_code == 200, r.text
    tutup = await spk_retur(rid)
    assert (tutup["status"], tutup["closed_reason"]) == ("closed", TANPA_ROLL), tutup
    doc = await retur(db, rid)
    assert doc["status"] == "approved", doc["status"]
    assert doc["qc2_summary"] == {"inspection_number": tutup["number"], "rolls_done": 0, "at": tutup["closed_at"]}
    assert doc["goods_stage"] == "not_returning", doc["goods_stage"]
    assert await vdi().inv_rqc_01(db) == []


# ═══ U12 — SPK kedua untuk retur qc2 memindah `inspection_id` → tahap barang dihitung ulang (INV-RQC-01) ═══════════
async def test_RQC7_U12_spk_kedua_tahap_barang(klien, kepala_admin, db, dunia, retur_b):
    rid = retur_b["id"]
    assert (await retur(db, rid))["goods_stage"] == "qc_done"   # SPK pertama (U6): B1 ber-grade
    r = await klien.post(f"/api/sales-returns/{rid}/spk", headers=kepala_admin)
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert doc["inspection_id"] not in ("", retur_b["spk"]), doc["inspection_id"]
    assert (doc["goods_stage"], doc["goods_counts"]) == ("at_qc", {"at_qc": 1}), doc["goods_counts"]
    assert await vdi().inv_rqc_01(db) == []
