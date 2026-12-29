"""PP-14 — satu aturan orang kedua untuk uang keluar (PG-154, 507, 510, 600, 836, 1128, 1138, 1160).

Dunia uji: `a` membuat dan mengesahkan dokumennya, `b` rekannya. Batas satu orang Rp 1.000.000 bila dinyalakan; bawaannya mati."""
import pytest

from pembantu_pp12 import KSC, hari, uid
from test_GB_PP13_potongan_ditawarkan import JT, bayar, bayar_cb, buat_kontrabon, buat_tagihan, d, kas_keluar, mutasi  # noqa: F401

pytestmark = pytest.mark.anyio


async def _set(kunci, nilai):
    from services import config_resolver as cr
    await cr.set_value(kunci, nilai, scope_type="entity", scope_id=KSC, actor="uji", reason="uji PP-14")


@pytest.fixture
async def atur():
    """Pengaturan yang dinyalakan satu uji, dilepas sesudahnya."""
    from services import config_resolver as cr
    dipakai = []

    async def pasang(**isi):
        for k, v in isi.items():
            kunci = "kontrol." + k.replace("__", ".")
            dipakai.append(kunci)
            await _set(kunci, v)
    yield pasang
    for k in dipakai:
        await cr.clear_layer(k, scope_type="entity", scope_id=KSC, actor="uji", reason="uji PP-14")


@pytest.fixture
async def m(d, akun, sesi):   # noqa: F811
    a, b = await akun("manager"), await akun("manager")
    return {**d, "h": await sesi(a), "h_b": await sesi(b), "a": a, "b": b}


def _b(m):
    return {**m, "h": m["h_b"]}


async def _kas(m):
    return await kas_keluar(m["db"], m["sup"], m["rek"])


# ═══ Kelebihan bayar menjadi uang muka ══════════════════════════════════════════════════════════════════════════════
LEBIH = {"variance": {"kind": "ap_advance", "reason_code": "supplier_advance"}}


