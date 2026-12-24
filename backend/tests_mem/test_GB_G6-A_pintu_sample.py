"""G6-A putaran 3 — catatan divisi dan harga pemenang di sample hanya dibaca pemegang izin menilai/memutus sample.

Semua rute baca aplikasi disapu sebagai sales pemegang tokonya, sales lain, dan gudang (ketiganya boleh membuka sample), lalu
jawaban tulis, cetakan, dan unduhannya. Rute baru yang mengembalikan sample tanpa penyaji (`services/penyaji_sample.py`)
memerahkan uji ini."""
import asyncio
import datetime as dt
import re

import pytest

from core_utils import now_iso, timeline_entry
from pembantu_g1h import KSC, tanpa_rujukan_roll, uid
from pembantu_g6a import dunia_beli, pesanan_beli, segar
from pembantu_plg import pelanggan
from pembantu_rqc import larik_bertapis
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
CATATAN = "KATADALAM"          # ada di setiap catatan bebas divisi
HARGA = ("913713", "913.713", "913,713")
PEMASOK = "Pemasok Penanda G6A"
#: Nama pemasok diperiksa di jalur yang membawa sample. Sebagai rekanan dokumen (surat perintah kerja, kontrak di jejak dokumen) ia
#: memang tercantum (`field_visibility.KATALOG_SAJA`).
JALUR_SAMPLE = ("/api/rnd", "/api/design", "/api/color-library", "/api/special-orders")
PILIHAN_MITRA = "/api/rnd/revalidation/partners"   # daftar pilihan mitra di form uji ulang, bukan isi sample
LEWATI = ("/stream", "/sse", "/api/live", "/api/handheld/live", "/api/auth/logout", "/backup")


def hari(n: int) -> str:
    return (dt.date.fromisoformat(tanggal_buku()) + dt.timedelta(days=n)).isoformat()


@pytest.fixture(autouse=True, scope="module")
def simpanan(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("berkas"))
    tanpa_rujukan_roll(mp)
    with larik_bertapis():
        yield
    mp.undo()


def _ronde(sup: str, no: int = 1, **isi):
    return {"id": uid("rnd"), "round_no": no, "supplier_id": sup, "supplier_name": PEMASOK, "partner_kind": "supplier",
            "type_code": "labdip", "status": "assessed", "result": "acc", "score": 90, "note": "Warna sudah cocok",
            "due_date": hari(-2), "sent_at": now_iso(), "attachments": [], "measurements": {}, "cost": 913713, **isi}


async def _sample(db, d, status: str = "in_progress", **isi):
    smp = uid("smp")
    dok = {"id": smp, "number": f"KSC/SMP-{smp[-6:]}", "title": "Sample penanda", "entity_id": KSC, "status": status,
           "sample_types": ["labdip"], "spec_id": d["spec"], "spec_number": "KSC/SPEC-G6A", "unit": "yard", "design_id": d["desain"],
           "color_target": {"color_id": d["warna"], "name": "Biru", "hex": "#1F4E99"}, "customer_id": d["cus"]["id"],
           "special_order_id": d["od"], "target_date": hari(5), "purpose": "new_development", "material_issues": [], "cost_total": 913713,
           "participants": [{"supplier_id": d["sup"], "supplier_name": PEMASOK, "partner_kind": "supplier", "status": "invited"}],
           "rounds": [_ronde(d["sup"])], "decision": {}, "timeline": [timeline_entry("created", "Permintaan sample dibuat (draf)", "MD")],
           "created_by": "MD", "created_at": now_iso(), "updated_at": now_iso(), **isi}
    await db.md_samples.insert_one(dict(dok))
    await db.special_orders.update_one({"id": d["od"]}, {"$push": {"sample_ids": smp}})
    return smp


