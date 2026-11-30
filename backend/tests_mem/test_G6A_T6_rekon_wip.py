"""G6-A T6 (MK-1b; laporan 15 N9-03, N9-09, §2.6 kueri 2) — rekonsiliasi WIP makloon (1-1350) & GR/IR (2-1150) per PT
dan butir tutup buku `wip_makloon_cocok`.

Fixture (PT uji baru, bebas data acuan), hitungan tangan:
  WIP — roll subcon A terikat langkah SPK yang berjalan: 100 yd × Rp 40.000 = Rp 4.000.000; roll subcon yatim (tidak terikat
        langkah berjalan): 10 yd × Rp 100.000 = Rp 1.000.000; jasa murni tertunda SPK = Rp 250.000.
        Buku pembantu = 4.000.000 + 1.000.000 + 250.000 = Rp 5.250.000.
        Buku besar 1-1350 = bahan dikirim Rp 4.350.000 + jasa diterima Rp 900.000 = Rp 5.250.000 → selisih 0.
  GR/IR — jasa diterima Cr 2-1150 Rp 900.000 (sumber tagihan jasa menunggu faktur, net Rp 900.000) → selisih SPK 0.
  Lalu "data lama" (jurnal manual sebelum MK-1a, disisipkan sebagai fixture): Dr 1-1350 Rp 100.000 / Cr 6-4000 dan
  Dr 6-4000 / Cr 2-1150 Rp 50.000 → selisih WIP Rp 100.000, GR/IR tak terhubung Rp 50.000 → butir `warning`.
"""
import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio
URL = "/api/finance/closing/wip-makloon"
S: dict = {}


async def _jurnal(eid, baris, st, sid, ref=None):
    from services import gl_service as gl
    await gl._insert_entry(lines=[{"account_code": a, "debit": d, "credit": k} for a, d, k in baris],
                           description=f"fixture G6-A T6 {sid}", date=now_iso(), source_type=st, source_id=sid,
                           entity_id=eid, created_by="uji", ref=ref)


@pytest.fixture(scope="module")
async def pt(db):
    if S:
        return S["eid"]
    eid = await pt_uji("G6AT6")
    mko = "mko_g6a_t6"
    await db.makloon_orders.insert_one({
        "id": mko, "mko_number": "MKO-G6A-T6", "entity_id": eid, "status": "in_process",
        "service_absorption_pending": 250000.0,
        "steps": [{"seq": 1, "status": "issued", "issue_ref": f"{mko}:1", "makloon_id": "mkl_t6",
                   "makloon_name": "Celup T6", "issued_at": now_iso()}]})
    await db.inventory_rolls.insert_many([
        {"id": "roll_t6_a", "owner_entity_id": eid, "status": "subcon", "length_remaining": 100.0, "unit_cost": 40000.0,
         "bucket_ref": {"id": f"{mko}:1"}},
        {"id": "roll_t6_yatim", "owner_entity_id": eid, "status": "subcon", "length_remaining": 10.0,
         "unit_cost": 100000.0, "bucket_ref": {"id": "mko_hilang:1"}}])
    bid = "vb_g6a_t6_jasa"
    await db.vendor_bills.insert_one({"id": bid, "bill_number": "VB-G6A-T6", "bill_type": "makloon_service",
                                      "status": "awaiting_invoice", "ap_mode": "saat_faktur", "entity_id": eid,
                                      "makloon_order_id": mko, "net_amount": 900000.0, "grand_total": 900000.0})
    await _jurnal(eid, [("1-1350", 4350000.0, 0), ("1-1300", 0, 4350000.0)], "subcon_issue", f"{mko}:1")
    await _jurnal(eid, [("1-1350", 900000.0, 0), ("2-1150", 0, 900000.0)], "subcon_service", bid)
    S["eid"] = eid
    return eid


