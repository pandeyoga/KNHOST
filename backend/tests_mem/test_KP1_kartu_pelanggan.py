"""G4-A (Kartu Bagian 1, Tugas 1 + Revisi G4) — daftar kartu pelanggan berhalaman: Pesanan, Surat Jalan (muatan G1-E),
Denda, Kasus; cakupan pesanan satu aturan (R5); nominal lewat redaktor G3-C (R1–R3).

Persiapan = FIXTURE (disisipkan langsung): pelanggan, pesanan, dokumen SJ, nota denda, kasus. Peran uji lewat
`POST /api/access/roles` (Tanpa Acuan, Manajer Kosong, varian `data_scope = milik_sendiri`) = ALUR.

Hitung tangan:
  U1  Pelanggan P1: SO-a lunas+terkirim, SO-b bersisa (confirmed, belum bayar), SO-c lunas tapi `partially_shipped`,
      SO-d batal, SO-e draf, SO-f sample. Semua = a b c d e (5; sample tidak pernah). Terbuka = b c (2):
      a lunas & terkirim → selesai; d, e mati; c lunas tetapi masih ada sisa kirim.
  U2  P2: 12 pesanan → halaman 2 (10 per halaman) berisi 2, total 12. Satu pesanan 26 baris barang → 20 + `items_more` 6.
      Barang X dikirim dua SJ (40 + 60) → `shipped_qty` 100. Nilai tagihan = grand 1.000.000 + nota debit 50.000
      = 1.050.000; bayar 300.000 → sisa 750.000.
  U9  Barang Y dua baris harga 10.000 dan 12.000 → harga SJ `None` + "beberapa harga"; barang Z satu harga 5.000 → 5.000.
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
MASK = "••••"
S: dict = {}


def _id(awal: str) -> str:
    return f"{awal}_kp1_{uuid.uuid4().hex[:8]}"


async def _pelanggan(db, nama: str, *, ent: str = KSC, sales_id: str = "", team=None) -> dict:
    c = {"id": _id("cus"), "name": nama, "code": uuid.uuid4().hex[:6].upper(), "entity_id": ent, "status": "active",
         "assigned_sales_id": sales_id, "payment_profile": {}, "deposit_balance": 0.0, "credit_limit": 0.0,
         **({"sales_team": team} if team else {})}
    await db.customers.insert_one(dict(c))
    return c


async def _so(db, cus: dict, *, status="confirmed", pay="unpaid", ent=KSC, total=1_000_000.0, items=None,
              order_type="regular", sales_id="", team=None, created_by="", at=None, **lain) -> dict:
    so = {"id": _id("so"), "number": f"SO-KP1-{uuid.uuid4().hex[:6]}", "entity_id": ent, "customer_id": cus["id"],
          "customer_name": cus["name"], "status": status, "payment_status": pay, "order_type": order_type,
          "grand_total": float(total), "total_amount": float(total), "payments": [], "created_at": at or now_iso(),
          "items": items if items is not None else [{"product_id": "p_kp1", "product_name": "Kain KP1", "sku": "KP1",
                                                      "quantity": 10, "unit": "yard", "price": total / 10,
                                                      "subtotal": float(total)}],
          "sales_id": sales_id, "created_by": created_by, **({"sales_team": team} if team else {}), **lain}
    await db.sales_orders.insert_one(dict(so))
    return so


async def _sj(db, so: dict, *, no="", batch="", pid="p_kp1", nama="Kain KP1", qty=10.0, ent=None, at=None,
              status="dispatched", rolls=2) -> dict:
    d = {"id": _id("shp"), "shipment_no": no, "batch_id": batch, "order_id": so["id"], "order_number": so["number"],
         "entity_id": ent or so["entity_id"], "product_id": pid, "product_name": nama, "sku": pid.upper(),
         "qty": float(qty), "unit": "yard", "qty_rolls": rolls, "status": status, "warehouse_name": "Gudang KP1",
         "created_at": at or now_iso()}
    await db.shipments.insert_one(dict(d))
    return d


@pytest.fixture(scope="module")
async def data(db):
    if S:
        return S
    sales = await db.users.find_one({"email": "sales@kainnusantara.id"}, {"_id": 0})
    p1 = await _pelanggan(db, "Toko P1 KP1", sales_id=sales["id"])
    a = await _so(db, p1, status="shipped", pay="paid", sales_id=sales["id"])
    b = await _so(db, p1, status="confirmed", pay="unpaid", sales_id=sales["id"])
    c = await _so(db, p1, status="partially_shipped", pay="paid", sales_id=sales["id"])
    d = await _so(db, p1, status="cancelled", sales_id=sales["id"])
    e = await _so(db, p1, status="draft", sales_id=sales["id"])
    await _so(db, p1, order_type="sample", sales_id=sales["id"])
    p2 = await _pelanggan(db, "Toko P2 KP1")
    for i in range(11):
        await _so(db, p2, at=f"2026-10-{i + 1:02d}T00:00:00+00:00")
    banyak = [{"product_id": f"p{i}", "product_name": f"Barang {i}", "sku": f"B{i}", "quantity": 1, "unit": "yard",
               "price": 1000.0, "subtotal": 1000.0} for i in range(25)]
    besar = await _so(db, p2, items=[{"product_id": "pX", "product_name": "Barang X", "sku": "X", "quantity": 100,
                                      "unit": "yard", "price": 10000.0, "subtotal": 1_000_000.0}] + banyak,
                      at="2026-11-20T00:00:00+00:00",
                      extra_billing_lines=[{"gross": 50_000.0}], payments=[{"amount": 300_000.0}])
    await _sj(db, besar, no="SJ-KP1-X1", pid="pX", nama="Barang X", qty=40, at="2026-11-21T00:00:00+00:00")
    await _sj(db, besar, no="SJ-KP1-X2", pid="pX", nama="Barang X", qty=60, at="2026-11-22T00:00:00+00:00")
    # P3: dua dokumen satu nomor SJ (dua barang), harga ganda, SJ tanpa nomor, nomor sama di PT lain.
    p3 = await _pelanggan(db, "Toko P3 KP1")
    ganda = await _so(db, p3, items=[
        {"product_id": "pY", "product_name": "Barang Y", "sku": "Y", "quantity": 5, "unit": "yard", "price": 10000.0,
         "subtotal": 50000.0},
        {"product_id": "pY", "product_name": "Barang Y", "sku": "Y", "quantity": 5, "unit": "yard", "price": 12000.0,
         "subtotal": 60000.0},
        {"product_id": "pZ", "product_name": "Barang Z", "sku": "Z", "quantity": 2, "unit": "yard", "price": 5000.0,
         "subtotal": 10000.0}], total=120_000.0, at="2026-11-01T00:00:00+00:00")
    await _sj(db, ganda, no="SJ-0001", pid="pY", nama="Barang Y", qty=10, at="2026-11-02T00:00:00+00:00")
    await _sj(db, ganda, no="SJ-0001", pid="pZ", nama="Barang Z", qty=2, at="2026-11-02T00:01:00+00:00")
    await _sj(db, ganda, no="", batch="", pid="pZ", nama="Barang Z", qty=1, at="2026-11-03T00:00:00+00:00")
    lain_pt = await _so(db, p3, ent=KANDA, at="2026-11-04T00:00:00+00:00")
    await _sj(db, lain_pt, no="SJ-0001", at="2026-11-05T00:00:00+00:00")
    # Denda & kasus P1 (+ pengecoh P2).
    for st in ("issued", "adjusted", "paid", "waived", "draft"):
        await db.penalties.insert_one({"id": _id("pen"), "number": f"DN-{st}", "entity_id": KSC, "customer_id": p1["id"],
                                       "status": st, "amount": 10_000.0, "created_at": now_iso()})
    await db.penalties.insert_one({"id": _id("pen"), "number": "DN-lain", "entity_id": KSC, "customer_id": p2["id"],
                                   "status": "issued", "amount": 10_000.0, "created_at": now_iso()})
    for st in ("open", "in_progress", "resolved", "rejected"):
        await db.finance_cases.insert_one({"id": _id("fcs"), "number": f"KS-{st}", "entity_id": KSC,
                                           "customer_id": p1["id"], "status": st, "case_type": "lebih_bayar",
                                           "amount": 100_000.0, "created_at": now_iso()})
    S.update({"sales": sales, "P1": p1, "P2": p2, "P3": p3, "A": a, "B": b, "C": c, "D": d, "E": e, "BESAR": besar,
              "GANDA": ganda, "LAIN_PT": lain_pt})
    return S


async def _get(klien, h, cid, daftar, **params):
    return await klien.get(f"/api/customers/{cid}/card/{daftar}", headers=h, params=params)


# ─── Pesanan ───────────────────────────────────────────────────────────────────────────────────────────────────────

async def test_KP1_U1_semua_vs_terbuka(klien, kepala_admin, data):
    semua = (await _get(klien, kepala_admin, data["P1"]["id"], "orders")).json()
    assert semua["total"] == 5, semua
    nomor = {r["number"] for r in semua["items"]}
    assert nomor == {data[k]["number"] for k in "ABCDE"}
    buka = (await _get(klien, kepala_admin, data["P1"]["id"], "orders", state="open")).json()
    assert {r["number"] for r in buka["items"]} == {data["B"]["number"], data["C"]["number"]}, buka
    assert {r["number"]: r["is_open"] for r in semua["items"]} == {
        data["A"]["number"]: False, data["B"]["number"]: True, data["C"]["number"]: True,
        data["D"]["number"]: False, data["E"]["number"]: False}


async def test_KP1_U2_halaman_dan_barang(klien, kepala_admin, data):
    j = (await _get(klien, kepala_admin, data["P2"]["id"], "orders", page=2)).json()
    assert j["total"] == 12 and len(j["items"]) == 2 and j["page"] == 2 and j["has_more"] is False, j
    p1 = (await _get(klien, kepala_admin, data["P2"]["id"], "orders")).json()
    besar = next(r for r in p1["items"] if r["id"] == data["BESAR"]["id"])
    assert len(besar["items"]) == 20 and besar["items_more"] == 6, besar["items_more"]   # 26 baris = 20 + 6
    x = next(it for it in besar["items"] if it["product_id"] == "pX")
    assert x["shipped_qty"] == 100.0, x                                  # 40 + 60
    # 1.000.000 + nota debit 50.000 = 1.050.000; bayar 300.000 → sisa 750.000
    assert besar["grand_total"] == 1_050_000.0 and besar["paid"] == 300_000.0 and besar["outstanding"] == 750_000.0


async def test_KP1_U3_sales_hanya_miliknya(klien, db, data, akun, sesi):
    h = await sesi(data["sales"]["email"])
    sales2 = await akun("sales")
    await _so(db, data["P1"], sales_id=sales2["id"], created_by=sales2["id"])   # pesanan rekan di pelanggan P1
    j = (await _get(klien, h, data["P1"]["id"], "orders")).json()
    assert j["total"] == 5 and all(r["peran_tagih"] for r in j["items"]), j
    lain = await sesi(sales2)
    r = await _get(klien, lain, data["P1"]["id"], "orders")
    assert r.status_code == 403 and "di luar cakupan" in r.json()["detail"], r.text


async def test_KP1_U3b_penanggung_jawab_dan_co_sales(klien, db, akun, sesi):
    """PIC baru B: pesanan lama pemilik nonaktif A → terlihat (penanggung jawab); pesanan rekan aktif C → tidak;
    pesanan bersama tempat B co-sales → terlihat sebagai co-sales (M2, O1-6)."""
    a, b, c = await akun("sales"), await akun("sales"), await akun("sales")
    cus = await _pelanggan(db, "Toko Pindah KP1", sales_id=b["id"])
    lama = await _so(db, cus, sales_id=a["id"], created_by=a["id"])
    rekan = await _so(db, cus, sales_id=c["id"], created_by=c["id"])
    bersama = await _so(db, cus, sales_id=c["id"], created_by=c["id"],
                        team=[{"sales_id": c["id"], "name": c["name"], "role": "pic", "split_pct": 50.0},
                              {"sales_id": b["id"], "name": b["name"], "role": "member", "split_pct": 50.0}])
    await db.users.update_one({"id": a["id"]}, {"$set": {"status": "inactive"}})
    h = await sesi(b)
    j = (await _get(klien, h, cus["id"], "orders")).json()
    peran = {r["id"]: r["peran_tagih"] for r in j["items"]}
    assert peran == {lama["id"]: "penanggung_jawab", bersama["id"]: "co_sales"}, peran
    assert rekan["id"] not in peran
    tim = next(r for r in j["items"] if r["id"] == bersama["id"])["team"]
    assert [(m["role"], m["split_pct"]) for m in tim] == [("pic", 50.0), ("member", 50.0)]
    sj =(await _get(klien, h, cus["id"], "shipments")).json()
    assert sj["total"] == 0


async def test_KP1_U4_pt_sesi(klien, kepala_admin, sesi, data):
    j = (await _get(klien, kepala_admin, data["P3"]["id"], "orders")).json()
    assert {r["entity_id"] for r in j["items"]} == {KSC}, j
    semua = await sesi("admin@kainnusantara.id", entitas="all")
    j = (await _get(klien, semua, data["P3"]["id"], "orders")).json()
    assert {r["entity_id"] for r in j["items"]} == {KSC, KANDA}, j


# ─── Surat Jalan ───────────────────────────────────────────────────────────────────────────────────────────────────

async def test_KP1_U5_sj_per_muatan(klien, kepala_admin, data):
    j = (await _get(klien, kepala_admin, data["P3"]["id"], "shipments")).json()
    assert j["total"] == 2, j                                        # SJ-0001 (dua dokumen) + SJ tanpa nomor (PT KSC)
    sj = next(r for r in j["items"] if r["shipment_no"] == "SJ-0001")
    assert [it["product_id"] for it in sj["items"]] == ["pY", "pZ"] and len(sj["shipment_ids"]) == 2
    assert sj["seq"] == 1 and sj["stage_label"] == "Belum diangkut" and sj["qty_rolls"] == 4, sj
    tanpa = next(r for r in j["items"] if r["shipment_no"] == "")
    assert tanpa["seq"] == 2 and len(tanpa["shipment_ids"]) == 1


async def test_KP1_U9_harga_ganda_tidak_ditebak(klien, kepala_admin, data):
    j = (await _get(klien, kepala_admin, data["P3"]["id"], "shipments")).json()
    sj = next(r for r in j["items"] if r["shipment_no"] == "SJ-0001")
    y = next(it for it in sj["items"] if it["product_id"] == "pY")
    z = next(it for it in sj["items"] if it["product_id"] == "pZ")
    assert y["price"] is None and y["price_note"] == "beberapa harga", y
    assert z["price"] == 5000.0 and z["price_note"] == "", z


async def test_KP1_U10_kunci_kelompok_sj(klien, sesi, db, data):
    from services import shipment_load_service as sls
    semua = await sesi("admin@kainnusantara.id", entitas="all")
    j = (await _get(klien, semua, data["P3"]["id"], "shipments")).json()
    nomor = sorted((r["entity_id"], r["shipment_no"]) for r in j["items"])
    assert nomor == [(KANDA, "SJ-0001"), (KSC, ""), (KSC, "SJ-0001")], nomor
    for r in j["items"]:
        head = await db.shipments.find_one({"id": r["head_id"]}, {"_id": 0})
        assert r["key"] == "|".join(sls.load_key(head)), r["key"]      # kunci sama dengan cetak SJ / Rekap / manifest


async def test_KP1_U12_halaman_di_luar_jangkauan(klien, kepala_admin, data):
    j = (await _get(klien, kepala_admin, data["P2"]["id"], "orders", page=99)).json()
    assert j["items"] == [] and j["total"] == 12, j
    j = (await _get(klien, kepala_admin, data["P3"]["id"], "shipments", page=99)).json()
    assert j["items"] == [] and j["total"] == 2, j
    r = await _get(klien, kepala_admin, data["P1"]["id"], "orders", state="xyz")
    assert r.status_code == 422, r.text
    r = await _get(klien, kepala_admin, data["P1"]["id"], "xyz")
    assert r.status_code == 404, r.text


async def test_KP1_U6_jumlah_kueri_tetap(klien, db, kepala_admin):
    """Jumlah kueri `sales_orders`/`shipments` sama untuk 1 dan 40 pesanan (tanpa N+1), dan ≤ 6."""
    sedikit = await _pelanggan(db, "Toko Q1 KP1")
    banyak = await _pelanggan(db, "Toko Q40 KP1")
    o = await _so(db, sedikit)
    await _sj(db, o, no=f"SJ-Q1-{uuid.uuid4().hex[:4]}")
    for i in range(40):
        o = await _so(db, banyak, at=f"2026-09-{(i % 28) + 1:02d}T00:00:{i:02d}+00:00")
        await _sj(db, o, no=f"SJ-Q40-{i}")
    kelas = type(db.shipments)
    hitung: dict = {}
    asli = {m: getattr(kelas, m) for m in ("find", "aggregate", "count_documents", "find_one")}

    def bungkus(nama):
        fn = asli[nama]

        def _w(self, *a, **kw):
            if self.name in ("sales_orders", "shipments"):
                hitung[nama] = hitung.get(nama, 0) + 1
            return fn(self, *a, **kw)
        return _w
    try:
        for m in asli:
            setattr(kelas, m, bungkus(m))
        hasil = {}
        for cus in (sedikit, banyak):
            for daftar in ("orders", "shipments"):
                hitung.clear()
                r = await _get(klien, kepala_admin, cus["id"], daftar)
                assert r.status_code == 200, r.text
                hasil[(cus["id"], daftar)] = sum(hitung.values())
    finally:
        for m, fn in asli.items():
            setattr(kelas, m, fn)
    for daftar in ("orders", "shipments"):
        assert 0 < hasil[(sedikit["id"], daftar)] == hasil[(banyak["id"], daftar)] <= 6, hasil


# ─── Izin & nominal ────────────────────────────────────────────────────────────────────────────────────────────────

async def test_KP1_U7_izin_sj(klien, data, peran_tanpa_acuan, peran_manajer_kosong, akun, sesi):
    cid = data["P3"]["id"]
    harga = await sesi(await akun(await peran_tanpa_acuan(
        {"customer": ["view"], "order": ["view"], "nominal": ["harga_jual"]}, label="KP1 pesanan")))
    j = (await _get(klien, harga, cid, "shipments")).json()
    z = next(it for r in j["items"] for it in r["items"] if it["product_id"] == "pZ")
    assert z["price"] == 5000.0 and all(r["billed_amount"] == MASK for r in j["items"]), j
    gudang = await sesi(await akun(await peran_tanpa_acuan({"customer": ["view"], "wms": ["view"]}, label="KP1 gudang")))
    r = await _get(klien, gudang, cid, "shipments")
    assert r.status_code == 200, r.text
    assert all(it["price"] == MASK for row in r.json()["items"] for it in row["items"])
    assert all(row["billed_amount"] == MASK for row in r.json()["items"])
    assert (await _get(klien, gudang, cid, "orders")).status_code == 403
    tanpa = await sesi(await akun(await peran_tanpa_acuan({"customer": ["view"]}, label="KP1 tanpa")))
    assert (await _get(klien, tanpa, cid, "shipments")).status_code == 403
    kosong = await sesi(await akun(await peran_manajer_kosong()))
    assert (await _get(klien, kosong, cid, "shipments")).status_code == 403
    assert (await _get(klien, kosong, cid, "orders")).status_code == 403
    tagih = await sesi(await akun(await peran_tanpa_acuan(
        {"customer": ["view"], "order": ["view"], "payment_plan": ["view"], "nominal": ["harga_jual"]},
        label="KP1 tagih")))
    j = (await _get(klien, tagih, data["P2"]["id"], "shipments")).json()
    assert all(isinstance(r["billed_amount"], float) for r in j["items"]), j


async def test_KP1_U7c_data_scope_sendiri(klien, db, kepala_admin, akun, sesi, data):
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "KP1 Milik Sendiri", "base_role": "", "description": "peran uji",
        "permissions": {"customer": ["view"], "order": ["view"], "nominal": ["harga_jual"]},
        "traits": {"data_scope": "milik_sendiri"}})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    u = await akun(rid)
    cus = await _pelanggan(db, "Toko Sendiri KP1", sales_id=u["id"])
    milik = await _so(db, cus, sales_id=u["id"], created_by=u["id"])
    rekan = await akun("sales")   # pemilik aktif → penanggung jawab tagihnya rekan, bukan PIC pelanggan
    await _so(db, cus, sales_id=rekan["id"], created_by=rekan["id"])
    j = (await _get(klien, await sesi(u), cus["id"], "orders")).json()
    assert [x["id"] for x in j["items"]] == [milik["id"]], j


async def test_KP1_U8_bagian(klien, kepala_admin, data):
    j = (await klien.get(f"/api/customers/{data['P1']['id']}/360", headers=kepala_admin)).json()
    assert j["sections_allowed"][1] == "pesanan_sj", j["sections_allowed"]


async def test_KP1_U14_nominal_tersamar_kolom_tetap(klien, data, peran_tanpa_acuan, akun, sesi):
    """12-NM-07 / R1 — tanpa `nominal.harga_jual` kolom uang TETAP ada, isinya penanda; qty & status tetap terlihat."""
    h = await sesi(await akun(await peran_tanpa_acuan({"customer": ["view"], "order": ["view"]}, label="KP1 samar")))
    r = await _get(klien, h, data["P2"]["id"], "orders")
    assert r.status_code == 200 and "harga_jual" in r.headers.get("x-kn-nominal-hidden", ""), r.headers
    besar = next(x for x in r.json()["items"] if x["id"] == data["BESAR"]["id"])
    for k in ("grand_total", "paid", "outstanding"):
        assert besar[k] == MASK, (k, besar[k])
    it = besar["items"][0]
    assert it["price"] == MASK and it["subtotal"] == MASK and it["quantity"] == 100 and it["shipped_qty"] == 100.0
    assert besar["status"] == "confirmed" and besar["number"] == data["BESAR"]["number"]
    sj = (await _get(klien, h, data["P3"]["id"], "shipments")).json()
    # Harga tunggal → penanda; harga ganda tetap `None` + "beberapa harga" (tidak ada angka yang terbuka).
    assert all(it["price"] == MASK or (it["price"] is None and it["price_note"])
               for row in sj["items"] for it in row["items"]), sj
    assert any(it["price"] == MASK for row in sj["items"] for it in row["items"])
    # R8 — pencarian tidak menyaring kolom harga: "10000" bukan nomor/SKU/nama → kosong.
    assert (await _get(klien, h, data["P2"]["id"], "orders", q="10000")).json()["total"] == 0


def test_KP1_U15_jalur_terdaftar():
    from services import nominal
    assert nominal.jalur_untuk("/api/customers/c1/card/orders") == "kartu_pesanan"
    assert nominal.jalur_untuk("/api/customers/c1/card/shipments") == "kartu_pesanan"
    # Gabung G3 susulan (M36 d) × G4-A — jadwal tagihan memakai entri M36 d `piutang_pesanan` (kelompok sama:
    # harga jual × piutang; amplop disamarkan seluruh kunci akar uang). Lihat ledger: entri M36 d menang.
    assert nominal.jalur_untuk("/api/customers/c1/billing-schedule") == "piutang_pesanan"
    assert nominal.jalur_untuk("/api/customers/c1/card/penalties") == "kartu_piutang"
    assert nominal.jalur_untuk("/api/customers/c1/card/cases") == "kartu_piutang"


async def test_KP1_U16_jadwal_tagihan_satu_cakupan(klien, db, kepala_admin, akun, sesi):
    """R5 — pengguna berkakupan sendiri: jadwal tagihan = pesanan yang terlihat di kartu › Pesanan."""
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "KP1 Tagih Sendiri", "base_role": "", "description": "peran uji",
        "permissions": {"customer": ["view"], "order": ["view"], "payment_plan": ["view"], "nominal": ["harga_jual"]},
        "traits": {"data_scope": "milik_sendiri"}})
    assert r.status_code == 200, r.text
    u = await akun((r.json().get("role") or r.json())["id"])
    rekan = await akun("sales")
    cus = await _pelanggan(db, "Toko Jadwal KP1", sales_id=u["id"])
    milik = await _so(db, cus, sales_id=u["id"], created_by=u["id"], status="shipped")
    punya_rekan = await _so(db, cus, sales_id=rekan["id"], created_by=rekan["id"], status="shipped")
    from services import gl_service as gl
    for so in (milik, punya_rekan):   # FIXTURE — SJ + jurnal pengakuan (bentuk `post_shipment_revenue`)
        shp = await _sj(db, so, no=f"SJ-JD-{uuid.uuid4().hex[:4]}")
        await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": 1_000_000.0, "credit": 0.0},
                                      {"account_code": "4-1000", "debit": 0.0, "credit": 1_000_000.0}],
                               description="uji KP1 surat jalan", date=now_iso(), source_type="shipment_revenue",
                               source_id=shp["id"], entity_id=KSC, created_by="system",
                               source_label=shp["shipment_no"], ref={"order_id": so["id"], "order_number": so["number"]})
    h = await sesi(u)
    pes = (await _get(klien, h, cus["id"], "orders")).json()
    jad = (await klien.get(f"/api/customers/{cus['id']}/billing-schedule", headers=h,
                           params={"status": "all"})).json()
    assert {x["id"] for x in pes["items"]} == {milik["id"]}
    assert {x["order_id"] for x in jad["items"]} == {milik["id"]}, jad
    admin = (await klien.get(f"/api/customers/{cus['id']}/billing-schedule", headers=kepala_admin,
                             params={"status": "all"})).json()
    assert {x["order_id"] for x in admin["items"]} == {milik["id"], punya_rekan["id"]}, admin
    # Nilai tagihan SJ = baris jadwal `shipment` yang `shipment_ids`-nya memuat dokumen SJ itu: 1.000.000.
    sj = (await _get(klien, h, cus["id"], "shipments")).json()
    assert [r["billed_amount"] for r in sj["items"]] == [1_000_000.0], sj


# ─── Denda & Kasus ─────────────────────────────────────────────────────────────────────────────────────────────────

async def test_KP1_U11_denda_kasus_terbuka(klien, kepala_admin, data):
    cid = data["P1"]["id"]
    d_semua = (await _get(klien, kepala_admin, cid, "penalties")).json()
    d_buka = (await _get(klien, kepala_admin, cid, "penalties", state="open")).json()
    assert d_semua["total"] == 5 and {r["status"] for r in d_buka["items"]} == {"issued", "adjusted"}, d_buka
    k_semua = (await _get(klien, kepala_admin, cid, "cases")).json()
    k_buka = (await _get(klien, kepala_admin, cid, "cases", state="open")).json()
    assert k_semua["total"] == 4 and {r["status"] for r in k_buka["items"]} == {"open", "in_progress"}, k_buka
    assert all(r.get("case_type_label") for r in k_semua["items"])


async def test_KP1_U13_indeks_shipments_order_id():
    from indexes import INDEX_SPECS
    assert any([f for f, _ in spec] == ["order_id", "created_at"] for spec in INDEX_SPECS["shipments"])
