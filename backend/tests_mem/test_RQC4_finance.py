"""RQC-T4 — Finance memproses uang pelanggan sebelum QC: izin `sales_return.post`, nilai barang sejak nota kredit, akun
Persediaan Retur Dalam Perjalanan (1-1320) + buku pembantunya `return_transit_values`.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.5(3), §6.2, §6.3, §7, §9, §11 (M4, M6),
§12. Dunia uji `pembantu_rqc.dunia_rqc` (ent_ksc, sakelar `returns.alur_dua_tahap` nyala): Toko Sari — SO A: R1 100 yd,
R2 80 yd; SO B: B1, B2 10 yd. Toko Lain — RX 50 yd. Tiap SO lunas, PPN efektif 11 %, harga neto 50.000/yd, potret HPP
Surat Jalan 30.000/yd (biaya dasar roll 30.000).

Keadaan retur A (contoh §7, Ruling R2): R1 utuh 100 yd + R2 dipotong perkiraan 50 yd, disetujui; kedua roll diambil sales;
R1 dipindai diterima di GDJ sebelum Finance (karantina retur bernilai 0); R2 masih dibawa sales (bukan gudang KN). Task 5
melanjutkan dari keadaan ini.

Hitung tangan (spec §7):
  U3  DPP = (100 + 50) × 50.000 = 7.500.000; PPN 11 % = 825.000; nota kredit 8.325.000. SO lunas → sisa tagihan 0 →
      seluruhnya saldo kredit pelanggan (Store Credit) +8.325.000 (Cr 2-1450 8.325.000).
  U4  HPP balik 150 × 30.000 = 4.500.000 = R1 100 × 30.000 = 3.000.000 (sudah di gudang KN → Dr 1-1300) + R2 50 × 30.000
      = 1.500.000 (belum di gudang KN → Dr 1-1320 + satu baris transit 1.500.000 `open`) / Cr 5-1000 4.500.000.
  U5  pratinjau sebelum U3: perkiraan persediaan 3.000.000, transit 1.500.000 (lokasi sekarang); tidak ada tulisan.
  U7  retur B1 10 yd (di pelanggan): DPP 500.000, PPN 55.000, nota 555.000; HPP balik 10 × 30.000 = 300.000 seluruhnya
      transit (satu baris 300.000).
  U8  retur lama RX 50 yd (diperiksa, diterima): Store Credit 50 × 50.000 × 1,11 = 2.775.000; HPP balik 1.500.000 ke
      1-1300 (perilaku lama, tanpa baris transit).
Perbaikan review (penilaian transit sekali, roll Diskon dikembalikan, akun transit terpisah): `test_RQC4_transit_sekali.py`.
"""
from typing import Any, Dict

import pytest

from pembantu import buka_periode, jurnal_dari, saldo_akun, tutup_periode
from pembantu_rqc import (KSC, akun_jurnal, ambil, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, pindai,
                          proses_uang, setujui, transit_terbuka, uid, vdi)

#: id yang dipakai uji lanjutan
BAG: Dict[str, Any] = {}
TRANSIT = "1-1320"
JAM = "2026-12-17T03:00:00+00:00"   # waktu tersuntik (`sekarang=`)
WHY_CUTLOSS = "Tidak dipakai di alur pemeriksaan dua tahap — potongan cacat ditentukan QC Rancamalang."
WHY_TOLAK = "Penolakan roll diputus sebelum persetujuan (Terima/tolak per roll)."


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # tulisan akhir `_apply` memakai `array_filters` (tidak didukung mongomock)
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


@pytest.fixture(scope="module")
async def retur_a(klien, h_sales, kepala_admin, dunia):
    """Retur A (contoh §7): R1 utuh + R2 dipotong 50 disetujui; R1 & R2 diambil sales; R1 diterima di GDJ."""
    r1, r2 = dunia["rolls"]["R1"], dunia["rolls"]["R2"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "R1"}, {"kode": "R2", "cut": True, "est": 50}])
    await setujui(klien, kepala_admin, ret["id"])
    await ambil(klien, h_sales, ret["id"], [r1["roll_no"], r2["roll_no"]])
    await pindai(klien, kepala_admin, ret["id"], "received", r1["roll_no"], dunia["gdj"])
    return ret["id"]


