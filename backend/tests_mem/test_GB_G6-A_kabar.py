"""G6-A putaran 2 — kabar ke sales: sebab umum dari pilihan (bukan teks bebas divisi), penerimanya sales pemegang toko, dan
angka di daftar yang selalu sama dengan rincian."""
import datetime as dt

import pytest

from core_utils import now_iso
from pembantu_g1h import pesanan, realisasi, spk_pesanan, tanpa_rujukan_roll, warna
from pembantu_g6a import beli_dari_pr, dunia_beli, pesanan_beli, pr_siap, segar, ubah_jumlah_po
from pembantu_plg import pelanggan
from pembantu_rqc import larik_bertapis
from services import special_order_perkiraan as svc
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
RAHASIA = "Pemasok Uji G6-A minta naik jadi Rp 12.500 per yard"


def hari(n: int) -> str:
    return (dt.date.fromisoformat(tanggal_buku()) + dt.timedelta(days=n)).isoformat()


@pytest.fixture(autouse=True)
def simpanan(tmp_path, monkeypatch):
    from services import storage_service
    monkeypatch.setattr(storage_service, "STORAGE_DIR", tmp_path)
    tanpa_rujukan_roll(monkeypatch)
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    """Pesanan dibuat admin sales; tokonya dipegang sales lain."""
    d = await dunia_beli(db)
    d["pembuat"], d["pemegang"] = await akun("sales"), await akun("sales")
    d["cus"] = await pelanggan(db, nama="Toko Kabar G6A", sales_id=d["pemegang"]["id"])
    d["h_pemegang"] = await sesi(d["pemegang"])
    return d


async def _pesanan_ber_po(klien, h, db, d, *, tiba: int = 20):
    """Pesanan khusus jalur beli yang PO-nya sudah lahir, perkiraannya sudah pernah dihitung."""
    od = await pesanan_beli(db, d)
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {
        "customer_id": d["cus"]["id"], "created_by": d["pembuat"]["email"], "routed_at": now_iso(), "expected_delivery": hari(60),
        "linked_sales_order_id": "so_kabar"}})
    pr = await pr_siap(db, d, await segar(db, od))
    r = await beli_dari_pr(klien, h, d, pr["id"], expected_delivery_date=hari(tiba))
    assert r.status_code == 200, r.text
    po = await db.purchase_orders.find_one({"pr_id": pr["id"]}, {"_id": 0})
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"expected_delivery_date": hari(tiba)}})
    await svc.segarkan(od["id"])
    return await segar(db, od), await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})


async def _notif(db, od):
    return await db.notifications.find({"type": "special_order_perkiraan", "ref": {"$regex": od["id"]}}, {"_id": 0}).to_list(50)


async def _yang_dibaca_sales(klien, db, d, od) -> str:
    """Rincian, daftar, layar lacak, dan pemberitahuannya."""
    out = [n["title"] + n["body"] for n in await _notif(db, od)]
    for url in (f"/api/special-orders/{od['id']}/lacak", f"/api/special-orders/{od['id']}", "/api/special-orders"):
        r = await klien.get(url, headers=d["h_pemegang"])
        assert r.status_code == 200, r.text
        out.append(r.text)
    return " ".join(out)


# ═══ 4. Sebab umum, bukan teks bebas ═════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("pilihan, umum", [("pemasok_mundur", "Pemasok mundur"), ("", "Jadwal pembelian berubah")])
async def test_alasan_amandemen_po_tidak_sampai_ke_sales(klien, db, kepala_admin, d, pilihan, umum):
    od, po = await _pesanan_ber_po(klien, kepala_admin, db, d)
    r = await ubah_jumlah_po(klien, kepala_admin, po, 100, reason=RAHASIA, expected_delivery_date=hari(33),
                             **({"sebab_mundur": pilihan} if pilihan else {}))
    assert r.status_code == 200, r.text
    segar_ = await segar(db, od)
    assert segar_["perkiraan"]["tanggal"] == hari(37)   # tiba 33 + QC 2 + kirim 2
    n = await _notif(db, od)
    assert n and umum.lower() in n[0]["body"], n
    teks = await _yang_dibaca_sales(klien, db, d, od)
    assert umum in teks
    for bocor in ("12.500", "minta naik", "Pemasok Uji G6-A minta"):
        assert bocor not in teks, bocor
    # Alasan lengkapnya tetap di riwayat PO untuk Pembelian
    assert RAHASIA in str((await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0}))["timeline"])


