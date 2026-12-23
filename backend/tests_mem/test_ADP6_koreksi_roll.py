"""ADAPTASI P4 — Ubah data roll (ERP + C5) + cetak ulang label (`roll_correction_service.correct_roll`,
`roll_adjust_service.adjust_roll_qty`; spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.5).

    python -m pytest backend/tests_mem/test_ADP6_koreksi_roll.py -n 0 -q
"""
import uuid
from typing import Any, Dict

import pytest

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
ALASAN = "salah ukur saat terima"


def _id(awal: str) -> str:
    return f"{awal}_adp6{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def adaptasi_kanda(aplikasi):
    from services import config_resolver
    await config_resolver.set_value("inventory.mode_adaptasi", True, scope_type="entity", scope_id=KANDA,
                                    reason="uji ADP6 mode adaptasi", actor="uji")
    return KANDA


async def _gudang(db, kapasitas_b: int = 0, satu_lot_b: bool = False) -> Dict[str, Any]:
    t = uuid.uuid4().hex[:6]
    bins = {k: f"bin_adp6_{t}_{k}" for k in ("A", "B")}
    wh = {"id": f"wh_adp6_{t}", "code": f"A6-{t}", "name": f"Gudang Uji A6 {t}", "roles": ["storage"],
          "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
          "zones": [{"id": f"zone_adp6_{t}", "name": "Zona Z", "code": "Z", "racks": [
              {"id": f"rack_adp6_{t}", "name": "Rak R", "code": "R",
               "bins": [{"id": bid, "code": f"{k}-{t}", "name": k,
                         **({"capacity_rolls": kapasitas_b} if k == "B" and kapasitas_b else {}),
                         **({"rules": {"single_lot": True}} if k == "B" and satu_lot_b else {})}
                        for k, bid in bins.items()]}]}]}
    await db.warehouses.insert_one(dict(wh))
    return {"id": wh["id"], "bins": bins, "codes": {k: f"{k}-{t}" for k in bins}}


async def _roll(db, *, entitas: str = KSC, panjang: float = 55.0, lot: str = "LOT 7", gudang=None, cetak: bool = True,
                harga: float = 10000.0, pid: str = "") -> Dict[str, Any]:
    from services import rfid_print_service as rps
    from services.roll_service import create_inbound_roll
    if not pid:
        pid = _id("prod")
        await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid}", "base_unit": "yard",
                                      "grade": "A", "harga_pokok": harga, "status": "active"})
    wh = gudang or await _gudang(db)
    roll = await create_inbound_roll(pid, wh["id"], entitas, panjang, lot=lot, dye_lot=lot, unit_cost=harga,
                                     bin_id=wh["bins"]["A"])
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"bin_code": wh["codes"]["A"]}})
    roll = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    if cetak:   # label sudah pernah dicetak dengan isi saat ini
        await rps.record_label_prints([{"roll_id": roll["id"], "qty": panjang, "unit": "yard"}], kind="qr_label",
                                      channel="browser", actor_name="uji")
    return {**roll, "_wh": wh}


def _exp(roll: Dict[str, Any]) -> Dict[str, Any]:
    return {"length_remaining": roll["length_remaining"], "lot": roll.get("dye_lot") or roll.get("lot"),
            "grade": roll.get("grade"), "bin_id": roll.get("bin_id")}


async def _koreksi(klien, h, roll, changes, *, reason=ALASAN, expected=None):
    return await klien.post(f"/api/inventory/rolls/{roll['id']}/correct", headers=h,
                            json={"changes": changes, "reason": reason, "expected": expected or _exp(roll)})


async def _saldo(db, roll) -> float:
    b = await db.inventory_balances.find_one({"product_id": roll["product_id"], "warehouse_id": roll["warehouse_id"],
                                              "owner_entity_id": roll["owner_entity_id"]}, {"_id": 0}) or {}
    return float(b.get("on_hand_qty") or 0)


async def test_qty_mode_adaptasi_tanpa_jurnal(klien, sesi, db, adaptasi_kanda):
    h = await sesi("admin@kainnusantara.id", entitas=KANDA)
    roll = await _roll(db, entitas=KANDA)
    saldo, jurnal = await _saldo(db, roll), await db.journal_entries.count_documents({})
    r = await _koreksi(klien, h, roll, {"qty": "50"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["applied"] == ["qty"] and out["adaptasi"] is True and out["label_outdated"] is True, out
    assert out["roll"]["length_remaining"] == 50 and out["journal_id"] is None
    movs = await db.inventory_movements.find({"roll_id": roll["id"], "movement_type": "roll_correction"},
                                             {"_id": 0}).to_list(10)
    assert len(movs) == 1 and movs[0]["quantity"] == -5 and movs[0]["adaptasi"] is True, movs
    assert movs[0]["qty_rolls"] == 0 and movs[0]["source_doc_type"] == "roll_correction" and movs[0]["reason"] == ALASAN
    assert movs[0]["source_document"] == out["number"] and out["number"].startswith(f"KOR-{roll['roll_no']}-")
    assert round(saldo - await _saldo(db, roll), 4) == 5
    assert await db.journal_entries.count_documents({}) == jurnal, "mode adaptasi: tanpa jurnal"


async def test_qty_mode_mati_berjurnal_sama_opname(klien, kepala_admin, db):
    roll = await _roll(db, harga=10000.0)
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["adaptasi"] is False and out["journal_id"], out
    je = await db.journal_entries.find_one({"id": out["journal_id"]}, {"_id": 0})
    assert je["source_type"] == "cycle_count_variance", je
    baris = {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]}
    assert baris == {("5-9500", 50000.0, 0.0), ("1-1300", 0.0, 50000.0)}, baris   # 5 × HPP roll
    mov = await db.inventory_movements.find_one({"roll_id": roll["id"], "movement_type": "roll_correction"}, {"_id": 0})
    assert mov["adaptasi"] is False and mov["quantity"] == -5
    dok = await db.roll_corrections.find_one({"id": out["id"]}, {"_id": 0})
    assert (dok["status"], dok["gl_status"], dok["journal_entry_id"], out["gl_status"]) == (
        "applied", "posted", out["journal_id"], "posted"), dok
    assert dok["before"]["length_remaining"] == 55 and dok["after"]["length_remaining"] == 50 and dok["reason"] == ALASAN


async def test_jurnal_gagal_tahan_gagal(klien, kepala_admin, db, paksa_jurnal_gagal):
    """Jurnal lewat `post_durable`: gagal → koreksi stok tetap berlaku, dokumen koreksi `gl_status: failed` + rencana."""
    roll = await _roll(db)
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="cycle_count_variance"):
        r = await _koreksi(klien, kepala_admin, roll, {"qty": 50})
    assert r.status_code == 200 and r.json()["gl_status"] == "failed" and r.json()["journal_id"] is None, r.text
    dok = await db.roll_corrections.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert dok["gl_status"] == "failed" and dok["gl_plan"]["amount_signed"] == -50000 and dok["gl_error"], dok
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}))["length_remaining"] == 50


