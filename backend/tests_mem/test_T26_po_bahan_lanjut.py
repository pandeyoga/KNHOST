"""T-26 lanjutan — PO bahan order makloon sesudah lahir: ditolak atau dibatalkan, harga terakhir dari PO yang sah, PO yang dibuat sendiri,
order lama tanpa harga penilaian, dan siapa yang boleh membaca isi pembeliannya."""
import json

import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, uid, warna
from test_GB_G1H_order_menunggu import _isi, _lihat, _putus
from test_GB_G1H_persetujuan import JT, _aturan, orang  # noqa: F401
from test_T26_po_bahan_makloon import _batas, _beli, _buat, _gagalkan, _lagi, _po, _tanda, d  # noqa: F401

pytestmark = pytest.mark.anyio


async def _matikan(db, po, status):
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"status": status, "approval_status": status, "cancel_reason": "salah pemasok"}})


async def _baru(klien, h, db, d, **isi):  # noqa: F811
    r = await _buat(klien, h, await _beli(db, d, **isi))
    assert r.status_code == 200, r.text
    return r.json()


async def _po_lama(db, d, harga, *, unit="yard", qty=100, base=None, status="pending", pt=KSC, hari="2026-12-01", sup=None, **lain):  # noqa: F811
    p = {"id": uid("po"), "po_number": f"KSC/PO-{uid('n')[-4:]}", "entity_id": pt, "supplier_id": sup or d["sup"], "supplier_name": "Pemasok Bahan", "status": status,
         "created_at": f"{hari}T00:00:00+00:00", "items": [{"line_id": uid("l"), "product_id": d["m"], "sku": "X", "quantity": qty, "unit": unit, "quantity_base": base or qty, "price": harga}],
         "total_amount": harga * qty, **lain}
    await db.purchase_orders.insert_one(dict(p))
    return p


# ═══ 1. PO yang mati menandai ordernya lagi ═════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("status,kata", [("rejected", "ditolak"), ("cancelled", "dibatalkan")])
async def test_po_yang_ditolak_atau_dibatalkan_menandai_ordernya_lagi(klien, kepala_admin, db, d, status, kata):  # noqa: F811
    mko = await _baru(klien, kepala_admin, db, d)
    (lama,) = await _po(db, d)
    await _matikan(db, lama, status)
    daftar, rinci, antre = await _tanda(klien, kepala_admin, mko["id"])
    assert kata in daftar["sebab"] and lama["po_number"] in rinci["po_bahan_belum"]["sebab"] and len(antre) == 1
    assert (rinci["po_bahan_belum"]["isian"]["supplier_id"], rinci["po_bahan_belum"]["isian"]["material_price"]) == (d["sup"], 21000)
    r = await _lagi(klien, kepala_admin, mko["id"])
    assert r.status_code == 200 and r.json()["po_id"] not in ("", lama["id"]) and r.json()["po_bahan_belum"] is None, r.text
    kini = await _lihat(db, mko)
    assert kini["po_bahan_lama"] == [{"id": lama["id"], "number": lama["po_number"], "status": status}]              # riwayat PO lamanya tetap tercatat
    assert any(lama["po_number"] in t["note"] and kini["po_number"] in t["note"] for t in kini["timeline"])
    assert (await db.purchase_orders.find_one({"id": lama["id"]}, {"_id": 0}))["makloon_order_id"] == mko["id"]
    assert (await _lagi(klien, kepala_admin, mko["id"])).json()["po_id"] == kini["po_id"] and len(await _po(db, d)) == 2     # klik berikutnya tidak menambah


async def test_po_yang_barangnya_sudah_diterima_atau_masih_hidup_tidak_bertanda(klien, kepala_admin, db, d):  # noqa: F811
    mko = await _baru(klien, kepala_admin, db, d)
    (po,) = await _po(db, d)
    for status in ("waiting_approval", "pending", "partial", "completed", "closed_short"):
        await _matikan(db, po, status)
        assert (await _tanda(klien, kepala_admin, mko["id"]))[1]["po_bahan_belum"] is None, status
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"status": "rejected", "items.0.received_qty": 40}})
    assert (await _tanda(klien, kepala_admin, mko["id"]))[1]["po_bahan_belum"] is None


