"""PP-07 — barang yang harga belinya tidak diketahui tetap bisa diretur gudang; uangnya menunggu harga dari Pembelian, tidak pernah Rp 0."""
import asyncio
import uuid

import pytest

from core_utils import now_iso
from pembantu_pp07 import barang, dunia, form, po_lama, uid

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
UANG = ("total_amount", "ppn_amount", "grand_total")


@pytest.fixture
async def d(db):
    return await dunia(db)


@pytest.fixture
async def gudang(akun, sesi):
    return await sesi(await akun("warehouse_admin"))


async def _roll(db, d, pid, panjang=40, **isi):
    rid = uid("roll")
    await db.inventory_rolls.insert_one({"id": rid, "roll_no": rid[-8:], "product_id": pid, "owner_entity_id": KSC, "warehouse_id": d["simpan"], "status": "available",
                                         "length_initial": panjang, "length_remaining": panjang, "length_reserved": 0, "unit": "yard", "grade": "A", "supplier_id": d["sup"],
                                         "created_at": now_iso(), **isi})
    return rid


async def _retur(klien, h, d, pid, **isi):
    baris = {k: isi.pop(k) for k in ("price", "roll_ids", "quantity") if k in isi}
    return await klien.post("/api/purchase-returns", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"], "entity_id": KSC, "reason": "cacat", "submit_now": True,
                            "items": [{"product_id": pid, "quantity": 0, "unit": "yard", "reason": "cacat", **baris}], **isi})


async def _belum(db, rid):
    """Retur yang tersimpan tanpa harga: tandanya ada, semua nilainya kosong (bukan 0)."""
    x = await db.purchase_returns.find_one({"id": rid}, {"_id": 0})
    assert x["harga_belum_diisi"] is True and [x[k] for k in UANG] == [None, None, None], x
    assert [(it["price"], it["subtotal"], it["harga_belum_diisi"]) for it in x["items"]] == [(None, None, True)] * len(x["items"])
    return x


async def _isi(klien, h, rid, *harga):
    return await klien.post(f"/api/purchase-returns/{rid}/price", headers=h, json={"prices": [{"line": i, "price": p} for i, p in enumerate(harga)]})


# ═══ Empat pintu ══════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("kirim", [False, True])
async def test_gudang_menyimpan_dan_mengirim_retur_tanpa_harga(klien, db, d, gudang, kirim):
    pid = await barang(db)
    rid = await _roll(db, d, pid)
    r = await _retur(klien, gudang, d, pid, roll_ids=[rid], submit_now=kirim)
    assert r.status_code == 200, r.text
    x = await _belum(db, r.json()["id"])
    assert (x["status"], x["items"][0]["quantity"]) == ("pending_approval" if kirim else "draft", 40)
    if not kirim:   # drafnya bisa diajukan pembuatnya sendiri
        r = await klien.post(f"/api/purchase-returns/{x['id']}/submit", headers=gudang)
        assert r.status_code == 200 and (await _belum(db, x["id"]))["status"] == "pending_approval", r.text
    lihat = (await klien.get(f"/api/purchase-returns/{x['id']}", headers=gudang)).json()
    assert lihat["harga_belum_diisi"] is True and not [k for k in UANG if lihat.get(k) is not None] and lihat["items"][0].get("price") is None, lihat
    assert "Isi harga beli" in str(lihat["posisi"]), lihat["posisi"]   # yang ditunggu: Pembelian, bukan penyetuju
    note = (await klien.get("/api/purchase-returns/price", headers=gudang, params={"supplier_id": d["sup"], "product_id": pid, "entity_id": KSC})).json()["note"]
    assert "Isi harganya" not in note and note.startswith("Menunggu harga dari "), note   # orang gudang tidak disuruh mengisi yang terkunci


async def _retur_jual(db, d, pid):
    sid = uid("sret")
    rid = await _roll(db, d, pid, status="quarantine", return_id=sid, origin_type="return")
    await db.sales_returns.insert_one({"id": sid, "number": f"RJ/{sid[-6:]}", "status": "settled", "entity_id": KSC, "order_id": "", "customer_name": "Toko Uji", "items": [], "created_at": now_iso()})
    return sid, rid


