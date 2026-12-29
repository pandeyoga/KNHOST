"""PP-28, tinjauan 29 Des — izin manajer yang bertumpu pada giro gugur bersama gironya; batas waktu dan lepas otomatis ditentukan hasil akhirnya
(pesanan memegang roll lagi), dari pintu mana pun; pesanan khusus yang dipesan ulang turun sendiri; dan kalimat yang tidak menyuruh membeli
barang yang ada di rak."""
import pytest

from core_utils import now_iso
from pembantu_c5 import (JUTA, KSC, _barang, _bayar, _biasa, _dipesan, _id, _lepas, _n, _pesan, _pesanan_khusus, _so, _toko, _tugas, siap)  # noqa: F401
from test_PP28_satu_gerbang import _butuh_persetujuan, _giro, _jam, _lepas_semua, _pesan_ulang, _putuskan, _roll, _sapu, giro_boleh  # noqa: F401

pytestmark = pytest.mark.anyio


async def _izin(klien, siap, oid: str, alasan: str = "giro bank besar, toko lama") -> None:
    r = await klien.post(f"/api/sales-orders/{oid}/dispatch-payment-release", headers=siap["h"], json={"reason": alasan})
    assert r.status_code == 200, r.text


async def _nilai(db, oid: str) -> dict:
    from services import dispatch_payment_gate as dpg
    return await dpg.evaluate(await _so(db, oid))


async def _batal(siap, rc: dict) -> None:
    from services import ar_receipt_service as ars
    await ars.void_receipt(rc["id"], siap["finance"], "giro ditolak bank")


# ── 1. izin yang bertumpu pada giro ──────────────────────────────────────────────────────────────────────────────────
async def test_giro_ditolak_sesudah_diizinkan_sisanya_tertahan_dan_dikabari(klien, db, siap, giro_boleh):
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    rc = await _giro(siap, cus, oid, JUTA)
    await _izin(klien, siap, oid)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"status": "partially_shipped"}})
    assert not (await _nilai(db, oid))["blocked"]
    pemberi = (await _so(db, oid))["dispatch_payment_release"]["by_id"]
    await _batal(siap, rc)
    st = await _nilai(db, oid)
    assert st["blocked"] and st["paid"] == 0 and st["released"] is None and st["release_exceeded"]["sebab"] == "giro", st
    assert "gugur" in st["message"] and "hanya sampai kekurangan" not in st["message"]
    await db.ar_receipts.update_one({"id": rc["id"]}, {"$set": {"status": "posted"}})   # server mati sesudah nilainya dibalik, sebelum kwitansinya batal
    assert (await _nilai(db, oid))["blocked"], "tidak ada celah berangkat di tengah pembatalan"
    await db.ar_receipts.update_one({"id": rc["id"]}, {"$set": {"status": "void"}})
    kabar = await db.notifications.find({"doc_id": oid, "type": "izin_giro_gugur"}).to_list(None)
    penerima = [k["recipient_user"] for k in kabar]
    assert pemberi in penerima and siap["finance"]["id"] in penerima and len(penerima) == len(set(penerima)), penerima
    await _izin(klien, siap, oid, "pemiliknya menjamin sendiri")            # izin baru, dengan melihat keadaan yang sekarang
    assert not (await _nilai(db, oid))["blocked"]
    await _bayar(siap, cus, oid, JUTA)
    assert not (await _nilai(db, oid))["blocked"]


async def test_giro_pengganti_perlu_izin_baru_transfer_pengganti_tidak(klien, db, siap, giro_boleh):
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    a, b = await _giro(siap, cus, oid, 400_000), await _giro(siap, cus, oid, 600_000)
    await _izin(klien, siap, oid)
    await _batal(siap, a)
    assert (await _nilai(db, oid))["blocked"]
    await _giro(siap, cus, oid, 400_000)
    st = await _nilai(db, oid)
    assert st["blocked"] and st["release_exceeded"], "giro baru belum pernah dilihat pemberi izinnya"
    await _batal(siap, {"id": (await db.ar_receipts.find_one({"allocations.order_id": oid, "status": {"$ne": "void"}, "amount": 400_000}))["id"]})
    await _bayar(siap, cus, oid, 400_000)
    st = await _nilai(db, oid)
    assert not st["blocked"] and st["released"] and st["shortfall"] == 600_000, "bagian yang batal sudah diganti uang; sisanya giro yang sama"
    assert b["id"]