def url(rid: str, aksi: str = "") -> str:
    return f"/api/sales-returns/{rid}/roll-settlement" + (f"/{aksi}" if aksi else "")


async def retur(db, rid: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": rid}, {"_id": 0})


# ═══ U1 — izin `sales_return.post` untuk retur qc2 ══════════════════════════════════════════════════════════════════
async def test_RQC4_U1_izin_post(klien, akun, sesi, kepala_admin, peran_tanpa_acuan, peran_manajer_kosong, db, dunia):
    from dependencies import DENIED_HEADER
    from permissions_config import DEFAULT_PERMISSIONS
    for peran in ("admin", "manager", "finance"):
        assert "post" in DEFAULT_PERMISSIONS[peran]["sales_return"], peran
    d2 = await dunia_rqc(db)   # dunia segar: retur ini diselesaikan di sini (retur A tetap untuk U3–U6)
    r1 = d2["rolls"]["R1"]["id"]
    [ret] = await buat_qc2(klien, await sesi(d2["sales"]), d2, [{"kode": "R1"}])
    await setujui(klien, kepala_admin, ret["id"])
    mk = await peran_manajer_kosong()
    r = await klien.patch(f"/api/access/roles/{mk}", headers=kepala_admin,
                          json={"permissions": {"sales_return": ["view", "approve"]}})
    assert r.status_code == 200, r.text
    h_mk = await sesi(await akun(mk))
    keputusan = {"rolls": [{"roll_id": r1, "outcome": "store_credit"}]}
    for jalur in (url(ret["id"]), url(ret["id"], "preview")):
        r = await klien.post(jalur, headers=h_mk, json=keputusan)
        assert r.status_code == 403, (jalur, r.text)
        assert r.headers.get(DENIED_HEADER) == "sales_return.post", r.headers
        assert "memproses uang retur ke pelanggan" in r.json()["detail"] and "sales_return" not in r.json()["detail"]
    lihat = await sesi(await akun(await peran_tanpa_acuan({"sales_return": ["view"]}, label="RQC4 lihat saja")))
    r = await klien.post(url(ret["id"]), headers=lihat, json=keputusan)   # tanpa kedua izin → kalimat alur qc2
    assert r.status_code == 403 and r.headers.get(DENIED_HEADER) == "sales_return.post", r.text
    assert "memproses uang retur ke pelanggan" in r.json()["detail"], r.text
    assert await db.credit_notes.count_documents({"return_id": ret["id"]}) == 0
    assert await db.return_transit_values.count_documents({"return_id": ret["id"]}) == 0
    assert (await retur(db, ret["id"]))["status"] == "approved"
    pt = await peran_tanpa_acuan({"sales_return": ["view", "post"]}, label="RQC4 proses uang retur")
    r = await proses_uang(klien, await sesi(await akun(pt)), ret["id"], {r1: "store_credit"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "credit_settled", r.json()


# ═══ U2 — migrasi izin sekali jalan ═════════════════════════════════════════════════════════════════════════════════
async def test_RQC4_U2_migrasi_izin_sekali(klien, kepala_admin, db, peran_tanpa_acuan):
    from services.return_qc2_migrasi import MIGRATION_ID, migrate_rqc_post_permission
    rid = await peran_tanpa_acuan({"sales_return": ["view", "approve"]}, label="RQC4 pemutus lama")
    rec = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    assert MIGRATION_ID in rec["migrations_applied"]   # bootstrap sudah menjalankannya
    assert "post" not in rec["matrix"][rid]["sales_return"]
    # instalasi lama: penanda belum ada → pemegang `approve` diberi `post` (hari pertama sama)
    await db.permission_settings.update_one({"id": "default"}, {"$pull": {"migrations_applied": MIGRATION_ID}})
    out = await migrate_rqc_post_permission()
    assert rid in out["diberi"], out
    rec = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    assert "post" in rec["matrix"][rid]["sales_return"] and MIGRATION_ID in rec["migrations_applied"]
    for peran in ("admin", "manager", "finance"):
        assert "post" in rec["defaults_applied"][peran]["sales_return"], peran
    jejak = await db.audit_logs.find_one({"action": "role_return_post_permission_migrated"}, {"_id": 0})
    assert jejak and rid in str(jejak), jejak
    # Admin mencabut `post` → migrasi jalan lagi → tetap tercabut (penanda)
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"permissions": {"sales_return": ["view", "approve"]}})
    assert r.status_code == 200, r.text
    assert await migrate_rqc_post_permission() == {"diberi": []}
    rec = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    assert "post" not in rec["matrix"][rid]["sales_return"]


# ═══ U6 — pilihan per roll qc2 (sebelum Finance memproses) ══════════════════════════════════════════════════════════
async def test_RQC4_U6_opsi_qc2(klien, kepala_admin, dunia, retur_a):
    r1, r2 = dunia["rolls"]["R1"]["id"], dunia["rolls"]["R2"]["id"]
    r = await klien.get(url(retur_a), headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved" and r.json()["mode"] is True
    rows = {x["roll_id"]: x for x in r.json()["rows"]}
    for rid, klaim in ((r1, 100), (r2, 50)):   # qty = klaim (panjang SJ / perkiraan disetujui), bukan hasil QC
        row = rows[rid]
        assert (row["claim_qty"], row["actual_qty"]) == (klaim, klaim), row
        o = {x["value"]: x for x in row["options"]}
        assert o["refund"]["ok"] is True and o["store_credit"]["ok"] is True, o   # tanpa terima/QC (R2 di sales)
        assert (o["cutloss"]["ok"], o["cutloss"]["why"]) == (False, WHY_CUTLOSS), o
        assert (o["reject"]["ok"], o["reject"]["why"]) == (False, WHY_TOLAK), o


# ═══ U5 — pratinjau tanpa tulisan ═══════════════════════════════════════════════════════════════════════════════════
async def test_RQC4_U5_pratinjau_tanpa_tulis(klien, kepala_admin, db, dunia, retur_a):
    r1, r2 = dunia["rolls"]["R1"]["id"], dunia["rolls"]["R2"]["id"]
    r = await klien.post(url(retur_a, "preview"), headers=kepala_admin, json={"rolls": [
        {"roll_id": r1, "outcome": "store_credit"}, {"roll_id": r2, "outcome": "store_credit"}]})
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["net_amount"], p["ppn_amount"], p["gross_amount"]) == (7_500_000, 825_000, 8_325_000), p
    assert (p["cogs_amount"], p["cogs_stock"], p["cogs_transit"]) == (4_500_000, 3_000_000, 1_500_000), p
    rolls = {x["roll_id"]: x for x in p["rolls"]}
    assert (rolls[r1]["unit_cost"], rolls[r1]["base_unit_cost"], rolls[r1]["cogs"]) == (30_000, 30_000, 3_000_000)
    assert (rolls[r2]["unit_cost"], rolls[r2]["base_unit_cost"], rolls[r2]["cogs"]) == (30_000, 30_000, 1_500_000)
    jur = {ln["account_code"]: (ln["debit"], ln["credit"]) for ln in p["journal"] if ln["account_code"] == TRANSIT}
    assert jur == {TRANSIT: (1_500_000, 0)}, p["journal"]
    assert await db.return_transit_values.count_documents({"return_id": retur_a}) == 0
    assert await db.credit_notes.count_documents({"return_id": retur_a}) == 0
    doc = await retur(db, retur_a)
    assert doc["status"] == "approved" and not doc.get("settlements"), doc


# ═══ U3 — angka nota kredit (contoh §7) ═════════════════════════════════════════════════════════════════════════════
async def test_RQC4_U3_angka_nota_kredit(klien, kepala_admin, db, dunia, retur_a):
    from services import gl_service as gl
    from services import store_credit_service as sc
    r1, r2 = dunia["rolls"]["R1"]["id"], dunia["rolls"]["R2"]["id"]
    saldo_awal = await sc.balance(dunia["sari"]["id"], KSC)
    # selisih rekonsiliasi persediaan PT sebelum Finance (data benih aplikasi uji sudah berselisih; pola PK-27 `rekon`)
    BAG["rekon_awal"] = (await gl.inventory_reconciliation([KSC]))["rows"][0]
    sebelum = await retur(db, retur_a)
    tahap = (sebelum["goods_stage"], sebelum["goods_counts"])
    assert tahap == ("with_holder", {"with_holder": 1, "at_warehouse": 1}), tahap
    r = await proses_uang(klien, kepala_admin, retur_a, {r1: "store_credit", r2: "store_credit"})
    assert r.status_code == 200, r.text
    doc = await retur(db, retur_a)
    assert doc["status"] == "credit_settled" and doc["outcome"] == "store_credit", doc["status"]
    [cn] = await db.credit_notes.find({"return_id": retur_a}, {"_id": 0}).to_list(5)
    assert (cn["net_amount"], cn["ppn_amount"], cn["gross_amount"]) == (7_500_000, 825_000, 8_325_000), cn
    assert cn["gl_status"] == "posted" and cn["cogs_amount"] == 4_500_000, cn
    assert round(await sc.balance(dunia["sari"]["id"], KSC) - saldo_awal, 2) == 8_325_000
    assert (doc["goods_stage"], doc["goods_counts"]) == tahap   # Finance tidak mengubah tahap barang
    assert "saga_lock" not in doc and doc["settlements"][0]["status"] == "done", doc
    BAG["sid_a"] = doc["settlements"][0]["id"]


# ═══ U4 — HPP terbagi menurut lokasi saat stok ditulis ══════════════════════════════════════════════════════════════
async def test_RQC4_U4_hpp_terbagi_menurut_lokasi(db, dunia, retur_a):
    from services import gl_service as gl
    from services import inspection_service as ins
    r1, r2 = dunia["rolls"]["R1"], dunia["rolls"]["R2"]
    [je] = await jurnal_dari("sales_return", f"{retur_a}:{BAG['sid_a']}")
    assert akun_jurnal(je) == {"4-1000": (7_500_000, 0), "2-1200": (825_000, 0), "2-1450": (0, 8_325_000),
                               "1-1300": (3_000_000, 0), TRANSIT: (1_500_000, 0), "5-1000": (0, 4_500_000)}, je
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert (roll["status"], roll["unit_cost"], roll["base_unit_cost"]) == ("quarantine", 30_000, 30_000), roll
    assert roll["return_intake"]["state"] == "valued" and roll["grade"] == "A", roll
    [tv] = await db.return_transit_values.find({"return_id": retur_a}, {"_id": 0}).to_list(5)
    assert (tv["roll_id"], tv["roll_no"], tv["qty"], tv["unit_cost"], tv["amount"], tv["status"]) == (
        r2["id"], r2["roll_no"], 50, 30_000, 1_500_000, "open"), tv
    assert tv["id"] == f"rtv_{retur_a}_{r2['id']}_{BAG['sid_a']}" and tv["entity_id"] == KSC, tv
    assert not await db.inventory_rolls.find_one({"return_intake.source_roll_id": r2["id"]})   # R2 belum masuk stok
    plan = (await retur(db, retur_a))["settlements"][0]["plan"]
    assert (plan["cogs_amount"], plan["cogs_stock"], plan["cogs_transit"]) == (4_500_000, 3_000_000, 1_500_000)
    # buku besar persediaan bergerak sama dengan nilai roll (R1 +3.000.000 di kedua sisi): selisih PT tidak bergeser
    rekon, awal = (await gl.inventory_reconciliation([KSC]))["rows"][0], BAG["rekon_awal"]
    assert round(rekon["subledger_value"] - awal["subledger_value"], 2) == 3_000_000, (awal, rekon)
    assert round(rekon["gl_balance"] - awal["gl_balance"], 2) == 3_000_000, (awal, rekon)
    assert rekon["difference"] == awal["difference"], (awal, rekon)
    assert round(await saldo_akun(TRANSIT, KSC), 2) == await transit_terbuka()   # Σ transit open = saldo 1-1320
    assert await ins.spk_for_ref(ins.KIND_RETURN_CUSTOMER, retur_a, ins.OPEN_STATUSES)   # SPK tetap untuk Rancamalang
    assert await vdi().inv_rqc_01(db) == []


# ═══ U7 — kontrak posting (02 §1): periode tertutup, jurnal dipaksa gagal, ulang ═════════════════════════════════════
async def test_RQC4_U7_kontrak_posting(klien, h_sales, kepala_admin, db, dunia, paksa_jurnal_gagal):
    from services.book_date import tanggal_buku
    b1 = dunia["rolls"]["B1"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "B1", "hangtag_ok": False}])
    await setujui(klien, kepala_admin, ret["id"], ack_flags=True, ack_note="hangtag lepas, kain baik")
    rid = ret["id"]
    tutup = await tutup_periode(KSC, tanggal_buku()[:7])
    try:
        r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit"})
        assert r.status_code == 409, r.text
    finally:
        await buka_periode(tutup["id"])
    assert await db.return_transit_values.count_documents({"return_id": rid}) == 0
    assert await db.credit_notes.count_documents({"return_id": rid}) == 0
    doc = await retur(db, rid)
    assert doc["status"] == "approved" and not doc.get("settlements") and "saga_lock" not in doc, doc
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="sales_return") as gagal:
        r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit"})
        assert r.status_code == 200, r.text
    assert len(gagal) == 1
    [cn] = await db.credit_notes.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert cn["gl_status"] == "failed" and cn["gross_amount"] == 555_000, cn
    doc = await retur(db, rid)
    sid = doc["settlements"][0]["id"]
    # catatan kondisi hangtag (KLR-08) tidak diminta lagi di Finance: salinan `approval_ack` pemutus
    cond = doc["decision"]["condition_decision"]
    assert (cond["source"], cond["note"], cond["checklist"]["hangtag_missing"]) == (
        "approval_ack", "hangtag lepas, kain baik", True), cond
    assert await jurnal_dari("sales_return", f"{rid}:{sid}") == []
    for _ in range(2):   # ulang dua kali → tetap satu jurnal, satu baris transit
        r = await klien.post(url(rid, f"{sid}/complete"), headers=kepala_admin)
        assert r.status_code == 200, r.text
    [je] = await jurnal_dari("sales_return", f"{rid}:{sid}")
    assert akun_jurnal(je)[TRANSIT] == (300_000, 0) and "1-1300" not in akun_jurnal(je), je
    assert (await db.credit_notes.find_one({"id": cn["id"]}, {"_id": 0}))["gl_status"] == "posted"
    [tv] = await db.return_transit_values.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert (tv["roll_id"], tv["amount"], tv["status"]) == (b1["id"], 300_000, "open"), tv
    assert round(await saldo_akun(TRANSIT, KSC), 2) == await transit_terbuka()
    BAG["ret_b"], BAG["sid_b"] = rid, sid


