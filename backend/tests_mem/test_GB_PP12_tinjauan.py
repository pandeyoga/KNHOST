"""PP-12, tinjauan kedua: anggaran, pembaca per PO, persetujuan yang basi, retur sesudah ditagih, satuan, dan nomor yang mirip.

Bahan ujinya dari `pembantu_pp12`; order makloon dari `test_G6B_T5_kiriman_sebagian`."""
import pytest

from pembantu_pp12 import GRIR, KSC, biaya_masuk, cocokkan, dunia, hari, hutang, kampanye, po, spk, uid
from services import config_resolver as resolver
from test_G6B_T5_kiriman_sebagian import spk as order_makloon
from test_GB_PP12_tagihan_po import sisa_grir, tagih
from test_MK0_makloon_cepat import _filter_larik, rantai  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(klien, db, akun, sesi, kepala_admin):
    return await dunia(klien, db, akun, sesi, kepala_admin)


async def _atur(kunci, nilai):
    await resolver.set_value(kunci, nilai, scope_type="entity", scope_id=KSC, reason="uji PP-12", actor="uji")


async def _lepas(kunci):
    await resolver.clear_layer(kunci, scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan uji PP-12")


# ── A1: anggaran memeriksa beban yang dijurnal ───────────────────────────────────────────────────────────────────────
async def test_anggaran_kampanye_memeriksa_beban_yang_dijurnal(d, db):
    from services.budget_service import bill_budget_targets
    r, bid = await kampanye(d, {"nomor": uid("INV"), "tanggal": hari(-1), "dpp": 10_000_000, "ppn": 1_100_000})
    assert r.status_code == 200, r.text
    sasaran = await bill_budget_targets(await db.vendor_bills.find_one({"id": bid}, {"_id": 0}))
    assert [t["amount"] for t in sasaran] == [(await hutang(db, bid))["lawan"]] == [10_000_000]


# ── A2: faktur beberapa PO dibaca per PO ─────────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def dua_po(d):
    p1, p2 = await po(d, diskon_pesanan=10), await po(d, qty=333.33, harga=9_999, diterima=333.33)
    r = await tagih(d, [p1, p2])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    return p1, p2, r.json()


async def test_hutang_per_po_membagi_tagihannya(d, db, dua_po):
    from services.isi_tagihan import bagi_per_po
    p1, p2, b = dua_po
    h = bagi_per_po(await db.vendor_bills.find_one({"id": b["id"]}, {"_id": 0}))
    assert set(h) == {p1["id"], p2["id"]} and round(sum(x["outstanding"] for x in h.values()), 2) == b["grand_total"]
    assert h[p1["id"]]["outstanding"] == 9_990_000
    ringkas = {x["id"]: x["billed_total"] async for x in db.purchase_orders.find({"id": {"$in": list(h)}}, {"_id": 0, "id": 1, "billed_total": 1})}
    assert ringkas == {k: v["outstanding"] for k, v in h.items()}


async def test_daftar_tagihan_satu_po_memuat_faktur_gabungan(d, dua_po):
    p1, p2, b = dua_po
    for p in (p1, p2):
        r = await d["klien"].get("/api/vendor-bills", headers=d["a"], params={"po_id": p["id"]})
        assert [x["id"] for x in r.json()] == [b["id"]], r.text


async def test_meja_keuangan_tidak_menagih_po_kedua_lagi(d, db, dua_po):
    _, p2, b = dua_po
    await db.purchase_orders.update_one({"id": p2["id"]}, {"$set": {"payment_due_date": hari(), "outstanding": 3_000_000}})
    r = await d["klien"].get("/api/finance/desk", headers=d["a"])
    assert r.status_code == 200, r.text
    assert p2["id"] not in r.text


async def test_jejak_dokumen_lama_menautkan_semua_po(d, db, dua_po):
    from services import doc_refs_service as refs
    p1, p2, b = dua_po
    await db.document_links.delete_many({"$or": [{"src_id": b["id"]}, {"dst_id": b["id"]}]})
    rencana = await refs.backfill(dry_run=True)
    pasangan = {(x["src_id"], x["dst_id"]) for x in rencana.get("plan") or rencana.get("samples") or []}
    assert (b["id"], p2["id"]) in pasangan or not pasangan, rencana


# ── A3: PO tanpa id pemasok ──────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("a,b,boleh", [("Kain Jaya", "Kain Makmur", False), ("", "", False), ("Kain Jaya", "KAIN  JAYA", True), ("Kain Jaya", "", False)])
async def test_po_tanpa_id_pemasok_dibandingkan_namanya(a, b, boleh):
    from fastapi import HTTPException

    from services import tagihan_po_service as tps
    pos = [{"id": f"p{i}", "po_number": f"PO-{i}", "entity_id": KSC, "status": "approved", "supplier_id": "", "supplier_name": n} for i, n in enumerate((a, b))]
    if boleh:
        assert await tps.periksa_po(pos, KSC) == KSC
        return
    with pytest.raises(HTTPException) as e:
        await tps.periksa_po(pos, KSC)
    assert "pemasok" in e.value.detail


# ── Paket harga PO (PP-07): dasar PPN dan diskonnya ikut ke tagihannya ───────────────────────────────────────────────
@pytest.mark.parametrize("bawaan,tanda,total", [("included", {}, 1_000_000), ("excluded", {}, 1_110_000), ("excluded", {"price_includes_ppn": True}, 1_000_000)])
async def test_dasar_ppn_yang_tidak_tercatat_ikut_pengaturan_pt(d, db, bawaan, tanda, total):
    """PO tanpa tanda dasar PPN dibaca menurut pengaturan PT-nya, di form dan di tagihannya; harganya tetap cocok dengan PO-nya."""
    p = await po(d, qty=100, termasuk_ppn=bool(tanda), **tanda)   # PPN-nya dihitung dengan dasar yang ditandainya
    await db.purchase_orders.update_one({"id": p["id"]}, {"$unset": {"ppn_mode": "", "nilai_tanpa_ppn": ""}})
    await _atur("tax.ppn_mode", bawaan)
    try:
        c = (await d["klien"].get(f"/api/purchase-orders/{p['id']}/billing-context", headers=d["a"])).json()
        b = (await tagih(d, p, bill_date=hari(1))).json()
    finally:
        await _lepas("tax.ppn_mode")
    termasuk = total == 1_000_000
    assert (c["ppn"]["mode"], c["price_includes_ppn"]) == ("included" if termasuk else "excluded", True if tanda else None)
    assert c["items"][0]["po_net_price"] == pytest.approx(10_000 / 1.11 if termasuk else 10_000, abs=0.01)
    assert (b["grand_total"], b["match_status"], b["match_notes"]) == (total, "matched", []), b


def test_pencocok_tanpa_tagihan_memakai_dasar_harga_po():
    """Simulator dan kontrabon mencocokkan baris dengan harga seperti di PO-nya: PPN dan diskon pesanan dikeluarkan dari kedua sisi."""
    from services.vendor_bill_service import evaluate_match
    p = {"ppn_mode": "included", "nilai_tanpa_ppn": True, "net_subtotal": 999_000, "ppn_amount": 99_000, "grand_total": 999_000, "order_discount_percent": 10,
         "items": [{"line_id": "L1", "product_id": "x", "quantity": 10, "received_qty": 10, "price": 111_000, "discount_percent": 0, "line_total": 1_110_000}]}
    for harga, hasil in ((111_000, "matched"), (122_100, "warning")):
        m = evaluate_match(p, [{"product_id": "x", "billed_qty": 10, "price": harga}], "received", {}, 0, 5)
        assert m["match_status"] == hasil, m


# ── A4 dan B: selisih faktur jasa ────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("faktur", [10_000_001, 9_999_999])
async def test_selisih_jasa_satu_rupiah_tidak_masuk_akun_penampung(d, db, faktur):
    mko, bill = await spk(d, 10_000_000)
    r, _ = await cocokkan(d, {"nomor": uid("J"), "tanggal": hari(), "dpp": faktur, "ppn": 0}, mko, bill)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    assert (await hutang(db, bill))["hutang"] == faktur
    assert not await db.journal_entries.count_documents({"source_id": bill, "lines.account_code": "1-9999"})


async def test_selisih_jasa_kecil_menunggu_walau_pengaturan_kontrabon_dinaikkan(d, db):
    """Bawaan 0: setiap selisih di atas pembulatan Rp 1 diajukan. Pengaturan barang dan kontrabon tidak ikut melonggarkannya."""
    await _atur("contra_bon.value_tolerance_rupiah", 500_000)
    f = {"nomor": uid("J"), "tanggal": hari(), "dpp": 10_000_002, "ppn": 0, "diterima": 10_000_000}
    try:
        r, _ = await cocokkan(d, f)
        assert r.status_code == 400 and "isi alasan selisih" in r.json()["detail"], r.text
        await _atur("makloon.selisih_faktur_diabaikan_rp", 5)
        r, _ = await cocokkan(d, f)
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    finally:
        await _lepas("contra_bon.value_tolerance_rupiah")
        await _lepas("makloon.selisih_faktur_diabaikan_rp")


# ── A5: harga beli di antrean persetujuan ────────────────────────────────────────────────────────────────────────────
async def test_antrean_tagihan_menyamarkan_harga_beli(d, db, akun, sesi, peran_tanpa_acuan):
    from services import nominal
    p = await po(d, qty=100)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100, "price": 20_000}])
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    rute = "/api/approvals/queue-board/vendor_bill"
    h = await sesi(await akun(await peran_tanpa_acuan({"approval": ["view"]}, label=f"Pembaca antrean {uid('x')[-4:]}")))
    x = next(q for q in (await d["klien"].get(rute, headers=h, params={"limit": 300})).json()["rows"] if q["id"] == r.json()["id"])
    assert "menyimpang" in x["peringatan"] and "20.000" not in x["peringatan"] + x["note"] and "10.000" not in x["peringatan"] + x["note"], x
    y = next(q for q in (await d["klien"].get(rute, headers=d["b"], params={"limit": 300})).json()["rows"] if q["id"] == r.json()["id"])
    assert "Rp 20.000" in y["peringatan"]
    assert nominal.kena_jalur(nominal.jalur_untuk(rute), frozenset({"harga_beli"})) == {"harga_beli"}


