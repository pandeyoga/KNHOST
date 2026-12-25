"""G2-D putaran 3 — pintu tulis-balik yang sama untuk semua cara menyimpan (`services/isian_tersembunyi.py`), dan penjaga
yang memeriksa hasil tulisannya (`penjaga_isian.py`).

Baris bernama sama, permintaan berkepala lain, pemeriksaan izin di dalam rute, dan penulis di luar daftar."""
import copy
import json
import re
from pathlib import Path

import pytest
from pydantic import BaseModel

import nominal_registry as reg
import penjaga_isian
from core_utils import now_iso
from services import isian_tersembunyi as it

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
MASK = reg.MASK
AKAR = Path(__file__).resolve().parents[1]
AUX = [{"code": "obat", "label": "Obat", "basis": "lumpsum", "amount": 150_000.0}, {"code": "obat", "label": "Obat", "basis": "lumpsum", "amount": 90_000.0},
       {"code": "screen", "label": "Screen", "basis": "per_color", "amount": 40_000.0}]


@pytest.fixture(scope="module")
async def u(db, akun, sesi, peran_tanpa_acuan):
    from services import config_resolver
    await config_resolver.set_value("inventory.mode_adaptasi", True, scope_type="entity", scope_id=KSC, reason="uji draf barang masuk", actor="uji")
    orang = {r: await akun(r) for r in ("warehouse", "warehouse_admin", "manager", "md", "sales")}
    out = {r: await sesi(o) for r, o in orang.items()}
    out["admin"] = await sesi("admin@kainnusantara.id")
    t = {"created_at": now_iso(), "updated_at": now_iso()}
    satu = {"entity_id": KSC, "status": "active", **t}
    await db.suppliers.insert_one({"id": "sup_p", "code": "SUP-90021", "name": "PT Tenun Pintu", "payment_term_code": "NET30", **satu})
    await db.products.insert_one({"id": "prod_p", "sku": "PTU-1", "name": "Kain Pintu", "stage": "finished", "fabric_type": "woven", "gramasi": 120.0, "lebar": 1.5,
                                  "base_unit": "meter", "grade": "A", "lifecycle": "produksi", "harga_pokok": 13_680.0, "price": 60_000.0, **satu})
    await db.warehouses.insert_one({"id": "wh_p", "code": "PTU", "name": "Gudang Pintu", "roles": ["storage"], "sharing_mode": "shared", "entity_ids": [],
                                    "active": True, "is_active": True, "zones": [{"id": "z_p", "name": "Z", "code": "Z", "racks": [
                                        {"id": "r_p", "name": "R", "code": "R", "bins": [{"id": "bin_p", "code": "A", "name": "A"}]}]}]})
    await db.supplier_contracts.insert_one({
        "id": "ctr_p", "contract_number": "KTR-P", "partner_kind": "makloon", "partner_id": "mk_p", "partner_name": "Celup Pintu", "contract_type": "makloon",
        "process_type": "celup", "tariff_basis": "meter", "tariff_rate": 2_750.0, "min_charge": 500_000.0, "tariff_qty_source": "output",
        "aux_fees": copy.deepcopy(AUX), "title": "Kontrak Pintu", "refs": [], **satu})
    await db.manual_receipts.insert_one({
        "id": "bmm_p", "number": "BMM-P", "entity_id": KSC, "warehouse_id": "wh_p", "supplier_name": "PT Tenun Pintu", "supplier_dn_number": "SJ-1", "date": "2026-12-01",
        "status": "draft", "adaptasi": True, "roll_ids": [], "error": None, "note": "",
        "lines": [{"line_id": "ln_1", "product_id": "prod_p", "lot": "LOT 7", "grade": "A", "unit": "yard", "unit_cost": 21_000.0, "bin_id": None, "lengths": [10.0]},
                  {"line_id": "ln_2", "product_id": "prod_p", "lot": "LOT 8", "grade": "A", "unit": "yard", "unit_cost": 22_000.0, "bin_id": None, "lengths": [12.0]}], **t})
    await db.repair_orders.insert_one({
        "id": "ro_p", "number": "PRB-P", "partner_id": "mk_p", "partner_name": "Celup Pintu", "kind": "celup_ulang", "cost": {"basis": "per_roll", "rate": 75_000.0},
        "lines": [{"roll_id": "roll_p", "roll_no": "R-1", "grade_before": "B", "lot_before": "L1", "qty_sent": 50.0, "unit": "meter"}], **{**satu, "status": "sent"}})
    await db.purchase_orders.insert_one({
        "id": "po_b", "po_number": "KSC/PO-B", "po_type": "blanket", "supplier_id": "sup_p", "supplier_name": "PT Tenun Pintu", "warehouse_id": "wh_p", "refs": [],
        "contract_items": [{"product_id": "prod_p", "sku": "PTU-1", "product_name": "Kain Pintu", "unit": "meter", "contract_qty": 1_000.0, "contract_price": 31_000.0}],
        "contract_status": "active", "items": [], "valid_until": "2099-12-31", **{**satu, "status": "approved"}})
    await db.rfqs.insert_one({
        "id": "rfq_p", "rfq_number": "RFQ-P", "timeline": [], "warehouse_id": "wh_p", "items": [
            {"line_id": "L1", "product_id": "prod_p", "sku": "PTU-1", "product_name": "Kain Pintu", "quantity": 100, "unit": "meter"}],
        "suppliers": [{"supplier_id": "sup_p", "supplier_name": "PT Tenun Pintu", "quote_status": "quoted", "quoted_by_id": "usr_lain", "total": 3_050_000.0,
                       "lines": [{"line_id": "L1", "price": 30_500.0, "available": True}]}], **{**satu, "status": "open"}})
    await db.customers.insert_one({"id": "cust_p", "name": "Toko Pintu", "entity_id": KSC, "status": "active", **t})
    await db.customer_grade_rules.insert_one({"id": "cgr_p", "customer_id": "cust_p", "customer_name": "Toko Pintu", "min_grade": "B", "preferred_grades": ["A", "B"],
                                              "accept_bs": False, "note": "lama", **t})
    from dependencies import permission_matrix
    izin = dict((await permission_matrix())["warehouse"])
    for modul, aksi in (("supplier_contract", ["view", "update"]), ("rfq", ["view", "update", "create", "approve", "award"]),
                        ("purchase_order", ["view", "create", "update"]), ("repair_order", ["view", "receive"])):
        izin[modul] = sorted({*izin.get(modul, []), *aksi})
    out["_izin_gudang"] = izin
    return out


