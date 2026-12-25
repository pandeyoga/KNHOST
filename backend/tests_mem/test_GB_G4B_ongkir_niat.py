"""G4-B putaran 2 — mengubah ongkir retur: server mati di langkah mana pun diteruskan sampai tepat satu jurnal yang berlaku, dan yang
pasti ditolak (bulan PT tujuan terkunci) ditolak sebelum jurnal lamanya dibalik.

Hitungan tangan: ongkir Rp 50.000 diubah menjadi Rp 60.000 → beban ongkir bersih Rp 60.000, satu jurnal berlaku, tertaut di returnya.
`ProsesMati` bukan `Exception`, jadi tidak ada yang sempat merapikan. Matinya di setiap tulisan ke basis data diuji di MongoDB asli
lewat `scripts/uji_mati/ongkir_retur.py`; di sini satu titik per langkah."""
from datetime import datetime, timedelta

import pytest

from pembantu import tutup_periode
from pembantu_rqc import buat_qc2, dunia_rqc, nyalakan_qc2, retur_lama_diperiksa, setujui
from tests_mem.awan_palsu import ProsesMati

pytestmark = pytest.mark.anyio
JENIS, KSC, KANDA = "replacement_shipping", "ent_ksc", "ent_kanda"
BAG = {}


@pytest.fixture(scope="module", autouse=True)
async def _siap(db, sesi):
    await nyalakan_qc2()
    BAG["w"] = []
    BAG["db"], BAG["sesi"] = db, sesi


async def _retur(klien, h, *, setuju=True):
    """Retur dua tahap baru satu roll dengan ongkir Rp 50.000 yang sudah berjurnal."""
    w = await dunia_rqc(BAG["db"])
    ret = (await buat_qc2(klien, await BAG["sesi"](w["sales"]["email"]), w, [{"kode": "R1"}]))[0]
    if setuju:
        await setujui(klien, h, ret["id"])
    r = await _simpan(klien, h, ret["id"], 50_000)
    assert r.status_code == 200, r.text
    return ret["id"], w


async def _simpan(klien, h, rid, nominal, pt=KSC, jenis=JENIS):
    return await klien.put(f"/api/sales-returns/{rid}/logistics", headers=h, json={"costs": [
        {"type": jenis, "mode": "third_party", "bearer": "company", "amount": nominal, "charged_entity_id": pt}] if nominal else []})


async def _keadaan(rid):
    """(beban bersih per PT, jumlah jurnal yang berlaku, dokumen tertaut ke jurnal itu, proses yang belum tuntas)."""
    db = BAG["db"]
    je = [x async for x in db.journal_entries.find({"ref.return_id": rid, "status": {"$ne": "void"}}, {"_id": 0})]
    dibalik = {(x.get("ref") or {}).get("reverses_entry_id") for x in je}
    beban = {}
    for x in je:
        d = sum(ln["debit"] - ln["credit"] for ln in x["lines"] if ln["account_code"][0] in "56")
        beban[x["entity_id"]] = beban.get(x["entity_id"], 0) + d
    berlaku = [x for x in je if x["source_type"] == "return_logistics" and x["id"] not in dibalik]
    assert all(bool(x.get("reversed")) == (x["id"] in dibalik) and x.get("reversed_by_entry_id") != "pending"
               for x in je if x["source_type"] == "return_logistics"), "tanda dibalik tidak cocok dengan pembaliknya"
    ret = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    dok = [c.get("journal_entry_id") for c in (ret.get("logistics_costs") or {}).get("costs", []) if c.get("journal_entry_id")]
    return {"beban": {k: round(v) for k, v in beban.items() if round(v)}, "berlaku": len(berlaku), "tertaut": dok == [x["id"] for x in berlaku],
            "belum": await db.niat_transaksi.count_documents({"doc_id": rid, "gl_status": {"$in": ["pending", "failed"]}})}


def _utuh(nominal=60_000, pt=KSC):
    return {"beban": {pt: nominal} if nominal else {}, "berlaku": 1 if nominal else 0, "tertaut": True, "belum": 0}