async def test_izin_yang_alasannya_bukan_giro_tidak_ikut_gugur(klien, db, siap, giro_boleh):
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    await _izin(klien, siap, oid, "pemilik toko dijamin direktur")
    rc = await _giro(siap, cus, oid, JUTA)
    await _batal(siap, rc)
    st = await _nilai(db, oid)
    assert not st["blocked"] and st["released"] and not await db.notifications.count_documents({"doc_id": oid, "type": "izin_giro_gugur"})


async def test_izin_lama_sebelum_giro_dihitung_terpisah(klien, db, siap, giro_boleh):
    """Izin dari versi terpasang: kekurangan yang tercatat di sana belum memuat gironya. Tidak gugur karena versinya berganti, gugur bila gironya batal."""
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    rc = await _giro(siap, cus, oid, 700_000)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"dispatch_payment_release": {
        "by": "Dewi", "by_id": "u_lama", "at": now_iso(), "reason": "sisanya menyusul", "shortfall_at_release": 300_000, "extra_at_release": 0}}})
    assert not (await _nilai(db, oid))["blocked"]
    await _batal(siap, rc)
    assert (await _nilai(db, oid))["blocked"]


# ── 2. hasil akhirnya yang menentukan ────────────────────────────────────────────────────────────────────────────────
async def _ganti_roll(klien, siap, db, oid: str, prd: str, harap: int = 200) -> dict:
    roll = await db.inventory_rolls.find_one({"product_id": prd, "status": "available"})
    r = await klien.post(f"/api/sales-orders/{oid}/items/{prd}/reallocate", headers=siap["h"], json={
        "roll_lines": [{"roll_id": roll["id"], "take_qty": roll["length_remaining"]}]})
    assert r.status_code == harap, r.text
    return r.json()


async def _rencana(klien, siap, db, oid: str, prd: str) -> dict:
    roll = await db.inventory_rolls.find_one({"product_id": prd, "status": "available"})
    alamat = f"/api/sales-admin/orders/{oid}/fulfillment-plan"
    [ln] = (await klien.get(alamat, headers=siap["h"])).json()["lines"]
    r = await klien.post(alamat, headers=siap["h"], json={
        "dilihat": {prd: {"kurang": ln["backorder_qty"], "direncanakan": ln["planned_qty"]}}, "note": "pakai stok sendiri", "lines": [{"product_id": prd, "stock_qty": 100, "stock_roll_ids": [roll["id"]]}]})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("lewat", [_ganti_roll, _rencana])
async def test_memegang_roll_lagi_batas_bayarnya_mulai(klien, db, siap, lewat):
    _cus, prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    await _lepas_semua(klien, siap["h"], oid)
    assert not (await _so(db, oid))["pay_hold"].get("due_at")
    await lewat(klien, siap, db, oid, prd)
    so = await _so(db, oid)
    assert so["status"] == "approved" and await _roll(db, oid) == 100 and so["pay_hold"]["due_at"] > _jam(71), so["pay_hold"]


@pytest.mark.parametrize("disetujui", [True, False])
@pytest.mark.parametrize("lewat", [_ganti_roll, _rencana])
async def test_pesanan_tempo_yang_sudah_diperiksa_turun_sendiri(klien, db, siap, lewat, disetujui):
    from services import syarat_kirim
    _cus, prd, oid = await _biasa(klien, db, siap)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"release": {"requested": True, "by": "Admin"}, "verification": {"status": "verified"},
                                                            **({"status": "approved"} if disetujui else {})}})
    await _lepas_semua(klien, siap["h"], oid)
    await lewat(klien, siap, db, oid, prd)
    for t in list(syarat_kirim.LATAR):
        t.cancel()                                                          # server mati sebelum yang di latar jalan
    await syarat_kirim.sapu()
    so = await _so(db, oid)
    if disetujui:
        assert so["status"] == "confirmed" and [t["quantity"] for t in await _tugas(db, oid)] == [100]
    else:                                                                   # belum pernah disetujui: diajukan ke manajer, batas menunggunya tertulis
        assert so["status"] in ("confirmed", "waiting_approval") and (so["status"] == "confirmed" or so["reservation_expires_at"] > _jam(71))