async def test_isian_divisi_memakai_pilihan_catatannya_tetap_di_dokumennya(klien, db, kepala_admin, d):
    od, po = await _pesanan_ber_po(klien, kepala_admin, db, d)
    url = f"/api/perkiraan-selesai/po/{po['id']}"
    r = await klien.patch(url, headers=kepala_admin, json={"tanggal": hari(30)})
    assert r.status_code == 400 and "sebab" in r.json()["detail"].lower()
    r = await klien.patch(url, headers=kepala_admin, json={"tanggal": hari(30), "sebab": "ngawur"})
    assert r.status_code == 400
    r = await klien.patch(url, headers=kepala_admin, json={"tanggal": hari(30), "sebab": "pemasok_mundur", "alasan": RAHASIA})
    assert r.status_code == 200, r.text
    teks = await _yang_dibaca_sales(klien, db, d, od)
    assert "Pemasok mundur" in teks and "12.500" not in teks
    assert RAHASIA in str((await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0}))["timeline"])


async def test_catatan_mitra_makloon_tidak_sampai_ke_sales(klien, db, kepala_admin, d):
    od = await pesanan(db, d, await warna(db, d))
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {
        "customer_id": d["cus"]["id"], "created_by": d["pembuat"]["email"], "routed_at": now_iso(), "expected_delivery": hari(60)}})
    assert (await realisasi(klien, kepala_admin, od, d)).status_code == 200
    (spk,) = await spk_pesanan(db, od)
    await db.makloon_orders.update_one({"id": spk["id"]}, {"$set": {"status": "in_process", "steps.0.status": "issued",
                                                                   "steps.0.issued_at": now_iso()}})
    await svc.segarkan(od["id"])
    r = await klien.post(f"/api/makloon-wip/{spk['id']}/steps/1/progress", headers=kepala_admin,
                         json={"promised_date": hari(40), "note": RAHASIA})
    assert r.status_code == 200, r.text
    teks = await _yang_dibaca_sales(klien, db, d, od)
    assert "Jadwal makloon berubah" in teks and "12.500" not in teks


async def test_teks_bebas_lama_tidak_lagi_terbaca(klien, db, kepala_admin, d):
    """Data sebelum aturan ini menyimpan alasan utuh di dokumen dan di ringkasan pesanannya."""
    od, po = await _pesanan_ber_po(klien, kepala_admin, db, d)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"perkiraan_selesai": hari(28), "perkiraan_alasan": RAHASIA,
                                                                    "perkiraan_at": now_iso()}})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"perkiraan.sebab": f"Bahan & PO mundur: {RAHASIA}"}})
    assert "12.500" not in await _yang_dibaca_sales(klien, db, d, od)
    await svc.segarkan(od["id"])
    teks = await _yang_dibaca_sales(klien, db, d, od)
    assert "12.500" not in teks and "Jadwal pembelian berubah" in teks


# ═══ 7. Penerima ═════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_diberitahukan_ke_sales_pemegang_toko_dan_pembuatnya(klien, db, kepala_admin, d):
    od, po = await _pesanan_ber_po(klien, kepala_admin, db, d)
    async def mundur(n):
        r = await klien.patch(f"/api/perkiraan-selesai/po/{po['id']}", headers=kepala_admin,
                              json={"tanggal": hari(n), "sebab": "pemasok_mundur", "alasan": "x"})
        assert r.status_code == 200, r.text
        return sorted(x["recipient_user"] for x in await _notif(db, od))
    assert await mundur(30) == sorted([d["pemegang"]["id"], d["pembuat"]["id"]])
    # Pemegang toko sendiri yang membuat → satu pemberitahuan, bukan dua
    await db.notifications.delete_many({"ref": {"$regex": od["id"]}})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"created_by": d["pemegang"]["email"]}})
    assert await mundur(35) == [d["pemegang"]["id"]]