TITIK = ("pembalik belum tersisip", "pembalik belum ditandai", "jurnal baru belum tersisip", "retur belum ditulis")


def _berisi_mati(exc):
    return isinstance(exc, ProsesMati) or any(_berisi_mati(x) for x in getattr(exc, "exceptions", ()))


async def _harus_mati(kerja):
    """Permintaannya putus karena prosesnya mati (bisa terbungkus kelompok galat server)."""
    try:
        r = await kerja()
    except BaseException as exc:  # noqa: BLE001
        assert _berisi_mati(exc), repr(exc)
        return
    pytest.fail(f"prosesnya tidak mati: {getattr(r, 'text', r)}")


async def _mati_di(monkeypatch, titik, kerja):
    from services import gl_service as gl
    sisip, tandai = gl._insert_entry, gl._tandai_dibalik

    async def _sisip(*a, **kw):
        baru = kw.get("source_type") == "return_logistics"
        if titik == TITIK[0] and not baru or titik == TITIK[2] and baru:
            raise ProsesMati(titik)
        x = await sisip(*a, **kw)
        if titik == TITIK[3] and baru:
            raise ProsesMati(titik)
        return x

    async def _tandai(*a, **kw):
        if titik == TITIK[1]:
            raise ProsesMati(titik)
        return await tandai(*a, **kw)
    with monkeypatch.context() as m:
        m.setattr(gl, "_insert_entry", _sisip)
        m.setattr(gl, "_tandai_dibalik", _tandai)
        await _harus_mati(kerja)


async def _sapu():
    """Penyapu berkala sesudah servernya menyala lagi: yang ditinggalkan dianggap sudah cukup lama."""
    from services import niat
    db, lama = BAG["db"], niat.batas_basi(niat.BASI_MENIT + 1)
    async for n in db.niat_transaksi.find({}, {"_id": 0, "id": 1, "created_at": 1}):      # semuanya mundur bersama: urutannya tetap
        dulu = (datetime.fromisoformat(n["created_at"]) - timedelta(minutes=niat.BASI_MENIT + 1)).isoformat()
        await db.niat_transaksi.update_one({"id": n["id"]}, {"$set": {"created_at": dulu, "updated_at": dulu}})
    await db.journal_entries.update_many({"reversed_by_entry_id": "pending"}, {"$set": {"reversed_claim_at": lama}})
    await db.order_work_locks.delete_many({})
    return await niat.sapu()


@pytest.mark.parametrize("titik", TITIK)
async def test_mati_saat_ongkir_diubah_diteruskan_penyapu(klien, kepala_admin, monkeypatch, titik):
    rid, _ = await _retur(klien, kepala_admin)
    await _mati_di(monkeypatch, titik, lambda: _simpan(klien, kepala_admin, rid, 60_000))
    s = await _sapu()
    assert s["ditemukan"] >= 1 and not s["sisa"], s
    assert await _keadaan(rid) == _utuh()
    assert (await _simpan(klien, kepala_admin, rid, 60_000)).status_code == 200      # disimpan lagi sesudahnya: tetap satu jurnal
    assert await _keadaan(rid) == _utuh()


@pytest.mark.parametrize("titik", TITIK)
@pytest.mark.parametrize("lagi", (60_000, 50_000, 0), ids=("nilai sama", "kembali ke semula", "dikosongkan"))
async def test_mati_lalu_langsung_disimpan_lagi(klien, kepala_admin, monkeypatch, titik, lagi):
    """Orangnya menekan Simpan lagi sebelum penyapu jalan: yang terakhir disimpan yang berlaku, tanpa menunggu 10 menit."""
    rid, _ = await _retur(klien, kepala_admin)
    await _mati_di(monkeypatch, titik, lambda: _simpan(klien, kepala_admin, rid, 60_000))
    r = await _simpan(klien, kepala_admin, rid, lagi)
    assert r.status_code == 200, r.text
    assert await _keadaan(rid) == _utuh(lagi)
    await _sapu()
    assert await _keadaan(rid) == _utuh(lagi)


