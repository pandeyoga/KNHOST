"""Dunia uji penyaji sample (G6-A) — sample berpenanda di semua tempat isinya muncul, dan sapuan jawabannya.

Setiap catatan bebas divisi memuat `CATATAN`, harga dan biayanya `HARGA`, dan kedua pemasoknya bernama `PEMASOK`/`PEMASOK2`; jadi
satu jawaban cukup dicari penandanya. Dibaca sebagai sales pemegang tokonya, sales lain, dan gudang."""
import asyncio
import datetime as dt
import re
from typing import Any, Dict, List

from core_utils import now_iso, timeline_entry
from pembantu_g1h import KSC, tanpa_rujukan_roll, uid
from pembantu_g6a import dunia_beli, pesanan_beli
from pembantu_plg import pelanggan
from services.book_date import tanggal_buku

CATATAN = "KATADALAM"          # ada di setiap catatan bebas divisi
HARGA = ("913713", "913.713", "913,713")
PEMASOK, PEMASOK2 = "Pemasok Penanda G6A", "Tenunan Penanda Kedua"
PEMBACA = ("sales", "sales2", "gudang")
#: Nama pemasok diperiksa di jalur yang membawa sample dan warnanya. Sebagai rekanan dokumen (surat perintah kerja, kontrak di
#: jejak dokumen) ia memang tercantum (`field_visibility.KATALOG_SAJA`).
JALUR_SAMPLE = ("/api/rnd", "/api/design", "/api/color-library", "/api/special-orders", "/api/products", "/api/product-templates",
                "/api/restock-sources", "/api/catalog", "/api/perkiraan-selesai", "/api/documents/barcode")
PILIHAN_MITRA = "/api/rnd/revalidation/partners"   # daftar pilihan mitra di form uji ulang, bukan isi sample
LEWATI = ("/stream", "/sse", "/api/live", "/api/handheld/live", "/api/auth/logout", "/backup")


def hari(n: int) -> str:
    return (dt.date.fromisoformat(tanggal_buku()) + dt.timedelta(days=n)).isoformat()


def simpanan_uji(mp, tmp_path_factory) -> None:
    from services import storage_service
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("berkas"))
    tanpa_rujukan_roll(mp)


def ronde(sup: str, no: int = 1, nama: str = PEMASOK, **isi) -> Dict[str, Any]:
    return {"id": uid("rnd"), "round_no": no, "supplier_id": sup, "supplier_name": nama, "partner_kind": "supplier",
            "type_code": "labdip", "status": "assessed", "result": "acc", "score": 90, "note": f"Contoh dari {nama} sudah cocok",
            "assess_note": f"Warna {nama} mendekati", "over_limit_reason": f"{CATATAN} lewat batas", "due_date": hari(-2),
            "sent_at": now_iso(), "received_at": now_iso(), "attachments": [], "measurements": {}, "cost": 913713, **isi}


def peserta(sup: str, nama: str = PEMASOK) -> Dict[str, Any]:
    return {"supplier_id": sup, "supplier_name": nama, "partner_kind": "supplier", "status": "invited"}


async def tulis_sample(db, d, status: str = "in_progress", **isi) -> str:
    smp = uid("smp")
    dok = {"id": smp, "number": f"KSC/SMP-{smp[-6:]}", "title": "Sample penanda", "entity_id": KSC, "status": status,
           "sample_types": ["labdip"], "spec_id": d["spec"], "spec_number": "KSC/SPEC-G6A", "unit": "yard", "design_id": d["desain"],
           "color_target": {"color_id": d["warna"], "name": "Biru", "hex": "#1F4E99"}, "customer_id": d["cus"]["id"],
           "special_order_id": d["od"], "target_date": hari(5), "purpose": "new_development", "cost_total": 913713,
           "material_issues": [{"id": uid("mi"), "roll_no": "R1", "product_name": "Kain", "qty": 1, "unit": "yard", "unit_cost": 913713,
                                "cost": 913713, "note": f"{CATATAN} bahan", "issued_by": "Gudang", "issued_at": now_iso()}],
           "participants": [peserta(d["sup"])], "rounds": [ronde(d["sup"])], "decision": {},
           "timeline": [timeline_entry("created", "Permintaan sample dibuat (draf)", "MD")],
           "created_by": "MD", "created_at": now_iso(), "updated_at": now_iso(), **isi}
    await db.md_samples.insert_one(dict(dok))
    await db.special_orders.update_one({"id": dok["special_order_id"]}, {"$push": {"sample_ids": smp}})
    return smp