# ═══ U10 — pendaratan nilai transit: jurnal tahan-gagal, ulang dari panel, langkah stok diulang tidak menggandakan ════
async def test_RQC4_U10_pendaratan_transit_ulang(klien, kepala_admin, db, dunia, paksa_jurnal_gagal):
    """B1 (transit 300.000 dari U7) dipindai diterima di GDJ sesudah nota kredit. Langkah stok penyelesaian diulang
    (pola "Lengkapi") → baris transit `open` + karantina terbuka → didaratkan: roll dinilai 10 × 30.000, jurnal
    Dr 1-1300 300.000 / Cr 1-1320 300.000. Jurnal pendaratan dipaksa gagal → `gl_status failed` di baris transit → panel
    Posting Gagal → ulang → satu jurnal; ulang langkah stok lagi → tidak ada jurnal / nilai baru."""
    from services import return_qc2_stock as rq2
    b1 = dunia["rolls"]["B1"]
    rid, sid = BAG["ret_b"], BAG["sid_b"]
    await pindai(klien, kepala_admin, rid, "received", b1["roll_no"], dunia["gdj"])
    roll = await db.inventory_rolls.find_one({"id": b1["id"]}, {"_id": 0})
    assert (roll["return_intake"]["state"], roll["unit_cost"]) == ("received", 0), roll   # Task 5 memasang kaitnya
    ret = await retur(db, rid)
    rolls = ret["settlements"][0]["plan"]["rolls"]
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="return_transit_landing") as gagal:
        figs = await rq2.value_at_credit(ret, sid, rolls, {"name": "uji"}, sekarang=JAM)
    assert len(gagal) == 1 and figs == {"cogs_stock": 0.0, "cogs_transit": 300_000}, figs   # pembagian tetap
    tv = await db.return_transit_values.find_one({"return_id": rid}, {"_id": 0})
    assert (tv["status"], tv["value_state"], tv["gl_status"], tv["landed_warehouse_id"]) == (
        "landed", "done", "failed", dunia["gdj"]), tv
    assert tv["landed_at"] == tv["valued_at"] == JAM, tv   # waktu tersuntik
    roll = await db.inventory_rolls.find_one({"id": b1["id"]}, {"_id": 0})
    assert (roll["return_intake"]["state"], roll["unit_cost"], roll["length_remaining"]) == ("valued", 30_000, 10), roll
    panel = (await klien.get("/api/finance/posting-failures", headers=kepala_admin,
                             params={"kind": "return_transit_value", "page_size": 200})).json()
    baris = next(x for x in panel["items"] if x["id"] == tv["id"])
    assert (baris["amount"], baris["link"]["focus_id"]) == (300_000, rid), baris
    r = await klien.post(f"/api/finance/posting-failures/return_transit_value/{tv['id']}/retry", headers=kepala_admin)
    assert r.status_code == 200, r.text
    for _ in range(2):   # ulang langkah stok / pendaratan → idempoten
        await rq2.value_at_credit(await retur(db, rid), sid, rolls, {"name": "uji"})
        await rq2.land_transit(await retur(db, rid), tv, "uji")
    [je] = await jurnal_dari("return_transit_landing", tv["id"])
    assert akun_jurnal(je) == {"1-1300": (300_000, 0), TRANSIT: (0, 300_000)}, je
    tv = await db.return_transit_values.find_one({"return_id": rid}, {"_id": 0})
    assert (tv["status"], tv["gl_status"], tv["journal_entry_id"]) == ("landed", "posted", je["id"]), tv
    assert await db.inventory_rolls.count_documents({"return_intake.source_roll_id": b1["id"]}) == 1
    assert round(await saldo_akun(TRANSIT, KSC), 2) == await transit_terbuka()