async def test_ganti_roll_satu_dari_dua_barang_yang_lain_masih_bisa_dipilih(klien, db, siap):
    """Barang kedua belum dipilih: tidak langsung turun ke gudang di tengah orangnya memilih, tetapi tandanya sudah ada dan batasnya berjalan."""
    from services import syarat_kirim
    cus, a, b = await _toko(db), await _barang(db, 100), await _barang(db, 100)
    oid = (await _pesan(klien, siap, cus, a, items=[{"product_id": x, "quantity": 100, "unit": "meter"} for x in (a, b)]))["id"]
    await db.sales_orders.update_one({"id": oid}, {"$set": {"status": "approved", "release": {"requested": True, "by": "Admin"},
                                                            "verification": {"status": "verified"}}})
    await _lepas_semua(klien, siap["h"], oid)
    semula = set(syarat_kirim.LATAR)
    await _ganti_roll(klien, siap, db, oid, a)
    assert not set(syarat_kirim.LATAR) - semula and (await _so(db, oid))["lepas_lanjut"]
    await _ganti_roll(klien, siap, db, oid, b)
    assert set(syarat_kirim.LATAR) - semula
    await syarat_kirim.sapu()
    assert (await _so(db, oid))["status"] == "confirmed" and sorted(t["quantity"] for t in await _tugas(db, oid)) == [100, 100]


# ── 3. pesanan khusus ────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("menunggu", ["bayar", "disetujui"])
@pytest.mark.parametrize("dipegang_lewat", ["pesan ulang", "ganti roll"])
async def test_pesanan_khusus_dilepas_lalu_ditahan_lagi_turun_sendiri(klien, db, siap, menunggu, dipegang_lewat):
    from services import special_order_phase2 as od2
    from services import syarat_kirim
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus, "CBD" if menunggu == "bayar" else "NET30")
    pid = await _butuh_persetujuan(db, oid, status="waiting_stock") if menunggu == "disetujui" else ""
    await _barang(db, 100, prd=prd)
    assert (await od2.on_goods_received(od))["tertahan"]
    await _lepas_semua(klien, siap["h"], oid)
    if dipegang_lewat == "pesan ulang":
        await _pesan_ulang(klien, siap["h"], oid)
    else:
        await _ganti_roll(klien, siap, db, oid, prd)
        await syarat_kirim.sapu()
    assert await _roll(db, oid) == 100 and not await _tugas(db, oid)
    if menunggu == "bayar":
        await _bayar(siap, cus, oid, JUTA)
    else:
        await _putuskan(klien, siap, oid, pid)
    assert (await _so(db, oid))["status"] == "confirmed" and [t["quantity"] for t in await _tugas(db, oid)] == [100]


async def test_pesanan_khusus_dibayar_selagi_dilepas_turun_begitu_dipesan_ulang(klien, db, siap):
    from services import special_order_phase2 as od2
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus, "CBD")
    await _barang(db, 100, prd=prd)
    await od2.on_goods_received(od)
    await _lepas_semua(klien, siap["h"], oid)
    await _bayar(siap, cus, oid, JUTA)
    assert not await _tugas(db, oid)
    await _pesan_ulang(klien, siap["h"], oid)
    assert (await _so(db, oid))["status"] == "confirmed" and len(await _tugas(db, oid)) == 1


# ── 4 dan 7b. Keep & Pending ─────────────────────────────────────────────────────────────────────────────────────────
async def test_keep_pending_tidak_menyebut_belum_ada_pasokan_untuk_yang_dilepas(klien, db, siap):
    _cus, prd, oid = await _biasa(klien, db, siap)
    _c, prd2, lain = await _biasa(klien, db, siap)
    await _lepas_semua(klien, siap["h"], oid)
    data = (await klien.get("/api/sales/keep-pending", headers={**siap["h"], "X-Entity-Id": KSC})).json()
    [p] = [x for x in data["pending"] if x["product_id"] == prd]
    [b] = [y for x in data["pending_orders"] if x["order_id"] == oid for y in x["barang"]]
    for r in (p, p["orders"][0], b):
        assert (r["dilepas"], r["belum_ada_pasokan"]) == (100, 0), r
    assert data["batas"]["hari_tunggu"] == 7
    assert [x["order_id"] for k in data["keep_products"] if k["product_id"] == prd2 for x in k["orders"]] == [lain]


