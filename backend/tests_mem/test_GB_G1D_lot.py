"""G1-D (gelombang besar, keputusan pemilik 7) — aturan lot toko berlaku di SEMUA jalur pencadangan pesanan.

"Satu lot dihitung per kiriman. Kalau lot sisanya berbeda dari kiriman pertama, toko menyetujui dulu."

Hitungan tangan (toko "wajib satu lot", produk baru tiap uji, satuan yard):
  · lot A 120 + lot B 80, pesan 200 → satu lot tidak cukup: terbesar A 120, sisanya 80 ada di lot lain.
      bagi kiriman  → 120 (A) dicadangkan, 80 menunggu; toko setuju lot B → 80 (B) dicadangkan → 200.
      setuju campur → 200 (A+B) langsung, tercatat siapa yang setuju.
      tunggu        → 0 dicadangkan; lot C 200 datang → 200 (C) dicadangkan.

    python -m pytest backend/tests_mem/test_GB_G1D_lot.py -n 0 -q
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

from pembantu_bsk import harga_pt, produk, roll, uid

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


# ── perencana ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _r(lot: str, panjang: float, tgl: str = "2026-01-01", dye: str = "") -> Dict[str, Any]:
    return {"id": f"{lot}{panjang}{dye}", "lot": lot, "dye_lot": dye, "length_remaining": panjang, "warehouse_id": "w",
            "created_at": tgl}


def _rencana(rolls: List[Dict[str, Any]], qty: float, mode: str = "strict_single", **kw: Any) -> Dict[str, Any]:
    from services.roll_service import _build_allocation_plan
    return _build_allocation_plan(rolls, qty, "Bandung", {"w": {"city": "Bandung"}}, {"lot_mode": mode, "_cadangan": [], **kw})


def test_wajib_satu_tanpa_lot_cukup_menyebut_lot_terbesar_dan_sisanya():
    p = _rencana([_r("A", 120), _r("B", 80)], 200)
    assert (p["reserved_qty"], p["lots_used"], p["lot_blocked_qty"]) == (120, ["A"], 80)
    assert (p["largest_lot"], p["largest_lot_qty"], p["usable_available"]) == ("A", 120, 120)
    assert p["other_lots"] == [{"lot": "B", "qty": 80}]
    satu = _rencana([_r("A", 120)], 200)                       # memang hanya ada satu lot: kurang stok biasa, bukan soal lot
    assert (satu["reserved_qty"], satu["lot_blocked_qty"]) == (120, 0)


def test_lot_kiriman_sebelumnya_mengikat_sisa_pesanan():
    stok = [_r("A", 50), _r("B", 100)]
    p = _rencana(stok, 100, _lot_acuan=["A"])
    assert (p["reserved_qty"], p["lots_used"], p["lot_blocked_qty"]) == (50, ["A"], 50)
    p = _rencana([_r("B", 100)], 60, _lot_acuan=["A"])          # lot A habis: jangan diam-diam memakai B
    assert (p["reserved_qty"], p["lot_blocked_qty"], p["ordered_rolls"]) == (0, 60, [])
    p = _rencana(stok, 140, _lot_acuan=["A"], _lot_disetujui=["B"])
    assert (p["reserved_qty"], p["lots_used"], p["lot_blocked_qty"]) == (140, ["A", "B"], 0)
    p = _rencana(stok, 100, _lot_acuan=["A"], _lot_disetujui=["B"])
    assert p["lots_used"] == ["B"]                              # sesudah disetujui, kiriman ini tetap satu lot bila bisa


def test_tunggu_satu_lot_tidak_mencadangkan_sebagian():
    stok = [_r("A", 120), _r("B", 80)]
    p = _rencana(stok, 200, _lot_tunggu=True)
    assert (p["reserved_qty"], p["ordered_rolls"], p["lot_blocked_qty"]) == (0, [], 200)
    assert _rencana(stok, 100, _lot_tunggu=True)["lots_used"] == ["A"]
    assert _rencana([_r("A", 120)], 200, _lot_tunggu=True)["reserved_qty"] == 0


def test_toko_setuju_campur_untuk_pencadangan_ini():
    p = _rencana([_r("A", 120), _r("B", 80)], 200, _lot_campur=True)
    assert (p["reserved_qty"], sorted(p["lots_used"]), p["lot_blocked_qty"], p["requires_confirmation"]) == \
        (200, ["A", "B"], 0, False)


def test_utamakan_satu_memakai_lot_yang_sama_dulu_tanpa_menahan():
    p = _rencana([_r("B", 50, "2025-01-01"), _r("A", 30)], 60, "prefer_single", _lot_acuan=["A"])
    assert (p["lots_used"], p["reserved_qty"], p["lot_blocked_qty"]) == (["A", "B"], 60, 0)     # A dulu walau lebih muda
    p = _rencana([_r("A", 30), _r("B", 70)], 60, "prefer_single", _lot_acuan=["A"])
    assert p["lots_used"] == ["B"]                             # satu lot utuh untuk kiriman ini lebih baik daripada campur
    p = _rencana([_r("B", 70, "2025-01-01"), _r("A", 90)], 60, "prefer_single", _lot_acuan=["A"])
    assert p["lots_used"] == ["A"]                             # lot yang sama cukup → itu
    p = _rencana([_r("B", 70, "2025-01-01"), _r("A", 90)], 60, "allow_mixed", _lot_acuan=["A"])
    assert p["lots_used"] == ["B"]                             # campur: yang masuk lebih dulu


def test_wajib_satu_celupan_dikelompokkan_per_nomor_celup():
    stok = [_r("L1", 60, dye="D1"), _r("L2", 50, dye="D1"), _r("L1", 90, dye="D2")]
    p = _rencana(stok, 110, "prefer_single", dye_lot_strict=True)
    assert (p["reserved_qty"], p["largest_lot"], p["lot_blocked_qty"]) == (110, "D1", 0)
    p = _rencana(stok, 110, "prefer_single", dye_lot_strict=True, _lot_acuan=["D2"])
    assert (p["reserved_qty"], p["lot_blocked_qty"]) == (90, 20)


# ── bantu ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _toko(db, aturan: str = "strict_single", **kw: Any) -> Dict[str, Any]:
    from pembantu_plg import pelanggan
    cus = await pelanggan(db, nama=f"Toko Lot {uid('t')[-6:]}", ent=KSC)
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"lot_policy": aturan, **kw}})
    return cus


async def _kain(db, **lot: float) -> str:
    pid = await produk(db, f"Kain Lot {uid('k')[-5:]}")
    await harga_pt(db, KSC, pid, 30_000)
    for nama, n in lot.items():
        await _masuk(db, pid, nama, n)
    return pid


async def _masuk(db, pid: str, lot: str, n: float) -> Dict[str, Any]:
    from services.roll_service import rebuild_balance
    r = await roll(db, KSC, "A", n, product_id=pid, lot=lot, dye_lot=lot)
    await rebuild_balance(pid, r["warehouse_id"], KSC)
    return r


async def _pesan(klien, h, cus, pid, qty, **lain):
    baris = lain.pop("baris", None) or {"product_id": pid, "quantity": qty, "unit": "yard"}
    return await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC, "items": [baris], **lain})


async def _so(db, r) -> Dict[str, Any]:
    assert r.status_code == 200, r.text
    return await db.sales_orders.find_one({"id": r.json()["id"]}, {"_id": 0})


async def _pegang(db, so_id: str) -> Dict[str, float]:
    """Panjang per lot yang dipegang pesanan (roll utuh + reservasi panjang)."""
    out: Dict[str, float] = {}
    async for r in db.inventory_rolls.find({"$or": [{"reserved_ref.id": so_id}, {"length_reservations.ref.id": so_id}]}):
        n = float(r["length_remaining"]) if (r.get("reserved_ref") or {}).get("id") == so_id else sum(
            float(x["qty"]) for x in r.get("length_reservations") or [] if x["ref"]["id"] == so_id)
        out[r["lot"]] = round(out.get(r["lot"], 0) + n, 2)
    return out


SETUJU = {"approved_by": "Bu Rina (pemilik toko)", "note": "Lewat telepon"}


@pytest.fixture(scope="module")
async def h(sesi):
    return await sesi("admin@kainnusantara.id")


# ── saran genapkan roll di katalog ─────────────────────────────────────────────────────────────────────────────────
async def _saran(klien, h, pid, qty, **lain):
    r = await klien.post("/api/sales-orders/preview-roll-reconcile", headers=h, json={
        "items": [{"product_id": pid, "quantity": qty}], "entity_id": KSC, **lain})
    assert r.status_code == 200, r.text
    return r.json()[0]


def _lot_saran(opsi) -> set:
    return {x["lot"] for x in opsi["snapshot"]}


async def test_saran_genapkan_mengikuti_aturan_lot_toko(klien, db, h):
    """Saran ini menjadi daftar roll di keranjang: dulu mencampur lot, lalu pesanannya ditolak."""
    cus, pid = await _toko(db), await _kain(db)
    for lot, n in (("A", 50), ("A", 50), ("B", 60)):
        await _masuk(db, pid, lot, n)
    lama = await _saran(klien, h, pid, 110)
    assert _lot_saran(lama["options"]["round_up"]) == {"A", "B"}                       # tanpa toko: seperti sebelumnya
    cukup = await _saran(klien, h, pid, 90, customer_id=cus["id"])                     # satu lot cukup
    assert cukup["feasible"] and all(_lot_saran(o) == {"A"} for o in cukup["options"].values())
    assert cukup["options"]["round_up"]["total_qty"] == 100 and cukup["options"]["exact_cut"]["total_qty"] == 90
    kurang = await _saran(klien, h, pid, 110, customer_id=cus["id"])                   # kain ada 160, lot terbesar 100
    assert set(kurang["options"]) == {"round_down", "take_all"} and kurang["total_available"] == 160
    turun, penuh = kurang["options"]["round_down"], kurang["options"]["take_all"]
    assert _lot_saran(turun) == {"A"} and turun["total_qty"] == 100 and turun["delta"] == -10
    assert penuh["total_qty"] == 110 and penuh["lot_short"] == {"largest_lot_qty": 100} and not penuh["roll_lines"]
    campur = await _saran(klien, h, pid, 110, customer_id=(await _toko(db, "allow_mixed"))["id"])
    assert campur["options"]["round_up"]["total_qty"] >= 110 and "take_all" not in campur["options"]


# ── membuat pesanan ─────────────────────────────────────────────────────────────────────────────────────────────────
async def test_pesanan_baru_wajib_satu_menawarkan_tiga_pilihan(klien, db, h):
    cus, pid = await _toko(db), await _kain(db, A=120, B=80)
    for boleh_menyusul in (False, True):
        r = await _pesan(klien, h, cus, pid, 200, allow_backorder=boleh_menyusul)
        assert r.status_code == 409, r.text
        d = r.json()["detail"]
        assert d["code"] == "SINGLE_LOT_NOT_ENOUGH"
        assert [p["key"] for p in d["options"]] == ["split", "approved_mix", "wait"]
        (b,) = d["lines"]
        assert (b["product_id"], b["requested_qty"], b["largest_lot"]["lot"], b["largest_lot"]["qty"], b["other_lots_qty"]) == \
            (pid, 200, "A", 120, 80)
        assert "120" in d["message"] and "A" in d["message"] and "persetujuan toko" in d["message"]
    assert await db.inventory_rolls.count_documents({"product_id": pid, "status": "available"}) == 2


async def test_bagi_kiriman_lalu_persetujuan_toko_mencadangkan_sisanya(klien, db, h):
    cus, pid = await _toko(db), await _kain(db, A=120, B=80)
    so = await _so(db, await _pesan(klien, h, cus, pid, 200, lot_choice="split"))
    assert await _pegang(db, so["id"]) == {"A": 120}
    (bo,) = so["backorders"]
    assert (bo["backorder_qty"], bo["lot_hold"]["qty"], bo["lot_hold"]["lots"]) == (80, 80, [{"lot": "B", "qty": 80}])
    # sistem tidak diam-diam mengisi dari lot B
    from services.backorder_service import auto_fulfill_backorders
    assert (await auto_fulfill_backorders(pid, KSC))["qty_fulfilled"] == 0
    assert await _pegang(db, so["id"]) == {"A": 120}
    # persetujuan wajib menyebut orang toko
    r = await klien.post(f"/api/sales-orders/{so['id']}/lot-approval", headers=h, json={"product_id": pid, "approved_by": " "})
    assert r.status_code == 400
    r = await klien.post(f"/api/sales-orders/{so['id']}/lot-approval", headers=h, json={"product_id": pid, **SETUJU})
    assert r.status_code == 200, r.text
    assert await _pegang(db, so["id"]) == {"A": 120, "B": 80}
    so = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    (s,) = so["lot_approvals"]
    assert (s["product_id"], s["lots"], s["approved_by"], s["note"]) == (pid, ["B"], SETUJU["approved_by"], SETUJU["note"])
    assert s["by"] and s["by_id"] and s["at"]
    assert not so["has_backorder"] and so["backorders"][0]["status"] == "fulfilled" and not so["backorders"][0].get("lot_hold")
    assert await db.audit_logs.count_documents({"entity_id": so["id"], "action": "so_lot_approved"}) == 1


async def test_toko_setuju_campur_saat_memesan(klien, db, h):
    cus, pid = await _toko(db), await _kain(db, A=120, B=80)
    r = await _pesan(klien, h, cus, pid, 200, lot_choice="approved_mix")
    assert r.status_code == 400                                  # siapa yang setuju wajib diisi
    so = await _so(db, await _pesan(klien, h, cus, pid, 200, lot_choice="approved_mix", lot_approval=SETUJU))
    assert await _pegang(db, so["id"]) == {"A": 120, "B": 80}
    (s,) = so["lot_approvals"]
    assert (sorted(s["lots"]), s["approved_by"], so["has_backorder"], so["has_mixed_lot"]) == \
        (["A", "B"], SETUJU["approved_by"], False, True)


async def test_tunggu_satu_lot_yang_cukup(klien, db, h):
    from services.backorder_service import auto_fulfill_backorders
    cus, pid = await _toko(db), await _kain(db, A=120, B=80)
    so = await _so(db, await _pesan(klien, h, cus, pid, 200, lot_choice="wait"))
    assert await _pegang(db, so["id"]) == {} and so["backorders"][0]["backorder_qty"] == 200
    assert so["backorders"][0]["lot_wait"] is True and so["status"] == "waiting_stock"
    lain = await _so(db, await _pesan(klien, h, await _toko(db, "allow_mixed"), pid, 210, allow_backorder=True))   # A+B, kurang 10
    await _masuk(db, pid, "D", 10)
    await auto_fulfill_backorders(pid, KSC)
    assert await _pegang(db, so["id"]) == {}
    assert await _pegang(db, lain["id"]) == {"A": 120, "B": 80, "D": 10}          # yang menunggu tidak menahan antrean
    assert not (await db.sales_orders.find_one({"id": so["id"]}))["backorders"][0].get("lot_hold")
    await _masuk(db, pid, "C", 200)
    assert (await auto_fulfill_backorders(pid, KSC))["qty_fulfilled"] == 200
    assert await _pegang(db, so["id"]) == {"C": 200}


async def test_utamakan_satu_dan_campur_tetap_seperti_semula(klien, db, h):
    pid = await _kain(db, A=120, B=80)
    r = await _pesan(klien, h, await _toko(db, "prefer_single"), pid, 200)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "MIXED_LOT_CONFIRMATION_REQUIRED"
    so = await _so(db, await _pesan(klien, h, await _toko(db, "allow_mixed"), pid, 200))
    assert await _pegang(db, so["id"]) == {"A": 120, "B": 80} and not so.get("lot_approvals")


async def test_pilih_roll_sendiri_beda_lot_butuh_persetujuan(klien, db, h):
    cus, pid = await _toko(db), await _kain(db)
    a, b = await _masuk(db, pid, "A", 60), await _masuk(db, pid, "B", 40)
    baris = {"product_id": pid, "quantity": 100, "unit": "yard", "purchase_mode": "roll",
             "roll_lines": [{"roll_id": a["id"], "take_qty": 0}, {"roll_id": b["id"], "take_qty": 0}]}
    for pilihan in ("", "split"):
        r = await _pesan(klien, h, cus, pid, 100, baris=baris, lot_choice=pilihan)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "LOT_NEEDS_APPROVAL", r.text
        assert [p["key"] for p in r.json()["detail"]["options"]] == ["approved_mix"]
    assert await db.inventory_rolls.count_documents({"product_id": pid, "status": "available"}) == 2
    so = await _so(db, await _pesan(klien, h, cus, pid, 100, baris=baris, lot_choice="approved_mix", lot_approval=SETUJU))
    assert await _pegang(db, so["id"]) == {"A": 60, "B": 40} and sorted(so["lot_approvals"][0]["lots"]) == ["A", "B"]
    satu = {**baris, "quantity": 60, "roll_lines": [{"roll_id": (await _masuk(db, pid, "D", 60))["id"], "take_qty": 0}]}
    assert (await _pesan(klien, h, cus, pid, 60, baris=satu)).status_code == 200


# ── isi kekurangan otomatis ─────────────────────────────────────────────────────────────────────────────────────────
async def test_antrean_tetap_jalan_saat_pesanan_terdepan_terhalang_lot(klien, db, h):
    """Dulu pesanan terdepan mengambil lot berbeda tanpa bertanya; kini ia menunggu toko dan pesanan berikutnya dilayani."""
    from services.backorder_service import auto_fulfill_backorders
    pid = await _kain(db, A=50)
    depan = await _so(db, await _pesan(klien, h, await _toko(db), pid, 80, allow_backorder=True))       # A 50, kurang 30
    kedua = await _so(db, await _pesan(klien, h, await _toko(db, "allow_mixed"), pid, 40, allow_backorder=True))
    await _masuk(db, pid, "B", 60)
    hasil = await auto_fulfill_backorders(pid, KSC)
    assert await _pegang(db, depan["id"]) == {"A": 50} and await _pegang(db, kedua["id"]) == {"B": 40}
    assert hasil["qty_fulfilled"] == 40
    bo = (await db.sales_orders.find_one({"id": depan["id"]}))["backorders"][0]
    # G5-B: yang disebut hanya bagian lot B yang bisa menjadi milik pesanan ini; 30 lainnya hak pesanan kedua
    assert bo["lot_hold"]["qty"] == 30 and bo["lot_hold"]["lots"] == [{"lot": "B", "qty": 30}]
    assert await db.notifications.count_documents({"ref": {"$regex": f"^backorder_lot.*{depan['id']}"}}) >= 1
    # lot yang sama datang → langsung terisi tanpa bertanya
    await _masuk(db, pid, "A", 30)
    await auto_fulfill_backorders(pid, KSC)
    assert await _pegang(db, depan["id"]) == {"A": 80}
    bo = (await db.sales_orders.find_one({"id": depan["id"]}))["backorders"][0]
    assert bo["status"] == "fulfilled" and not bo.get("lot_hold")


async def test_lot_yang_sudah_dikirim_tetap_menjadi_acuan(klien, db, h):
    from services.backorder_service import auto_fulfill_backorders
    pid = await _kain(db, A=50)
    so = await _so(db, await _pesan(klien, h, await _toko(db), pid, 80, allow_backorder=True))
    await db.inventory_rolls.update_many({"reserved_ref.id": so["id"]}, {"$set": {"status": "delivered"}})
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "partially_shipped"}})
    await _masuk(db, pid, "B", 60)
    assert (await auto_fulfill_backorders(pid, KSC))["qty_fulfilled"] == 0


async def test_admin_sales_isi_dari_roll_pilihan_ikut_aturan(klien, db, h):
    from fastapi import HTTPException
    from services.backorder_service import fulfill_from_stock
    pid = await _kain(db, A=50)
    so = await _so(db, await _pesan(klien, h, await _toko(db), pid, 80, allow_backorder=True))
    b = await _masuk(db, pid, "B", 60)
    with pytest.raises(HTTPException) as e:
        await fulfill_from_stock(so["id"], pid, 30, "Uji", roll_ids=[b["id"]])
    assert e.value.status_code == 409 and e.value.detail["code"] == "LOT_NEEDS_APPROVAL"
    assert await _pegang(db, so["id"]) == {"A": 50}
    assert not (await db.sales_orders.find_one({"id": so["id"]})).get("saga_lock")


async def test_roll_kiriman_pt_lain_untuk_pesanan_disaring_dan_dipegang(klien, db, h):
    """Barang antar-PT tiba untuk pesanan ini dalam dua lot: yang se-lot dicadangkan, sisanya ditahan untuk pesanan ini
    sampai toko setuju (tidak diserobot antrean lain)."""
    from services.backorder_service import _fill_order, auto_fulfill_backorders
    pid = await _kain(db, A=50)
    so = await _so(db, await _pesan(klien, h, await _toko(db), pid, 120, allow_backorder=True))
    lain = await _so(db, await _pesan(klien, h, await _toko(db, "allow_mixed"), pid, 40, allow_backorder=True))
    a, b = await _masuk(db, pid, "A", 30), await _masuk(db, pid, "B", 40)
    r = await _fill_order(so, pid, KSC, roll_ids=[a["id"], b["id"]], saring_lot=True)
    assert r["got"] == 30 and await _pegang(db, so["id"]) == {"A": 80}
    await auto_fulfill_backorders(pid, KSC)
    assert await _pegang(db, lain["id"]) == {}
    r = await klien.post(f"/api/sales-orders/{so['id']}/lot-approval", headers=h, json={"product_id": pid, **SETUJU})
    assert r.status_code == 200 and await _pegang(db, so["id"]) == {"A": 80, "B": 40}


async def test_roll_yang_ditahan_dilepas_saat_pesanan_batal_atau_kekurangan_terisi(klien, db, h):
    from services.backorder_service import _fill_order, auto_fulfill_backorders
    from services.roll_service import release_order_rolls
    pid = await _kain(db, A=50)
    so = await _so(db, await _pesan(klien, h, await _toko(db), pid, 80, allow_backorder=True))
    b = await _masuk(db, pid, "B", 40)
    await _fill_order(so, pid, KSC, roll_ids=[b["id"]], saring_lot=True)
    async def tahanan():
        return ((await db.inventory_rolls.find_one({"id": b["id"]})).get("earmarked_for") or {}).get("id")
    assert await tahanan() == so["id"]
    await _masuk(db, pid, "A", 30)                               # lot yang sama datang → kekurangan terisi, B bebas lagi
    await auto_fulfill_backorders(pid, KSC)
    assert await _pegang(db, so["id"]) == {"A": 80} and await tahanan() is None
    await db.inventory_rolls.update_one({"id": b["id"]}, {"$set": {"earmarked_for": {"type": "order", "id": so["id"], "source": "lot_approval"}}})
    await release_order_rolls(so["id"])
    assert await tahanan() is None


# ── ubah pesanan & ganti roll ───────────────────────────────────────────────────────────────────────────────────────
async def test_tambah_jumlah_lewat_ubah_pesanan_ikut_aturan(klien, db, h):
    from services import so_override_service as ov
    pid = await _kain(db, A=50)
    so = await _so(db, await _pesan(klien, h, await _toko(db), pid, 50))
    await _masuk(db, pid, "B", 60)
    await ov.apply(so["id"], {"lines": [{"product_id": pid, "quantity": 80}], "note": "toko menambah jumlah"},
                   {"id": "u", "name": "Uji", "role": "admin"})
    assert await _pegang(db, so["id"]) == {"A": 50}
    so = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    (bo,) = [b for b in so["backorders"] if b["status"] != "fulfilled"]
    assert (bo["backorder_qty"], bo["lot_hold"]["qty"]) == (30, 30)


async def test_ganti_roll_beda_lot_butuh_persetujuan_dan_ganti_seluruhnya_bebas(klien, db, h):
    pid = await _kain(db)
    a1, a2 = await _masuk(db, pid, "A", 50), await _masuk(db, pid, "A", 50)
    b, c = await _masuk(db, pid, "B", 50), await _masuk(db, pid, "C", 100)
    so = await _so(db, await _pesan(klien, h, await _toko(db), pid, 100,
                                    baris={"product_id": pid, "quantity": 100, "unit": "yard", "purchase_mode": "roll",
                                           "roll_lines": [{"roll_id": a1["id"], "take_qty": 0},
                                                          {"roll_id": a2["id"], "take_qty": 0}]}))
    url = f"/api/sales-orders/{so['id']}/items/{pid}/reallocate"
    isi = {"roll_lines": [{"roll_id": a1["id"], "take_qty": 0}, {"roll_id": b["id"], "take_qty": 50}]}
    r = await klien.post(url, headers=h, json=isi)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LOT_NEEDS_APPROVAL", r.text
    assert await _pegang(db, so["id"]) == {"A": 100} and not (await db.sales_orders.find_one({"id": so["id"]})).get("saga_lock")
    r = await klien.post(url, headers=h, json={"roll_lines": [{"roll_id": c["id"], "take_qty": 0}]})    # satu lot, semuanya diganti
    assert r.status_code == 200 and await _pegang(db, so["id"]) == {"C": 100}
    r = await klien.post(f"/api/sales-orders/{so['id']}/lot-approval", headers=h,
                         json={"product_id": pid, "lots": ["A", "B"], **SETUJU})
    assert r.status_code == 200, r.text
    r = await klien.post(url, headers=h, json=isi)
    assert r.status_code == 200 and await _pegang(db, so["id"]) == {"A": 50, "B": 50}


async def test_persetujuan_dengan_lot_pilihan_hanya_mencatat(klien, db, h):
    """Dari Ganti Roll: orang memilih rollnya sendiri sesudah ini, jadi server tidak mengisi otomatis lebih dulu."""
    pid = await _kain(db, A=60)
    so = await _so(db, await _pesan(klien, h, await _toko(db), pid, 100, allow_backorder=True))
    await _masuk(db, pid, "B", 80)
    r = await klien.post(f"/api/sales-orders/{so['id']}/lot-approval", headers=h, json={"product_id": pid, "lots": ["B"], **SETUJU})
    assert r.status_code == 200 and r.json()["filled_qty"] == 0, r.text
    assert await _pegang(db, so["id"]) == {"A": 60} and r.json()["order"]["lot_approvals"][0]["lots"] == ["B"]


async def test_calon_roll_menandai_lot_yang_butuh_persetujuan(klien, db, h):
    pid = await _kain(db, A=50)
    so = await _so(db, await _pesan(klien, h, await _toko(db), pid, 50))
    b = await _masuk(db, pid, "B", 60)
    r = await klien.get(f"/api/sales-orders/{so['id']}/items/{pid}/roll-candidates", headers=h)
    per = {x["id"]: x for x in r.json()["items"]}
    assert per[b["id"]]["eligible"] and per[b["id"]]["other_lot"] is True and r.json()["lot_rule"]["mode"] == "strict_single"


async def test_kalah_cepat_dari_pesanan_lain_pindah_ke_lot_yang_masih_cukup(klien, db, h, monkeypatch):
    """Dua pesanan serentak (ditemukan di MongoDB asli): yang kalah dulu memegang separuh lot A lalu menunggu, padahal
    lot B cukup untuk semuanya."""
    from services import roll_service
    pid = await _kain(db)
    a1, a2 = await _masuk(db, pid, "A", 50), await _masuk(db, pid, "A", 50)
    await _masuk(db, pid, "B", 50), await _masuk(db, pid, "B", 50)
    asli, serobot = roll_service._reserve_single_roll, {"habis": False}

    async def klaim(roll_id, order_id, *a):
        if roll_id == a2["id"] and not serobot["habis"]:         # pesanan lain lebih cepat mengambil roll A kedua
            serobot["habis"] = True
            await db.inventory_rolls.update_one({"id": roll_id}, {"$set": {"status": "reserved", "reserved_ref": {
                "type": "sales_order", "id": "so_lain"}}})
            return None
        return await asli(roll_id, order_id, *a)

    monkeypatch.setattr(roll_service, "_reserve_single_roll", klaim)
    so = await _so(db, await _pesan(klien, h, await _toko(db), pid, 100, allow_backorder=True))
    assert serobot["habis"] and await _pegang(db, so["id"]) == {"B": 100} and not so["has_backorder"]
    assert (await db.inventory_rolls.find_one({"id": a1["id"]}))["status"] == "available"


# ── konteks lengkap & izin ──────────────────────────────────────────────────────────────────────────────────────────
async def test_isi_otomatis_membawa_toko_dan_grade_baris(klien, db, h):
    """Dulu isi otomatis memanggil mesin tanpa toko dan tanpa grade pengganti: roll yang ditandai untuk toko lain /
    grade lain ikut terambil."""
    from services.backorder_service import auto_fulfill_backorders
    pid = await _kain(db)
    cus = await _toko(db, "allow_mixed")
    so = await _so(db, await _pesan(klien, h, cus, pid, 30, allow_backorder=True))
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"items.0.required_grade": "B"}})
    await _masuk(db, pid, "A", 30)                               # grade A: bukan pengganti yang sah
    assert (await auto_fulfill_backorders(pid, KSC))["qty_fulfilled"] == 0
    r = await _masuk(db, pid, "B", 30)
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"grade": "B", "earmarked_for": {"type": "customer", "id": cus["id"]}}})
    assert (await auto_fulfill_backorders(pid, KSC))["qty_fulfilled"] == 30


async def test_persetujuan_hanya_untuk_yang_boleh_mengubah_dan_pesanan_yang_masih_jalan(klien, db, h, sesi):
    cus, pid = await _toko(db), await _kain(db, A=120, B=80)
    so = await _so(db, await _pesan(klien, h, cus, pid, 200, lot_choice="split"))
    url, isi = f"/api/sales-orders/{so['id']}/lot-approval", {"product_id": pid, **SETUJU}
    assert (await klien.post(url, headers=await sesi("warehouse@kainnusantara.id"), json=isi)).status_code == 403
    manajer = await db.users.find_one({"email": "manager@kainnusantara.id"}, {"_id": 0})
    luar = {**manajer, "id": uid("usr"), "email": f"{uid('m')}@uji.id", "home_entity_id": "ent_kanda", "allowed_entity_ids": ["ent_kanda"]}
    await db.users.insert_one(dict(luar))
    assert (await klien.post(url, headers=await sesi(luar, entitas="ent_kanda"), json=isi)).status_code in (403, 404)
    penjual = {**(await db.users.find_one({"email": "sales@kainnusantara.id"}, {"_id": 0})), "id": uid("usr"), "email": f"{uid('s')}@uji.id"}
    await db.users.insert_one(dict(penjual))
    assert (await klien.post(url, headers=await sesi(penjual), json=isi)).status_code == 403     # bukan pesanan miliknya
    r = await klien.post(url, headers=h, json={**isi, "product_id": "bukan_barang_ini"})
    assert r.status_code == 404
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "cancelled"}})
    assert (await klien.post(url, headers=h, json=isi)).status_code == 409
    assert not (await db.sales_orders.find_one({"id": so["id"]})).get("lot_approvals")


async def test_pratinjau_menyebut_pilihan_lot(klien, db, h):
    cus, pid = await _toko(db), await _kain(db, A=120, B=80)
    r = await klien.post("/api/sales-orders/preview-lots", headers=h, json={
        "entity_id": KSC, "customer_id": cus["id"], "items": [{"product_id": pid, "quantity": 200, "unit": "yard"}]})
    d = r.json()
    assert d["requires_lot_choice"] is True and d["requires_confirmation"] is False
    assert [o["key"] for o in d["lot_options"]] == ["split", "approved_mix", "wait"]
    assert (d["lines"][0]["largest_lot_qty"], d["lines"][0]["lot_blocked_qty"]) == (120, 80)


def test_pembungkus_menolak_dipanggil_tanpa_konteks_pesanan():
    from services import alokasi_pesanan as ap
    with pytest.raises(TypeError):
        ap.KonteksPesanan(order_id="so1")                         # konteks setengah jadi tidak bisa dibuat


def test_penjaga_menolak_pemanggilan_langsung():
    import importlib.util
    from pathlib import Path
    p = Path(__file__).resolve().parents[2] / "scripts/guardrails/verify_alokasi_pesanan.py"
    spec = importlib.util.spec_from_file_location("verify_alokasi_pesanan", p)
    import sys
    sys.path.insert(0, str(p.parent))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.periksa() == []
    assert m.self_test() == 0