@pytest.fixture
async def gudang_plus(u, monkeypatch):
    """Peran gudang dengan izin kontrak, RFQ, dan PO: harganya tetap tertutup karena sifat perannya."""
    import dependencies
    from services import field_visibility as fv
    asli = dependencies.permission_matrix

    async def matriks():
        return {**await asli(), "warehouse": u["_izin_gudang"]}
    monkeypatch.setattr(dependencies, "permission_matrix", matriks)
    fv.invalidate()
    yield u["warehouse"]
    fv.invalidate()


def _tutup(monkeypatch, *atribut):
    from services import field_visibility as fv

    async def tertutup(_token):
        return set(atribut)
    monkeypatch.setattr(fv, "hidden_for_token", tertutup)


# ─── Pemeriksaan izin di dalam rute menilai ketikan orangnya ──────────────────────────────────────────────────────────
def _isi_bmm(d, **ubah):
    return {"warehouse_id": d["warehouse_id"], "supplier_name": d["supplier_name"], "supplier_dn_number": d["supplier_dn_number"], "date": d["date"], "note": "disimpan lagi",
            "lines": [{"line_id": b["line_id"], "product_id": b["product_id"], "lot": b["lot"], "grade": b["grade"], "unit": b["unit"], "unit_cost": None, "bin_id": None,
                       "lengths": b["lengths"], **ubah} for b in d["lines"]]}