# ── A6: PPN salah ketik saat hasil makloon diterima ──────────────────────────────────────────────────────────────────
async def _terima(mko, wh, **isi):
    from services.makloon_order_service import receive_step
    with _filter_larik():
        return await receive_step(mko, 1, {"actual_output_qty": 5_000, "output_warehouse_id": wh,
                                           "rolls": [{"lot": f"LOT-{mko[-6:]}", "length": 5_000, "grade": "A"}], **isi}, actor_name="Uji PP-12")


async def test_ppn_salah_ketik_ditolak_sebelum_bahan_terpakai(klien, kepala_admin, db, rantai):  # noqa: F811
    from fastapi import HTTPException
    await _atur("makloon.jasa_jadi_hutang", "saat_terima")
    try:
        mko = await order_makloon(klien, kepala_admin, db, rantai)
        with pytest.raises(HTTPException) as e:   # ongkosnya dari kontrak (Rp 5.000.000), jadi PPN paling banyak 550.000
            await _terima(mko, rantai["wh"], ppn=5_500_000, supplier_invoice_no=uid("INV"))
        assert e.value.status_code == 400 and "550.000" in e.value.detail
        o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
        assert "saga_lock" not in o and await db.inventory_rolls.count_documents({"bucket_ref.id": f"{mko}:1", "status": "subcon"}) == 1
        await _terima(mko, rantai["wh"], ppn=550_000, supplier_invoice_no=uid("INV"))
        b = await db.vendor_bills.find_one({"makloon_order_id": mko}, {"_id": 0})
        assert (b["status"], b["grand_total"]) == ("posted", 5_550_000)
    finally:
        await _lepas("makloon.jasa_jadi_hutang")


