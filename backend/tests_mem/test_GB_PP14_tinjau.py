"""PP-14 dan PP-15, sesudah tinjauan: rekening dibandingkan dengan yang terakhir berlaku, mutasi yang mungkin membayar tagihan lama, jatah harian yang pulih begitu
pembayarannya batal, nomor faktur yang sama di tahun lain, uang retur yang ditanya lagi saat keluar, dan kembar yang dicatat bersamaan."""
import asyncio

import pytest

from pembantu_g6c import NILAI, SISA, pesanan, retur_dua, uang
from pembantu_pp12 import KSC, hari, uid
from pembantu_rqc import dunia_rqc, larik_bertapis, nyalakan_qc2
from test_GB_PP13_potongan_ditawarkan import JT, bayar, buat_kontrabon, buat_tagihan, d, mutasi  # noqa: F401
from test_GB_PP14_uang_keluar import _kas, atur, m  # noqa: F401

pytestmark = pytest.mark.anyio
TETAP = {"X-Tetap-Catat": "1"}


# ═══ 1. Pembandingnya rekening yang terakhir pernah berlaku ═══════════════════════════════════════════════════════════════════
@pytest.fixture
def rek_pemasok(m):   # noqa: F811
    async def simpan(nomor, bank="BCA"):
        lama = (await m["db"].suppliers.find_one({"id": m["sup"]})).get("bank")
        r = await m["k"].patch(f"/api/suppliers/{m['sup']}", headers=m["h"], json={"data": {"bank": {"bank_name": bank if nomor else "", "account_no": nomor,
                                                                                                         "account_holder": "PT A" if nomor else ""}}, "dilihat": {"bank": lama}})
        assert r.status_code == 200, r.text
        return (await m["k"].get(f"/api/suppliers/{m['sup']}/rekening-tujuan", headers=m["h_b"])).json()["baru_diganti"]
    return simpan


async def test_rekening_pemasok_pembandingnya_yang_terakhir_berlaku(db, m, rek_pemasok):   # noqa: F811
    assert await rek_pemasok("1111222233") is None          # pertama kali diisi: memang belum pernah punya
    await rek_pemasok("")
    t = await rek_pemasok("9999888877")
    assert t and (t["dulu"], t["kini"]) == ("BCA ••••2233", "BCA ••••8877"), t
    kabar = await db.notifications.find({"type": "rekening_diganti", "ref": {"$regex": m["sup"]}, "recipient_user": m["b"]["id"]}).to_list(None)
    assert any("8877" in k["body"] and "2233" in k["body"] for k in kabar), kabar
    r = await m["k"].get(f"/api/suppliers/{m['sup']}", headers=m["h_b"])
    assert "1111222233" not in r.text      # nomor lama tidak pernah dibuka lagi


async def test_rekening_pemasok_tanda_yang_masih_baru_tetap(rek_pemasok):
    await rek_pemasok("1111222233")
    await rek_pemasok("")
    assert await rek_pemasok("1111222233") is None          # nomornya sama
    assert (await rek_pemasok("9999888877"))["dulu"] == "BCA ••••2233"
    await rek_pemasok("")
    t = await rek_pemasok("9999888877")
    assert t and t["dulu"] == "BCA ••••2233", t


async def test_beda_spasi_dan_tanda_baca_bukan_penggantian(db, m, rek_pemasok):   # noqa: F811
    await rek_pemasok("1111222233")
    assert await rek_pemasok("1111-2222.33") is None and await rek_pemasok("1111 2222 33") is None
    assert not await db.notifications.find_one({"type": "rekening_diganti", "ref": {"$regex": m["sup"]}})
    assert (await rek_pemasok("1111222234"))["dulu"] == "BCA ••••2233"


async def test_rekening_terakhir_tidak_bisa_diekspor():
    from services import export_registry as er
    assert "rekening_terakhir" in er.EXCLUDED