async def test_qty_nol_consumed_tag_pensiun(klien, kepala_admin, db):
    roll = await _roll(db)
    tag = _id("rtag")
    await db.rfid_tags.insert_one({"id": tag, "epc": f"E2A0ADP6{uuid.uuid4().hex[:16]}".upper(), "status": "active",
                                   "roll_id": roll["id"]})
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"rfid_tag_id": tag}})
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 0})
    assert r.status_code == 200, r.text
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert after["status"] == "consumed" and after["length_remaining"] == 0 and after["rfid_tag_id"] is None
    assert after["status_history"][-1]["from"] == "available" and after["status_history"][-1]["ref_type"] == "roll_correction"
    assert (await db.rfid_tags.find_one({"id": tag}, {"_id": 0}))["status"] == "retired"
    mov = await db.inventory_movements.find_one({"roll_id": roll["id"], "movement_type": "roll_correction"}, {"_id": 0})
    assert mov["quantity"] == -55 and mov["qty_rolls"] == -1
    assert "correction_op" not in after, "kunci koreksi dilepas"


async def test_expected_basi_409(klien, kepala_admin, db):
    roll = await _roll(db)
    basi = _exp(roll)
    assert (await _koreksi(klien, kepala_admin, roll, {"qty": 54}, expected=basi)).status_code == 200
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 53}, expected=basi)   # staf kedua masih melihat 55
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert d["code"] == "ROLL_CHANGED" and d["roll"]["length_remaining"] == 54 and d["roll"]["lot"] == "LOT 7"
    assert await db.inventory_movements.count_documents({"roll_id": roll["id"], "movement_type": "roll_correction"}) == 1


async def test_roll_dicadangkan_ditolak(klien, kepala_admin, db):
    from services.roll_service import reserve_specific_rolls
    roll = await _roll(db)
    so = _id("so")
    await db.sales_orders.insert_one({"id": so, "number": "SO-ADP6-R", "entity_id": KSC, "status": "confirmed"})
    await reserve_specific_rolls([{"roll_id": roll["id"]}], {"type": "sales_order", "id": so})
    roll = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50})
    assert r.status_code == 409 and "SO-ADP6-R" in r.json()["detail"]["message"], r.text
    assert "lepas dulu" in r.json()["detail"]["message"].lower()


async def test_lot_pindah(klien, kepala_admin, db):
    roll = await _roll(db, lot="LOT 7")
    lama = roll["lot_id"]
    r = await _koreksi(klien, kepala_admin, roll, {"lot": "LOT 8"})
    assert r.status_code == 200, r.text
    assert r.json()["applied"] == ["lot"] and r.json()["label_outdated"] is True, r.json()
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert after["dye_lot"] == "LOT 8" and after["lot_id"] != lama
    old = await db.inventory_lots.find_one({"id": lama}, {"_id": 0})
    new = await db.inventory_lots.find_one({"id": after["lot_id"]}, {"_id": 0})
    assert (old["roll_count"], old["qty_remaining"]) == (0, 0) and (new["roll_count"], new["qty_remaining"]) == (1, 55)
    assert "LOT 8" in (new.get("legacy_lot_codes") or []) or new.get("dye_lot") == "LOT 8"
    mov = await db.inventory_movements.find_one({"roll_id": roll["id"], "movement_type": "roll_correction"}, {"_id": 0})
    assert (mov["quantity"], mov["from_lot"], mov["to_lot"], mov["lot_id"]) == (0, "LOT 7", "LOT 8", after["lot_id"])


async def test_grade_lewat_grade_service(klien, kepala_admin, db):
    roll = await _roll(db)
    r = await _koreksi(klien, kepala_admin, roll, {"grade": "B"})
    assert r.status_code == 200, r.text
    assert r.json()["label_outdated"] is True and r.json()["label_outdated_fields"] == ["grade"]
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    g = after["grade_history"][-1]
    assert (after["grade"], g["grade_before"], g["grade_after"], g["source"], g["reason"]) == ("B", "A", "B", "roll_correction", ALASAN)


async def test_bin_putaway_asal_tujuan(klien, kepala_admin, db):
    roll = await _roll(db)
    wh = roll["_wh"]
    r = await _koreksi(klien, kepala_admin, roll, {"bin_id": wh["bins"]["B"]})
    assert r.status_code == 200, r.text
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert after["bin_id"] == wh["bins"]["B"] and r.json()["label_outdated"] is False   # rak tidak tercetak di label
    mov = await db.inventory_movements.find_one({"roll_id": roll["id"], "movement_type": "putaway"}, {"_id": 0})
    assert (mov["from_bin_code"], mov["to_bin_code"], mov["source_doc_type"], mov["reason"]) == (
        wh["codes"]["A"], wh["codes"]["B"], "roll_correction", ALASAN), mov
    assert mov["id"] in r.json()["movement_ids"]


async def test_produk_tidak_bisa_diubah(klien, kepala_admin, db):
    roll = await _roll(db)
    r = await _koreksi(klien, kepala_admin, roll, {"product_id": "prod_lain", "qty": 50})
    assert r.status_code == 400 and "K-OPN-06" in r.json()["detail"]["message"], r.text
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}))["length_remaining"] == 55


async def test_alasan_wajib(klien, kepala_admin, db):
    roll = await _roll(db)
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50}, reason="abc")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "REASON_REQUIRED", r.text
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 55})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "NO_CHANGE", r.text


async def test_izin_correct_roll_wajib(klien, akun, sesi, peran_tanpa_acuan, db):
    roll = await _roll(db)
    lihat = await akun(await peran_tanpa_acuan({"inventory": ["view"]}), entitas=(KSC,))
    r = await _koreksi(klien, await sesi(lihat), roll, {"qty": 50})
    assert r.status_code == 403, r.text