# ═══ 8. Daftar = rincian ═════════════════════════════════════════════════════════════════════════════════════════════
async def _daftar(klien, h, od, **params):
    r = (await klien.get("/api/special-orders", headers=h, params=params)).json()
    return next((x for x in r["items"] if x["id"] == od["id"]), None), r


async def _sama_dengan_rincian(klien, h, od):
    baris, _r = await _daftar(klien, h, od)
    rinci = (await klien.get(f"/api/special-orders/{od['id']}/lacak", headers=h)).json()
    assert (baris["perkiraan"]["tanggal"], baris["perkiraan"]["terlambat"]) == (rinci["tanggal"], rinci["terlambat"])
    return rinci["tanggal"]


async def test_po_batal_atau_ditutup_langsung_menghitung_ulang(klien, db, kepala_admin, d):
    od, po = await _pesanan_ber_po(klien, kepala_admin, db, d, tiba=45)
    assert await _sama_dengan_rincian(klien, kepala_admin, od) == hari(49)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/cancel", headers=kepala_admin, json={"reason": "pemasok tidak sanggup"})
    assert r.status_code == 200, r.text
    assert await _sama_dengan_rincian(klien, kepala_admin, od) != hari(49)
    od, po = await _pesanan_ber_po(klien, kepala_admin, db, d, tiba=45)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/close", headers=kepala_admin, json={"reason": "sisanya tidak dikirim"})
    assert r.status_code == 200, r.text
    await _sama_dengan_rincian(klien, kepala_admin, od)


async def test_spk_makloon_batal_langsung_menghitung_ulang(klien, db, kepala_admin, d):
    od = await pesanan(db, d, await warna(db, d))
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"routed_at": now_iso(), "expected_delivery": hari(60)}})
    assert (await realisasi(klien, kepala_admin, od, d)).status_code == 200
    (spk,) = await spk_pesanan(db, od)
    await db.makloon_orders.update_one({"id": spk["id"]}, {"$set": {"steps.0.promised_date": hari(50), "steps.0.due_date": hari(50)}})
    await svc.segarkan(od["id"])
    r = await klien.post(f"/api/makloon-orders/{spk['id']}/cancel", headers=kepala_admin, json={"reason": "mitra tutup"})
    assert r.status_code == 200, r.text
    await _sama_dengan_rincian(klien, kepala_admin, od)


async def test_pesanan_lama_yang_belum_pernah_dihitung_ikut_saringan_terlambat(klien, db, kepala_admin, d):
    """Pesanan sebelum ada perkiraan: dulu tidak muncul di "Terlambat" sampai hitungan harian berjalan."""
    od = await pesanan(db, d, await warna(db, d), extra={"routed_at": now_iso(), "expected_delivery": hari(5), "customer_id": d["cus"]["id"]})
    baris, r = await _daftar(klien, kepala_admin, od, terlambat=True)
    assert baris and baris["perkiraan"]["terlambat"] and r["terlambat"] >= 1
    assert await _notif(db, od) == []   # dihitung pertama kali bukan kejadian mundur


async def test_yang_belum_sempat_dihitung_ditandai(klien, db, kepala_admin, d, monkeypatch):
    od = await pesanan(db, d, await warna(db, d), extra={"routed_at": now_iso(), "expected_delivery": hari(5), "customer_id": d["cus"]["id"]})
    async def gagal(_od):
        raise RuntimeError("uji")
    monkeypatch.setattr(svc, "hitung", gagal)
    baris, r = await _daftar(klien, kepala_admin, od)
    assert not baris.get("perkiraan") and r["belum_dihitung"] >= 1


async def test_pilihan_sebab_di_layar_sama_dengan_server():
    import re
    from pathlib import Path
    js = (Path(__file__).resolve().parents[2] / "frontend/src/components/PerkiraanSelesai.jsx").read_text(encoding="utf-8")
    blok = js.split("export const SEBAB = {", 1)[1].split("\n};", 1)[0]
    layar = {j: dict(re.findall(r'(\w+): "([^"]+)"', isi)) for j, isi in re.findall(r"(\w+): \{([^}]*)\}", blok)}
    assert layar == {j: s for j, s in svc.SEBAB.items() if j != "makloon"}   # janji mitra makloon punya layarnya sendiri
