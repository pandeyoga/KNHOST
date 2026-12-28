"""G6-A — jawaban rute TULIS sample, desain, pesanan khusus, warna, dan dokumen: sama tersaringnya dengan jawaban baca.

Tiap rute tulis di jalur itu dipanggil sebagai sales pemegang tokonya, sales lain, dan gudang; jawabannya diperiksa apa pun statusnya.
Yang boleh ditulis sales atau gudang harus punya langkah di `_langkah` yang benar-benar berhasil, jadi rute tulis baru yang terbuka
untuk mereka memerahkan uji ini sampai jawabannya ikut diperiksa."""
import types
import typing

import pytest
from pydantic import BaseModel

from core_utils import now_iso
from pembantu_g1h import KSC, uid
from pembantu_g6a import pesanan_beli
from pembantu_g6a_sample import (PEMASOK, PEMBACA, alamat, dunia_sample, hari, penanda, rahasia_pemasok, rute,
                                 simpanan_uji, tulis_sample)
from pembantu_rqc import larik_bertapis

pytestmark = pytest.mark.anyio
AWALAN = ("/api/rnd", "/api/design", "/api/special-orders", "/api/documents", "/api/document-templates", "/api/color-library",
          "/api/perkiraan-selesai", "/api/supplier-contracts")
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
BERKAS = {"file": ("a.png", PNG, "image/png")}
PERAN = {"sales": "sales", "sales2": "sales", "gudang": "gudang"}