@pytest.mark.parametrize("pintu", ["dari_retur_jual", "keputusan_barang_retur", "klaim_pemasok"])
async def test_pintu_lain_juga_menyimpan_tanpa_harga(klien, kepala_admin, db, d, gudang, monkeypatch, pintu):
    from services import return_disposition_service as rds
    from services import return_supplier_claim_service as klaim
    pid = await barang(db)
    sid, rid = await _retur_jual(db, d, pid)
    if pintu == "dari_retur_jual":
        r = await klien.post(f"/api/sales-returns/{sid}/create-purchase-return", headers=gudang, json={"reason": "cacat", "supplier_id": d["sup"]})
        assert r.status_code == 200, r.text
    elif pintu == "keputusan_barang_retur":
        async def terpilih(*_):
            return [{"roll_id": rid, "supplier_window_expired": False, "owner_name": "KSC"}]
        monkeypatch.setattr(rds, "_pick", terpilih)
        await db.inventory_rolls.update_one({"id": rid}, {"$set": {"disposition": {"intake": {"decision": "accept", "status": "done"}}}})
        await rds.decide_supplier(await db.sales_returns.find_one({"id": sid}, {"_id": 0}), [rid], "supplier_return", "kain sobek parah", [], "Penguji")
    else:
        kid = uid("klm")
        await db.return_supplier_claims.insert_one({"id": kid, "number": f"KLM/{kid[-5:]}", "status": "diperiksa", "aktif": True, "rev": 0, "return_id": sid, "party_type": klaim.PEMASOK, "party_id": d["sup"],
                                                    "entity_id": KSC, "lines": [{"stock_roll_id": rid, "roll_no": "R1", "qty": 40, "unit": "yard"}], "total": 0, "history": [], "created_at": now_iso()})
        k = await klaim.forward(kid, {"id": "u1", "name": "Uji"}, mode="retur_beli")
        assert k["status"] == "diteruskan", k
    [x] = await db.purchase_returns.find({"origin_sales_return_id": sid}, {"_id": 0}).to_list(9)
    x = await _belum(db, x["id"])
    assert (await db.sales_returns.find_one({"id": sid}))["linked_purchase_return_id"] == x["id"]


async def test_barang_ditolak_qc_tanpa_harga_po(db, d):
    from services.qc_service import _create_qc_return
    pid = await barang(db)
    po = await po_lama(db, d, await barang(db), harga=50_000, unit="yard", status="partial")   # yang datang bukan barang di PO-nya
    x = await _create_qc_return({"id": uid("wms"), "product_id": pid, "warehouse_id": d["transit"], "po_id": po["id"], "unit": "yard"}, po, 40, "cacat", "Uji")
    await _belum(db, x["id"])


async def test_barang_gratis_di_po_nya_bukan_belum_diketahui(klien, kepala_admin, db, d):
    """Artinya sama dengan penilai retur ber-PO: ada di PO-nya dengan harga 0 = gratis, jadi returnya bernilai 0 dan bisa disetujui."""
    pid = await barang(db)
    po = await po_lama(db, d, pid, harga=0, unit="yard")
    x = (await _retur(klien, kepala_admin, d, pid, po_id=po["id"], roll_ids=[await _roll(db, d, pid, po_id=po["id"])])).json()
    assert (x["harga_belum_diisi"], x["total_amount"]) == (False, 0) and "harga_belum_diisi" not in x["items"][0], x
    assert (await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=kepala_admin, json={})).status_code == 200


