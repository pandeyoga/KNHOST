"""G6-B T3 (MK-2; keputusan O9-2 "… di atasnya perlu persetujuan") — selisih faktur jasa makloon di ATAS toleransi PT
diajukan dengan alasan (pemegang `vendor_bill.create`), lalu disetujui/ditolak pemegang `vendor_bill.approve` dengan kontrol
dua orang aksi `tagihan_pemasok` (bawaan dua orang; potret saat diajukan).

Fixture = T2 (`test_G6B_T2_selisih_otomatis.spk`): tagihan menunggu faktur 2.000.000; roll A 100 yd stok, roll B terjual;
toleransi bawaan 0 %. Faktur 2.100.000 → selisih +100.000 (5 %) → diajukan. Disetujui → tarif 100.000 ÷ 200 = 500/yd:
roll A +50.000 (biaya 30.500), 50.000 ke akun selisih; hutang 2.100.000.
"""
import pytest

from test_G6B_T2_selisih_otomatis import AKUN, KSC, baris, biaya, jurnal, spk, terpetakan

pytestmark = pytest.mark.anyio
ALASAN = "obat celup naik sesuai kesepakatan baru"


def url(mko, akhir=""):
    return f"/api/makloon-orders/{mko}/steps/1/service-invoice{akhir}"


async def ajukan(klien, h, mko, net=2_100_000, **lain):
    return await klien.post(url(mko), headers=h, json={"supplier_invoice_no": f"INV-{mko[-5:]}", "net_amount": net,
                                                       "ppn_amount": 0, **lain})


async def putus(klien, h, db, mko, bill, aksi="approve", *, dilihat=None, **lain):
    """Keputusan dari layar: tubuh membawa id pengajuan + nominal selisih YANG DILIHAT penyetuju (`dilihat` = potret
    pengajuan saat layar dimuat; bawaan = pengajuan sekarang)."""
    rq = dilihat if dilihat is not None else \
        ((await db.vendor_bills.find_one({"id": bill}, {"_id": 0})) or {}).get("invoice_variance_request") or {}
    body = {"bill_id": bill, "request_id": rq.get("id", ""), "nominal": rq.get("amount"), **lain}
    return await klien.post(url(mko, f"/{aksi}"), headers=h, json=body)


POLIS = {"entity_id": KSC, "reason": "uji G6-B T3 — semua pemegang izin menyetujui tagihan pemasok",
         "levels": [{"level": 1, "tiers": [{"min_amount": 0, "any_holder": True}]}]}


async def pasang_polis(klien, h):
    r = await klien.put("/api/approval-policies/vendor_bill", headers=h, json={**POLIS, "expected_version": 0})
    assert r.status_code == 200, r.text


async def cabut_polis(klien, h):
    await klien.delete("/api/approval-policies/vendor_bill", headers=h,
                       params={"entity_id": KSC, "reason": "uji G6-B T3 selesai"})


@pytest.fixture(scope="module")
async def polis(klien, kepala_admin):
    """Aturan Persetujuan `vendor_bill` PT uji: semua pemegang izin (pola G2-C1) — peran uji tanpa acuan boleh memutus."""
    await pasang_polis(klien, kepala_admin)
    yield
    await cabut_polis(klien, kepala_admin)


@pytest.fixture(scope="module")
async def orang(akun, sesi, peran_tanpa_acuan, polis):
    rid_a = await peran_tanpa_acuan({"vendor_bill": ["view", "create"], "makloon_order": ["view"]},
                                    label="Pencocok Faktur G6B")
    rid_b = await peran_tanpa_acuan({"vendor_bill": ["view", "approve"], "makloon_order": ["view"]},
                                    label="Penyetuju Tagihan G6B")
    rid_c = await peran_tanpa_acuan({"vendor_bill": ["view", "create", "approve"], "makloon_order": ["view"]},
                                    label="Pencocok Penyetuju G6B")
    out = {}
    for k, rid in (("pengaju", rid_a), ("penyetuju", rid_b), ("keduanya", rid_c)):
        u = await akun(rid)
        out[k] = await sesi(u)
    return out