@pytest.mark.parametrize("peran", ["warehouse", "warehouse_admin"])
async def test_draf_barang_masuk_berhpp_tetap_bisa_disimpan_gudang(klien, db, u, peran):
    alamat = "/api/inventory/manual-receipts/bmm_p"
    r = await klien.get(alamat, headers=u[peran])
    assert r.status_code == 200 and "21000" not in r.text, r.text[:300]
    r = await klien.put(alamat, headers=u[peran], json=_isi_bmm(r.json()))
    assert r.status_code == 200, r.text[:300]
    d = await db.manual_receipts.find_one({"id": "bmm_p"})
    assert [b["unit_cost"] for b in d["lines"]] == [21_000.0, 22_000.0] and d["note"] == "disimpan lagi"
    r = await klien.put(alamat, headers=u[peran], json=_isi_bmm(d, unit_cost=5))
    assert r.status_code == 403 and "HPP_TANPA_IZIN" in r.text, r.text[:300]
    assert [b["unit_cost"] for b in (await db.manual_receipts.find_one({"id": "bmm_p"}))["lines"]] == [21_000.0, 22_000.0]


# ─── Badan permintaan dinilai sama dengan yang mengurainya ────────────────────────────────────────────────────────────
KEPALA = [None, "", "application/json", "application/JSON", "Application/Json; charset=utf-8", "application/merge-patch+json", "application/x.y+JSON", "text/plain",
          "text/json", "application/octet-stream", "json", "application/jsonx", ";", "application/json, text/plain", " application/json", "multipart/form-data; boundary=x"]


class _Badan(BaseModel):
    a: int


async def _terima(m: _Badan):
    return m


@pytest.mark.parametrize("kepala", KEPALA)
async def test_keputusan_json_sama_dengan_kerangkanya(kepala):
    import httpx
    from fastapi import FastAPI
    from services.badan_permintaan import berisi_json
    app = FastAPI()
    app.add_api_route("/x", _terima, methods=["POST"])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://uji") as c:
        r = await c.post("/x", content=b'{"a": 1}', headers={} if kepala is None else {"content-type": kepala})
    assert (r.status_code == 200) == berisi_json(kepala), (kepala, r.status_code)


@pytest.mark.parametrize("sandi_teks", ["utf-8", "utf-16"])
@pytest.mark.parametrize("kepala", ["application/JSON", None, "application/merge-patch+json"])
async def test_kepala_lain_tidak_melewati_pintu(klien, db, u, gudang_plus, kepala, sandi_teks):
    k = {**gudang_plus, **({"content-type": kepala} if kepala else {})}
    asli = await db.supplier_contracts.find_one({"id": "ctr_p"})
    r = await klien.request("PATCH", "/api/supplier-contracts/ctr_p", headers=k, content=json.dumps({"tariff_rate": 1}).encode(sandi_teks))
    assert r.status_code == 403, (r.status_code, r.text[:200])
    r = await klien.request("PATCH", "/api/supplier-contracts/ctr_p", headers=k, content=json.dumps({"title": MASK}).encode(sandi_teks))
    assert r.status_code == 400 and "disamarkan" in r.text.lower() or "••••" in r.text, r.text[:200]
    r = await klien.request("POST", "/api/repair-orders/ro_p/receive", headers=k, content=json.dumps(
        {"lines": [{"roll_id": "roll_p", "qty_out": 40}], "cost": {"basis": "per_roll", "rate": 1}}).encode(sandi_teks))
    assert r.status_code == 403, (r.status_code, r.text[:200])
    assert await db.supplier_contracts.find_one({"id": "ctr_p"}) == asli


