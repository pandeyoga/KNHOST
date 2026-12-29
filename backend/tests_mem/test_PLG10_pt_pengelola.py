"""PLG-T10 (KP-5) — PT pengelola konsisten + penjaga pesanan. Lingkungan B (database tiruan).

Keputusan pemilik KP-5: toko hanya belanja di PT pengelolanya (`customers.entity_id`); pindah PT = PT lama berhenti
melayaninya. Uang sudah per (pelanggan, PT dokumen); umur piutang, akses, status kredit, dan daftar tagih kini mengikuti
PT PESANAN. Anti-sasaran: aturan baru tidak menolak pesanan yang sedang berjalan (konfirmasi pesanan lama, pengganti
retur, konversi pesanan khusus, pengajuan harga untuk pesanan yang sudah ada).

Fixture: toko & pesanan DISISIP (`pembantu_plg`); surat jalan + jurnal pendapatannya disisip (pola PK-41, sama dengan
`test_PLG9`); pindah PT lewat `customer_ownership.pindah_pengelola(kind="pindah_pt")`. Sales KSC S1 (pemegang), S2
(sales lain), S3 (anggota tim pendamping); SK = sales Kanda (daftar sales Kanda).

Hitung tangan:
  U3 toko Tiga: pesanan KSC 400.000 dibuat 25 Sep, SJ penuh 1 Okt (termin 30 hari → JT 31 Okt, lewat), belum dibayar;
     pindah ke Kanda → umur piutang KSC: toko Tiga sisa 400.000, lewat 400.000; Kanda: toko Tiga tidak ada (0);
     gabungan KSC + Kanda: 400.000 (satu kali, tidak ganda).
  U6 toko Enam (pengelola KSC): plafon KSC 1.000.000; pesanan KSC 600.000 belum dikirim (NET30); pesanan Kanda lama
     900.000 belum dikirim. Status daftar = hitungan KSC saja: 600.000 ÷ 1.000.000 = 60 % < ambang peringatan 80 %
     → `active` (dulu Σ semua PT 1.500.000 > plafon → `blocked`). Dengan PT Kanda: piutang 900.000.
  U7 toko Tujuh: pesanan KSC 300.000, SJ 1 Okt (JT 31 Okt, lewat), PIC tim pesanan S1; pindah ke Kanda → daftar tagih
     KSC memuat pesanan itu (penagih S1, sisa 300.000), daftar tagih Kanda tidak; papan beranda S1 (KSC) memuat toko
     Tujuh 300.000 / 300.000 — sama dengan daftar tagih.
"""
from __future__ import annotations

import csv
import io
import uuid
from typing import Any, Dict, List

import pytest

from core_utils import now_iso
from pembantu_plg import pelanggan, pesanan

KSC, KANDA = "ent_ksc", "ent_kanda"
AKTOR = {"id": "usr_uji_plg10", "name": "Uji PLG10"}
TERMIN = {"payment_term_days": 30, "payment_term_code": "NET30"}
PESAN_PT = "Toko {nama} dikelola {pt}. Pesanan hanya bisa dibuat di PT pengelolanya."
PESAN_SALES = "Toko {nama} dipegang {sales}. Pesanan hanya bisa dibuat oleh sales pemegangnya."


def _uid(awal: str) -> str:
    return f"{awal}_plg10_{uuid.uuid4().hex[:8]}"


async def _pt(db, eid: str) -> str:
    e = await db.business_entities.find_one({"id": eid}, {"_id": 0}) or {}
    return e.get("legal_name") or e.get("name") or e.get("short_name") or eid


def _items(total: float) -> List[Dict[str, Any]]:
    return [{"product_id": "prd_plg10", "sku": "PLG10", "product_name": "Kain PLG10", "category": "PLG10",
             "line_code": "woven", "quantity": 10, "base_quantity": 10, "unit": "yard", "base_unit": "yard",
             "price": total / 10, "line_total": total, "unit_cost": 0}]


async def _kirim(db, so: Dict[str, Any], nilai: float, tanggal: str) -> str:
    """Surat jalan + jurnal pendapatannya (Dr piutang / Cr pendapatan) bertanggal `tanggal` (PK-41) → nomor SJ."""
    from services import gl_service as gl
    shid = _uid("sj")
    nomor = f"SJ-PLG10-{shid[-6:]}"
    await db.shipments.insert_one({"id": shid, "shipment_no": nomor, "order_id": so["id"], "status": "dispatched",
                                   "entity_id": so["entity_id"], "created_at": f"{tanggal}T03:00:00+00:00"})
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": nilai, "credit": 0},
                                  {"account_code": "4-1000", "debit": 0, "credit": nilai}],
                           description="fixture PLG10 shipment_revenue", date=tanggal, source_type="shipment_revenue",
                           source_id=shid, entity_id=so["entity_id"], created_by="uji", source_label=nomor,
                           ref={"order_id": so["id"], "order_number": so["number"]})
    return nomor


async def _pindah_pt(cid: str, sales_id: str) -> Dict[str, Any]:
    from services import customer_ownership as co
    hasil = await co.pindah_pengelola(cid, to_sales_id=sales_id, to_entity_id=KANDA, reason="toko pindah wilayah PT",
                                      kind="pindah_pt", actor=AKTOR)
    return hasil["customer"]