# ── Handheld C5 ─────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def hh(klien, kepala_admin, akun, sesi, db):
    wh = await _gudang(db)
    r = await klien.post("/api/handheld/devices", headers=kepala_admin,
                         json={"name": "C5 Uji ADP6", "warehouse_id": wh["id"], "code": "C5-ADP6", "scope_level": "warehouse"})
    assert r.status_code == 200, r.text
    operator = await akun("warehouse", entitas=(KSC,))
    return {"kepala": {"Authorization": (await sesi(operator))["Authorization"], "X-Device-Key": r.json()["api_key"]},
            "wh": wh}


async def test_handheld_correct_idempoten(klien, hh, db):
    roll = await _roll(db, gudang=hh["wh"])
    badan = {"changes": {"qty": "52,5"}, "reason": ALASAN, "expected": _exp(roll)}
    kepala = {**hh["kepala"], "Idempotency-Key": f"adp6-{uuid.uuid4()}"}
    r1 = await klien.post(f"/api/handheld/rolls/{roll['id']}/correct", headers=kepala, json=badan)
    r2 = await klien.post(f"/api/handheld/rolls/{roll['id']}/correct", headers=kepala, json=badan)
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    a, b = r1.json(), r2.json()
    assert (a["replay"], b["replay"]) == (False, True) and a["roll"]["length_remaining"] == 52.5
    assert {k: v for k, v in a.items() if k != "replay"} == {k: v for k, v in b.items() if k != "replay"}
    assert await db.inventory_movements.count_documents({"roll_id": roll["id"], "movement_type": "roll_correction"}) == 1
    r = await klien.post(f"/api/handheld/rolls/{roll['id']}/correct", json=badan,
                         headers={**hh["kepala"], "Idempotency-Key": f"adp6-{uuid.uuid4()}"})   # data lama, kunci baru
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_CHANGED", r.text
    assert r.json()["detail"]["roll"]["length_remaining"] == 52.5
    r = await klien.post(f"/api/handheld/rolls/{roll['id']}/correct", headers=hh["kepala"], json=badan)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"


async def test_handheld_correct_luar_cakupan_404(klien, hh, db):
    roll = await _roll(db)                                   # gudang di luar cakupan perangkat
    r = await klien.post(f"/api/handheld/rolls/{roll['id']}/correct", json={"changes": {"qty": 1}, "reason": ALASAN,
                                                                             "expected": _exp(roll)},
                         headers={**hh["kepala"], "Idempotency-Key": f"adp6-{uuid.uuid4()}"})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "ROLL_NOT_FOUND", r.text


async def test_handheld_reprint_buat_job(klien, hh, db):
    """KODE Task 8 (ruling R-T8a) — Cetak ulang label C5 untuk roll ber-tag RFID hidup = GANTI TAG (EPC baru ditulis &
    diverifikasi, tag lama pensiun), bukan label teks di stok berchip. Kontrak jawaban C5 0.5.0-lab tetap."""
    from pembantu_prn import larik_tapis

    async def _bertag():
        roll = await _roll(db, gudang=hh["wh"])
        tag, epc = _id("rtag"), f"E2A0ADP6{uuid.uuid4().hex[:16]}".upper()
        await db.rfid_tags.insert_one({"id": tag, "epc": epc, "status": "active", "roll_id": roll["id"],
                                       "owner_entity_id": KSC, "warehouse_id": roll["warehouse_id"]})
        await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"rfid_tag_id": tag}})
        return roll, tag, epc
    from pembantu_prn import printer_siap
    roll, tag, epc = await _bertag()
    # KODE perbaikan I-1 — printer RFID gudang belum siap → DITOLAK sebelum tag lama dipensiunkan (galat terstruktur C5
    # `{detail: {code, message, retryable}}`, penolakan final: kunci baru saat ditekan lagi)
    for kepala in (hh["kepala"], {**hh["kepala"], "Idempotency-Key": f"rpl-{uuid.uuid4()}"}):
        with larik_tapis():
            r = await klien.post(f"/api/handheld/rolls/{roll['id']}/reprint-label", headers=kepala, json={})
        assert r.status_code == 409, r.text
        d = r.json()["detail"]
        assert (d["code"], d["retryable"]) == ("PRINTER_TIDAK_SIAP", False) and "Tag lama TIDAK diganti" in d["message"], d
        assert (await db.rfid_tags.find_one({"id": tag}, {"_id": 0}))["status"] == "active"
        assert await db.rfid_print_jobs.count_documents({"items.roll_id": roll["id"]}) == 0
    await printer_siap(db, hh["wh"]["id"])
    with larik_tapis():
        r = await klien.post(f"/api/handheld/rolls/{roll['id']}/reprint-label", headers=hh["kepala"], json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert set(out) == {"status", "job_id", "job_number", "printer_state", "printer_warning"}, out   # kontrak C5
    assert out["status"] == "applied" and out["job_number"] and out["printer_state"] == "ready" \
        and not out["printer_warning"], out
    job = await db.rfid_print_jobs.find_one({"id": out["job_id"]}, {"_id": 0})
    assert (job["kind"], job["source"], job["reason_code"]) == ("rfid_tag", "retag", "data_changed")
    assert job["items"][0]["epc"] != epc and job["items"][0]["tag_born"] is True
    lama = await db.rfid_tags.find_one({"id": tag}, {"_id": 0})
    assert (lama["status"], lama["retire_reason"]) == ("retired", "replaced:data_changed")
    assert await db.rfid_print_jobs.count_documents({"kind": "text_reprint", "items.roll_id": roll["id"]}) == 0
    # dengan Idempotency-Key: kirim ulang = hasil tersimpan diputar ulang, tidak ada job ganda
    roll2, tag2, _ = await _bertag()
    kepala = {**hh["kepala"], "Idempotency-Key": f"rpl-{uuid.uuid4()}"}
    with larik_tapis():
        r1 = await klien.post(f"/api/handheld/rolls/{roll2['id']}/reprint-label", headers=kepala, json={})
        r2 = await klien.post(f"/api/handheld/rolls/{roll2['id']}/reprint-label", headers=kepala, json={})
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    assert (r1.json()["replay"], r2.json()["replay"], r2.json()["job_id"]) == (False, True, r1.json()["job_id"])
    assert await db.rfid_print_jobs.count_documents({"items.roll_id": roll2["id"]}) == 1


async def test_info_roll_memuat_koreksi(klien, kepala_admin, db):
    """Riwayat & dokumen info roll (Task 5) menyebut koreksi; label perlu dicetak ulang."""
    roll = await _roll(db)
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50, "grade": "B"})
    assert r.status_code == 200, r.text
    info = (await klien.get(f"/api/inventory/rolls/{roll['id']}/journey-timeline", headers=kepala_admin)).json()
    kor = [e for e in info["events"] if e["kind"] == "correction"]
    assert kor and kor[0]["qty_delta"] == -5 and kor[0]["doc_number"] == r.json()["number"], kor
    kor_doc = [d for d in info["documents"] if d["type"] == "roll_correction"]
    assert [(d["number"], d["status"], d["status_label"]) for d in kor_doc] == [(r.json()["number"], "applied", "Tersimpan")]
    assert info["roll"]["label_outdated"] is True and info["can_correct"] is True


