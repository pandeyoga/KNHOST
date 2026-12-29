"""BSK-T4 — Turunkan ke BS (regrading di gudang) dan jalur grade lain (spec
`docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §7.2, §12, §14; R5, R15; standar posting
`docs/blueprint/02_STANDAR.md` §1).

Roll fixture lewat `pembantu_bsk.roll` (PT seed `ent_ksc`). "Hari ini" layar = `pembantu_bsk.HARI` (disuntik lewat
`hari_ini`). Jalur kait (pintu grade, QC kedatangan) membukukan pada `tanggal_buku()`: uji periodenya menutup bulan
`tanggal_buku()`, bukan bulan tetap. Persen nilai sisa (`inventory.bs_nilai_sisa_pct`) = bawaan 0 di semua uji.
Angka harapan dihitung tangan di komentar tiap uji.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from pembantu import AKTOR_UJI
from pembantu_bsk import HARI, PERIODE, gudang, produk, roll, uid

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
PANEL = "/api/finance/posting-failures"
ALASAN = "Belang warna parah di tengah roll"


async def _jenis(db) -> str:
    return await produk(db, "BS Kiloan BSK4", base_unit="kg", grade="BS", bs_kiloan=True)


async def _turun(**kw):
    from services import bs_regrade
    kw.setdefault("alasan", ALASAN)
    kw.setdefault("actor", AKTOR_UJI)
    kw.setdefault("hari_ini", HARI)
    return await bs_regrade.turunkan_ke_bs(**kw)


async def _jurnal(db, did: str) -> list:
    return await db.journal_entries.find({"source_type": "bs_penurunan_mutu", "source_id": did,
                                          "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


def _baris(je) -> set:
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in je["lines"]}


async def _roll(db, rid: str) -> dict:
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def _bpn(db, **q) -> list:
    return await db.bs_penurunan_nilai.find(q, {"_id": 0}).to_list(50)


async def _tanpa_tulisan(db, rolls, kunci: str) -> None:
    """Tidak ada tulisan apa pun: roll utuh (grade, status, nilai), tanpa dokumen penurunan, mutasi, atau karung."""
    for x in rolls:
        rr = await _roll(db, x["id"])
        assert (rr["grade"], rr["status"], rr["unit_cost"], rr["length_remaining"]) == (
            x["grade"], x["status"], x["unit_cost"], x["length_remaining"]), rr
        assert not rr.get("grade_history") and "bs_jadi_karung" not in rr and "bs_nilai" not in rr
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": {"$in": [x["id"] for x in rolls]}}) == 0
    assert await db.inventory_movements.count_documents({"id": {"$regex": f"^mov_bsk_{kunci}_"}}) == 0
    assert await db.inventory_rolls.count_documents({"id": {"$regex": f"^krg_{kunci}_"}}) == 0


# ═══ U1 — hasil "tetap roll BS" ══════════════════════════════════════════════════════════════════════════════════════
async def test_BSK4_U1_jadi_roll_bs(db):
    from services import bs_nilai
    r = await roll(db, KSC, "A", 100, 20_000.0)
    kunci = uid("k")
    h = await _turun(roll_ids=[r["id"]], hasil="roll", kunci=kunci)
    rr = await _roll(db, r["id"])
    assert (rr["grade"], rr["status"]) == ("BS", "available")
    g = rr["grade_history"][-1]
    assert (g["source"], g["reason"], g["grade_before"], g["grade_after"]) == ("regrade_bs", ALASAN, "A", "BS")
    # Nilai buku 100 × 20.000 = 2.000.000; persen sisa bawaan 0 → sesudah 0, selisih 2.000.000.
    (d,) = h["penurunan"]
    assert d["id"] == bs_nilai.id_penurunan(r["id"], "regrade", kunci)
    assert (d["sumber"], d["selisih"], d["status"], d["gl_status"]) == ("regrade", 2_000_000.0, "done", "posted")
    assert (d["ref"]["type"], d["ref"]["id"], d["alasan"]) == ("bs_regrade", kunci, ALASAN)
    (je,) = await _jurnal(db, d["id"])
    assert je["date"] == HARI and je["entity_id"] == KSC
    assert _baris(je) == {("5-9600", 2_000_000.0, 0.0), ("1-1300", 0.0, 2_000_000.0)}
    assert (rr["unit_cost"], rr["base_unit_cost"], rr["length_remaining"]) == (0.0, 0.0, 100)
    assert [x["id"] for x in h["rolls"]] == [r["id"]] and h["karung"] == []
    # Kait pintu grade melewati sumber `regrade_bs` → tidak ada penurunan kedua (sumber `grade`).
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": r["id"]}) == 1
    # Kirim ulang kunci sama (roll sudah BS oleh permintaan ini) → dokumen sama, tanpa SUDAH_BS, tanpa jurnal kedua.
    h2 = await _turun(roll_ids=[r["id"]], hasil="roll", kunci=kunci)
    assert [x["id"] for x in h2["penurunan"]] == [d["id"]]
    assert len((await _roll(db, r["id"]))["grade_history"]) == 1 and len(await _jurnal(db, d["id"])) == 1


# ═══ U2 — hasil "jadi kiloan (karung)" ═══════════════════════════════════════════════════════════════════════════════
async def test_BSK4_U2_jadi_karung(db):
    jenis = await _jenis(db)
    a = await roll(db, KSC, "A", 60, 10_000.0)
    b = await roll(db, KSC, "B", 40, 5_000.0, status="damaged")
    kunci = uid("k")
    h = await _turun(roll_ids=[a["id"], b["id"]], hasil="karung", kunci=kunci,
                     karung=[{"berat_kg": 38, "product_id": jenis}])
    # A 60 × 10.000 = 600.000; B 40 × 5.000 = 200.000 → keduanya turun ke 0 (karung selalu 0, `pct=0`).
    ds = {d["roll_id"]: d for d in h["penurunan"]}
    assert {k: (v["sumber"], v["pct"], v["selisih"], v["gl_status"]) for k, v in ds.items()} == {
        a["id"]: ("kiloan", 0.0, 600_000.0, "posted"), b["id"]: ("kiloan", 0.0, 200_000.0, "posted")}
    for x, nilai, asal in ((a, 600_000.0, "hold"), (b, 200_000.0, "damaged")):      # PP-06 — roll bebas dipegang dulu, baru dinolkan dan dihabiskan
        rr = await _roll(db, x["id"])
        assert (rr["status"], rr["length_remaining"], rr["bs_jadi_karung"]) == ("consumed", 0, kunci)
        assert (rr["unit_cost"], rr["base_unit_cost"], rr["grade"]) == (0.0, 0.0, x["grade"])
        akhir = rr["status_history"][-1]
        assert (akhir["status"], akhir["from"], akhir["action"]) == ("consumed", asal, "bs_jadi_kiloan")
        (je,) = await _jurnal(db, ds[x["id"]]["id"])
        assert _baris(je) == {("5-9600", nilai, 0.0), ("1-1300", 0.0, nilai)}
        mv = await db.inventory_movements.find({"roll_id": x["id"]}, {"_id": 0}).to_list(5)
        assert [(m["id"], m["movement_type"], m["quantity"]) for m in mv] == [
            (f"mov_bsk_{kunci}_{x['id']}", "bs_jadi_kiloan", x["length"])]
    (k,) = h["karung"]
    assert (k["id"], k["bentuk"], k["unit"], k["length_remaining"], k["weight_kg"], k["grade"]) == (
        f"krg_{kunci}_0", "karung", "kg", 38.0, 38.0, "BS")
    assert (k["bs_asal"]["sumber"], k["bs_asal"]["roll_asal"]) == ("regrade", [a["roll_no"], b["roll_no"]])
    assert k["base_unit_cost"] == 0 and not k["unit_cost"] and k["owner_entity_id"] == KSC
    assert (k["warehouse_id"], k["status"], k["product_id"]) == (a["warehouse_id"], "available", jenis)
    assert await db.inventory_rolls.count_documents({"id": {"$regex": f"^krg_{kunci}_"}}) == 1


# ═══ U3 — roll dipesan / dipindah → ROLL_DIPESAN tanpa tulisan apa pun ═══════════════════════════════════════════════
async def test_BSK4_U3_dipesan(db, klien, kepala_admin):
    jenis = await _jenis(db)
    baik = await roll(db, KSC, "A", 50, 10_000.0)
    dipesan = await roll(db, KSC, "A", 30, 10_000.0, status="reserved")
    kunci = uid("k")
    for hasil in ("roll", "karung"):
        r = await klien.post("/api/bs/turunkan", headers=kepala_admin, json={
            "roll_ids": [baik["id"], dipesan["id"]], "hasil": hasil, "alasan": ALASAN, "kunci": kunci,
            "karung": [{"berat_kg": 20, "product_id": jenis}]})
        assert r.status_code == 409, r.text
        assert r.json()["detail"] == {"code": "ROLL_DIPESAN", "message": f"Roll {dipesan['roll_no']} sedang dipesan "
                                                                         "atau dipindah — lepas dulu sebelum diproses."}
    sebagian = await roll(db, KSC, "A", 30, 10_000.0, length_reserved=5)
    pindah = await roll(db, KSC, "A", 30, 10_000.0, active_movement={"id": "mv_bsk4_u3"})
    for x in (sebagian, pindah):
        with pytest.raises(HTTPException) as ei:
            await _turun(roll_ids=[baik["id"], x["id"]], hasil="roll", kunci=kunci)
        assert ei.value.status_code == 409 and ei.value.detail["code"] == "ROLL_DIPESAN"
    await _tanpa_tulisan(db, [baik, dipesan, sebagian, pindah], kunci)


# ═══ U4 — kait pintu grade ═══════════════════════════════════════════════════════════════════════════════════════════
async def test_BSK4_U4_kait_grade(db, monkeypatch):
    from services import bs_nilai, grade_service
    r = await roll(db, KSC, "A", 50, 10_000.0)   # 50 × 10.000 = 500.000
    res = await grade_service.set_roll_grade(r["id"], "BS", source="manager_override", reason="Koreksi grade: belang",
                                             actor=AKTOR_UJI)
    (d,) = await _bpn(db, roll_id=r["id"])
    assert (d["sumber"], d["status"], d["gl_status"], d["selisih"]) == ("grade", "done", "posted", 500_000.0)
    assert (d["ref"]["type"], d["ref"]["id"]) == ("grade_change", f"{r['id']}:{res['history_entry']['changed_at']}")
    assert (await _roll(db, r["id"]))["unit_cost"] == 0.0 and len(await _jurnal(db, d["id"])) == 1
    # BS → BS (grade tidak turun) dan rilis karantina retur → tanpa dokumen.
    await grade_service.set_roll_grade(r["id"], "BS", source="manager_override", reason="Koreksi ulang grade",
                                       actor=AKTOR_UJI)
    assert len(await _bpn(db, roll_id=r["id"])) == 1
    q = await roll(db, KSC, "A", 50, 10_000.0)
    await grade_service.set_roll_grade(q["id"], "BS", source="quarantine_release", actor=AKTOR_UJI)
    assert await _bpn(db, roll_id=q["id"]) == [] and (await _roll(db, q["id"]))["unit_cost"] == 10_000.0
    # Roll yang masih menunggu keputusan QC (karantina tugas QC): grade final diputus QC → kait QC yang menurunkan.
    k = await roll(db, KSC, "A", 50, 10_000.0, status="quarantine", qc_task_id=uid("tsk"))
    await grade_service.set_roll_grade(k["id"], "BS", source="qc_inspection", reason="Inspeksi 4-point",
                                       actor=AKTOR_UJI)
    assert await _bpn(db, roll_id=k["id"]) == [] and (await _roll(db, k["id"]))["unit_cost"] == 10_000.0
    # Aktor perubahan grade tanpa akses PT roll (petugas QC PT lain): perubahan grade sudah sah → tetap diturunkan.
    qc_lain = {"id": "usr_bsk4_qc", "name": "QC Kanda", "role": "qc", "home_entity_id": KANDA,
               "allowed_entity_ids": [KANDA]}
    p = await roll(db, KSC, "A", 10, 10_000.0)   # 100.000
    await grade_service.set_roll_grade(p["id"], "BS", source="qc_inspection", reason="Inspeksi 4-point", actor=qc_lain)
    (dp,) = await _bpn(db, roll_id=p["id"])
    assert (dp["gl_status"], dp["selisih"], dp["entity_id"], dp["created_by"]["name"]) == (
        "posted", 100_000.0, KSC, "QC Kanda")
    # Kait tidak pernah menggagalkan perubahan grade yang sudah tersimpan.
    async def _meledak(*a, **kw):
        raise RuntimeError("uji: pintu turun mutu meledak")
    monkeypatch.setattr(bs_nilai, "turunkan_nilai", _meledak)
    m = await roll(db, KSC, "A", 10, 10_000.0)
    res = await grade_service.set_roll_grade(m["id"], "BS", source="manager_override", reason="Koreksi grade: noda",
                                             actor=AKTOR_UJI)
    assert res["grade_after"] == "BS" and (await _roll(db, m["id"]))["grade"] == "BS"


# ═══ U5 — kait QC kedatangan hasil makloon ═══════════════════════════════════════════════════════════════════════════
async def test_BSK4_U5_kait_qc_makloon(db):
    from core_utils import now_iso
    from services import qc_service
    wh = await gudang(db, KSC)
    pid = await produk(db, "Kain Hasil Makloon BSK4")
    tid = uid("tsk")
    task = {"id": tid, "flow_type": "inbound", "source_type": "makloon_order", "status": "qc_pending",
            "owner_entity_id": KSC, "entity_id": KSC, "product_id": pid, "warehouse_id": wh, "unit": "yard",
            "qc_plan": {"mode": "none"}, "mko_number": "MKO-BSK4-U5", "created_at": now_iso()}
    await db.wms_tasks.insert_one(dict(task))
    r1 = await roll(db, KSC, "A", 50, 12_000.0, status="quarantine", qc_task_id=tid, product_id=pid)
    r2 = await roll(db, KSC, "A", 30, 12_000.0, status="quarantine", qc_task_id=tid, product_id=pid)
    res = await qc_service.process_qc_decision(task, 80, 0, "", "", AKTOR_UJI, accept_grade="A",
                                               roll_grades={r1["id"]: "BS"})
    assert res["accepted_qty"] == 80
    # r1 diterima BS: 50 × 12.000 = 600.000 turun ke 0 (sumber qc). r2 diterima A: tetap 12.000, tanpa dokumen.
    docs = await _bpn(db, **{"ref.id": tid})
    assert [(x["roll_id"], x["sumber"], x["selisih"], x["gl_status"], x["ref"]["type"]) for x in docs] == [
        (r1["id"], "qc", 600_000.0, "posted", "qc_inspection")]
    rr1, rr2 = await _roll(db, r1["id"]), await _roll(db, r2["id"])
    assert (rr1["grade"], rr1["status"], rr1["unit_cost"]) == ("BS", "available", 0.0)
    assert (rr2["grade"], rr2["unit_cost"]) == ("A", 12_000.0) and await _bpn(db, roll_id=r2["id"]) == []
    assert _baris((await _jurnal(db, docs[0]["id"]))[0]) == {("5-9600", 600_000.0, 0.0), ("1-1300", 0.0, 600_000.0)}


# ═══ U6 — turunkan nilai BS bernilai (tombol Finance) ════════════════════════════════════════════════════════════════
async def test_BSK4_U6_turunkan_nilai_manual(db, klien, kepala_admin, akun, sesi, peran_tanpa_acuan):
    lama = await roll(db, KSC, "BS", 30, 10_000.0)   # BS lama bernilai 30 × 10.000 = 300.000
    isi = {"roll_ids": [lama["id"]], "alasan": "BS lama belum diturunkan nilainya", "kunci": uid("k")}
    for _ in range(2):   # kirim ulang kunci sama → dokumen sama, tanpa jurnal kedua
        r = await klien.post("/api/bs/turunkan-nilai", headers=kepala_admin, json=isi)
        assert r.status_code == 200, r.text
    (d,) = await _bpn(db, roll_id=lama["id"])
    assert (d["sumber"], d["selisih"], d["gl_status"], d["ref"]["id"]) == ("manual", 300_000.0, "posted", isi["kunci"])
    (je,) = await _jurnal(db, d["id"])
    assert _baris(je) == {("5-9600", 300_000.0, 0.0), ("1-1300", 0.0, 300_000.0)}
    assert (await _roll(db, lama["id"]))["unit_cost"] == 0.0
    assert [x["id"] for x in r.json()["penurunan"]] == [d["id"]] and r.json()["penurunan"][0]["selisih"] == 300_000.0
    nol = await roll(db, KSC, "BS", 10, 0.0)
    r = await klien.post("/api/bs/turunkan-nilai", headers=kepala_admin, json={**isi, "roll_ids": [nol["id"]],
                                                                                "kunci": uid("k")})
    assert r.status_code == 409 and r.json()["detail"] == {
        "code": "TIDAK_BERNILAI", "message": f"{nol['roll_no']} sudah tidak bernilai — tidak ada yang diturunkan."}
    a = await roll(db, KSC, "A", 10, 10_000.0)
    r = await klien.post("/api/bs/turunkan-nilai", headers=kepala_admin, json={**isi, "roll_ids": [a["id"]],
                                                                                "kunci": uid("k")})
    assert r.status_code == 409 and r.json()["detail"] == {
        "code": "BUKAN_BS", "message": f"{a['roll_no']} bukan barang BS — turunkan ke BS dulu."}
    bs = await roll(db, KSC, "BS", 10, 10_000.0)
    h = await sesi(await akun(await peran_tanpa_acuan({"bs": ["view", "create"]})))
    r = await klien.post("/api/bs/turunkan-nilai", headers=h, json={**isi, "roll_ids": [bs["id"]], "kunci": uid("k")})
    assert r.status_code == 403, r.text
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": {"$in": [nol["id"], a["id"], bs["id"]]}}) == 0
    assert (await _roll(db, bs["id"]))["unit_cost"] == 10_000.0


# ═══ U7 — kirim ulang / proses mati di tengah (hasil karung) ═════════════════════════════════════════════════════════
async def test_BSK4_U7_kirim_ulang_karung(db, klien, kepala_admin, monkeypatch):
    from services import bs_karung
    jenis = await _jenis(db)
    a = await roll(db, KSC, "A", 60, 10_000.0)
    b = await roll(db, KSC, "A", 40, 5_000.0)
    kunci = uid("k")
    isi = {"roll_ids": [a["id"], b["id"]], "hasil": "karung", "kunci": kunci,
           "karung": [{"berat_kg": 38, "product_id": jenis}]}
    # (1) Proses mati sesudah roll dikonsumsi, sebelum karung tercatat.
    asli = bs_karung.terima_karung

    async def _mati(**kw):
        raise RuntimeError("uji: proses mati sebelum karung tercatat")
    monkeypatch.setattr(bs_karung, "terima_karung", _mati)
    with pytest.raises(RuntimeError):
        await _turun(**isi)
    monkeypatch.setattr(bs_karung, "terima_karung", asli)
    assert await db.inventory_rolls.count_documents({"id": {"$regex": f"^krg_{kunci}_"}}) == 0
    assert (await _roll(db, a["id"]))["status"] == "consumed"
    # (2) Kirim ulang → diteruskan; (3) klik ganda lewat layar → hasil sama, tanpa tulisan baru.
    h1 = await _turun(**isi)
    r = await klien.post("/api/bs/turunkan", headers=kepala_admin, json={**isi, "alasan": ALASAN})
    assert r.status_code == 200, r.text
    assert [k["id"] for k in h1["karung"]] == [k["id"] for k in r.json()["karung"]] == [f"krg_{kunci}_0"]
    assert await db.inventory_rolls.count_documents({"id": {"$regex": f"^krg_{kunci}_"}}) == 1
    # Dua dokumen, dua jurnal (600.000 dan 200.000), roll dikonsumsi sekali, mutasi sekali per roll.
    docs = await _bpn(db, roll_id={"$in": [a["id"], b["id"]]})
    assert sorted(x["selisih"] for x in docs) == [200_000.0, 600_000.0]
    for x in docs:
        assert len(await _jurnal(db, x["id"])) == 1
    for x in (a, b):
        rr = await _roll(db, x["id"])
        assert [s["status"] for s in rr["status_history"]].count("consumed") == 1
        assert await db.inventory_movements.count_documents({"roll_id": x["id"]}) == 1
    # Kunci yang sama untuk isi lain → KUNCI_BENTROK sebelum ada tulisan.
    c = await roll(db, KSC, "A", 10, 10_000.0)
    with pytest.raises(HTTPException) as ei:
        await _turun(**{**isi, "roll_ids": [c["id"]]})
    assert ei.value.status_code == 409 and ei.value.detail["code"] == "KUNCI_BENTROK"
    rc = await _roll(db, c["id"])
    assert (rc["status"], rc["unit_cost"]) == ("available", 10_000.0) and await _bpn(db, roll_id=c["id"]) == []


# ═══ U8 — kait pada periode tertutup (Review Focus 4) ════════════════════════════════════════════════════════════════
async def test_BSK4_U8_kait_periode_tertutup(db, klien, kepala_admin, paksa_jurnal_gagal):
    from services import grade_service
    from services.book_date import tanggal_buku
    r = await roll(db, KSC, "A", 40, 25_000.0)   # 40 × 25.000 = 1.000.000
    async with paksa_jurnal_gagal("periode", entity_id=KSC, period_key=tanggal_buku()[:7]):
        res = await grade_service.set_roll_grade(r["id"], "BS", source="manager_override",
                                                 reason="Koreksi grade: noda minyak", actor=AKTOR_UJI)
        assert res["grade_after"] == "BS"
        rr = await _roll(db, r["id"])
        assert (rr["grade"], rr["unit_cost"]) == ("BS", 25_000.0) and "bs_nilai" not in rr
        (d,) = await _bpn(db, roll_id=r["id"])
        assert (d["sumber"], d["status"], d["gl_status"], d["selisih"]) == ("grade", "pending", "failed", 1_000_000.0)
        assert "DITUTUP" in d["gl_error"] and await _jurnal(db, d["id"]) == []
        p = await klien.get(PANEL, headers=kepala_admin, params={"kind": "bs_penurunan_nilai"})
        assert p.status_code == 200, p.text
        assert d["id"] in [x["id"] for x in p.json()["items"]]
    u = await klien.post(f"{PANEL}/bs_penurunan_nilai/{d['id']}/retry", headers=kepala_admin)
    assert u.status_code == 200 and u.json()["gl_status"] == "posted", u.text
    assert (await _roll(db, r["id"]))["unit_cost"] == 0.0
    (je,) = await _jurnal(db, d["id"])
    assert _baris(je) == {("5-9600", 1_000_000.0, 0.0), ("1-1300", 0.0, 1_000_000.0)}


# ═══ U9 — izin ═══════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_BSK4_U9_izin(db, klien, kepala_admin, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    buat = await sesi(await akun(await peran_tanpa_acuan({"bs": ["view", "create"]})))
    setuju = await sesi(await akun(await peran_tanpa_acuan({"bs": ["approve"]})))
    kosong = await sesi(await akun(await peran_manajer_kosong()))
    a = await roll(db, KSC, "A", 10, 10_000.0)
    bs = await roll(db, KSC, "BS", 10, 10_000.0)

    def turun(rid):
        return {"roll_ids": [rid], "hasil": "roll", "alasan": ALASAN, "kunci": uid("k")}

    def nilai(rid):
        return {"roll_ids": [rid], "alasan": "BS lama belum diturunkan nilainya", "kunci": uid("k")}
    assert (await klien.post("/api/bs/turunkan", headers=kosong, json=turun(a["id"]))).status_code == 403
    assert (await klien.post("/api/bs/turunkan-nilai", headers=kosong, json=nilai(bs["id"]))).status_code == 403
    assert (await klien.post("/api/bs/turunkan-nilai", headers=buat, json=nilai(bs["id"]))).status_code == 403
    assert (await _roll(db, a["id"]))["grade"] == "A" and (await _roll(db, bs["id"]))["unit_cost"] == 10_000.0
    r = await klien.post("/api/bs/turunkan", headers=buat, json=turun(a["id"]))
    assert r.status_code == 200, r.text
    # (`grade` di jawaban disembunyikan untuk peran tanpa `field_visibility.grade` — L01; dicek di roll.)
    assert (await _roll(db, a["id"]))["grade"] == "BS" and r.json()["penurunan"][0]["gl_status"] == "posted"
    assert "selisih" not in r.json()["penurunan"][0]   # nilai buku hanya untuk pemegang `costing.view`
    r = await klien.post("/api/bs/turunkan-nilai", headers=setuju, json=nilai(bs["id"]))
    assert r.status_code == 200, r.text
    assert (await _roll(db, bs["id"]))["unit_cost"] == 0.0


# ═══ U10 — PERIKSA lain: sudah BS, barang berubah, PT, alasan, isian karung ══════════════════════════════════════════
async def test_BSK4_U10_periksa_lain(db, klien, kepala_admin):
    from services.bs_nilai import penanda_bs
    jenis = await _jenis(db)
    kunci = uid("k")
    bs = await roll(db, KSC, "BS", 10, 10_000.0)
    with pytest.raises(HTTPException) as ei:
        await _turun(roll_ids=[bs["id"]], hasil="roll", kunci=kunci)
    assert ei.value.status_code == 409
    assert ei.value.detail == {"code": "SUDAH_BS", "message": f"Roll {bs['roll_no']} sudah BS."}
    karung = await roll(db, KSC, "BS", 20, None, unit="kg", base_unit_cost=0, bentuk="karung",
                        bs_nilai=penanda_bs("karung"))
    hapus = await roll(db, KSC, "A", 10, 10_000.0, status="hold", bs_hapus_id="hbs_uji")
    klaim = await roll(db, KSC, "A", 10, 10_000.0, status="quarantine", bs_po={"keputusan": "klaim"})
    habis = await roll(db, KSC, "A", 10, 10_000.0, status="consumed", length_remaining=0)
    terkirim = await roll(db, KSC, "A", 10, 10_000.0, status="delivered")
    for x, kode in ((karung, "SUDAH_BS"), (hapus, "BARANG_BERUBAH"), (klaim, "BARANG_BERUBAH"),
                    (habis, "BARANG_BERUBAH"), (terkirim, "BARANG_BERUBAH")):
        with pytest.raises(HTTPException) as ei:
            await _turun(roll_ids=[x["id"]], hasil="karung", kunci=kunci, karung=[{"berat_kg": 5, "product_id": jenis}])
        assert (ei.value.status_code, ei.value.detail["code"]) == (409, kode), x["roll_no"]
    a = await roll(db, KSC, "A", 10, 10_000.0)
    lain = await roll(db, KANDA, "A", 10, 10_000.0)
    kasus = [({"roll_ids": [a["id"], lain["id"]], "hasil": "roll"}, 400, "PT_BERBEDA"),
             ({"roll_ids": [a["id"]], "hasil": "roll", "alasan": "...."}, 400, "ALASAN_WAJIB"),
             ({"roll_ids": [a["id"]], "hasil": "potong"}, 400, "HASIL_TIDAK_DIKENAL"),
             ({"roll_ids": [a["id"]], "hasil": "karung", "karung": [{"berat_kg": 0, "product_id": jenis}]}, 400,
              "BERAT_WAJIB"),
             ({"roll_ids": [a["id"]], "hasil": "karung", "karung": [{"berat_kg": 5, "product_id": a["product_id"]}]},
              400, "JENIS_BS_TIDAK_DIKENAL"),
             ({"roll_ids": ["roll_tidak_ada"], "hasil": "roll"}, 404, "ROLL_TIDAK_DITEMUKAN")]
    for isi, status, kode in kasus:
        r = await klien.post("/api/bs/turunkan", headers=kepala_admin, json={"alasan": ALASAN, "kunci": kunci, **isi})
        assert (r.status_code, r.json()["detail"]["code"]) == (status, kode), (isi, r.text)
    # Aktor gudang yang hanya ditugaskan di ent_ksc: roll ent_kanda "tidak ditemukan".
    gudang_ksc = {"id": "usr_bsk4_gudang", "name": "Uji Gudang KSC", "role": "warehouse", "home_entity_id": KSC,
                  "allowed_entity_ids": [KSC]}
    with pytest.raises(HTTPException) as ei:
        await _turun(roll_ids=[lain["id"]], hasil="roll", kunci=kunci, actor=gudang_ksc)
    assert ei.value.status_code == 404 and ei.value.detail["code"] == "ROLL_TIDAK_DITEMUKAN"
    await _tanpa_tulisan(db, [bs, hapus, klaim, terkirim, a, lain], kunci)


# ═══ U11 — layar pada periode tertutup: 409 tanpa tulisan apa pun (grade tidak berubah) ═══════════════════════════════
async def test_BSK4_U11_periode_tertutup_ketat(db, paksa_jurnal_gagal):
    jenis = await _jenis(db)
    r = await roll(db, KSC, "A", 100, 20_000.0)
    kunci = uid("k")
    async with paksa_jurnal_gagal("periode", entity_id=KSC, period_key=PERIODE):
        for hasil in ("roll", "karung"):
            with pytest.raises(HTTPException) as ei:
                await _turun(roll_ids=[r["id"]], hasil=hasil, kunci=kunci,
                             karung=[{"berat_kg": 30, "product_id": jenis}])
            assert ei.value.status_code == 409 and ei.value.detail["code"] == "PERIODE_ATAU_AKUN"
            assert "DITUTUP" in ei.value.detail["message"]
    await _tanpa_tulisan(db, [r], kunci)


async def _lengkap_sekali(db, rolls, kunci: str, berat: list) -> list:
    """Sesudah kirim ulang: roll dikonsumsi sekali, satu mutasi dan satu dokumen penurunan berjurnal tunggal per roll;
    karung lengkap (urut indeks, berat sesuai isian) dengan nomor yang tidak kembar."""
    for x in rolls:
        rr = await _roll(db, x["id"])
        assert rr["status"] == "consumed" and [s["status"] for s in rr["status_history"]].count("consumed") == 1
        assert await db.inventory_movements.count_documents({"roll_id": x["id"]}) == 1
        (d,) = await _bpn(db, roll_id=x["id"])
        assert d["gl_status"] == "posted" and len(await _jurnal(db, d["id"])) == 1
    ks = sorted(await db.inventory_rolls.find({"id": {"$regex": f"^krg_{kunci}_"}}, {"_id": 0}).to_list(10),
                key=lambda k: k["id"])
    assert [(k["id"], k["bentuk"], k["weight_kg"]) for k in ks] == [
        (f"krg_{kunci}_{i}", "karung", float(b)) for i, b in enumerate(berat)]
    assert len({k["roll_no"] for k in ks}) == len(berat)
    assert all(k["bs_asal"]["roll_asal"] == [x["roll_no"] for x in rolls] for k in ks)
    return ks


# ═══ U12 — proses mati di tengah pembuatan karung: satu karung setengah jadi (temuan review, kasus A) ═══════════════
async def test_BSK4_U12_henti_karung_setengah_jadi(db, monkeypatch):
    from services import bs_nilai
    jenis = await _jenis(db)
    a = await roll(db, KSC, "A", 60, 10_000.0)
    b = await roll(db, KSC, "A", 40, 5_000.0)
    kunci = uid("k")
    isi = {"roll_ids": [a["id"], b["id"]], "hasil": "karung", "kunci": kunci,
           "karung": [{"berat_kg": 38, "product_id": jenis}]}
    asli = bs_nilai.penanda_bs

    def _mati(alasan, **kw):   # roll karung sudah lahir, proses mati sebelum penanda karung ditulis
        if alasan == "karung":
            raise RuntimeError("uji: proses mati sebelum karung lengkap")
        return asli(alasan, **kw)
    monkeypatch.setattr(bs_nilai, "penanda_bs", _mati)
    with pytest.raises(RuntimeError):
        await _turun(**isi)
    monkeypatch.setattr(bs_nilai, "penanda_bs", asli)
    setengah = await _roll(db, f"krg_{kunci}_0")
    assert setengah and "bentuk" not in setengah and "bs_asal" not in setengah
    assert (await _roll(db, a["id"]))["status"] == "consumed"
    # Kirim ulang kunci sama → karung setengah jadi disembuhkan (nomor sama), bukan KUNCI_BENTROK.
    h = await _turun(**isi)
    assert [(k["id"], k["roll_no"]) for k in h["karung"]] == [(f"krg_{kunci}_0", setengah["roll_no"])]
    await _lengkap_sekali(db, [a, b], kunci, [38])
    # A 600.000 + B 200.000 → dua jurnal saja.
    assert sorted(d["selisih"] for d in h["penurunan"]) == [200_000.0, 600_000.0]


# ═══ U13 — proses mati di antara dua karung (temuan review, kasus B) ════════════════════════════════════════════════
async def test_BSK4_U13_henti_di_antara_karung(db, klien, kepala_admin, monkeypatch):
    from services import bs_karung
    jenis = await _jenis(db)
    a = await roll(db, KSC, "A", 30, 10_000.0)   # 300.000
    b = await roll(db, KSC, "B", 20, 5_000.0)    # 100.000
    kunci = uid("k")
    isi = {"roll_ids": [a["id"], b["id"]], "hasil": "karung", "kunci": kunci,
           "karung": [{"berat_kg": 20, "product_id": jenis}, {"berat_kg": 18.5, "product_id": jenis}]}
    asli, n = bs_karung.nomor_karung, {"panggil": 0}

    async def _mati():   # karung pertama utuh, proses mati saat menomori karung kedua
        n["panggil"] += 1
        if n["panggil"] == 2:
            raise RuntimeError("uji: proses mati sebelum karung kedua")
        return await asli()
    monkeypatch.setattr(bs_karung, "nomor_karung", _mati)
    with pytest.raises(RuntimeError):
        await _turun(**isi)
    monkeypatch.setattr(bs_karung, "nomor_karung", asli)
    k0 = await _roll(db, f"krg_{kunci}_0")
    assert k0["bentuk"] == "karung" and await _roll(db, f"krg_{kunci}_1") is None
    # Kirim ulang kunci sama → karung pertama dikembalikan apa adanya, karung kedua dibuat dengan nomor berikutnya.
    h = await _turun(**isi)
    assert [k["id"] for k in h["karung"]] == [f"krg_{kunci}_0", f"krg_{kunci}_1"] and h["karung"][0] == k0
    assert h["karung"][1]["roll_no"] == f"KRG-{int(k0['roll_no'].split('-')[1]) + 1:05d}"
    ks = await _lengkap_sekali(db, [a, b], kunci, [20, 18.5])
    # Klik ganda lewat layar → tidak ada tulisan baru.
    r = await klien.post("/api/bs/turunkan", headers=kepala_admin, json={**isi, "alasan": ALASAN})
    assert r.status_code == 200, r.text
    assert [k["nomor"] for k in r.json()["karung"]] == [k["roll_no"] for k in ks]
    assert await _lengkap_sekali(db, [a, b], kunci, [20, 18.5]) == ks
    # Kunci sama, isian lain (berat karung kedua beda) → KUNCI_BENTROK, tidak ada yang berubah.
    with pytest.raises(HTTPException) as ei:
        await _turun(**{**isi, "karung": [{"berat_kg": 20, "product_id": jenis},
                                          {"berat_kg": 19, "product_id": jenis}]})
    assert ei.value.status_code == 409 and ei.value.detail["code"] == "KUNCI_BENTROK"
    assert await _lengkap_sekali(db, [a, b], kunci, [20, 18.5]) == ks