async def _toko_pindah(db, uji, nama: str, total: float) -> tuple:
    """Toko milik S1 di KSC + satu pesanan KSC terkirim penuh 1 Okt (lewat tempo), lalu dipindah ke Kanda (SK)."""
    from services import customer_balance_service as cbs
    cus = await pelanggan(db, nama=nama, sales_id=uji["s1"]["id"], created_at="2026-09-01")
    so = await pesanan(db, cus, status="shipped", total=total, created_at="2026-09-25", items=_items(total), **TERMIN)
    so["_sj"] = await _kirim(db, so, total, "2026-10-01")
    await cbs.refresh(cus["id"], KSC)
    sesudah = await _pindah_pt(cus["id"], uji["sk"]["id"])
    assert sesudah["entity_id"] == KANDA and sesudah["assigned_sales_id"] == uji["sk"]["id"]
    return sesudah, so


async def _stok(db, ent: str, panjang: float, unit: str = "meter") -> str:
    """Produk baru + satu roll SEPANJANG pesanan (database tiruan tidak mendukung reservasi sebagian roll)."""
    pid = _uid("prd")
    wh = f"wh_plg10_{ent}"
    if not await db.warehouses.find_one({"id": wh}):
        await db.warehouses.insert_one({"id": wh, "name": f"Gudang PLG10 {ent}", "entity_id": ent, "city": "Bandung"})
    await db.products.insert_one({"id": pid, "sku": f"PLG10-{pid[-8:]}", "name": f"Kain PLG10 {pid[-4:]}",
                                  "price": 20000, "base_unit": unit, "status": "active", "lifecycle": "produksi",
                                  "category": "uji"})
    await db.inventory_rolls.insert_one({
        "id": _uid("roll"), "roll_no": _uid("R"), "product_id": pid, "owner_entity_id": ent, "warehouse_id": wh,
        "status": "available", "active_movement": None, "length_remaining": float(panjang), "lot": "L-PLG10",
        "grade": "A", "created_at": now_iso()})
    return pid


async def _pesan(klien, h, cus: Dict[str, Any], ent: str, pid: str, meter: float = 10):
    return await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": ent,
        "payment_term_code": "NET30", "items": [{"product_id": pid, "quantity": meter, "unit": "meter"}]})


async def _sales(db, akun, nama: str, ent: str = KSC) -> Dict[str, Any]:
    u = await akun("sales", entitas=(ent,))
    await db.users.update_one({"id": u["id"]}, {"$set": {"name": nama}})
    return {**u, "name": nama}


@pytest.fixture(scope="module")
async def uji(db, akun, sesi, kepala_admin):
    s1 = await _sales(db, akun, "Sales S1 PLG10")
    s2 = await _sales(db, akun, "Sales S2 PLG10")
    s3 = await _sales(db, akun, "Sales S3 PLG10")
    sk = await _sales(db, akun, "Sales SK PLG10", KANDA)
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    return {"s1": s1, "s2": s2, "s3": s3, "sk": sk, "adm": adm, "h_adm": kepala_admin,
            "h_adm_kanda": await sesi(adm, entitas=KANDA),
            "h_s1": await sesi(s1), "h_s2": await sesi(s2), "h_s3": await sesi(s3)}


# ═══ U1 — pesanan di PT lain ditolak (semua jalur buat pesanan) ══════════════════════════════════════════════════════
async def test_PLG10_U1_pesanan_di_pt_lain_ditolak(klien, db, uji):
    cus = await pelanggan(db, nama="Michi PLG10", sales_id=uji["s1"]["id"])
    pid = await _stok(db, KANDA, 10)
    h = uji["h_adm_kanda"]
    galat = {"code": "BUKAN_PT_PENGELOLA", "message": PESAN_PT.format(nama="Michi PLG10", pt=await _pt(db, KSC))}
    r = await _pesan(klien, h, cus, KANDA, pid)
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == galat
    r = await klien.post("/api/special-orders", headers=h, json={
        "customer_id": cus["id"], "entity_id": KANDA, "title": "Motif PLG10", "expected_delivery": "2027-01-15"})
    assert (r.status_code, r.json()["detail"]) == (409, galat), r.text
    r = await klien.post("/api/price-approvals", headers=h, json={
        "customer_id": cus["id"], "product_id": pid, "requested_price": 15000, "entity_id": KANDA})
    assert (r.status_code, r.json()["detail"]) == (409, galat), r.text
    # tanpa tulisan apa pun
    for coll in ("sales_orders", "special_orders", "price_approvals"):
        assert await db[coll].count_documents({"customer_id": cus["id"]}) == 0, coll


# ═══ U2 — sales lain ditolak; anggota tim & pelanggan umum boleh ═════════════════════════════════════════════════════
async def test_PLG10_U2_sales_lain_ditolak(klien, db, uji):
    s1, s3 = uji["s1"], uji["s3"]
    tim = [{"sales_id": s1["id"], "name": s1["name"], "role": "pic", "split_pct": 70.0},
           {"sales_id": s3["id"], "name": s3["name"], "role": "co", "split_pct": 30.0}]
    cus = await pelanggan(db, nama="Dua PLG10", sales_id=s1["id"], team=tim)
    galat = {"code": "TOKO_SALES_LAIN", "message": PESAN_SALES.format(nama="Dua PLG10", sales=s1["name"])}
    pid = await _stok(db, KSC, 10)
    r = await _pesan(klien, uji["h_s2"], cus, KSC, pid)
    assert (r.status_code, r.json()["detail"]) == (403, galat), r.text
    r = await klien.post("/api/special-orders", headers=uji["h_s2"], json={
        "customer_id": cus["id"], "title": "Motif PLG10", "expected_delivery": "2027-01-15"})
    assert (r.status_code, r.json()["detail"]) == (403, galat), r.text
    r = await klien.post("/api/price-approvals", headers=uji["h_s2"], json={
        "customer_id": cus["id"], "product_id": pid, "requested_price": 15000})
    assert (r.status_code, r.json()["detail"]) == (403, galat), r.text
    assert await db.sales_orders.count_documents({"customer_id": cus["id"]}) == 0
    # anggota tim pendamping → boleh
    r = await _pesan(klien, uji["h_s3"], cus, KSC, pid)
    assert r.status_code == 200, r.text
    assert r.json()["entity_id"] == KSC
    # pelanggan umum (`shared_walk_in`) → semua sales boleh
    umum = await pelanggan(db, nama="Umum PLG10", sales_id=s1["id"], shared_walk_in=True)
    r = await _pesan(klien, uji["h_s2"], umum, KSC, await _stok(db, KSC, 10))
    assert r.status_code == 200, r.text