@pytest.fixture(scope="module")
async def d(simpanan, db, klien, akun, sesi, kepala_admin):
    """Pesanan khusus dengan empat sample: sudah diputus lewat API, masih berjalan, dan dua sample lama yang catatannya
    tersimpan menurut cara lama."""
    d = await dunia_beli(db)
    d["sales"], d["sales2"], d["gudang"] = await akun("sales"), await akun("sales"), await akun("warehouse")
    d["cus"] = await pelanggan(db, nama="Toko Penanda G6A", sales_id=d["sales"]["id"])
    await db.suppliers.update_one({"id": d["sup"]}, {"$set": {"name": PEMASOK}})
    od = await pesanan_beli(db, d)
    d["od"], d["v"], d["so"] = od["id"], od["linked_product_id"], uid("so")
    await db.md_samples.delete_many({"special_order_id": od["id"]})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {
        "customer_id": d["cus"]["id"], "customer_name": d["cus"]["name"], "created_by": d["sales"]["email"], "sample_ids": [],
        "status": "in_development", "expected_delivery": hari(60), "routed_at": now_iso()}, "$unset": {"pricing": "", "price_locked": ""}})
    d["desain"], d["warna"], d["spec"] = uid("dsg"), uid("col"), uid("spec")
    await db.design_gallery.insert_one({"id": d["desain"], "code": "DSG-G6A3", "title": "Motif penanda", "status": "approved", "version": 1,
                                        "entity_id": KSC, "files": [], "versions": [], "timeline": [], "created_at": now_iso()})
    await db.color_library.insert_one({"id": d["warna"], "code": "KN-G6A-3", "name": "Biru", "hex": "#1F4E99", "family": "biru",
                                       "status": "active", "created_at": now_iso()})
    tpl = (await db.products.find_one({"id": d["v"]}, {"_id": 0, "template_id": 1}))["template_id"]
    await db.md_specs.insert_one({"id": d["spec"], "number": "KSC/SPEC-G6A", "status": "approved", "product_id": d["v"], "template_id": tpl,
                                  "entity_id": KSC, "title": "Spesifikasi penanda", "target": {"fabric_type": "woven"}, "timeline": [],
                                  "color_target": {"color_id": d["warna"]}, "design_id": d["desain"], "created_at": now_iso()})
    d["diputus"], d["jalan"] = await _sample(db, d), await _sample(db, d)
    lama = f"{CATATAN} lama, {PEMASOK} minta Rp 913.713"
    d["lama1"] = await _sample(db, d, perkiraan_selesai=hari(9), perkiraan_alasan=lama, timeline=[
        timeline_entry("perkiraan", "Perkiraan selesai", "MD", f"9 Januari 2027 (sebelumnya 5 Januari 2027) — {lama}")])
    d["lama2"] = await _sample(db, d, perkiraan_selesai=hari(9), perkiraan_sebab="bahan", perkiraan_alasan=lama, timeline=[
        timeline_entry("perkiraan", "Perkiraan selesai", "MD", f"9 Januari 2027 — Bahan sample belum siap · {lama}")])
    d["h_md"] = await sesi(await akun("md"))
    for sid in (d["diputus"], d["jalan"]):
        r = await klien.patch(f"/api/perkiraan-selesai/sample/{sid}", headers=d["h_md"], json={
            "tanggal": hari(12), "sebab": "bahan", "alasan": f"{CATATAN} perkiraan, {PEMASOK} minta Rp 913.713"})
        assert r.status_code == 200, r.text
    r = await klien.post(f"/api/rnd/samples/{d['diputus']}/decide", headers=kepala_admin, json={
        "supplier_id": d["sup"], "reason_code": "mutu_terbaik", "price": 913713, "note": f"{CATATAN} pemenang",
        "override_reason": f"{CATATAN} tanpa uji wajib", "supplier_sku": "PMS-G6A3"})
    assert r.status_code == 200, r.text
    await db.md_samples.update_one({"id": d["jalan"]}, {"$push": {"rounds": _ronde(d["sup"], 2, status="open", result="")}})
    for siapa in ("sales", "sales2", "gudang"):
        d[f"h_{siapa}"] = await sesi(d[siapa])
    return d


def _penanda(teks: str, nama: bool) -> list:
    out = [CATATAN] if CATATAN in teks else []
    out += ["harga pemenang"] if any(h in teks for h in HARGA) else []
    return out + (["nama pemasok"] if nama and PEMASOK in teks else [])