async def test_order_lama_yang_po_nya_mati_memakai_isi_po_itu(klien, kepala_admin, db, d):  # noqa: F811
    mko = await _baru(klien, kepala_admin, db, d)
    (lama,) = await _po(db, d)
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$unset": {"po_bahan": ""}})
    await _matikan(db, lama, "cancelled")
    isian = (await _tanda(klien, kepala_admin, mko["id"]))[1]["po_bahan_belum"]["isian"]
    assert (isian["supplier_id"], isian["material_price"], isian["material_unit"]) == (d["sup"], 21000, "yard")


# ═══ 2. Harga terakhir ══════════════════════════════════════════════════════════════════════════════════════════════
async def _harga(klien, h, db, d, **isi):  # noqa: F811
    """(jawaban, baris PO bahan yang lahir) untuk order yang harganya tidak diketik."""
    ada = {p["id"] for p in await _po(db, d)}
    r = await _buat(klien, h, await _beli(db, d, material_price=0, **isi))
    baru = [p for p in await _po(db, d) if p["id"] not in ada]
    return r, (baru[0]["items"][0] if baru else None)


async def test_harga_terakhir_dibaca_dari_po_yang_sah(klien, kepala_admin, db, d):  # noqa: F811
    await _po_lama(db, d, 18000, hari="2026-11-01")
    await _po_lama(db, d, 19000, hari="2026-11-20", discount_percent=0)
    await _po_lama(db, d, 11111, hari="2026-12-10", status="cancelled")
    await _po_lama(db, d, 12222, hari="2026-12-11", status="rejected")
    await _po_lama(db, d, 13333, hari="2026-12-12", pt="ent_kanda")
    await _po_lama(db, d, 14444, hari="2026-12-13", sup=uid("sup"))
    r, b = await _harga(klien, kepala_admin, db, d)
    assert r.status_code == 200 and b["price"] == 19000, r.text
    assert any("harga terakhir" in w for w in r.json()["warnings"])


@pytest.mark.parametrize("unit", ["bale", "roll"])
async def test_harga_per_bal_atau_roll_dihitung_ke_satuan_ordernya(klien, kepala_admin, db, d, unit):  # noqa: F811
    await _po_lama(db, d, 2_000_000, unit=unit, qty=5, base=500)      # 5 bal = 500 yard → Rp20.000/yard
    r, b = await _harga(klien, kepala_admin, db, d)
    assert r.status_code == 200 and (b["price"], b["unit"]) == (20000, "yard"), r.text


async def test_diskon_po_terakhir_ikut(klien, kepala_admin, db, d):  # noqa: F811
    p = await _po_lama(db, d, 20000)
    await db.purchase_orders.update_one({"id": p["id"]}, {"$set": {"items.0.discount_percent": 10}})
    _, b = await _harga(klien, kepala_admin, db, d)
    assert (b["price"], b["discount_percent"]) == (20000, 10)


async def test_sebab_yang_sebenarnya_disebut(klien, kepala_admin, db, d):  # noqa: F811
    async def kontrak(**isi):
        await db.supplier_contracts.delete_many({"partner_id": d["sup"]})
        await db.supplier_contracts.insert_one({"id": uid("ctr"), "contract_number": "KSC/SCT-UJI", "contract_type": "purchase", "partner_id": d["sup"], "product_id": d["m"],
                                                "status": "active", "entity_id": KSC, "tariff_rate": 5, "tariff_basis": "yard", "currency": "IDR", "created_at": now_iso(), **isi})
        return await _harga(klien, kepala_admin, db, d)
    r, b = await kontrak(currency="USD")
    assert r.status_code == 400 and "KSC/SCT-UJI" in r.json()["detail"] and "USD" in r.json()["detail"] and b is None, r.text
    r, b = await kontrak(tariff_basis="cone", tariff_rate=90000)
    assert r.status_code == 400 and "KSC/SCT-UJI" in r.json()["detail"] and "cone" in r.json()["detail"] and "belum ada" in r.json()["detail"] and b is None, r.text