# ── 6. kabar segera habis ────────────────────────────────────────────────────────────────────────────────────────────
async def test_kabar_segera_habis_sekali_per_pesanan_per_hari(klien, db, siap, akun):
    from services.notification_service import generate_system_notifications
    _cus, _prd, oid = await _biasa(klien, db, siap)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"reservation_expires_at": _jam(3), "sales_id": (await akun("sales"))["id"]}})
    q = {"type": "reservation_expiring", "ref": {"$regex": f"^resv:{oid}"}}
    await generate_system_notifications()
    n = await db.notifications.count_documents(q)
    assert n
    await db.notifications.update_many(q, {"$set": {"read": True, "read_at": now_iso()}})
    await generate_system_notifications()
    assert await db.notifications.count_documents(q) == n, "sudah dibaca: tidak diulang di hari yang sama"


# ── 7. kalimat giro ──────────────────────────────────────────────────────────────────────────────────────────────────
async def test_kalimat_giro_diganti_giro_dan_dua_giro_batal(klien, db, siap, giro_boleh):
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    for _ in range(2):
        await _batal(siap, await _giro(siap, cus, oid, JUTA))
    st = await _nilai(db, oid)
    assert st["giro_batal_lembar"] == 2 and "2 giro" in st["message"] and "2.000.000" not in st["message"] and "kembali belum dibayar" in st["message"]
    await _giro(siap, cus, oid, JUTA)
    st = await _nilai(db, oid)
    assert "belum cair" in st["message"] and "kembali belum dibayar" not in st["message"], st["message"]


# ── batas yang bisa disambung terus: dicatat, tidak dilarang ─────────────────────────────────────────────────────────
async def test_berapa_kali_dan_sejak_kapan_stoknya_ditahan(klien, db, siap):
    from services import masa_tahan
    _cus, _prd, oid = await _biasa(klien, db, siap)
    lahir = (await _so(db, oid))["created_at"]
    assert masa_tahan.tercatat(await _so(db, oid)) == {"kali": 1, "sejak": lahir}
    await _lepas_semua(klien, siap["h"], oid)
    await _pesan_ulang(klien, siap["h"], oid)
    assert masa_tahan.tercatat(await _so(db, oid)) == {"kali": 2, "sejak": lahir}
    await db.sales_orders.update_one({"id": oid}, {"$set": {"reservation_expires_at": _jam(1)}})
    r = await klien.post(f"/api/sales-orders/{oid}/extend-reservation", headers=siap["h"], json={})
    assert r.status_code == 200, r.text
    pid = await _butuh_persetujuan(db, oid)
    data = (await klien.get("/api/sales/keep-pending", headers={**siap["h"], "X-Entity-Id": KSC})).json()
    [baris] = [x for x in data["keep"] if x["order_id"] == oid]
    rinci = (await klien.get(f"/api/sales-orders/{oid}", headers=siap["h"])).json()
    assert baris["tahan"] == rinci["tahan"] == {"kali": 3, "sejak": lahir} and pid


async def test_pending_sejak_awal_dihitung_dari_pertama_kali_ditahan(klien, db, siap):
    from services import masa_tahan
    from services.backorder_service import auto_fulfill_backorders
    prd = await _barang(db)
    oid = (await _pesan(klien, siap, await _toko(db), prd))["id"]
    await db.sales_orders.update_one({"id": oid}, {"$set": {"created_at": "2026-01-01T00:00:00+00:00"}})
    assert masa_tahan.tercatat(await _so(db, oid)) == {"kali": 0, "sejak": ""}
    await _barang(db, 100, prd=prd)
    await auto_fulfill_backorders(prd, KSC)
    t = masa_tahan.tercatat(await _so(db, oid))
    assert t["kali"] == 1 and t["sejak"] > "2026-12", t