async def test_pt_di_dalam_isian_dinilai_walau_kepalanya_lain(klien, u):
    for kepala in ("application/JSON", None):
        k = {**u["manager"], **({"content-type": kepala} if kepala else {})}
        r = await klien.request("POST", "/api/customers", headers=k, content=json.dumps(
            {"name": "Toko Lain", "pic_name": "A", "phone": "081511000099", "city": "Bandung", "entity_id": "ent_tidak_ada"}).encode())
        assert r.status_code == 403 and "ent_tidak_ada" in r.text, (kepala, r.status_code, r.text[:200])


async def test_bungkus_data_diperiksa_dalam_dan_luarnya(db, u):
    sandi = u["warehouse"]["Authorization"].split()[1]

    async def lewat(isi):
        return json.loads(await it.jaga("PATCH", "/api/supplier-contracts/ctr_p", json.dumps(isi).encode(), sandi))
    assert await lewat({"data": {"tariff_rate": 0}, "note": "x"}) == {"data": {"tariff_rate": 2_750.0}, "note": "x"}
    for isi in ({"data": {}, "tariff_rate": 1}, {"data": {"tariff_rate": 1}, "note": "x"}):
        with pytest.raises(it.IsianTertutup):
            await lewat(isi)


def test_tidak_ada_rute_yang_mengurai_badannya_dengan_cara_lain():
    salah = [f"{f.relative_to(AKAR)}:{n}" for d in ("routers", "services") for f in sorted((AKAR / d).rglob("*.py"))
             for n, b in enumerate(f.read_text(encoding="utf-8").splitlines(), 1) if re.search(r"\brequest\.json\(", b) and not b.lstrip().startswith(("#", '"', "`"))
             and f.name != "badan_permintaan.py"]
    assert not salah, "pakai services.badan_permintaan.baca_json: " + ", ".join(salah)
    salah = [f"{f.name}:{n}" for f in [*sorted((AKAR / "services").glob("*.py")), *sorted(AKAR.glob("*.py"))] if not f.name.startswith(("backend_test", "test_", "_", "idempotency"))
             for n, b in enumerate(f.read_text(encoding="utf-8").splitlines(), 1) if re.search(r"request\.headers.*content-type", b, re.I) and "berisi_json" not in b]
    # `idempotency.py` hanya mencari batas multipart untuk sidik isi, bukan memutuskan JSON atau bukan
    assert not salah, "keputusan JSON lewat berisi_json: " + ", ".join(salah)


