"""STOK-1, sesudah tinjauan — dunia yang sama dengan `test_STOK1_satu_dunia.py`: kabar stok menipis, unduhan per gudang, yang dilihat tiap orang, nomor roll."""
from core_utils import now_iso
from test_STOK1_satu_dunia import KSC, baca, d, isi, semua_roll, uid  # noqa: F401 — `d` = dunianya


# ── kabar stok menipis ────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_barang_berkode_bs_tidak_pernah_dikabarkan_menipis(klien, db, d):
    """Barang BS datang dari sortiran, tidak dibeli lagi: bukan stok menipis dan bukan saran beli, walau rollnya tidak ikut Tersedia."""
    from services import notification_service as ns, titik_pesan as tp
    bs = await d.barang(f"Katun Sortiran {uid('b')}", grade="BS", reorder_point=500)
    biasa = await d.barang(f"Katun Biasa {uid('b')}", reorder_point=500)
    await d.roll(bs, 2, grade="BS")
    await d.saldo(bs)
    menipis = {p["id"] for p, *_ in await ns._barang_menipis(100.0)}
    assert biasa in menipis and bs not in menipis
    assert tp.berlaku(await db.products.find_one({"id": bs}), (300, 500)) == (0.0, 0.0)
    saran = (await baca(klien, d.h["manajer"], "/purchase-requisitions/reorder-suggestions", entity_id=KSC))["items"]
    assert biasa in {r["product_id"] for r in saran} and bs not in {r["product_id"] for r in saran}


# ── unduhan Saldo Stok per Gudang ─────────────────────────────────────────────────────────────────────────────────────────
async def test_unduhan_memuat_yang_baru_di_jalan_dan_akan_datang(klien, db, d):
    """Barang yang di gudang tujuannya belum pernah ada: belum punya baris saldo di sana, tetapi tetap tertulis. Jumlah unduhan = jumlah di layar."""
    nama = f"Baru Datang {uid('u')}"
    jalan, po, lepas = [await d.barang(f"{nama} {x}") for x in ("jalan", "po", "lepas")]
    tid = uid("trf")
    await db.warehouse_transfers.insert_one({"id": tid, "code": tid, "status": "in_transit", "transfer_kind": "intra_entity", "source_warehouse_id": d.jakarta,
                                             "dest_warehouse_id": d.woven, "items": [], "created_at": now_iso()})
    await d.roll(jalan, 10, "in_transit_transfer", wh=d.jakarta, transfer_ref={"type": "wh_transfer", "id": tid})
    await d.saldo(jalan)
    for pid, wh in ((po, d.woven), (lepas, "")):
        await db.purchase_orders.insert_one({"id": uid("po"), "po_number": uid("PO"), "status": "sent", "entity_id": KSC, "warehouse_id": wh,
                                             "items": [{"line_no": 1, "product_id": pid, "quantity": 400, "quantity_base": 400, "received_qty": 0, "unit": "yard"}], "created_at": now_iso()})
    r = await klien.post("/api/export-center/preview", headers=d.h["manajer"], json={"dataset": "inventory_balances", "search": nama, "limit": 50,
                         "columns": ["product_id", "warehouse_id", "in_transit_rolls", "incoming_qty", "atp_qty", "siap_dijanjikan_barang"]})
    assert r.status_code == 200, r.text
    baris = {(x["product_id"], x["warehouse_id"] or ""): x for x in r.json()["rows"]}
    assert baris[(jalan, d.woven)]["in_transit_rolls"] == 10 and baris[(jalan, d.woven)]["atp_qty"] == 500
    assert baris[(po, d.woven)]["incoming_qty"] == baris[(lepas, "")]["incoming_qty"] == baris[(lepas, "")]["atp_qty"] == 400
    for pid in (jalan, po, lepas):
        layar = await baca(klien, d.h["manajer"], f"/stock/figures/{pid}")
        milik = [x for (p, _), x in baris.items() if p == pid]
        assert sum(x["in_transit_rolls"] or 0 for x in milik) == layar["kartu"]["di_jalan"]["rolls"] and sum(x["incoming_qty"] or 0 for x in milik) == layar["kartu"]["akan_datang"]["qty"]
        assert {x["siap_dijanjikan_barang"] for x in milik} == {layar["siap"]["qty"]}


# ── yang dilihat tiap orang ───────────────────────────────────────────────────────────────────────────────────────────────
async def test_alamat_tanpa_pemakai_ditutup(klien, d):
    for alamat in ("/pegging/rolls", "/inventory/movements"):
        for siapa in ("sales", "manajer"):
            r = await klien.get(f"/api{alamat}", headers=d.h[siapa])
            assert r.status_code == 410 and "sudah ditutup" in r.text, (alamat, siapa)


async def test_isi_per_gudang_hanya_bagi_yang_melihat_rak(klien, d):
    for alamat in ("/inventory/stock-card", "/inventory/movement-report/rows", "/inventory/movement-report/summary", "/inventory/movement-report/check",
                   "/inventory/balances", "/inventory/roll-groups"):
        kode = [(await klien.get(f"/api{alamat}", headers=d.h[siapa], params={"product_id": d.p})).status_code for siapa in ("sales", "manajer")]
        assert kode == [403, 200], alamat


