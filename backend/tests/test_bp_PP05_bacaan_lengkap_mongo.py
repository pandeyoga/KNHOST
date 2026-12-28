"""PP-05 di MongoDB ASLI: yang menghitung atau memutus membaca SEMUA barisnya, atau berhenti dengan pesan.

Yang hanya bisa dibuktikan di sini: arti `to_list(n)` di pembaca sungguhan (`batas_baca`), SPK barang datang 600 roll beserta SPK lama yang
terpotong 500 (diputus dua orang bersamaan), saldo antar-PT sesudah seribu transaksi lunas, dan antrean yang isinya lebih dari satu layar.
Fixture: dokumen ber-id `pp05_*` di `DB_NAME` milik server uji, dihapus lagi. Tidak untuk database nyata.
Jalankan: REACT_APP_BACKEND_URL=<server uji> DB_NAME=<basis datanya> python -m pytest -n 0 tests/test_bp_PP05_bacaan_lengkap_mongo.py
"""
import asyncio
import copy
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests

BELAKANG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BELAKANG)
from fastapi import HTTPException  # noqa: E402

import batas_baca  # noqa: E402
from db import db  # noqa: E402

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
PT = {"X-Entity-Id": "ent_ksc"}
PELAKU = {"id": "u_pp05", "name": "Uji PP-05", "role": "admin"}
KOLEKSI = ("inventory_rolls", "wms_tasks", "inspections", "interco_transactions", "purchase_orders", "contra_bons", "bank_statement_lines",
           "shipments", "special_orders", "vehicle_usage_logs", "pp05_angka", "inventory_movements", "warehouse_transfers")


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _sandi():
    return os.environ.get("KN_DEMO_PASS") or re.search(
        r"Login demo:.*?/\s*`([^`]+)`", open(os.path.join(os.path.dirname(BELAKANG), "AGENTS.md"), encoding="utf-8").read()).group(1)