# ═══ U3 — pindah PT: umur piutang pesanan lama tetap di PT lama ══════════════════════════════════════════════════════
async def test_PLG10_U3_pindah_pt_umur_piutang_tetap(db, uji):
    from services.ar_aging_service import aging_report, customer_aging_detail, piutang_per_pesanan
    cus, so = await _toko_pindah(db, uji, "Tiga PLG10", 400_000)
    rep = {c["customer_id"]: c for c in (await aging_report(KSC))["customers"]}
    assert (rep[cus["id"]]["outstanding"], rep[cus["id"]]["overdue"], rep[cus["id"]]["orders"]) == (
        400_000, 400_000, 1), rep.get(cus["id"])
    rep_k = {c["customer_id"]: c for c in (await aging_report(KANDA))["customers"]}
    assert cus["id"] not in rep_k, rep_k.get(cus["id"])
    gab = {c["customer_id"]: c for c in (await aging_report({"$in": [KSC, KANDA]}))["customers"]}
    assert gab[cus["id"]]["outstanding"] == 400_000
    det = await customer_aging_detail(cus["id"], entity_ids=[KSC])
    assert det is not None, "PT lama harus tetap melihat piutang lamanya (bukan 404)"
    assert (det["totals"]["total"], [i["order_id"] for i in det["items"]]) == (400_000, [so["id"]])
    det_k = await customer_aging_detail(cus["id"], entity_ids=[KANDA])
    assert det_k is not None and det_k["items"] == [] and det_k["totals"]["total"] == 0
    # papan/angka per sales (PLG-T9) memakai pemuat yang sama → ikut PT pesanan
    assert so["id"] in {r["order_id"] for r in await piutang_per_pesanan(KSC)}
    assert so["id"] not in {r["order_id"] for r in await piutang_per_pesanan(KANDA)}


# ═══ U4 — pengguna PT lama tetap bisa membuka rekening koran & rincian umur piutang ═══════════════════════════════════
async def test_PLG10_U4_akses_pt_lama(klien, db, uji, akun, sesi, peran_tanpa_acuan):
    cus, _so = await _toko_pindah(db, uji, "Empat PLG10", 250_000)
    # peran keuangan satu PT (peran bawaan `finance` lintas PT, K-FIN-01 — jadi dibuat peran tanpa lintas PT)
    rid = await peran_tanpa_acuan({"customer": ["view"], "ar_receipt": ["view"], "accounting": ["view"]},
                                  label="PLG10 Keuangan KSC")
    fin = await akun(rid, entitas=(KSC,))
    h = await sesi(fin, entitas=KSC)
    r = await klien.get(f"/api/customers/{cus['id']}/statement", headers=h, params={"entity_id": KSC})
    assert r.status_code == 200, r.text
    r = await klien.get(f"/api/ar/aging/{cus['id']}", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["totals"]["total"] == 250_000
    # toko Kanda yang tidak pernah punya dokumen di KSC tetap di luar cakupan
    lain = await pelanggan(db, nama="Empat Kanda PLG10", ent=KANDA, sales_id=uji["sk"]["id"])
    r = await klien.get(f"/api/customers/{lain['id']}/statement", headers=h, params={"entity_id": KSC})
    assert r.status_code == 403, r.text


# ═══ U5 — pengganti retur toko yang sudah pindah PT/sales: terbit di PT asal, atribusi pesanan asal ═════════════════
async def test_PLG10_U5_pengganti_retur(klien, db, uji):
    from services import store_credit_service as sc
    from services.customer_order_guard import periksa_pelanggan_pesanan
    s1 = uji["s1"]
    cus = await pelanggan(db, nama="Lima PLG10", sales_id=s1["id"], created_at="2026-09-01")
    prd = await _stok(db, KSC, 100, unit="yard")
    asal = await pesanan(db, cus, status="shipped", total=1_000_000, created_at="2026-10-01",
                         attribution=[(s1["id"], 1.0)], shipping_address_id=f"addr_{cus['id']}",
                         fulfillment_method="kirim", qc_request={"mode": "none"},
                         items=[{"product_id": prd, "quantity": 100, "base_quantity": 100, "line_total": 1_000_000,
                                 "price": 10_000, "unit": "yard", "grade": "A"}], **TERMIN)
    ret = {"id": _uid("sr"), "number": f"RET-PLG10-{uuid.uuid4().hex[:12]}", "order_id": asal["id"], "entity_id": KSC,
           "customer_id": cus["id"], "return_type": "penggantian", "status": "credit_settled", "created_at": now_iso(),
           "items": [{"product_id": prd, "product_name": "Kain PLG10", "unit": "yard", "quantity_returned": 100,
                      "grade": "A", "inspection": {"accepted_qty": 100, "grade": "A"}}]}
    await db.sales_returns.insert_one(dict(ret))
    await sc.issue(customer_id=cus["id"], entity_id=KSC, amount=2_000_000, ref_type="sales_return", ref_id=ret["id"],
                   ref_number=ret["number"], note="uji PLG10 (FIXTURE)", actor="uji")
    sesudah = await _pindah_pt(cus["id"], uji["sk"]["id"])
    # penjaga TANPA penanda: S1 (bukan pemegang lagi) memesan di KSC untuk toko Kanda → ditolak
    with pytest.raises(Exception) as e:
        await periksa_pelanggan_pesanan(sesudah, s1, KSC)
    assert e.value.status_code == 409 and e.value.detail["code"] == "BUKAN_PT_PENGELOLA"
    await periksa_pelanggan_pesanan(sesudah, s1, KSC, pengganti_retur=True)   # pengecualian: lolos
    # jalur nyata: S1 membuat pesanan pengganti retur pesanan lamanya
    r = await klien.post(f"/api/sales-returns/{ret['id']}/replacement-order", headers=uji["h_s1"],
                         json={"items": [{"product_id": prd, "qty_yard": 100}]})
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"id": r.json()["order"]["id"]}, {"_id": 0})
    assert so["entity_id"] == KSC and so["customer_id"] == cus["id"]
    assert so["replacement_for_return"]["return_id"] == ret["id"]
    # atribusi = pesanan asal (S1), bukan pemegang toko sekarang (SK)
    assert so["sales_attribution"] == [{"sales_id": s1["id"], "split": 1.0}], so["sales_attribution"]
    assert [m["sales_id"] for m in so["sales_team"]] == [s1["id"]] and so["sales_id"] == s1["id"]