async def _pesanan(db, d) -> Dict[str, Any]:
    """Pesanan khusus toko itu yang sudah masuk pengembangan, belum ada sample-nya."""
    od = await pesanan_beli(db, d)
    await db.md_samples.delete_many({"special_order_id": od["id"]})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {
        "customer_id": d["cus"]["id"], "customer_name": d["cus"]["name"], "created_by": d["sales"]["email"], "sample_ids": [],
        "status": "in_development", "expected_delivery": hari(60), "routed_at": now_iso()}, "$unset": {"pricing": "", "price_locked": ""}})
    return od


async def _spesifikasi(db, d, **isi) -> str:
    sid = uid("spec")
    await db.md_specs.insert_one({"id": sid, "number": f"KSC/SPEC-{sid[-6:]}", "status": "approved", "entity_id": KSC, "base_unit": "yard",
                                  "title": "Spesifikasi penanda", "target": {"fabric_type": "woven", "gramasi": 150, "lebar": 1.5, "stage": "finished"},
                                  "timeline": [], "color_target": {"color_id": d["warna"], "name": "Biru"}, "design_id": d["desain"],
                                  "created_at": now_iso(), **isi})
    return sid


async def _ok(r) -> Dict[str, Any]:
    assert r.status_code == 200, f"{r.request.url.path}: {r.text[:400]}"
    return r.json()