# ─── Baris tanpa pengenal unik ────────────────────────────────────────────────────────────────────────────────────────
async def test_biaya_tambahan_bernama_sama_tidak_tertukar(klien, db, u, gudang_plus):
    alamat = "/api/supplier-contracts/ctr_p"
    asli = await db.supplier_contracts.find_one({"id": "ctr_p"})
    a, b, c = (await klien.get(alamat, headers=gudang_plus)).json()["aux_fees"]
    assert len({x["line_id"] for x in (a, b, c)}) == 3 and a["amount"] == MASK
    assert (await klien.get(alamat, headers=gudang_plus)).json()["aux_fees"][1]["line_id"] == b["line_id"], "pengenalnya tetap dari baca ke baca"

    async def simpan(baris):   # P1-C — layar mengirim biaya yang dilihatnya; nominal yang tidak tampil disebut begitu
        lihat = [{**x, "amount": "(tidak tampil)"} for x in (a, b, c)]
        r = await klien.patch(alamat, headers=gudang_plus, json={"aux_fees": [{k: v for k, v in x.items() if k != "amount"} for x in baris], "dilihat": {"aux_fees": lihat}})
        d = await db.supplier_contracts.find_one({"id": "ctr_p"})
        await db.supplier_contracts.replace_one({"_id": asli["_id"]}, asli)
        return r, [x["amount"] for x in d["aux_fees"]]
    for baris, harap in (([b, a, c], [90_000.0, 150_000.0, 40_000.0]), ([b], [90_000.0]), ([a, {**b, "code": "lain", "label": "Lain"}, c], [150_000.0, 90_000.0, 40_000.0]),
                         ([a, b, c, {"code": "baru", "label": "Baru", "basis": "lumpsum"}], [150_000.0, 90_000.0, 40_000.0, 0.0])):
        r, hasil = await simpan(baris)
        assert r.status_code == 200 and hasil == harap, (r.status_code, r.text[:200], hasil)
    # tanpa pengenal (layar lama): yang pasti tetap jalan, yang tidak pasti ditolak dengan kalimat, tidak pernah dikosongkan
    polos = [{k: v for k, v in x.items() if k != "line_id"} for x in (a, b, c)]
    r, hasil = await simpan(polos)
    assert r.status_code == 200 and hasil == [150_000.0, 90_000.0, 40_000.0]
    r, hasil = await simpan([polos[0], {**polos[1], "code": "lain", "label": "Lain"}, polos[2]])
    assert r.status_code == 403 and "tidak bisa dipasangkan" in r.json()["detail"] and hasil == [x["amount"] for x in AUX], r.text[:300]
    r, hasil = await simpan([{**x, "line_id": ""} for x in polos])   # pengenalnya dikirim kosong
    assert r.status_code == 200 and hasil == [150_000.0, 90_000.0, 40_000.0]
    r, hasil = await simpan([polos[1], polos[2]])   # satu dari dua baris yang tampak sama dihapus: yang mana?
    assert r.status_code == 403 and "tidak bisa dipasangkan" in r.json()["detail"] and hasil == [x["amount"] for x in AUX], r.text[:300]
    # daftar berhalaman (yang dibuka layarnya) memberi pengenal yang sama dengan rinciannya
    hal = (await klien.get("/api/supplier-contracts?page=1&page_size=50", headers=gudang_plus)).json()["items"]
    assert [x["line_id"] for k in hal if k["id"] == "ctr_p" for x in k["aux_fees"]] == [a["line_id"], b["line_id"], c["line_id"]]
    # sekali disimpan yang melihat harganya, pengenalnya tetap milik barisnya
    r = await klien.patch(alamat, headers=u["admin"], json={"aux_fees": [{**x, "amount": n["amount"]} for x, n in zip((a, b, c), AUX)], "dilihat": {"aux_fees": AUX}})
    assert r.status_code == 200 and [x["line_id"] for x in (await db.supplier_contracts.find_one({"id": "ctr_p"}))["aux_fees"]] == [a["line_id"], b["line_id"], c["line_id"]]
    await db.supplier_contracts.replace_one({"_id": asli["_id"]}, asli)


def test_pasangan_baris():
    asli = [{"product_id": "p", "price": 5.0, "quantity": 10}, {"product_id": "p", "price": 7.0, "quantity": 20}]
    tampak = [{**x, "price": MASK} for x in asli]
    assert it.pulihkan([{"product_id": "p", "quantity": 20}, {"product_id": "p", "quantity": 10}], asli, tampak) == [
        {"product_id": "p", "quantity": 20, "price": 7.0}, {"product_id": "p", "quantity": 10, "price": 5.0}]
    with pytest.raises(it.BarisTakDikenal):   # dua baris barang yang sama, satu jumlahnya diganti dua-duanya
        it.pulihkan([{"product_id": "p", "quantity": 11}, {"product_id": "p", "quantity": 21}], asli, tampak)
    assert it.pulihkan([{"product_id": "p", "quantity": 30, "price": 9.0}, {"product_id": "p", "quantity": 10}], asli, tampak)[0]["price"] == 9.0, "baris baru berharga"
    nomor = [{"seq": 1, "length": 50, "lot": "L1"}, {"seq": 2, "length": 50, "lot": "L2"}]
    lihat = [{k: v for k, v in x.items() if k != "lot"} for x in nomor]
    assert it.pulihkan([{"seq": 2, "length": 51, "lot": ""}], nomor, lihat) == [{"seq": 2, "length": 51, "lot": "L2"}]
    with pytest.raises(it.BarisTakDikenal):
        it.pulihkan([{"seq": 9, "length": 51, "lot": ""}], nomor, lihat)
    # pengenal dikirim kosong = baris tanpa pengenal, bukan baris baru yang boleh kosong
    assert it.pulihkan([{"seq": None, "length": 50}, {"seq": "", "length": 50}], nomor, lihat) == [
        {"seq": None, "length": 50, "lot": "L1"}, {"seq": "", "length": 50, "lot": "L2"}]
    with pytest.raises(it.BarisTakDikenal):
        it.pulihkan([{"seq": "", "length": 50}], nomor, lihat)
    # barang yang barisnya pasti lebih dulu, sisanya tinggal satu pilihan
    assert [b["price"] for b in it.pulihkan([{"product_id": "p"}, {"product_id": "p", "quantity": 10}], asli, tampak)] == [7.0, 5.0]