async def test_G6B_T3_U1_di_atas_toleransi_tanpa_alasan_400(klien, orang, db):
    mko, bill, *_ = await spk(db)
    r = await ajukan(klien, orang["pengaju"], mko)
    assert r.status_code == 400 and "tidak sama" in r.json()["detail"] and "alasan" in r.json()["detail"], r.text
    assert "invoice_variance_request" not in (await db.vendor_bills.find_one({"id": bill}, {"_id": 0}))


async def test_G6B_T3_U2_ajukan_tanpa_jurnal(klien, orang, db):
    mko, bill, ra, _ = await spk(db)
    r = await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)
    assert r.status_code == 200 and r.json()["status"] == "menunggu_persetujuan", r.text
    assert r.json()["selisih"] == 100_000.0
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    rq = vb["invoice_variance_request"]
    assert vb["status"] == "awaiting_invoice"
    assert (rq["status"], rq["amount"], rq["net_amount"], rq["alasan"], rq["tolerance_pct"]) == \
        ("menunggu", 100_000.0, 2_100_000.0, ALASAN, 0.0)
    assert rq["kontrol_potret"]["aksi"] == "tagihan_pemasok" and rq["kontrol_potret"]["dua_orang"] is True
    assert await jurnal(db, "subcon_service_invoice", bill) is None and await biaya(db, ra) == 30_000.0
    st = (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]
    assert st["service_invoice_status"] == "menunggu_persetujuan"


async def test_G6B_T3_U3_ajukan_lagi_atau_cocokkan_saat_menunggu_409(klien, orang, db):
    mko, bill, *_ = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)).status_code == 200
    r = await ajukan(klien, orang["pengaju"], mko, net=2_150_000, alasan=ALASAN)
    assert r.status_code == 409 and "menunggu persetujuan" in r.json()["detail"], r.text
    r = await ajukan(klien, orang["pengaju"], mko, net=2_000_000)
    assert r.status_code == 409, r.text
    assert (await db.vendor_bills.find_one({"id": bill}, {"_id": 0}))["invoice_variance_request"]["net_amount"] == \
        2_100_000.0


async def test_G6B_T3_U4_disetujui_orang_lain(klien, orang, db):
    mko, bill, ra, rb = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)).status_code == 200
    async with terpetakan():
        r = await putus(klien, orang["penyetuju"], db, mko, bill, catatan="sesuai kontrak")
    assert r.status_code == 200, r.text
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert (vb["status"], vb["grand_total"], vb["invoice_variance"]["path"]) == ("posted", 2_100_000.0, "disetujui")
    assert "invoice_variance_request" not in vb
    assert vb["invoice_variance_history"][-1]["status"] == "disetujui"
    assert baris(await jurnal(db, "subcon_invoice_variance", bill)) == {
        "1-1300": (50_000.0, 0.0), AKUN: (50_000.0, 0.0), "2-1100": (0.0, 100_000.0)}
    assert (await biaya(db, ra), await biaya(db, rb)) == (30_500.0, 30_000.0)
    st = (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]
    assert st["service_invoice_status"] == "cocok"


async def test_G6B_T3_U5_pengaju_menyetujui_sendiri_403(klien, orang, db):
    mko, bill, *_ = await spk(db)
    assert (await ajukan(klien, orang["keduanya"], mko, alasan=ALASAN)).status_code == 200
    async with terpetakan():
        r = await putus(klien, orang["keduanya"], db, mko, bill)
    assert r.status_code == 403, r.text
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert vb["status"] == "awaiting_invoice" and vb["invoice_variance_request"]["status"] == "menunggu"


async def test_G6B_T3_U6_ditolak_lalu_boleh_ajukan_ulang(klien, orang, db):
    mko, bill, *_ = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)).status_code == 200
    r = await putus(klien, orang["penyetuju"], db, mko, bill, "reject", catatan="")
    assert r.status_code == 400, r.text
    r = await putus(klien, orang["penyetuju"], db, mko, bill, "reject", catatan="tarif tidak disepakati")
    assert r.status_code == 200, r.text
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert vb["status"] == "awaiting_invoice" and "invoice_variance_request" not in vb
    assert vb["invoice_variance_history"][-1]["status"] == "ditolak"
    assert (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]["service_invoice_status"] == \
        "menunggu_faktur"
    assert (await ajukan(klien, orang["pengaju"], mko, net=2_060_000, alasan=ALASAN)).status_code == 200   # PP-12: Rp 50.000 kini diabaikan