async def test_rekening_pemasok_data_lama(db, m, rek_pemasok):   # noqa: F811
    """Data sebelum catatan ini ada: dibaca dari jejak perubahannya."""
    await rek_pemasok("1111222233")
    await rek_pemasok("")
    await db.suppliers.update_one({"id": m["sup"]}, {"$unset": {"rekening_diganti": ""}})
    t = await rek_pemasok("9999888877")
    assert t and t["dulu"] == "BCA ••••2233", t


async def test_rekening_karyawan_pembandingnya_yang_terakhir_berlaku(db, m, kepala_admin):   # noqa: F811
    from services import rekening_diganti as rd

    async def simpan(emp, nomor):
        kini = await db.hr_employees.find_one({"id": emp})
        r = await m["k"].patch(f"/api/hr/employees/{emp}", headers=kepala_admin, json={"data": {"bank_acc_no": nomor}, "dilihat": {"bank_acc_no": kini.get("bank_acc_no", "")}})
        assert r.status_code == 200, r.text
        return await rd.masih_baru(await db.hr_employees.find_one({"id": emp}), KSC)
    e1, e2, e3 = [uid("emp") for _ in range(3)]
    for e, nomor in ((e1, "1111222233"), (e2, ""), (e3, "")):
        await db.hr_employees.insert_one({"id": e, "name": "Budi PP-14", "entity_id": KSC, "status": "active", "bank_name": "BCA", "bank_acc_no": nomor, "bank_acc_name": "Budi"})
    await simpan(e1, "")
    assert (await simpan(e1, "9999888877"))["dulu"] == "BCA ••••2233"
    assert await simpan(e2, "9999888877") is None             # belum pernah punya rekening
    await db.hr_payslips.insert_one({"id": uid("ps"), "run_id": uid("pr"), "employee_id": e3, "period": "2026-11", "status": "paid", "net": 1,
                                     "bank": {"bank_name": "BRI", "acc_no": "4444555566", "acc_name": "Budi"}, "created_at": hari(-30)})
    assert (await simpan(e3, "9999888877"))["dulu"] == "BRI ••••5566"   # data lama: nomor terakhir dibaca dari slipnya


# ═══ 2. Mutasi yang dicatat sebagai tagihan biaya baru ══════════════════════════════════════════════════════════════
async def test_mutasi_menyebut_tagihan_terbuka_yang_mirip(db, m, kepala_admin):   # noqa: F811
    from services import config_resolver as cr
    await cr.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, actor="uji", reason="uji PP-15")
    ven = uid("ven")
    await db.suppliers.insert_one({"id": ven, "code": ven.upper(), "name": "PLN PP-15", "entity_id": "all", "vendor_kind": "non_produk", "status": "active", "created_at": hari()})

    async def catat(nominal, h=None):
        ln = await mutasi(m, nominal)
        r = await m["k"].post(f"/api/bank-reconciliation/lines/{ln}/catat", headers={**kepala_admin, **(h or {}), "Idempotency-Key": uid("k")}, json={
            "jenis": "tagihan_biaya_baru", "note": "", "tagihan": {"vendor_id": ven, "bill_date": hari(), "tax_mode": "non_ppn", "ppn_amount": 0,
                                                                  "lines": [{"description": "Listrik", "expense_account_code": "6-4100", "amount": nominal}]}})
        return ln, r
    _, r = await catat(310_000)                                # belum ada yang mirip
    assert r.status_code == 200, r.text
    b = await m["k"].post("/api/expense-bills", headers=kepala_admin, json={"vendor_id": ven, "bill_date": hari(-20), "tax_mode": "non_ppn", "ppn_amount": 0,
                                                                            "lines": [{"description": "Listrik", "expense_account_code": "6-4100", "amount": 420_000}]})
    bid = b.json()["id"]
    assert (await m["k"].post(f"/api/vendor-bills/{bid}/submit", headers=kepala_admin, json={})).json()["status"] == "posted"
    ln, r = await catat(420_000)
    det = r.json()["detail"]
    assert r.status_code == 409 and det["code"] == "MUNGKIN_PEMBAYARAN", r.text
    assert [(x["id"], x["bisa_dibayar"]) for x in det["mirip"]] == [(bid, True)] and b.json()["bill_number"] in det["message"], det
    baris = await db.bank_statement_lines.find_one({"id": ln})
    assert baris["status"] == "unmatched" and "saga_lock" not in baris and not baris.get("dari_mutasi")
    r = await bayar({**m, "h": kepala_admin}, bid, 420_000, bank_line_id=ln)   # "Ini pembayarannya"
    assert r.status_code == 200 and (await db.bank_statement_lines.find_one({"id": ln}))["status"] == "matched", r.text
    _, r = await catat(420_000, TETAP)                         # "Tetap catat baru"
    assert r.status_code == 200, r.text