async def test_order_yang_terlanjur_terkunci_diteruskan_dengan_isian_baru(klien, kepala_admin, db, rantai, monkeypatch):  # noqa: F811
    from fastapi import HTTPException

    from services import makloon_ap_service as ap
    await _atur("makloon.jasa_jadi_hutang", "saat_terima")
    try:
        mko = await order_makloon(klien, kepala_admin, db, rantai)
        with monkeypatch.context() as m:   # keadaan yang ditinggalkan kode sebelumnya: diperiksa sesudah bahan habis
            async def _lewat(*_a, **_k):
                return None
            m.setattr(ap, "periksa_terima", _lewat)
            with pytest.raises(HTTPException):
                await _terima(mko, rantai["wh"], ppn=5_500_000, supplier_invoice_no="SALAH-1")
        assert (await db.makloon_orders.find_one({"id": mko}))["saga_lock"].get("failed_at")
        no = uid("BENAR")
        await _terima(mko, rantai["wh"], ppn=550_000, supplier_invoice_no=no)
        b = await db.vendor_bills.find({"makloon_order_id": mko}, {"_id": 0}).to_list(5)
        assert [(x["supplier_invoice_no"], x["grand_total"]) for x in b] == [(no, 5_550_000)]
        assert "saga_lock" not in await db.makloon_orders.find_one({"id": mko})
    finally:
        await _lepas("makloon.jasa_jadi_hutang")


