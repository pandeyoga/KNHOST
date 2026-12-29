"""PP-18 — opname membetulkan roll yang benar: yang dikurangi roll yang tidak ada, bukan roll yang paling lama.

Hitungan tangan: roll 50 m, modal 10.000 per meter. Hilang satu roll = rugi 500.000; diukur 48 = rugi 20.000.
Proses mati dan dua proses server di MongoDB asli: `scripts/uji_mati/opname.py` dan `scripts/uji_mati/pemegang_roll.py balap opname`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso
from pembantu_opname_lama import sesi_barang
from tests_mem.pembantu_kirim import uid

pytestmark = pytest.mark.anyio
KSC, MODAL = "ent_ksc", 10000.0
SETUJU = {"reason": "hasil hitung diperiksa"}


@pytest.fixture(scope="module")
async def h(klien, akun, sesi):
    return {"petugas": await sesi(await akun("warehouse", entitas=(KSC,))), "kepala": await sesi(await akun("warehouse_admin", entitas=(KSC,))),
            "lain": await sesi(await akun("warehouse", entitas=(KSC,)))}


@pytest.fixture
async def g(db):
    """Satu gudang dua rak, satu barang, tiga roll 50 m: A paling lama, lalu B, lalu C."""
    from services.roll_service import rebuild_balance
    t = uid("")[-6:]
    d = {"wh": f"wh_{t}", "R1": f"b1_{t}", "R2": f"b2_{t}", "pid": f"prd_{t}", "t": t}
    await db.warehouses.insert_one({"id": d["wh"], "name": f"Gudang {t}", "code": f"G{t}", "active": True, "sharing_mode": "shared", "entity_ids": [], "city": "Bandung",
                                    "zones": [{"id": f"z_{t}", "name": "Zona", "racks": [{"id": f"r_{t}", "name": "Rak", "levels": [{"id": f"l_{t}", "name": "1", "bins": [
                                        {"id": d["R1"], "code": "R-01"}, {"id": d["R2"], "code": "R-02"}]}]}]}]})
    await db.products.insert_one({"id": d["pid"], "sku": f"SKU-{t}", "name": f"Kain {t}", "base_unit": "meter", "unit": "meter", "harga_pokok": MODAL,
                                  "price": 25000, "active": True, "status": "active"})
    for n in "ABC":
        await db.inventory_rolls.insert_one({
            "id": f"r{n}_{t}", "roll_no": f"{t}-{n}", "product_id": d["pid"], "lot": "L1", "owner_entity_id": KSC, "entity_id": KSC, "warehouse_id": d["wh"], "bin_id": d["R1"],
            "status": "available", "length_initial": 50.0, "length_remaining": 50.0, "length_reserved": 0.0, "unit": "meter", "unit_cost": MODAL, "base_unit_cost": MODAL,
            "created_at": f"2026-01-0{'ABC'.index(n) + 1}T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"})
    await rebuild_balance(d["pid"], d["wh"], KSC)
    return d


async def ok(r):
    assert r.status_code == 200, r.text[:500]
    return r.json()


def url(sid: str, aksi: str = "") -> str:
    return f"/api/cycle-count/sessions/{sid}" + (f"/{aksi}" if aksi else "")


async def mulai(klien, h, g) -> str:
    sid = (await ok(await klien.post("/api/cycle-count/sessions", headers=h["petugas"], json={"warehouse_id": g["wh"], "name": f"Opname {g['t']}"})))["id"]
    await ok(await klien.post(url(sid, "roll-scope"), headers=h["petugas"], json={"node_id": ""}))
    return sid


async def pindai(klien, h, g, sid, n: str, ukur=None, rak=None, siapa="petugas", **k):
    return await ok(await klien.post(url(sid, "roll-scans"), headers={**h[siapa], **k.pop("kepala", {})}, json={
        "code": f"{g['t']}-{n}", "bin_id": g["R1"] if rak is None else rak, "measured_qty": ukur, **k}))


async def cari(klien, h, sid, *ids, note="", kode=200):
    r = await klien.post(url(sid, "roll-missing-recount"), headers=h["petugas"], json={"roll_ids": list(ids), "note": note})
    assert r.status_code == kode, r.text[:300]
    return r.json()


async def putus(klien, h, sid):
    await ok(await klien.post(url(sid, "submit"), headers=h["petugas"], json={}))
    return await ok(await klien.post(url(sid, "approve"), headers=h["kepala"], json=SETUJU))


async def rol(db, g, n: str) -> dict:
    return await db.inventory_rolls.find_one({"id": f"r{n}_{g['t']}"}, {"_id": 0})


async def jurnal(db, g) -> list:
    return [j async for j in db.journal_entries.find({"source_type": "cycle_count_variance", "source_id": {"$regex": g["t"]}, "status": {"$ne": "void"}}, {"_id": 0})]


async def cocok_buku(db, g, turun: float) -> None:
    """Jumlah roll = saldo = mutasi; nilai yang keluar = jurnalnya."""
    fisik = sum([r["length_remaining"] async for r in db.inventory_rolls.find({"product_id": g["pid"], "status": {"$nin": ["consumed", "delivered"]}})])
    saldo = await db.inventory_balances.find_one({"product_id": g["pid"], "warehouse_id": g["wh"], "owner_entity_id": KSC})
    mut = sum([m["quantity"] async for m in db.inventory_movements.find({"product_id": g["pid"]})])
    js = await jurnal(db, g)
    assert (fisik, saldo["on_hand_qty"], round(mut, 2)) == (150 - turun, 150 - turun, -turun)
    assert sum(x["credit"] for j in js for x in j["lines"] if x["account_code"].startswith("1-1300")) == turun * MODAL


# ── A03 ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_yang_habis_adalah_roll_yang_tidak_ada(klien, db, h, g):
    """PG-311 — roll terbaru (C) yang hilang. Dulu opname per barang menghabiskan A, roll paling lama yang masih ada di rak."""
    sid = await mulai(klien, h, g)
    for n in "AB":
        await pindai(klien, h, g, sid, n)
    await cari(klien, h, sid, f"rC_{g['t']}")
    assert (await putus(klien, h, sid))["status"] == "approved"
    assert [((await rol(db, g, n))["status"], (await rol(db, g, n))["length_remaining"]) for n in "ABC"] == [("available", 50), ("available", 50), ("consumed", 0)]
    await cocok_buku(db, g, 50)


async def test_opname_per_barang_ditutup_dan_dilanjutkan_per_roll(klien, db, h, g):
    sid = await sesi_barang(klien, h["petugas"], g["wh"], g["pid"], {KSC: 100})
    r = await klien.post(url(sid, "approve"), headers=h["kepala"], json=SETUJU)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "OPNAME_PER_BARANG_DITUTUP" and "Hitung ulang" in r.text, r.text
    assert [(await rol(db, g, n))["length_remaining"] for n in "ABC"] == [50, 50, 50] and not await jurnal(db, g)
    await ok(await klien.post(url(sid, "reopen"), headers=h["kepala"], json={}))
    assert (await klien.post(url(sid, "submit"), headers=h["petugas"], json={})).status_code == 409
    await ok(await klien.post(url(sid, "roll-scope"), headers=h["petugas"], json={"node_id": ""}))
    s = await db.cycle_count_sessions.find_one({"id": sid})
    assert s["items"] == [] and [i["actual_qty"] for i in s["items_lama"]] == [100], "hitungan lamanya tetap sebagai catatan (PG-347)"
    for n in "AB":
        await pindai(klien, h, g, sid, n)
    await cari(klien, h, sid, f"rC_{g['t']}")
    await putus(klien, h, sid)
    await cocok_buku(db, g, 50)


# ── roll yang dipegang dokumen lain ───────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("cara,ukur,berubah", [("utuh", 40, False), ("utuh", 0, False), ("sebagian", 5, False), ("sebagian", 30, True), ("sisihan", 40, True)])
async def test_ukuran_roll_pesanan_tidak_berubah_diam_diam(klien, db, h, g, akun, cara, ukur, berubah):
    """PG-312, 915 — jumlah yang dijanjikan ke pesanan tidak dikurangi di belakangnya; salesnya tahu sebelum barangnya dimuat."""
    sales, rid = await akun("sales", entitas=(KSC,)), f"rA_{g['t']}"
    so = {"id": uid("so"), "number": f"KSC/SO-{g['t']}", "status": "reserved", "entity_id": KSC, "sales_id": sales["id"], "customer_id": "cus_x", "customer_name": "Toko Sinar"}
    await db.sales_orders.insert_one(dict(so))
    ref = {"type": "sales_order", "id": so["id"], "number": so["number"]}
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"utuh": {"status": "reserved", "reserved_ref": ref},
                                                               "sebagian": {"length_reserved": 10.0, "length_reservations": [{"id": "x1", "qty": 10.0, "ref": ref}]},
                                                               "sisihan": {"earmarked_for": {"type": "customer", "id": "cus_x", "name": "Toko Sinar"}}}[cara]})
    sid = await mulai(klien, h, g)
    await pindai(klien, h, g, sid, "A", ukur)
    await ok(await klien.post(url(sid, "submit"), headers=h["petugas"], json={}))
    await ok(await klien.post(url(sid, "approve"), headers=h["kepala"], json=SETUJU))
    s = await db.cycle_count_sessions.find_one({"id": sid})
    adj, kini = s["roll_count"]["scans"][0]["adjustment"], await rol(db, g, "A")
    kabar = [n async for n in db.notifications.find({"ref": {"$regex": f"^opname_roll:{so['id']}"}}, {"_id": 0})]
    if berubah:
        assert (adj["status"], kini["length_remaining"], len(await jurnal(db, g)), kabar) == ("applied", ukur, 1, [])
        return
    assert (adj["status"], kini["length_remaining"], await jurnal(db, g)) == ("exception", 50, []) and so["number"] in adj["message"], adj
    assert s["status"] == "approved_with_exceptions" and len(kabar) == 1 and f"diukur {ukur}" in kabar[0]["body"] and kabar[0]["recipient_user"] == sales["id"], kabar


async def test_kain_di_bengkel_tidak_ditagih_di_gudangnya(klien, db, h, g):
    """PG-313 — dulu ditagih harus ada, lalu dibukukan hilang padahal sedang di mitra perbaikan."""
    await db.inventory_rolls.update_one({"id": f"rB_{g['t']}"}, {"$set": {"status": "wip", "repair_open": "rpr_x"}})
    sid = await mulai(klien, h, g)
    rek = await ok(await klien.get(url(sid, "roll-reconcile"), headers=h["petugas"]))
    assert {m["roll_id"][:2] for m in rek["missing"]} == {"rA", "rC"} and rek["di_bengkel"] == 1
    j = await pindai(klien, h, g, sid, "B")
    assert j["scan"]["kinds"] == ["tercatat_keluar"]


# ── roll yang pergi atau ternyata masih ada ───────────────────────────────────────────────────────────────────
async def test_roll_yang_berangkat_sesudah_dihitung_tidak_menahan_opnamenya(klien, db, h, g):
    """PG-916 — dulu diminta dihitung lagi terus-menerus: opnamenya tidak pernah selesai."""
    sid = await mulai(klien, h, g)
    await pindai(klien, h, g, sid, "A", 48)
    await pindai(klien, h, g, sid, "B", 48)
    await ok(await klien.post(url(sid, "submit"), headers=h["petugas"], json={}))
    await db.shipments.insert_one({"id": uid("shp"), "shipment_no": f"KSC/SJ-{g['t']}", "status": "delivered", "created_at": now_iso(), "rolls": [{"roll_id": f"rA_{g['t']}"}]})
    await db.inventory_rolls.update_one({"id": f"rA_{g['t']}"}, {"$set": {"status": "delivered"}})
    j = await ok(await klien.post(url(sid, "approve"), headers=h["kepala"], json=SETUJU))
    assert str(j["status"]).startswith("approved"), j.get("message")
    a, b = [next(x for x in j["lines"] if x["roll_no"].endswith(n)) for n in "AB"]
    assert a["adjustment"]["status"] == "dilewati" and f"KSC/SJ-{g['t']}" in a["adjustment"]["message"] and b["adjustment"]["status"] == "applied"
    assert (await rol(db, g, "A"))["length_remaining"] == 50 and (await rol(db, g, "B"))["length_remaining"] == 48


async def test_roll_yang_dipotong_sesudah_dihitung_tetap_dihitung_lagi(klien, db, h, g):
    sid = await mulai(klien, h, g)
    await pindai(klien, h, g, sid, "A", 48)
    await db.inventory_rolls.update_one({"id": f"rA_{g['t']}"}, {"$set": {"length_remaining": 30.0}})
    await ok(await klien.post(url(sid, "submit"), headers=h["petugas"], json={}))
    j = await ok(await klien.post(url(sid, "approve"), headers=h["kepala"], json=SETUJU))
    assert (j["status"], j["recount"]) == ("open", [f"{g['t']}-A"])


async def test_ketemu_padahal_tercatat_terkirim(klien, db, h, g):
    """PG-932 — dulu dianggap roll biasa; penyetujunya tidak pernah tahu."""
    await db.inventory_rolls.update_one({"id": f"rA_{g['t']}"}, {"$set": {"status": "delivered"}})
    sid = await mulai(klien, h, g)
    assert (await pindai(klien, h, g, sid, "A"))["scan"]["kinds"] == ["tercatat_keluar"]
    j = await putus(klien, h, sid)
    [ln] = j["lines"]
    assert j["status"] == "approved_with_exceptions" and "tercatat sudah dikirim" in ln["adjustment"]["message"] and (await rol(db, g, "A"))["status"] == "delivered"


async def test_roll_yang_masuk_sesudah_opname_dimulai_ikut_dibetulkan(klien, db, h, g):
    await db.inventory_rolls.update_one({"id": f"rC_{g['t']}"}, {"$set": {"warehouse_id": "wh_lain"}})
    sid = await mulai(klien, h, g)
    await db.inventory_rolls.update_one({"id": f"rC_{g['t']}"}, {"$set": {"warehouse_id": g["wh"]}})
    assert (await pindai(klien, h, g, sid, "C", 49))["scan"]["kinds"] == ["delta_in", "qty_diff"]
    await putus(klien, h, sid)
    assert (await rol(db, g, "C"))["length_remaining"] == 49


# ── hitungan kedua, membetulkan, membatalkan ──────────────────────────────────────────────────────────────────
async def test_salah_ketik_dibetulkan_dan_hitungan_pertama_tidak_hilang(klien, db, h, g):
    """PG-930, 931 — ukuran 2 dibetulkan 49 oleh regu kedua: yang dipakai 49, dan penyetuju melihat keduanya."""
    sid = await mulai(klien, h, g)
    await pindai(klien, h, g, sid, "A", 2)
    j = await pindai(klien, h, g, sid, "A", 49, siapa="lain")
    assert j["diganti"] and not j["duplicate"] and "2 meter menjadi 49 meter" in j["message"], j
    [x] = (await db.cycle_count_sessions.find_one({"id": sid}))["roll_count"]["scans"]
    assert (x["measured_qty"], [(r["measured_qty"], bool(r["by"])) for r in x["riwayat"]]) == (49, [(2, True)])
    # yang dibuat lebih dulu tetapi baru terkirim: tercatat, tidak menggantikan
    j = await pindai(klien, h, g, sid, "A", 30, kepala={"X-Idempotency-Auto": "true", "X-Antre-Detik": "3600"})
    [x] = (await db.cycle_count_sessions.find_one({"id": sid}))["roll_count"]["scans"]
    assert j["duplicate"] and (x["measured_qty"], [r["measured_qty"] for r in x["riwayat"]]) == (49, [2, 30])
    await ok(await klien.post(url(sid, f"roll-scans/{x['id']}/hapus"), headers=h["petugas"], json={}))
    assert (await db.cycle_count_sessions.find_one({"id": sid}))["roll_count"]["scans"] == []
    assert await db.activity_logs.count_documents({"action": "cycle_count_pindai_dibuang", "entity_id": sid}) + await db.audit_logs.count_documents(
        {"action": "cycle_count_pindai_dibuang"}) >= 1


async def test_opname_salah_buat_dibatalkan(klien, db, h, g):
    """PG-963 — lewat pintu Tolak yang sama: yang masih dihitung oleh penghitungnya, yang sudah dikirim hanya oleh pemutusnya."""
    sid, alasan = await mulai(klien, h, g), {"reason": "Salah pilih gudang"}
    await pindai(klien, h, g, sid, "A", 40)
    assert (await klien.post(url(sid, "reject"), headers=h["petugas"], json={"reason": "x"})).status_code in (400, 422)
    j = await ok(await klien.post(url(sid, "reject"), headers=h["petugas"], json=alasan))
    assert (j["status"], j["dibatalkan"]) == ("rejected", True) and "Dibatalkan: Salah pilih gudang" in j["status_history"][-1]["note"]
    assert (await klien.post(url(sid, "reject"), headers=h["kepala"], json=alasan)).status_code == 400 and (await rol(db, g, "A"))["length_remaining"] == 50
    j = await ok(await klien.post(url(sid, "reopen"), headers=h["kepala"], json={}))
    assert j["status"] == "open" and "dibatalkan" not in j
    await ok(await klien.post(url(sid, "submit"), headers=h["petugas"], json={}))
    assert (await klien.post(url(sid, "reject"), headers=h["petugas"], json=alasan)).status_code == 403
    assert "dibatalkan" not in await ok(await klien.post(url(sid, "reject"), headers=h["kepala"], json=alasan))


async def test_dibatalkan_orang_lain_dikabarkan(klien, db, h, g):
    """C42 — pembuat dan penghitungnya dikabari, yang membatalkan tidak. Pindaian yang masih tersimpan di HP dijawab siapa yang membatalkan dan sebabnya."""
    sid = await mulai(klien, h, g)
    await pindai(klien, h, g, sid, "A", 48, siapa="lain")
    await ok(await klien.post(url(sid, "reject"), headers=h["kepala"], json={"reason": "Salah pilih gudang"}))
    kabar = [n async for n in db.notifications.find({"doc_id": sid}, {"_id": 0})]
    siapa = {(await klien.get("/api/auth/me", headers=h[k])).json()["id"] for k in ("petugas", "lain")}
    batal = (await db.cycle_count_sessions.find_one({"id": sid}))["rejected_by"]
    assert {n["recipient_user"] for n in kabar} == siapa and all("Salah pilih gudang" in n["body"] and batal in n["body"] for n in kabar), kabar
    r = await klien.post(url(sid, "roll-scans"), headers=h["lain"], json={"code": f"{g['t']}-B", "bin_id": g["R1"], "measured_qty": 50})
    assert r.status_code == 409 and batal in r.json()["detail"] and "Salah pilih gudang" in r.json()["detail"], r.text


async def test_satu_rak_habis_dinyatakan_sekaligus(klien, db, h, g):
    """PG-971 — satu alasan untuk semua roll di rak yang rusak, tanpa satu pun pindaian."""
    ids = [f"r{n}_{g['t']}" for n in "ABC"]
    sid = await mulai(klien, h, g)
    assert (await klien.post(url(sid, "submit"), headers=h["petugas"], json={})).status_code == 400
    await cari(klien, h, sid, *ids, kode=400)                              # banyak roll sekaligus wajib beralasan
    await cari(klien, h, sid, *ids, note="Rak terbakar, semua kainnya rusak")
    j = await putus(klien, h, sid)
    assert j["status"] == "approved" and [(await rol(db, g, n))["status"] for n in "ABC"] == ["consumed"] * 3
    await cocok_buku(db, g, 150)


async def test_roll_tanpa_rak_bisa_dihitung(klien, db, h, g):
    await db.inventory_rolls.update_one({"id": f"rA_{g['t']}"}, {"$set": {"bin_id": None}})
    sid = await mulai(klien, h, g)
    assert (await pindai(klien, h, g, sid, "A", rak=""))["scan"]["kinds"] == ["matched"]
    assert (await pindai(klien, h, g, sid, "B", rak=""))["scan"]["kinds"] == ["matched"], "ketemu di luar rak tidak menghapus alamatnya"


# ── C17: tanggal selisih ──────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ditutup", [False, True])
async def test_selisih_dibukukan_pada_hari_dihitung(klien, db, h, g, ditutup):
    """PG-934 — dihitung bulan lalu, disetujui bulan ini: beban bulan lalu selama bulan itu belum ditutup."""
    from pembantu import tutup_periode
    from services.book_date import tanggal_buku
    lalu = (datetime.now(timezone.utc).replace(day=1) - timedelta(days=1)).replace(hour=5)
    sid = await mulai(klien, h, g)
    await pindai(klien, h, g, sid, "A", 48)
    await cari(klien, h, sid, f"rB_{g['t']}")
    await db.cycle_count_sessions.update_one({"id": sid}, {"$set": {"roll_count.scans.0.at": lalu.isoformat(), "roll_count.scans.0.dibuat_at": lalu.isoformat(), f"roll_count.missing_recounts.rB_{g['t']}.at": lalu.isoformat()}})
    await ok(await klien.post(url(sid, "submit"), headers=h["petugas"], json={}))
    c = await tutup_periode(KSC, tanggal_buku(lalu)[:7]) if ditutup else None
    try:
        await ok(await klien.post(url(sid, "approve"), headers=h["kepala"], json=SETUJU))
    finally:
        if c:
            await db.period_closings.delete_one({"id": c["id"]})
    harap = tanggal_buku() if ditutup else tanggal_buku(lalu)
    js, ms = await jurnal(db, g), [m async for m in db.inventory_movements.find({"product_id": g["pid"]})]
    assert len(js) == 2 and {j["date"][:10] for j in js} == {harap} and {m["book_date"] for m in ms} == {harap}
    await cocok_buku(db, g, 52)


@pytest.mark.parametrize("umur", [3600, 86400 * 40, 86400 * 400])
async def test_jam_hp_yang_salah_memakai_batas_terdekat(klien, db, h, g, umur):
    """Umur pindaian dikirim HP. Lebih tua dari saat stoknya dicatat → saat itu yang dipakai; pindaiannya tetap diterima."""
    from services import opname_aturan as at
    sid = await mulai(klien, h, g)
    dicatat = (await db.cycle_count_sessions.find_one({"id": sid}))["roll_count"]["snapshot_at"]
    j = await pindai(klien, h, g, sid, "A", 46, kepala={"X-Idempotency-Auto": "true", "X-Antre-Detik": str(umur)})
    assert j["scan"]["dibuat_at"] == dicatat
    assert at.saat_dihitung("2999-01-01T00:00:00+00:00", dicatat) <= now_iso() and at.saat_dihitung(None, dicatat) is None


async def test_roll_temuan_mati_sebelum_jurnal_lalu_bulannya_ditutup(klien, db, h, g, monkeypatch):
    """Mutasinya sudah tertulis bulan lalu; jurnalnya baru jadi sesudah bulan itu ditutup → keduanya hari ini."""
    from pembantu import tutup_periode
    from services import stock_count_service as scs
    from services.book_date import tanggal_buku
    lalu = (datetime.now(timezone.utc).replace(day=1) - timedelta(days=1)).replace(hour=5)
    sid = await mulai(klien, h, g)
    x = await ok(await klien.post(url(sid, "roll-scans"), headers=h["petugas"], json={"code": f"ASING-{g['t']}", "bin_id": g["R1"], "measured_qty": 10}))
    await ok(await klien.post(url(sid, f"roll-scans/{x['scan']['id']}/temuan"), headers=h["petugas"], json={"product_id": g["pid"], "owner_entity_id": KSC, "qty": 10}))
    for n in "ABC":
        await pindai(klien, h, g, sid, n)
    await db.cycle_count_sessions.update_one({"id": sid}, {"$set": {"roll_count.scans.0.at": lalu.isoformat(), "roll_count.scans.0.dibuat_at": lalu.isoformat()}})
    await ok(await klien.post(url(sid, "submit"), headers=h["petugas"], json={}))
    asli = scs.jurnal_selisih

    async def mati(*a, **k):
        raise RuntimeError("mati")
    monkeypatch.setattr(scs, "jurnal_selisih", mati)
    try:
        await klien.post(url(sid, "approve"), headers=h["kepala"], json=SETUJU)
    except RuntimeError:
        pass
    monkeypatch.setattr(scs, "jurnal_selisih", asli)
    m = await db.inventory_movements.find_one({"product_id": g["pid"]})
    assert m and m["book_date"] == tanggal_buku(lalu)
    c = await tutup_periode(KSC, tanggal_buku(lalu)[:7])
    try:
        await ok(await klien.post(url(sid, "approve"), headers=h["kepala"], json=SETUJU))
    finally:
        await db.period_closings.delete_one({"id": c["id"]})
    j, = [x async for x in db.journal_entries.find({"source_type": "cycle_count_variance", "source_id": {"$regex": sid}}, {"_id": 0})]
    assert (await db.inventory_movements.find_one({"product_id": g["pid"]}))["book_date"] == j["date"][:10] == tanggal_buku()


# ── layar lain ────────────────────────────────────────────────────────────────────────────────────────────────
async def test_roll_temuan_menyimpan_kode_raknya(klien, db, h, g):
    """PG-348 — dulu raknya tersimpan tanpa kodenya, jadi di HP tampil "Belum punya rak"."""
    from services.roll_service import create_inbound_roll
    r = await create_inbound_roll(g["pid"], g["wh"], KSC, 10, bin_id=g["R2"], unit_cost=MODAL)
    assert r["bin_code"] == "R-02"
    j = await ok(await klien.get("/api/inventory/rolls", headers=h["petugas"], params={"product_id": g["pid"], "page": 1, "page_size": 10}))
    assert {x["bin_code"] for x in j["items"]} == {"R-01", "R-02"}, "roll lama yang hanya menyimpan raknya juga"


async def test_mengubah_roll_yang_sedang_dihitung_diberi_tahu(klien, db, h, g):
    """PG-1328."""
    from services.opname_aturan import sedang_dihitung
    sid = await mulai(klien, h, g)
    await pindai(klien, h, g, sid, "A", 48)
    assert await sedang_dihitung([f"rA_{g['t']}", f"rB_{g['t']}"]) == {f"rA_{g['t']}": f"Opname {g['t']}"}


async def test_aturan_yang_sama_di_opname_besar(klien, db, h, g, monkeypatch):
    """Isi opname besar tersimpan per roll di luar dokumen sesinya: hitungan kedua, membuang, menandai banyak roll, dan peringatannya berjalan sama."""
    from services import isi_opname as isi
    from services.opname_aturan import sedang_dihitung
    monkeypatch.setattr(isi, "BATAS_SATU_DOKUMEN", 1)
    sid = await mulai(klien, h, g)
    await pindai(klien, h, g, sid, "A", 2)
    assert (await pindai(klien, h, g, sid, "A", 48))["diganti"]
    b = (await pindai(klien, h, g, sid, "B", 10))["scan"]
    assert set(await sedang_dihitung([f"r{n}_{g['t']}" for n in "ABC"])) == {f"rA_{g['t']}", f"rB_{g['t']}"}
    await ok(await klien.post(url(sid, f"roll-scans/{b['id']}/hapus"), headers=h["petugas"], json={}))
    assert set(await sedang_dihitung([f"r{n}_{g['t']}" for n in "ABC"])) == {f"rA_{g['t']}"}
    await cari(klien, h, sid, f"rB_{g['t']}", f"rC_{g['t']}", note="Keduanya terbakar")
    assert (await putus(klien, h, sid))["status"] == "approved"
    await cocok_buku(db, g, 102)


async def test_opname_rfid_komputer_menghitung_semua_pt_di_gudang(klien, db, g, akun, sesi):
    """PG-324 — dulu lingkupnya PT yang dipilih di layar, beda dengan alat pindai, dan roll PT lain di gudang yang sama ditulis salah lokasi."""
    for n, pt in (("A", KSC), ("B", "ent_kanda")):
        await db.inventory_rolls.update_one({"id": f"r{n}_{g['t']}"}, {"$set": {"owner_entity_id": pt, "rfid_tag_id": f"tag{n}_{g['t']}"}})
        await db.rfid_tags.insert_one({"id": f"tag{n}_{g['t']}", "epc": f"E2{n}{g['t']}".upper(), "roll_id": f"r{n}_{g['t']}", "status": "active", "sku": "S", "product_name": "K"})
    k = {**await sesi(await akun("manager", entitas=(KSC, "ent_kanda")), entitas=KSC)}
    s = await ok(await klien.post("/api/rfid/cycle-count/start", headers=k, json={"warehouse_id": g["wh"]}))
    assert set(s["scope_entity_ids"]) >= {KSC, "ent_kanda"} and len(s["expected"]) == 2
    await db.inventory_rolls.update_one({"id": f"rC_{g['t']}"}, {"$set": {"rfid_tag_id": f"tagC_{g['t']}"}})      # tagnya dipasang sesudah sesi dibuka
    await db.rfid_tags.insert_one({"id": f"tagC_{g['t']}", "epc": f"E2C{g['t']}".upper(), "roll_id": f"rC_{g['t']}", "status": "active", "sku": "S", "product_name": "K"})
    await ok(await klien.post(f"/api/rfid/verify-sessions/{s['id']}/scan", headers=k, json={"epcs": [f"E2{n}{g['t']}".upper() for n in "ABC"], "source": "manual"}))
    j = await ok(await klien.post(f"/api/rfid/cycle-count/{s['id']}/complete", headers=k, json={}))
    assert (j["found_count"], [(x["kind"], "salah lokasi" in x["note"]) for x in j["extra_items"]]) == (2, [("other_scope", False)])
    assert j["id"] in {x["id"] for x in (await ok(await klien.get("/api/rfid/cycle-counts", headers=k, params={"warehouse_id": g["wh"]})))["counts"]}


async def test_roll_hilang_yang_keburu_dikirim_dilewati(klien, db, h, g):
    """Dinyatakan tidak ketemu, ternyata sedang dimuat ke truk: tidak dibukukan hilang, dan opnamenya tidak diminta diulang."""
    from services import stock_count_roll_service as rcs
    sid = await mulai(klien, h, g)
    await pindai(klien, h, g, sid, "A")
    await cari(klien, h, sid, f"rB_{g['t']}")
    s = await db.cycle_count_sessions.find_one({"id": sid}, {"_id": 0})
    e = next(x for x in (await rcs.reconcile(s))["missing"] if x["roll_id"].startswith("rB"))
    await db.inventory_rolls.update_one({"id": e["roll_id"]}, {"$set": {"status": "delivered"}})
    adj = await rcs.write_off_missing(s, e, "uji")
    assert adj["status"] == "dilewati" and "sudah dikirim" in adj["message"] and (await rol(db, g, "B"))["length_remaining"] == 50
    assert str((await putus(klien, h, sid))["status"]).startswith("approved") and not await jurnal(db, g)