async def test_mutasi_menyebut_pembayaran_yang_sudah_tercatat(db, m, kepala_admin):   # noqa: F811
    """Tagihannya sudah lunas di aplikasi, kasnya belum dicocokkan: mutasi ini pembayaran itu, bukan tagihan baru."""
    from services import config_resolver as cr
    await cr.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, actor="uji", reason="uji PP-15")
    ven, h = uid("ven"), kepala_admin
    await db.suppliers.insert_one({"id": ven, "code": ven.upper(), "name": "PLN Lunas", "entity_id": "all", "vendor_kind": "non_produk", "status": "active", "created_at": hari()})
    baris = [{"description": "Listrik", "expense_account_code": "6-4100", "amount": 530_000}]
    b = (await m["k"].post("/api/expense-bills", headers=h, json={"vendor_id": ven, "bill_date": hari(-3), "tax_mode": "non_ppn", "ppn_amount": 0, "lines": baris})).json()
    await m["k"].post(f"/api/vendor-bills/{b['id']}/submit", headers=h, json={})
    r = await bayar({**m, "h": h}, b["id"], 530_000)
    kas = r.json()["payments"][0]["cash_txn_id"]

    async def catat():
        ln = await mutasi(m, 530_000)
        return ln, await m["k"].post(f"/api/bank-reconciliation/lines/{ln}/catat", headers={**h, "Idempotency-Key": uid("k")}, json={
            "jenis": "tagihan_biaya_baru", "note": "", "tagihan": {"vendor_id": ven, "bill_date": hari(), "tax_mode": "non_ppn", "ppn_amount": 0, "lines": baris}})
    ln, r = await catat()
    det = r.json()["detail"]
    assert r.status_code == 409 and det["code"] == "MUNGKIN_PEMBAYARAN", r.text
    assert [(x["id"], x["kas_id"], x["bisa_dibayar"]) for x in det["mirip"]] == [(b["id"], kas, False)] and "cocokkan" in det["message"], det
    r = await m["k"].post(f"/api/bank-reconciliation/lines/{ln}/match", headers=h, json={"txn_id": kas})
    assert r.status_code == 200, r.text
    _, r = await catat()                                       # kasnya sudah dicocokkan: mutasi ini uang lain
    assert r.status_code == 200, r.text


# ═══ 4. Slip yang masih memakai rekening lama ═══════════════════════════════════════════════════════════════════════
async def test_daftar_transfer_membedakan_nomor_lama_dan_baru(db, m, kepala_admin):   # noqa: F811
    run = uid("pr")
    await db.hr_payroll_runs.insert_one({"id": run, "number": run, "entity_id": KSC, "period": hari()[:7], "status": "posted", "totals": {"net": 2}})
    tanda = {"at": hari() + "T00:00:00+00:00", "oleh": "Rina", "dulu": "BCA ••••2233", "kini": "BCA ••••8877"}
    for nama, nomor in (("Ani", "1111222233"), ("Budi", "9999888877")):   # slip Ani terbit sebelum rekeningnya diganti
        e = uid("emp")
        await db.hr_employees.insert_one({"id": e, "name": nama, "entity_id": KSC, "status": "active", "bank_name": "BCA", "bank_acc_no": "9999888877", "bank_acc_name": nama,
                                          "rekening_diganti": tanda})
        await db.hr_payslips.insert_one({"id": uid("ps"), "run_id": run, "employee_id": e, "employee_name": nama, "net": 1, "bank": {"bank_name": "BCA", "acc_no": nomor, "acc_name": nama}})
    t = (await m["k"].get(f"/api/hr/payroll/runs/{run}/transfer-list", headers=kepala_admin)).json()
    assert [(x["employee_name"], x["rekening_diganti"]["slip_lama"], x["rekening_diganti"]["kini"]) for x in t["items"]] == \
        [("Ani", True, "BCA ••••8877"), ("Budi", False, "BCA ••••8877")], t
    r = (await m["k"].get(f"/api/hr/payroll/runs/{run}", headers=kepala_admin)).json()
    assert {x["name"]: x["slip_lama"] for x in r["rekening_diganti"]} == {"Ani": True, "Budi": False}
    x = await m["k"].get(f"/api/hr/payroll/runs/{run}/transfer-list/export", headers=kepala_admin)
    import io

    from openpyxl import load_workbook
    baris = [[c for c in b if c is not None] for b in load_workbook(io.BytesIO(x.content)).active.iter_rows(values_only=True)]
    ani = next(b for b in baris if "Ani" in b)
    assert any("rekening lama" in str(c).lower() and "8877" in str(c) for c in ani), ani


