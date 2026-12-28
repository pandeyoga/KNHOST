"""G2-A T3 (10-DP-05, keputusan pemilik M4 "tidak bisa") — harga, jumlah, dan termin pesanan tidak bisa diubah selama
instruksi bayar berlaku atau laporan bayar menunggu.

Rencana `docs/superpowers/plans/2026-11-29-g2-a-instruksi-bayar.md` Task 3. Satu penilai
`payment_code_service.alasan_kunci_ubah(order)` ("" = boleh) dipakai pratinjau/usul amandemen (termasuk usul harga dari
override), putus amandemen, override jumlah/baris/termin, dan `change-context` (layar). Pengaturan
`sales.ubah_pesanan_sesudah_instruksi_bayar` (`tolak` · `boleh`, bawaan `tolak` = keputusan M4); laporan bayar yang
menunggu selalu mengunci.

Persiapan (alur API): rekening penerimaan transfer A tampil di dokumen; pesanan CBD 100 m × Rp10.000 lewat
`POST /api/sales-orders` + "Periksa & lepas" (→ `approved` + kode bayar + instruksi transfer berlaku); laporan bayar
dibuat Admin Sales dan ditolak Finance; amandemen, override, dan pengaturan lewat API/layanan. Pelanggan, produk, gudang,
roll = FIXTURE.

Hitung tangan: kode KN-xxxxx Rp1.000.000 (100 % × Rp1.000.000) → pesan menyebut "Rp 1.000.000".
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso
from pembantu import koreksi_pesanan

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
KUNCI = "sales.ubah_pesanan_sesudah_instruksi_bayar"
TANPA_PPN = {"tax_override": "non_ppn", "tax_override_reason": "uji G2A T3 tanpa PPN"}
PDF = b"%PDF-1.4\n" + b"0" * 2048
_n = itertools.count(1)


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_g2a_t3"))
    yield
    mp.undo()


def _id(awal: str) -> str:
    return f"{awal}_g2a3_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    akun_ent = {}
    for ent, nomor in ((KSC, "333-444-5555"), (KANDA, "333-444-6666")):
        h = kepala_admin if ent == KSC else await sesi("admin@kainnusantara.id", entitas=KANDA)
        r = await klien.post("/api/bank-accounts", headers=h, json={
            "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
            "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"],
            "name": f"BCA G2A T3 {ent}", "account_number": nomor, "holder_name": "PT Uji", "show_on_documents": True,
            "entity_id": ent})
        assert r.status_code == 200, r.text
        cus, adr, prd, wid = _id("cus"), _id("adr"), _id("prd"), _id("wh")
        await db.customers.insert_one({"id": cus, "name": f"Toko G2A T3 {ent}", "entity_id": ent, "status": "active",
                                       "addresses": [{"id": adr, "label": "Utama", "city": "Bandung",
                                                      "address": "Jl. Uji 3", "recipient_name": "Bu Uji",
                                                      "phone": "081200000003"}]})
        await db.products.insert_one({"id": prd, "sku": f"G2A3-{ent}", "name": f"Kain G2A T3 {ent}", "price": 10000,
                                      "base_unit": "meter", "status": "active", "lifecycle": "produksi",
                                      "category": "uji"})
        await db.warehouses.insert_one({"id": wid, "name": f"Gudang G2A T3 {ent}", "entity_id": ent,
                                        "city": "Bandung"})
        akun_ent[ent] = {"A": r.json()["id"], "cus": cus, "adr": adr, "prd": prd, "wid": wid, "h": h}
    sa, fin = await akun("sales_admin"), await akun("finance")
    return {"h": kepala_admin, "e": akun_ent, "h_sa": await sesi(sa), "h_fin": await sesi(fin)}


async def _so(db, oid: str) -> dict:
    return await db.sales_orders.find_one({"id": oid}, {"_id": 0})


async def _pesan(klien, db, siap, ent: str = KSC, *, transfer: bool = True, periksa: bool = True,
                 termin: str = "CBD") -> dict:
    e = siap["e"][ent]
    await db.inventory_rolls.insert_one({
        "id": _id("roll"), "roll_no": f"R-G2A3-{next(_n)}", "product_id": e["prd"], "owner_entity_id": ent,
        "warehouse_id": e["wid"], "status": "available", "active_movement": None, "length_remaining": 100.0,
        "lot": "L-G2A3", "created_at": now_iso()})
    body = {"customer_id": e["cus"], "shipping_address_id": e["adr"], "entity_id": ent, "payment_term_code": termin,
            "items": [{"product_id": e["prd"], "quantity": 100, "unit": "meter"}], **TANPA_PPN}
    if transfer:
        body.update({"payment_method_code": "transfer", "receiving_account_id": e["A"]})
    r = await klien.post("/api/sales-orders", headers=e["h"], json=body)
    assert r.status_code == 200, r.text
    so = r.json()
    if periksa:
        r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=e["h"], json={"note": "uji"})
        assert r.status_code == 200, r.text
        assert (await _so(db, so["id"]))["status"] == "approved"
    return await _so(db, so["id"])


def _ubah_harga(siap, so, ent=KSC, harga=9000) -> dict:
    return {"doc_type": "sales_order", "doc_id": so["id"], "reason_code": "price_correction",
            "changes": [{"product_id": siap["e"][ent]["prd"], "field": "price", "to": harga}],
            "note": "Harga yang disepakati"}


async def _pratinjau(klien, siap, so, ent=KSC, **lain):
    return await koreksi_pesanan(klien, aksi="change-preview", headers=siap["e"][ent]["h"], json=_ubah_harga(siap, so, ent, **lain))


async def _kode(db, so) -> dict:
    return await db.payment_codes.find_one({"order_id": so["id"]}, {"_id": 0})


def _teks(r) -> str:
    d = r.json().get("detail")
    return d if isinstance(d, str) else str(d)


async def _atur(nilai, ent=None):
    from services import config_resolver as resolver
    if ent:
        await resolver.set_value(KUNCI, nilai, scope_type="entity", scope_id=ent, actor="uji", reason="uji G2A T3")
    else:
        await resolver.set_value(KUNCI, nilai, actor="uji", reason="uji G2A T3")


async def test_G2A_T3_U1_laporan_menunggu_mengunci(klien, db, siap):
    so = await _pesan(klien, db, siap, transfer=False)   # tanpa instruksi transfer: yang mengunci hanya laporannya
    e = siap["e"][KSC]
    r = await klien.post(f"/api/sales-orders/{so['id']}/payment-reports", headers=siap["h_sa"], json={
        "amount": 1_000_000, "transfer_date": "2026-11-28", "account_id": e["A"], "method": "transfer",
        "reference_no": f"TRF-G2A3-{next(_n)}", "note": "uji"})
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await _pratinjau(klien, siap, so)
    assert r.status_code == 400, r.text
    assert rep["number"] in _teks(r) and "menerima atau menolaknya" in _teks(r), _teks(r)
    r = await klien.post(f"/api/payment-reports/{rep['id']}/tolak", headers=siap["h_fin"],
                         json={"reason": "Bukti transfer tidak terbaca"})
    assert r.status_code == 200, r.text
    r = await _pratinjau(klien, siap, so)
    assert r.status_code == 200, r.text


async def test_G2A_T3_U2_U3_instruksi_berlaku_mengunci_per_pt(klien, db, siap):
    so = await _pesan(klien, db, siap)
    kode = await _kode(db, so)
    r = await _pratinjau(klien, siap, so)
    assert r.status_code == 400, r.text
    t = _teks(r)
    assert kode["code"] in t and "Rp 1.000.000" in t, t
    assert "batal pesanan" in t and "nota" in t, "jalan keluar disebut"
    r = await koreksi_pesanan(klien, headers=siap["h"], json=_ubah_harga(siap, so))
    assert r.status_code == 400 and await db.doc_amendments.count_documents({"doc_id": so["id"]}) == 0

    so_kanda = await _pesan(klien, db, siap, KANDA)
    await _atur("boleh", KSC)
    try:
        r = await _pratinjau(klien, siap, so)
        assert r.status_code == 200, r.text
        r = await _pratinjau(klien, siap, so_kanda, KANDA)
        assert r.status_code == 400, "PT lain tidak ikut berubah"
    finally:
        await _atur("tolak", KSC)


async def test_G2A_T3_U4_override_jumlah_ditolak_alamat_boleh(klien, db, siap):
    so = await _pesan(klien, db, siap)
    e = siap["e"][KSC]
    sebelum = await _so(db, so["id"])
    r = await klien.post(f"/api/sales-orders/{so['id']}/changes", headers=siap["h"], json={
        "note": "Pelanggan kurangi jumlah", "header": {},
        "lines": [{"product_id": e["prd"], "quantity": 80}], "add_items": []})
    assert r.status_code == 400 and (await _kode(db, so))["code"] in _teks(r), r.text
    assert (await _so(db, so["id"]))["grand_total"] == sebelum["grand_total"]
    r = await klien.post(f"/api/sales-orders/{so['id']}/changes", headers=siap["h"], json={
        "note": "Pelanggan minta termin lain", "header": {"payment_term_code": "DP50"}, "lines": [], "add_items": []})
    assert r.status_code == 400, "termin mengubah nominal instruksi"
    r = await klien.post(f"/api/sales-orders/{so['id']}/changes", headers=siap["h"], json={
        "note": "Catatan kirim pagi", "header": {"notes": "Kirim pagi"}, "lines": [], "add_items": []})
    assert r.status_code == 200, r.text
    r = await klien.get(f"/api/sales-orders/{so['id']}/change-context", headers=siap["h"])
    assert r.status_code == 200 and (await _kode(db, so))["code"] in r.json()["value_locked_reason"], r.text


async def test_G2A_T3_U5_usulan_lama_diputus_sesudah_instruksi(klien, db, siap):
    from services import amendment_service as amds
    so = await _pesan(klien, db, siap, periksa=False)   # `reserved`: belum ada kode bayar
    assert await _kode(db, so) is None
    sales = await db.users.find_one({"email": "sales@kainnusantara.id"}, {"_id": 0})
    amd = await amds.propose("sales_order", so["id"], "customer_negotiation",
                             [{"product_id": siap["e"][KSC]["prd"], "field": "price", "to": 5000}],
                             {"id": sales["id"], "name": sales["name"], "role": sales["role"]}, note="Nego pelanggan")
    assert amd["status"] == "pending_approval", amd["status"]
    r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=siap["h"], json={"note": "uji"})
    assert r.status_code == 200 and await _kode(db, so), "kode bayar lahir saat disetujui"
    r = await klien.post(f"/api/amendments/{amd['id']}/decision", headers=siap["h"],
                         json={"action": "approve", "note": "ok"})
    assert r.status_code == 400 and (await _kode(db, so))["code"] in _teks(r), r.text
    assert (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval"
    r = await klien.post(f"/api/amendments/{amd['id']}/decision", headers=siap["h"],
                         json={"action": "reject", "note": "Instruksi bayar sudah dikirim"})
    assert r.status_code == 200, r.text


async def test_G2A_T3_U6_tanpa_instruksi_tidak_terkunci(klien, db, siap):
    from services import payment_code_service as pcs
    so = await _pesan(klien, db, siap, transfer=False)
    assert await _kode(db, so) and await pcs.alasan_kunci_ubah(so) == ""
    so2 = await _pesan(klien, db, siap)
    await db.sales_orders.update_one({"id": so2["id"]}, {"$set": {"payments": [{"id": _id("pay"), "kind": "kas",
                                                                                "amount": 1_000_000}],
                                                                   "paid_total": 1_000_000}})   # FIXTURE: lunas
    assert await pcs.alasan_kunci_ubah(await _so(db, so2["id"])) == "", "instruksi yang sudah dibayar tidak berlaku"


async def test_G2A_T3_U7_kunci_terdaftar(db):
    import config_registry
    from services import config_resolver as resolver
    e = config_registry.require(KUNCI)
    assert (e["type"], e["default"]) == ("enum", "tolak"), e
    assert {o["value"] for o in e["options"]} == {"tolak", "boleh"}
    assert e["risk"] == "high" and e["requires_reason"] is True
    with pytest.raises(Exception):
        await resolver.set_value(KUNCI, "kadang", actor="uji", reason="uji G2A T3")
    assert await resolver.value_of(KUNCI, {"entity_id": KSC}) == "tolak"



# ── Perbaikan putaran 1 (C-1, keputusan lead): kunci hanya instruksi tingkat pesanan (CBD/DP) sebelum dilepas ──────
async def test_G2A_T3_U8_tempo_terkirim_kode_sj_aktif_tidak_mengunci_nota(klien, db, siap, monkeypatch):
    """Pesanan NET30 terkirim sebagian (alur nyata BTP-4: jurnal SJ → jadwal → kode baris SJ), bertransfer ke rekening
    tampil di dokumen (FIXTURE cara bayar) → instruksi SJ berlaku, tetapi koreksi harga lewat nota kredit tetap boleh."""
    from services import payment_code_service as pcs
    from test_BTP4_tutup_sisa import _kirim_sebagian
    pid, wid = _id("prd"), _id("wh")
    await db.products.insert_one({"id": pid, "name": "Kain Uji BTP4", "sku": "SKU-G2A3-SJ", "base_unit": "meter",
                                  "harga_pokok": 60_000, "price": 100_000.0, "is_active": True})
    await db.warehouses.insert_one({"id": wid, "name": "Gudang G2A3 SJ", "entity_id": KSC, "is_active": True,
                                    "created_at": now_iso()})
    sales = await db.users.find_one({"email": "sales@kainnusantara.id"}, {"_id": 0})
    k = await _kirim_sebagian(klien, db, {"h": siap["h"], "pid": pid, "wid": wid, "sales": sales}, monkeypatch)
    so = k["so"]
    e = siap["e"][KSC]
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {   # FIXTURE: instruksi transfer ke rekening A
        "payment_method_code": "transfer", "receiving_account_id": e["A"],
        "receiving_account": {"bank_name": "BCA", "account_number": "333-444-5555", "holder_name": "PT Uji"}}})
    so = await _so(db, so["id"])
    kode = await db.payment_codes.find_one({"order_id": so["id"], "line_id": {"$nin": ["", None]}}, {"_id": 0})
    assert kode and kode["status"] == "aktif", kode
    assert [it["pay_code"] for it in (await pcs.instruction_for(so))["items"]] == [kode["code"]]
    assert await pcs.alasan_kunci_ubah(so) == ""
    body = {"doc_type": "sales_order", "doc_id": so["id"], "reason_code": "price_correction",
            "changes": [{"product_id": pid, "field": "price", "to": 90_000}], "note": "Harga kontrak Rp90.000/m"}
    r = await koreksi_pesanan(klien, aksi="change-preview", headers=siap["h"], json=body)
    assert r.status_code == 200 and r.json()["issued"] is True and r.json()["method"] == "credit_note", r.text
    r = await koreksi_pesanan(klien, headers=siap["h"], json=body)
    assert r.status_code == 200, r.text


async def test_G2A_T3_U9_dp_disetujui_kode_uang_muka_mengunci(klien, db, siap):
    so = await _pesan(klien, db, siap, termin="DP50")
    kode = await _kode(db, so)
    assert kode and kode["order_level"] and kode["amount"] == 500_000, kode
    r = await _pratinjau(klien, siap, so)
    assert r.status_code == 400 and kode["code"] in _teks(r) and "Rp 500.000" in _teks(r), r.text


async def test_G2A_T3_U10_cbd_sudah_dilepas_tanpa_lunas_tidak_mengunci(klien, db, siap):
    """CBD dilepas ke gudang lewat pengecualian berizin "kirim tanpa lunas": kode pesanan masih aktif, tetapi pesanan
    sudah dilepas → tidak mengunci (keputusan lead: hanya sebelum dilepas/dikirim)."""
    so = await _pesan(klien, db, siap)
    r = await klien.post(f"/api/sales-orders/{so['id']}/dispatch-payment-release", headers=siap["h"],
                         json={"reason": "uji G2A T3 kirim tanpa lunas"})
    assert r.status_code == 200, r.text
    if (await _so(db, so["id"]))["status"] == "approved":   # "Periksa & lepas" sudah diminta → biasanya lepas otomatis
        r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=siap["h"], json={})
        assert r.status_code == 200, r.text
    assert (await _so(db, so["id"]))["status"] == "confirmed"
    assert (await _kode(db, so))["status"] == "aktif"
    r = await _pratinjau(klien, siap, so)
    assert r.status_code == 200, r.text
