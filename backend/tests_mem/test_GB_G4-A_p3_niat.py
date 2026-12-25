"""G4-A putaran 3 — menagih ongkir dan membatalkan tagihannya: server mati di langkah mana pun diteruskan sendiri oleh penyapu
(`niat.sapu`) atau oleh tombol yang sama, dan hasilnya sama dengan yang tidak pernah putus.

`ProsesMati` bukan `Exception`, jadi tidak ada yang sempat merapikan: sama dengan proses yang benar-benar hilang. Matinya di setiap
tulisan ke basis data diuji di MongoDB asli lewat `scripts/uji_mati/ongkir_tagih.py`; di sini satu titik per langkah."""
from __future__ import annotations

import importlib

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.awan_palsu import ProsesMati
from tests_mem.pembantu_kirim import atur, barang, catat, jurnal, kirim, pesan, so_kini

pytestmark = pytest.mark.anyio
OK = "/api/logistics/ongkir"
SAKELAR = ("sales.ongkir_tagih_aktif", "sales.ongkir_ppn_aktif")
#: langkah → (modul, fungsi) yang mati tepat SEBELUM jalan
TAGIH = {"tanda": ("services.ongkir_nota", "_tulis"), "nota": ("services.credit_note_service", "issue"), "riwayat": ("services.ongkir_nota", "catat_di_pesanan"),
         "tuntas": ("services.credit_note_service", "settle"), "uang muka": ("services.gl_service", "post_durable"),
         "draf faktur": ("services.tax_invoice_service", "_sisip_draf")}