async def test_kelebihan_bayar_butuh_orang_kedua(db, m):
    bid = await buat_tagihan(db, m["sup"], JT // 2, created_by_id=m["a"]["id"])
    r = await bayar(m, bid, 50 * JT, **LEBIH)
    assert r.status_code == 403 and "Uang Muka Pemasok" in r.json()["detail"], r.text
    assert await _kas(m) == 0 and (await db.vendor_bills.find_one({"id": bid}))["amount_paid"] == 0
    assert (await bayar(m, bid, JT // 2)).status_code == 200   # sebesar sisanya: seperti biasa


async def test_kelebihan_bayar_pemegang_izin_putus_sendiri(db, d):   # noqa: F811
    bid = await buat_tagihan(db, d["sup"], JT // 2)
    r = await bayar(d, bid, JT, **LEBIH)
    assert r.status_code == 200, r.text   # bawaan: Admin memegang izin memutuskan sendiri, dan tercatat di jejak
    assert await db.approval_matrix_log.find_one({"stage": "uang_muka_pemasok_langsung", "doc_id": bid})


async def test_kelebihan_bayar_pt_satu_orang_tidak_terkunci(db, m, monkeypatch):
    from services import dual_control as dc

    async def _nol(*_a, **_k):
        return 0
    monkeypatch.setattr(dc, "pemegang_lain", _nol)
    bid = await buat_tagihan(db, m["sup"], JT // 2, created_by_id=m["a"]["id"])
    assert (await bayar(m, bid, JT, **LEBIH)).status_code == 200


async def test_kelebihan_dari_mutasi_dicatat_selain_pembuat_tagihannya(db, m):
    """Uangnya sudah keluar dari bank, jadi cukup orang selain pembuat tagihannya yang mencatat."""
    bid = await buat_tagihan(db, m["sup"], JT // 2, created_by_id=m["a"]["id"])
    r = await bayar(m, bid, JT, bank_line_id=await mutasi(m, JT), **LEBIH)
    assert r.status_code == 403, r.text
    r = await bayar(_b(m), bid, JT, bank_line_id=await mutasi(m, JT), **LEBIH)
    assert r.status_code == 200, r.text


# ═══ Bayar hutang: satu aturan di semua pintunya ════════════════════════════════════════════════════════════════════
async def test_bawaan_tidak_berubah(db, m):
    """Tanpa pengaturan apa pun, satu orang tetap bisa membuat, mengesahkan, dan membayar berapa pun."""
    bid = await buat_tagihan(db, m["sup"], 90 * JT, created_by_id=m["a"]["id"], approved_by_id=m["a"]["id"])
    assert (await bayar(m, bid, 90 * JT)).status_code == 200


@pytest.mark.parametrize("pengesah", ["approved_by_id", "created_by_id"])
async def test_bayar_tagihan_langsung_ikut_aturan_bayar_hutang(db, m, atur, pengesah):
    await atur(bayar_hutang__batas_nominal=JT)
    bid = await buat_tagihan(db, m["sup"], 2 * JT, **{pengesah: m["a"]["id"]})
    assert (await bayar(m, bid, 900_000)).status_code == 200
    r = await bayar(m, bid, 200_000)   # cicilannya dijumlah: 1.100.000
    assert r.status_code == 403 and "tagihan" in r.json()["detail"].lower(), r.text
    r = await bayar(m, bid, 1_100_000, bank_line_id=await mutasi(m, 1_100_000))
    assert r.status_code == 403, r.text
    assert await _kas(m) == 900_000
    assert (await bayar(_b(m), bid, 1_100_000)).status_code == 200


async def test_bayar_biaya_masuk_dan_uang_muka_ikut_aturan_yang_sama(db, m, atur, kepala_admin):
    from core_utils import now_iso
    await atur(bayar_hutang__batas_nominal=JT)
    v = uid("lcv")
    await db.landed_cost_vouchers.insert_one({"id": v, "voucher_number": v.upper(), "entity_id": KSC, "status": "applied", "provider_name": "Ekspedisi PP-14", "total_cost": 3 * JT,
                                              "grand_total": 3 * JT, "amount_paid": 0, "payments": [], "approved_by": m["a"]["name"], "approved_by_id": m["a"]["id"], "created_at": now_iso()})

    async def lunasi(x, jumlah):
        return await x["k"].post(f"/api/landed-costs/{v}/pay", headers=x["h"], json={"amount": jumlah, "account_id": m["rek"], "paid_at": hari()})
    r = await lunasi(m, 2 * JT)
    assert r.status_code == 403, r.text
    assert (await db.landed_cost_vouchers.find_one({"id": v})).get("amount_paid") == 0
    assert (await lunasi(_b(m), 2 * JT)).status_code == 200
    # uang muka: diajukan admin, disetujui dan dibayar orang yang sama
    r = await m["k"].post("/api/supplier-prepayments", headers=kepala_admin, json={"pihak_id": m["sup"], "amount": 2 * JT, "alasan": "uji PP-14 uang muka"})
    u = r.json()["id"]
    assert (await m["k"].post(f"/api/supplier-prepayments/{u}/submit", headers=kepala_admin, json={})).status_code == 200
    r = await m["k"].post(f"/api/supplier-prepayments/{u}/approve", headers=m["h"], json={})
    assert r.status_code == 200, r.text
    isi = {"account_id": m["rek"], "txn_date": hari()}
    r = await m["k"].post(f"/api/supplier-prepayments/{u}/pay", headers=m["h"], json=isi)
    assert r.status_code == 403, r.text
    assert (await db.supplier_prepayments.find_one({"id": u}))["status"] == "approved"
    assert (await m["k"].post(f"/api/supplier-prepayments/{u}/pay", headers=m["h_b"], json=isi)).status_code == 200


# ═══ Batas dihitung per pemasok per hari ════════════════════════════════════════════════════════════════════════════
async def test_pecah_kontrabon_dan_bayar(db, m, atur):
    await atur(kontrabon__min_orang="1", kontrabon__batas_nominal=JT, bayar_hutang__batas_nominal=JT)
    satu = await buat_kontrabon(m, await buat_tagihan(db, m["sup"], 900_000))
    dua = await buat_kontrabon(m, await buat_tagihan(db, m["sup"], 900_000))   # bawaan: tiap dokumen dinilai sendiri
    assert satu and dua
    await atur(batas_dihitung="pemasok_hari")
    tiga = await buat_kontrabon(m, await buat_tagihan(db, m["sup"], 900_000), sampai="draft")
    empat = await buat_kontrabon(m, await buat_tagihan(db, m["sup"], 900_000), sampai="draft")
    hasil = []
    for cb in (tiga, empat):
        for langkah in ("submit", "verify", "approve"):
            r = await m["k"].post(f"/api/contra-bons/{cb}/{langkah}", headers=m["h"], json={})
        hasil.append(r.status_code)
    assert hasil == [200, 403] and "hari ini" in r.json()["detail"], r.text
    assert (await m["k"].post(f"/api/contra-bons/{empat}/approve", headers=m["h_b"], json={})).status_code == 200
    hasil = [(await bayar_cb(m, cb)).status_code for cb in (satu, dua, tiga)]
    assert hasil == [200, 403, 403]   # `a` mengesahkan ketiganya, jadi hanya Rp 900.000 yang boleh ia bayar hari ini
    assert await _kas(m) == 900_000
    assert (await bayar_cb(_b(m), dua)).status_code == 200


async def test_butir_batal_tidak_ikut_dihitung(db, m, atur):
    """Pembayaran yang dibatalkan, atau prosesnya mati sebelum tercatat, tidak menghabiskan jatah hari itu."""
    from services import uang_keluar as uk
    await atur(bayar_hutang__batas_nominal=JT, batas_dihitung="pemasok_hari")
    b1, b2 = [await buat_tagihan(db, m["sup"], 900_000, created_by_id=m["a"]["id"]) for _ in range(2)]
    r = await bayar(m, b1, 900_000)
    assert r.status_code == 200
    assert (await bayar(m, b2, 900_000)).status_code == 403
    pid = r.json()["payments"][0]["id"]
    r = await m["k"].post(f"/api/vendor-bills/{b1}/payments/{pid}/void", headers=m["h_b"], json={"notes": "salah rekening"})
    assert r.status_code == 200, r.text
    doc = await db[uk.COLL].find_one({"pihak": m["sup"]})
    await db[uk.COLL].update_one({"id": doc["id"]}, {"$set": {f"butir.{k}.at": hari(-1) for k in doc["butir"]}})
    assert (await bayar(m, b2, 900_000)).status_code == 200


async def test_po_dipecah(m, atur):
    """PG-836 — nilai PO ke pemasok yang sama hari itu dijumlah saat menentukan perlu tidaknya persetujuan."""
    from core_utils import now_iso
    from services import po_persetujuan as pp
    satu = [{"product_id": "p", "quantity": 1, "price": 40_000_000}]
    for _ in range(2):
        await m["db"].purchase_orders.insert_one({"id": uid("po"), "po_number": uid("PO"), "entity_id": KSC, "supplier_id": m["sup"], "status": "pending",
                                                  "total_amount": 40_000_000, "grand_total": 40_000_000, "created_at": now_iso()})
    sebelum = await pp.nilai(KSC, 40_000_000, m["sup"], satu, periksa_harga=False)
    await atur(batas_dihitung="pemasok_hari")
    sesudah = await pp.nilai(KSC, 40_000_000, m["sup"], satu, periksa_harga=False)
    assert (sebelum["needs_approval"], sesudah["needs_approval"], sesudah["approval_reason"]) == (False, True, "jumlah_hari")


# ═══ Uang yang keluar tanpa tagihan ═════════════════════════════════════════════════════════════════════════════════
async def _keluar(m):
    return round(sum([c["amount"] async for c in m["db"].cash_transactions.find({"account_id": m["rek"], "direction": "out", "status": {"$ne": "void"}})]), 2)


@pytest.fixture
async def kampanye(db):
    cid = uid("mkc")
    await db.mkt_campaigns.insert_one({"id": cid, "name": "Kampanye PP-14", "entity_id": KSC, "status": "active", "budget": 0})
    return cid


async def _catat_biaya(m, cid, nilai):
    return await m["k"].post(f"/api/marketing/campaigns/{cid}/costs", headers=m["h"],
                             json={"amount": nilai, "description": "iklan uji", "date": hari(), "cash_type": "kas_besar", "account_id": m["rek"]})


async def _beli_aset(m, nilai):
    return await m["k"].post("/api/fixed-assets", headers={**m["h"], "Idempotency-Key": uid("k")},
                             json={"name": uid("Mesin PP-14"), "acquisition_cost": nilai, "acquisition_date": hari(), "funding_source": "kas", "account_id": m["rek"]})


async def test_biaya_kampanye_dan_beli_aset(m, atur, kampanye):
    assert (await _catat_biaya(m, kampanye, 2 * JT)).status_code == 200   # bawaan: seperti sekarang
    assert (await _beli_aset(m, 2 * JT)).status_code == 200
    sebelum = await _keluar(m)
    await atur(uang_keluar_langsung__batas_nominal=JT)
    r = await _catat_biaya(m, kampanye, 2 * JT)
    assert r.status_code == 403 and "Tagihan vendor" in r.json()["detail"], r.text
    r = await _beli_aset(m, 2 * JT)
    assert r.status_code == 403 and "Tagihan Biaya" in r.json()["detail"], r.text
    assert await _keluar(m) == sebelum and not await m["db"].mkt_campaign_costs.find_one({"campaign_id": kampanye, "status": "posting"})
    assert (await _catat_biaya(m, kampanye, JT)).status_code == 200   # sampai batasnya tetap satu orang


async def test_biaya_kampanye_memeriksa_anggaran(m, kampanye, monkeypatch):
    from services import budget_service as bs
    dilihat = []

    async def _habis(ent, targets, **_k):
        dilihat.extend(targets)
        raise ValueError("Anggaran terlampaui: iklan")
    monkeypatch.setattr(bs, "enforce_budget", _habis)
    r = await _catat_biaya(m, kampanye, JT)
    assert r.status_code == 400 and "Anggaran terlampaui" in r.text and dilihat[0]["amount"] == JT, r.text
    assert await _keluar(m) == 0


async def test_setor_pajak_diposting_selain_pembuat_drafnya(db, m, atur):
    from services import gl_mapping_service as glm
    await glm.set_mapping("pajak.hutang_ppn", KSC, "2-1200", "uji PP-14", {"id": "uji", "name": "uji", "role": "admin"})
    async def draf():
        r = await m["k"].post("/api/tax/remittances", headers={**m["h"], "Idempotency-Key": uid("k")},
                              json={"jenis": "ppn", "masa": hari()[:7], "nominal": 5 * JT, "tanggal_setor": hari(), "account_id": m["rek"]})
        assert r.status_code == 200, r.text
        return r.json()["id"]
    sid = await draf()
    r = await m["k"].post(f"/api/tax/remittances/{sid}/post", headers=m["h"])
    assert r.status_code == 200, r.text
    await atur(setor_pajak__batas_nominal=JT)
    sid = await draf()
    r = await m["k"].post(f"/api/tax/remittances/{sid}/post", headers=m["h"])
    assert r.status_code == 403 and "draf Setor Pajak" in r.json()["detail"], r.text
    assert (await db.tax_remittances.find_one({"id": sid}))["status"] == "draf" and await _keluar(m) == 5 * JT
    r = await m["k"].post(f"/api/tax/remittances/{sid}/post", headers=m["h_b"])
    assert r.status_code == 200 and "lebih" in (r.json().get("peringatan") or ""), r.text


def _jurnal(m, *baris):
    return m["k"].post("/api/gl/journal", headers=m["h"], json={"date": hari(), "description": "uji PP-14", "lines": [
        {"account_code": a, "debit": d_, "credit": k} for a, d_, k in baris]})


async def test_jurnal_manual_yang_mengurangi_kas(db, m, atur):
    r = await _jurnal(m, ("6-4000", 6 * JT, 0), ("1-1100", 0, 6 * JT))
    assert r.status_code == 200, r.text
    await atur(uang_keluar_langsung__batas_nominal=JT)
    r = await _jurnal(m, ("6-4000", 6 * JT, 0), ("1-1100", 0, 6 * JT))
    assert r.status_code == 202, r.text
    pid = r.json()["proposal_id"]
    r = await m["k"].post(f"/api/gl/journal-proposals/{pid}/approve", headers=m["h"], json={})
    assert r.status_code == 403, r.text
    r = await m["k"].post(f"/api/gl/journal-proposals/{pid}/approve", headers=m["h_b"], json={})
    assert r.status_code == 200, r.text
    assert (await _jurnal(m, ("6-4000", 6 * JT, 0), ("2-1900", 0, 6 * JT))).status_code == 200   # tidak menyentuh kas


async def test_anulir_dan_balik_jurnal_ikut_aturan_jurnal_manual(m, atur):
    ids = [(await _jurnal(m, ("6-4000", 2 * JT, 0), ("2-1900", 0, 2 * JT))).json()["id"] for _ in range(2)]
    await atur(jurnal_manual__batas_nominal=JT)
    for jid, jalan, isi in ((ids[0], "void", {"reason": "salah catat"}), (ids[1], "reverse", {"date": hari(), "reason": "salah catat"})):
        r = await m["k"].post(f"/api/gl/journal/{jid}/{jalan}", headers=m["h"], json=isi)
        assert r.status_code == 403 and "membuat jurnalnya" in r.json()["detail"], r.text
        r = await m["k"].post(f"/api/gl/journal/{jid}/{jalan}", headers=m["h_b"], json=isi)
        assert r.status_code == 200, r.text


async def test_akun_sementara_satu_aturan(m, atur):
    assert (await _jurnal(m, ("6-4000", JT, 0), ("1-9999", 0, JT))).status_code == 200   # mengisi akun sementara
    r = await _jurnal(m, ("1-9999", 90 * JT, 0), ("6-4000", 0, 90 * JT))
    assert r.status_code == 400 and "akun sementara" in r.json()["detail"], r.text
    await atur(jurnal_manual__min_orang="2")
    r = await m["k"].post("/api/gl/suspense/reclass", headers=m["h"], json={"amount": 1000, "side": "credit", "target_account": "6-4000", "note": "uji"})
    assert r.status_code == 403 and "Jurnal Manual" in r.json()["detail"], r.text


async def test_pinjaman_antar_pt_dicairkan_selain_pembuatnya(db, m, atur, monkeypatch):
    from services import interco_loan_service as il

    async def _induk(_x):
        return {"id": "icl_x", "status": il.STATUS_DRAFT, "lender_entity_id": KSC, "borrower_entity_id": "ent_kanda", "principal": 90 * JT, "created_by": m["a"]["name"]}

    async def _lolos(*_a, **_k):
        return None

    async def _tercatat(*_a, **_k):
        return "jalan"
    for nama, fn in (("_induk", _induk), ("_approval_gate", _lolos), ("_pegang", _lolos), ("_tuntaskan", _tercatat)):
        monkeypatch.setattr(il, nama, fn)
    monkeypatch.setattr(il.money, "assert_pair", _lolos)
    assert await il.disburse("icl_x", m["a"]) == "jalan"
    await atur(uang_antar_pt__batas_nominal=JT)
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        await il.disburse("icl_x", m["a"])
    assert e.value.status_code == 403 and "pinjaman" in e.value.detail
    assert await il.disburse("icl_x", m["b"]) == "jalan"


# ═══ Rekening tujuan yang diganti ═══════════════════════════════════════════════════════════════════════════════════
async def test_rekening_pemasok_diganti_dikabarkan_dan_ditandai(db, m):
    async def simpan(nomor):
        lama = (await db.suppliers.find_one({"id": m["sup"]})).get("bank")
        r = await m["k"].patch(f"/api/suppliers/{m['sup']}", headers=m["h"], json={"data": {"bank": {"bank_name": "BCA", "account_no": nomor, "account_holder": "PT A"}},
                                                                                                 "dilihat": {"bank": lama}})
        assert r.status_code == 200, r.text

    async def tujuan():
        return (await m["k"].get(f"/api/suppliers/{m['sup']}/rekening-tujuan", headers=m["h_b"])).json()
    await simpan("1111222233")
    assert (await tujuan())["baru_diganti"] is None and not await db.notifications.find_one({"type": "rekening_diganti", "ref": {"$regex": m["sup"]}})
    await simpan("9999888877")
    t = await tujuan()
    assert t["account_no"] == "9999888877" and t["baru_diganti"]["dulu"] == "BCA ••••2233" and t["baru_diganti"]["oleh"] == m["a"]["name"]
    kabar = await db.notifications.find({"ref": {"$regex": m["sup"]}}).to_list(None)
    assert {m["a"]["id"], m["b"]["id"]} <= {k.get("recipient_user") for k in kabar} and "1111222233" not in str(kabar)
    await db.suppliers.update_one({"id": m["sup"]}, {"$set": {"rekening_diganti.at": hari(-40)}})
    assert (await tujuan())["baru_diganti"] is None


async def test_rekening_gaji_diganti_dikabarkan_dan_ditandai_sebelum_disahkan(db, m, akun, kepala_admin):
    diri, emp, run = await akun("sales"), uid("emp"), uid("pr")
    await db.hr_employees.insert_one({"id": emp, "name": "Budi PP-14", "entity_id": KSC, "status": "active", "user_id": diri["id"], "bank_name": "BCA",
                                      "bank_acc_no": "1111222233", "bank_acc_name": "Budi"})
    await db.hr_payroll_runs.insert_one({"id": run, "number": run, "entity_id": KSC, "period": hari()[:7], "status": "submitted", "totals": {"net": 1}})
    await db.hr_payslips.insert_one({"id": uid("ps"), "run_id": run, "employee_id": emp, "employee_name": "Budi PP-14", "net": 1, "bank": {"acc_no": "1111222233"}})
    r = await m["k"].patch(f"/api/hr/employees/{emp}", headers=kepala_admin, json={"data": {"bank_acc_no": "9999888877"}, "dilihat": {"bank_acc_no": "1111222233"}})
    assert r.status_code == 200, r.text
    r = await m["k"].get(f"/api/hr/payroll/runs/{run}", headers=kepala_admin)
    assert [(x["name"], x["dulu"]) for x in r.json()["rekening_diganti"]] == [("Budi PP-14", "BCA ••••2233")], r.text
    penerima = {k.get("recipient_user") async for k in db.notifications.find({"ref": {"$regex": emp}})}
    assert {diri["id"], m["a"]["id"]} <= penerima


# ═══ Aturan yang sama dari layar mana pun ═══════════════════════════════════════════════════════════════════════════
async def test_tagihan_biaya_yang_dipecah(db, m, atur):
    """PG-1128 — tiga tagihan Rp 990.000 ke satu pemasok hari itu."""
    from services import expense_bill_service as ebs, uang_keluar as uk
    await atur(tagihan_biaya__batas_nominal=JT)
    hasil = {}
    for mode in ("dokumen", "pemasok_hari"):
        await atur(batas_dihitung=mode)
        sup = uid("sup")
        hasil[mode] = [(await uk.dinilai(ebs.AKSI_KONTROL, entity_id=KSC, nominal=990_000, aktor=m["a"], pihak=sup, kunci=uid("vb")))["dua_orang"] for _ in range(3)]
    assert hasil == {"dokumen": [False] * 3, "pemasok_hari": [False, True, True]}


async def test_pengubah_po_dihitung_pengaju(m, atur):
    """PG-845 — hanya perubahan sejak PO-nya terakhir berlaku, dan hanya bila PT mengaturnya."""
    from routers.purchase_orders import _pengubah_dihitung
    po = {"id": "po", "entity_id": KSC, "created_by_id": "lain", "amendments": [
        {"amended_by_id": "lama", "snapshot_before": {"status_before": "pending"}},
        {"amended_by_id": "x", "snapshot_before": {"status_before": "pending"}},
        {"amended_by_id": m["a"]["id"], "snapshot_before": {"status_before": "waiting_approval"}}]}
    assert await _pengubah_dihitung(po, m["a"]) == ([], "")
    await atur(pengubah_po_dihitung=True)
    assert await _pengubah_dihitung(po, m["a"]) == ([m["a"]["id"], "x"], "Anda yang mengubah PO ini")


async def test_denda_dinolkan_sama_dengan_dibebaskan(db, m, atur, monkeypatch):
    """PG-477 — Ubah Nominal menjadi 0 mengikuti aturan dan nama status Bebaskan."""
    from services import penalty_service as ps
    pid = uid("pnl")
    await db.penalties.insert_one({"id": pid, "number": pid, "entity_id": KSC, "status": "draft", "amount": 500_000, "paid_amount": 0, "created_by_id": m["a"]["id"],
                                       "created_by": m["a"]["name"], "customer_id": ""})

    async def _bebas(*_a, **_k):
        return {"required": False, "role": ""}

    async def _alasan(_k):
        return {"code": "goodwill", "label": "Kebijakan"}
    monkeypatch.setattr(ps, "_needs_approval", _bebas)
    monkeypatch.setattr(ps, "_reason_or_fail", _alasan)
    await atur(pengurang_piutang__min_orang="2")
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        await ps.adjust(pid, 0, "goodwill", "", m["a"])
    assert e.value.status_code == 403
    assert (await ps.adjust(pid, 0, "goodwill", "", m["b"]))["status"] == "waived"


async def test_nilai_pesanan_per_permintaan(db, m, atur, monkeypatch):
    """PG-027 — Pusat Persetujuan dan HP memakai pintu ini."""
    from fastapi import HTTPException

    from routers import so_approvals as sa
    from schemas import SoApprovalDecision
    from services import approval_policy_service as aps

    async def _lolos(*_a, **_k):
        return {"allowed": True}

    async def _sampai(*_a, **_k):
        raise RuntimeError("lolos aturan")
    monkeypatch.setattr(aps, "assert_can_decide", _lolos)
    monkeypatch.setattr("services.atomic_claim.claim_terbaca", _sampai)
    so = {"id": uid("so"), "entity_id": KSC, "status": "waiting_approval", "grand_total": 9 * JT, "created_by_id": m["a"]["id"],
          "pending_approvals": [{"id": "apv", "type": "nilai", "status": "pending", "amount": 9 * JT}]}
    putus = lambda siapa: sa._putuskan(so, "apv", SoApprovalDecision(decision="approve"), siapa)   # noqa: E731
    with pytest.raises(RuntimeError):
        await putus(m["a"])
    await atur(nilai_pesanan__min_orang="2")
    with pytest.raises(HTTPException) as e:
        await putus(m["a"])
    assert e.value.status_code == 403
    with pytest.raises(RuntimeError):
        await putus(m["b"])