# ═══ U6 — status kredit daftar = PT pengelola saja ═══════════════════════════════════════════════════════════════════
async def test_PLG10_U6_status_kredit_satu_pt(db, uji):
    from pembantu_crt3 import profil
    from services import customer_balance_service as cbs
    from services.customer_service import compute_customer_credit, enrich_customer
    cus = await pelanggan(db, nama="Enam PLG10", sales_id=uji["s1"]["id"])
    await profil(db, cus["id"], KSC, plafon=1_000_000)
    await pesanan(db, cus, status="confirmed", total=600_000, ent=KSC, created_at="2026-12-01", **TERMIN)
    await pesanan(db, cus, status="confirmed", total=900_000, ent=KANDA, created_at="2026-08-01", **TERMIN)
    await cbs.refresh(cus["id"], KSC)
    await cbs.refresh(cus["id"], KANDA)
    c = await compute_customer_credit(cus)
    assert (c["credit_limit"], c["ar_outstanding"], c["status"]) == (1_000_000, 600_000, "active"), c
    assert (await enrich_customer(cus))["credit"]["status"] == "active"
    assert (await compute_customer_credit(cus, KANDA))["ar_outstanding"] == 900_000


# ═══ U7 — daftar tagih per PT pesanan ════════════════════════════════════════════════════════════════════════════════
async def test_PLG10_U7_daftar_tagih_per_pt_pesanan(db, uji):
    from services import home_service
    from services.customer_service import can_collect_customer, collection_worklist
    cus, so = await _toko_pindah(db, uji, "Tujuh PLG10", 300_000)
    adm, s1 = uji["adm"], uji["s1"]
    baris = {r["order_id"]: r for r in await collection_worklist(adm, entity_id=KSC, entity_ids=[KSC])}
    assert so["id"] in baris and baris[so["id"]]["outstanding"] == 300_000, baris.get(so["id"])
    assert so["id"] not in {r["order_id"] for r in await collection_worklist(adm, entity_id=KANDA,
                                                                              entity_ids=[KANDA])}
    # sales lama (PIC tim pesanan) tetap menagih pesanan lamanya di PT lama
    milik = {r["order_id"]: r for r in await collection_worklist(s1, entity_ids=[KSC])}
    assert (milik[so["id"]]["penanggung_jawab_id"], milik[so["id"]]["peran_tagih"]) == (s1["id"], "penanggung_jawab")
    assert await can_collect_customer(s1, cus) is True
    # papan beranda sales = daftar tagih (cakupan PT pesanan sama)
    papan = {c["id"]: c for c in (await home_service.sales_home(s1["id"], KSC))["collections"]}
    assert (papan[cus["id"]]["ar_outstanding"], papan[cus["id"]]["overdue_amount"]) == (300_000, 300_000), papan


# ═══ U8 — ekspor pelanggan dengan cakupan baris; toko `merged` tidak ikut ══════════════════════════════════════════
async def test_PLG10_U8_ekspor_cakupan(klien, db, uji, akun, sesi, kepala_admin):
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "PLG10 Ekspor Sendiri", "base_role": "", "description": "peran uji",
        "permissions": {"customer": ["view", "export"]}, "traits": {"data_scope": "milik_sendiri"}})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    u = await akun(rid, entitas=(KSC,))
    milik = await pelanggan(db, nama="Milik PLG10", sales_id=u["id"])
    lain = await pelanggan(db, nama="Lain PLG10", sales_id=uji["s1"]["id"])
    gabung = await pelanggan(db, nama="Gabung PLG10", sales_id=u["id"], status="merged", merged_into=milik["id"])

    async def _ids(h) -> set:
        r = await klien.get("/api/master-data/export-customers", headers=h)
        assert r.status_code == 200, r.text
        return {row["id"] for row in csv.DictReader(io.StringIO(r.text))}

    ids = await _ids(await sesi(u, entitas=KSC))
    assert milik["id"] in ids and lain["id"] not in ids and gabung["id"] not in ids
    ids = await _ids(kepala_admin)
    assert milik["id"] in ids and lain["id"] in ids and gabung["id"] not in ids