# ── A7: satuan faktur beda dari PO ───────────────────────────────────────────────────────────────────────────────────
async def test_pembulatan_satuan_bukan_kelebihan(d):
    """333,33 yard = 304,797 meter; faktur menulis 304,80. Kelebihan 0,003 yard itu pembulatan, bukan barang."""
    p = await po(d, qty=333.33, harga=9_144, unit="yard")
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 304.8, "unit": "meter", "price": 10_000}])
    assert r.status_code == 200 and (r.json()["status"], r.json()["match_exceptions"]) == ("posted", []), r.text


async def test_nilai_kelebihan_dihitung_dengan_harga_satuan_po(d):
    """PO 100 yard @ Rp 91.440; faktur 101 meter @ Rp 100.000 = 110,455 yard. Kelebihannya 10,455 yard × 91.440, bukan × 100.000."""
    p = await po(d, qty=100, harga=91_440, unit="yard")
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 101, "unit": "meter", "price": 100_000}], submit_now=False)
    x = next(e for e in r.json()["match_exceptions"] if e["type"] == "qty_over_billed")
    assert x["amount"] == pytest.approx(10.4549 * 91_440, abs=100), x


# ── C1, C3, C6: harga ────────────────────────────────────────────────────────────────────────────────────────────────
async def test_barang_gratis_di_po_difaktur_berharga(d):
    p = await po(d, diskon=100)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 1000, "discount_percent": 0}])
    assert r.status_code == 200 and r.json()["status"] == "pending_approval" and "Rp 0" in r.json()["selisih_teks"], r.text


async def test_selisih_dua_po_tidak_saling_menutup(d, db):
    p1, p2 = await po(d, qty=1, harga=1_000_000), await po(d, qty=1, harga=1_000_000)
    r = await tagih(d, [p1, p2], [{"product_id": d["pid"], "po_id": p1["id"], "billed_qty": 1, "price": 1_040_000},
                                  {"product_id": d["pid"], "po_id": p2["id"], "billed_qty": 1, "price": 960_000}])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    b = await db.vendor_bills.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert [x["price_variance_amount"] for x in b["grir_per_po"]] == [40_000, -40_000] and b["price_variance_posted"] is False
    from services.grir_service import _unposted_variance
    assert await _unposted_variance([p1["id"], p2["id"]]) == {p1["id"]: 40_000, p2["id"]: -40_000}