async def test_tersimpan_nol_tetapi_bertanda_dibaca_kosong(klien, kepala_admin, db, d):
    """Penilai retur ber-PO (PP-12) menulis tanda yang sama dengan nilai 0 dan jumlah sebagian: layar, persetujuan, dan pengisinya sama saja."""
    a, b, h = await barang(db), await barang(db), kepala_admin
    po = await po_lama(db, d, a, harga=50_000, unit="yard")
    x = (await klien.post("/api/purchase-returns", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"], "entity_id": KSC, "po_id": po["id"], "reason": "cacat", "submit_now": True,
                          "items": [{"product_id": p, "quantity": 10, "unit": "yard", "reason": "cacat"} for p in (a, b)]})).json()
    await db.purchase_returns.update_one({"id": x["id"]}, {"$set": {"items.1.price": 0.0, "items.1.subtotal": 0.0, "total_amount": 500_000, "ppn_amount": 0, "grand_total": 500_000}})
    lihat = (await klien.get(f"/api/purchase-returns/{x['id']}", headers=h)).json()
    assert [lihat[k] for k in UANG] == [None] * 3 and lihat["items"][1]["price"] is None and lihat["items"][0]["price"] == 50_000, lihat
    r = await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=h, json={})
    assert r.status_code == 400 and "Isi harganya dulu" in r.json()["detail"], r.text
    kini = (await klien.post(f"/api/purchase-returns/{x['id']}/price", headers=h, json={"prices": [{"line": 1, "price": 30_000}]})).json()
    assert (kini["total_amount"], kini["harga_belum_diisi"]) == (800_000, False) and "harga_belum_diisi" not in kini["items"][1], kini


# ═══ Uangnya menunggu ═════════════════════════════════════════════════════════════════════════════
async def test_persetujuan_menunggu_harga_lalu_dibukukan(klien, kepala_admin, db, d, gudang, akun, sesi):
    pid, h = await barang(db), kepala_admin
    rid = await _roll(db, d, pid)
    x = (await _retur(klien, gudang, d, pid, roll_ids=[rid])).json()
    r = await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=h, json={})
    nama = (await db.products.find_one({"id": pid}))["name"]
    assert (r.status_code, r.json()["detail"]) == (400, f"Harga {nama} belum ada di tagihan maupun PO-nya. Isi harganya dulu, baru returnya disetujui."), r.text   # kalimat PP-12
    assert (await db.inventory_rolls.find_one({"id": rid}))["status"] == "available" and not (await _belum(db, x["id"]))["debit_note_number"]
    assert (await _isi(klien, gudang, x["id"], 42_000)).status_code == 403   # gudang tidak mengisi harga
    for salah in ((0,), (-5,), ()):
        r = await _isi(klien, h, x["id"], *salah)
        assert r.status_code in (400, 422), r.text
    manajer = await sesi(await akun("manager"))
    r = await _isi(klien, manajer, x["id"], 42_000)
    assert r.status_code == 200, r.text
    kini = await db.purchase_returns.find_one({"id": x["id"]}, {"_id": 0})
    assert (kini["harga_belum_diisi"], kini["items"][0]["price"], kini["items"][0]["price_source"], [kini[k] for k in UANG]) == (False, 42_000, "diisi", [1_680_000, 0, 1_680_000])
    assert kini["harga_diisi_oleh"] and await db.audit_logs.find_one({"action": "purchase_return_price_filled", "entity_id": x["id"]})
    assert (await _isi(klien, h, x["id"], 43_000)).status_code == 200   # salah ketik masih bisa dibetulkan sebelum disetujui
    r = await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=h, json={})
    assert r.status_code == 200 and r.json()["debit_note_number"], r.text
    je = await db.journal_entries.find_one({"source_type": "purchase_return", "source_id": x["id"]})
    assert je["total_debit"] == je["total_credit"] == 1_720_000
    assert (await _isi(klien, h, x["id"], 50_000)).status_code == 400   # sudah dibukukan


async def test_ppn_ikut_po_asalnya_saat_harga_diisi(klien, kepala_admin, db, d):
    """Dua barang, satu belum berharga: jumlah dokumennya tetap kosong sampai semuanya berharga."""
    h, a, b = kepala_admin, await barang(db), await barang(db)
    po = (await form(klien, h, d, a, qty=100, price=50_000)).json()
    r = await klien.post("/api/purchase-returns", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"], "entity_id": KSC, "po_id": po["id"], "reason": "cacat", "submit_now": True,
                         "items": [{"product_id": p, "quantity": 10, "unit": "yard", "reason": "cacat"} for p in (a, b)]})
    x = r.json()
    assert r.status_code == 200 and x["harga_belum_diisi"] is True and x["items"][0]["subtotal"] == 500_000 and x["items"][1]["price"] is None and x["total_amount"] is None, r.text
    r = await klien.post(f"/api/purchase-returns/{x['id']}/price", headers=h, json={"prices": [{"line": 0, "price": 1}]})
    assert r.status_code == 400, r.text   # harga dari PO tidak diubah lewat pintu ini
    x = (await klien.post(f"/api/purchase-returns/{x['id']}/price", headers=h, json={"prices": [{"line": 1, "price": 30_000}]})).json()
    assert (x["total_amount"], x["ppn_amount"], x["grand_total"]) == (800_000, 88_000, 888_000)