# ═══ U9 — anti-sasaran: pesanan yang sedang berjalan untuk toko yang sudah pindah tetap jalan ══════════════════════
async def test_PLG10_U9_pesanan_berjalan_tetap_jalan(klien, db, uji):
    cus = await pelanggan(db, nama="Sembilan PLG10", sales_id=uji["s1"]["id"])
    pid = await _stok(db, KSC, 10)
    so = await pesanan(db, cus, status="approved", total=200_000, verification={"status": "verified"},
                       approval_required=False, items=[], **TERMIN)
    await _pindah_pt(cus["id"], uji["sk"]["id"])
    r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=uji["h_adm"], json={})
    assert r.status_code == 200, r.text
    assert (await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}))["status"] == "confirmed"
    # pengajuan harga untuk pesanan yang SUDAH ADA (lanjutan) tetap boleh di PT pesanan; harga baru di PT lama ditolak
    r = await klien.post("/api/price-approvals", headers=uji["h_adm"], json={
        "customer_id": cus["id"], "product_id": pid, "requested_price": 15000, "entity_id": KSC, "so_id": so["id"]})
    assert r.status_code == 200, r.text
    r = await klien.post("/api/price-approvals", headers=uji["h_adm"], json={
        "customer_id": cus["id"], "product_id": pid, "requested_price": 15000, "entity_id": KSC})
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "BUKAN_PT_PENGELOLA"), r.text


# ═══ U11 — permintaan desain untuk pelanggan yang sudah digabung → 409 ═══════════════════════════════════════════════
async def test_PLG10_U11_permintaan_desain_pelanggan_digabung(db, uji):
    from fastapi import HTTPException
    from services import design_request_service as svc
    induk = await pelanggan(db, nama="Induk PLG10", sales_id=uji["s1"]["id"], code="CUS-INDUK-PLG10")
    gabung = await pelanggan(db, nama="Gabungan PLG10", sales_id=uji["s1"]["id"], status="merged",
                             merged_into=induk["id"])
    with pytest.raises(HTTPException) as e:
        await svc.create({"brief": "Motif bunga untuk musim depan", "customer_id": gabung["id"]}, uji["adm"], KSC)
    assert e.value.status_code == 409 and e.value.detail["code"] == "PELANGGAN_DIGABUNG"
    assert await db.design_requests.count_documents({"customer_id": gabung["id"]}) == 0


# ═══ U12 — ruling R-T10a: akses PT lama hanya BACA; ubah = PT pengelola saja ══════════════════════════════════════════
async def test_PLG10_U12_akses_pt_lama_hanya_baca(klien, db, uji, akun, sesi, peran_tanpa_acuan):
    from fastapi import HTTPException
    from services.crm_omnichannel_service import convert_lead
    cus, _so = await _toko_pindah(db, uji, "Duabelas PLG10", 150_000)
    rid = await peran_tanpa_acuan({"customer": ["view", "update"], "ar_receipt": ["view"], "accounting": ["view"],
                                   "credit_profile": ["view", "update"], "credit_override": ["view", "create"]},
                                  label="PLG10 Keuangan Ubah")
    lama = await akun(rid, entitas=(KSC,))
    h = await sesi(lama, entitas=KSC)
    # baca → 200
    r = await klien.get(f"/api/customers/{cus['id']}/statement", headers=h, params={"entity_id": KSC})
    assert r.status_code == 200, r.text
    r = await klien.get(f"/api/ar/aging/{cus['id']}", headers=h)
    assert r.status_code == 200, r.text
    # ubah → 403 (pesan penolakan yang sudah ada di tiap jalur)
    r = await klien.patch(f"/api/customers/{cus['id']}", headers=h, json={"data": {"tags": ["uji PLG10"]}})
    assert (r.status_code, r.json()["detail"]) == (403, "Customer ini bukan milik Anda"), r.text
    r = await klien.post(f"/api/customers/{cus['id']}/addresses", headers=h, json={
        "label": "Gudang", "recipient_name": "Bu Rina", "city": "Bandung", "address": "Jl. Uji No. 12"})
    assert (r.status_code, r.json()["detail"]) == (403, "Customer ini bukan milik Anda"), r.text
    r = await klien.post(f"/api/customers/{cus['id']}/credit-profile-requests", headers=h, json={
        "entity_id": KSC, "changes": {"credit_limit": 5_000_000}, "reason": "naikkan plafon toko"})
    assert (r.status_code, r.json()["detail"]) == (403, "Pelanggan ini di luar cakupan Anda."), r.text
    r = await klien.post(f"/api/customers/{cus['id']}/credit-override", headers=h, json={
        "amount": 100_000, "scope": "pelanggan", "reason_code": "cr_riwayat_baik", "entity_id": KSC})
    assert (r.status_code, r.json()["detail"]) == (403, "Customer ini bukan milik Anda"), r.text
    lead = {"id": _uid("lead"), "name": "Bu Rina", "company": "Duabelas PLG10", "entity_id": KANDA, "status": "new",
            "created_at": now_iso()}
    await db.crm_leads.insert_one(dict(lead))
    with pytest.raises(HTTPException) as e:
        await convert_lead(lead["id"], lama, cus["id"])
    assert e.value.status_code == 403
    assert (await db.customers.find_one({"id": cus["id"]}, {"_id": 0})).get("tags") != ["uji PLG10"]
    # pembanding: pengguna PT pengelola (Kanda) dengan peran yang sama boleh mengubah
    h_k = await sesi(await akun(rid, entitas=(KANDA,)), entitas=KANDA)
    r = await klien.patch(f"/api/customers/{cus['id']}", headers=h_k, json={"data": {"tags": ["uji PLG10"]}})
    assert r.status_code == 200, r.text