# ═══ 3. Order lama ══════════════════════════════════════════════════════════════════════════════════════════════════
async def test_order_lama_tanpa_harga_penilaian_tetap_dinilai(klien, kepala_admin, db, d, orang, monkeypatch):  # noqa: F811
    from fastapi import HTTPException
    pulih = _gagalkan(monkeypatch, HTTPException(400, "gagal"))
    mko = await _baru(klien, kepala_admin, db, d, qty=3000)
    pulih()
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$unset": {"material_est_price": "", "approval_amount": ""}})
    await _aturan("purchase_requisition", (50 * JT, [orang["satu"]]))
    r = await _lagi(klien, kepala_admin, mko["id"], material_price=60000)          # Rp180 jt lebih, belum pernah disetujui
    assert r.status_code == 409 and "belum pernah disetujui" in r.json()["detail"] and await _po(db, d) == [], r.text
    await _aturan("purchase_requisition", (900 * JT, [orang["satu"]]))
    r = await _lagi(klien, kepala_admin, mko["id"], material_price=60000)
    assert r.status_code == 200 and (await _lihat(db, mko))["material_est_price"] == 60000, r.text


async def _tanpa_po(klien, h, db, d, **isi):  # noqa: F811
    mko = await _baru(klien, h, db, d, **isi)
    await db.purchase_orders.delete_many({"makloon_order_id": mko["id"]})
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$set": {"po_id": "", "po_number": ""}, "$unset": {"po_bahan": ""}})
    return mko


async def _calon(klien, h, mko):
    r = await klien.get(f"/api/makloon-orders/{mko['id']}/material-po/candidates", headers=h)
    assert r.status_code == 200, r.text
    return [x["id"] for x in r.json()["items"]]


async def test_menautkan_po_yang_dibuat_sendiri(klien, kepala_admin, db, d):  # noqa: F811
    mko = await _tanpa_po(klien, kepala_admin, db, d)
    cocok = await _po_lama(db, d, 20000)
    milik_lain = await _po_lama(db, d, 20000, makloon_order_id="mko_lain")
    dari_pr = await _po_lama(db, d, 20000, pr_id="pr_1", source="pr")
    bukan = [milik_lain, dari_pr, await _po_lama(db, d, 20000, status="cancelled"), await _po_lama(db, d, 20000, status="draft"), await _po_lama(db, d, 20000, pt="ent_kanda"),
             await _po_lama(db, d, 20000, qty=40), await _po_lama(db, d, 20000, po_type="blanket"), await _po_lama(db, d, 20000, status="completed"),
             await _po_lama(db, d, 20000, status="closed_short"), await _po_lama(db, d, 20000, special_order_ids=["sord_1"]), await _po_lama(db, d, 20000, special_order_id="sord_1")]
    sebagian = await _po_lama(db, d, 20000, status="partial")                       # sisanya tinggal 60 yard, ordernya butuh 100
    await db.purchase_orders.update_one({"id": sebagian["id"]}, {"$set": {"items.0.received_qty": 40}})
    bukan.append(sebagian)
    assert await _calon(klien, kepala_admin, mko) == [cocok["id"]]
    for p in bukan:
        r = await _lagi(klien, kepala_admin, mko["id"], po_id=p["id"])
        assert r.status_code == 409 and not (await _lihat(db, mko))["po_id"], (p["status"], r.text)
    n = len(await _po(db, d))
    r = await _lagi(klien, kepala_admin, mko["id"], po_id=cocok["id"])
    assert r.status_code == 200 and (r.json()["po_id"], r.json()["po_bahan_belum"]) == (cocok["id"], None), r.text
    assert (await db.purchase_orders.find_one({"id": cocok["id"]}, {"_id": 0}))["makloon_order_id"] == mko["id"] and len(await _po(db, d)) == n
    assert any("ditautkan" in t["note"] and cocok["po_number"] in t["note"] for t in (await _lihat(db, mko))["timeline"])
    lain = await _tanpa_po(klien, kepala_admin, db, d)
    assert await _calon(klien, kepala_admin, lain) == [] and (await _lagi(klien, kepala_admin, lain["id"], po_id=cocok["id"])).status_code == 409


async def test_yang_dihitung_sisa_yang_masih_akan_datang(klien, kepala_admin, db, d):  # noqa: F811
    mko = await _tanpa_po(klien, kepala_admin, db, d)
    po = await _po_lama(db, d, 20000, qty=150, status="partial")
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.received_qty": 40}})
    r = (await klien.get(f"/api/makloon-orders/{mko['id']}/material-po/candidates", headers=kepala_admin)).json()["items"]
    assert [(x["id"], x["quantity"], x["dari"]) for x in r] == [(po["id"], 110, "")]
    tunggu = await _po_lama(db, d, 20000, status="waiting_approval")                # belum disetujui: datangnya sesudah disetujui, dan bertanda lagi bila ditolak
    assert set(await _calon(klien, kepala_admin, mko)) == {po["id"], tunggu["id"]}