async def test_dua_orang_mengisi_bersamaan_satu_yang_tercatat(klien, kepala_admin, db, d):
    from services import retur_tanpa_harga as rth
    pid = await barang(db)
    x = (await _retur(klien, kepala_admin, d, pid, roll_ids=[await _roll(db, d, pid)])).json()
    lama = await db.purchase_returns.find_one({"id": x["id"]}, {"_id": 0})
    hasil = await asyncio.gather(*(rth.isi_harga(dict(lama), [{"line": 0, "price": p}], {"id": f"u{p}", "name": "Uji"}) for p in (40_000, 41_000)), return_exceptions=True)
    assert sorted(type(z).__name__ for z in hasil) == ["ValueError", "dict"], hasil
    kini = await db.purchase_returns.find_one({"id": x["id"]})
    assert kini["total_amount"] == kini["items"][0]["price"] * 40


async def test_nilai_yang_disetujui_adalah_nilai_yang_dilihat(klien, kepala_admin, db, d):
    """Harganya diganti orang lain sesudah penyetuju diperiksa batasnya: persetujuannya ditolak, bukan memakai nilai baru diam-diam."""
    from services import purchase_return_service as svc
    pid = await barang(db)
    x = (await _retur(klien, kepala_admin, d, pid, roll_ids=[await _roll(db, d, pid)], price=10_000)).json()
    await db.purchase_returns.update_one({"id": x["id"]}, {"$set": {"grand_total": 99_000_000, "total_amount": 99_000_000}})
    with pytest.raises(ValueError, match="berubah"):
        await svc.approve_and_adjust_stock(x["id"], "Uji", nilai_diperiksa=400_000)


async def test_pengisi_harga_dihitung_pengaju_saat_aturan_dua_orang(klien, kepala_admin, db, d, akun, sesi, monkeypatch):
    from services import dual_control as dc
    pid = await barang(db)
    x = (await _retur(klien, kepala_admin, d, pid, roll_ids=[await _roll(db, d, pid)])).json()
    u = await akun("manager")
    m = await sesi(u)
    assert (await _isi(klien, m, x["id"], 42_000)).status_code == 200
    dicatat = []

    async def catat(aksi, doc, user, eid, *, nominal=0.0, pengaju=()):
        dicatat.extend(pengaju)
    monkeypatch.setattr(dc, "tolak_bila_pelaku_sama", catat)
    assert (await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=m, json={})).status_code == 200
    assert u["id"] in dicatat


async def test_roll_dikeluarkan_dari_retur_tanpa_harga(klien, kepala_admin, db, d):
    """Satu roll batal diretur: jumlahnya turun, nilainya tetap kosong; sesudah harganya diisi dihitung dari sisanya."""
    pid = await barang(db)
    a, b = await _roll(db, d, pid), await _roll(db, d, pid, 60)
    x = (await _retur(klien, kepala_admin, d, pid, roll_ids=[a, b])).json()
    r = await klien.post(f"/api/purchase-returns/{x['id']}/roll-decisions", headers=kepala_admin, json={"decisions": [{"roll_id": b, "decision": "reject", "reason": "tidak jadi diretur"}]})
    assert r.status_code == 200 and (await _belum(db, x["id"]))["items"][0]["quantity"] == 40, r.text
    assert (await _isi(klien, kepala_admin, x["id"], 1_000)).json()["total_amount"] == 40_000