def _alamat(d, jalur: str) -> list:
    """Alamat yang dicoba untuk satu rute: tiap sample bila rutenya milik sample, selain itu dokumen di sekitarnya."""
    isi = {"customer_id": d["cus"]["id"], "cid": d["cus"]["id"], "product_id": d["v"], "gallery_id": d["desain"], "design_id": d["desain"],
           "color_id": d["warna"], "spec_id": d["spec"], "od_id": d["od"], "supplier_id": d["sup"], "jenis": "sample"}
    if jalur.startswith("/api/special-orders"):
        isi["order_id"] = d["od"]
    if "sample" not in jalur and "doc_id" not in jalur and "source_id" not in jalur and "{ref_id}" not in jalur:
        pilihan = [d["diputus"]]
    else:
        pilihan = [d[k] for k in ("diputus", "jalan", "lama1", "lama2")]
    out = []
    for sid in pilihan:
        url = jalur.replace("{doc_type}", "md_sample_work_order" if "/pdf/" in jalur else "md_sample").replace("{ref_type}", "md_sample")
        out.append(re.sub(r"\{([^}:]+)[^}]*\}", lambda m: isi.get(m[1], sid), url))   # noqa: B023
    return list(dict.fromkeys(out)) + ([jalur.replace("{doc_type}", "sample").replace("{doc_id}", d["diputus"])]
                                       if "{doc_type}/{doc_id}" in jalur and "/pdf/" not in jalur else [])


PARAM = {"/api/documents/trace-search": "q=Sample", "/api/documents/resolve": "number=SMP", "/api/rnd/labdip-history": "color_id=WARNA",
         "/api/documents/trace/{doc_type}/{doc_id}/print": "format=html", "/api/pdf/render/{doc_type}/{source_id}": "format=html"}


async def _sapu(klien, d, h, *, nama: bool) -> tuple:
    import server
    bocor, terbaca = {}, set()
    for rt in server.app.routes:
        jalur = getattr(rt, "path", "")
        if not jalur.startswith("/api/") or "GET" not in (getattr(rt, "methods", None) or set()) or any(x in jalur for x in LEWATI):
            continue
        for url in _alamat(d, jalur):
            tanya = PARAM.get(jalur, "").replace("WARNA", d["warna"])
            try:
                r = await asyncio.wait_for(klien.get(url + (f"?{tanya}" if tanya else ""), headers=h), timeout=20)
            except Exception:  # noqa: BLE001 — rute yang galat di basis data tiruan tidak mengembalikan apa-apa
                continue
            if r.status_code != 200:
                continue
            terbaca.add(jalur)
            kena = _penanda(r.text, nama and jalur.startswith(JALUR_SAMPLE) and jalur != PILIHAN_MITRA)
            if kena:
                bocor[url] = kena
    return terbaca, bocor


@pytest.mark.parametrize("siapa", ["sales", "sales2", "gudang"])
async def test_semua_rute_baca_tanpa_catatan_dalam_dan_harga_pemenang(klien, d, siapa):
    terbaca, bocor = await _sapu(klien, d, d[f"h_{siapa}"], nama=siapa != "gudang")   # gudang membuka data pemasok
    assert {"/api/rnd/samples", "/api/rnd/samples/{sample_id}"} <= terbaca
    assert len(terbaca) > 60, f"hanya {len(terbaca)} rute terbaca"
    assert not bocor, "\n".join(f"{u}: {k}" for u, k in bocor.items())


async def test_unduhan_daftar_sample_tanpa_catatan_dalam(klien, d):
    async def kumpulan(siapa):
        r = await klien.get("/api/export-center/datasets", headers=d[f"h_{siapa}"])
        assert r.status_code == 200, r.text
        return {x["id"]: [c["key"] for c in x["columns"]] for x in r.json()["datasets"]}

    assert "md_samples" not in await kumpulan("gudang")
    for siapa in ("sales", "sales2"):
        isi = {"dataset": "md_samples", "columns": (await kumpulan(siapa))["md_samples"]}
        r = await klien.post("/api/export-center/preview", headers=d[f"h_{siapa}"], json=isi)
        assert r.status_code == 200 and len(r.json()["rows"]) >= 4 and not _penanda(r.text, True), r.text
        r = await klien.post("/api/export-center/quick", headers=d[f"h_{siapa}"], json={**isi, "format": "csv"})
        assert r.status_code == 200 and "SMP" in r.text and not _penanda(r.text, True), r.text