async def test_G6A_T6_U1_cocok(klien, kepala_admin, pt):
    r = await klien.get(URL, headers=kepala_admin, params={"entity_id": pt})
    assert r.status_code == 200, r.text
    j = r.json()
    w, g = j["wip"], j["gr_ir"]
    assert (w["saldo_akun"], w["roll_di_mitra"], w["terikat_langkah"], w["roll_yatim"], w["jasa_murni_tertunda"],
            w["buku_pembantu"], w["selisih"], w["cocok"]) == \
        (5250000.0, 5000000.0, 4000000.0, 1000000.0, 250000.0, 5250000.0, 0.0, True)
    assert (g["saldo_akun"], g["makloon"], g["tagihan_jasa_menunggu_faktur"], g["selisih_makloon"], g["tak_terhubung"],
            g["selisih"], g["cocok"]) == (900000.0, 900000.0, 900000.0, 0.0, 0.0, 0.0, True)
    spk = {x["mko_number"]: x for x in j["per_spk"]}
    assert spk["MKO-G6A-T6"]["nilai_di_mitra"] == 4000000.0 and spk["MKO-G6A-T6"]["jasa_murni_tertunda"] == 250000.0
    assert spk["MKO-G6A-T6"]["nilai_wip"] == 4250000.0
    r = await klien.get("/api/finance/closing/checklist", headers=kepala_admin,
                        params={"period_type": "month", "period_key": "2026-10", "entity_id": pt})
    it = next(x for x in r.json()["items"] if x["key"] == "wip_makloon_cocok")
    assert it["status"] == "ok" and it["value"] == 0, it
    assert it["link"] == {"view": "closing", "preset": {"seksi": "wip-makloon"}}


async def test_G6A_T6_U2_jurnal_lama_menyimpang(klien, kepala_admin, pt):
    await _jurnal(pt, [("1-1350", 100000.0, 0), ("6-4000", 0, 100000.0)], "manual", "lama_wip")
    await _jurnal(pt, [("6-4000", 50000.0, 0), ("2-1150", 0, 50000.0)], "manual", "lama_grir")
    j = (await klien.get(URL, headers=kepala_admin, params={"entity_id": pt})).json()
    assert (j["wip"]["selisih"], j["wip"]["cocok"]) == (100000.0, False)
    assert (j["gr_ir"]["tak_terhubung"], j["gr_ir"]["selisih"], j["gr_ir"]["cocok"]) == (50000.0, 50000.0, False)
    r = await klien.get("/api/finance/closing/checklist", headers=kepala_admin,
                        params={"period_type": "month", "period_key": "2026-10", "entity_id": pt})
    it = next(x for x in r.json()["items"] if x["key"] == "wip_makloon_cocok")
    # Putaran perbaikan 1 (spesifikasi T6) — `value` = jumlah selisih dalam rupiah: |100.000| + |50.000|.
    assert it["status"] == "warning" and it["value"] == 150000.0, it
    assert "Rp 100.000" in it["detail"] and "Rp 50.000" in it["detail"] and "keadaan hari ini" in it["detail"]


async def test_G6A_T6_U3_izin_dan_pt(klien, kepala_admin, pt, peran_tanpa_acuan, akun, sesi):
    rid = await peran_tanpa_acuan({"accounting": ["view"]}, label="Lihat Akuntansi G6A T6")
    h = await sesi(await akun(rid, entitas=(pt,)), entitas=pt)
    assert (await klien.get(URL, headers=h, params={"entity_id": pt})).status_code == 200
    rid2 = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Tanpa Akuntansi G6A T6")
    h2 = await sesi(await akun(rid2, entitas=(pt,)), entitas=pt)
    assert (await klien.get(URL, headers=h2, params={"entity_id": pt})).status_code == 403
    r = await klien.get(URL, headers={**kepala_admin, "X-Entity-Id": "all"})
    assert r.status_code == 400, r.text