# ═══ U8 — retur lama tetap izin `approve` (M6) ═════════════════════════════════════════════════════════════════════
async def test_RQC4_U8_retur_lama_izin_approve(klien, akun, sesi, peran_tanpa_acuan, db, dunia):
    from dependencies import DENIED_HEADER, denied_message
    from core_utils import now_iso
    rx = dunia["rolls"]["RX"]
    so = dunia["so"]["lain"]
    sr = uid("sr")
    await db.sales_returns.insert_one({
        "id": sr, "number": f"RJ/RQC4/{sr[-6:]}", "entity_id": KSC, "status": "inspected", "order_id": so["id"],
        "order_number": so["number"], "customer_id": dunia["lain"]["id"], "customer_name": "Toko Lain",
        "attachments": [{"id": "att_rqc4", "name": "foto.jpg"}], "created_at": now_iso(),
        "roll_locations": {rx["id"]: {"stage": "received", "warehouse_id": dunia["gdj"]}},
        "items": [{"product_id": dunia["produk"], "product_name": "Kain Uji RQC", "quantity_returned": 50,
                   "unit": "yard", "condition": "ok", "reason": "salah warna", "roll_ids": [rx["id"]],
                   "roll_qtys": {rx["id"]: 50}, "inspection": {"grade": "A", "roll_results": {
                       rx["id"]: {"grade": "A", "actual_qty": 50, "condition": "ok"}}}}]})
    h_post = await sesi(await akun(await peran_tanpa_acuan({"sales_return": ["view", "post"]}, label="RQC4 post")))
    h_lihat = await sesi(await akun(await peran_tanpa_acuan({"sales_return": ["view"]}, label="RQC4 lihat")))
    for h in (h_post, h_lihat):   # tanpa `approve` (dengan / tanpa `post`) → kalimat & header 403 lama persis
        for jalur in (url(sr), url(sr, "preview"), url(sr, "rst_x/complete")):
            r = await klien.post(jalur, headers=h, json={"rolls": [{"roll_id": rx["id"], "outcome": "store_credit"}]})
            assert r.status_code == 403 and r.headers.get(DENIED_HEADER) == "sales_return.approve", (jalur, r.text)
            assert r.json()["detail"] == denied_message([("sales_return", "approve")]), (jalur, r.text)
    assert (await retur(db, sr))["status"] == "inspected"
    h_apv = await sesi(await akun(await peran_tanpa_acuan({"sales_return": ["view", "approve"]}, label="RQC4 apv")))
    r = await proses_uang(klien, h_apv, sr, {rx["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    doc = await retur(db, sr)
    assert doc["status"] == "credit_settled" and "flow" not in doc and "goods_stage" not in doc, doc
    plan = doc["settlements"][0]["plan"]
    assert "cogs_stock" not in plan and "cogs_transit" not in plan and "unit_cost" not in plan["rolls"][0], plan
    [je] = await jurnal_dari("sales_return", f"{sr}:{doc['settlements'][0]['id']}")
    assert akun_jurnal(je)["1-1300"] == (1_500_000, 0) and TRANSIT not in akun_jurnal(je), je
    assert await db.return_transit_values.count_documents({"return_id": sr}) == 0
    roll = await db.inventory_rolls.find_one({"id": rx["id"]}, {"_id": 0})
    assert (roll["status"], roll["unit_cost"]) == ("quarantine", 30_000), roll


# ═══ U9 — roll Diskon tidak bisa diambil/diterima (carry Task 3) ═══════════════════════════════════════════════════
async def test_RQC4_U9_roll_diskon_tidak_dipindai(klien, sesi, kepala_admin, db, dunia):
    from services import return_qc2_flow as qflow
    d3 = await dunia_rqc(db)
    b1, b2 = d3["rolls"]["B1"], d3["rolls"]["B2"]
    h3 = await sesi(d3["sales"])
    [ret] = await buat_qc2(klien, h3, d3, [{"kode": "B1"}, {"kode": "B2"}])
    await setujui(klien, kepala_admin, ret["id"])
    rid = ret["id"]
    # Penyelesaian pertama memutus B2 "Diskon" (barang tetap di pelanggan); B1 belum diputus → retur tetap `approved`.
    await db.sales_returns.update_one({"id": rid}, {"$set": {f"roll_outcomes.{b2['id']}": {
        "settlement_id": "rst_uji", "seq": 1, "outcome": "discount", "outcome_label": "Diskon", "credit_amount": 100_000,
        "qty_stock": 0.0, "qty_cut": 0.0, "qty_back": 0.0, "back_pending": False}}})
    assert await qflow.refresh_goods_stage(rid) == "at_customer"
    tolak = {"code": "ROLL_TIDAK_KEMBALI",
             "message": f"Roll {b2['roll_no']} diputus Diskon — barangnya tidak kembali, tidak di-QC."}
    r = await klien.post(f"/api/sales-returns/{rid}/qc2/pickup", headers=h3,
                         json={"codes": [b2["roll_no"]], "holder_type": "sales"})
    assert r.status_code == 409 and r.json()["detail"] == tolak, r.text
    r = await klien.post(f"/api/sales-returns/{rid}/journey/scan", headers=kepala_admin,
                         json={"stage": "received", "codes": [b2["roll_no"]], "warehouse_id": d3["gdj"]})
    assert r.status_code == 409 and r.json()["detail"] == tolak, r.text
    assert not (await retur(db, rid)).get("roll_locations")
    await ambil(klien, h3, rid, b1["roll_no"])   # roll yang ditunggu tetap bisa diambil
    doc = await retur(db, rid)
    assert list(doc["roll_locations"]) == [b1["id"]] and doc["goods_counts"] == {"with_holder": 1}, doc
    assert await vdi().inv_rqc_01(db) == []