async def test_semua_pengisi_harga_tercatat_dan_dihitung_pengaju(klien, kepala_admin, db, d, akun, sesi):
    """Aturan dua orang menyala: yang pernah mengisi harganya tidak bisa menyetujui, walau orang lain mengubahnya sesudah itu."""
    from services import config_resolver as resolver
    pid = await barang(db)
    x = (await _retur(klien, kepala_admin, d, pid, roll_ids=[await _roll(db, d, pid)])).json()
    satu, dua, tiga = [await akun("manager") for _ in "123"]
    for u, harga in ((satu, 42_000), (dua, 43_000)):
        assert (await _isi(klien, await sesi(u), x["id"], harga)).status_code == 200
    kini = await db.purchase_returns.find_one({"id": x["id"]}, {"_id": 0})
    assert [(r["by_id"], r["prices"][0]["price"]) for r in kini["harga_riwayat"]] == [(satu["id"], 42_000), (dua["id"], 43_000)], kini.get("harga_riwayat")
    await resolver.set_value("kontrol.retur_pembelian.min_orang", "2", scope_type="entity", scope_id=KSC, reason="uji dua orang")
    try:
        for u in (satu, dua):
            r = await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=await sesi(u), json={})
            assert r.status_code == 403, (u["name"], r.text)
        assert (await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=await sesi(tiga), json={})).status_code == 200
    finally:
        await resolver.set_value("kontrol.retur_pembelian.min_orang", "1", scope_type="entity", scope_id=KSC, reason="uji selesai")
    ev = (await klien.get(f"/api/purchase-returns/{x['id']}/timeline", headers=kepala_admin)).json()["events"]
    assert len([e for e in ev if e.get("title") == "Harga beli diisi" or "Harga beli diisi" in str(e)]) == 2, ev


@pytest.mark.parametrize("cara", ["po", "roll_asal", "qc"])
async def test_barang_gratis_tetap_nol_walau_pernah_dibeli(klien, kepala_admin, db, d, cara):
    """PO bonus berharga 0; barang yang sama pernah dibeli 50.000. Returnya tetap 0, bukan harga pembelian yang lain."""
    from services.qc_service import _create_qc_return
    pid = await barang(db)
    await po_lama(db, d, pid, harga=50_000, unit="yard")
    bonus = await po_lama(db, d, pid, harga=0, unit="yard", hari=1)
    if cara == "qc":
        x = await _create_qc_return({"id": uid("wms"), "product_id": pid, "warehouse_id": d["transit"], "po_id": bonus["id"], "unit": "yard"}, bonus, 40, "cacat", "Uji")
    else:
        rid = await _roll(db, d, pid, po_id=bonus["id"])
        x = (await _retur(klien, kepala_admin, d, pid, roll_ids=[rid], **({"po_id": bonus["id"]} if cara == "po" else {}))).json()
        q = {"supplier_id": d["sup"], "product_id": pid, "entity_id": KSC, "roll_ids": rid, **({"po_id": bonus["id"]} if cara == "po" else {})}
        j = (await klien.get("/api/purchase-returns/price", headers=kepala_admin, params=q)).json()
        assert j["price"] == 0 and "gratis" in j["note"], j
    assert (x["harga_belum_diisi"], x["items"][0]["price"], x["total_amount"]) == (False, 0, 0), x
    lihat = (await klien.get(f"/api/purchase-returns/{x['id']}", headers=kepala_admin)).json()
    assert (lihat["harga_belum_diisi"], lihat["total_amount"]) == (False, 0), lihat


async def test_roll_yang_mutunya_turun_memakai_harga_barang_di_po_nya(klien, kepala_admin, db, d):
    """Barang di PO-nya mutu A; rollnya kini varian B tanpa biaya. Harganya harga PO-nya, bukan kosong dan bukan gratis."""
    t = uuid.uuid4().int % 100000
    await db.product_templates.insert_one({"id": f"tpl{t}", "name": "Kain Mutu", "sku_prefix": f"KF-WV27{t:06d}-L-ABC", "axes": [], "status": "active"})
    for g in "AB":
        await db.products.insert_one({"id": f"mutu{t}{g}", "sku": f"KF-WV27{t:06d}-L-ABC-002-{g}", "name": "Kain Mutu", "template_id": f"tpl{t}", "nomor_warna": 2, "grade": g, "base_unit": "yard",
                                      "status": "active", "price": 95_000})
    po = await po_lama(db, d, f"mutu{t}A", harga=50_000, unit="yard")
    x = (await _retur(klien, kepala_admin, d, f"mutu{t}B", po_id=po["id"], roll_ids=[await _roll(db, d, f"mutu{t}B", grade="B", po_id=po["id"])])).json()
    assert (x["items"][0]["price"], x["total_amount"], x["harga_belum_diisi"]) == (50_000, 2_000_000, False), x


