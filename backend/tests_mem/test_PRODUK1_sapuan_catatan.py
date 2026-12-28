"""PRODUK-1 — catatan pendaftaran tidak keluar dari pintu mana pun (INV-PRODUK-01).

Setiap alamat GET aplikasi diketuk sebagai peran yang tidak boleh mengubah produk, dengan artikel, varian, roll, pesanan, dan sorotan etalase
yang barangnya masih menyimpan kalimat pendaftaran (cara lama di `description`, cara baru di `catatan_kerja`). Alamat baru ikut diketuk dengan
sendirinya: daftarnya dibaca dari aplikasi, bukan ditulis di sini.

Jaring di jawaban (`redaksi_respons`) DIMATIKAN selama sapuan, jadi yang dibuktikan sumbernya; jaringnya sendiri diuji terpisah.

    python -m pytest backend/tests_mem/test_PRODUK1_sapuan_catatan.py -n 0 -q
"""
import re

import pytest

from services import catatan_artikel as ca

pytestmark = pytest.mark.anyio
KSC, TPL, LAMA_ID, BARU_ID = "ent_ksc", "ptpl_sapu", "prod_sapulama", "prod_sapubaru"
TANDA = "Persiapan_Barang_Sapu"
CATATAN = (f"Barang baru opname Gudang Woven PT Cipta Sandang batch 2 (berkas {TANDA}.xlsx), pemasok SAPUTEX. Didaftarkan skrip atas perintah pemilik "
           "22 Des 2026. Lebar 1.48 m & gramasi 160 g/m² PERKIRAAN (belum diukur; wajib untuk kain jadi woven) — lengkapi di Master Produk. Harga jual "
           "& HPP belum diisi. [BARANG-BARU-CST-2026-12-22-B2]")
CAP = {"status": "active", "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"}
ISI = {"product_id": LAMA_ID, "variant_id": LAMA_ID, "template_id": TPL, "sku": "SAPUKAIN1-43-A", "roll_id": "roll_sapu", "order_id": "so_sapu", "customer_id": "cust_sapu",
       "epc": "SAPUEPC1", "warehouse_id": "wh_sapu", "entity_id": KSC}
#: Alamat yang sengaja tidak diketuk: aliran yang tidak pernah selesai, dan yang menulis berkas cadangan.
LEWATI = re.compile(r"/stream|/events|/sse|/backup|/live\b|/ws\b")


@pytest.fixture(scope="module")
async def barang(db):
    kain = {"category": "Woven", "fabric_type": "woven", "stage": "finished", "motif": "Polos", "base_unit": "yard", "gramasi": 160, "lebar": 1.48, "supplier": "SAPUTEX", **CAP}
    await db.product_templates.insert_one({"id": TPL, "name": "KAIN SAPU", "sku_prefix": "SAPUKAIN1", "base_price": 41000, "description": CATATAN, **kain,
                                           "axes": [{"key": "color", "label": "Warna", "options": [{"code": "43", "label": "43", "value": "", "hex": ""}]}]})
    induk = {"template_id": TPL, "template_name": "KAIN SAPU", "price": 41000, "grade": "A", "lifecycle": "produksi", "media": [], "featured": True, **kain}
    await db.products.insert_many([
        {"id": LAMA_ID, "sku": "SAPUKAIN1-43-A", "name": "KAIN SAPU 43", "color": "43", "variant_attrs": {"color": "43"}, "variant_options": {"color": "43"}, "description": CATATAN, **induk},
        {"id": BARU_ID, "sku": "SAPUKAIN1-44-A", "name": "KAIN SAPU 44", "color": "44", "variant_attrs": {"color": "44"}, "variant_options": {"color": "44"},
         "description": "Ringan dan jatuh.", "catatan_kerja": CATATAN, "perkiraan": {"lebar": 1.48, "gramasi": 160.0}, **induk}])
    w = await db.warehouses.find_one({"active": {"$ne": False}}, {"_id": 0}) or {}
    wid = w.get("id", "")
    ISI["warehouse_id"] = wid
    for pid in (LAMA_ID, BARU_ID):
        await db.inventory_balances.insert_one({"id": f"bal_{pid}", "product_id": pid, "warehouse_id": wid, "owner_entity_id": KSC, "available_qty": 50, "on_hand_qty": 50, "roll_count": 1, "on_hand_roll_count": 1, **CAP})
    await db.inventory_rolls.insert_one({"id": "roll_sapu", "roll_no": "R-SAPU", "epc": "SAPUEPC1", "product_id": LAMA_ID, "warehouse_id": wid, "owner_entity_id": KSC, "lot": "L1", "grade": "A",
                                         "length_initial": 50, "length_remaining": 50, "length_reserved": 0, "unit": "yard", **{**CAP, "status": "available"}})
    sales = await db.users.find_one({"email": "sales@kainnusantara.id"}, {"_id": 0})
    await db.customers.insert_one({"id": "cust_sapu", "name": "Toko Sapu", "city": "Bandung", "entity_id": KSC, "assigned_sales_id": sales["id"], **CAP})
    await db.sales_orders.insert_one({"id": "so_sapu", "number": "SO-SAPU", "entity_id": KSC, "customer_id": "cust_sapu", "customer_name": "Toko Sapu", "sales_id": sales["id"], "created_by_id": sales["id"],
                                      "items": [{"product_id": LAMA_ID, "sku": "SAPUKAIN1-43-A", "product_name": "KAIN SAPU 43", "quantity": 5, "unit": "yard", "price": 41000}], "allocations": [], "total": 205000,
                                      **{**CAP, "status": "confirmed"}})
    return True