async def test_selisih_dua_po_dibukukan_masing_masing(d, db):
    from test_PK28_gr_ir import AKUN, terpetakan
    from core_utils import now_iso
    if not await db.gl_accounts.find_one({"code": AKUN}):
        await db.gl_accounts.insert_one({"id": uid("gla"), "code": AKUN, "name": "Uji selisih harga", "type": "expense", "normal_balance": "debit",
                                         "parent_code": "5-0000", "is_postable": True, "is_active": True, "entity_id": None, "created_at": now_iso()})
    p1, p2 = await po(d, qty=1, harga=1_000_000), await po(d, qty=1, harga=1_000_000)
    async with terpetakan():
        r = await tagih(d, [p1, p2], [{"product_id": d["pid"], "po_id": p1["id"], "billed_qty": 1, "price": 1_040_000},
                                      {"product_id": d["pid"], "po_id": p2["id"], "billed_qty": 1, "price": 960_000}])
    assert r.status_code == 200, r.text
    je = await db.journal_entries.find_one({"source_id": r.json()["id"], "source_type": "vendor_bill"})
    assert {ln["po_id"]: ln["debit"] for ln in je["lines"] if ln["account_code"] == GRIR} == {p1["id"]: 1_000_000, p2["id"]: 1_000_000}
    assert sorted((ln["debit"], ln["credit"]) for ln in je["lines"] if ln["account_code"] == AKUN) == [(0, 40_000), (40_000, 0)]
    assert (await sisa_grir(p1["id"]), await sisa_grir(p2["id"])) == (0, 0)


async def test_faktur_dipecah_selisihnya_dijumlah_per_po(d):
    """20 faktur @ +5 % dari PO Rp 100.000.000: masing-masing Rp 250.000, bersama-sama Rp 5.000.000. Yang ke-5 melewati Rp 1.000.000."""
    p = await po(d, qty=1000, harga=100_000)
    hasil = []
    for _ in range(6):
        r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 50, "price": 105_000}])
        assert r.status_code == 200, r.text
        hasil.append(r.json()["status"])
    assert hasil == ["posted"] * 4 + ["pending_approval"] * 2
    assert "bersama faktur PO ini yang sebelumnya" in r.json()["selisih_teks"]


# ── C2: keadaan berubah selagi menunggu ──────────────────────────────────────────────────────────────────────────────
async def test_barang_diretur_selagi_menunggu_dicocokkan_lagi_saat_disetujui(d, db):
    k, p = d["klien"], await po(d, qty=100)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100, "price": 20_000}])
    bid = r.json()["id"]
    assert r.json()["status"] == "pending_approval", r.text
    await db.purchase_returns.insert_one({"id": uid("pret"), "number": "PRET-C2", "po_id": p["id"], "entity_id": KSC, "status": "approved", "stock_adjusted": True,
                                          "ap_basis": "gr_ir", "items": [{"product_id": d["pid"], "quantity": 40, "unit": "meter"}]})
    x = (await k.get(f"/api/vendor-bills/{bid}", headers=d["b"])).json()
    assert x["match_status"] == "blocked" and "melebihi sisa yang boleh ditagih 60" in x["selisih_teks"]
    for q in ({}, {"page": 1, "page_size": 20}):   # daftar tagihan: rinciannya dibuka dari barisnya
        isi = (await k.get("/api/vendor-bills", headers=d["b"], params={"po_id": p["id"], **q})).json()
        assert [b["match_status"] for b in (isi["items"] if q else isi)] == ["blocked"]
    y = next(q for q in (await k.get("/api/approvals/queue-board/vendor_bill", headers=d["b"], params={"limit": 300})).json()["rows"] if q["id"] == bid)
    assert "melebihi sisa yang boleh ditagih 60" in y["peringatan"]
    r = await k.post(f"/api/vendor-bills/{bid}/approve", headers=d["b"], json={})
    assert r.status_code in (400, 409) and "60" in r.json()["detail"], r.text
    assert (await db.vendor_bills.find_one({"id": bid}))["status"] == "pending_approval"
    assert not await db.journal_entries.count_documents({"source_id": bid})