@pytest.mark.parametrize("titik", TITIK)
async def test_mati_lalu_retur_ditolak(klien, kepala_admin, monkeypatch, titik):
    from services import niat
    rid, _ = await _retur(klien, kepala_admin)
    await _mati_di(monkeypatch, titik, lambda: _simpan(klien, kepala_admin, rid, 60_000))
    # menolak mengambil alih proses yang mati sesudah pegangannya lewat `PAKSA_MENIT`; sebelum itu 409 dan tidak ada yang berubah
    tolak = lambda: klien.post(f"/api/sales-returns/{rid}/reject", headers=kepala_admin, json={"notes": "barang tidak jadi diretur"})   # noqa: E731
    r = await tolak()
    kini = await BAG["db"].sales_returns.find_one({"id": rid}, {"_id": 0, "status": 1})
    assert r.status_code == 409 and kini["status"] != "rejected", r.text
    await BAG["db"].niat_transaksi.update_many({"gl_status": "pending"}, {"$set": {"updated_at": niat.batas_basi(niat.PAKSA_MENIT + 1)}})
    r = await tolak()
    assert r.status_code == 200, r.text
    x = await _keadaan(rid)
    assert (x["beban"], x["berlaku"], x["belum"]) == ({}, 0, 0), x


async def test_pt_tujuan_terkunci_ditolak_sebelum_ada_yang_dibalik(klien, db, kepala_admin):
    from services.book_date import tanggal_buku
    rid, _ = await _retur(klien, kepala_admin)
    kunci = await tutup_periode(KANDA, tanggal_buku()[:7])
    try:
        r = await _simpan(klien, kepala_admin, rid, 60_000, pt=KANDA)
        assert r.status_code == 400 and "tertutup" in r.text.lower() or "ditutup" in r.text.lower(), r.text
        assert await _keadaan(rid) == _utuh(50_000)
        assert await db.journal_entries.count_documents({"ref.return_id": rid}) == 1
    finally:
        await db.period_closings.delete_one({"id": kunci["id"]})
    assert (await _simpan(klien, kepala_admin, rid, 60_000, pt=KANDA)).status_code == 200
    assert await _keadaan(rid) == _utuh(60_000, KANDA)


async def test_pt_asal_terkunci_ditolak_utuh_termasuk_saat_menolak_retur(klien, db, kepala_admin):
    """Ongkir yang sudah di PT terkunci tidak bisa dipindah atau dibatalkan setengah: returnya juga belum berstatus ditolak."""
    from services.book_date import tanggal_buku
    rid, _ = await _retur(klien, kepala_admin)
    kunci = await tutup_periode(KSC, tanggal_buku()[:7])
    try:
        assert (await _simpan(klien, kepala_admin, rid, 60_000, pt=KANDA)).status_code == 400
        r = await klien.post(f"/api/sales-returns/{rid}/reject", headers=kepala_admin, json={"notes": "barang tidak jadi diretur"})
        assert r.status_code == 400, r.text
        assert (await db.sales_returns.find_one({"id": rid}))["status"] == "approved"
        assert await _keadaan(rid) == _utuh(50_000)
    finally:
        await db.period_closings.delete_one({"id": kunci["id"]})


async def test_mati_sesudah_ditolak_ongkirnya_tetap_dibatalkan_penyapu(klien, db, kepala_admin, monkeypatch):
    rid, _ = await _retur(klien, kepala_admin)
    await _mati_di(monkeypatch, TITIK[0], lambda: klien.post(f"/api/sales-returns/{rid}/reject", headers=kepala_admin, json={"notes": "barang tidak jadi diretur"}))
    assert (await db.sales_returns.find_one({"id": rid}))["status"] == "rejected"
    await _sapu()
    x = await _keadaan(rid)
    assert (x["beban"], x["berlaku"], x["belum"]) == ({}, 0, 0), x