async def test_G6A_T6_U5_butir_disamarkan_seperti_endpoint_rekon(klien, kepala_admin, pt, peran_tanpa_acuan, akun,
                                                                  sesi):
    """Putaran perbaikan 1 (T6 I-1, probe a2 P2) — pelaku `accounting.view` tanpa `nominal.harga_pokok`: endpoint rekon
    sudah `••••`; butir `wip_makloon_cocok` di daftar periksa memuat angka yang SAMA, jadi ikut disamarkan (rincian,
    `value`, kalimat "Rp …"). Butir lain tidak tersentuh; pelaku berizin tetap melihat angkanya."""
    import re

    import nominal_registry as nr
    rid = await peran_tanpa_acuan({"accounting": ["view"]}, label="Akuntansi tanpa HPP G6A T6")
    h = await sesi(await akun(rid, entitas=(pt,)), entitas=pt)
    r = await klien.get(URL, headers=h, params={"entity_id": pt})
    assert r.json()["wip"]["roll_di_mitra"] == nr.MASK   # prasyarat: endpoint rekon tersamar untuk pelaku ini
    q = {"period_type": "month", "period_key": "2026-10", "entity_id": pt}
    r = await klien.get("/api/finance/closing/checklist", headers=h, params=q)
    assert r.status_code == 200, r.text
    assert "harga_pokok" in (r.headers.get(nr.HEADER) or ""), dict(r.headers)
    it = next(x for x in r.json()["items"] if x["key"] == "wip_makloon_cocok")
    w, g = it["rincian"]["wip"], it["rincian"]["gr_ir"]
    assert {w[k] for k in ("saldo_akun", "roll_di_mitra", "buku_pembantu", "selisih")} == {nr.MASK}, w
    assert {g[k] for k in ("saldo_akun", "tak_terhubung", "selisih")} == {nr.MASK}, g
    assert it["value"] == nr.MASK and it["status"] == "warning"
    assert not re.search(r"Rp\.?\s?-?\d", it["detail"]), it["detail"]
    assert w["akun"] == "1-1350" and w["cocok"] is False
    # Butir lain apa adanya (kelompoknya `laporan_keuangan` masih rencana); `stok_cocok` = harga pokok juga (R1.8, U7).
    asli = (await klien.get("/api/finance/closing/checklist", headers=kepala_admin, params=q)).json()["items"]
    lain = {x["key"]: x for x in asli if x["key"] not in ("wip_makloon_cocok", "stok_cocok")}
    for x in r.json()["items"]:
        if x["key"] in lain and x["status"] != "unknown":
            assert (x["value"], x["detail"]) == (lain[x["key"]]["value"], lain[x["key"]]["detail"]), x["key"]
    it_admin = next(x for x in asli if x["key"] == "wip_makloon_cocok")
    assert isinstance(it_admin["rincian"]["wip"]["roll_di_mitra"], float)


async def test_G6A_T6_U6_potongan_selisih_3way_kontrabon_bukan_selisih(klien, kepala_admin):
    """Putaran perbaikan 1 (T6 I-2, probe a2 P1) — potongan kontrabon `match_variance` (Dr 2-1100 / Cr 2-1150, posting
    sistem tanpa `ref.po_id`) dijelaskan dokumen kontrabonnya, bukan "tak terhubung".

    Hitungan: terima barang PO Cr 2-1150 Rp 1.000.000; tagihan PO Dr 2-1150 Rp 1.100.000; potongan selisih 3-way Cr 2-1150
    Rp 100.000 → saldo GR/IR 0 = bagian PO −100.000 + potongan kontrabon 100.000; tak terhubung 0; selisih 0; cocok.
    Jurnal manual sesudahnya (Cr 2-1150 Rp 30.000) tetap tak terhubung = selisih."""
    eid = await pt_uji("G6AT6B")
    po = {"po_id": "po_g6a_t6b"}
    await _jurnal(eid, [("1-1300", 1000000.0, 0), ("2-1150", 0, 1000000.0)], "goods_receipt", "wms_g6a_t6b", po)
    await _jurnal(eid, [("2-1150", 1100000.0, 0), ("2-1100", 0, 1100000.0)], "vendor_bill", "vb_g6a_t6b", po)
    await _jurnal(eid, [("2-1100", 100000.0, 0), ("2-1150", 0, 100000.0)], "contra_bon_deduction", "cb_t6b:cbd_1")
    g = (await klien.get(URL, headers=kepala_admin, params={"entity_id": eid})).json()["gr_ir"]
    assert (g["saldo_akun"], g["po"], g["potongan_kontrabon"], g["tak_terhubung"], g["selisih"], g["cocok"]) == \
        (0.0, -100000.0, 100000.0, 0.0, 0.0, True), g
    r = await klien.get("/api/finance/closing/checklist", headers=kepala_admin,
                        params={"period_type": "month", "period_key": "2026-10", "entity_id": eid})
    it = next(x for x in r.json()["items"] if x["key"] == "wip_makloon_cocok")
    assert it["status"] == "ok", it
    await _jurnal(eid, [("6-4000", 30000.0, 0), ("2-1150", 0, 30000.0)], "manual", "lama_t6b")
    g = (await klien.get(URL, headers=kepala_admin, params={"entity_id": eid})).json()["gr_ir"]
    assert (g["saldo_akun"], g["potongan_kontrabon"], g["tak_terhubung"], g["selisih"], g["cocok"]) == \
        (30000.0, 100000.0, 30000.0, 30000.0, False), g