# ─── Penulis di luar daftar ───────────────────────────────────────────────────────────────────────────────────────────
async def test_aturan_grade_pelanggan_tidak_terhapus(klien, db, u, monkeypatch):
    _tutup(monkeypatch, "grade")
    alamat = "/api/customers/cust_p/grade-rules"
    isi = {"min_grade": "", "preferred_grades": [], "accept_bs": False, "note": "baru"}
    r = await klien.put(alamat, headers=u["admin"], json=isi)
    d = await db.customer_grade_rules.find_one({"customer_id": "cust_p"})
    assert r.status_code == 200 and (d["min_grade"], d["preferred_grades"], d["note"]) == ("B", ["A", "B"], "baru"), r.text[:300]
    for ketik in ({"min_grade": "A1"}, {"preferred_grades": ["A"]}):
        r = await klien.put(alamat, headers=u["admin"], json={**isi, **ketik})
        assert r.status_code == 403 and "Grade sudah terisi" in r.json()["detail"], r.text[:300]
    await db.customer_grade_rules.update_one({"customer_id": "cust_p"}, {"$unset": {"min_grade": ""}, "$set": {"allowed_grades": ["A", "A1"], "preferred_grades": ["A"]}})
    r = await klien.put(alamat, headers=u["admin"], json={**isi, "note": "aturan lama"})
    assert r.status_code == 200 and (await db.customer_grade_rules.find_one({"customer_id": "cust_p"}))["min_grade"] == "A1", "aturan bentuk lama juga"


async def test_pemenang_rfq_dan_tarikan_kontrak_memakai_harga_tersimpan(klien, db, u, gudang_plus):
    n = await db.purchase_orders.count_documents({})
    r = await klien.post("/api/rfqs/rfq_p/award", headers=gudang_plus, json={"mode": "line", "line_awards": [{"line_id": "L1", "supplier_id": "sup_p", "price": 1}]})
    assert r.status_code == 403 and "Harga sudah terisi" in r.json()["detail"], r.text[:300]
    tarik = {"items": [{"product_id": "prod_p", "quantity": 10, "unit": "meter", "price": 5}], "price_override_reason": "nego ulang"}
    for isi in (tarik, {"items": [{"product_id": "prod_p", "quantity": 10, "discount_percent": 50}]}, {"items": [{"product_id": "prod_p", "quantity": 10}], "order_discount_percent": 50}):
        r = await klien.post("/api/purchase-orders/po_b/call-off", headers=gudang_plus, json=isi)
        assert r.status_code == 403 and "Harga sudah terisi" in r.json()["detail"], r.text[:300]
    assert await db.purchase_orders.count_documents({}) == n and (await db.rfqs.find_one({"id": "rfq_p"}))["status"] == "open"
    r = await klien.post("/api/purchase-orders/po_b/call-off", headers=gudang_plus, json={"items": [{"product_id": "prod_p", "quantity": 10}]})
    assert r.status_code == 200, r.text[:300]
    assert (await db.purchase_orders.find_one({"id": r.json()["id"]}))["items"][0]["price"] == 31_000.0
    r = await klien.post("/api/purchase-orders/po_b/call-off", headers=u["admin"], json=tarik)
    assert r.status_code == 200, "yang melihat harganya tetap boleh berbeda dengan alasan: " + r.text[:200]
    r = await klien.post("/api/rfqs/rfq_p/award", headers=gudang_plus, json={"mode": "line", "line_awards": [{"line_id": "L1", "supplier_id": "sup_p"}]})
    assert r.status_code == 200, r.text[:300]
    po = await db.purchase_orders.find_one({"id": {"$nin": ["po_b"]}, "rfq_id": "rfq_p"}) or await db.purchase_orders.find_one({"source_rfq_id": "rfq_p"})
    assert po is None or po["items"][0]["price"] == 30_500.0