async def _batal(klien, h, mko):
    r = await klien.post(f"/api/makloon-orders/{mko['id']}/cancel", headers=h, json={"reason": "mitra berhenti"})
    assert r.status_code == 200, r.text


async def test_po_dari_order_yang_dibatalkan_dipakai_penggantinya_satu_kali(klien, kepala_admin, db, d):  # noqa: F811
    asal = await _baru(klien, kepala_admin, db, d)
    (po,) = await _po(db, d)
    pengganti, lain = await _tanpa_po(klien, kepala_admin, db, d), await _tanpa_po(klien, kepala_admin, db, d)
    assert await _calon(klien, kepala_admin, pengganti) == []                        # order asalnya masih berjalan
    await _batal(klien, kepala_admin, asal)
    (c,) = (await klien.get(f"/api/makloon-orders/{pengganti['id']}/material-po/candidates", headers=kepala_admin)).json()["items"]
    assert (c["id"], c["dari"]) == (po["id"], asal["mko_number"])
    r = await _lagi(klien, kepala_admin, pengganti["id"], po_id=po["id"])
    assert r.status_code == 200 and r.json()["po_id"] == po["id"], r.text
    kini = await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})
    assert kini["makloon_order_id"] == pengganti["id"] and [(x["id"], x["number"]) for x in kini["makloon_order_asal"]] == [(asal["id"], asal["mko_number"])]
    baru = await _lihat(db, pengganti)
    assert baru["po_bahan_dari"] == {"id": asal["id"], "number": asal["mko_number"]} and any(asal["mko_number"] in t["note"] and po["po_number"] in t["note"] for t in baru["timeline"])
    assert any(pengganti["mko_number"] in t["note"] for t in (await _lihat(db, asal))["timeline"])      # order lamanya tahu bahannya ke mana
    assert await _calon(klien, kepala_admin, lain) == [] and (await _lagi(klien, kepala_admin, lain["id"], po_id=po["id"])).status_code == 409
    assert len(await _po(db, d)) == 1


async def test_order_baru_bisa_langsung_memakai_po_yang_sudah_ada(klien, kepala_admin, db, d):  # noqa: F811
    """Order penggantinya tidak membeli bahan yang sama dua kali."""
    asal = await _baru(klien, kepala_admin, db, d)
    (po,) = await _po(db, d)
    await _batal(klien, kepala_admin, asal)
    cari = {"product_id": d["m"], "qty": 100, "unit": "yard", "entity_id": KSC}
    r = await klien.get("/api/makloon-orders/material-po/candidates", headers=kepala_admin, params=cari)
    assert r.status_code == 200 and [(x["id"], x["dari"]) for x in r.json()["items"]] == [(po["id"], asal["mko_number"])], r.text
    isi = await _beli(db, d, supplier_id="", supplier_name="", material_price=0, material_po_id=po["id"])
    assert not [x for x in (await klien.post("/api/makloon-orders/chain-check", headers=kepala_admin, json=isi)).json()["syarat"] if x["kunci"] == "po_bahan"]
    r = await _buat(klien, kepala_admin, isi)
    assert r.status_code == 200 and (r.json()["po_id"], r.json()["po_bahan_belum"]) == (po["id"], None), r.text
    assert len(await _po(db, d)) == 1 and (await _lihat(db, r.json()))["material_est_price"] == 21000
    r = await _buat(klien, kepala_admin, isi)                                          # sudah dipakai: ditolak sebelum ordernya tersimpan
    assert r.status_code == 409 and await db.makloon_orders.count_documents({"material_product_id": d["m"]}) == 2, r.text


async def test_po_pilihan_menunggu_persetujuan_ordernya(klien, kepala_admin, db, d, orang):  # noqa: F811
    asal = await _baru(klien, kepala_admin, db, d, qty=3000)
    (po,) = await _po(db, d)
    await _batal(klien, kepala_admin, asal)
    await _aturan("purchase_requisition", (50 * JT, [orang["satu"]]))
    mko = (await _buat(klien, kepala_admin, await _beli(db, d, 3000, material_po_id=po["id"]))).json()
    assert mko["approval_status"] == "pending" and not mko["po_id"]
    assert (await _putus(klien, orang["h_a"], mko)).status_code == 200
    assert (await _lihat(db, mko))["po_id"] == po["id"] and len(await _po(db, d)) == 1