async def test_G6B_T3_U7_tanpa_izin_setujui_403(klien, orang, db):
    mko, bill, *_ = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)).status_code == 200
    r = await putus(klien, orang["pengaju"], db, mko, bill)
    assert r.status_code == 403, r.text


async def test_G6B_T3_U8_periode_tertutup_saat_disetujui_tanpa_tulisan(klien, orang, db, paksa_jurnal_gagal):
    from services.book_date import tanggal_buku
    mko, bill, ra, _ = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN, invoice_date=tanggal_buku())).status_code == 200
    async with terpetakan(), paksa_jurnal_gagal("periode", entity_id=KSC, period_key=tanggal_buku()[:7]):
        r = await putus(klien, orang["penyetuju"], db, mko, bill)
    assert r.status_code == 409, r.text
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert vb["status"] == "awaiting_invoice" and vb["invoice_variance_request"]["status"] == "menunggu"
    assert await biaya(db, ra) == 30_000.0 and await jurnal(db, "subcon_service_invoice", bill) is None


async def test_G6B_T3_U9_jalur_faktur_jasa_terdaftar_nominal_hutang():
    import re

    import nominal_registry as nr
    for akhir in ("", "/approve", "/reject"):
        p = f"/api/makloon-orders/mko_x/steps/1/service-invoice{akhir}"
        jenis = next((j for rx, j in nr.JALUR if re.match(rx, p)), None)
        assert jenis and "hutang" in nr.JENIS[jenis]["kelompok"], p
    from idempotency import is_idempotent_path
    assert is_idempotent_path("/api/makloon-orders/mko_x/steps/1/service-invoice/approve")



async def test_G6B_T3_U10_pengajuan_diganti_sesudah_layar_dimuat_409(klien, orang, db):
    """Tinjauan G6-B T3-I1 (probe P3): layar penyetuju memuat pengajuan A (+100.000); A ditolak orang lain, pengaju
    mengajukan B (+600.000). Penyetuju menekan Setujui dengan potret A → 409, B tetap menunggu, tanpa jurnal."""
    mko, bill, ra, _ = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)).status_code == 200
    layar_a = (await db.vendor_bills.find_one({"id": bill}, {"_id": 0}))["invoice_variance_request"]
    assert (await putus(klien, orang["penyetuju"], db, mko, bill, "reject", catatan="tarif belum")).status_code == 200
    assert (await ajukan(klien, orang["pengaju"], mko, net=2_600_000, alasan=ALASAN)).status_code == 200
    async with terpetakan():
        r = await putus(klien, orang["penyetuju"], db, mko, bill, dilihat=layar_a)
    assert r.status_code == 409 and "berubah" in r.json()["detail"], r.text
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert vb["status"] == "awaiting_invoice" and vb["invoice_variance_request"]["amount"] == 600_000.0
    assert await jurnal(db, "subcon_service_invoice", bill) is None and await biaya(db, ra) == 30_000.0
    r = await putus(klien, orang["penyetuju"], db, mko, bill, "reject", dilihat=layar_a, catatan="tarif belum")
    assert r.status_code == 409, r.text   # tolak juga terikat pada pengajuan yang dilihat
    r = await klien.post(url(mko, "/approve"), headers=orang["penyetuju"], json={"bill_id": bill})
    assert r.status_code == 400 and "Muat ulang" in r.json()["detail"], r.text   # tanpa potret pengajuan