# ══ Perbaikan tinjauan 1a2c3ae6 ═══════════════════════════════════════════════════════════════════════════════════
async def test_jurnal_gagal_diulang_hasil_tunggal(klien, kepala_admin, db, paksa_jurnal_gagal):
    """02_STANDAR P3: jurnal koreksi yang gagal tampil di panel Posting Gagal, diulang → tepat satu jurnal."""
    roll = await _roll(db)
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="cycle_count_variance"):
        r = await _koreksi(klien, kepala_admin, roll, {"qty": 50})
    assert r.status_code == 200 and r.json()["gl_status"] == "failed", r.text
    cid, nomor = r.json()["id"], r.json()["number"]
    panel = (await klien.get("/api/finance/posting-failures", params={"kind": "roll_correction"},
                             headers=kepala_admin)).json()
    baris = [x for x in panel["items"] if x["id"] == cid]
    assert baris and baris[0]["number"] == nomor and baris[0]["amount"] == 50000, panel
    u = await klien.post(f"/api/finance/posting-failures/roll_correction/{cid}/retry", headers=kepala_admin)
    assert u.status_code == 200, u.text
    jes = await db.journal_entries.find({"source_type": "cycle_count_variance", "source_id": cid,
                                         "status": {"$ne": "void"}}, {"_id": 0}).to_list(5)
    assert len(jes) == 1 and {(ln["account_code"], ln["debit"]) for ln in jes[0]["lines"]} == {
        ("5-9500", 50000.0), ("1-1300", 0.0)}
    dok = await db.roll_corrections.find_one({"id": cid}, {"_id": 0})
    assert dok["gl_status"] == "posted" and dok["journal_entry_id"] == jes[0]["id"]
    u2 = await klien.post(f"/api/finance/posting-failures/roll_correction/{cid}/retry", headers=kepala_admin)
    assert u2.status_code == 404, u2.text            # sudah terposting — ulang kedua tidak menggandakan
    assert await db.journal_entries.count_documents({"source_type": "cycle_count_variance", "source_id": cid}) == 1


async def test_rak_penuh_ditolak_sebelum_tulisan_pertama(klien, kepala_admin, db):
    """Aturan rak (kapasitas penuh) diperiksa SEBELUM qty/jurnal — tidak ada koreksi setengah."""
    wh = await _gudang(db, kapasitas_b=1)
    lain = await _roll(db, gudang=wh, cetak=False)
    await db.inventory_rolls.update_one({"id": lain["id"]}, {"$set": {"bin_id": wh["bins"]["B"], "bin_code": wh["codes"]["B"]}})
    roll = await _roll(db, gudang=wh)
    jurnal = await db.journal_entries.count_documents({})
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50, "bin_id": wh["bins"]["B"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "BIN_CAPACITY_FULL", r.text
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert after["length_remaining"] == 55 and after["bin_id"] == wh["bins"]["A"] and "correction_op" not in after
    assert await db.inventory_movements.count_documents({"roll_id": roll["id"], "movement_type": "roll_correction"}) == 0
    assert await db.roll_corrections.count_documents({"roll_id": roll["id"]}) == 0
    assert await db.journal_entries.count_documents({}) == jurnal


async def test_gagal_sesudah_sebagian_detail_dan_audit(klien, kepala_admin, db, monkeypatch):
    """Langkah sesudah lot gagal (galat tak terduga di langkah qty; B-8: lot lebih dulu) → galat membawa nomor
    koreksi, `applied`, `status: partial`; dokumen koreksi & baris audit tetap ditulis."""
    from fastapi import HTTPException
    from services import roll_adjust_service as adj

    async def _gagal(*_a, **_k):
        raise HTTPException(status_code=409, detail={"code": "UJI_GAGAL", "message": "qty uji gagal"})
    monkeypatch.setattr(adj, "adjust_roll_qty", _gagal)
    roll = await _roll(db)
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50, "lot": "LOT 9"})
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert (d["code"], d["status"], d["applied"]) == ("UJI_GAGAL", "partial", ["lot"]) and d["number"].startswith("KOR-"), d
    assert d["roll"]["lot"] == "LOT 9" and d["roll"]["length_remaining"] == 55 and d["label_outdated"] is True
    dok = await db.roll_corrections.find_one({"id": d["correction_id"]}, {"_id": 0})
    assert (dok["status"], dok["applied"], dok["error"]) == ("partial", ["lot"], "qty uji gagal")
    log = await db.audit_logs.find_one({"action": "roll_corrected", "entity_id": roll["id"]}, {"_id": 0})
    assert log and log["after"]["status"] == "partial" and log["after"]["applied"] == ["lot"], log
    assert "correction_op" not in await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})