async def test_selisih_yang_berubah_selagi_menunggu_diperlihatkan_dulu(d, db):
    k, p = d["klien"], await po(d, qty=100)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100, "price": 20_000}])
    bid = r.json()["id"]
    await db.purchase_orders.update_one({"id": p["id"]}, {"$set": {"items.0.price": 12_000, "items.0.line_total": 1_200_000}})
    r = await k.post(f"/api/vendor-bills/{bid}/approve", headers=d["b"], json={})
    assert r.status_code == 409 and "Rp 12.000" in r.json()["detail"], r.text
    r = await k.post(f"/api/vendor-bills/{bid}/approve", headers=d["b"], json={})   # sesudah dilihat, disetujui dengan angka terbaru
    assert r.status_code == 200 and r.json()["status"] == "posted" and "Rp 12.000" in r.json()["selisih_teks"], r.text


# ── C4: nomor dan penyedia ───────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("a,b,sama", [("1/12", "11/2", False), ("INV 12", "INV-1-2", False), ("inv/12-001", "INV 12 001", True), ("INV001", "inv-001", True),
                                      ("F.2026/12", "f 2026-12", True), ("A--12", "a12", True)])
async def test_kunci_nomor_faktur(d, db, a, b, sama):
    from services.isi_tagihan import kunci_nomor, tolak_nomor_ganda
    assert (kunci_nomor(a) == kunci_nomor(b)) is sama
    pid = uid("sup")
    await db.vendor_bills.insert_one({"id": uid("vb"), "bill_number": uid("VB"), "supplier_id": pid, "entity_id": KSC, "supplier_invoice_no": a, "status": "posted"})
    if sama:
        from fastapi import HTTPException
        with pytest.raises(HTTPException):
            await tolak_nomor_ganda(KSC, pid, b)
    else:
        await tolak_nomor_ganda(KSC, pid, b)


@pytest.mark.parametrize("ketik_dulu", [True, False])
async def test_biaya_masuk_penyedia_diketik_lalu_dipilih_tetap_kembar(d, db, ketik_dulu):
    nama, no, sid = f"Ekspedisi {uid('x')[-6:]}", uid("LC"), uid("sup")
    await db.suppliers.insert_one({**(await db.suppliers.find_one({"id": d["ven"]}, {"_id": 0})), "id": sid, "name": nama})
    p = await po(d, qty=10)
    await db.inventory_rolls.insert_one({"id": uid("roll"), "roll_no": uid("LC"), "product_id": d["pid"], "status": "available", "length_initial": 10.0, "length_remaining": 10.0,
                                         "unit_cost": 10_000.0, "base_unit_cost": 10_000.0, "unit": "meter", "owner_entity_id": KSC, "warehouse_id": d["wid"], "acquired": {"ref_id": p["id"]}})
    isi = {"po_ids": [p["id"]], "supplier_invoice_no": no, "voucher_date": hari(-1), "cost_lines": [{"category": "freight", "amount": 1000}]}
    cara = [{"provider_name": nama.upper()}, {"supplier_id": sid}]
    a, b = [await d["klien"].post("/api/landed-costs", headers=d["a"], json={**isi, **c}) for c in (cara if ketik_dulu else cara[::-1])]
    assert (a.status_code, b.status_code) == (200, 409), (a.text, b.text)


async def test_pt_grup_bukan_penyedia_biaya_masuk(d, db):
    sid = uid("sup")
    await db.suppliers.insert_one({**(await db.suppliers.find_one({"id": d["ven"]}, {"_id": 0})), "id": sid, "name": "PT Kanda", "linked_entity_id": "ent_kanda",
                                   "group_entity_id": "ent_kanda", "is_group_entity": True})
    r, _ = await biaya_masuk(d, {"nomor": uid("LC"), "tanggal": hari(-1), "dpp": 1000, "ppn": 0, "pihak": sid})
    assert r.status_code == 409 and "Antar Entitas" in r.json()["detail"], r.text