async def test_papan_sales_tanpa_nama_gudang(klien, d):
    for p in ({"product_id": d.p}, {"page": 1, "page_size": 50}, {}):
        r = await klien.get("/api/inventory/status-board", headers=d.h["sales"], params=p)
        assert r.status_code == 200 and "Gudang Woven" not in r.text and d.woven not in r.text and d.jakarta not in r.text


async def test_saringan_roll_tidak_menjawab_yang_disembunyikan(klien, d):
    """Barisnya sudah menyembunyikan sebabnya, jadi saringannya juga. Yang dipegang orang lain satu keadaan saja: sudah dipesan."""
    from services.keadaan_roll import SEBAB
    p = {"scope": "stok", "product_id": d.p, "page": 1, "page_size": 200}
    for sebab in SEBAB:
        assert (await klien.get("/api/inventory/rolls", headers=d.h["sales"], params={**p, "keadaan": sebab})).status_code == 400, sebab
        assert (await klien.get("/api/inventory/rolls", headers=d.h["manajer"], params={**p, "keadaan": sebab})).status_code == 200
    satu = [{r["id"] for r in await semua_roll(klien, d.h["sales"], d.p, keadaan=k)} for k in ("dipesan", "keep", "disisihkan")]
    assert satu[0] == satu[1] == satu[2] and len(satu[0]) == 6 + 4 + 2
    assert {r["keadaan"] for r in await semua_roll(klien, d.h["manajer"], d.p, keadaan="keep")} == {"keep"}
    # menebak gudang satu roll lewat saringannya
    semua = {r["id"] for r in await semua_roll(klien, d.h["sales"], d.p)}
    assert {r["id"] for r in await semua_roll(klien, d.h["sales"], d.p, warehouse_id=d.jakarta)} == semua
    assert len(await semua_roll(klien, d.h["manajer"], d.p, warehouse_id=d.jakarta)) < len(await semua_roll(klien, d.h["manajer"], d.p))


# ── mencari nomor roll ────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_nomor_roll_yang_lengkap_menunjuk_rollnya(klien, d):
    r = (await semua_roll(klien, d.h["manajer"], d.p))[0]
    for siapa in ("manajer", "sales"):
        j = await baca(klien, d.h[siapa], "/inventory/status-board", page=1, page_size=25, q=f" {r['roll_no'].lower()} ")
        assert [x["product_id"] for x in j["items"]] == [d.p] and j["roll"] == {"id": r["id"], "roll_no": r["roll_no"], "product_id": d.p}
        ada = await semua_roll(klien, d.h[siapa], d.p, q=r["roll_no"])
        assert [x["id"] for x in ada] == [r["id"]]
    assert not (await baca(klien, d.h["manajer"], "/inventory/status-board", page=1, page_size=25, q=r["roll_no"][:-1])).get("roll")      # baru sebagian nomornya


async def test_ditunggu_pesanan_yang_gudangnya_belum_ditentukan(klien, db, d):
    """Papan yang disaring ke gudang: pesanan tanpa gudang tidak mengurangi gudang itu, tetapi tetap disebut."""
    pid = await d.barang(f"Tunggu Lepas {uid('t')}")
    await d.roll(pid, 2)
    await d.saldo(pid)
    await db.sales_orders.insert_one({"id": uid("so"), "number": uid("SO"), "entity_id": KSC, "status": "waiting_stock", "has_backorder": True, "created_at": now_iso(),
                                      "items": [{"product_id": pid, "quantity": 300, "unit": "yard"}], "backorders": [{"product_id": pid, "backorder_qty": 300, "status": "open"}]})
    r, = await baca(klien, d.h["gudang"], "/inventory/status-board", product_id=pid)
    assert r["siap"]["tanpa_gudang"]["menunggu"]["qty"] > 0 and r["siap"]["tanpa_gudang"]["menunggu"]["rolls"] > 0


async def test_kabar_gudang_membuka_layar_pekerjaannya(klien, db, d):
    """"Siapkan barang" membuka Barang Keluar, penerimaan membuka Barang Masuk; juga kabar yang tersimpan sebelum tautannya dibetulkan."""
    from services import turn_notification_service as tns
    from services.lingkup_gudang import LAYAR_KABAR
    from services.notification_doc_ref import attach_doc_refs
    for status in ("confirmed", "picked", "partially_shipped"):
        assert tns.TURN_MAP["sales_orders"][status]["link"] == "wms-outbound"
    assert {tns.TURN_MAP["purchase_orders"][s]["link"] for s in ("pending", "receiving")} == {"goods-receipts"}
    assert {"wms-outbound", "goods-receipts"} <= set(LAYAR_KABAR), "petugas gudang tetap menerimanya untuk PT mana pun"
    lama = await attach_doc_refs([{"type": "turn", "link": "operations", "ref": "turn:sales_orders:so_1:confirmed#u1"}, {"type": "turn", "link": "operations", "ref": "turn:purchase_orders:po_1:pending"},
                                  {"type": "printer_stuck", "link": "operations", "ref": "printer_stuck:wh_1"}])
    assert [n["link"] for n in lama] == ["wms-outbound", "goods-receipts", "operations"]