# ═══ 5. Per pemasok per hari: yang dibatalkan langsung tidak dihitung ═══════════════════════════════════════════════
async def test_batal_lalu_bayar_lagi_tanpa_menunggu(db, m, atur):   # noqa: F811
    await atur(bayar_hutang__batas_nominal=JT, batas_dihitung="pemasok_hari")
    b1, b2 = [await buat_tagihan(db, m["sup"], 900_000, created_by_id=m["a"]["id"]) for _ in range(2)]
    r = await bayar(m, b1, 900_000)
    assert r.status_code == 200, r.text
    r = await m["k"].post(f"/api/vendor-bills/{b1}/payments/{r.json()['payments'][0]['id']}/void", headers=m["h_b"], json={"notes": "salah rekening"})
    assert r.status_code == 200, r.text
    r = await bayar(m, b2, 900_000)
    assert r.status_code == 200, r.text
    r = await bayar(m, b1, 900_000)                            # b2 sungguh keluar: tetap ditolak, dan tidak disuruh menunggu
    assert r.status_code == 403 and "tunggu" not in r.json()["detail"].lower(), r.text
    assert await _kas(m) == 900_000


async def test_ditolak_tidak_mengosongkan_jatah_yang_pernah_sah(db, m, atur):   # noqa: F811
    """Dokumen yang jatahnya sudah tercatat lalu dinilai lagi dan ditolak: jatah lamanya kembali, bukan hilang."""
    from fastapi import HTTPException

    from services import uang_keluar as uk
    await atur(bayar_hutang__batas_nominal=JT, batas_dihitung="pemasok_hari")
    b = await buat_tagihan(db, m["sup"], 900_000, created_by_id=m["a"]["id"])
    dok, sah = await db.vendor_bills.find_one({"id": b}), [("vendor_bills", {"id": b})]

    async def nilai(nominal):
        await uk.periksa("bayar_hutang", dok, m["a"], entity_id=KSC, nominal=nominal, pengaju=[m["a"]["id"]], pihak=m["sup"], kunci="dok-1", rujukan=sah)
    await nilai(900_000)
    for _ in range(3):
        with pytest.raises(HTTPException):
            await nilai(1_200_000)
    [butir] = (await db[uk.COLL].find_one({"pihak": m["sup"]}))["butir"].values()
    assert butir["nominal"] == 900_000
    assert (await bayar(m, await buat_tagihan(db, m["sup"], 200_000, created_by_id=m["a"]["id"]), 200_000)).status_code == 403


async def test_yang_masih_diproses_disebut_dan_berapa_lama(db, m, atur):   # noqa: F811
    from services import uang_keluar as uk
    await atur(bayar_hutang__batas_nominal=JT, batas_dihitung="pemasok_hari")
    await uk.dinilai("bayar_hutang", entity_id=KSC, nominal=900_000, aktor=m["a"], pihak=m["sup"], kunci="sedang", rujukan=[("cash_transactions", {"id": "belum ada"})])
    b = await buat_tagihan(db, m["sup"], 900_000, created_by_id=m["a"]["id"])
    r = await bayar(m, b, 900_000)
    assert r.status_code == 403 and "2 menit" in r.json()["detail"] and "900.000" in r.json()["detail"], r.text