# ─── SPK inspeksi retur: satu aturan untuk saran, riwayat, dan kirim ──────────────────────────────────────────────────
async def test_inspeksi_retur_satu_aturan(klien, db, u, akun, sesi, peran_tanpa_acuan):
    await db.inspections.insert_many([{"id": f"ins_p_{j}", "number": f"INS-{j}", "entity_id": KSC, "kind": j, "ref_doc_type": j, "ref_doc_id": "rj_p", "created_at": now_iso()}
                                      for j in ("sales_return", "purchase_order")])
    await db.sales_returns.insert_one({"id": "rj_p", "number": "KSC/RET-P", "entity_id": KSC, "order_id": "so_x", "created_by_id": "usr_x", "created_at": now_iso()})
    kirim = {"document_delivery": ["view", "send"]}
    orang = {"retur": {"sales_return": ["view"]}, "inspeksi": {"inspection": ["view"]}, "tanpa": {}}
    for nama, izin in orang.items():
        k = await sesi(await akun(await peran_tanpa_acuan({**kirim, **izin})))
        for jenis, boleh in (("sales_return", nama != "tanpa"), ("purchase_order", nama == "inspeksi")):
            kode = [(await klien.get(f"/api/deliveries/whatsapp/recipient/inspection_spk/ins_p_{jenis}", headers=k)).status_code,
                    (await klien.get(f"/api/deliveries/inspection_spk/ins_p_{jenis}", headers=k)).status_code,
                    (await klien.post("/api/deliveries/whatsapp/send", headers=k, json={"doc_type": "inspection_spk", "source_id": f"ins_p_{jenis}", "to": ""})).status_code]
            assert [x == 403 for x in kode] == [not boleh] * 3, (nama, jenis, kode)


# ─── Penjaga saat berjalan ────────────────────────────────────────────────────────────────────────────────────────────
async def _sebagai(db, sandi, isi, koleksi, saring, ubah, path="/api/rute-baru/x", metode="POST"):
    tanda = it.PENULIS.set(it.Penulis(metode, path, sandi, isi))
    try:
        await db[koleksi].update_one(saring, ubah)
    finally:
        it.PENULIS.reset(tanda)
    out = list(penjaga_isian.CATATAN)
    penjaga_isian.CATATAN.clear()
    return out