async def test_G6B_T3_U11_nominal_dilihat_beda_409(klien, orang, db):
    mko, bill, *_ = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)).status_code == 200
    rq = (await db.vendor_bills.find_one({"id": bill}, {"_id": 0}))["invoice_variance_request"]
    async with terpetakan():
        r = await putus(klien, orang["penyetuju"], db, mko, bill, dilihat={**rq, "amount": 50_000.0})
    assert r.status_code == 409, r.text
    assert (await db.vendor_bills.find_one({"id": bill}, {"_id": 0}))["status"] == "awaiting_invoice"


async def test_G6B_T3_U12_dasar_bergeser_karena_potong_bon_409(klien, orang, db):
    """Selama menunggu, klaim potong bon mengurangi nilai diterima tagihan (2.000.000 → 1.900.000): pengajuan dibuat atas
    dasar lama (faktur 2.100.000 = +100.000), kini selisihnya +200.000 → persetujuan ditolak 409, pengajuan tetap."""
    mko, bill, *_ = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)).status_code == 200
    await db.vendor_bills.update_one({"id": bill}, {"$inc": {"net_amount": -100_000.0, "grand_total": -100_000.0,
                                                             "claim_deduction": 100_000.0}})
    async with terpetakan():
        r = await putus(klien, orang["penyetuju"], db, mko, bill)
    assert r.status_code == 409 and "nilai jasa yang diterima" in r.json()["detail"].lower(), r.text
    vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
    assert vb["status"] == "awaiting_invoice" and vb["invoice_variance_request"]["status"] == "menunggu"



async def test_G6B_T3_U13_aturan_persetujuan_tagihan_pemasok_berlaku(klien, kepala_admin, orang, db):
    """Tinjauan G6-B T3-I2 (probe P2, `02` §3.1 Z4): memutus selisih = izin `vendor_bill.approve` + Aturan Persetujuan
    `vendor_bill` dengan nominal selisih, sama dengan persetujuan tagihan pemasok biasa. Tanpa baris aturan PT (bawaan:
    peran tertentu) peran uji tanpa acuan → 403 berkalimat Aturan Persetujuan, pengajuan tetap menunggu; aturan "semua
    pemegang izin" → boleh."""
    mko, bill, *_ = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)).status_code == 200
    await cabut_polis(klien, kepala_admin)
    try:
        async with terpetakan():
            r = await putus(klien, orang["penyetuju"], db, mko, bill)
            assert r.status_code == 403 and "Aturan Persetujuan" in r.json()["detail"], r.text
            r = await putus(klien, orang["penyetuju"], db, mko, bill, "reject", catatan="bukan wewenang saya")
            assert r.status_code == 403, r.text
            vb = await db.vendor_bills.find_one({"id": bill}, {"_id": 0})
            assert vb["status"] == "awaiting_invoice" and vb["invoice_variance_request"]["status"] == "menunggu"
    finally:
        await pasang_polis(klien, kepala_admin)
    async with terpetakan():
        assert (await putus(klien, orang["penyetuju"], db, mko, bill)).status_code == 200


async def test_G6B_T3_U14_sinyal_pengajuan_bagi_penyetuju(klien, kepala_admin, orang, db):
    """Tinjauan G6-B T3-I3 (putusan lead, batas L3 tanpa antrean baru): pengajuan selisih yang menunggu
    (1) tampil sebagai baris papan `vendor_bill` Pusat Persetujuan yang sudah ada — nominal = selisih, keterangan menunjuk
        Order Makloon, tanpa tombol Setujui tagihan biasa (pintunya beda);
    (2) lencana baris Meja MD `makloon_faktur` = "selisih faktur menunggu persetujuan" (bukan "menunggu faktur");
    (3) butir tutup buku `wip_makloon_cocok` menyebutnya (peringatan).
    Sesudah diputus, baris papan hilang."""
    from services import approval_backlog_service as abs_
    from services.book_date import tanggal_buku
    mko, bill, *_ = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)).status_code == 200
    papan = await abs_.queue_detail("vendor_bill", KSC, limit=200, allowed={"vendor_bill": ["view", "approve"]},
                                    actor={"id": "u_x", "name": "X", "role": "admin"})
    baris_ = next((x for x in papan["rows"] if x["id"] == bill), None)
    assert baris_ is not None, papan
    assert baris_["amount"] == 100_000.0 and "Order Makloon" in baris_["note"] and baris_["action"] is None
    r = await klien.get("/api/md/desk", headers=kepala_admin)
    assert r.status_code == 200, r.text
    md = next(x for q in r.json()["queues"] if q["id"] == "makloon_faktur" for x in q["rows"] if x["ref_id"] == mko)
    assert md["badge"] == "selisih faktur menunggu persetujuan"
    r = await klien.get("/api/finance/closing/checklist", headers=kepala_admin,
                        params={"period_type": "month", "period_key": tanggal_buku()[:7], "entity_id": KSC})
    it = next(x for x in r.json()["items"] if x["key"] == "wip_makloon_cocok")
    assert it["status"] == "warning" and "menunggu persetujuan" in it["detail"], it
    assert it["rincian"]["selisih_faktur_menunggu"]["jumlah"] >= 1
    async with terpetakan():
        assert (await putus(klien, orang["penyetuju"], db, mko, bill)).status_code == 200
    papan = await abs_.queue_detail("vendor_bill", KSC, limit=200)
    assert all(x["id"] != bill for x in papan["rows"])