async def test_menyebut_siapa_yang_ditunggu_dari_matriks_izin(klien, kepala_admin, db, d, gudang, peran_tanpa_acuan):
    """Bawaannya Manajer dan Keuangan. Peran buatan pemilik yang diberi izinnya ikut disebut; tidak ada nama peran yang ditulis tetap."""
    from role_registry import role_label
    pid = await barang(db)
    x = (await _retur(klien, gudang, d, pid, roll_ids=[await _roll(db, d, pid)])).json()
    lihat = (await klien.get(f"/api/purchase-returns/{x['id']}", headers=gudang)).json()
    assert set(lihat["harga_ditunggu"].split(" atau ")) == {role_label("manager"), role_label("finance")}, lihat["harga_ditunggu"]
    assert lihat["harga_ditunggu"] in str(lihat["posisi"]["langkah"]), lihat["posisi"]
    q = {"supplier_id": d["sup"], "product_id": pid, "entity_id": KSC}
    assert (await klien.get("/api/purchase-returns/price", headers=gudang, params=q)).json()["note"] == f"Menunggu harga dari {lihat['harga_ditunggu']}"
    daftar = (await klien.get("/api/purchase-returns", headers=gudang)).json()["items"]
    assert next(r for r in daftar if r["id"] == x["id"])["harga_ditunggu"] == lihat["harga_ditunggu"]
    await peran_tanpa_acuan({"purchase_return": ["view", "update"]}, label="Staf Pembelian Uji")
    assert "Staf Pembelian Uji" in (await klien.get(f"/api/purchase-returns/{x['id']}", headers=gudang)).json()["harga_ditunggu"]


# ═══ Mencatat barangnya berangkat ═════════════════════════════════════════════════════════════════
@pytest.fixture
async def per_lokasi():
    """Pengaturan "petugas gudang hanya lihat lokasinya" menyala selama uji."""
    from services import location_scope
    from services.config_resolver import set_value
    for nyala in (True, False):
        await set_value("wms.location_scope_enforced", nyala, scope_type="global", actor="Uji", reason="uji pagar gudang")
        location_scope.invalidate()
        if nyala:
            yield


async def test_gudang_mencatat_keberangkatan_sesudah_disetujui(klien, kepala_admin, db, d, akun, sesi, per_lokasi):
    """Yang membuat retur di gudangnya mencatat barangnya berangkat; menyetujui tetap izinnya sendiri, dan gudang lain tidak bisa."""
    pid = await barang(db)
    await po_lama(db, d, pid, harga=50_000, unit="yard")
    for tempat, boleh in ((d["simpan"], True), (d["transit"], False)):
        u = await akun("warehouse")
        await db.users.update_one({"id": u["id"]}, {"$set": {"location_warehouse_ids": [tempat]}})
        petugas = await sesi(u)
        x = (await _retur(klien, kepala_admin, d, pid, roll_ids=[await _roll(db, d, pid)], supplier_flow=True)).json()
        kirim = {"ship_method": "expedition", "carrier": "JNE", "tracking_no": "R1"}
        r = await klien.post(f"/api/purchase-returns/{x['id']}/ship-to-supplier", headers=petugas, json=kirim)
        assert r.status_code in (400, 403, 404), r.text   # belum disetujui
        assert (await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=petugas, json={})).status_code in (403, 404)
        assert (await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=kepala_admin, json={})).status_code == 200
        r = await klien.post(f"/api/purchase-returns/{x['id']}/ship-to-supplier", headers=petugas, json=kirim)
        kini = await db.purchase_returns.find_one({"id": x["id"]}, {"_id": 0})
        if boleh:
            assert r.status_code == 200 and (kini["supplier_status"], kini["shipped_by"], kini["carrier"]) == ("shipped_supplier", u["name"], "JNE"), r.text
            assert (await klien.post(f"/api/purchase-returns/{x['id']}/supplier-accept", headers=petugas, json={"outcome": "ap_credit"})).status_code == 403
        else:
            assert r.status_code in (403, 404) and kini["supplier_status"] == "requested_supplier", r.text