async def test_menautkan_po_juga_dinilai_terhadap_persetujuannya(klien, kepala_admin, db, d, orang):  # noqa: F811
    mko = await _tanpa_po(klien, kepala_admin, db, d, qty=3000)
    await _aturan("purchase_requisition", (90 * JT, [orang["satu"]]))
    mahal = await _po_lama(db, d, 60000, qty=3000)
    r = await _lagi(klien, kepala_admin, mko["id"], po_id=mahal["id"])
    assert r.status_code == 409 and "nilai order menjadi Rp 207.000.000" in r.json()["detail"], r.text
    assert not (await db.purchase_orders.find_one({"id": mahal["id"]}, {"_id": 0})).get("makloon_order_id")


# ═══ 4. Siapa yang membaca isi pembeliannya ═════════════════════════════════════════════════════════════════════════
RAHASIA = ("Pemasok Bahan", "21777", "21.777")


async def _baca_semua(klien, db, h, mko, aktor):
    """{pembaca: isi yang diterimanya}: layar, meja, jejak, ekspor server, cetakan SPK, Tanya KN, dan pemberitahuan."""
    from services import ai_tools, pdf_resolvers
    from test_G3C_T10_tanya_kn import _ctx
    order, out = await _lihat(db, mko), {}
    for alamat in ("/api/makloon-orders", "/api/makloon-orders?page=1&page_size=50", f"/api/makloon-orders/{mko}", f"/api/makloon-orders/{mko}/shipments", "/api/desks/me", "/api/md/desk",
                   "/api/notifications", "/api/saga-locks", f"/api/makloon-orders/{mko}/material-po/candidates", f"/api/documents/trace/makloon_order/{mko}",
                   f"/api/documents/refs/makloon_order/{mko}", f"/api/documents/kejadian/makloon_order/{mko}"):
        r = await klien.get(alamat, headers=h)
        assert r.status_code in (200, 403), (alamat, r.status_code, r.text[:200])
        out[alamat] = r.text if r.status_code == 200 else ""
    from services.export_registry import DATASETS   # ekspornya sendiri dijalankan di MongoDB asli (`tests/test_bp_T26_…`)
    ds = next(x for x in (DATASETS.values() if isinstance(DATASETS, dict) else DATASETS) if x["id"] == "makloon_orders")
    assert not [c["key"] for c in ds["columns"] if any(k in c["key"] for k in ("po_bahan", "approval", "est_price", "supplier"))]
    out["cetakan SPK"] = json.dumps(await pdf_resolvers.resolve_makloon_spk(order, db), default=str, ensure_ascii=False)
    kn = await ai_tools.get_document({"doc_type": "makloon_order", "number": order["mko_number"]}, aktor, await _ctx(aktor))
    out["Tanya KN"] = json.dumps(kn, default=str, ensure_ascii=False)
    out["pemberitahuan"] = json.dumps(await db.notifications.find({"$or": [{"recipient_user": aktor["id"]}, {"recipient_role": aktor["role"]}]}, {"_id": 0}).to_list(None), default=str, ensure_ascii=False)
    for wajib in ("/api/makloon-orders", f"/api/makloon-orders/{mko}", "/api/desks/me", "cetakan SPK", "Tanya KN"):
        assert order["mko_number"] in out[wajib] or wajib == "/api/desks/me" and out[wajib], wajib
    return out