async def test_G6B_T3_U15_baris_papan_menaut_ke_order_makloon(klien, orang, db):
    """Tinjauan ulang G6-B R2 (b): baris papan `vendor_bill` untuk selisih faktur yang menunggu membawa TAUTAN dokumen ke
    Order Makloon tempat memutusnya (`link` per baris: layar `makloon-orders`, fokus SPK), bukan hanya layar Tagihan
    Supplier. Tagihan pemasok biasa yang menunggu ACC tidak membawa `link` (tetap tautan papan)."""
    from services import approval_backlog_service as abs_
    mko, bill, *_ = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)).status_code == 200
    biasa = f"vb_g6bt3u15_{mko[-6:]}"
    await db.vendor_bills.insert_one({"id": biasa, "bill_number": f"VB-U15-{mko[-4:]}", "status": "pending_approval",
                                      "bill_type": "purchase", "entity_id": KSC, "supplier_name": "Pemasok U15",
                                      "grand_total": 1_000.0, "created_at": "2026-11-30T00:00:00+00:00"})
    nomor = (await db.makloon_orders.find_one({"id": mko}, {"_id": 0, "mko_number": 1}))["mko_number"]
    papan = await abs_.queue_detail("vendor_bill", KSC, limit=200)
    baris_ = {x["id"]: x for x in papan["rows"]}
    assert baris_[bill]["link"] == {"view": "makloon-orders", "nav_id": "purchase-orders", "focus_type": "makloon_order",
                                    "focus_id": mko, "number": nomor}
    assert "link" not in baris_[biasa]


async def test_G6B_T3_U16_paling_lama_menunggu_menaut_ke_order_makloon(klien, kepala_admin, orang, db):
    """Tinjauan ulang G6-B R3 (b): daftar "paling lama menunggu" (`oldest()`, `/approvals/backlog?oldest=`) membawa
    `link` yang SAMA dengan baris papan untuk selisih faktur yang menunggu (Pusat Persetujuan, beranda manajer)."""
    from services import approval_backlog_service as abs_
    mko, bill, *_ = await spk(db)
    assert (await ajukan(klien, orang["pengaju"], mko, alasan=ALASAN)).status_code == 200
    papan = {x["id"]: x for x in (await abs_.queue_detail("vendor_bill", KSC, limit=200))["rows"]}
    tua = next(x for x in await abs_.oldest(KSC, limit=500) if x["key"] == "vendor_bill" and x["id"] == bill)
    assert tua["link"] == papan[bill]["link"] and tua["link"]["focus_id"] == mko
    r = await klien.get("/api/approvals/backlog", headers=kepala_admin, params={"oldest": 500, "entity_id": KSC})
    assert r.status_code == 200, r.text
    lewat_api = next(x for x in r.json()["oldest"] if x["key"] == "vendor_bill" and x["id"] == bill)
    assert lewat_api["link"]["view"] == "makloon-orders"