# ═══ Tidak pernah dihitung nol diam-diam ══════════════════════════════════════════════════════════
async def test_jurnal_menolak_retur_tanpa_harga(klien, kepala_admin, db, d):
    from services import gl_service
    from services import purchase_return_service as svc
    pid = await barang(db)
    x = (await _retur(klien, kepala_admin, d, pid, roll_ids=[await _roll(db, d, pid)])).json()
    ret = await db.purchase_returns.find_one({"id": x["id"]}, {"_id": 0})
    with pytest.raises(ValueError, match="Isi harganya dulu"):
        await gl_service.post_purchase_return(ret, amount=0)
    with pytest.raises(ValueError, match="Isi harganya dulu"):
        await svc._finalize_supplier_return_financials(ret, actor="Uji", notes="", outcome="ap_credit")   # noqa: SLF001


async def test_retur_lama_bernilai_nol_juga_menunggu_harga(klien, kepala_admin, db, d):
    """Tersimpan sebelum aturan ini dengan harga 0: dibaca sebagai belum diisi, bukan Rp 0."""
    pid, h = await barang(db), kepala_admin
    x = (await _retur(klien, h, d, pid, roll_ids=[await _roll(db, d, pid)], price=10_000)).json()
    await db.purchase_returns.update_one({"id": x["id"]}, {"$set": {"items.0.price": 0.0, "items.0.subtotal": 0.0, "total_amount": 0.0, "grand_total": 0.0}, "$unset": {"harga_belum_diisi": ""}})
    lihat = (await klien.get(f"/api/purchase-returns/{x['id']}", headers=h)).json()
    assert lihat["harga_belum_diisi"] is True and lihat["total_amount"] is None and lihat["items"][0]["price"] is None
    assert (await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=h, json={})).status_code == 400
    assert (await _isi(klien, h, x["id"], 42_000)).status_code == 200


async def test_semua_layar_menyebut_belum_diisi_bukan_nol(klien, kepala_admin, db, d):
    pid, h = await barang(db), kepala_admin
    lama = (await form(klien, h, d, await barang(db), qty=10, price=10_000)).json()
    x = (await _retur(klien, h, d, pid, quantity=10, po_id=lama["id"])).json()
    baris = [i for i in (await klien.get("/api/purchase-returns", headers=h, params={"supplier_id": d["sup"]})).json()["items"] if i["id"] == x["id"]]
    po = (await klien.get(f"/api/purchase-orders/{lama['id']}", headers=h)).json()["returns"]
    kartu = (await klien.get(f"/api/suppliers/{d['sup']}/360", headers=h)).json()
    dok = [y for y in kartu["documents"] if y["source_id"] == x["id"]]
    assert [(y["harga_belum_diisi"], y["total_amount"]) for y in (*baris, *po, *[r for r in kartu["returns"] if r["id"] == x["id"]])] == [(True, None)] * 3
    assert [(y["amount"], y.get("harga_belum_diisi")) for y in dok] == [(None, True)]
    rantai = (await klien.get(f"/api/returns/chain/{x['id']}", headers=h)).json()
    assert [s["amount"] for s in rantai["steps"] if s.get("doc_id") == x["id"]] == [None], rantai