BATAL = {"tanda": ("services.ongkir_nota", "_tulis"), "jurnal": ("services.gl_service", "reverse_document"), "draf faktur": ("services.tax_invoice_service", "discard_draft"),
         "piutang": ("services.ar_allocation_service", "_segarkan"), "jadwal": ("services.billing_schedule_service", "sync_order"),
         "riwayat": ("services.ongkir_nota", "catat_di_pesanan")}


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("niat"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


@pytest.fixture(autouse=True)
async def _nyala(d):
    for k in SAKELAR:
        await atur(k, True)
    yield
    for k in SAKELAR:
        await atur(k, False)


async def _dunia(klien, db, d, nama, *, faktur=True):
    """Pesanan terkirim, ongkirnya Rp 100.000 ditanggung pelanggan, faktur pajak barangnya sudah terbit."""
    so = await pesan(klien, db, d, [(await barang(db, d, nama), 50)])
    c, = await catat(klien, d, await kirim(klien, db, d, so, ditanggung="pelanggan"), 100000)
    if faktur:
        r = await klien.post(f"/api/sales-orders/{so['id']}/tax-invoice", headers=d["adm"], json={})
        assert r.status_code == 200, r.text
    return so, c


async def _aksi(klien, d, c, aksi):
    isi = {"baris_id": c["rincian"][0]["id"], **({"alasan": "Salah tagih toko"} if aksi == "batal" else {})}
    return await klien.post(f"{OK}/{c['id']}/tagih" + ("/batal" if aksi == "batal" else ""), headers=d["adm"], json=isi)


async def _mati_di(monkeypatch, d, c, aksi, titik):
    from services import ongkir_nota
    modul = importlib.import_module(titik[0])

    async def putus(*_a, **_k):
        raise ProsesMati(titik[1])
    with monkeypatch.context() as m:
        m.setattr(modul, titik[1], putus)
        with pytest.raises(ProsesMati):
            baris = c["rincian"][0]["id"]
            await (ongkir_nota.batalkan(c["id"], baris, "Salah tagih toko", d["gdg"]) if aksi == "batal" else ongkir_nota.tagih(c["id"], baris, d["gdg"]))


async def _sapu(db):
    """Penyapu berkala sesudah servernya menyala lagi: yang ditinggalkan dianggap sudah cukup lama."""
    from services import niat
    lama = niat.batas_basi(niat.BASI_MENIT + 1)
    for koleksi in ("niat_transaksi", "credit_notes"):
        await db[koleksi].update_many({"gl_status": "pending"}, {"$set": {"updated_at": lama, "created_at": lama}})
    await db.order_work_locks.delete_many({})
    return await niat.sapu()


async def _pegangan_lewat(db):
    """Tombol yang ditekan lagi baru mengambil alih sesudah pegangan proses yang mati lewat `PAKSA_MENIT`."""
    from services import niat
    lama = niat.batas_basi(niat.PAKSA_MENIT + 1)
    for koleksi in ("niat_transaksi", "credit_notes"):
        await db[koleksi].update_many({"gl_status": "pending"}, {"$set": {"updated_at": lama, "created_at": lama}})
    await db.order_work_locks.delete_many({})


async def _potret(db, so, c):
    """Yang harus sama dengan jalan tanpa putus."""
    from services import gl_service as gl
    nota = [n async for n in db.credit_notes.find({"order_id": so["id"]}, {"_id": 0})]
    kini, b = await so_kini(db, so["id"]), await db.biaya_kirim.find_one({"id": c["id"]}, {"_id": 0})
    je = [j async for j in db.journal_entries.find({"source_id": {"$in": [n["id"] for n in nota]}, "status": {"$ne": "void"}}, {"_id": 0, "lines": 1, "source_type": 1})]
    return {"nota": sorted(n["status"] for n in nota), "tanda": bool(b["rincian"][0]["nota"]), "baris_tagihan": [x["gross"] for x in kini.get("extra_billing_lines") or []],
            "jurnal": await jurnal(db, source_id={"$in": [n["id"] for n in nota]}), "jumlah_jurnal": sorted(j["source_type"] for j in je),
            "piutang": (await gl.order_revenue_recognized(so["id"]))["ar"],
            "faktur": sorted((f["trigger"], f["status"], f["ppn_amount"]) for f in [x async for x in db.tax_invoices.find({"order_id": so["id"]}, {"_id": 0})]),
            "niat": await db.niat_transaksi.count_documents({"doc_id": c["id"], "gl_status": {"$in": ["pending", "failed"]}})}


async def _lurus(klien, db, d, *aksi):
    so, c = await _dunia(klien, db, d, "Niat Lurus")
    for a in aksi:
        r = await _aksi(klien, d, c, a)
        assert r.status_code == 200, r.text
    return await _potret(db, so, c)


@pytest.mark.parametrize("langkah", list(TAGIH))
async def test_tagih_ongkir_yang_terhenti_tuntas_sampai_draf_fakturnya(klien, db, d, monkeypatch, langkah):
    mau = await _lurus(klien, db, d, "tagih")
    assert mau["nota"] == ["posted"] and [x[0] for x in mau["faktur"]] == ["ongkir", "pesanan"] and mau["jurnal"]["4-9000"] == -100000 and mau["niat"] == 0, mau
    # penyapu yang meneruskan
    so, c = await _dunia(klien, db, d, f"Niat Tagih {langkah}")
    await _mati_di(monkeypatch, d, c, "tagih", TAGIH[langkah])
    await _sapu(db)
    assert await _potret(db, so, c) == mau
    assert (await _aksi(klien, d, c, "tagih")).json()["detail"]["code"] == "SUDAH_DITAGIH"
    # tombol yang sama, sebelum penyapu lewat
    so, c = await _dunia(klien, db, d, f"Niat Tombol {langkah}")
    await _mati_di(monkeypatch, d, c, "tagih", TAGIH[langkah])
    await _pegangan_lewat(db)
    r = await _aksi(klien, d, c, "tagih")
    assert r.status_code == 200, r.text
    assert await _potret(db, so, c) == mau


@pytest.mark.parametrize("langkah", list(BATAL))
async def test_batal_tagih_yang_terhenti_diteruskan_sendiri(klien, db, d, monkeypatch, langkah):
    mau = await _lurus(klien, db, d, "tagih", "batal")
    assert mau["nota"] == ["void"] and not mau["tanda"] and mau["baris_tagihan"] == [] and mau["jurnal"] == {} and mau["niat"] == 0, mau
    for cara in ("sapu", "tombol"):
        so, c = await _dunia(klien, db, d, f"Niat Batal {langkah} {cara}")
        assert (await _aksi(klien, d, c, "tagih")).status_code == 200
        await _mati_di(monkeypatch, d, c, "batal", BATAL[langkah])
        if cara == "sapu":
            await _sapu(db)
        else:
            await _pegangan_lewat(db)
            r = await _aksi(klien, d, c, "batal")
            assert r.status_code == 200, r.text
        assert await _potret(db, so, c) == mau, (langkah, cara)
        assert (await _aksi(klien, d, c, "batal")).json()["detail"]["code"] == "SUDAH_BATAL"


async def test_tagihan_terhenti_bisa_langsung_dibatalkan(klien, db, d, monkeypatch):
    """Mati sebelum notanya ada: tidak ada yang perlu dibalik. Mati sesudahnya: dituntaskan dulu, baru dibatalkan."""
    for langkah, nota in (("tanda", []), ("nota", []), ("tuntas", ["void"])):
        so, c = await _dunia(klien, db, d, f"Niat Langsung {langkah}")
        semula = await _potret(db, so, c)
        await _mati_di(monkeypatch, d, c, "tagih", TAGIH[langkah])
        await _pegangan_lewat(db)
        r = await _aksi(klien, d, c, "batal")
        assert r.status_code == 200, r.text
        kini = await _potret(db, so, c)
        assert (kini["nota"], kini["jurnal"], kini["piutang"], kini["tanda"], kini["niat"]) == (nota, {}, semula["piutang"], False, 0), langkah
        await _sapu(db)
        assert (await _potret(db, so, c))["nota"] == nota, "penyapu tidak menghidupkan lagi yang sudah dibatalkan"
        assert (await _aksi(klien, d, c, "tagih")).status_code == 200


async def test_catatan_ongkir_dibatalkan_sebelum_tagihannya_diteruskan(klien, db, d, monkeypatch):
    so, c = await _dunia(klien, db, d, "Niat Dibatalkan")
    await _mati_di(monkeypatch, d, c, "tagih", TAGIH["tanda"])
    await _pegangan_lewat(db)
    r = await klien.post(f"{OK}/{c['id']}/batal", headers=d["h_log"], json={"alasan": "Salah baca nota"})
    assert r.status_code == 200, r.text
    await _sapu(db)
    p = await _potret(db, so, c)
    assert (p["nota"], p["tanda"], p["jurnal"], p["niat"]) == ([], False, {}, 0)


async def test_sudah_dibayar_sebelum_pembatalannya_diteruskan(klien, db, d, monkeypatch):
    """Mati sebelum apa pun ditulis, lalu pelanggan melunasi: pembatalan yang diteruskan diperiksa lagi dan gugur."""
    so, c = await _dunia(klien, db, d, "Niat Dibayar")
    assert (await _aksi(klien, d, c, "tagih")).status_code == 200
    await _mati_di(monkeypatch, d, c, "batal", BATAL["tanda"])
    kini = await so_kini(db, so["id"])
    lunas = sum(x["gross"] for x in kini["extra_billing_lines"]) + kini["grand_total"]
    await db.sales_orders.update_one({"id": so["id"]}, {"$push": {"payments": {"id": "pay_uji", "amount": lunas}}, "$set": {"paid_total": lunas}})
    await _sapu(db)
    p = await _potret(db, so, c)
    assert (p["nota"], p["tanda"], p["niat"]) == (["posted"], True, 0), p


async def test_draf_faktur_yang_dibuang_orang_tidak_dibuat_lagi(klien, db, d):
    from services import tax_invoice_service as tis
    so, c = await _dunia(klien, db, d, "Niat Dibuang")
    assert (await _aksi(klien, d, c, "tagih")).status_code == 200
    f = await db.tax_invoices.find_one({"order_id": so["id"], "trigger": "ongkir"}, {"_id": 0})
    await tis.discard_draft(f["id"], "Digabung di faktur lain", {"name": "Pajak"})
    assert (await _aksi(klien, d, c, "tagih")).json()["detail"]["code"] == "SUDAH_DITAGIH"
    assert await db.tax_invoices.count_documents({"order_id": so["id"], "trigger": "ongkir", "status": "draf"}) == 0


async def test_layar_menyebut_yang_belum_tuntas(klien, db, d, monkeypatch):
    so, c = await _dunia(klien, db, d, "Niat Layar")
    async def _baca():
        r = await klien.get(f"{OK}/{c['id']}", headers=d["adm"])
        assert r.status_code == 200, r.text
        return (r.json()["rincian"][0]["nota"] or {}).get("belum_tuntas")
    await _mati_di(monkeypatch, d, c, "tagih", TAGIH["draf faktur"])
    assert await _baca() == "tagih"
    await _sapu(db)
    assert await _baca() == ""
    await _mati_di(monkeypatch, d, c, "batal", BATAL["jadwal"])
    assert await _baca() == "batal"


async def test_tombol_yang_meneruskan_hanya_mengambil_kunci_pesanan_sekali(klien, db, d, monkeypatch):
    """Pelanjut berjalan di dalam kunci milik tombolnya; meminta kunci yang sama lagi berarti menunggu diri sendiri."""
    from services import kunci_pesanan as kp
    so, c = await _dunia(klien, db, d, "Niat Kunci")
    asli, ambil = kp._ambil, []

    async def hitung(order_id, *a, **k):
        ambil.append(order_id)
        return await asli(order_id, *a, **k)
    monkeypatch.setattr(kp, "_ambil", hitung)
    for aksi, titik in (("tagih", TAGIH["tuntas"]), ("batal", BATAL["piutang"])):
        await _mati_di(monkeypatch, d, c, aksi, titik)
        await _pegangan_lewat(db)
        ambil.clear()
        assert (await _aksi(klien, d, c, aksi)).status_code == 200
        assert ambil == [so["id"]], aksi