@pytest.mark.parametrize("peran", ["sales", "sales_admin"])
@pytest.mark.parametrize("keadaan", ["jadi", "gagal", "menunggu", "sedang", "mati"])
async def test_yang_tidak_boleh_melihat_po_tidak_menerima_isinya(klien, kepala_admin, db, d, orang, akun, sesi, monkeypatch, peran, keadaan):  # noqa: F811
    from fastapi import HTTPException
    if keadaan == "gagal":
        _gagalkan(monkeypatch, HTTPException(400, "Pemasok Bahan sudah tidak menjual, Rp 21.777"))
    if keadaan == "menunggu":
        await _aturan("purchase_requisition", (1, [orang["satu"]]))
    mko = await _baru(klien, kepala_admin, db, d, material_price=21777)
    if keadaan == "sedang":
        from services import atomic_claim as saga
        isian = (await _lihat(db, mko))["po_bahan"]["isian"]
        await db.makloon_orders.update_one({"id": mko["id"]}, {"$set": {"po_id": "", "saga_lock": saga.kunci_baru("mko_po_bahan", "Budi", {"isian": isian, "pelaku": "Budi"})}})
    if keadaan == "mati":
        await _matikan(db, (await _po(db, d))[0], "rejected")
    aktor = await akun(peran)
    h = await sesi(aktor)
    for alamat, isi in (await _baca_semua(klien, db, h, mko["id"], aktor)).items():
        jejak = "/documents/trace/" in alamat   # K-18: Jejak dokumen menyembunyikan nominalnya; nama pemasok di sana mengikuti `field_visibility.supplier`
        for rahasia in RAHASIA[1:] if jejak else (*RAHASIA, d["sup"]):
            assert rahasia not in isi, (peran, keadaan, alamat, rahasia)
    rinci = (await klien.get(f"/api/makloon-orders/{mko['id']}", headers=h)).json()
    assert rinci["mko_number"] == mko["mko_number"] and bool(rinci["po_bahan_belum"]) == (keadaan in ("gagal", "sedang", "mati"))
    if rinci["po_bahan_belum"]:
        assert rinci["po_bahan_belum"]["isian"] is None and rinci["po_bahan_belum"]["sebab"]
    admin = (await klien.get(f"/api/makloon-orders/{mko['id']}", headers=kepala_admin)).text
    assert "Pemasok Bahan" in admin and "21777" in admin, "yang berhak tetap membacanya"


async def test_isian_yang_tidak_tampil_tidak_hilang_saat_dikirim_kosong(klien, kepala_admin, db, d, akun, sesi, monkeypatch):  # noqa: F811
    """Peran buatan yang boleh membuat order tetapi tidak melihat PO: formulirnya kosong, dan PO-nya tetap memakai isian semula."""
    import dependencies
    from fastapi import HTTPException
    pulih = _gagalkan(monkeypatch, HTTPException(400, "gagal"))
    mko = await _baru(klien, kepala_admin, db, d, material_price=21777)
    pulih()
    asli = dependencies.has_permission

    async def punya(aktor, sumber, aksi):
        return True if (aktor or {}).get("role") == "sales" and (sumber, aksi) == ("makloon_order", "create") else await asli(aktor, sumber, aksi)
    monkeypatch.setattr(dependencies, "has_permission", punya)
    import routers.makloon_orders as rmo
    minta = rmo.require_permission

    async def wajib(request, sumber, aksi, *a, **k):
        return await minta(request, sumber, "view" if (sumber, aksi) == ("makloon_order", "create") else aksi, *a, **k)
    monkeypatch.setattr(rmo, "require_permission", wajib)
    h = await sesi(await akun("sales"))
    r = await klien.post(f"/api/makloon-orders/{mko['id']}/material-po", headers=h, json={"supplier_id": "", "supplier_name": "", "material_price": 0, "expected_delivery_date": ""})
    assert r.status_code == 200 and r.json()["po_id"] and not any(x in r.text for x in RAHASIA), r.text
    (po,) = await _po(db, d)
    assert (po["supplier_id"], po["items"][0]["price"]) == (d["sup"], 21777)


async def test_satu_pintu_saringan(db):
    """Isian pembelian order makloon hanya dibaca `makloon_po_bahan`; pembaca lain memakai keadaannya."""
    import pathlib
    import re
    akar = pathlib.Path(__file__).resolve().parents[1]
    boleh = {"services/makloon_po_bahan.py", "services/beli_tertutup.py", "services/makloon_persetujuan.py", "services/makloon_order_service.py", "services/isian_tersembunyi.py"}
    pola = re.compile(r"""["'](?:po_bahan|material_po)["']""")
    lain = [str(f.relative_to(akar)) for m in ("services", "routers") for f in (akar / m).glob("*.py") if pola.search(f.read_text(encoding="utf-8"))]
    nama_antrean = {"services/work_desk_service.py", "services/kunci_kerja.py", "services/desk_queue_access.py", "services/kelompok_antrean.py"}   # `po_bahan` = nama antrean meja, bukan isiannya
    assert sorted(set(lain) - boleh - nama_antrean) == []
    assert json.dumps(sorted(boleh))