async def test_riwayat_menampilkan_sebab_umum_tanpa_catatan_bebasnya(klien, d):
    async def riwayat(sid, h):
        r = await klien.get(f"/api/rnd/samples/{sid}", headers=h)
        assert r.status_code == 200, r.text
        return next(t for t in r.json()["timeline"] if t["event"] == "perkiraan")

    assert (await riwayat(d["jalan"], d["h_sales"]))["note"].endswith(" — Bahan sample belum siap")
    assert (await riwayat(d["lama1"], d["h_sales"]))["note"] == "9 Januari 2027 (sebelumnya 5 Januari 2027)"
    assert (await riwayat(d["lama2"], d["h_sales"]))["note"] == "9 Januari 2027 — Bahan sample belum siap"
    dalam = await riwayat(d["jalan"], d["h_md"])
    assert CATATAN not in dalam["note"] and CATATAN in dalam["catatan_internal"]
    assert CATATAN in (await riwayat(d["lama1"], d["h_md"]))["note"]


async def test_penilai_tetap_membaca_catatan_dan_harga(klien, d):
    r = (await klien.get(f"/api/rnd/samples/{d['diputus']}", headers=d["h_md"])).json()
    assert r["decision"]["price"] == 913713 and CATATAN in r["decision"]["note"] and r["cost_total"] > 0
    baris = next(x for x in (await klien.get("/api/rnd/samples", headers=d["h_md"])).json()["items"] if x["id"] == d["jalan"])
    assert CATATAN in baris["perkiraan_alasan"] and baris["rounds"][0]["cost"] == 913713


async def test_hak_baca_mengikuti_izin_bukan_nama_peran(klien, d, akun, sesi, peran_tanpa_acuan):
    lihat = await sesi(await akun(await peran_tanpa_acuan({"rnd": ["view"]})))
    nilai = await sesi(await akun(await peran_tanpa_acuan({"rnd": ["view", "assess"]})))
    biaya = await sesi(await akun(await peran_tanpa_acuan({"rnd": ["view"], "od_pricing": ["view_cost"], "nominal": ["harga_pokok"]})))
    isi = {}
    for nama, h in (("lihat", lihat), ("nilai", nilai), ("biaya", biaya)):
        r = await klien.get(f"/api/rnd/samples/{d['diputus']}", headers=h)
        assert r.status_code == 200, r.text
        isi[nama] = r.json()
    assert "note" not in isi["lihat"]["decision"] and "price" not in isi["lihat"]["decision"] and "cost_total" not in isi["lihat"]
    assert CATATAN in isi["nilai"]["decision"]["note"] and "price" not in isi["nilai"]["decision"]
    assert "note" not in isi["biaya"]["decision"] and isi["biaya"]["decision"]["price"] == 913713


async def test_jawaban_sesudah_menulis_juga_tersaring(klien, d):
    """Dijalankan terakhir: sample yang diputus ditandai jadi lalu diserahkan."""
    jawab = [("sales", await klien.patch(f"/api/rnd/samples/{d['jalan']}", headers=d["h_sales"], json={"brief": "Warna lebih muda"})),
             ("gudang", await klien.post(f"/api/rnd/samples/{d['diputus']}/finish", headers=d["h_gudang"], json={})),
             ("gudang", await klien.post(f"/api/rnd/samples/{d['diputus']}/deliver", headers=d["h_gudang"], json={"to": "sales"}))]
    for siapa, r in jawab:
        assert r.status_code == 200, r.text
        assert r.json()["timeline"] and not _penanda(r.text, siapa == "sales"), r.request.url.path