async def test_grade_bs_mode_adaptasi_turun_nilai_tanpa_jurnal(klien, sesi, db, adaptasi_kanda):
    """Mode adaptasi: A → BS menurunkan nilai roll dengan aturan BS yang sama (`inventory.bs_nilai_sisa_pct`) TANPA
    jurnal; roll bertanda; penurunan manual berikutnya tidak menurunkan dua kali."""
    from services import bs_nilai
    h = await sesi("admin@kainnusantara.id", entitas=KANDA)
    roll = await _roll(db, entitas=KANDA, harga=10000.0)
    pct = await bs_nilai.nilai_sisa_pct(KANDA)
    jurnal = await db.journal_entries.count_documents({})
    r = await _koreksi(klien, h, roll, {"grade": "BS"})
    assert r.status_code == 200, r.text
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert after["grade"] == "BS" and after["unit_cost"] == round(10000.0 * pct / 100, 6), after
    assert after["bs_nilai_turun_tanpa_jurnal"] is True and after["bs_nilai_turun_tanpa_jurnal_pada"]
    assert after["bs_nilai"]["tanpa_jurnal"] is True
    doc = await db.bs_penurunan_nilai.find_one({"roll_id": roll["id"]}, {"_id": 0})
    assert (doc["status"], doc["gl_status"], doc["tanpa_jurnal"]) == ("done", "not_required", True), doc
    assert await db.journal_entries.count_documents({}) == jurnal, "mode adaptasi: tanpa jurnal"
    lagi = await bs_nilai.turunkan_nilai([roll["id"]], sumber="manual", ref={"type": "manual", "id": "uji_adp6"},
                                         actor={"name": "uji"}, cek_akses=False)
    assert lagi == [] and (await db.inventory_rolls.find_one({"id": roll["id"]}))["unit_cost"] == after["unit_cost"]


async def test_grade_bs_mode_mati_berjurnal_seperti_biasa(klien, kepala_admin, db):
    roll = await _roll(db, harga=10000.0)
    r = await _koreksi(klien, kepala_admin, roll, {"grade": "BS"})
    assert r.status_code == 200, r.text
    doc = await db.bs_penurunan_nilai.find_one({"roll_id": roll["id"]}, {"_id": 0})
    assert doc and doc["gl_status"] == "posted" and not doc.get("tanpa_jurnal"), doc
    assert await db.journal_entries.count_documents({"source_type": "bs_penurunan_mutu", "source_id": doc["id"]}) == 1
    assert not (await db.inventory_rolls.find_one({"id": roll["id"]})).get("bs_nilai_turun_tanpa_jurnal")


async def test_handheld_roll_busy_tidak_disimpan(klien, hh, db):
    """ROLL_BUSY (koreksi lain memegang kunci) = galat sementara: tidak disimpan, kunci sama diulang sesudahnya → sukses."""
    from core_utils import now_iso
    roll = await _roll(db, gudang=hh["wh"])
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"correction_op": {"id": "rcor_lain", "at": now_iso()}}})
    badan = {"changes": {"qty": 50}, "reason": ALASAN, "expected": _exp(roll)}
    kepala = {**hh["kepala"], "Idempotency-Key": f"adp6-{uuid.uuid4()}"}
    r = await klien.post(f"/api/handheld/rolls/{roll['id']}/correct", headers=kepala, json=badan)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_BUSY", r.text
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$unset": {"correction_op": ""}})   # koreksi lain selesai
    r = await klien.post(f"/api/handheld/rolls/{roll['id']}/correct", headers=kepala, json=badan)
    assert r.status_code == 200 and r.json()["replay"] is False and r.json()["roll"]["length_remaining"] == 50, r.text


async def test_c5_info_lalu_koreksi_pakai_expected(klien, hh, db):
    """Info roll membawa `expected` PERSIS (lot = teks lot persis, bukan nomor lot ERP) + `aturan_koreksi`."""
    roll = await _roll(db, gudang=hh["wh"])
    info = (await klien.get(f"/api/handheld/rolls/{roll['id']}/info", headers=hh["kepala"])).json()
    assert info["expected"] == {"length_remaining": 55, "lot": "LOT 7", "grade": "A", "bin_id": hh["wh"]["bins"]["A"]}
    assert info["roll"]["lot"] != "LOT 7", "kartu: nomor lot ERP"
    assert info["aturan_koreksi"] == {"alasan_min": 5, "status_boleh": ["available", "quarantine", "hold", "blocked",
                                                                         "damaged"]}
    r = await klien.post(f"/api/handheld/rolls/{roll['id']}/correct", json={
        "changes": {"qty": 54}, "reason": ALASAN, "expected": info["expected"]},
        headers={**hh["kepala"], "Idempotency-Key": f"adp6-{uuid.uuid4()}"})
    assert r.status_code == 200, r.text


async def test_grade_tidak_menimpa_regrade_bersamaan(klien, kepala_admin, db, monkeypatch):
    """Grade disimpan dengan CAS (kunci + grade yang dilihat): regrade QC di sela tidak ditimpa → 409 + sebagian."""
    from services import roll_adjust_service as adj
    asli = adj.adjust_roll_qty

    async def _qty_lalu_regrade(*a, **k):
        out = await asli(*a, **k)
        await db.inventory_rolls.update_one({"id": a[0]["id"]}, {"$set": {"grade": "C"}})   # regrade QC bersamaan
        return out
    monkeypatch.setattr(adj, "adjust_roll_qty", _qty_lalu_regrade)
    roll = await _roll(db)
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50, "grade": "B"})
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert (d["code"], d["status"], d["applied"]) == ("ROLL_CHANGED", "partial", ["qty"]) and d["roll"]["grade"] == "C"
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["grade"] == "C"


async def test_catatan_cek_kunci(klien, kepala_admin, db, monkeypatch):
    from services import roll_adjust_service as adj
    asli = adj.adjust_roll_qty

    async def _qty_lalu_kunci_hilang(*a, **k):
        out = await asli(*a, **k)
        await db.inventory_rolls.update_one({"id": a[0]["id"]}, {"$unset": {"correction_op": ""}})
        return out
    monkeypatch.setattr(adj, "adjust_roll_qty", _qty_lalu_kunci_hilang)
    roll = await _roll(db)
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50, "note": "catatan baru"})
    assert r.status_code == 409 and r.json()["detail"]["applied"] == ["qty"], r.text
    assert not (await db.inventory_rolls.find_one({"id": roll["id"]})).get("note")


async def test_zona_beku_ditolak(klien, kepala_admin, db):
    roll = await _roll(db)
    sid = _id("cc")
    await db.cycle_count_sessions.insert_one({"id": sid, "name": "Daftar uji ADP6", "mode": "registration",
                                              "warehouse_id": roll["warehouse_id"], "status": "running",
                                              "freeze": {"active": True, "mode": "warehouse"}})
    try:
        r = await _koreksi(klien, kepala_admin, roll, {"qty": 50})
    finally:
        await db.cycle_count_sessions.delete_one({"id": sid})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "REGISTRATION_FREEZE", r.text
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["length_remaining"] == 55


