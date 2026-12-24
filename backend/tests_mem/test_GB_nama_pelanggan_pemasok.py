"""Keputusan pemilik 24 Des 2026 — surat yang keluar ke pemasok atau mitra tidak menyebut nama pelanggan; gantinya nomor
pesanan. Namanya dulu ikut lewat judul sample, kepala catatan pesanan khusus, dan baris peruntukan surat jalan makloon."""
import pytest

from pembantu_g1h import KSC, uid
from services import cetak_pemasok, pdf_service

pytestmark = pytest.mark.anyio
TOKO = "Toko Gorden Mutiara Interior & Perlengkapan Rumah"
NOMOR = "SORD-261224-0099"


async def _cetak(jenis, dok_id):
    return (await pdf_service.build_document(jenis, dok_id, KSC))["doc"]


async def _pengantar(db, s):
    """Kalimat pembuka bawaan surat sample (hanya tercetak bila naskah templatnya tidak menggantinya)."""
    from services.pdf_resolvers import resolve_md_sample_work_order as susun
    return (await cetak_pemasok.sembunyikan_pelanggan(await susun(dict(s), db), "md_sample_work_order", s, db))["intro_text"]


def _teks(o):
    if isinstance(o, dict):
        return " ".join(_teks(v) for k, v in o.items() if k != "src")
    return " ".join(_teks(x) for x in o) if isinstance(o, list) else str(o)


async def _sample(db, **kw):
    s = {"id": uid("smp"), "entity_id": KSC, "number": f"UJI/{uid('SMP')}", "status": "requested", "sample_types": ["handfeel"],
         "title": f"Seragam kotak merah — {TOKO} (item 1)", "customer_name": TOKO, "customer_id": "", "created_by": "Mira",
         "brief": f"Pesanan khusus {NOMOR} · {TOKO} · item 1: Seragam kotak merah\nJumlah: 100 meter",
         "special_order_number": NOMOR, "participants": [{"supplier_id": "sup_uji", "supplier_name": "PT Tenun Uji"}],
         "rounds": [], "created_at": "2026-12-01T00:00:00+00:00", **kw}
    await db.md_samples.insert_one(dict(s))
    return s


async def test_surat_sample_menyebut_nomor_pesanan_bukan_nama_pelanggan(db):
    s = await _sample(db)
    isi = await _cetak("md_sample_work_order", s["id"])
    semua = _teks(isi)
    assert TOKO not in semua and "Mutiara" not in semua
    assert NOMOR in semua and "“Seragam kotak merah (item 1)”" in await _pengantar(db, s)
    assert isi["notes"].startswith(f"Pesanan khusus {NOMOR} · item 1: Seragam kotak merah\nJumlah: 100 meter")
    assert isi["party_to"]["name"] == "PT Tenun Uji"
    lama = await db.md_samples.find_one({"id": s["id"]}, {"_id": 0})
    assert lama["customer_name"] == TOKO and TOKO in lama["title"], "dokumen tersimpan tidak diubah"


async def test_nama_yang_diketik_orang_dan_nama_lama_ikut_hilang(db):
    """Nama di master bisa sudah diganti; yang tertulis di surat bisa nama lama, nama baru, atau beda huruf besar."""
    cid = uid("cus")
    await db.customers.insert_one({"id": cid, "name": "Butik Bali Indah Baru", "status": "active"})
    s = await _sample(db, title="Labdip ungu — Butik Bali Indah", customer_name="Butik Bali Indah", customer_id=cid, brief="",
                      special_order_number="", rounds=[{"supplier_id": "sup_uji", "note": "untuk BUTIK BALI INDAH BARU, segera"}])
    isi = await _cetak("md_sample_work_order", s["id"])
    assert "bali indah" not in _teks(isi).lower()
    assert "“Labdip ungu”" in await _pengantar(db, s) and isi["notes"] == "untuk pelanggan kami, segera"


async def test_surat_jalan_makloon_menyebut_pesanan(db):
    kirim = {"id": uid("mks"), "entity_id": KSC, "number": f"UJI/{uid('SJM')}", "kind": "send", "mko_number": "MKO-1", "step_seq": 1,
             "stage_label": "Celup", "from": {"name": "Gudang Uji"}, "to": {"name": "CV Celup Uji"}, "product": {"name": "Grey Uji"},
             "rolls": [], "total_qty": 10, "unit": "meter", "created_at": "2026-12-01T00:00:00+00:00",
             "purpose": {"kind": "pelanggan", "customer_name": TOKO}}
    await db.makloon_shipments.insert_one(dict(kirim))
    isi = await _cetak("makloon_sj", kirim["id"])
    assert TOKO not in _teks(isi) and isi["party_to"]["name"] == "CV Celup Uji"
    assert next(m["value"] for m in isi["meta"] if m["label"] == "Peruntukan") == "Untuk pesanan pelanggan"


async def test_surat_yang_sudah_ditandatangani_tidak_berubah(db):
    po = {"id": uid("po"), "entity_id": KSC, "po_number": f"UJI/{uid('PO')}", "status": "approved", "items": [], "customer_name": TOKO,
          "notes": f"Pesanan khusus {NOMOR} · {TOKO}", "created_at": "2026-12-01T00:00:00+00:00"}
    await db.purchase_orders.insert_one(dict(po))
    assert TOKO not in _teks(await _cetak("purchase_order", po["id"]))
    await db.document_signatures.insert_one({"id": uid("ttd"), "doc_type": "purchase_order", "source_id": po["id"], "status": "signed",
                                             "signed_at": "2026-12-02T00:00:00+00:00"})
    assert TOKO in _teks(await _cetak("purchase_order", po["id"])), "isi yang ditandatangani dibiarkan apa adanya"


async def test_dokumen_pelanggan_dan_dalam_tetap_menyebut_nama():
    from services.pdf_resolvers import DOC_REGISTRY, DOKUMEN_PELANGGAN
    assert cetak_pemasok.DOKUMEN_PEMASOK <= set(DOC_REGISTRY)
    assert not cetak_pemasok.DOKUMEN_PEMASOK & DOKUMEN_PELANGGAN


@pytest.mark.parametrize("teks, hasil", [
    ("Toko Adi — kain merah", "kain merah"), ("Kain untuk Toko Adi", f"Kain untuk {NOMOR}"), ("Toko Adi", NOMOR),
    ("Toko Adinda", "Toko Adinda"), ("Untuk pelanggan Toko Adi", f"Untuk pesanan {NOMOR}"), ("Bunga · Toko Adi · item 2", "Bunga · item 2")])
def test_kalimat_tetap_enak_dibaca(teks, hasil):
    assert cetak_pemasok.tanpa_nama(teks, {"Toko Adi": NOMOR}) == hasil