# ── C5: retur sesudah ditagih ────────────────────────────────────────────────────────────────────────────────────────
async def _retur(d, p, qty, harga=0):
    r = await d["klien"].post("/api/purchase-returns", headers=d["a"], json={"supplier_id": d["sup"], "po_id": p["id"], "warehouse_id": d["wid"], "entity_id": KSC, "reason": "cacat",
                                                                            "items": [{"product_id": d["pid"], "quantity": qty, "unit": "meter", "price": harga}]})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("isi_po,total", [({"diskon": 10}, 1_398_600), ({"termasuk_ppn": True}, 1_400_000), ({"diskon": 5, "diskon_pesanan": 3}, 1_432_011)])
@pytest.mark.parametrize("ditagih", [True, False])
async def test_retur_penuh_tidak_melebihi_tagihannya(d, isi_po, total, ditagih):
    p = await po(d, qty=140, **isi_po)
    assert p["grand_total"] == total
    if ditagih:
        r = await tagih(d, p)
        assert r.status_code == 200 and r.json()["grand_total"] == total, r.text
    for harga in (0, 10_000):   # harga kosong, dan harga PO sebelum diskon yang ikut terisi dari layar
        x = await _retur(d, p, 140, harga)
        assert x["grand_total"] == pytest.approx(total, abs=0.02), x
        await d["db"].purchase_returns.delete_one({"id": x["id"]})


async def test_retur_mengikuti_harga_faktur_bukan_harga_po(d):
    """Faktur lebih murah dari PO (3 %): yang boleh dipotong hanya sebesar yang ditagih, juga bila returnya dicicil."""
    p = await po(d, qty=100)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100, "price": 9_700}])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    a, b = await _retur(d, p, 33.33), await _retur(d, p, 66.67)
    assert a["items"][0]["price"] == 9_700 and round(a["grand_total"] + b["grand_total"], 2) == r.json()["grand_total"]


async def test_harga_yang_diketik_hanya_menurunkan(d):
    p = await po(d, qty=100)
    assert (await tagih(d, p)).status_code == 200
    a, b = await _retur(d, p, 50, 8_000), await _retur(d, p, 50, 12_000)
    assert (a["total_amount"], b["total_amount"]) == (400_000, 500_000)   # potongan yang direlakan tidak pindah ke retur berikutnya
    p2 = await po(d, qty=100)
    assert (await _retur(d, p2, 50, 8_000))["total_amount"] == 500_000    # belum ditagih: sebesar penerimaannya


async def test_retur_yang_sebagian_belum_ditagih_tidak_memotong_lebih_dari_tagihan(d, db):
    """60 dari 100 meter ditagih, semuanya diretur: nota debit hanya 60 meter; 40 meter sisanya menghapus Barang Belum Ditagih."""
    p = await po(d, qty=100)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 60}])
    assert r.status_code == 200, r.text
    x = await _retur(d, p, 100)
    assert x["grand_total"] == r.json()["grand_total"] == 666_000 and x["nilai_belum_ditagih"] == 400_000


@pytest.fixture(scope="module")
async def bahan(db, akun, sesi):
    from test_PK28_gr_ir import bahan as asal
    return await asal.__wrapped__(db, akun, sesi)


async def test_retur_campuran_jurnalnya_seimbang_dan_sisanya_tidak_bisa_ditagih_lagi(klien, kepala_admin, db, bahan):
    """100 m diterima @ 10.000, 60 m ditagih + PPN 11 %, semuanya diretur. Hutang turun 666.000, Barang Belum Ditagih turun 400.000, habis."""
    from test_PK28_gr_ir import buat_po, jurnal_aktif, baris, retur, sisa_po, terima, tagih as tagih_po
    p = await buat_po(db, bahan, ppn=True)
    await terima(klien, kepala_admin, db, bahan, p, 100)
    await tagih_po(klien, bahan, p, 60, 10_000, setujui=kepala_admin)
    rid = await retur(klien, bahan, p, 100, 10_000, setujui=kepala_admin)
    b = baris((await jurnal_aktif("purchase_return", rid))[0])
    assert (b["2-1100"], b[GRIR], b["1-1500"]) == ((666_000, 0), (400_000, 0), (0, 66_000)) and b["1-1300"][1] == 1_000_000
    assert await sisa_po(p["id"]) == 0
    r = await klien.get(f"/api/purchase-orders/{p['id']}/billing-context", headers=kepala_admin)
    assert r.json()["items"][0]["billable_received"] == 0