# ═══ U10 — konversi pesanan khusus yang sudah disetujui (lanjutan) tetap terbit di PT pesanan khusus ═════════════════
async def test_PLG10_U10_konversi_pesanan_khusus(klien, db, uji):
    cus = await pelanggan(db, nama="Sepuluh PLG10", sales_id=uji["s1"]["id"])
    pid = await _stok(db, KSC, 10)
    od = {"id": _uid("spo"), "number": f"OD-PLG10-{uuid.uuid4().hex[:12]}", "customer_id": cus["id"],
          "customer_name": cus["name"], "entity_id": KSC, "status": "confirmed", "request_types": [],
          "linked_product_id": pid, "custom_item": {"description": "Motif PLG10", "quantity": 10, "unit": "meter"},
          "shipping_address": {"id": f"addr_{cus['id']}"}, "created_by": "uji", "created_at": now_iso()}
    await db.special_orders.insert_one(dict(od))
    await _pindah_pt(cus["id"], uji["sk"]["id"])
    r = await klien.post(f"/api/special-orders/{od['id']}/convert-to-so", headers=uji["h_adm"])
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"source_special_order_id": od["id"]}, {"_id": 0})
    assert so and so["entity_id"] == KSC and so["customer_id"] == cus["id"]


# ═══ Putaran perbaikan 1 (tinjauan Task 10) ═══════════════════════════════════════════════════════════════════════════
async def _peran_ksc(peran_tanpa_acuan, akun, sesi, label: str) -> Dict[str, str]:
    """Peran baca non-lintas-PT, cakupan "semua", hanya berhak `ent_ksc` → kepala sesi KSC."""
    rid = await peran_tanpa_acuan({"customer": ["view"], "order": ["view"], "ar_receipt": ["view"],
                                   "accounting": ["view"]}, label=label)
    return await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)


# C1 — kartu 360 (agregat lintas PT) butuh PT pengelola; rekening koran & rincian umur piutang (per PT) tetap 200.
# Hitung tangan: toko pindah KSC → Kanda; pesanan KSC lama 150.000 (SJ 1 Okt); pesanan Kanda baru 777.000 (SJ 6 Des).
# Rekening koran KSC 1 Sep–31 Des: hanya SJ KSC (nominal tersamar untuk peran ini, jadi dicek lewat nomor dokumen).
# Rincian umur piutang KSC: hanya pesanan KSC.
async def test_PLG10_U13_kartu_360_butuh_pt_pengelola(klien, db, uji, akun, sesi, peran_tanpa_acuan):
    cus, so = await _toko_pindah(db, uji, "Tigabelas PLG10", 150_000)
    so_k = await pesanan(db, cus, status="shipped", total=777_000, ent=KANDA, created_at="2026-12-05",
                         items=_items(777_000), **TERMIN)
    sj_k = await _kirim(db, so_k, 777_000, "2026-12-06")
    h = await _peran_ksc(peran_tanpa_acuan, akun, sesi, "PLG10 Baca KSC 360")
    r = await klien.get(f"/api/customers/{cus['id']}/360", headers=h)
    assert r.status_code == 403, r.text
    r = await klien.get(f"/api/customers/{cus['id']}/owner-history", headers=h)
    assert r.status_code == 403, r.text
    r = await klien.get(f"/api/customers/{cus['id']}/statement", headers=h,
                        params={"entity_id": KSC, "from": "2026-09-01", "to": "2026-12-31"})
    assert r.status_code == 200, r.text
    nomor = {row["doc_number"] for row in r.json()["rows"]}
    assert so["_sj"] in nomor and sj_k not in nomor, r.json()["rows"]
    r = await klien.get(f"/api/ar/aging/{cus['id']}", headers=h)
    assert r.status_code == 200, r.text
    assert [i["order_id"] for i in r.json()["items"]] == [so["id"]]


# I1 — baris saldo NOL (tercipta oleh bacaan) bukan dasar akses: toko Kanda, pengguna KSC-saja → 403; admin membuka
# pratinjau status kredit toko itu di KSC (membuat baris nol KSC); pengguna KSC-saja tetap 403.
async def test_PLG10_U14_baris_saldo_nol_bukan_akses(klien, db, uji, akun, sesi, peran_tanpa_acuan, kepala_admin):
    cus = await pelanggan(db, nama="Empatbelas PLG10", ent=KANDA, sales_id=uji["sk"]["id"])
    h = await _peran_ksc(peran_tanpa_acuan, akun, sesi, "PLG10 Baca KSC Nol")
    r = await klien.get(f"/api/customers/{cus['id']}/statement", headers=h, params={"entity_id": KSC})
    assert r.status_code == 403, r.text
    r = await klien.get(f"/api/customers/{cus['id']}/credit-status", headers=kepala_admin, params={"entity_id": KSC})
    assert r.status_code == 200, r.text
    assert await db.customer_balances.find_one({"customer_id": cus["id"], "entity_id": KSC}), "baris nol KSC tercipta"
    r = await klien.get(f"/api/customers/{cus['id']}/statement", headers=h, params={"entity_id": KSC})
    assert r.status_code == 403, r.text


