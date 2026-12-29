"""BSK-T5 — BS dari PO: bawaan diklaim ke pemasok, diterima sebagai BS hanya dengan persetujuan (spec
`docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.2, §7.3, §14; keputusan pemilik 9).

Kedatangan barang PO lewat API (`pembantu_bsk.grn_po`): PO satu baris Rp 20.000/yd, roll dihitung [40 A, 30 BS, 30 A]
= 100 yd (SJ 100 yd, 3 roll → tidak ada selisih qty). Penutupan GRN memakai `pembantu_bsk.baris_grn_tiruan` (database
tiruan tidak mendukung `array_filters`). U2/U3 mematikan QC kedatangan (`purchasing.qc_on_receipt`) supaya roll lepas
`available` saat ditutup; U7/U8 memakai bawaan (QC aktif → roll karantina menunggu QC).
Hitungan tangan:
  penerimaan  100 yd × 20.000 = 2.000.000 (Dr 1-1300 / Cr 2-1150, tidak berubah oleh fitur ini).
  U3 terima   roll BS 30 yd × 20.000 = 600.000; persen sisa bawaan 0 → turun 600.000 (Dr 5-9600 / Cr 1-1300).
  U4 QC PO    roll 50 + 30 yd × 20.000 → turun 1.000.000 dan 600.000 (sumber qc).
  U5 makloon  = `test_BSK2_U1`: [A 3.000, A 1.000, BS 1.000] → A 11.250/yd, BS 0 (tanpa selisih `bs_po`).
  U7          sama dengan U3 tetapi turun mutu oleh QC (sumber qc) 600.000, tanpa turun mutu sumber po.
  U9          seperti U3, akun 5-9600 nonaktif saat tutup → dokumen 600.000 gagal, GRN tetap tertutup; ulang → posted.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from pembantu import AKTOR_UJI
from pembantu_bsk import HARI, baris_grn_tiruan, gudang, grn_api, grn_po, pemasok, produk, roll, uid
from test_MK0_makloon_cepat import rantai  # noqa: F401 — fixture SPK makloon (U5)

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
ROLLS = [(40, "A"), (30, "BS"), (30, "A")]
KLAIM = "Roll belang, klaim ke pemasok"
TERIMA = "Tetap diterima sebagai BS, harga sudah disepakati"
PESAN_QC = ("Ada roll BS, dan roll BS dari pemasok diklaim, bukan diterima. Tolak roll BS itu, atau minta Manajer yang memutuskan "
            "bila tetap mau diterima sebagai BS.")
GUDANG = {"id": "usr_bsk5_gdg", "name": "Gudang BSK5", "role": "warehouse"}
MANAJER = {"id": "usr_bsk5_mgr", "name": "Manajer BSK5", "role": "manager"}


def _detail(nomor: str, k: int = 1) -> str:
    return f"{k} roll BS dari pemasok ({nomor}) — bawaan diklaim ke pemasok; terima sebagai BS butuh persetujuan."


def _qc_mati(monkeypatch) -> None:
    from services import inbound_qc_common as iqc

    async def _mati(_entity_id):
        return False
    monkeypatch.setattr(iqc, "qc_on_receipt_enabled", _mati)


async def _grn(db, gid: str) -> dict:
    return await db.goods_receipts.find_one({"id": gid}, {"_id": 0})


async def _roll(db, rid: str) -> dict:
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def _bpn(db, **q) -> list:
    return await db.bs_penurunan_nilai.find(q, {"_id": 0}).to_list(50)


async def _jurnal(db, did: str) -> list:
    return await db.journal_entries.find({"source_type": "bs_penurunan_mutu", "source_id": did,
                                          "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


def _baris(je) -> set:
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in je["lines"]}


async def _putus(klien, h, db, gid: str, aksi: str, alasan: str, key: str = "L1:bs_po"):
    v = (await _grn(db, gid))["version"]
    return await klien.post(f"/api/goods-receipts/{gid}/discrepancies/{key}/resolve", headers=h,
                            json={"expected_version": v, "action": aksi, "reason": alasan})


async def _tutup(klien, h, db, gid: str):
    with baris_grn_tiruan():
        return await klien.post(f"/api/goods-receipts/{gid}/close", headers=h,
                                json={"expected_version": (await _grn(db, gid))["version"]})


async def _stok(klien, h, keadaan: str) -> dict:
    r = await klien.get("/api/bs/stok", headers=h, params={"keadaan": keadaan, "page_size": 200})
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["items"]}


# ═══ U1 — selisih pemblokir `bs_po` ══════════════════════════════════════════════════════════════════════════════════
async def test_BSK5_U1_pemblokir(db, klien, kepala_admin):
    from services.goods_receipt_close_service import allowed_actions
    g = await grn_po(klien, kepala_admin, db, KSC, ROLLS)
    grn, bs = g["grn"], g["rolls"][1]
    assert grn["status"] == "reconcile"
    # qty & jumlah roll cocok SJ → satu-satunya selisih = bs_po
    assert grn["discrepancies"] == [{"key": "L1:bs_po", "line_no": 1, "kind": "bs_po", "blocking": True,
                                     "detail": _detail(bs["roll_no"]), "resolution": None}]
    assert allowed_actions("bs_po", "supplier") == ["claim_supplier", "accept_bs"]
    r = await _putus(klien, kepala_admin, db, grn["id"], "accept_note", TERIMA)
    assert r.status_code == 400 and "claim_supplier, accept_bs" in r.json()["detail"], r.text
    r = await _tutup(klien, kepala_admin, db, grn["id"])
    assert r.status_code == 400, r.text
    assert (r.json()["detail"]["code"], r.json()["detail"]["keys"]) == ("BLOCKERS_OPEN", ["L1:bs_po"])
    # tanpa tulisan: GRN tetap rekonsiliasi, semua roll masih `receiving`
    assert (await _grn(db, grn["id"]))["status"] == "reconcile"
    assert [(await _roll(db, x["id"]))["status"] for x in g["rolls"]] == ["receiving"] * 3
    # Baris tanpa roll BS: tidak ada selisih, tutup seperti biasa (perilaku lama).
    g2 = await grn_po(klien, kepala_admin, db, KSC, [(50, "A"), (50, "B")])
    assert g2["grn"]["discrepancies"] == []
    r = await _tutup(klien, kepala_admin, db, g2["grn"]["id"])
    assert r.status_code == 200 and r.json()["grn"]["status"] == "closed", r.text
    assert all(["bs_po" not in await _roll(db, x["id"]) for x in g2["rolls"]])


# ═══ U2 — klaim ke pemasok (bawaan) ══════════════════════════════════════════════════════════════════════════════════
async def test_BSK5_U2_klaim(db, klien, kepala_admin, monkeypatch):
    from services import bs_po, purchase_return_service as prs
    _qc_mati(monkeypatch)
    g = await grn_po(klien, kepala_admin, db, KSC, ROLLS)
    grn, (a1, bs, a2) = g["grn"], g["rolls"]
    r = await _putus(klien, kepala_admin, db, grn["id"], "claim_supplier", KLAIM)
    assert r.status_code == 200, r.text
    ln = (await _grn(db, grn["id"]))["lines"][0]
    assert (ln["claim"]["kind"], ln["claim"]["action"], ln["claim"]["reason"]) == ("bs_po", "claim_supplier", KLAIM)
    assert await db.notifications.count_documents({"type": "grn_claim", "ref": f"{grn['id']}:L1:bs_po"}) == 1
    r = await _tutup(klien, kepala_admin, db, grn["id"])
    assert r.status_code == 200 and r.json()["grn"]["status"] == "closed", r.text
    rb = await _roll(db, bs["id"])
    # nilai tetap harga PO (nilai kembali lewat nota debit retur), karantina, bertanda klaim
    assert (rb["status"], rb["grade"], rb["unit_cost"], rb["base_unit_cost"]) == (
        "quarantine", "BS", 20_000.0, 20_000.0)
    assert {k: rb["bs_po"][k] for k in ("keputusan", "grn_id", "po_id", "alasan")} == {
        "keputusan": "klaim", "grn_id": grn["id"], "po_id": g["po"]["id"], "alasan": KLAIM}
    assert rb["bs_po"]["oleh"] and rb["bs_po"]["pada"]
    akhir = rb["status_history"][-1]
    assert (akhir["status"], akhir["from"], akhir["note"], akhir["action"]) == (
        "quarantine", "available", "BS diklaim ke pemasok — menunggu retur", "bs_po_klaim")
    for x in (a1, a2):
        ra = await _roll(db, x["id"])
        assert (ra["status"], ra["unit_cost"]) == ("available", 20_000.0) and "bs_po" not in ra
    # tidak ada jurnal penurunan
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": {"$in": [x["id"] for x in g["rolls"]]}}) == 0
    # Stok BS: bukan "Tersedia", muncul di "Diklaim ke pemasok", tidak "Masih bernilai"
    assert bs["id"] not in await _stok(klien, kepala_admin, "tersedia")
    k = (await _stok(klien, kepala_admin, "klaim"))[bs["id"]]
    assert (k["keadaan"], k["bernilai"], k["status"]) == ("klaim", False, "quarantine")
    assert bs["id"] not in await _stok(klien, kepala_admin, "bernilai")
    # Idempoten: dijalankan ulang → tidak ada transisi/penanda baru
    gg = await _grn(db, grn["id"])
    await bs_po.sesudah_posting(gg, gg["lines"], AKTOR_UJI)
    rb2 = await _roll(db, bs["id"])
    assert (len(rb2["status_history"]), rb2["bs_po"]) == (len(rb["status_history"]), rb["bs_po"])
    # Retur ke Supplier yang ada mengambilnya dari karantina
    assert rb["status"] in prs.RETURNABLE_STATUSES
    efek = await prs._consume_return_rolls(
        {"product_id": bs["product_id"], "quantity": 30, "unit": "yard", "roll_ids": [bs["id"]], "sku": ""},
        rb["warehouse_id"], KSC, {"id": uid("pret"), "number": "PRET-BSK5-U2", "supplier_name": "Pemasok"})
    assert [(e["roll_id"], e["prev_status"], e["qty"], e["unit_cost"]) for e in efek] == [
        (bs["id"], "quarantine", 30.0, 20_000.0)]


# ═══ U3 — terima sebagai BS (butuh `bs.approve` + alasan) ════════════════════════════════════════════════════════════
async def test_BSK5_U3_terima(db, klien, kepala_admin, akun, sesi, peran_tanpa_acuan, monkeypatch):
    from dependencies import denied_message
    from entity_scope import EntityContext
    from services import bs_po, goods_receipt_close_service as gc
    _qc_mati(monkeypatch)
    g = await grn_po(klien, kepala_admin, db, KSC, ROLLS)
    grn, (a1, bs, a2) = g["grn"], g["rolls"]
    tanpa = await sesi(await akun(await peran_tanpa_acuan({"goods_receipt": ["view", "review"]})))
    r = await _putus(klien, tanpa, db, grn["id"], "accept_bs", TERIMA)
    assert r.status_code == 403, r.text
    assert (r.json()["detail"], r.headers["x-permission-denied"]) == (denied_message([("bs", "approve")]), "bs.approve")
    # Berizin tanpa alasan → 400 ALASAN_WAJIB (pintu layanan; lewat API skema `ReasonStr` menolak lebih dulu, 422).
    ctx = EntityContext(user=AKTOR_UJI, active_entity_id=KSC, allowed_entity_ids=[KSC])
    v = (await _grn(db, grn["id"]))["version"]
    with pytest.raises(HTTPException) as ei:
        await gc.resolve(grn["id"], "L1:bs_po", SimpleNamespace(expected_version=v, action="accept_bs", reason=" "),
                         AKTOR_UJI, ctx)
    assert ei.value.status_code == 400 and ei.value.detail == {
        "code": "ALASAN_WAJIB", "message": "Alasan wajib diisi minimal 5 huruf (bukan hanya angka/tanda baca) — "
                                           "tulis alasan yang bisa dibaca orang lain."}
    assert (await _putus(klien, kepala_admin, db, grn["id"], "accept_bs", "")).status_code == 422
    gg = await _grn(db, grn["id"])
    assert gg["version"] == v and gg["discrepancies"][0]["resolution"] is None
    r = await _putus(klien, kepala_admin, db, grn["id"], "accept_bs", TERIMA)
    assert r.status_code == 200, r.text
    gg = await _grn(db, grn["id"])
    assert gg["discrepancies"][0]["resolution"]["action"] == "accept_bs" and "claim" not in gg["lines"][0]
    r = await _tutup(klien, kepala_admin, db, grn["id"])
    assert r.status_code == 200 and r.json()["grn"]["status"] == "closed", r.text
    rb = await _roll(db, bs["id"])
    assert (rb["status"], rb["grade"], rb["unit_cost"], rb["base_unit_cost"]) == ("available", "BS", 0.0, 0.0)
    assert (rb["bs_po"]["keputusan"], rb["bs_po"]["grn_id"], rb["bs_po"]["alasan"]) == ("terima", grn["id"], TERIMA)
    (d,) = await _bpn(db, roll_id=bs["id"])
    # 30 yd × 20.000 (harga PO) = 600.000 → turun ke 0
    assert (d["sumber"], d["selisih"], d["status"], d["gl_status"]) == ("po", 600_000.0, "done", "posted")
    assert (d["ref"]["type"], d["ref"]["id"], d["alasan"]) == ("goods_receipt", grn["id"], TERIMA)
    (je,) = await _jurnal(db, d["id"])
    assert _baris(je) == {("5-9600", 600_000.0, 0.0), ("1-1300", 0.0, 600_000.0)}
    for x in (a1, a2):
        ra = await _roll(db, x["id"])
        assert (ra["status"], ra["unit_cost"]) == ("available", 20_000.0) and "bs_po" not in ra
    # penerimaan biasa tetap: Dr 1-1300 / Cr 2-1150 = 100 yd × 20.000
    (gr,) = await db.journal_entries.find({"source_type": "goods_receipt", "source_id": g["task_id"]},
                                          {"_id": 0}).to_list(5)
    assert _baris(gr) == {("1-1300", 2_000_000.0, 0.0), ("2-1150", 0.0, 2_000_000.0)}
    # Idempoten: dijalankan ulang → satu dokumen, satu jurnal
    await bs_po.sesudah_posting(gg, gg["lines"], AKTOR_UJI)
    assert len(await _bpn(db, roll_id=bs["id"])) == 1 and len(await _jurnal(db, d["id"])) == 1


# ═══ U4 — gerbang QC kedatangan PO ═══════════════════════════════════════════════════════════════════════════════════
async def _tugas_qc(db, panjang: list) -> tuple:
    """Tugas QC kedatangan ber-PO (rencana QC "tidak wajib") dengan roll karantina grade A @ 20.000/yd."""
    from core_utils import now_iso
    wh, sid = await gudang(db, KSC), await pemasok(db, KSC)
    pid = await produk(db, "Kain PO QC BSK5")
    qty = float(sum(panjang))
    po = {"id": uid("po"), "po_number": f"PO/BSK5/{uid('n')[-6:]}", "entity_id": KSC, "status": "approved",
          "supplier_id": sid, "supplier_name": "Pemasok BSK5", "warehouse_id": wh, "tax_mode": "non_ppn",
          "items": [{"product_id": pid, "unit": "yard", "quantity": qty, "price": 20_000.0,
                     "line_total": qty * 20_000.0, "received_qty": qty}], "created_at": now_iso()}
    await db.purchase_orders.insert_one(dict(po))
    tid = uid("tsk")
    await db.wms_tasks.insert_one({
        "id": tid, "flow_type": "inbound", "status": "qc_pending", "po_id": po["id"], "po_number": po["po_number"],
        "entity_id": KSC, "product_id": pid, "warehouse_id": wh, "unit": "yard", "qc_plan": {"mode": "none"},
        "created_at": now_iso()})
    rolls = [await roll(db, KSC, "A", p, 20_000.0, status="quarantine", qc_task_id=tid, product_id=pid)
             for p in panjang]
    return tid, rolls


async def test_BSK5_U4_qc_po(db, klien, akun, sesi):
    from services import qc_service
    tid, (r1, r2) = await _tugas_qc(db, [50, 30])
    url = f"/api/inbound/tasks/{tid}/qc-decision"
    isi = {"accept_qty": 80, "reject_qty": 0, "accept_grade": "BS", "reason": "Belang merata, terima sebagai BS"}
    gdg = await sesi(await akun("warehouse"))
    r = await klien.post(url, headers=gdg, json=isi)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == {"code": "BS_PO_PERLU_PERSETUJUAN", "message": PESAN_QC}
    # Manajer tanpa alasan → 400 ALASAN_WAJIB (layanan; router tidak mewajibkan alasan untuk terima).
    task = await db.wms_tasks.find_one({"id": tid}, {"_id": 0})
    with pytest.raises(HTTPException) as ei:
        await qc_service.process_qc_decision(task, 80, 0, "", "", MANAJER, accept_grade="BS")
    assert (ei.value.status_code, ei.value.detail["code"]) == (400, "ALASAN_WAJIB")
    # Grade per roll berisi BS (grade terima A) juga terkena gerbang.
    with pytest.raises(HTTPException) as ei:
        await qc_service.process_qc_decision(task, 80, 0, "", isi["reason"], GUDANG, accept_grade="A",
                                             roll_grades={r2["id"]: "BS"})
    assert (ei.value.status_code, ei.value.detail["code"]) == (403, "BS_PO_PERLU_PERSETUJUAN")
    # tanpa tulisan apa pun
    t = await db.wms_tasks.find_one({"id": tid}, {"_id": 0})
    assert t["status"] == "qc_pending" and not t.get("saga_lock") and not t.get("qc_decisions")
    for x in (r1, r2):
        rr = await _roll(db, x["id"])
        assert (rr["status"], rr["grade"], rr["unit_cost"]) == ("quarantine", "A", 20_000.0) and "bs_po" not in rr
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": {"$in": [r1["id"], r2["id"]]}}) == 0
    # Manajer + alasan → diterima BS, ditandai terima, turun mutu sumber qc
    mgr = await sesi(await akun("manager"))
    r = await klien.post(url, headers=mgr, json=isi)
    assert r.status_code == 200, r.text
    for x, selisih in ((r1, 1_000_000.0), (r2, 600_000.0)):
        rr = await _roll(db, x["id"])
        assert (rr["status"], rr["grade"], rr["unit_cost"]) == ("available", "BS", 0.0)
        assert (rr["bs_po"]["keputusan"], rr["bs_po"]["po_id"], rr["bs_po"]["alasan"]) == (
            "terima", task["po_id"], isi["reason"])
        (d,) = await _bpn(db, roll_id=x["id"])
        assert (d["sumber"], d["selisih"], d["gl_status"], d["ref"]["id"]) == ("qc", selisih, "posted", tid)
    # Tolak + retur ke pemasok (alur lama = klaim) tetap jalan tanpa izin bs.approve
    tid2, (r3,) = await _tugas_qc(db, [40])
    r = await klien.post(f"/api/inbound/tasks/{tid2}/qc-decision", headers=gdg, json={
        "accept_qty": 0, "reject_qty": 40, "reject_disposition": "return", "return_remedy": "bill_cut",
        "reason": "Belang parah, kembalikan ke pemasok"})
    assert r.status_code == 200, r.text
    assert r.json()["purchase_return"]["id"]
    rr = await _roll(db, r3["id"])
    assert rr["status"] == "returned_supplier" and "bs_po" not in rr
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": r3["id"]}) == 0


# ═══ U5 — hasil makloon lewat GRN tidak terkena `bs_po` ══════════════════════════════════════════════════════════════
async def test_BSK5_U5_makloon_tidak_terkena(db, klien, kepala_admin, rantai):  # noqa: F811
    from services import bs_po
    from test_BSK2_makloon_bs import ROLL_U1, _cek_u1, _spk
    from test_G6B_T5_kiriman_sebagian import langkah
    from test_MK0_makloon_cepat import _filter_larik
    d = rantai
    mko = await _spk(klien, kepala_admin, d)
    g = await grn_api(
        klien, kepala_admin, db,
        {"partner_type": "makloon", "partner_id": d["mA"], "mko_ids": [mko], "warehouse_id": d["wh"]},
        {"declared": {"qty": 5_000, "unit": "yard", "rolls": 3},
         "target": {"type": "mko_step", "mko_id": mko, "step_seq": 1}, "role": "output"},
        [{"length": pj, "lot": f"LOT-BSK5-{mko[-6:]}-{i}", "grade": gr} for i, (gr, pj) in enumerate(ROLL_U1)],
        dn=f"SJ-MK-{mko[-6:]}")
    grn = g["grn"]
    assert grn["status"] == "reconcile" and not [x for x in grn["discrepancies"] if x["kind"] == "bs_po"]
    assert await bs_po.selisih(grn, grn["lines"]) == []
    with _filter_larik():
        r = await _tutup(klien, kepala_admin, db, grn["id"])
    assert r.status_code == 200 and r.json()["grn"]["status"] == "closed", r.text
    await _cek_u1(db, mko, await langkah(db, mko))   # nilai mengikuti Task 2: A 11.250/yd, BS 0 bertanda makloon
    s = await langkah(db, mko)
    assert all(["bs_po" not in await _roll(db, x["roll_id"]) for x in s["lots"]])


# ═══ U6 — Turunkan ke BS menolak roll yang masih menunggu keputusan QC (temuan review Task 4) ═════════════════════════
async def test_BSK5_U6_turunkan_tolak_menunggu_qc(db):
    from services import bs_regrade
    jenis = await produk(db, "BS Kiloan BSK5", base_unit="kg", grade="BS", bs_kiloan=True)
    tunggu = await roll(db, KSC, "A", 50, 10_000.0, status="quarantine", qc_task_id=uid("tsk"))
    kunci = uid("k")
    for hasil in ("roll", "karung"):
        with pytest.raises(HTTPException) as ei:
            await bs_regrade.turunkan_ke_bs(roll_ids=[tunggu["id"]], hasil=hasil, alasan=KLAIM, actor=AKTOR_UJI,
                                            kunci=kunci, karung=[{"berat_kg": 20, "product_id": jenis}],
                                            hari_ini=HARI)
        assert ei.value.status_code == 409 and ei.value.detail == {
            "code": "BARANG_BERUBAH",
            "message": f"Roll {tunggu['roll_no']} masih menunggu keputusan QC barang datang. Putuskan di SPK Inspeksi dulu."}   # PP-06, sebabnya disebut
    rr = await _roll(db, tunggu["id"])
    assert (rr["grade"], rr["status"], rr["unit_cost"]) == ("A", "quarantine", 10_000.0) and not rr.get("grade_history")
    assert await _bpn(db, roll_id=tunggu["id"]) == []
    assert await db.inventory_rolls.count_documents({"id": {"$regex": f"^krg_{kunci}_"}}) == 0
    # Karantina tanpa tugas QC tetap boleh (spec §7.2): 20 × 10.000 = 200.000 turun ke 0.
    lepas = await roll(db, KSC, "A", 20, 10_000.0, status="quarantine")
    h = await bs_regrade.turunkan_ke_bs(roll_ids=[lepas["id"]], hasil="roll", alasan=KLAIM, actor=AKTOR_UJI,
                                        kunci=uid("k"), hari_ini=HARI)
    assert [(x["sumber"], x["selisih"], x["gl_status"]) for x in h["penurunan"]] == [("regrade", 200_000.0, "posted")]


# ═══ U7 — terima sebagai BS saat QC kedatangan aktif: turun mutu sekali, oleh QC ═════════════════════════════════════
async def test_BSK5_U7_terima_lalu_qc(db, klien, kepala_admin):
    from services import qc_service
    g = await grn_po(klien, kepala_admin, db, KSC, ROLLS)
    grn, (a1, bs, a2) = g["grn"], g["rolls"]
    assert (await _putus(klien, kepala_admin, db, grn["id"], "accept_bs", TERIMA)).status_code == 200
    r = await _tutup(klien, kepala_admin, db, grn["id"])
    assert r.status_code == 200 and r.json()["grn"]["status"] == "closed", r.text
    rb = await _roll(db, bs["id"])
    # menunggu QC: ditandai terima, nilai belum diturunkan (grade final diputus QC)
    assert (rb["status"], rb["qc_task_id"], rb["unit_cost"]) == ("quarantine", g["task_id"], 20_000.0)
    assert rb["bs_po"]["keputusan"] == "terima" and await _bpn(db, roll_id=bs["id"]) == []
    await db.wms_tasks.update_one({"id": g["task_id"]}, {"$set": {"qc_plan": {"mode": "none"}}})
    task = await db.wms_tasks.find_one({"id": g["task_id"]}, {"_id": 0})
    res = await qc_service.process_qc_decision(task, 100, 0, "", "Roll belang diterima BS", MANAJER, accept_grade="A",
                                               roll_grades={bs["id"]: "BS"})
    assert res["accepted_qty"] == 100
    rb = await _roll(db, bs["id"])
    assert (rb["status"], rb["grade"], rb["unit_cost"]) == ("available", "BS", 0.0)
    assert (rb["bs_po"]["keputusan"], rb["bs_po"]["grn_id"]) == ("terima", grn["id"])   # penanda GRN dipertahankan
    (d,) = await _bpn(db, roll_id=bs["id"])
    assert (d["sumber"], d["selisih"], d["gl_status"]) == ("qc", 600_000.0, "posted")
    for x in (a1, a2):
        ra = await _roll(db, x["id"])
        assert (ra["status"], ra["grade"], ra["unit_cost"]) == ("available", "A", 20_000.0) and "bs_po" not in ra


# ═══ U8 — klaim saat QC kedatangan aktif: QC menolak + retur ke pemasok, tanpa turun mutu ════════════════════════════
async def test_BSK5_U8_klaim_lalu_retur_qc(db, klien, kepala_admin):
    from services import qc_service
    g = await grn_po(klien, kepala_admin, db, KSC, ROLLS)
    grn, (a1, bs, a2) = g["grn"], g["rolls"]
    assert (await _putus(klien, kepala_admin, db, grn["id"], "claim_supplier", KLAIM)).status_code == 200
    r = await _tutup(klien, kepala_admin, db, grn["id"])
    assert r.status_code == 200, r.text
    rb = await _roll(db, bs["id"])
    assert (rb["status"], rb["bs_po"]["keputusan"]) == ("quarantine", "klaim")
    assert [h["action"] for h in rb["status_history"]].count("bs_po_klaim") == 0   # sudah karantina oleh QC
    await db.wms_tasks.update_one({"id": g["task_id"]}, {"$set": {"qc_plan": {"mode": "none"}}})
    task = await db.wms_tasks.find_one({"id": g["task_id"]}, {"_id": 0})
    res = await qc_service.process_qc_decision(task, 70, 30, "return", KLAIM, GUDANG, accept_grade="A",
                                               roll_order=[a1["id"], a2["id"], bs["id"]], return_remedy="bill_cut")
    assert (res["accepted_qty"], res["rejected_qty"]) == (70, 30) and res["purchase_return"]["id"]
    assert (await _roll(db, bs["id"]))["status"] == "returned_supplier"
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": {"$in": [x["id"] for x in g["rolls"]]}}) == 0


# ═══ U9 — jurnal turun mutu gagal saat tutup GRN: GRN tetap tertutup, dokumen gagal di Posting Gagal ══════════════════
async def test_BSK5_U9_turun_mutu_gagal_tidak_menggagalkan_tutup(db, klien, kepala_admin, paksa_jurnal_gagal,
                                                                 monkeypatch):
    _qc_mati(monkeypatch)
    g = await grn_po(klien, kepala_admin, db, KSC, ROLLS)
    grn, bs = g["grn"], g["rolls"][1]
    assert (await _putus(klien, kepala_admin, db, grn["id"], "accept_bs", TERIMA)).status_code == 200
    async with paksa_jurnal_gagal("akun", entity_id=KSC, kode_akun="5-9600"):
        r = await _tutup(klien, kepala_admin, db, grn["id"])
        assert r.status_code == 200 and r.json()["grn"]["status"] == "closed", r.text
        rb = await _roll(db, bs["id"])
        # keputusan tercatat, nilai roll utuh (30 × 20.000), dokumen gagal tampil di Posting Gagal
        assert (rb["bs_po"]["keputusan"], rb["unit_cost"]) == ("terima", 20_000.0) and "bs_nilai" not in rb
        (d,) = await _bpn(db, roll_id=bs["id"])
        assert (d["sumber"], d["status"], d["gl_status"], d["selisih"]) == ("po", "pending", "failed", 600_000.0)
        p = await klien.get("/api/finance/posting-failures", headers=kepala_admin,
                            params={"kind": "bs_penurunan_nilai"})
        assert p.status_code == 200 and d["id"] in [x["id"] for x in p.json()["items"]], p.text
    u = await klien.post(f"/api/finance/posting-failures/bs_penurunan_nilai/{d['id']}/retry", headers=kepala_admin)
    assert u.status_code == 200 and u.json()["gl_status"] == "posted", u.text
    assert (await _roll(db, bs["id"]))["unit_cost"] == 0.0
    (je,) = await _jurnal(db, d["id"])
    assert _baris(je) == {("5-9600", 600_000.0, 0.0), ("1-1300", 0.0, 600_000.0)}


# ═══ U10 — gerbang BS dari PO di jalur SPK penerimaan (temuan review Task 5) ═════════════════════════════════════════
async def test_BSK5_U10_spk_qc_alasan_pengguna(db, klien, kepala_admin, akun, sesi):
    from core_utils import now_iso
    from services import inspection_service as ins
    g = await grn_po(klien, kepala_admin, db, KSC, ROLLS)
    grn, (a1, bs, a2) = g["grn"], g["rolls"]
    assert (await _putus(klien, kepala_admin, db, grn["id"], "claim_supplier", KLAIM)).status_code == 200
    assert (await _tutup(klien, kepala_admin, db, grn["id"])).status_code == 200
    spk = await db.inspections.find_one({"task_id": g["task_id"]}, {"_id": 0})
    assert (spk["kind"], spk["status"]) == ("po_receipt", "draft")   # SPK lahir otomatis saat barang masuk antrean QC
    # Pemeriksaan selesai: semua baris dicek MD Quality, grade tidak diubah (roll BS tetap BS).
    await db.inspections.update_one({"id": spk["id"]}, {"$set": {"status": "in_progress", "lines": [
        {**ln, "inspected_at": now_iso(), "inspected_by": "Uji BSK5", "md_quality_at": now_iso()}
        for ln in spk["lines"]]}})
    awal = await db.inspections.find_one({"id": spk["id"]}, {"_id": 0})
    url = f"/api/inspections/{spk['id']}/finish"
    # Admin Gudang (boleh memutus SPK, tanpa `bs.approve`) → 403; gudang lewat layanan → 403
    adm_gdg = await sesi(await akun("warehouse_admin"))
    r = await klien.post(url, headers=adm_gdg, json={"decision": "terima", "remark": "Semua roll sesuai pesanan"})
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == {"code": "BS_PO_PERLU_PERSETUJUAN", "message": PESAN_QC}
    with pytest.raises(HTTPException) as ei:
        await ins.finish(spk["id"], "terima", "Semua roll sesuai pesanan", GUDANG)
    assert (ei.value.status_code, ei.value.detail["code"]) == (403, "BS_PO_PERLU_PERSETUJUAN")
    # Manajer tanpa catatan → 400 ALASAN_WAJIB (teks keputusan otomatis "SPK …: Diterima…" bukan alasan)
    mgr = await sesi(await akun("manager"))
    r = await klien.post(url, headers=mgr, json={"decision": "terima", "remark": ""})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ALASAN_WAJIB", r.text
    # tanpa tulisan apa pun: SPK, tugas, roll, dokumen turun mutu
    assert await db.inspections.find_one({"id": spk["id"]}, {"_id": 0}) == awal
    t = await db.wms_tasks.find_one({"id": g["task_id"]}, {"_id": 0})
    assert t["status"] == "qc_pending" and not t.get("saga_lock") and not t.get("qc_decisions")
    for x in g["rolls"]:
        rr = await _roll(db, x["id"])
        assert (rr["status"], rr["grade"], rr["unit_cost"]) == ("quarantine", x["grade"], 20_000.0)
    assert (await _roll(db, bs["id"]))["bs_po"]["keputusan"] == "klaim"
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": {"$in": [x["id"] for x in g["rolls"]]}}) == 0
    # Manajer + catatan → diterima; roll BS bertanda terima dengan catatan pengguna; turun mutu qc 30 × 20.000
    catatan = "Roll belang tetap diterima sebagai BS, harga disepakati"
    r = await klien.post(url, headers=mgr, json={"decision": "terima", "remark": catatan})
    assert r.status_code == 200 and r.json()["status"] == "done", r.text
    rb = await _roll(db, bs["id"])
    assert (rb["status"], rb["grade"], rb["unit_cost"]) == ("available", "BS", 0.0)
    assert (rb["bs_po"]["keputusan"], rb["bs_po"]["alasan"]) == ("terima", catatan)
    (d,) = await _bpn(db, roll_id=bs["id"])
    assert (d["sumber"], d["selisih"], d["gl_status"], d["ref"]["id"]) == ("qc", 600_000.0, "posted", g["task_id"])
    for x in (a1, a2):
        ra = await _roll(db, x["id"])
        assert (ra["status"], ra["grade"], ra["unit_cost"]) == ("available", "A", 20_000.0) and "bs_po" not in ra