@pytest.fixture(autouse=True, scope="module")
def simpanan(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    simpanan_uji(mp, tmp_path_factory)
    with larik_bertapis():
        yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(simpanan, db, klien, akun, sesi, kepala_admin):
    return await dunia_sample(db, klien, akun, sesi, kepala_admin)


class Penulis:
    """Memanggil rute tulis sebagai pembaca tertentu dan mengingat tiap jawabannya."""

    def __init__(self, klien, d):
        self.klien, self.d, self.berhasil, self.gagal, self.bocor = klien, d, set(), [], []

    def periksa(self, siapa: str, metode: str, jalur: str, r) -> None:
        if kena := penanda(r.text, *rahasia_pemasok(self.d, siapa, jalur)):
            self.bocor.append(f"{siapa} {metode} {jalur} ({r.status_code}): {kena}")

    async def __call__(self, siapa: str, rute_: str, isi=None, *, id: str = "", **lain) -> dict:
        metode, jalur = rute_.split()
        url = jalur
        for isian, nilai in {**lain.pop("isian", {}), jalur[jalur.find("{") + 1:jalur.find("}")]: id}.items():
            url = url.replace("{" + isian + "}", str(nilai))
        r = await self.klien.request(metode, url, headers=self.d[f"h_{siapa}"], **({"json": isi} if isi is not None else {}), **lain)
        self.periksa(siapa, metode, jalur, r)
        if r.status_code != 200:
            self.gagal.append(f"{siapa} {metode} {jalur} ({r.status_code}): {r.text[:200]}")
            return {}
        self.berhasil.add((PERAN[siapa], metode, jalur))
        return r.json() if "json" in r.headers.get("content-type", "") else {}


async def _pesanan_khusus(tulis: Penulis, db, d) -> str:
    """Pesanan khusus dari form sampai jadi pesanan penjualan. Mengembalikan id pesanan penjualannya."""
    barang = {"quantity": 100, "unit": "yard", "target_price": 25000, "fabric_type": "woven", "gramasi": 150, "lebar": 150}
    od = await tulis("sales", "POST /api/special-orders", {
        "customer_id": d["cus"]["id"], "title": "Pesanan form", "expected_delivery": hari(60), "entity_id": KSC, "items": [
            {**barang, "source_type": "approved_artwork", "source_design_id": d["desain"], "source_product_id": d["v"],
             "request_types": ["printing"], "description": "Motif"},
            {**barang, "source_type": "customer_reference", "request_types": ["handfeel"], "description": "Polos"}]})
    oid, barang1, barang2 = od.get("id", "-"), *[i["id"] for i in od.get("items") or [{"id": "-"}] * 2]
    await tulis("sales", "POST /api/special-orders/{order_id}/references", id=oid, files=BERKAS, data={"item_id": barang1})
    kini = (await db.special_orders.find_one({"id": oid})).get("payment_term_code") or ""
    await tulis("sales", "PUT /api/special-orders/{order_id}/syarat-bayar", {"payment_term_code": "", "dilihat": {"payment_term_code": kini}}, id=oid)
    await tulis("sales", "POST /api/special-orders/{order_id}/submit", id=oid)
    await tulis("sales", "POST /api/special-orders/{order_id}/redesign", {"item_id": barang1, "reason": "Motifnya diperbesar"}, id=oid)
    await db.special_orders.update_one({"id": oid}, {"$set": {"status": "in_development"}})
    await tulis_sample(db, d, special_order_id=oid, special_order_item_id=barang2, sample_types=["handfeel"])
    await tulis("sales", "POST /api/special-orders/{order_id}/items/{item_id}/cancel", {"reason": "Tidak jadi dipesan"}, id=oid,
                isian={"item_id": barang2})
    # Keputusan pelanggan atas sample yang catatan pemenangnya dirahasiakan: sample revisi lahir dari sample itu.
    await tulis("sales", "POST /api/special-orders/{order_id}/customer-decision", {"decision": "revisi", "note": "Kurang tua"}, id=d["od2"])
    await tulis("sales", "POST /api/special-orders/{order_id}/customer-decision/evidence", id=d["od2"], files=BERKAS)

    siap = await _pesanan_bersample(db, d, status="ready")
    await tulis("sales", "POST /api/special-orders/{order_id}/status", {"status": "shipped"}, id=siap)
    beli = await _pesanan_bersample(db, d, status="confirmed")
    await tulis("gudang", "POST /api/special-orders/{order_id}/create-pr", {"warehouse_id": d["wh"], "submit_now": True}, id=beli)
    # Pesanan penjualannya sudah lahir dan terkirim: konversi ulang dan penyiapan kiriman memakai pesanan yang sama.
    so = uid("so")
    await db.sales_orders.insert_one({
        "id": so, "number": f"KSC/SO-{so[-6:]}", "entity_id": KSC, "customer_id": d["cus"]["id"], "customer_name": d["cus"]["name"],
        "status": "shipped", "source_special_order_id": beli, "total_amount": 2500000, "created_at": now_iso(),
        "items": [{"id": uid("sol"), "product_id": d["v"], "product_name": "Kain", "quantity": 100, "unit": "yard", "price": 25000,
                   "subtotal": 2500000}]})
    for siapa in ("sales", "sales2"):
        await db.special_orders.update_one({"id": beli}, {"$unset": {"linked_sales_order_id": ""}})
        await tulis(siapa, "POST /api/special-orders/{order_id}/convert-to-so", id=beli)
        await tulis(siapa, "POST /api/special-orders/{order_id}/prepare-shipment", id=beli)
    return so


async def _pesanan_bersample(db, d, **isi) -> str:
    od = await pesanan_beli(db, d)
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"customer_id": d["cus"]["id"], "customer_name": d["cus"]["name"], **isi}})
    await tulis_sample(db, d, status="cancelled", special_order_id=od["id"])
    return od["id"]


async def _sample_sales(tulis: Penulis, db, d) -> None:
    spek = {"title": "Spesifikasi form", "base_unit": "yard", "target": {"fabric_type": "woven", "gramasi": 150, "lebar": 1.5},
            "color_target": {"color_id": d["warna"], "name": "Biru"}, "template_id": d["tpl"]}
    s = await tulis("sales", "POST /api/rnd/specs", spek)
    for siapa in ("sales", "sales2"):
        await tulis(siapa, "PATCH /api/rnd/specs/{spec_id}", {"notes": f"Diubah {siapa}"}, id=s.get("id", "-"))
        await tulis(siapa, "PATCH /api/rnd/samples/{sample_id}", {"brief": f"Diubah {siapa}"}, id=d["jalan"])
    await tulis("sales", "POST /api/rnd/specs/{spec_id}/submit", id=s.get("id", "-"))
    await tulis("sales", "POST /api/rnd/samples", {"title": "Sample form", "sample_types": ["handfeel"], "unit": "yard",
                                                   "customer_id": d["cus"]["id"], "spec": {**spek, "title": "Spesifikasi sample form"}})
    polos = await tulis_sample(db, d, spec_id="", spec_number="")
    await tulis("sales", "POST /api/rnd/samples/{sample_id}/spec", spek, id=polos)


