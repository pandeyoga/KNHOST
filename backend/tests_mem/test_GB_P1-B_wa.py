"""P1-B W-2 — kirim WhatsApp: nomor surat jalan dari penerima di alamatnya, lalu pelanggannya; lampiran bernama jenis dan nomor dokumennya."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from services import pdf_service as pdfsvc
from tests_mem.pembantu_kirim import ambil_semua, barang, buat_dunia, pesan, sj, uid

WA = "/api/deliveries/whatsapp"


@pytest.fixture
async def d(db, akun, sesi, kepala_admin):
    return await buat_dunia(db, akun, sesi, kepala_admin)


@pytest.fixture
def tanpa_pdf(monkeypatch):
    """Isi dokumennya sungguhan; hanya mesin PDF-nya yang diganti."""
    async def html(*a, **k):
        k["fmt"] = "html"
        isi, media, built = await asli(*a, **k)
        return isi.encode() if isinstance(isi, str) else isi, media, built
    asli = pdfsvc.render_document
    monkeypatch.setattr(pdfsvc, "render_document", html)


async def surat(klien, db, d, **alamat):
    so = await pesan(klien, db, d, [(await barang(db, d, "Katun WA", rol=(50,)), 50)])
    await ambil_semua(klien, db, d, so["id"])
    r = await klien.post(f"/api/outbound/so/{so['id']}/dispatch-batch", headers=d["h_gdg"], params={"warehouse_id": d["wid"]})
    assert r.status_code == 200, r.text
    s, = await sj(db, so["id"])
    if alamat:
        await db.shipments.update_one({"id": s["id"]}, {"$set": {"ship_to": {**s["ship_to"], **alamat}}})
    return so, s


async def saran(klien, d, jenis, sid):
    r = await klien.get(f"{WA}/recipient/{jenis}/{sid}", headers=d["adm"])
    assert r.status_code == 200, r.text
    return r.json()


async def test_nomor_surat_jalan_dari_penerimanya_lalu_pelanggannya(klien, db, d):
    so, s = await surat(klien, db, d, phone="0812-0000-0009", recipient_name="Pak Dadang")
    r = await saran(klien, d, "shipment", s["id"])
    assert (r["phone"], r["name"], r["mode"]) == ("6281200000009", "Pak Dadang", "customer")
    await db.shipments.update_one({"id": s["id"]}, {"$set": {"ship_to.phone": ""}})
    await db.customers.update_one({"id": so["customer_id"]}, {"$set": {"pic_name": "Bu Rina", "phone": "081377770001"}})
    assert (await saran(klien, d, "shipment", s["id"]))["phone"] == "6281377770001"
    # diambil sendiri: alamat kirim tidak dipakai
    await db.shipments.update_one({"id": s["id"]}, {"$set": {"ship_to": {"phone": "0899", "recipient_name": "X"}, "fulfillment_method": "ambil"}})
    assert (await saran(klien, d, "shipment", s["id"]))["phone"] == "6281377770001"


async def test_dokumen_pelanggan_dan_mitra_lain_juga_terisi(klien, db, d):
    so, _ = await surat(klien, db, d)
    await db.customers.update_one({"id": so["customer_id"]}, {"$set": {"pic_name": "Bu Rina", "phone": "081377770002"}})
    for jenis in ("invoice", "delivery_note", "sales_order"):
        assert (await saran(klien, d, jenis, so["id"]))["phone"] == "6281377770002", jenis
    sup = uid("sup")
    await db.suppliers.insert_one({"id": sup, "name": "CV Benang", "phone": "081377770003", "created_at": now_iso()})
    kb = uid("kb")
    await db.contra_bons.insert_one({"id": kb, "number": "KSC/KB-9", "entity_id": "ent_ksc", "supplier_id": sup, "supplier_name": "CV Benang", "status": "draft", "lines": []})
    r = await saran(klien, d, "contra_bon", kb)
    assert (r["phone"], r["mode"]) == ("6281377770003", "supplier")


async def test_lampiran_bernama_jenis_dan_nomor_suratnya(klien, db, d, tanpa_pdf):
    so, s = await surat(klien, db, d, phone="081200000009")
    r = await klien.post(f"{WA}/send", headers=d["adm"], json={"doc_type": "shipment", "source_id": s["id"], "to": "081200000009"})
    assert r.status_code == 200, r.text
    nomor = s["shipment_no"].replace("/", "-")
    assert r.json()["attachment_name"] == f"Surat Jalan {nomor}.pdf" and s["shipment_no"] in r.json()["caption"]
    assert so["number"] not in r.json()["caption"]
    r = await klien.get(f"/api/pdf/render/shipment/{s['id']}", headers=d["adm"], params={"format": "pdf"})
    assert r.status_code == 200 and f'filename="Surat Jalan {nomor}.pdf"' in r.headers["content-disposition"]


async def test_nama_berkas_semua_jenis_berbahasa_indonesia_dan_aman(db):
    from services.pdf_resolvers import DOC_REGISTRY
    for jenis, reg in DOC_REGISTRY.items():
        nama = pdfsvc.nama_berkas(jenis, "KSC/XX-00012/01")
        assert nama.endswith(" KSC-XX-00012-01.pdf") and "_" not in nama and jenis not in nama, (jenis, nama)
        assert nama.isascii() and not set(nama) & set('/\\:*?"<>|'), (jenis, nama)
        assert nama.split(" ")[0] == reg["label"].split(" ")[0]
    assert pdfsvc.nama_berkas("shipment", "") == "Surat Jalan.pdf"


async def test_nomor_di_halaman_verifikasi_ikut_dokumennya(db):
    from services.esign_service import doc_number
    assert doc_number({"id": "x", "order_number": "KSC/SO-1", "shipment_no": "KSC/SJ-9"}) == "KSC/SJ-9"
    assert doc_number({"id": "x", "po_number": "KSC/PO-1", "bill_number": "BL-7"}) == "BL-7"
    assert doc_number({"id": "x", "po_number": "KSC/PO-1"}) == "KSC/PO-1"