@pytest.mark.parametrize("lama", [False, True])
async def test_unduhan_dan_tanya_kn_tidak_menulis_nol(klien, kepala_admin, db, d, lama):
    """`lama` = retur yang tersimpan berharga 0 sebelum aturan ini."""
    from services import ai_tools
    from services.ai_schedules import ctx_for
    x = (await _retur(klien, kepala_admin, d, await barang(db), quantity=10)).json()
    if lama:
        await db.purchase_returns.update_one({"id": x["id"]}, {"$set": {"items.0.price": 0.0, "total_amount": 0.0, "grand_total": 0.0}, "$unset": {"harga_belum_diisi": ""}})
    r = await klien.post("/api/export-center/preview", headers=kepala_admin, json={"dataset": "purchase_returns", "columns": ["number", "total_amount", "harga_belum_diisi"], "search": x["number"], "limit": 50})
    assert r.status_code == 200, r.text
    [baris] = [b for b in r.json()["rows"] if b["number"] == x["number"]]
    assert baris["total_amount"] in (None, "") and baris["harga_belum_diisi"] in (True, "Ya"), baris
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    dok = (await ai_tools.get_document({"doc_type": "purchase_return", "number": x["number"]}, admin, await ctx_for(admin, KSC, False)))["document"]
    assert dok["harga_belum_diisi"] is True and dok["total_amount"] is None, dok


# ═══ Antrean Pembelian dan Keuangan ═══════════════════════════════════════════════════════════════
def _baris(meja, antrean, rid):
    q = next((q for q in meja["queues"] if q["id"] == antrean), None)
    return None if q is None else [r for r in q["rows"] if r["ref_id"] == rid]


async def test_antrean_pembelian_lalu_antrean_persetujuan(klien, db, d, gudang, akun, sesi):
    pid = await barang(db)
    x = (await _retur(klien, gudang, d, pid, roll_ids=[await _roll(db, d, pid)])).json()
    manajer = await sesi(await akun("manager"))
    draf = (await _retur(klien, gudang, d, pid, roll_ids=[await _roll(db, d, pid)], submit_now=False)).json()
    meja = (await klien.get("/api/desks/me", headers=manajer)).json()
    assert _baris(meja, "retur_harga", draf["id"]) == []   # belum dikirim gudang
    [r] = _baris(meja, "retur_harga", x["id"])
    assert (r["value"], r["action"]) == (None, "Isi harga") and _baris(meja, "retur_acc", x["id"]) == [], r
    q = next(q for q in meja["queues"] if q["id"] == "retur_harga")
    assert q["total_value"] is None
    assert _baris((await klien.get("/api/desks/me", headers=gudang)).json(), "retur_harga", x["id"]) is None
    assert (await _isi(klien, manajer, x["id"], 42_000)).status_code == 200
    meja = (await klien.get("/api/desks/me", headers=manajer)).json()
    assert _baris(meja, "retur_harga", x["id"]) == [] and _baris(meja, "retur_acc", x["id"])[0]["value"] == 1_680_000


async def test_keuangan_melihat_antreannya_dan_bisa_mengisi(klien, db, d, akun, sesi, gudang):
    pid = await barang(db)
    x = (await _retur(klien, gudang, d, pid, roll_ids=[await _roll(db, d, pid)])).json()
    k = await sesi(await akun("finance"))
    [r] = _baris((await klien.get("/api/finance/desk", headers=k)).json(), "retur_harga", x["id"])
    assert (r["value"], r["action"]) == (None, "Isi harga")
    assert (await _isi(klien, k, x["id"], 42_000)).status_code == 200
    assert _baris((await klien.get("/api/finance/desk", headers=k)).json(), "retur_harga", x["id"]) == []


async def test_kabar_giliran_mengisi_harga_lalu_menyetujui(klien, kepala_admin, db, d, gudang, akun):
    from services import turn_notification_service as tn
    pid = await barang(db)
    m = await akun("manager")
    x = (await _retur(klien, gudang, d, pid, roll_ids=[await _roll(db, d, pid)])).json()

    async def terbuka():
        return [n["title"] async for n in db.notifications.find({"recipient_user": m["id"], "action_id": f"purchase_returns:{x['id']}", "resolved_at": {"$exists": False}})]
    await tn.check_doc("purchase_returns", x["id"])
    await tn.check_doc("purchase_returns", x["id"])
    [judul] = await terbuka()
    assert "harga" in judul.lower(), judul
    assert (await _isi(klien, kepala_admin, x["id"], 42_000)).status_code == 200
    await tn.check_doc("purchase_returns", x["id"])
    [judul] = await terbuka()
    assert "Setujui" in judul, judul