@pytest.mark.parametrize("nominal,mulai_lagi", [(1000, False), (JUTA, True)])
async def test_batas_bayar_mulai_lagi_hanya_bila_uangnya_menutup_syarat(klien, db, siap, nominal, mulai_lagi):
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"dispatch_payment_release": None}})
    if mulai_lagi:      # uang yang belum pasti (dasar terverifikasi): menutup syaratnya, tetapi belum membuka tahannya
        from pembantu_crt3 import atur
        await atur("finance.tahan_kirim_dasar_bayar", "terverifikasi", KSC)
    try:
        rc = await _bayar(siap, cus, oid, nominal)
        await db.sales_orders.update_one({"id": oid}, {"$set": {"pay_hold.due_at": _jam(-2)}})
        await _batal(siap, rc)
        assert ((await _so(db, oid))["pay_hold"]["due_at"] > _jam(0)) is mulai_lagi
    finally:
        if mulai_lagi:
            from pembantu_crt3 import cabut
            await cabut("finance.tahan_kirim_dasar_bayar", KSC)


# ── sisa tinjauan kedua ──────────────────────────────────────────────────────────────────────────────────────────────
async def _dua_barang_dilepas(klien, db, siap) -> tuple:
    cus, a, b = await _toko(db), await _barang(db, 100), await _barang(db, 100)
    oid = (await _pesan(klien, siap, cus, a, items=[{"product_id": x, "quantity": 100, "unit": "meter"} for x in (a, b)]))["id"]
    await db.sales_orders.update_one({"id": oid}, {"$set": {"status": "approved", "release": {"requested": True, "by": "Admin"},
                                                            "verification": {"status": "verified"}}})
    await _lepas_semua(klien, siap["h"], oid)
    return oid, a, b


async def test_penyapu_memberi_waktu_memilih_barang_berikutnya(klien, db, siap):
    from services import syarat_kirim
    oid, a, b = await _dua_barang_dilepas(klien, db, siap)
    await _ganti_roll(klien, siap, db, oid, a)
    await syarat_kirim.sapu()
    assert (await _so(db, oid))["status"] == "approved" and not await _tugas(db, oid), "penyapu yang kebetulan lewat tidak menurunkan setengahnya"
    await _ganti_roll(klien, siap, db, oid, b)
    await syarat_kirim.sapu()
    assert sorted(t["quantity"] for t in await _tugas(db, oid)) == [100, 100]


async def test_sisa_yang_dilepas_bisa_dipesan_ulang_sesudah_separuhnya_di_gudang(klien, db, siap):
    from services import syarat_kirim
    oid, a, b = await _dua_barang_dilepas(klien, db, siap)
    await _ganti_roll(klien, siap, db, oid, a)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"lepas_lanjut.sejak": _jam(-1)}})      # ditinggal orangnya: diteruskan
    await syarat_kirim.sapu()
    assert (await _so(db, oid))["status"] == "confirmed" and [t["quantity"] for t in await _tugas(db, oid)] == [100]
    r = await _ganti_roll(klien, siap, db, oid, b, 409)
    assert "Pesan ulang barangnya" in r["detail"]
    data = (await klien.get("/api/sales/keep-pending", headers={**siap["h"], "X-Entity-Id": KSC})).json()
    assert [x["pesan_ulang"] for x in data["pending_orders"] if x["order_id"] == oid] == [True]
    ulang = await _pesan_ulang(klien, siap["h"], oid)
    assert (ulang["status"], ulang["ditahan"], ulang["kurang"]) == ("confirmed", 200, 0)
    assert sorted(t["quantity"] for t in await _tugas(db, oid)) == [100, 100]
    await _pesan_ulang(klien, siap["h"], oid, 409)


async def test_dilepas_disebut_hanya_sebanyak_stok_yang_masih_bebas(klien, db, siap):
    """Roll yang dilepas lalu diambil pesanan lain: kebutuhan belinya terlihat lagi. Dua pesanan yang sama-sama dilepas tidak menghitung roll yang sama dua kali."""
    async def isi(oid):
        data = (await klien.get("/api/sales/keep-pending", headers={**siap["h"], "X-Entity-Id": KSC})).json()
        [b] = [y for x in data["pending_orders"] if x["order_id"] == oid for y in x["barang"]]
        [p] = (await klien.get(f"/api/sales-orders/{oid}", headers=siap["h"])).json()["pasokan"]
        assert (b["dilepas"], b["belum_ada_pasokan"]) == (p["dilepas"], p["belum_ada_pasokan"]), (b, p)
        return b["dilepas"], b["belum_ada_pasokan"]
    _cus, prd, oid = await _biasa(klien, db, siap)
    await _lepas_semua(klien, siap["h"], oid)
    assert await isi(oid) == (100, 0)
    kedua = (await _pesan(klien, siap, await _toko(db), prd, qty=60))["id"]
    assert await _roll(db, kedua) > 0 or _dipesan(await _so(db, kedua)) == 60
    assert await isi(oid) == (40, 60)
    await _lepas_semua(klien, siap["h"], kedua)
    assert await isi(oid) == (100, 0) and await isi(kedua) == (0, 60), "yang lebih lama menunggu didahulukan"