def _masuk(email="admin@kainnusantara.id"):
    r = requests.post(f"{BASE}/auth/login", json={"email": email, "password": _sandi()}, timeout=60)
    assert r.status_code == 200, r.text
    return {**PT, "Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def admin():
    return _masuk()


async def _sapu():
    for k in KOLEKSI:
        await db[k].delete_many({"$or": [{"id": {"$regex": "^pp05_"}}, {"task_id": {"$regex": "^pp05_"}}, {"roll_id": {"$regex": "^pp05_"}}]})
    await db.interco_accounts.delete_many({"seller_entity_id": "pp05_a"})


@pytest.fixture(autouse=True)
def bersih():
    _run(_sapu())
    yield
    _run(_sapu())


# ─── Arti `to_list(n)` ─────────────────────────────────────────────────────────────────────────────────────────────
def test_tanpa_urutan_semua_berurutan_terpotong_berpenanda(monkeypatch):
    async def jalan():
        await db.pp05_angka.insert_many([{"id": f"pp05_{i}", "n": i} for i in range(1200)])
        assert len(await db.pp05_angka.find({}).to_list(500)) == 1200          # "semua", berapa pun perkiraannya
        assert len(await db.pp05_angka.find({"n": {"$lt": 40}}).to_list(20)) == 40
        assert len(await db.pp05_angka.find({}).limit(500).to_list(500)) == 500  # memang 500
        assert len({d["id"] for d in await db.pp05_angka.find({}).to_list(500)}) == 1200
        catatan = []
        tanda = batas_baca._catatan.set(catatan)
        try:
            assert len(await db.pp05_angka.find({}).sort("n", -1).to_list(500)) == 500
        finally:
            batas_baca._catatan.reset(tanda)
        assert catatan == ["500/1200"]
        k = db.pp05_angka.find({})   # perkiraan kecil, baris banyak: sisanya dikirim sekaligus, bukan 21 baris sekali jalan
        assert len(await k.to_list(20)) == 1200 and k.delegate._Cursor__batch_size == batas_baca.KIRIMAN
        monkeypatch.setattr(batas_baca, "PAGAR", 1000)
        with pytest.raises(HTTPException) as e:
            await db.pp05_angka.find({}).to_list(500)
        assert e.value.status_code == 422
    _run(jalan())


# ─── Barang datang ─────────────────────────────────────────────────────────────────────────────────────────────────
async def _barang_datang(n):
    from services import inspection_service as ins
    asal = await db.inventory_rolls.find_one({"owner_entity_id": "ent_ksc", "status": "available"}, {"_id": 0})
    tugas = {"id": "pp05_tugas", "flow_type": "inbound", "status": "qc_pending", "product_id": asal["product_id"], "warehouse_id": asal["warehouse_id"],
             "owner_entity_id": "ent_ksc", "entity_id": "ent_ksc", "quantity": n * 50.0, "unit": asal.get("unit"), "source_type": "manual"}
    rolls = []
    for i in range(n):
        r = copy.deepcopy(asal)
        for k in ("rfid_tag_id", "rfid_epc", "hold", "reserved_ref", "active_movement", "bin_id", "bin_code", "count_op", "inspection"):
            r.pop(k, None)
        r.update(id=f"pp05_roll_{i:04d}", roll_no=f"PP05-{i:04d}", status="quarantine", qc_task_id="pp05_tugas", length_initial=50.0,
                 length_remaining=50.0, length_reserved=0, status_history=[], grade="A")
        rolls.append(r)
    await db.wms_tasks.insert_one(dict(tugas))
    await db.inventory_rolls.insert_many(rolls)
    return await ins.ensure_for_qc_task(tugas, PELAKU), tugas


async def _periksa(ins_id, banyak):
    d = await db.inspections.find_one({"id": ins_id}, {"_id": 0, "lines": 1})
    kini = "2026-12-28T00:00:00+00:00"
    lines = [{**ln, "inspected_at": kini, "md_quality_at": kini, "decision": "terima"} if i < banyak and not ln.get("inspected_at") else ln
             for i, ln in enumerate(d["lines"])]
    await db.inspections.update_one({"id": ins_id}, {"$set": {"lines": lines, "status": "in_progress", "assigned_to": PELAKU["id"]}})


def test_spk_barang_datang_memuat_semua_roll():
    async def jalan():
        spk, _ = await _barang_datang(600)
        assert len({ln["roll_id"] for ln in spk["lines"]}) == 600
        assert spk["summary"]["lines"] == 600
    _run(jalan())


def test_spk_lama_yang_terpotong_tidak_meloloskan_roll_yang_tidak_pernah_dilihat(admin):
    async def siap():
        spk, _ = await _barang_datang(600)
        await db.inspections.update_one({"id": spk["id"]}, {"$set": {"lines": spk["lines"][:500]}})   # SPK yang lahir sebelum PP-05
        await _periksa(spk["id"], 500)
        return spk["id"]
    sid = _run(siap())
    tekan = lambda _: requests.post(f"{BASE}/inspections/{sid}/finish", json={"decision": "terima", "remark": "semua baik"}, headers=admin, timeout=120)  # noqa: E731
    with ThreadPoolExecutor(3) as ex:   # tiga orang menekan bersamaan: tidak satu pun meloloskan yang 100
        jawab = list(ex.map(tekan, range(3)))

    async def lihat():
        d = await db.inspections.find_one({"id": sid}, {"_id": 0, "lines.roll_id": 1, "status": 1})
        return d, await db.inventory_rolls.count_documents({"qc_task_id": "pp05_tugas", "status": "quarantine"})
    d, karantina = _run(lihat())
    ids = [ln["roll_id"] for ln in d["lines"]]
    assert len(ids) == len(set(ids)) == 600, "roll ditambahkan sekali saja"
    ditolak = [j for j in jawab if j.status_code == 400 and "belum pernah ada di SPK" in j.text]
    assert ditolak, [j.text[:200] for j in jawab]
    if karantina == 600:   # ketiganya ditolak lebih dulu → sesudah rollnya tampil, keputusannya berlaku untuk semua
        assert tekan(0).status_code == 200
    d, karantina = _run(lihat())
    assert d["status"] == "done" and karantina == 0


def test_kiriman_kedua_ikut_ke_spk_yang_terbuka():
    async def jalan():
        from services import inspection_service as ins
        spk, tugas = await _barang_datang(3)
        r = await db.inventory_rolls.find_one({"id": "pp05_roll_0000"}, {"_id": 0})
        await db.inventory_rolls.insert_one({**r, "id": "pp05_roll_9999", "roll_no": "PP05-9999"})
        lagi = await ins.ensure_for_qc_task(tugas, PELAKU)
        assert lagi["id"] == spk["id"] and len(lagi["lines"]) == 4
        assert len((await ins.ensure_for_qc_task(tugas, PELAKU))["lines"]) == 4   # diulang: tidak bertambah
    _run(jalan())


# ─── Uang dan putusan ──────────────────────────────────────────────────────────────────────────────────────────────
def test_saldo_antar_pt_sesudah_seribu_transaksi_lunas():
    async def jalan():
        from services import interco_service as ics
        dok = lambda i, st, nilai: {"id": f"pp05_ic_{i}", "pair_id": f"pp05_p{i}", "role": "seller", "seller_entity_id": "pp05_a", "buyer_entity_id": "pp05_b",  # noqa: E731
                                    "entity_id": "pp05_a", "status": st, "grand_total": nilai, "settled_amount": nilai if st == "settled" else 0,
                                    "created_at": f"2026-01-01T00:00:{i % 60:02d}"}
        await db.interco_transactions.insert_many([dok(i, "settled", 1000.0) for i in range(1200)] + [dok(5000, "invoiced", 3108000.0)])
        await ics._update_account_balance("pp05_a", "pp05_b")   # noqa: SLF001
        akun = await db.interco_accounts.find_one({"seller_entity_id": "pp05_a", "role": "receivable"}, {"_id": 0})
        assert akun["outstanding"] == 3108000.0 and akun["open_count"] == 1
    _run(jalan())


def test_po_menunggu_yang_lama_tampil_di_persetujuan_dan_kotak_kerja(admin):
    async def siap():
        asal = await db.purchase_orders.find_one({"entity_id": "ent_ksc", "po_type": {"$ne": "blanket"}}, {"_id": 0})
        buat = lambda i, st, at: {**copy.deepcopy(asal), "id": f"pp05_po_{i}", "po_number": f"PP05-PO-{i:04d}", "status": st, "created_at": at, "updated_at": at}  # noqa: E731
        await db.purchase_orders.insert_many([buat(0, "waiting_approval", "2020-01-01T00:00:00+00:00")]
                                             + [buat(i, "completed", f"2026-12-27T00:00:00.{i:06d}+00:00") for i in range(1, 321)]
                                             + [buat(i, "waiting_approval", f"2026-12-26T00:00:00.{i:06d}+00:00") for i in range(321, 441)])
    _run(siap())
    ambil = lambda **p: requests.get(f"{BASE}/purchase-orders", params=p, headers=admin, timeout=60)  # noqa: E731
    semua = ambil()
    assert len(semua.json()) == 300 and semua.headers["X-Data-Terpotong"].startswith("300/")   # riwayat: 300 dari M, disebut
    tunggu = ambil(status="waiting_approval")
    assert "pp05_po_0" in {p["id"] for p in tunggu.json()} and "X-Data-Terpotong" not in tunggu.headers
    ringkas = ambil(ringkas=1).json()
    assert {f"pp05_po_{i}" for i in range(441)} <= {p["id"] for p in ringkas} and "items" not in ringkas[0]

    async def meja():
        from services import role_desk_service as rds
        rows = await rds._find("purchase_orders", {"entity_id": "ent_ksc", "status": "waiting_approval"})   # noqa: SLF001
        return [r["id"] for r in rows]
    ids = _run(meja())
    assert len(ids) >= 121 and ids[0] == "pp05_po_0"   # yang paling lama menunggu di atas


def test_kontrabon_lama_ditawarkan_saat_mencocokkan_mutasi():
    async def jalan():
        from services import contra_bon_service as cbs
        cb = lambda i, st, nilai: {"id": f"pp05_cb_{i}", "number": f"PP05-CB-{i}", "entity_id": "ent_ksc", "supplier_name": "Pemasok", "status": st,  # noqa: E731
                                   "created_at": "2020-01-01" if i == 0 else f"2026-12-{1 + i % 27:02d}", "payments": [], "deductions": [],
                                   "bills": [{"bill_id": f"pp05_b{i}", "bill_number": f"B{i}", "outstanding_at_pick": nilai, "amount": nilai, "applied_amount": nilai}]}
        await db.contra_bons.insert_many([cb(0, "approved", 777123.0)] + [cb(i, "paid", 5.0) for i in range(1, 320)])
        await db.bank_statement_lines.insert_one({"id": "pp05_mut", "entity_id": "ent_ksc", "amount": 777123.0, "direction": "out"})
        hasil = await cbs.bank_line_candidates("pp05_mut", ["ent_ksc"], limit=1000)
        assert "pp05_cb_0" in {c["id"] for c in hasil["candidates"]}
    _run(jalan())


def test_surat_jalan_paling_lama_bisa_dicari_dan_dipilih(admin):
    async def siap():
        await db.shipments.insert_many([{"id": f"pp05_sj_{i}", "shipment_no": f"PP05-SJ-{i:04d}", "entity_id": "ent_ksc", "status": "dispatched", "order_number": f"PP05-SO-{i}",
                                         "warehouse_id": "pp05_wh", "created_at": f"2020-01-01T00:00:00.{i:06d}", "product_name": "Kain"} for i in range(700)])
    _run(siap())
    ambil = lambda **p: requests.get(f"{BASE}/logistics/shipments/unassigned", params=p, headers=admin, timeout=60).json()  # noqa: E731
    d = ambil(page=1, page_size=50, q="PP05-SJ-0000")
    assert d["total"] == 1 and d["items"][0]["id"] == "pp05_sj_0"
    d = ambil(page=1, page_size=50, q="PP05-SJ-")
    assert d["total"] == 700 and d["has_more"] and len(d["items"]) == 50
    assert ambil(page=1, page_size=5, sertakan="pp05_sj_0")["items"][0]["id"] == "pp05_sj_0"
    assert len({r["id"] for r in ambil() if r["id"].startswith("pp05_")}) == 700


def test_pesanan_khusus_dan_catatan_kendaraan_berhalaman(admin):
    async def siap():
        await db.special_orders.insert_many([{"id": f"pp05_od_{i}", "number": f"PP05-OD-{i:04d}", "entity_id": "ent_ksc", "customer_name": "Toko PP05", "status": "draft",
                                              "items": [], "created_at": f"2020-01-01T00:00:00.{i:06d}"} for i in range(520)])
        await db.vehicle_usage_logs.insert_many([{"id": f"pp05_v_{i}", "number": f"PP05-V-{i}", "entity_id": "ent_ksc", "no_polisi": "B PP05", "total": 10.0,
                                                  "jarak_tempuh": 1.0, "tanggal": "2019-01-05" if i < 50 else "2026-12-01"} for i in range(2100)])
    _run(siap())
    d = requests.get(f"{BASE}/special-orders", params={"page": 1, "page_size": 20, "q": "PP05-OD-0000"}, headers=admin, timeout=60).json()
    assert d["total"] == 1 and d["items"][0]["id"] == "pp05_od_0" and d["by_status"]["draft"]["count"] >= 520
    rek = requests.get(f"{BASE}/vehicle-usage-logs/summary", params={"plat": "B PP05", "bulan": "2019-01"}, headers=admin, timeout=60).json()
    assert rek["count"] == 50 and rek["grand_total"] == 500.0 and rek["per_vehicle"][0]["jarak"] == 50.0
    assert "2019-01" in rek["pilihan"]["bulan"] and "B PP05" in rek["pilihan"]["plat"]
    lst = requests.get(f"{BASE}/vehicle-usage-logs", params={"plat": "B PP05", "page": 1, "page_size": 20}, headers=admin, timeout=60).json()
    assert lst["total"] == 2100 and len(lst["items"]) == 20


def test_koreksi_harga_menawarkan_semua_pesanan_terbuka():
    async def jalan():
        from services import config_impact_service as cis
        p = await db.products.find_one({}, {"_id": 0, "id": 1})
        so = lambda i, st, at: {"id": f"pp05_so_{i}", "number": f"PP05-SO-{i}", "entity_id": "pp05_pt", "status": st, "created_at": at, "total_amount": 100.0,  # noqa: E731
                                "items": [{"product_id": p["id"], "price": 10.0, "quantity": 10}]}
        try:
            await db.sales_orders.insert_many([so(0, "approved", "2020-01-01")] + [so(i, "done" if i % 3 else "cancelled", f"2026-12-{1 + i % 27:02d}") for i in range(1, 560)])
            d = await cis.preview(p["id"], 12.0, entity_id="pp05_pt")
        finally:
            await db.sales_orders.delete_many({"id": {"$regex": "^pp05_"}})
        assert [x["doc_id"] for x in d["editable_documents"]] == ["pp05_so_0"]
        r = d["summary"]
        assert (r["closed_count"], r["closed_shown"], len(d["locked_documents"])) == (559, 100, 100)
        assert (r["locked_count"], r["note_count"], r["locked_delta_total"]) == (559, 373, 559 * 20.0)   # atas semuanya; yang batal tidak perlu nota
    _run(jalan())


def test_tanya_kn_menghitung_dan_mengurutkan_semua_baris():
    async def jalan():
        from types import SimpleNamespace
        from services import ai_tools
        user = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
        ctx = SimpleNamespace(active_entity_id="ent_ksc", allowed_entity_ids=["ent_ksc"], view_all=False, user=user, warehouse_ids=None,
                              is_cross_entity=False, can_view_combined=False)
        q = {"entity_id": "ent_ksc", "status": {"$in": ["confirmed", "approved", "reserved", "waiting_stock", "partially_shipped"]}}
        from services.definisi_penjualan import nilai_pesanan
        nilai = [nilai_pesanan(o) async for o in db.sales_orders.find(q, {"_id": 0})]
        n = len(nilai)
        r = await ai_tools.list_records({"record_type": "open_orders", "limit": 3, "sort": {"by": "net_sales", "direction": "desc"}}, user, ctx)
        assert n > 3 and r["row_count"] == n and len(r["rows"]) == 3 and r["truncated"]
        assert any(f"3 dari {n}" in w for w in r["warnings"])
        assert [x["net_sales"] for x in r["rows"]] == sorted(nilai, reverse=True)[:3]   # tiga terbesar dari semuanya, bukan dari 20 terbaru
    _run(jalan())


def test_laporan_mutasi_per_lot_memakai_lot_semua_roll(admin):
    """Mutasi lama yang tidak menyebut lot ikut lot rollnya; dulu hanya 2.000 roll pertama, sisanya menjadi baris "tanpa lot" yang selisih."""
    async def siap():
        await db.inventory_rolls.insert_many([{"id": f"pp05_roll_{i}", "roll_no": f"PP05-{i}", "product_id": "pp05_prod", "warehouse_id": "pp05_wh", "owner_entity_id": "ent_ksc",
                                               "lot": "PP05-LOT", "status": "available", "length_remaining": 1.0, "length_initial": 1.0, "unit": "yard"} for i in range(2500)])
        await db.inventory_movements.insert_many([{"id": f"pp05_m_{i}", "roll_id": f"pp05_roll_{i}", "product_id": "pp05_prod", "warehouse_id": "pp05_wh", "owner_entity_id": "ent_ksc",
                                                   "movement_type": "receipt", "quantity": 1.0, "unit": "yard", "timestamp": "2026-12-02T03:00:00+00:00", "created_at": "2026-12-02T03:00:00+00:00"}
                                                  for i in range(2500)])
    _run(siap())
    for lot in ("", "PP05-LOT"):
        d = requests.get(f"{BASE}/inventory/movement-report/summary", params={"product_id": "pp05_prod", "per": "lot", "lot": lot, "dari": "2026-12-01", "sampai": "2026-12-31"},
                         headers=admin, timeout=120).json()
        assert [(r["lot"], r["masuk"]) for r in d["rows"]] == [("PP05-LOT", 2500.0)], lot


def test_transfer_dan_roll_belum_bertag_untuk_hp(admin):
    """HP memuat yang belum tuntas terpisah dari yang selesai; roll belum bertag dicari di semuanya, bukan di yang sudah termuat."""
    async def siap():
        await db.warehouse_transfers.insert_many([{"id": f"pp05_t_{i}", "code": f"PP05-T-{i}", "entity_id": "ent_ksc", "status": "dispatched" if i == 0 else "received", "items": [],
                                                   "source_warehouse_id": "wh_jakarta", "dest_warehouse_id": "wh_jakarta", "created_at": f"20{10 if i == 0 else 30}-01-01T00:00:00"} for i in range(250)])
        await db.inventory_rolls.insert_many([{"id": f"pp05_roll_{i}", "roll_no": f"PP05-{i:04d}", "product_id": "pp05_prod", "warehouse_id": "wh_jakarta", "owner_entity_id": "ent_ksc",
                                               "status": "available", "length_remaining": 1.0, "unit": "yard", "created_at": f"2010-01-01T00:00:00.{i:06d}"} for i in range(700)])
    _run(siap())
    r = requests.get(f"{BASE}/transfers", params={"kelompok": "aktif", "limit": 500}, headers=admin, timeout=60)
    assert "pp05_t_0" in {t["id"] for t in r.json()} and all(t["status"] != "received" for t in r.json())
    r = requests.get(f"{BASE}/transfers", params={"kelompok": "selesai", "limit": 60}, headers=admin, timeout=60)
    assert len(r.json()) == 60 and int(r.headers["X-Total-Count"]) >= 249
    d = requests.get(f"{BASE}/rfid/untagged-rolls", params={"limit": 30, "q": "PP05-0699"}, headers=admin, timeout=60).json()
    assert d["total"] == 1 and d["rolls"][0]["id"] == "pp05_roll_699"
    d = requests.get(f"{BASE}/rfid/untagged-rolls", params={"limit": 30, "q": "PP05-"}, headers=admin, timeout=60).json()
    assert d["total"] == 700 and len(d["rolls"]) == 30


def test_halaman_bernilai_sama_tidak_menghilangkan_baris(admin):
    """Enam perjalanan sehari, impor transaksi pada detik yang sama, dan mutasi bertanggal sama: tiap baris tampil tepat sekali di seluruh halaman."""
    async def siap():
        await db.vehicle_usage_logs.insert_many([{"id": f"pp05_v_{i}", "number": f"PP05-V-{i}", "entity_id": "ent_ksc", "no_polisi": "B PP05", "total": 10.0, "jarak_tempuh": 1.0,
                                                  "tanggal": f"2019-02-{1 + i // 6 % 28:02d}"} for i in range(400)])
        await db.interco_transactions.insert_many([{"id": f"pp05_i_{i}", "number": f"PP05-IC-{i}", "entity_id": "ent_ksc", "role": "seller", "status": "draft", "seller_entity_id": "ent_ksc",
                                                    "buyer_entity_id": "pp05_b", "created_at": f"2019-01-0{1 + i % 3}T00:00:00+00:00", "items": []} for i in range(300)])
        await db.inventory_rolls.insert_many([{"id": f"pp05_roll_{i}", "roll_no": f"PP05-{i:04d}", "product_id": "pp05_prod", "warehouse_id": "wh_jakarta", "owner_entity_id": "ent_ksc",
                                               "status": "available", "length_remaining": 1.0, "unit": "yard", "created_at": "2010-01-01T00:00:00"} for i in range(300)])
    _run(siap())
    for alamat, saring, semua in (("vehicle-usage-logs", {"plat": "B PP05"}, 400), ("interco/transactions", {"q": "PP05-IC-"}, 300), ("inventory/rolls", {"product_id": "pp05_prod"}, 300)):
        for ukuran in (20, 50):
            ids, n = [], 1
            while True:
                d = requests.get(f"{BASE}/{alamat}", params={**saring, "page": n, "page_size": ukuran}, headers=admin, timeout=60).json()
                ids += [x["id"] for x in d["items"]]
                n += 1
                if not d["has_more"]:
                    break
            assert (len(ids), len(set(ids)), d["total"]) == (semua, semua, semua), (alamat, ukuran)
    ids = []
    while len(ids) < 300:
        r = requests.get(f"{BASE}/rfid/untagged-rolls", params={"q": "PP05-", "limit": 40, "skip": len(ids)}, headers=admin, timeout=60).json()["rolls"]
        ids += [x["id"] for x in r]
        assert r
    assert len(set(ids)) == 300