async def dunia_sample(db, klien, akun, sesi, admin) -> Dict[str, Any]:
    """Pesanan pertama: sample diputus lewat API, dua pemasok yang masih berjalan, dan dua sample yang catatannya tersimpan
    menurut cara lama. Pesanan kedua: semua sample-nya sudah diputus sekaligus spesifikasinya disetujui, produknya lahir, lalu
    diuji ulang, gagal, dan PIC meminta uji ulang lagi."""
    d = await dunia_beli(db)
    d["sales"], d["sales2"], d["gudang"] = await akun("sales"), await akun("sales"), await akun("warehouse")
    d["cus"], d["sup2"] = await pelanggan(db, nama="Toko Penanda G6A", sales_id=d["sales"]["id"]), uid("sup")
    await db.suppliers.update_one({"id": d["sup"]}, {"$set": {"name": PEMASOK}})
    await db.suppliers.insert_one({"id": d["sup2"], "name": PEMASOK2, "code": d["sup2"][-8:].upper(), "entity_id": KSC, "status": "active",
                                   "created_at": now_iso()})
    d["desain"], d["warna"] = uid("dsg"), uid("col")
    await db.design_gallery.insert_one({"id": d["desain"], "code": f"DSG-{d['desain'][-5:]}", "title": "Motif penanda", "status": "approved",
                                        "version": 1, "entity_id": KSC, "files": [], "versions": [], "timeline": [], "created_at": now_iso()})
    await db.color_library.insert_one({"id": d["warna"], "code": f"KN-{d['warna'][-5:]}", "name": "Biru", "hex": "#1F4E99", "family": "biru",
                                       "status": "active", "created_at": now_iso()})
    await db.color_library.insert_one({"id": uid("col"), "code": f"KN-{uid('w')[-5:]}", "name": "Merah lama", "hex": "#AA1111",   # tanpa nama warna
                                       "status": "active", "created_at": now_iso(), "supplier_variants": [
                                           {"supplier_id": d["sup"], "supplier_name": PEMASOK}]})
    od, od2 = await _pesanan(db, d), await _pesanan(db, d)
    d["od"], d["od2"], d["v"] = od["id"], od2["id"], od["linked_product_id"]
    tpl = (await db.products.find_one({"id": d["v"]}, {"_id": 0, "template_id": 1}))["template_id"]
    d["spec"] = await _spesifikasi(db, d, product_id=d["v"], template_id=tpl)
    d["tpl"] = uid("tplp")
    await db.product_templates.insert_one({"id": d["tpl"], "name": f"Artikel {d['tpl'][-4:]}", "stage": "finished", "fabric_type": "woven",
                                           "base_unit": "yard", "status": "active", "created_at": now_iso()})
    d["spec2"] = await _spesifikasi(db, d, status="draft", lifecycle="konsep", template_id=d["tpl"], sku_hint=f"G6A-{uid('n')[-5:].upper()}")
    d["h_md"], d["h_admin"] = await sesi(await akun("md")), admin

    d["diputus"] = await tulis_sample(db, d)
    d["jalan"] = await tulis_sample(db, d, participants=[peserta(d["sup"]), peserta(d["sup2"], PEMASOK2)], rounds=[
        ronde(d["sup"]), ronde(d["sup2"], 1, PEMASOK2, result="tolak")])
    lama = f"{CATATAN} lama, {PEMASOK} minta Rp 913.713"
    d["lama1"] = await tulis_sample(db, d, perkiraan_selesai=hari(9), perkiraan_alasan=lama, timeline=[
        timeline_entry("perkiraan", "Perkiraan selesai", "MD", f"9 Januari 2027 (sebelumnya 5 Januari 2027) — {lama}")])
    d["lama2"] = await tulis_sample(db, d, perkiraan_selesai=hari(9), perkiraan_sebab="bahan", perkiraan_alasan=lama, timeline=[
        timeline_entry("perkiraan", "Perkiraan selesai", "MD", f"9 Januari 2027 — Bahan sample belum siap · {lama}")])
    d["lahir"] = await tulis_sample(db, d, special_order_id=d["od2"], spec_id=d["spec2"], sample_types=["labdip", "handfeel"])
    for sid in (d["diputus"], d["jalan"], d["lahir"]):
        await _ok(await klien.patch(f"/api/perkiraan-selesai/sample/{sid}", headers=d["h_md"], json={
            "tanggal": hari(12), "sebab": "bahan", "alasan": f"{CATATAN} perkiraan, {PEMASOK} minta Rp 913.713"}))
    putusan = {"supplier_id": d["sup"], "reason_code": "mutu_terbaik", "price": 913713, "note": f"{CATATAN} pemenang {PEMASOK}",
               "override_reason": f"{CATATAN} tanpa uji wajib", "supplier_color_name": "Blue 77", "supplier_color_code": "B77"}
    await _ok(await klien.post(f"/api/rnd/samples/{d['diputus']}/decide", headers=admin, json={**putusan, "supplier_sku": "PMS-G6A3"}))
    lahir = await _ok(await klien.post(f"/api/rnd/samples/{d['lahir']}/decide", headers=admin, json={
        **putusan, "supplier_sku": "PMS-G6A4", "supplier_item_name": "Kain versi pemasok", "approve_spec": True}))
    d["produk"] = lahir["decision"]["product_id"]
    assert d["produk"], lahir["decision"]
    await db.color_library.update_one({"id": d["warna"]}, {"$push": {"supplier_variants": {
        "supplier_id": d["sup2"], "supplier_name": PEMASOK2, "supplier_color_name": "Navy 9", "supplier_color_code": "N9",
        "sample_id": d["jalan"], "sample_number": "KSC/SMP-LAIN", "at": "2027-12-31T00:00:00+00:00"}}})
    from services import color_service
    await color_service.sync_product_colors(d["produk"])
    await db.product_templates.update_many({"id": {"$in": [d["tpl"], tpl]}}, {"$set": {   # catatan sumber restock menurut cara lama
        "restock_source.mode": "supplier", "restock_source.note": f"Otomatis: pemenang sample KSC/SMP-1 — {PEMASOK}"}})
    ulang = await _ok(await klien.post("/api/rnd/samples", headers=admin, json={
        "product_id": d["produk"], "sample_types": ["handfeel"], "revalidation_supplier_id": d["sup"],
        "revalidation_reason": "Keluhan pelanggan", "title": "Uji ulang penanda"}))
    d["ulang"] = ulang["id"]
    await db.md_samples.update_one({"id": d["ulang"]}, {"$set": {"status": "assessed", "special_order_id": d["od"], "rounds": [
        ronde(d["sup"], type_code="handfeel", result="tolak")]}})
    await _ok(await klien.post(f"/api/rnd/samples/{d['ulang']}/decide", headers=admin, json={"result": "fail", "note": f"{CATATAN} temuan gagal"}))
    pic = await _ok(await klien.post(f"/api/rnd/samples/{d['ulang']}/pic-decision", headers=d["h_md"], json={
        "action": "retest", "reason": f"{CATATAN} alasan PIC"}))
    d["ulang2"] = pic["retest"]["id"]
    await db.md_samples.update_one({"id": d["jalan"]}, {"$push": {"rounds": ronde(d["sup"], 2, status="open", result="")}})
    d["samples"] = [d[k] for k in ("diputus", "jalan", "lama1", "lama2", "lahir", "ulang", "ulang2")]
    for siapa in PEMBACA:
        d[f"h_{siapa}"] = await sesi(d[siapa])
    return d