def alamat(app):
    """→ (jalur berisi, jalur asli); yang masih punya kurung kurawal tidak dikenal barangnya dan dilewati."""
    for r in app.routes:
        p = getattr(r, "path", "")
        if "GET" not in (getattr(r, "methods", None) or ()) or not p.startswith("/api/") or LEWATI.search(p):
            continue
        isi = re.sub(r"\{(\w+)(?::\w+)?\}", lambda m: ISI.get(m.group(1), m.group(0)), p)
        if "{" not in isi:
            yield isi, p


BOCOR = (TANDA, "PERKIRAAN (belum diukur", "catatan_kerja", "BARANG-BARU-CST")


@pytest.fixture(scope="module")
async def pelihat_semua(peran_tanpa_acuan, akun):
    """Peran kustom yang boleh melihat segalanya kecuali mengubah produk: membuka alamat paling banyak."""
    from dependencies import permission_matrix
    izin = {k: list(v) for k, v in (await permission_matrix())["admin"].items()}
    izin["product"] = ["view", "export"]
    return await akun(await peran_tanpa_acuan(izin, label="Pelihat semua"))


@pytest.mark.parametrize("peran", ["sales", "pelihat_semua"])
async def test_tidak_ada_jawaban_yang_memuat_catatan_pendaftaran(klien, sesi, barang, aplikasi, monkeypatch, pelihat_semua, peran):
    monkeypatch.setattr(ca, "jaring", lambda data: data)
    siapa = await sesi("sales@kainnusantara.id" if peran == "sales" else pelihat_semua)
    tanya = {"search": "KAIN SAPU", "q": "KAIN SAPU", "ids": f"{LAMA_ID},{BARU_ID}", "product_ids": f"{LAMA_ID},{BARU_ID}", "product_id": LAMA_ID, "template_id": TPL, "limit": 50, "page_size": 50}
    bocor, terjawab = [], 0
    for jalur, asli in alamat(aplikasi):
        for q in (tanya, {k: v for k, v in tanya.items() if k in ("limit", "page_size")}):
            r = await klien.get(jalur, headers=siapa, params=q)
            terjawab += r.status_code == 200
            if r.status_code == 200 and any(t in r.text for t in BOCOR):
                bocor.append(asli)
                break
    print(f"{peran}: {terjawab} jawaban diperiksa")
    assert terjawab > (200 if peran == "sales" else 600), f"hanya {terjawab} alamat menjawab: sapuannya tidak menguji apa-apa"
    assert not bocor, "catatan pendaftaran terkirim oleh:\n" + "\n".join(sorted(set(bocor)))


async def test_jaring_menahan_pintu_yang_lupa(klien, sesi, akun, barang, aplikasi):
    """Alamat baru yang mengirim dokumen barang mentah: bagi yang tidak boleh mengubah produk tetap tertahan, isi lainnya utuh."""
    from db import db as basis

    @aplikasi.get("/api/uji-produk1-mentah")
    async def mentah():
        return {"barang": [p async for p in basis.products.find({"template_id": TPL}, {"_id": 0})], "teks": "Pesan biasa yang cukup panjang untuk diperiksa."}
    aplikasi.router.routes.insert(0, aplikasi.router.routes.pop())
    try:
        s = (await klien.get("/api/uji-produk1-mentah", headers=await sesi("sales@kainnusantara.id")))
        assert not [b for b in BOCOR if b in s.text]
        assert [p["description"] for p in s.json()["barang"]] == ["", "Ringan dan jatuh."] and s.json()["teks"].startswith("Pesan biasa")
        m = (await klien.get("/api/uji-produk1-mentah", headers=await sesi(await akun("md"))))
        assert TANDA in m.text, "yang boleh mengubah produk tidak disaring jaringnya"
    finally:
        aplikasi.router.routes.pop(0)


async def test_jaring_tidak_memotong_catatan_dokumen(klien, sesi, barang, aplikasi):
    """Skrip opname 22 Des menulis kalimat berpembuka sama di `notes` Barang Masuk Manual, dan orang gudang bisa mengetiknya: tetap utuh."""
    dokumen = "Barang baru opname Gudang Woven 22 Des 2026, 29 warna, 213 roll, 11.840 yard, lot 1 sampai 4. [OPNAME-GST-2026-12-22]"
    orang = "Pindah: Barang baru opname Gudang Woven belum ditata, tolong dirapikan besok pagi."

    @aplikasi.get("/api/uji-produk1-dokumen")
    async def isi():
        return {"notes": dokumen, "riwayat": [{"note": orang}, orang], "before": {"description": dokumen, "notes": dokumen}, "catatan_kerja": dokumen}
    aplikasi.router.routes.insert(0, aplikasi.router.routes.pop())
    try:
        j = (await klien.get("/api/uji-produk1-dokumen", headers=await sesi("sales@kainnusantara.id"))).json()
    finally:
        aplikasi.router.routes.pop(0)
    assert j == {"notes": dokumen, "riwayat": [{"note": orang}, orang], "before": {"description": "", "notes": dokumen}}