async def test_penolakan_yang_gagal_tidak_menyentuh_ongkir(klien, db, kepala_admin, monkeypatch):
    """Penolakannya kalah atau mati sebelum statusnya tertulis: ongkirnya tetap berlaku."""
    from services import return_service
    rid, _ = await _retur(klien, kepala_admin)

    async def putus(*_a, **_k):
        raise ProsesMati("sebelum ditolak")

    async def kalah(*_a, **_k):
        raise ValueError("Retur baru saja berubah oleh pengguna lain")
    for ganti in (putus, kalah):
        with monkeypatch.context() as m:
            m.setattr(return_service, "reject_return", ganti)
            def kirim():
                return klien.post(f"/api/sales-returns/{rid}/reject", headers=kepala_admin, json={"notes": "barang tidak jadi diretur"})
            if ganti is putus:
                await _harus_mati(kirim)
            else:
                assert (await kirim()).status_code == 400
        await _sapu()
        assert await _keadaan(rid) == _utuh(50_000)


async def _semua_roll_ditolak(klien, h, rid, w, kode="R1"):
    r = await klien.post(f"/api/sales-returns/{rid}/approve", headers=h, json={
        "notes": "uji", "roll_decisions": [{"roll_id": w["rolls"][kode]["id"], "decision": "reject", "reason": "bukan barang kita"}]})
    assert r.status_code == 200 and r.json()["status"] == "rejected", r.text


async def test_semua_roll_ditolak_saat_disetujui_ongkirnya_dibatalkan(klien, db, kepala_admin):
    rid, w = await _retur(klien, kepala_admin, setuju=False)
    await _semua_roll_ditolak(klien, kepala_admin, rid, w)
    x = await _keadaan(rid)
    assert (x["beban"], x["berlaku"], x["belum"]) == ({}, 0, 0), x
    lc = (await db.sales_returns.find_one({"id": rid}))["logistics_costs"]
    assert lc["dibatalkan"]["alasan"] and not lc.get("tinjau"), lc


@pytest.mark.parametrize("cara", ("semua roll", "satu retur"))
async def test_ditolak_sesudah_truk_jalan_ongkirnya_tetap_dan_ditandai_untuk_ditinjau(klien, db, kepala_admin, cara):
    """Biaya truk yang sudah jalan nyata walau returnya ditolak; Keuangan yang memutus, dan bisa membatalkannya. Ongkir barang
    pengganti yang belum pernah dikirim tetap dibatalkan."""
    w = await dunia_rqc(db)
    rid = await retur_lama_diperiksa(db, w)      # retur gaya lama, barangnya sudah diterima gudang
    ongkir = [{"type": t, "mode": "third_party", "bearer": "company", "amount": a} for t, a in (("customer_return", 50_000), (JENIS, 30_000))]
    r = await klien.put(f"/api/sales-returns/{rid}/logistics", headers=kepala_admin, json={"costs": ongkir})
    assert r.status_code == 200, r.text
    if cara == "satu retur":
        r = await klien.post(f"/api/sales-returns/{rid}/reject", headers=kepala_admin, json={"notes": "barang tidak jadi diretur"})
        assert r.status_code == 200, r.text
    else:
        await db.sales_returns.update_one({"id": rid}, {"$set": {"status": "pending_approval"}})
        await _semua_roll_ditolak(klien, kepala_admin, rid, w, "RX")
    x = await _keadaan(rid)
    assert (x["beban"], x["berlaku"], x["belum"]) == ({KSC: 50_000}, 1, 0), x
    lc = (await db.sales_returns.find_one({"id": rid}))["logistics_costs"]
    assert "sudah jalan" in lc["tinjau"], lc
    assert await db.notifications.count_documents({"type": "posisi_retur", "ref": {"$regex": f"^{rid}:tinjau_ongkir"}}) >= 1
    assert (await _simpan(klien, kepala_admin, rid, 70_000, jenis="customer_return")).status_code == 400      # sudah ditolak: tidak bisa diisi lagi
    r = await _simpan(klien, kepala_admin, rid, 0)                                                            # hanya bisa dibatalkan
    assert r.status_code == 200, r.text
    x = await _keadaan(rid)
    assert (x["beban"], x["berlaku"], x["belum"]) == ({}, 0, 0), x
    lc = (await db.sales_returns.find_one({"id": rid}))["logistics_costs"]
    assert lc["dibatalkan"]["alasan"] and not lc.get("tinjau"), lc