async def test_G6A_T6_U7_butir_nilai_stok_disamarkan_harga_pokok(klien, kepala_admin, peran_tanpa_acuan, akun, sesi,
                                                                   db):
    """Putaran perbaikan 1 R1.8 (putusan lead) — butir `stok_cocok` ("Nilai stok Rp … · akun persediaan Rp … · selisih
    Rp …") = nilai stok, kelompok `harga_pokok` (aktif). Pelaku `accounting.view` tanpa `costing.view` (jadi tanpa
    `nominal.harga_pokok`): `value` dan semua "Rp <angka>" disamarkan; pelaku berizin tetap melihat angkanya.

    Fixture: roll tersedia PT uji 10 yd × Rp 12.345 = Rp 123.450 nilai stok, akun persediaan 0 → selisih 123.450."""
    import re

    import nominal_registry as nr
    eid = await pt_uji("G6AT6S")
    await db.inventory_rolls.insert_one({"id": "roll_g6a_t6_stok", "owner_entity_id": eid, "entity_id": eid,
                                         "status": "available", "length_remaining": 10.0, "unit_cost": 12345.0,
                                         "warehouse_id": "wh_g6a_t6s", "product_id": "p_g6a_t6s"})
    q = {"period_type": "month", "period_key": "2026-10", "entity_id": eid}
    asli = next(x for x in (await klien.get("/api/finance/closing/checklist", headers=kepala_admin,
                                            params=q)).json()["items"] if x["key"] == "stok_cocok")
    assert asli["status"] != "unknown" and re.search(r"Rp\.?\s?-?\d", asli["detail"]), asli
    assert isinstance(asli["value"], (int, float)), asli
    rid = await peran_tanpa_acuan({"accounting": ["view"]}, label="Akuntansi tanpa biaya G6A R1.8")
    h = await sesi(await akun(rid, entitas=(eid,)), entitas=eid)
    r = await klien.get("/api/finance/closing/checklist", headers=h, params=q)
    assert r.status_code == 200, r.text
    assert "harga_pokok" in (r.headers.get(nr.HEADER) or ""), dict(r.headers)
    it = next(x for x in r.json()["items"] if x["key"] == "stok_cocok")
    assert it["value"] == nr.MASK and it["status"] == asli["status"], it
    assert not re.search(r"Rp\.?\s?-?\d", it["detail"]) and "Rp ••••" in it["detail"], it["detail"]
    assert it["link"] == asli["link"] and it["label"] == asli["label"]


def test_G6A_T6_U4_jalur_terdaftar_di_redaktor_nominal():
    import nominal_registry as nr
    from services import nominal
    assert nominal.jalur_untuk("/api/finance/closing/wip-makloon") == "rekon_wip"
    assert nominal.jalur_untuk("/api/finance/closing/checklist") == "tutup_buku"
    assert set(nr.JENIS["rekon_wip"]["kelompok"]) == {"laporan_keuangan", "harga_pokok"}
    assert {"saldo_akun", "selisih", "nilai_wip", "tak_terhubung"} <= nr.KUNCI_REKON_WIP