async def test_periode_tertutup_ditolak(klien, kepala_admin, db, paksa_jurnal_gagal):
    from services.book_date import tanggal_buku
    roll = await _roll(db)
    async with paksa_jurnal_gagal("periode", entity_id=KSC, period_key=tanggal_buku()[:7]):
        r = await _koreksi(klien, kepala_admin, roll, {"qty": 50})
    assert r.status_code == 409, r.text
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["length_remaining"] == 55


async def test_roll_dipindah_dan_status_tidak_boleh(klien, kepala_admin, db):
    roll = await _roll(db)
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"active_movement": {"id": "pa_uji"}}})
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_MOVING", r.text
    roll2 = await _roll(db)
    await db.inventory_rolls.update_one({"id": roll2["id"]}, {"$set": {"status": "wip"}})
    r = await _koreksi(klien, kepala_admin, roll2, {"qty": 50})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_NOT_PHYSICAL", r.text
    assert "WIP" in r.json()["detail"]["message"]


async def test_mode_tak_terbaca_503_tanpa_tulisan(klien, kepala_admin, db, monkeypatch):
    """Pengaturan mode adaptasi tak terbaca → 503, tidak ada koreksi/jurnal (tidak diam-diam dianggap mati)."""
    from services import config_resolver
    asli = config_resolver.value_of

    async def _rusak(key, *a, **k):
        if key == "inventory.mode_adaptasi":
            raise RuntimeError("penyimpanan pengaturan rusak (uji)")
        return await asli(key, *a, **k)
    monkeypatch.setattr(config_resolver, "value_of", _rusak)
    roll = await _roll(db)
    jurnal = await db.journal_entries.count_documents({})
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "MODE_ADAPTASI_TAK_TERBACA", r.text
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["length_remaining"] == 55
    assert await db.journal_entries.count_documents({}) == jurnal


# ══ Perbaikan tinjauan ulang 6292d2e4 ═════════════════════════════════════════════════════════════════════════════
async def test_handheld_5xx_tidak_disimpan(klien, hh, db, monkeypatch):
    """Galat sistem (5xx) sesudah kunci = TIDAK disimpan `once()`: kunci sama diulang sesudah gangguan → berhasil."""
    from services import roll_adjust_service as adj
    asli, n = adj.adjust_roll_qty, {"k": 0}

    async def _sekali_rusak(*a, **k):
        n["k"] += 1
        if n["k"] == 1:
            raise RuntimeError("gangguan penyimpanan (uji)")
        return await asli(*a, **k)
    monkeypatch.setattr(adj, "adjust_roll_qty", _sekali_rusak)
    roll = await _roll(db, gudang=hh["wh"])
    badan = {"changes": {"qty": 50}, "reason": ALASAN, "expected": _exp(roll)}
    kepala = {**hh["kepala"], "Idempotency-Key": f"adp6-{uuid.uuid4()}"}
    r = await klien.post(f"/api/handheld/rolls/{roll['id']}/correct", headers=kepala, json=badan)
    assert r.status_code == 500, r.text
    d = r.json()["detail"]
    assert (d["code"], d["status"], d["applied"]) == ("CORRECTION_FAILED", "failed", []) and d["number"], d
    r = await klien.post(f"/api/handheld/rolls/{roll['id']}/correct", headers=kepala, json=badan)
    assert r.status_code == 200 and r.json()["replay"] is False and r.json()["roll"]["length_remaining"] == 50, r.text


async def test_galat_sistem_sesudah_sebagian_500_berjejak(klien, kepala_admin, db, monkeypatch):
    from services import roll_adjust_service as adj

    async def _rusak(*_a, **_k):
        raise RuntimeError("galat tak terduga (uji)")
    monkeypatch.setattr(adj, "adjust_roll_qty", _rusak)
    roll = await _roll(db)
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50, "lot": "LOT 9"})
    assert r.status_code == 500, r.text
    d = r.json()["detail"]
    assert (d["code"], d["status"], d["applied"]) == ("CORRECTION_FAILED", "partial", ["lot"]), d
    assert d["number"].startswith("KOR-") and d["correction_id"] and d["roll"]["lot"] == "LOT 9"
    dok = await db.roll_corrections.find_one({"id": d["correction_id"]}, {"_id": 0})
    assert dok["status"] == "partial" and "galat tak terduga" in dok["error"]


async def test_batal_di_tengah_tercatat(db, monkeypatch):
    """Permintaan dibatalkan (task.cancel) sesudah lot berlaku (langkah qty sedang jalan): dokumen koreksi `partial` +
    audit tetap ditulis, kunci dilepas, lalu pembatalan diteruskan."""
    import asyncio
    from services import roll_adjust_service as adj
    from services import roll_correction_service as rcor
    masuk = asyncio.Event()

    async def _lambat(*_a, **_k):
        masuk.set()
        await asyncio.sleep(30)
    monkeypatch.setattr(adj, "adjust_roll_qty", _lambat)
    roll = await _roll(db)
    task = asyncio.create_task(rcor.correct_roll(
        roll["id"], changes={"qty": 50, "lot": "LOT 9"}, reason=ALASAN, expected=_exp(roll),
        actor={"id": "user_admin_01", "name": "Budi Santoso"}, source="erp"))
    await asyncio.wait_for(masuk.wait(), 10)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    dok = await db.roll_corrections.find_one({"roll_id": roll["id"]}, {"_id": 0})
    assert (dok["status"], dok["applied"], dok["error"]) == ("partial", ["lot"], rcor.PESAN_PUTUS), dok
    log = await db.audit_logs.find_one({"action": "roll_corrected", "entity_id": roll["id"]}, {"_id": 0})
    assert log and log["after"]["status"] == "partial"
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert after["dye_lot"] == "LOT 9" and after["length_remaining"] == 55 and "correction_op" not in after