# I2 — pengajuan harga = lanjutan HANYA bila lingkup akhir `order` DAN pelaku boleh membuka pesanan itu.
async def test_PLG10_U15_pengajuan_harga_lanjutan_dijaga(klien, db, uji):
    s1 = uji["s1"]
    cus = await pelanggan(db, nama="Limabelas PLG10", sales_id=s1["id"])
    so = await pesanan(db, cus, status="confirmed", total=200_000, **TERMIN)
    pid = await _stok(db, KSC, 10)
    dasar = {"customer_id": cus["id"], "product_id": pid, "requested_price": 15000, "entity_id": KSC, "so_id": so["id"]}
    galat = {"code": "TOKO_SALES_LAIN", "message": PESAN_SALES.format(nama="Limabelas PLG10", sales=s1["name"])}
    for lingkup in ("standing", "order"):   # S2 bukan pemegang dan bukan pemilik pesanan S1
        r = await klien.post("/api/price-approvals", headers=uji["h_s2"], json={**dasar, "scope": lingkup})
        assert (r.status_code, r.json()["detail"]) == (403, galat), (lingkup, r.text)
    await _pindah_pt(cus["id"], uji["sk"]["id"])
    # S1 (pemilik pesanan KSC, bukan pemegang lagi): lingkup pesanan → lanjutan 200; langganan → penjaga penuh 409
    r = await klien.post("/api/price-approvals", headers=uji["h_s1"], json={**dasar, "scope": "order"})
    assert r.status_code == 200 and r.json()["scope"] == "order", r.text
    r = await klien.post("/api/price-approvals", headers=uji["h_s1"], json={**dasar, "scope": "standing"})
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "BUKAN_PT_PENGELOLA"), r.text
    assert await db.price_approvals.count_documents({"customer_id": cus["id"], "scope": "standing"}) == 0


# I3 — redesign = pesanan baru: penjaga penuh dengan PT = PT pesanan khusus asal.
async def test_PLG10_U16_redesign_dijaga(klien, db, uji, kepala_admin):
    cus = await pelanggan(db, nama="Enambelas PLG10", sales_id=uji["s1"]["id"])
    dsg = _uid("dsg")
    await db.design_gallery.insert_one({"id": dsg, "code": "DSG-PLG10", "title": "Motif PLG10",
                                        "created_at": now_iso()})

    async def _od() -> str:
        od = {"id": _uid("spo"), "number": f"OD-PLG10-{uuid.uuid4().hex[:12]}", "customer_id": cus["id"],
              "customer_name": cus["name"], "entity_id": KSC, "status": "confirmed", "request_types": ["printing"],
              "items": [{"id": _uid("soi"), "line_no": 1, "description": "Motif PLG10", "quantity": 10, "unit": "meter",
                         "target_price": 20000, "source_design_id": dsg}],
              "created_by": "uji", "created_at": now_iso()}
        await db.special_orders.insert_one(dict(od))
        return od["id"]

    od1, od2 = await _od(), await _od()
    alasan = {"reason": "ganti motif bunga"}
    r = await klien.post(f"/api/special-orders/{od1}/redesign", headers=uji["h_s1"], json=alasan)
    assert r.status_code == 200, r.text   # PT sama, oleh pemegang → tetap jalan
    await _pindah_pt(cus["id"], uji["sk"]["id"])
    n = await db.special_orders.count_documents({"customer_id": cus["id"]})
    r = await klien.post(f"/api/special-orders/{od2}/redesign", headers=kepala_admin, json=alasan)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "BUKAN_PT_PENGELOLA"), r.text
    assert await db.special_orders.count_documents({"customer_id": cus["id"]}) == n


# ═══ U17 — R-T14a: toko TANPA pemegang → kode tersendiri TOKO_LEPAS (bukan "dipegang -"); toko milik sales lain tetap TOKO_SALES_LAIN
async def test_PLG10_U17_toko_lepas_kode_tersendiri(klien, db, uji):
    lepas = await pelanggan(db, nama="Lepas PLG10")          # tanpa assigned_sales_id & tanpa tim
    pid = await _stok(db, KSC, 10)
    galat = {"code": "TOKO_LEPAS", "message": "Toko ini belum dipegang sales. Minta Admin Sales/manajer menetapkan pemegang dulu."}
    r = await _pesan(klien, uji["h_s1"], lepas, KSC, pid)
    assert (r.status_code, r.json()["detail"]) == (403, galat), r.text
    assert await db.sales_orders.count_documents({"customer_id": lepas["id"]}) == 0
    milik = await pelanggan(db, nama="Milik PLG10", sales_id=uji["s2"]["id"])   # milik S2 → S1 tetap TOKO_SALES_LAIN
    r = await _pesan(klien, uji["h_s1"], milik, KSC, pid)
    assert (r.status_code, r.json()["detail"]["code"]) == (403, "TOKO_SALES_LAIN"), r.text