async def test_tagihan_biaya_batal_langsung_melepas_jatahnya(db, m, atur):   # noqa: F811
    from services import config_resolver as cr
    await cr.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, actor="uji", reason="uji PP-14")
    await atur(tagihan_biaya__min_orang="1", tagihan_biaya__batas_nominal=JT, batas_dihitung="pemasok_hari")
    ven = uid("ven")
    await db.suppliers.insert_one({"id": ven, "code": ven.upper(), "name": "Vendor " + ven, "entity_id": "all", "vendor_kind": "non_produk", "status": "active", "created_at": hari()})

    async def ajukan(nilai):
        r = await m["k"].post("/api/expense-bills", headers=m["h"], json={"vendor_id": ven, "bill_date": hari(), "tax_mode": "non_ppn", "ppn_amount": 0,
                                                                          "lines": [{"description": "Iklan", "expense_account_code": "6-4100", "amount": nilai}]})
        assert r.status_code == 200, r.text
        r = await m["k"].post(f"/api/vendor-bills/{r.json()['id']}/submit", headers=m["h"], json={})
        assert r.status_code == 200, r.text
        return r.json()
    satu = await ajukan(900_000)
    assert satu["status"] == "posted"
    r = await m["k"].post(f"/api/vendor-bills/{satu['id']}/cancel", headers=m["h_b"], json={"notes": "salah vendor", "reason": "salah vendor"})
    assert r.status_code == 200, r.text
    assert (await ajukan(910_000))["status"] == "posted"        # yang pertama sudah batal
    assert (await ajukan(920_000))["status"] == "pending_approval"


# ═══ 6. Nomor yang sama di tahun lain ═══════════════════════════════════════════════════════════════════════════════
async def test_nomor_sama_beda_tahun_diberi_jalan_keluar(db, m):   # noqa: F811
    from fastapi import HTTPException

    from services import isi_tagihan as it
    b = await buat_tagihan(db, m["sup"], 1_000, supplier_invoice_no="INV-001", nomor_kunci=it.kunci_nomor("INV-001"), bill_date="2025-03-04")
    with pytest.raises(HTTPException) as e:
        await it.tolak_nomor_ganda(KSC, m["sup"], "INV-001")
    assert "akhiran" in e.value.detail and "2025" in e.value.detail, e.value.detail
    await db.vendor_bills.update_one({"id": b}, {"$set": {"bill_date": hari()}})
    with pytest.raises(HTTPException) as e:
        await it.tolak_nomor_ganda(KSC, m["sup"], "INV-001")
    assert "akhiran" not in e.value.detail, e.value.detail     # tahun yang sama: hampir selalu faktur yang sama


# ═══ 7. Uang retur ditanya lagi saat keluar ═════════════════════════════════════════════════════════════════════════
@pytest.fixture(scope="module")
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db, _larik):
    w = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return w


