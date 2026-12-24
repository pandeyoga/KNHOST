"""G1-E putaran 2 — perbaikan hasil tinjauan (keputusan E8.10; O1-6).

* Riwayat SATU dokumen dibaca di semua PT penugasan pembacanya: PT dokumennya sudah diketahui dari dokumen itu, jadi
  isinya tidak boleh kosong hanya karena bilah PT sedang di PT lain. PT di luar penugasan tetap tertutup.
* Beranda Sales, papan antrean, dan Meja Sample memakai aturan pemilik yang sama dengan daftar pesanannya.
* Co-sales melihat tagihan pesanannya (tidak menagih); sopir membuka surat jalan tugasnya; kwitansi pelanggan umum yang
  belum dialokasikan tampil di daftar; cakupan pemilik dihitung sekali per permintaan.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict

import pytest

from core_utils import now_iso
from pembantu_plg import pelanggan, pesanan

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
JT = 1_000_000


def _id(awal: str) -> str:
    return f"{awal}_p2_{uuid.uuid4().hex[:8]}"


async def _sisip(db, koleksi: str, awal: str, **kw) -> str:
    doc = {"id": _id(awal), "created_at": now_iso(), "updated_at": now_iso(), **kw}
    await db[koleksi].insert_one(dict(doc))
    return doc["id"]


@pytest.fixture(scope="module")
async def u(db, akun, sesi, klien, kepala_admin):
    ayu, bima, jaya = await akun("sales"), await akun("sales"), await akun("sales")
    mgr = await akun("manager", entitas=(KSC, KANDA))
    dua = {f"h_{p}2": await sesi(await akun(p, entitas=(KSC, KANDA))) for p in ("sales_admin", "md")}   # tugas dua PT
    satu = {f"h_{p}1": await sesi(await akun(p)) for p in ("sales_admin", "md", "warehouse")}              # hanya KSC
    peran = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Gudang Satu PT P2", "base_role": "warehouse", "description": "peran uji", "traits": {"lingkup_kerja": "pt"}})
    assert peran.status_code == 200, peran.text
    satu["h_gudang_per_pt"] = await sesi(await akun((peran.json().get("role") or peran.json())["id"]))
    return {"ayu": ayu, "bima": bima, "jaya": jaya, "h_ayu": await sesi(ayu), "h_bima": await sesi(bima),
            "h_jaya": await sesi(jaya), "h_mgr": await sesi(mgr), **dua, **satu}


# ─── 1. Riwayat satu dokumen: PT dokumen ≠ PT aktif ─────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def kanda(db, u):
    """Satu pesanan, retur, dan PO milik PT Kanda beserta riwayatnya."""
    toko = await pelanggan(db, nama="Toko Kanda P2", ent=KANDA, sales_id=u["jaya"]["id"])
    so = await pesanan(db, toko, ent=KANDA, total=JT)
    d = {"so": so["id"], "retur": _id("rtr"), "po": _id("po")}
    dasar = {"entity_id": KANDA, "customer_id": toko["id"], "customer_name": toko["name"]}
    await db.sales_returns.insert_one({**dasar, "id": d["retur"], "number": "RTR-P2", "order_id": so["id"], "status": "draft",
                                       "items": [], "created_at": now_iso()})
    await db.purchase_orders.insert_one({"id": d["po"], "po_number": "PO-P2", "entity_id": KANDA, "status": "closed",
                                         "supplier_id": "sup_p2", "items": [], "created_at": now_iso()})
    d["koreksi"] = await _sisip(db, "doc_amendments", "amd", entity_id=KANDA, number="KOR-P2", doc_type="sales_order",
                                doc_id=so["id"], doc_number=so["number"], status="pending_approval", changes=[],
                                proposed_by_id="x", method="in_place")
    d["faktur"] = await _sisip(db, "tax_invoices", "fkt", **dasar, number="FP-P2", order_id=so["id"], status="issued", items=[])
    d["nota"] = await _sisip(db, "credit_notes", "cn", **dasar, number="CN-P2", return_id=d["retur"], order_id=so["id"],
                             gross_amount=10.0, status="issued")
    d["umpan"] = await _sisip(db, "customer_feedbacks", "ub", **dasar, number="UB-P2", order_id=so["id"], status="open",
                              category="lainnya", severity="rendah", text="uji")
    d["denda"] = await _sisip(db, "penalties", "dnd", **dasar, number="DND-P2", doc_type="sales_order", doc_id=so["id"],
                              status="draft", amount=1.0, penalty_amount=1.0)
    d["desain"] = await _sisip(db, "design_requests", "dr", entity_id=KANDA, number="DR-P2", so_id=so["id"], status="requested",
                               assigned_to="x", title="uji")
    d["selisih_po"] = await _sisip(db, "po_variance_tasks", "pvt", entity_id=KANDA, po_id=d["po"], status="open")
    d["roll"] = await _sisip(db, "inventory_rolls", "roll", owner_entity_id=KANDA, roll_no="R-P2", po_id=d["po"],
                             product_id="p_x", status="available", length_initial=5, length_remaining=5, unit="meter",
                             warehouse_id="wh_jakarta")
    d["terima"] = await _sisip(db, "goods_receipts", "grn", entity_id=KANDA, number="GRN-P2", status="closed", closed_at=now_iso(),
                               lines=[{"line_no": 1, "target": {"po_id": d["po"]}, "counted": {"qty": 5}, "decision": "accept"}])
    return d


#: jalur → kunci dokumen yang wajib tampak di jawabannya
RIWAYAT = {
    "/api/amendments/doc/sales_order/{so}": "koreksi",
    "/api/amendments?doc_id={so}": "koreksi",
    "/api/tax-invoices?order_id={so}": "faktur",
    "/api/credit-notes?return_id={retur}": "nota",
    "/api/customer-feedback?order_id={so}": "umpan",
    "/api/penalties?doc_id={so}": "denda",
    "/api/design-requests-for-so/{so}": "desain",
    "/api/po-variance-tasks?po_id={po}": "selisih_po",
    "/api/rfid/labels?po_id={po}": "roll",
    "/api/goods-receipts/doc-variance?po_id={po}": "terima",
}


@pytest.mark.parametrize("pola", list(RIWAYAT))
async def test_riwayat_dokumen_pt_lain_tampil(klien, u, kanda, pola):
    """Manajer berdiri di KSC, dokumennya milik Kanda (dibuka dari kabar/pencarian): riwayatnya tetap tampil."""
    r = await klien.get(pola.format(**kanda), headers=u["h_mgr"])
    assert r.status_code == 200, r.text[:300]
    assert kanda[RIWAYAT[pola]] in r.text, r.text[:300]


#: G3-A (keputusan pemilik: petugas gudang bekerja per gudang, bukan per PT) — riwayat yang isinya barang di gudang terbuka
#: bagi petugas gudang untuk PT mana pun (pagarnya gudang, diuji di `test_GB_G3-A_p2_gudang.py`); peran gudang yang disetel
#: per PT tetap tertutup, sama seperti sebelumnya.
BARANG_GUDANG = ("/api/rfid/labels?po_id={po}", "/api/goods-receipts/doc-variance?po_id={po}")


@pytest.mark.parametrize("pola", list(RIWAYAT))
async def test_riwayat_dokumen_di_luar_penugasan_tetap_tertutup(klien, u, kanda, pola):
    for siapa in ("h_sales_admin1", "h_md1", "h_gudang_per_pt", *(() if pola in BARANG_GUDANG else ("h_warehouse1",))):
        r = await klien.get(pola.format(**kanda), headers=u[siapa])
        assert r.status_code < 500 and kanda[RIWAYAT[pola]] not in r.text, (siapa, r.text[:300])


@pytest.mark.parametrize("pola", BARANG_GUDANG)
async def test_riwayat_barang_gudang_terbuka_bagi_petugas_gudang(klien, u, kanda, pola):
    r = await klien.get(pola.format(**kanda), headers=u["h_warehouse1"])
    assert r.status_code == 200 and kanda[RIWAYAT[pola]] in r.text, r.text[:300]


async def test_riwayat_dokumen_dua_pt_bukan_hanya_peran_lintas(klien, u, kanda):
    """Admin Sales bertugas di dua PT (bukan peran lintas PT) mendapat riwayat yang sama."""
    r = await klien.get(f"/api/amendments/doc/sales_order/{kanda['so']}", headers=u["h_sales_admin2"])
    assert r.status_code == 200 and [a["id"] for a in r.json()["amendments"]] == [kanda["koreksi"]], r.text[:300]


async def test_penyelesaian_po_dan_rantai_retur_pt_lain(klien, u, kanda):
    for jalur in (f"/api/purchase-orders/{kanda['po']}/close-settlement", f"/api/returns/chain/{kanda['retur']}"):
        r = await klien.get(jalur, headers=u["h_md2"])
        assert r.status_code == 200, (jalur, r.status_code, r.text[:300])
        r = await klien.get(jalur, headers=u["h_md1"])
        assert r.status_code in (403, 404), (jalur, r.status_code)


async def test_daftar_biasa_tetap_pt_aktif(klien, u, kanda):
    """Tanpa dokumen yang disebut, daftar tetap PT aktif; PT yang diminta eksplisit tetap dihormati."""
    for jalur, kunci in (("/api/amendments", "koreksi"), ("/api/tax-invoices", "faktur"), ("/api/credit-notes", "nota"),
                         ("/api/customer-feedback", "umpan"), ("/api/penalties", "denda"),
                         ("/api/po-variance-tasks", "selisih_po")):
        r = await klien.get(jalur, headers=u["h_mgr"])
        assert r.status_code == 200 and kanda[kunci] not in r.text, (jalur, r.text[:200])
    for jalur, kunci in (("/api/amendments?doc_id={so}&entity_id=ent_ksc", "koreksi"),
                         ("/api/tax-invoices?order_id={so}&entity_id=ent_ksc", "faktur")):
        r = await klien.get(jalur.format(**kanda), headers=u["h_mgr"])
        assert r.status_code == 200 and kanda[kunci] not in r.text, (jalur, r.text[:200])


# ─── 2. Beranda Sales, papan antrean, Meja Sample ───────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def meja(db, u):
    """Ayu & Bima: masing-masing satu pesanan menunggu persetujuan, satu pengajuan harga, satu pesanan sample — dan satu
    pesanan Bima di toko yang dipegang Ayu (pesanan sales lain, toko sendiri)."""
    d: Dict[str, Any] = {}
    for nm in ("ayu", "bima"):
        s = u[nm]
        toko = await pelanggan(db, nama=f"Toko Meja {nm}", sales_id=s["id"])
        d[f"toko_{nm}"] = toko
        so = await pesanan(db, toko, status="waiting_approval", total=JT, created_by=s["id"], number=f"SO-TUNGGU-{nm.upper()}",
                           pending_approvals=[{"id": _id("pa"), "type": "kredit", "status": "pending", "reason": "uji",
                                               "requested_by": s["name"]}])
        d[f"so_{nm}"] = so["id"]
        sampel = await pesanan(db, toko, status="approved", order_type="sample", sample_billing="free", total=0,
                               number=f"SOS-{nm.upper()}", created_by=s["id"])
        d[f"sampel_{nm}"] = sampel["id"]
        d[f"harga_{nm}"] = await _sisip(db, "price_approvals", "pa", entity_id=KSC, customer_id=toko["id"],
                                        customer_name=toko["name"], status="pending", product_name="Kain", sku="X",
                                        requested_by=s["name"], requested_by_id=s["id"], requested_price=1.0)
    asing = await pesanan(db, d["toko_ayu"], status="confirmed", total=JT, sales_id=u["bima"]["id"], number="SO-ASING-BIMA",
                          created_by=u["bima"]["id"], sales_team=[{"sales_id": u["bima"]["id"], "role": "pic", "split_pct": 100.0}])
    d["so_asing"] = asing["id"]
    return d


async def test_beranda_sales_hanya_miliknya(klien, u, meja):
    r = await klien.get("/api/home/sales", headers=u["h_ayu"])
    assert r.status_code == 200, r.text[:300]
    j = r.json()
    papan = {p["key"]: p for p in j["waiting_boards"]}
    assert {x["id"] for x in papan["sales_order"]["rows"]} == {meja["so_ayu"]}, papan["sales_order"]
    assert papan["sales_order"]["count"] == 1 and papan["sales_order"]["owner_scoped"] is True
    assert {x["id"] for x in papan["price"]["rows"]} == {meja["harga_ayu"]}, papan["price"]
    assert papan["price"]["count"] == 1
    baru = {o["id"] for o in j["recent_orders"]}
    assert meja["so_ayu"] in baru and meja["so_asing"] not in baru, baru
    assert "SO-TUNGGU-BIMA" not in r.text and "SO-ASING-BIMA" not in r.text


async def test_papan_manajer_tidak_berubah(klien, u, meja):
    r = await klien.get("/api/approvals/queue-board/sales_order", headers=u["h_mgr"])
    assert r.status_code == 200, r.text[:300]
    assert {meja["so_ayu"], meja["so_bima"]} <= {x["id"] for x in r.json()["rows"]} and r.json()["owner_scoped"] is False
    r = await klien.get("/api/sample-orders/desk", headers=u["h_mgr"])
    assert meja["sampel_ayu"] in r.text and meja["sampel_bima"] in r.text


async def test_meja_sample_hanya_miliknya(klien, u, meja):
    r = await klien.get("/api/sample-orders/desk", headers=u["h_ayu"])
    assert r.status_code == 200, r.text[:300]
    assert meja["sampel_ayu"] in r.text and meja["sampel_bima"] not in r.text


async def test_antrean_persetujuan_peran_bercakupan_terbatas(klien, u, meja, db, akun, sesi, kepala_admin):
    """Peran buatan yang memegang izin lihat persetujuan tetapi cakupannya milik sendiri: angka = isi = miliknya."""
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Pengejar Persetujuan", "base_role": "", "description": "peran uji",
        "permissions": {"approval": ["view"], "order": ["view"]}, "traits": {"data_scope": "milik_sendiri"}})
    assert r.status_code == 200, r.text
    orang = await akun((r.json().get("role") or r.json())["id"])
    await db.sales_orders.update_one({"id": meja["so_ayu"]}, {"$set": {"sales_team": [{"sales_id": orang["id"], "role": "co"}]}})
    h = await sesi(orang)
    r = await klien.get("/api/approvals/queue", headers=h)
    assert r.status_code == 200 and {x["order_id"] for x in r.json()} == {meja["so_ayu"]}, r.text[:300]
    r = await klien.get("/api/approvals/queue-board/sales_order", headers=h)
    assert r.json()["count"] == 1 and [x["id"] for x in r.json()["rows"]] == [meja["so_ayu"]]
    r = await klien.get("/api/approvals/backlog?oldest=25", headers=h)
    j = r.json()
    angka = {x["key"]: x["count"] for x in j["all_items"]}
    assert angka["sales_order"] == 1 and angka["price"] == 0, angka
    assert "SO-TUNGGU-BIMA" not in r.text and meja["harga_bima"] not in r.text
    assert j["total"] == sum(angka.values())


# ─── 3. Pintu kecil ──────────────────────────────────────────────────────────────────────────────────────────────────
async def test_co_sales_melihat_tagihan_pesanannya(klien, u, db):
    """O1-6 — co-sales pada pesanan (bukan pemegang toko, bukan penagih) melihat tagihannya, tidak mencatat penagihan."""
    toko = await pelanggan(db, nama="Toko Co", sales_id=u["bima"]["id"])
    tim = [{"sales_id": u["bima"]["id"], "role": "pic", "split_pct": 60.0}, {"sales_id": u["ayu"]["id"], "role": "co", "split_pct": 40.0}]
    so = await pesanan(db, toko, total=JT, sales_team=tim)
    lain = await pesanan(db, toko, total=JT)
    r = await klien.get(f"/api/sales-orders/{so['id']}", headers=u["h_ayu"])
    assert r.status_code == 200
    r = await klien.get(f"/api/ar-receipts/open-orders?customer_id={toko['id']}", headers=u["h_ayu"])
    assert r.status_code == 200, r.text[:200]
    assert [x["order_id"] for x in r.json()] == [so["id"]] and lain["id"] not in r.text
    assert r.headers.get("X-Held-By-Others") == "0", "tokonya bukan miliknya: jumlah tagihan lain tidak disebut"
    for jalur in ("/api/customers/{}/credit-status", "/api/customers/{}/balance", "/api/ar-receipts/deposit?customer_id={}",
                  "/api/payment-plans/meta?customer_id={}"):
        r = await klien.get(jalur.format(toko["id"]), headers=u["h_ayu"])
        assert r.status_code == 200, (jalur, r.text[:200])
    r = await klien.post(f"/api/customers/{toko['id']}/followups", headers=u["h_ayu"], json={
        "customer_id": toko["id"], "note": "tagih", "outcome": "contacted"})
    assert r.status_code == 403, "co-sales tidak menagih"
    for jalur in ("open-orders", "deposit"):
        r = await klien.get(f"/api/ar-receipts/{jalur}?customer_id={toko['id']}", headers=u["h_jaya"])
        assert r.status_code == 403, (jalur, r.text[:200])


async def test_pesanan_lama_yang_hanya_ber_pembuat(klien, u, db):
    """Data lama: pesanan hanya menyimpan pembuatnya. Pembuat membaca tagihannya, sama dengan membuka pesanannya."""
    toko = await pelanggan(db, nama="Toko Lama", sales_id=u["bima"]["id"])
    so = await pesanan(db, toko, total=JT, sales_id=None, created_by=u["ayu"]["id"], sales_team=[])
    r = await klien.get(f"/api/ar-receipts/open-orders?customer_id={toko['id']}", headers=u["h_ayu"])
    assert r.status_code == 200 and [x["order_id"] for x in r.json()] == [so["id"]], r.text[:200]


async def test_sopir_membuka_surat_jalan_tugasnya(klien, u, db, akun, sesi):
    sopir, sopir_lain = await akun("driver"), await akun("driver")
    toko = await pelanggan(db, nama="Toko Kirim", sales_id=u["bima"]["id"])
    so = await pesanan(db, toko, total=JT)
    sj = await _sisip(db, "shipments", "shp", entity_id=KSC, shipment_no="KSC/SJ-P2-01", order_id=so["id"], status="shipped")
    await _sisip(db, "logistics_deliveries", "dlv", entity_id=KSC, number="KSC/DLV-P2-01", status="assigned", shipment_ids=[sj],
                 shipment_nos=["KSC/SJ-P2-01"], driver_user_id=sopir["id"], order_id=so["id"], customer_name="Toko Kirim")
    r = await klien.get("/api/documents/resolve?number=SJ-P2-01", headers=await sesi(sopir))
    assert r.status_code == 200 and r.json()["ref_id"] == sj, r.text[:200]
    r = await klien.get("/api/documents/resolve?number=SJ-P2-01", headers=await sesi(sopir_lain))
    assert r.status_code == 404, r.text[:200]
    r = await klien.get("/api/documents/resolve?number=SJ-P2-01", headers=u["h_ayu"])
    assert r.status_code == 404, "surat jalan pesanan sales lain tetap tertutup"


async def test_kwitansi_pelanggan_umum_tanpa_alokasi_tampil(klien, u, db):
    umum = await pelanggan(db, nama="Pelanggan Umum P2", sales_id="", shared_walk_in=True, team=[])
    sa = await pesanan(db, umum, total=JT, sales_id=u["ayu"]["id"], created_by=u["ayu"]["id"])
    sb = await pesanan(db, umum, total=JT, sales_id=u["bima"]["id"], created_by=u["bima"]["id"])
    ids = {}
    for nm, isi in (("a", {"allocations": [{"order_id": sa["id"], "amount": 1}]}), ("b", {"allocations": [{"order_id": sb["id"], "amount": 1}]}),
                    ("kosong", {"allocations": []}), ("tanpa_kolom", {}), ("null", {"allocations": None}),
                    ("campur", {"allocations": [{"order_id": sb["id"], "amount": 1}, {"order_id": "", "amount": 1}]})):
        ids[nm] = await _sisip(db, "ar_receipts", "ar", entity_id=KSC, number=f"AR-UMUM-{nm}", customer_id=umum["id"], customer_name="Umum",
                               amount=1, status="posted", method="cash", created_by="kasir", receipt_date="2026-12-20", **isi)
    r = await klien.get(f"/api/ar-receipts?customer_id={umum['id']}", headers=u["h_ayu"])
    tampil = {k for k, v in ids.items() if v in r.text}
    assert tampil == {"a", "kosong", "tanpa_kolom", "null"}, tampil
    for nm, i in ids.items():   # rincian = daftar
        r = await klien.get(f"/api/ar-receipts/{i}", headers=u["h_ayu"])
        assert (r.status_code == 200) == (nm in tampil), (nm, r.status_code)


async def test_cakupan_dihitung_sekali_per_permintaan(klien, u, db, monkeypatch):
    """Cari jejak menelusuri ±20 jenis dokumen: id pesanan & toko milik pelaku dibaca sekali, bukan sekali per jenis."""
    from services import owner_scope as os_
    asli, hitung = type(db.sales_orders).distinct, {}

    async def distinct(self, kunci, *a, **k):
        hitung[self.name] = hitung.get(self.name, 0) + 1
        return await asli(self, kunci, *a, **k)
    monkeypatch.setattr(type(db.sales_orders), "distinct", distinct)
    assert os_.saring_jejak
    r = await klien.get("/api/documents/trace-search?q=SO-", headers=u["h_ayu"])
    assert r.status_code == 200, r.text[:200]
    assert hitung.get("sales_orders", 0) <= 1, hitung
    assert hitung.get("customers", 0) <= 2, hitung   # toko sendiri + pelanggan umum PT


async def test_tembolok_cakupan_tidak_bocor_antar_permintaan(klien, u, db):
    """Pesanan yang baru lahir sesudah permintaan pertama langsung terlihat; orang lain tidak memakai tembolok orang ini."""
    q = "SO-BARU-P2"
    r = await klien.get(f"/api/documents/trace-search?q={q}", headers=u["h_ayu"])
    assert r.json() == []
    toko = await pelanggan(db, nama="Toko Baru P2", sales_id=u["ayu"]["id"])
    so = await pesanan(db, toko, total=JT, number=q)
    await _sisip(db, "ar_receipts", "ar", entity_id=KSC, number=f"AR-{q}", customer_id=toko["id"], amount=1, status="posted",
                 method="cash", created_by="kasir", allocations=[{"order_id": so["id"], "amount": 1}], receipt_date="2026-12-20")
    r = await klien.get(f"/api/documents/trace-search?q={q}", headers=u["h_ayu"])
    assert {x["number"] for x in r.json()} >= {q, f"AR-{q}"}, r.text[:300]
    r = await klien.get(f"/api/documents/trace-search?q={q}", headers=u["h_bima"])
    assert r.json() == []


async def test_form_terima_uang_menyebut_tagihan_sales_sebelumnya(klien, u, db):
    """Pemegang toko baru: tagihan yang masih dipegang sales sebelumnya disebut jumlahnya (tanpa nomor & nilai)."""
    toko = await pelanggan(db, nama="Toko Oper", sales_id=u["ayu"]["id"])
    lama = await pesanan(db, toko, total=JT, sales_id=u["bima"]["id"], created_by=u["bima"]["id"],
                         sales_team=[{"sales_id": u["bima"]["id"], "role": "pic", "split_pct": 100.0}])
    r = await klien.get(f"/api/ar-receipts/open-orders?customer_id={toko['id']}", headers=u["h_ayu"])
    assert r.status_code == 200 and r.json() == [], r.text[:200]
    assert r.headers.get("X-Held-By-Others") == "1" and lama["id"] not in str(r.headers)
    r = await klien.get(f"/api/ar-receipts/open-orders?customer_id={toko['id']}", headers=u["h_bima"])
    assert [x["order_id"] for x in r.json()] == [lama["id"]] and r.headers.get("X-Held-By-Others") == "0"
    r = await klien.get(f"/api/ar-receipts/open-orders?customer_id={toko['id']}", headers=u["h_mgr"])
    assert [x["order_id"] for x in r.json()] == [lama["id"]] and r.headers.get("X-Held-By-Others") == "0"


# ─── 4. Satu aturan pemilik: daftar layar = unduhan ─────────────────────────────────────────────────────────────────
#: koleksi → (jalur daftar layar, dataset unduhan)
SAMA = {
    "sales_orders": ("/api/sales-orders", "sales_orders"), "sales_returns": ("/api/sales-returns", "sales_returns"),
    "ar_receipts": ("/api/ar-receipts", "ar_receipts"), "tax_invoices": ("/api/tax-invoices", "tax_invoices"),
    "credit_notes": ("/api/credit-notes", "credit_notes"), "credit_overrides": ("/api/credit-overrides", "credit_overrides"),
    "doc_amendments": ("/api/amendments", "doc_amendments"), "store_credit_ledger": ("", "store_credit_ledger"),
    "payment_variance_decisions": ("/api/payment-variances", "payment_variance_decisions"),
}


@pytest.fixture(scope="module")
async def dokumen(db, u):
    """Dua sales; tiap jenis dokumen: milik toko, milik pesanan (toko sudah pindah), dan yang diajukan sendiri."""
    for nm, lain in (("ayu", "bima"), ("bima", "ayu")):
        s = u[nm]
        toko = await pelanggan(db, nama=f"Toko Sama {nm}", sales_id=s["id"])
        pindah = await pelanggan(db, nama=f"Toko Pindah {nm}", sales_id=u[lain]["id"])
        for t, status in ((toko, "confirmed"), (pindah, "delivered")):
            so = await pesanan(db, t, status=status, total=JT, sales_id=s["id"], created_by=s["id"],
                               sales_team=[{"sales_id": s["id"], "role": "pic", "split_pct": 100.0}])
            dasar = {"entity_id": KSC, "customer_id": t["id"], "customer_name": t["name"], "order_id": so["id"]}
            await _sisip(db, "ar_receipts", "ar", **{k: v for k, v in dasar.items() if k != "order_id"}, number=_id("AR"), amount=1,
                         status="posted", method="cash", created_by="kasir", receipt_date="2026-12-20",
                         allocations=[{"order_id": so["id"], "amount": 1}])
            await _sisip(db, "tax_invoices", "fkt", **dasar, number=_id("FP"), status="issued", items=[])
            await _sisip(db, "credit_notes", "cn", **dasar, number=_id("CN"), status="issued", gross_amount=1.0)
            await _sisip(db, "credit_overrides", "co", **dasar, number=_id("CO"), status="pending", amount=1.0,
                         requested_by_id="kantor", requested_by="Kantor")
            await _sisip(db, "sales_returns", "rtr", **dasar, number=_id("RTR"), status="draft", items=[], created_by="Kantor")
            await _sisip(db, "doc_amendments", "amd", entity_id=KSC, number=_id("KOR"), doc_type="sales_order", doc_id=so["id"],
                         doc_number=so["number"], status="auto_applied", changes=[], proposed_by_id="kantor")
            await _sisip(db, "payment_variance_decisions", "pv", entity_id=KSC, customer_id=t["id"], customer_name=t["name"],
                         number=_id("PV"), status="pending", target_order_ids=[so["id"]], delta=1.0, amount=1.0)
            await _sisip(db, "store_credit_ledger", "sc", entity_id=KSC, customer_id=t["id"], customer_name=t["name"], amount=1.0,
                         type="adjust", status="posted", ref_number=_id("SC"))
    return True


@pytest.mark.parametrize("koleksi", sorted(SAMA))
async def test_daftar_layar_dan_unduhan_berisi_id_yang_sama(klien, u, db, dokumen, koleksi):
    from services import owner_scope as os_, pemilik_dokumen as pd
    jalur, dataset = SAMA[koleksi]
    for nm in ("ayu", "bima"):
        h, orang = u[f"h_{nm}"], u[nm]
        layar_db = set(await db[koleksi].distinct("id", await os_.saring(orang, koleksi, {"entity_id": KSC})))
        unduh_db = set(await db[koleksi].distinct("id", await pd.saring(koleksi, {"entity_id": KSC}, orang)))
        assert layar_db and layar_db == unduh_db, (nm, len(layar_db), len(unduh_db), layar_db ^ unduh_db)
        p = await klien.post("/api/export-center/preview", headers=h, json={"dataset": dataset, "limit": 1})
        assert p.status_code == 200, p.text[:300]
        assert p.json()["total"] == len(unduh_db) or koleksi == "sales_orders", (nm, p.json()["total"], len(unduh_db))
        if jalur:
            r = await klien.get(jalur, headers=h)
            assert r.status_code == 200, r.text[:300]
            j = r.json()
            baris = j if isinstance(j, list) else j.get("items") or j.get("rows") or []
            assert {b["id"] for b in baris} <= layar_db and baris, (nm, len(baris), len(layar_db))
            if koleksi not in ("sales_orders",):   # daftar Pesanan memisahkan pesanan sample ke layarnya sendiri
                assert {b["id"] for b in baris} == layar_db, (nm, {b["id"] for b in baris} ^ layar_db)


async def test_registri_pemilik_tunggal():
    """Koleksi di `OWNER_SCOPE` tidak punya aturan kedua di `pemilik_dokumen`."""
    from entity_scope import OWNER_SCOPE
    from services import pemilik_dokumen as pd
    assert sorted(set(pd.ATURAN_SENDIRI) & set(OWNER_SCOPE)) == []
    assert set(pd.ATURAN) >= {"sales_orders", "ar_receipts", "shipments", "price_approvals"}