# ═══ PLG-AKHIR — PT pesanan dihormati di penagihan, denda, Tanya KN, dan ringkasan rincian ═════════════════════════
# I5 — Tanya KN `_ar_orders`: pesanan disaring PT PESANAN. Hitung tangan: toko 18 (pindah KSC → Kanda) punya pesanan
#      KSC 250.000 (SJ 1 Okt) dan pesanan Kanda 150.000 (SJ 6 Okt). Daftar KSC = {KSC 250.000}; daftar Kanda = {Kanda
#      150.000} (dulu: KSC kosong karena toko dikelola Kanda, Kanda memuat kedua pesanan).
async def test_PLG10_U18_tanya_kn_piutang_per_pt_pesanan(db, uji):
    from services import ai_tools
    from services import analytics_engine as engine
    cus, so = await _toko_pindah(db, uji, "Delapanbelas PLG10", 250_000)
    so_k = await pesanan(db, cus, status="shipped", total=150_000, created_at="2026-10-05", items=_items(150_000),
                         **TERMIN)
    await _kirim(db, so_k, 150_000, "2026-10-06")

    async def _daftar(ent):
        sc = engine.Scope(user=uji["adm"], entity_ids=[ent], sales_only=None, line_q={}, policy={})
        return {r["number"]: r["outstanding"] for r in await ai_tools._ar_orders(sc, False, 500)
                if r["customer"] == cus["name"]}
    assert await _daftar(KSC) == {so["number"]: 250_000}
    assert await _daftar(KANDA) == {so_k["number"]: 150_000}


# I2 — denda dari layar Umur Piutang hanya untuk jadwal di PT cakupan pengguna (PT lama hanya baca, R-T10a).
async def test_PLG10_U19_denda_hanya_jadwal_pt_pengguna(klien, db, uji, monkeypatch):
    from services import penalty_service as pen
    cus, _so = await _toko_pindah(db, uji, "Sembilanbelas PLG10", 300_000)
    for ent in (KSC, KANDA):   # dokumen jadwal tiruan (bukan milik pesanan nyata)
        await db.payment_plans.insert_one({"id": _uid("pyp"), "customer_id": cus["id"], "entity_id": ent,
                                           "status": "active", "doc_type": "sales_order", "doc_id": _uid("so_tiruan")})
    dipanggil: List[str] = []

    async def _accrue(plan, today=None, actor_name=""):
        dipanggil.append(plan["entity_id"])
        return []
    monkeypatch.setattr(pen, "accrue_plan", _accrue)
    r = await klien.post(f"/api/ar/aging/{cus['id']}/accrue-penalties", headers=uji["h_adm"])   # PT aktif KSC
    assert r.status_code == 200, r.text
    assert dipanggil == [KSC], dipanggil   # dulu [KSC, KANDA]: draf denda pada jadwal PT Kanda
    dipanggil.clear()
    await pen.accrue_customer(cus["id"])   # pemanggil tanpa cakupan (perilaku lama) = semua PT
    assert sorted(dipanggil) == [KANDA, KSC]


# I3 — janji bayar / "sudah diingatkan" atas pesanan PT lama dicap PT PESANAN (antrean "Janji bayar" PT itu).
async def test_PLG10_U20_janji_bayar_di_pt_pesanan(klien, db, uji):
    from services import credit_desk_service as cds
    from services.book_date import tanggal_buku
    cus, so = await _toko_pindah(db, uji, "Duapuluh PLG10", 200_000)
    janji = {"customer_id": cus["id"], "order_id": so["id"], "note": "janji transfer", "outcome": "promised",
             "promise_date": "2099-01-15", "promise_amount": 200_000}
    r = await klien.post(f"/api/customers/{cus['id']}/followups", headers=uji["h_adm"], json=janji)
    assert (r.status_code, r.json().get("entity_id")) == (200, KSC), r.text
    fid = r.json()["id"]
    assert fid in {x["id"] for x in await cds._janji_bayar([KSC], None, tanggal_buku(), None)}
    assert fid not in {x["id"] for x in await cds._janji_bayar([KANDA], None, tanggal_buku(), None)}
    r = await klien.post(f"/api/customers/{cus['id']}/followups", headers=uji["h_adm"],
                         json={"customer_id": cus["id"], "note": "dihubungi", "outcome": "contacted"})
    assert (r.status_code, r.json().get("entity_id")) == (200, KANDA), r.text   # tanpa pesanan → PT pengelola
    r = await klien.post("/api/collection-reminders/mark", headers=uji["h_adm"],
                         json={"customer_id": cus["id"], "order_id": so["id"], "note": "diingatkan"})
    assert (r.status_code, r.json().get("entity_id")) == (200, KSC), r.text


# M3 — rincian umur piutang pengguna multi-PT: plafon & aturan denda dari PT DI DALAM cakupan. Toko 21 dikelola PT X
#      (plafon khusus 9.000.000), pesanan lama di KSC (plafon khusus 2.000.000). Cakupan [Kanda, KSC] → PT ringkasan KSC
#      (PT cakupan pertama yang punya pesanan) → plafon 2.000.000 (dulu PT X 9.000.000 bocor); cakupan [KSC, X] → X.
async def test_PLG10_U21_ringkasan_rincian_di_dalam_cakupan(db, uji):
    from pembantu import pt_uji
    from services.ar_aging_service import customer_aging_detail
    pt_x = await pt_uji("PLG10M3")
    cus = await pelanggan(db, nama="Duasatu PLG10", ent=pt_x)
    await pesanan(db, cus, ent=KSC, status="confirmed", total=100_000, created_at="2026-10-01", **TERMIN)
    for ent, plafon in ((pt_x, 9_000_000), (KSC, 2_000_000)):
        await db.customer_credit_profiles.insert_one({"customer_id": cus["id"], "entity_id": ent,
                                                      "limit_mode": "khusus", "credit_limit": plafon})
    det = await customer_aging_detail(cus["id"], entity_ids=[KANDA, KSC])
    assert (det["credit_limit"], det["penalty_policy"]["entity_id"], det["totals"]["total"]) == (2_000_000, KSC, 100_000)
    det = await customer_aging_detail(cus["id"], entity_ids=[KSC, pt_x])
    assert (det["credit_limit"], det["penalty_policy"]["entity_id"]) == (9_000_000, pt_x)