async def test_penjaga_menangkap_isian_yang_rusak(db, u):
    """Uji diri: tulisan buruk dari rute yang tidak terdaftar tercatat; tulisan yang benar tidak."""
    gudang, admin = (u[k]["Authorization"].split()[1] for k in ("warehouse", "admin"))
    asli = await db.supplier_contracts.find_one({"id": "ctr_p"})
    baris = it.beri_pengenal(asli["aux_fees"])
    await db.supplier_contracts.update_one({"id": "ctr_p"}, {"$set": {"aux_fees": baris}})
    s = {"id": "ctr_p"}
    tukar = [{**baris[0], "amount": 90_000.0}, {**baris[1], "amount": 150_000.0}, baris[2]]
    merah = [({}, {"$set": {"tariff_rate": 0}}, "tariff_rate (hilang)"), ({}, {"$unset": {"tariff_rate": ""}}, "tariff_rate (hilang)"),
             ({"tariff_rate": 5}, {"$set": {"tariff_rate": 5.0}}, "tariff_rate (diketik)"), ({}, {"$set": {"aux_fees.1.amount": 0}}, "aux_fees.amount (hilang)"),
             ({}, {"$set": {"aux_fees": tukar}}, "aux_fees.amount (tertukar)")]
    for isi, ubah, kata in merah:
        penuh = await db.supplier_contracts.find_one(s)
        hasil = await _sebagai(db, gudang, isi, "supplier_contracts", s, ubah)
        assert any(kata in x for x in hasil), (ubah, hasil)
        assert not any(str(n) in x for x in hasil for n in ("2750", "150000", "90000")), "nilainya tidak ikut tercatat"
        await db.supplier_contracts.replace_one(s, penuh)
        assert await _sebagai(db, admin, isi, "supplier_contracts", s, ubah) == [], "yang melihat harganya boleh menggantinya"
        await db.supplier_contracts.replace_one(s, penuh)
    hijau = [({"title": "B"}, {"$set": {"title": "B", "updated_at": now_iso()}}), ({}, {"$set": {"aux_fees": [baris[1], baris[0], baris[2]]}}),
             ({}, {"$set": {"aux_fees": baris[:1]}}), ({}, {"$set": {"status": "expired"}}), ({"qty": 3}, {"$set": {"tariff_rate": 2_800.0}})]
    for isi, ubah in hijau:
        assert await _sebagai(db, gudang, isi, "supplier_contracts", s, ubah) == [], ubah
        await db.supplier_contracts.replace_one(s, {**asli, "aux_fees": baris})
    with penjaga_isian.boleh("uji: dilepas dengan sengaja"):
        assert await _sebagai(db, gudang, {}, "supplier_contracts", s, {"$set": {"tariff_rate": 0}}) == []
    await db.supplier_contracts.replace_one(s, {**asli, "aux_fees": baris})
    assert await _sebagai(db, gudang, None, "supplier_contracts", s, {"$set": {"tariff_rate": 3_000.0}}, "/api/x/import"), "impor berkas: berubah apa pun"
    await db.supplier_contracts.replace_one(s, asli)


async def test_penjaga_menemukan_rute_yang_lupa_didaftarkan(klien, db, u, gudang_plus, monkeypatch):
    """Rute yang sama tanpa pintunya: dokumennya rusak, dan penjaganya melihat."""
    asli = await db.supplier_contracts.find_one({"id": "ctr_p"})

    async def lewati(_me, _pa, mentah, _to):
        return mentah
    monkeypatch.setattr(it, "jaga", lewati)
    r = await klien.patch("/api/supplier-contracts/ctr_p", headers=gudang_plus, json={"tariff_rate": 0, "title": "X", "dilihat": {"tariff_rate": 2_750, "title": asli.get("title")}})
    assert r.status_code == 200, r.text[:200]
    hasil = list(penjaga_isian.CATATAN)
    penjaga_isian.CATATAN.clear()
    await db.supplier_contracts.replace_one({"_id": asli["_id"]}, asli)
    assert [x for x in hasil if "tariff_rate (hilang)" in x], hasil


async def test_penjaga_menutup_koleksi_yang_isiannya_bisa_tersembunyi(db):
    alamat = penjaga_isian.alamat_baca()
    assert {r.koleksi for r in it.DAFTAR} <= set(alamat) and "x/x" not in " ".join(alamat.values())
    assert getattr(type(db["apa_saja"]), "_penjaga_isian", False), "terpasang di kelas koleksinya, bukan di satu koleksi"
    with pytest.raises(ValueError):
        with penjaga_isian.boleh(" "):
            pass