async def _sample_gudang(tulis: Penulis, db, d) -> None:
    from services import master_registry
    await tulis("gudang", "POST /api/rnd/samples/{sample_id}/send", {"supplier_ids": [d["sup2"]], "due_date": hari(4)}, id=d["lama1"])
    kelompok = await tulis_sample(db, d, status="draft", color_batch_id=uid("cb"), color_batch_index=1, participants=[], rounds=[])
    await tulis("gudang", "POST /api/rnd/samples/{sample_id}/send-batch", {"supplier_ids": [d["sup"]], "due_date": hari(4)}, id=kelompok)
    jalan = await db.md_samples.find_one({"id": d["jalan"]}, {"_id": 0})
    buka = {"isian": {"round_id": next(r["id"] for r in jalan["rounds"] if r["status"] == "open")}, "id": d["jalan"]}
    await tulis("gudang", "POST /api/rnd/samples/{sample_id}/rounds/{round_id}/attachments", files=BERKAS, **buka)
    await tulis("gudang", "POST /api/rnd/samples/{sample_id}/rounds/{round_id}/submit", {
        "note": "Hasil celup kedua", "performed_by_user_id": d["gudang"]["id"],
        "measurements": {k: 1 for k in await master_registry.measurement_fields_of("labdip", KSC)}}, **buka)
    await tulis("gudang", "POST /api/rnd/samples/{sample_id}/rounds", {"supplier_id": d["sup2"], "due_date": hari(6)}, id=d["jalan"])
    roll = uid("roll")
    await db.inventory_rolls.insert_one({"id": roll, "roll_no": roll, "product_id": d["m"], "warehouse_id": d["wh"], "unit": "yard",
                                         "owner_entity_id": KSC, "status": "available", "length_remaining": 20, "unit_cost": 913713})
    await tulis("gudang", "POST /api/rnd/samples/{sample_id}/issue-material", {"roll_id": roll, "qty": 2}, id=d["jalan"])
    await tulis("gudang", "POST /api/rnd/samples/{sample_id}/finish", {}, id=d["diputus"])
    await tulis("gudang", "POST /api/rnd/samples/{sample_id}/deliver", {"to": "sales", "to_name": "Tim sales"}, id=d["diputus"])
    await tulis("gudang", "PATCH /api/perkiraan-selesai/{jenis}/{dok_id}", {"tanggal": hari(15), "sebab": "bahan", "alasan": "Benang datang"},
                id="sample", isian={"dok_id": d["lama2"]})
    kontrak = await db.supplier_contracts.find_one({"partner_id": d["sup"], "tariff_rate": {"$exists": True}}, {"_id": 0}) or {}
    await tulis("gudang", "POST /api/supplier-contracts/resolve", params={
        "partner_id": d["sup"], "contract_type": kontrak.get("contract_type", ""), "product_id": d["v"]})
    await tulis("gudang", "POST /api/supplier-contracts/tariff-preview", {"product_id": d["v"], "qty": 10, "partner_id": d["sup"]})