def penanda(teks: str, *rahasia: str) -> List[str]:
    """Isi yang tidak boleh ada di satu jawaban; `rahasia` = nama dan id pemasok bila pembacanya tidak boleh tahu."""
    out = [CATATAN] if CATATAN in teks else []
    out += ["harga pemenang"] if any(h in teks for h in HARGA) else []
    return out + [f"pemasok ({x})" for x in rahasia if x and x.casefold() in teks.casefold()]


def rahasia_pemasok(d, siapa: str, jalur: str) -> List[str]:
    if siapa == "gudang" or not jalur.startswith(JALUR_SAMPLE) or jalur == PILIHAN_MITRA:   # gudang membuka data pemasok
        return []
    # Rute artikel menyimpan id mitra tiap langkahnya (dibutuhkan saat rute disimpan ulang); namanya tetap tidak ada.
    return [PEMASOK, PEMASOK2] + ([] if jalur.startswith(("/api/products", "/api/product-templates")) else [d["sup"], d["sup2"]])


#: Isian jalur → dokumen di dunia uji. Yang tidak tercantum diisi id sample.
def isian_jalur(d) -> Dict[str, List[str]]:
    return {"customer_id": [d["cus"]["id"]], "cid": [d["cus"]["id"]], "product_id": [d["produk"], d["v"]], "template_id": [d["tpl"]],
            "gallery_id": [d["desain"]], "design_id": [d["desain"]], "color_id": [d["warna"]], "spec_id": [d["spec"], d["spec2"]],
            "od_id": [d["od"], d["od2"]], "supplier_id": ["mitra-a"], "jenis": ["sample"], "version": ["1"]}


def alamat(d, jalur: str) -> List[str]:
    """Alamat yang dicoba untuk satu rute: tiap dokumen yang cocok dengan isian jalurnya."""
    isi = isian_jalur(d)
    if jalur.startswith("/api/special-orders"):
        isi["order_id"] = isi["od_id"]
    if jalur.startswith("/api/products"):
        isi["pid"] = isi["product_id"]
    pdf = "/pdf/" in jalur
    jenis = [("md_sample_work_order" if pdf else "md_sample", d["samples"])]
    if "{doc_type}" in jalur or "{ref_type}" in jalur:
        jenis += [] if pdf else [("sample", d["samples"][:1]), ("md_spec", isi["spec_id"]), ("special_order", isi["od_id"])]
    out = []
    for tipe, dokumen in jenis:
        urls = [jalur.replace("{doc_type}", tipe).replace("{ref_type}", tipe)]
        for isian in dict.fromkeys(re.findall(r"\{[^}]+\}", jalur)):
            nilai = isi.get(isian.strip("{}").split(":")[0], dokumen)
            urls = [u.replace(isian, n) for u in urls for n in nilai]
        out += urls
    return list(dict.fromkeys(out))


def rute(metode: str):
    import server
    for rt in server.app.routes:
        jalur = getattr(rt, "path", "")
        if jalur.startswith("/api/") and metode in (getattr(rt, "methods", None) or ()) and not any(x in jalur for x in LEWATI):
            yield jalur, rt


PARAM = {"/api/documents/trace-search": "q=Sample", "/api/documents/resolve": "number=SMP", "/api/rnd/labdip-history": "color_id=WARNA",
         "/api/documents/trace/{doc_type}/{doc_id}/print": "format=html", "/api/pdf/render/{doc_type}/{source_id}": "format=html"}


async def sapu_baca(klien, d, siapa: str) -> tuple:
    bocor, terbaca = {}, set()
    for jalur, _rt in rute("GET"):
        rahasia = rahasia_pemasok(d, siapa, jalur)
        for url in alamat(d, jalur):
            tanya = PARAM.get(jalur, "").replace("WARNA", d["warna"])
            try:
                r = await asyncio.wait_for(klien.get(url + (f"?{tanya}" if tanya else ""), headers=d[f"h_{siapa}"]), timeout=20)
            except Exception:  # noqa: BLE001 — rute yang galat di basis data tiruan tidak mengembalikan apa-apa
                continue
            if r.status_code != 200:
                continue
            terbaca.add(jalur)
            if kena := penanda(r.text, *rahasia):
                bocor[url] = kena
    return terbaca, bocor