async def test_lot_dan_rak_single_lot_dua_arah(klien, kepala_admin, db):
    """Bin `single_lot`: PERIKSA rak memakai lot BARU (diproyeksikan tanpa membuat) — sama dengan penilaian `place_roll`."""
    wh = await _gudang(db, satu_lot_b=True)
    isi = await _roll(db, gudang=wh, lot="LOT 8", cetak=False)              # bin B sudah berisi lot "LOT 8"
    await db.inventory_rolls.update_one({"id": isi["id"]}, {"$set": {"bin_id": wh["bins"]["B"], "bin_code": wh["codes"]["B"]}})
    roll = await _roll(db, gudang=wh, lot="LOT 7", pid=isi["product_id"])
    # (1) lot diubah KE lot yang sudah ada di bin → boleh (dulu ditolak karena PERIKSA memakai lot lama)
    r = await _koreksi(klien, kepala_admin, roll, {"lot": "LOT 8", "bin_id": wh["bins"]["B"]})
    assert r.status_code == 200 and r.json()["applied"] == ["lot", "bin_id"], r.text
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert (after["lot"], after["bin_id"]) == (isi["lot"], wh["bins"]["B"])
    # (2) roll lain ber-lot sama dengan isi bin, diubah ke lot BARU + pindah ke bin itu → ditolak SEBELUM tulisan apa pun
    kedua = await _roll(db, gudang=wh, lot="LOT 8", pid=isi["product_id"])
    r = await _koreksi(klien, kepala_admin, kedua, {"lot": "LOT 9", "bin_id": wh["bins"]["B"]})
    assert r.status_code == 400, r.text
    tetap = await db.inventory_rolls.find_one({"id": kedua["id"]}, {"_id": 0})
    assert (tetap["dye_lot"], tetap["bin_id"]) == ("LOT 8", wh["bins"]["A"])
    assert await db.roll_corrections.count_documents({"roll_id": kedua["id"]}) == 0
    assert not await db.inventory_lots.find_one({"legacy_lot_codes": "LOT 9", "product_id": isi["product_id"]})


async def _beku_bin(db, roll, bin_id):
    sid = _id("cc")
    await db.cycle_count_sessions.insert_one({"id": sid, "name": "Daftar uji ADP6 rak", "mode": "registration",
                                              "warehouse_id": roll["warehouse_id"], "status": "running",
                                              "freeze": {"active": True, "mode": "bins", "bin_ids": [bin_id]}})
    return sid


async def test_kode_rak_c5_zona_beku_ditolak_sebelum_tulisan(klien, kepala_admin, db):
    roll = await _roll(db)
    wh = roll["_wh"]
    sid = await _beku_bin(db, roll, wh["bins"]["B"])
    try:
        r = await _koreksi(klien, kepala_admin, roll, {"qty": 50, "bin_id": wh["codes"]["B"]})
    finally:
        await db.cycle_count_sessions.delete_one({"id": sid})
    assert 400 <= r.status_code < 500 and r.json()["detail"]["code"] == "REGISTRATION_FREEZE", r.text
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert after["length_remaining"] == 55 and after["bin_id"] == wh["bins"]["A"] and "correction_op" not in after
    assert await db.roll_corrections.count_documents({"roll_id": roll["id"]}) == 0
    assert await db.inventory_movements.count_documents({"roll_id": roll["id"], "movement_type": {"$in": ["putaway", "roll_correction"]}}) == 0


async def test_kode_rak_c5_tanpa_beku_pindah(klien, kepala_admin, db):
    roll = await _roll(db)
    wh = roll["_wh"]
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50, "bin_id": wh["codes"]["B"]})
    assert r.status_code == 200, r.text
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert after["bin_id"] == wh["bins"]["B"] and after["length_remaining"] == 50
    mov = await db.inventory_movements.find_one({"roll_id": roll["id"], "movement_type": "putaway"}, {"_id": 0})
    assert (mov["from_bin_code"], mov["to_bin_code"]) == (wh["codes"]["A"], wh["codes"]["B"]), mov


async def test_kode_rak_tak_dikenal_400_tanpa_tulisan(klien, kepala_admin, db):
    roll = await _roll(db)
    r = await _koreksi(klien, kepala_admin, roll, {"qty": 50, "bin_id": "TIDAK-ADA-RAK"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "BIN_INVALID", r.text
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert after["length_remaining"] == 55 and after["bin_id"] == roll["bin_id"] and "correction_op" not in after
    assert await db.roll_corrections.count_documents({"roll_id": roll["id"]}) == 0


# ── Tinjauan akhir I1 / B-8: pindah lot membelah saldo tingkat lot; qty + lot → qty di lot baru ──────────────────────
async def _ringkas_lot(klien, h, pid, **x):
    from services.book_date import tanggal_buku
    hari = tanggal_buku(None)
    r = await klien.get("/api/inventory/movement-report/summary", headers=h,
                        params={"dari": hari[:8] + "01", "sampai": hari, "product_id": pid, **x})
    assert r.status_code == 200, r.text
    return r.json()


async def test_B8_pindah_lot_saldo_per_lot_tanpa_selisih(klien, kepala_admin, db):
    """Roll 55 masuk lot "LOT 7" → Ubah data lot → "LOT 8": ringkasan per lot = lot 7: masuk 55, keluar 55, akhir 0,
    roll akhir 0; lot 8: masuk 55, akhir 55, roll akhir 1; selisih buku 0 keduanya, tanpa peringatan SELISIH_BUKU.
    Tingkat produk: masuk 55 saja (pindah lot = 0). Saringan lot lama/baru (rincian, kartu stok) ikut membelahnya."""
    roll = await _roll(db, lot="LOT 7", cetak=False)
    lama = roll["lot"]
    r = await _koreksi(klien, kepala_admin, roll, {"lot": "LOT 8"})
    assert r.status_code == 200, r.text
    mov = await db.inventory_movements.find_one({"roll_id": roll["id"], "movement_type": "roll_correction"}, {"_id": 0})
    baru = (await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}))["lot"]
    assert (mov["quantity"], mov["lot_move_qty"], mov["from_lot_code"], mov["to_lot_code"]) == (0, 55, lama, baru), mov
    pid = roll["product_id"]
    per_lot = await _ringkas_lot(klien, kepala_admin, pid, per="lot")
    seg = {x["lot"]: x for x in per_lot["rows"]}
    assert set(seg) == {lama, baru}, per_lot["rows"]
    assert (seg[lama]["masuk"], seg[lama]["keluar"], seg[lama]["saldo_akhir"], seg[lama]["roll_akhir"]) == (55, 55, 0, 0)
    assert (seg[baru]["masuk"], seg[baru]["keluar"], seg[baru]["saldo_akhir"], seg[baru]["roll_akhir"]) == (55, 0, 55, 1)
    assert seg[lama]["selisih_buku"] == 0 and seg[baru]["selisih_buku"] == 0
    assert [p for p in per_lot["peringatan"] if p["kode"] == "SELISIH_BUKU" and p.get("product_id") == pid] == []
    assert (seg[lama]["lot_label"], seg[baru]["lot_label"]) == ("LOT 7", "LOT 8")
    produk = _baris_produk(await _ringkas_lot(klien, kepala_admin, pid), pid)
    assert (produk["masuk"], produk["keluar"], produk["saldo_akhir"], produk["selisih_buku"]) == (55, 0, 55, 0)
    for teks, qty in (("LOT 7", -55), ("LOT 8", 55)):
        s = _baris_produk(await _ringkas_lot(klien, kepala_admin, pid, lot=teks), pid)
        assert s["selisih_buku"] == 0 and s["saldo_akhir"] == (0 if teks == "LOT 7" else 55), (teks, s)
        from services.book_date import tanggal_buku
        hari = tanggal_buku(None)
        rows = (await klien.get("/api/inventory/movement-report/rows", headers=kepala_admin, params={
            "dari": hari[:8] + "01", "sampai": hari, "product_id": pid, "lot": teks})).json()["rows"]
        koreksi = [x for x in rows if x["movement_type"] == "roll_correction"]
        assert [x["quantity"] for x in koreksi] == [qty], (teks, rows)
        kartu = (await klien.get("/api/inventory/stock-card", headers=kepala_admin, params={
            "dari": hari[:8] + "01", "sampai": hari, "product_id": pid, "lot": teks})).json()
        assert kartu["saldo_akhir"] == (0 if teks == "LOT 7" else 55) and kartu["selisih_buku"] == 0, kartu
        assert kartu["rows"][-1]["saldo_berjalan"] == kartu["saldo_akhir"]