async def test_uang_retur_per_roll_ditanya_saat_keluar(db, klien, sesi, akun, kepala_admin, dunia, atur):   # noqa: F811
    a, b = await akun("manager"), await akun("manager")
    ha, hb = await sesi(a), await sesi(b)
    so = {**await retur_dua(klien, await sesi(dunia["sales"]), kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    await db.sales_returns.update_many({"id": {"$in": so["retur"]}}, {"$set": {"created_by": a["name"], "created_by_id": a["id"]}})
    await atur(retur_penjualan__min_orang="2")
    izin = {"$set": {"flow": "qc2"}}
    assert izin
    r = await uang(klien, ha, so, 0)                          # seluruhnya memotong tagihan: tidak ada kas yang keluar
    assert r.status_code == 200, r.text
    r = await uang(klien, ha, so, 1)
    assert r.status_code == 403 and "retur" in r.json()["detail"].lower(), r.text
    dok = await db.sales_returns.find_one({"id": so["retur"][1]})
    assert not dok.get("settlements") and "saga_lock" not in dok
    r = await uang(klien, hb, so, 1)
    assert r.status_code == 200, r.text
    assert await db.cash_transactions.count_documents({"ref_id": {"$regex": so["retur"][1]}, "amount": 2 * NILAI - SISA, "status": {"$ne": "void"}}) == 1


async def test_uang_retur_gaya_lama_ditanya_saat_keluar(db, klien, sesi, akun, dunia, atur):   # noqa: F811
    from core_utils import now_iso
    a, b = await akun("manager"), await akun("manager")
    so, sr = await pesanan(db, dunia), uid("sr")
    await db.sales_returns.insert_one({
        "id": sr, "number": f"RJ/PP14/{sr[-6:]}", "entity_id": KSC, "status": "inspected", "order_id": so["id"], "order_number": so["number"], "customer_id": dunia["sari"]["id"],
        "customer_name": "Toko Sari", "attachments": [{"id": "att", "name": "foto.jpg"}], "created_at": now_iso(), "created_by": a["name"], "created_by_id": a["id"],
        "roll_locations": {x: {"stage": "received", "warehouse_id": dunia["gdj"]} for x in so["roll"]},
        "items": [{"product_id": dunia["produk"], "product_name": "Kain Uji RQC", "quantity_returned": 40, "unit": "yard", "condition": "ok", "reason": "salah warna", "roll_ids": [x],
                   "roll_qtys": {x: 40}, "inspection": {"grade": "A", "roll_results": {x: {"grade": "A", "actual_qty": 40, "condition": "ok"}}}} for x in so["roll"]]})

    async def selesai(u):
        return await klien.post(f"/api/sales-returns/{sr}/settle", headers=await sesi(u), json={"outcome": "refund", "refund_account_id": dunia["rekening"], "decision_note": "uji"})
    await atur(retur_penjualan__min_orang="2")
    r = await selesai(a)
    assert r.status_code == 403, r.text
    dok = await db.sales_returns.find_one({"id": sr})
    assert dok["status"] == "inspected" and "saga_lock" not in dok and not dok.get("credit_note_id")
    r = await selesai(b)
    assert r.status_code == 200, r.text
    assert await db.cash_transactions.count_documents({"ref_id": sr, "status": {"$ne": "void"}}) == 1


# ═══ 8. Dua orang mencatat tagihan tanpa nomor bersamaan ════════════════════════════════════════════════════════════
async def test_dua_tagihan_tanpa_nomor_bersamaan(db, klien, kepala_admin, monkeypatch):
    from services import config_resolver as cr, mungkin_kembar as mk
    await cr.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, actor="uji", reason="uji PP-15")
    ven = uid("ven")
    await db.suppliers.insert_one({"id": ven, "code": ven.upper(), "name": "Vendor " + ven, "entity_id": "all", "vendor_kind": "non_produk", "status": "active", "created_at": hari()})
    asli = mk.cari_tagihan

    async def lambat(**k):      # keduanya sama-sama belum melihat catatan yang lain
        h = await asli(**k)
        await asyncio.sleep(0.05)
        return h
    monkeypatch.setattr(mk, "cari_tagihan", lambat)

    async def catat(h=None):
        return await klien.post("/api/expense-bills", headers={**kepala_admin, **(h or {})}, json={
            "vendor_id": ven, "bill_date": hari(), "tax_mode": "non_ppn", "ppn_amount": 0, "lines": [{"description": "Parkir", "expense_account_code": "6-4100", "amount": 77_000}]})
    h = await asyncio.gather(catat(), catat())
    assert sorted(r.status_code for r in h) == [200, 409], [r.text for r in h]
    assert next(r for r in h if r.status_code == 409).json()["detail"]["code"] == "MUNGKIN_KEMBAR"
    assert await db.vendor_bills.count_documents({"supplier_id": ven}) == 1
    assert [r.status_code for r in await asyncio.gather(catat(TETAP), catat(TETAP))] == [200, 200]