async def _dokumen_dan_warna(tulis: Penulis, db, d, so: str) -> None:
    templat = await db.document_templates.find_one({"document_type": "invoice"}, {"_id": 0, "id": 1})
    await db.products.update_one({"id": d["produk"]}, {"$set": {"supplier": PEMASOK, "grade": "B"}})
    milik = uid("col")
    await db.color_library.insert_one({"id": milik, "code": f"KN-{milik[-5:]}", "name": "Merah Toko", "hex": "#AA1111", "status": "active",
                                       "exclusive_customer_id": d["cust"], "exclusive_customer_name": "Toko Uji G1-H",
                                       "supplier_variants": [{"supplier_id": d["sup"], "supplier_name": PEMASOK}], "created_at": now_iso()})
    for siapa in ("sales", "gudang"):
        await tulis(siapa, "POST /api/document-templates/{template_id}/preview", {"source_id": so}, id=templat["id"])
        await tulis(siapa, "POST /api/documents/barcode", {"target_type": "product", "target_id": d["produk"]})
        await tulis(siapa, "POST /api/color-library/{color_id}/use-requests", {
            "target_customer_id": d["cus"]["id"] if siapa == "sales" else "", "reason": "Dipakai pesanan lain"}, id=milik)
    await tulis("sales", "POST /api/color-library", {"code": f"KN-{uid('w')[-5:]}", "name": "Ungu", "hex": "#7711AA"})
    await tulis("sales", "POST /api/design-gallery/{gallery_id}/claims", {"customer_id": d["cus"]["id"], "reason": "Motif pesanan toko ini"},
                id=d["desain"])


@pytest.fixture(scope="module")
async def tertulis(klien, db, d) -> Penulis:
    tulis = Penulis(klien, d)
    so = await _pesanan_khusus(tulis, db, d)
    await _sample_sales(tulis, db, d)
    await _sample_gudang(tulis, db, d)
    await _dokumen_dan_warna(tulis, db, d, so)
    return tulis


async def test_tulisan_yang_berhasil_menjawab_isi_tersaring(tertulis):
    assert not tertulis.gagal, "\n".join(tertulis.gagal)
    assert not tertulis.bocor, "\n".join(tertulis.bocor)


def _contoh(tipe) -> object:
    """Nilai paling sederhana yang lolos pemeriksaan bentuk satu isian."""
    asal, isi = typing.get_origin(tipe), typing.get_args(tipe)
    if asal is typing.Literal:
        return isi[0]
    if asal in (typing.Union, types.UnionType, typing.Annotated):
        return _contoh(isi[0])
    if asal in (list, set, tuple):
        return [_contoh(isi[0])] if isi else []
    if asal is dict or tipe is dict:
        return {}
    if isinstance(tipe, type) and issubclass(tipe, BaseModel):
        return {n: _contoh(f.annotation) for n, f in tipe.model_fields.items() if f.is_required()}
    return {bool: False, int: 1, float: 1, list: []}.get(tipe, "contoh")


def _isi_contoh(rt) -> dict:
    """Badan permintaan contoh satu rute: JSON menurut modelnya, atau berkas untuk rute unggah."""
    medan = getattr(rt.dependant, "body_params", None) or []
    if any(type(m.field_info).__name__ in ("File", "Form") for m in medan):
        return {"files": {m.name: ("a.png", PNG, "image/png") for m in medan if type(m.field_info).__name__ == "File"},
                "data": {m.name: "1" for m in medan if type(m.field_info).__name__ == "Form"}}
    if not medan:
        return {}
    satu = [_contoh(m.field_info.annotation) for m in medan]
    return {"json": satu[0] if len(medan) == 1 else {m.name: v for m, v in zip(medan, satu)}}


async def test_semua_rute_tulis_tersaring_dan_yang_terbuka_punya_langkah(klien, d, tertulis):
    sapu, tanpa_langkah = Penulis(klien, d), set()
    for metode in ("POST", "PUT", "PATCH", "DELETE"):
        for jalur, rt in rute(metode):
            if not jalur.startswith(AWALAN):
                continue
            for siapa in PEMBACA:
                for url in alamat(d, jalur):
                    r = await klien.request(metode, url, headers=d[f"h_{siapa}"], **_isi_contoh(rt))
                    sapu.periksa(siapa, metode, jalur, r)
                    if r.status_code not in (401, 403) and (PERAN[siapa], metode, jalur) not in tertulis.berhasil:
                        tanpa_langkah.add(f"{PERAN[siapa]} {metode} {jalur} ({r.status_code})")
    assert not sapu.bocor, "\n".join(sapu.bocor)
    assert not tanpa_langkah, "terbuka, tetapi jawaban berhasilnya belum diperiksa:\n" + "\n".join(sorted(tanpa_langkah))