def _baris_produk(data, pid):
    hit = [x for x in data["rows"] if x["product_id"] == pid]
    assert len(hit) == 1, data["rows"]
    return hit[0]


async def test_B8_qty_dan_lot_sekaligus_qty_di_lot_baru(klien, kepala_admin, db):
    """Qty 55 → 50 DAN lot 7 → 8 dalam satu permintaan: lot pindah dulu (55 ke lot 8), lalu −5 tercatat di lot 8."""
    roll = await _roll(db, lot="LOT 7", cetak=False)
    lama = roll["lot"]
    r = await _koreksi(klien, kepala_admin, roll, {"qty": "50", "lot": "LOT 8"})
    assert r.status_code == 200, r.text
    assert r.json()["applied"] == ["lot", "qty"], r.json()
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    movs = {m["id"].rsplit("_", 1)[-1]: m async for m in db.inventory_movements.find(
        {"roll_id": roll["id"], "movement_type": "roll_correction"}, {"_id": 0})}
    assert (movs["lot"]["lot_move_qty"], movs["lot"]["from_lot_code"]) == (55, lama)
    assert (movs["qty"]["quantity"], movs["qty"]["lot"], movs["qty"]["lot_id"]) == (-5, after["lot"], after["lot_id"])
    seg = {x["lot"]: x for x in (await _ringkas_lot(klien, kepala_admin, roll["product_id"], per="lot"))["rows"]}
    assert (seg[lama]["saldo_akhir"], seg[lama]["selisih_buku"]) == (0, 0), seg
    assert (seg[after["lot"]]["masuk"], seg[after["lot"]]["keluar"], seg[after["lot"]]["saldo_akhir"],
            seg[after["lot"]]["selisih_buku"]) == (55, 5, 50, 0), seg


# ── Tinjauan akhir m1: reservasi yang mendarat di tengah koreksi → 409, tidak ada yang ditimpa ───────────────────────
async def test_m1_reservasi_di_tengah_koreksi_409(klien, kepala_admin, db, monkeypatch):
    from services import roll_adjust_service as adj
    roll = await _roll(db, cetak=False)
    asli = adj.adjust_roll_qty

    async def _sela(cur, *a, **k):   # SO mencadangkan roll sesudah kunci koreksi diambil, sebelum tulisan qty
        await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {
            "reserved_ref": {"type": "sales_order", "id": "so_adp6_sela", "number": "SO-SELA"}, "status": "reserved"}})
        return await asli(cur, *a, **k)
    monkeypatch.setattr(adj, "adjust_roll_qty", _sela)
    r = await _koreksi(klien, kepala_admin, roll, {"qty": "50"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_CHANGED", r.text
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert after["length_remaining"] == 55 and not after.get("correction_op"), after
    assert await db.inventory_movements.count_documents({"roll_id": roll["id"], "movement_type": "roll_correction"}) == 0


async def test_m1_lot_dan_grade_cas_memeriksa_status(klien, kepala_admin, db, monkeypatch):
    """Status roll berubah di tengah (mis. ditahan QC) → tulisan lot/grade tidak berlaku (409)."""
    from services import lot_service
    roll = await _roll(db, cetak=False)
    asli = lot_service.resolve_or_create

    async def _sela(*a, **k):
        await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"status": "hold"}})
        return await asli(*a, **k)
    monkeypatch.setattr(lot_service, "resolve_or_create", _sela)
    r = await _koreksi(klien, kepala_admin, roll, {"lot": "LOT 9"})
    assert r.status_code == 409, r.text
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    assert after["dye_lot"] == "LOT 7" and after["status"] == "hold"


# ── Tinjauan akhir m4: cetak ulang C5 memeriksa sesi operator seperti Ubah data ─────────────────────────────────────
async def test_m4_cetak_ulang_c5_operator_lain_409(klien, hh, db):
    roll = await _roll(db, gudang=hh["wh"])
    tag = _id("rtag")
    await db.rfid_tags.insert_one({"id": tag, "epc": "E2A0ADP6000000000000ABCD9999", "status": "active",
                                   "roll_id": roll["id"], "encoded_at": "2026-12-03T01:00:00+00:00"})
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"rfid_tag_id": tag}})
    url = f"/api/handheld/rolls/{roll['id']}/reprint-label"
    r = await klien.post(url, headers=hh["kepala"], json={"user_id": "user_orang_lain"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "OPERATOR_MISMATCH", r.text
    r = await klien.post(url, headers=hh["kepala"], json={"operator_session_id": "hop_bukan_milik"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "OPERATOR_MISMATCH", r.text
    assert await db.rfid_print_jobs.count_documents({"items.roll_id": roll["id"]}) == 0