async def test_tagihan_lahir_sebelum_returnya_disetujui(d, db):
    """Dibuat saat belum ditagih (harga PO), disetujui sesudah ditagih 9.700: nota debitnya sebesar tagihannya, sekali."""
    from services import nilai_retur_beli as nrb
    p = await po(d, qty=100)
    x = await _retur(d, p, 100)
    assert (x["belum_ditagih"], x["total_amount"]) == (True, 1_000_000)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100, "price": 9_700}])
    assert r.status_code == 200, r.text
    lama = await db.purchase_returns.find_one({"id": x["id"]}, {"_id": 0})
    baru = await nrb.segarkan(lama)
    assert (baru["belum_ditagih"], baru["total_amount"], baru["grand_total"]) == (False, 970_000, r.json()["grand_total"])
    assert await nrb.segarkan({**lama, **baru}) == {}                                                    # diulang: tidak berubah lagi
    assert await nrb.segarkan({**lama, "ap_basis": "gr_ir"}) == {}                                       # sudah dibukukan
    kuno = await nrb.segarkan({k: v for k, v in lama.items() if k != "tagihan_dasar"})                   # retur dari sebelum aturan ini
    assert kuno["grand_total"] == r.json()["grand_total"]
    assert (await nrb.segarkan({**lama, **baru}, ganti_barang=True))["total_amount"] == 1_000_000        # diganti pemasok: tagihannya tetap


async def test_retur_dari_qc_memakai_nilai_yang_sama(d, db):
    from services.qc_service import _create_qc_return
    p = await po(d, qty=140, diskon=10)
    assert (await tagih(d, p)).json()["grand_total"] == 1_398_600
    tugas = {"id": uid("tsk"), "product_id": d["pid"], "po_id": p["id"], "warehouse_id": d["wid"], "unit": "meter"}
    x = await _create_qc_return(tugas, p, 140, "sobek", "Uji")
    assert (x["grand_total"], x["ppn_rate"], x["items"][0]["price"]) == (1_398_600, 11, 9_000)


# ── C7 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_ringkasan_hutang_biaya_masuk_dibatasi_pt(d, db, akun, sesi, peran_tanpa_acuan):
    vid = uid("lcv")
    await db.landed_cost_vouchers.insert_one({"id": vid, "voucher_number": vid, "entity_id": "ent_kanda", "status": "applied", "provider_name": "Penyedia PT lain",
                                              "total_cost": 777, "amount_paid": 0, "po_numbers": []})
    h = await sesi(await akun(await peran_tanpa_acuan({"landed_cost": ["view"]}), entitas=[KSC]), entitas=KSC)
    for q in ({}, {"entity_id": "all"}, {"entity_id": "ent_kanda"}):
        r = await d["klien"].get("/api/landed-costs/payables/summary", headers=h, params=q)
        assert r.status_code == 403 or vid not in r.text, (q, r.text[:300])


@pytest.mark.parametrize("rute,isi", [
    ("/api/vendor-bills", {"po_id": "x", "items": [{"product_id": "x", "billed_qty": 1}]}),
    ("/api/expense-bills", {"vendor_id": "x", "lines": [{"description": "x", "expense_account_code": "6-4100", "amount": 1}]}),
    ("/api/landed-costs", {"po_ids": ["x"], "cost_lines": [{"amount": 1}]}),
    ("/api/marketing/campaigns/x/vendor-bills", {"supplier_id": "x", "description": "xxx", "amount": 1}),
    ("/api/makloon-orders/x/steps/1/service-invoice", {"supplier_invoice_no": "x", "net_amount": 1}),
])
async def test_ppn_negatif_ditolak_dengan_kalimat_indonesia(d, rute, isi):
    r = await d["klien"].post(rute, headers=d["a"], json={**isi, "ppn_amount": -1})
    assert r.status_code in (400, 422) and "PPN tidak boleh negatif" in r.text and "Input should" not in r.text, r.text