async def test_roll_yang_dilepas_habis_dipakai_orang_lain_halamannya_tetap_terbuka(klien, db, siap):
    """Tidak ada lagi roll bebas barang itu: halaman pesanan dan Keep & Pending menyebut semuanya belum ada pasokannya (dulu galat 500)."""
    _cus, prd, oid = await _biasa(klien, db, siap)
    await _lepas_semua(klien, siap["h"], oid)
    kedua = (await _pesan(klien, siap, await _toko(db), prd, qty=100))["id"]
    assert _dipesan(await _so(db, kedua)) == 100
    r = await klien.get(f"/api/sales-orders/{oid}", headers=siap["h"])
    assert r.status_code == 200, r.text
    assert [(p["dilepas"], p["belum_ada_pasokan"]) for p in r.json()["pasokan"]] == [(0, 100)]
    r = await klien.get("/api/sales/keep-pending", headers={**siap["h"], "X-Entity-Id": KSC})
    assert r.status_code == 200, r.text
    assert [(y["dilepas"], y["belum_ada_pasokan"]) for x in r.json()["pending_orders"] if x["order_id"] == oid for y in x["barang"]] == [(0, 100)]


async def test_ditahan_sejak_barangnya_datang_untuk_pending_lama(db):
    from services import masa_tahan
    lama = {"status": "reserved", "created_at": "2026-11-01T00:00:00+00:00", "allocations": [{"quantity": 60}], "status_history": [
        {"status": "waiting_stock", "timestamp": "2026-11-01T00:00:00+00:00"}, {"status": "reserved", "timestamp": "2026-12-28T00:00:00+00:00"},
        {"status": "reserved", "timestamp": "2026-12-28T09:00:00+00:00", "stage": "batas_diperpanjang"}]}
    assert masa_tahan.tercatat(lama) == {"kali": 2, "sejak": "2026-12-28T00:00:00+00:00"}
    assert masa_tahan.tercatat({**lama, "status_history": []}) == {"kali": 1, "sejak": "2026-11-01T00:00:00+00:00"}


async def test_satu_dari_dua_giro_batal_yang_kedua_bukan_pengganti(klien, db, siap, giro_boleh):
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    a, _b = await _giro(siap, cus, oid, 400_000), await _giro(siap, cus, oid, 600_000)
    await _batal(siap, a)
    pesan = (await _nilai(db, oid))["message"]
    assert "Giro Rp 400.000 ditolak atau dibatalkan dan tidak dihitung lagi" in pesan and "Giro Rp 600.000 belum cair" in pesan and "pengganti" not in pesan, pesan


@pytest.mark.parametrize("pintu", ["perpanjang", "periksa", "ajukan"])
async def test_menunggu_pembagian_stok_di_latar(klien, db, siap, pintu):
    """Pembagian stok sesudah jawaban orang lain (`backorder_fill`) memegang pesanan sampai setengah detik: yang menekan menunggu, bukan ditolak."""
    import asyncio
    from services import atomic_claim as saga
    from services.kunci_pesanan import kunci_pesanan
    _cus, _prd, oid = await _biasa(klien, db, siap)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"reservation_expires_at": _jam(1)}})
    mulai = asyncio.Event()

    async def di_latar():
        async with kunci_pesanan(oid, "isi kekurangan stok"):
            kunci = (await saga.claim("sales_orders", oid, "backorder_fill"))["saga_lock"]["token"]
            mulai.set()
            await asyncio.sleep(0.5)
            await saga.release("sales_orders", oid, kunci)
    t = asyncio.create_task(di_latar())
    await mulai.wait()
    alamat, badan = {"perpanjang": ("extend-reservation", {}), "periksa": ("review-release", {"note": "ok"}), "ajukan": ("submit-for-approval", {})}[pintu]
    r = await klien.post(f"/api/sales-orders/{oid}/{alamat}", headers=siap["h"], json=badan)
    await t
    assert r.status_code == 200, r.text
