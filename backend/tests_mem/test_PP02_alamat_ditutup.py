"""PP-02 — jalan lama yang tidak dipakai siapa pun sudah ditutup, dan aturan yang dulu hanya dijaga jalan itu pindah ke pintunya.

* tiap alamat yang ditutup menjawab 410 beserta penggantinya, tanpa membaca atau menulis apa pun, siapa pun yang memanggil;
* alamat yang masih hidup tidak pernah tertutup oleh daftar itu, termasuk saat dokumennya memang tidak ada (404 tetap 404);
* akun kategori beban, batas syarat bayar, satuan yang masih dipakai, pasangan toleransi, status desain, dan versi hak akses kini
  dijaga di pintu yang dipakai layarnya.
"""
import asyncio
import re

import pytest

import alamat_ditutup as tutup

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _isi(alamat: str) -> str:
    return re.sub(r"\{[^}]+\}", "tidak_ada_pp02", alamat)


def _rute(server):
    for r in server.app.routes:
        for m in getattr(r, "methods", None) or ():
            yield m, r.path, r


async def _hitung(db):
    lewati = {"idempotency_keys", "request_logs"}
    return {n: await db[n].count_documents({}) for n in await db.list_collection_names() if n not in lewati}


# ── Daftarnya ────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_tidak_ada_rute_hidup_yang_tertutup_daftar():
    """Bagian contoh tiap rute hidup dicocokkan ke daftar: yang kena akan menjawab 410 saat dokumennya tidak ada."""
    import server
    kena = [(m, p) for m, p, _ in _rute(server) if m not in ("HEAD", "OPTIONS") and tutup.cari(m, _isi(p).replace("tidak_ada_pp02", "x"))]
    assert not kena, kena


def test_tiap_kalimat_menyebut_pengganti_dan_bisa_dibaca():
    for kunci in tutup.DITUTUP:
        kalimat = tutup.pesan(kunci)
        assert kalimat.startswith(tutup.PEMBUKA) and kalimat.endswith(tutup.PENUTUP)
        assert "/api" not in kalimat and "_" not in kalimat and len(kalimat) < 260, kalimat


async def test_semua_alamat_tertutup_410_tanpa_menulis(klien, db, kepala_admin):
    sebelum = await _hitung(db)
    for kunci in tutup.DITUTUP:
        metode, alamat = kunci.split(" ", 1)
        for kepala in ({**kepala_admin, "X-Entity-Id": KSC}, {**kepala_admin, "X-Entity-Id": "all"}, {}):
            r = await klien.request(metode, _isi(alamat), headers=kepala, json={} if metode not in ("GET", "DELETE") else None)
            assert r.status_code == 410 and r.json() == {"detail": tutup.pesan(kunci)}, (kunci, r.status_code, r.text[:200])
    assert await _hitung(db) == sebelum


async def test_alamat_lain_tetap_404_405(klien, kepala_admin):
    h = {**kepala_admin, "X-Entity-Id": KSC}
    assert (await klien.get("/api/tidak-pernah-ada", headers=h)).status_code == 404
    assert (await klien.get("/api/sales-orders/tidak_ada", headers=h)).status_code == 404
    assert (await klien.delete("/api/sales-orders", headers=h)).status_code == 405
    # metode yang masih hidup pada alamat yang sama tidak ikut tertutup
    assert (await klien.get("/api/approval-rules", headers=h)).status_code == 200
    assert (await klien.get("/api/permissions", headers=h)).status_code == 200


async def test_PG271_barang_tidak_lahir_dari_tugas_gudang(klien, db, kepala_admin):
    """Dulu sales pun bisa membuat roll siap jual dengan modal katalog lewat alamat ini."""
    roll, saldo = await db.inventory_rolls.count_documents({}), await db.inventory_balances.count_documents({})
    produk = (await db.products.find_one({}, {"_id": 0, "id": 1}))["id"]
    r = await klien.post("/api/wms/tasks", headers={**kepala_admin, "X-Entity-Id": KSC}, json={
        "flow_type": "inbound", "source_type": "supplier", "product_id": produk, "warehouse_id": "wh_jakarta", "quantity": 25, "unit": "meter"})
    assert r.status_code == 410 and "Barang Masuk Manual" in r.json()["detail"]
    assert (await db.inventory_rolls.count_documents({}), await db.inventory_balances.count_documents({})) == (roll, saldo)


# ── Aturan yang pindah ke pintunya ───────────────────────────────────────────────────────────────────────────────────
async def test_PG572_akun_kategori_beban(klien, db, kepala_admin):
    h = {**kepala_admin, "X-Entity-Id": "all"}
    jalan = "/api/entity-masters/expense-categories"
    r = await klien.post(jalan, headers=h, json={"code": "uji_pp02", "label": "Uji PP-02", "account_code": "1-1300"})
    assert r.status_code == 400 and "bukan akun beban" in r.text, r.text
    r = await klien.post(jalan, headers=h, json={"code": "uji_pp02", "label": "Uji PP-02", "account_code": "6-4100"})
    assert r.status_code == 200, r.text
    baris = r.json()["id"]
    r = await klien.patch(f"{jalan}/{baris}", headers=h, json={"data": {"account_code": "1-1300"}, "dilihat": {"account_code": "6-4100"}})
    assert r.status_code == 400 and "bukan akun beban" in r.text, r.text
    # data lama yang akunnya sudah salah tetap bisa disimpan selama akunnya tidak diganti
    from services.entity_master_service import spec
    await db[spec("expense-categories").collection].update_one({"id": baris}, {"$set": {"account_code": "1-1300"}})
    r = await klien.patch(f"{jalan}/{baris}", headers=h, json={"data": {"label": "Uji PP-02 baru", "account_code": "1-1300"}})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("isian", [{"net_days": -1}, {"dp_percent": 101}, {"dp_percent": -5}, {"installment_count": -2}, {"net_days": "abc"}])
async def test_syarat_bayar_angka_mustahil_ditolak(klien, kepala_admin, isian):
    r = await klien.post("/api/entity-masters/payment-terms", headers={**kepala_admin, "X-Entity-Id": "all"},
                         json={"code": "UJIPP02", "name": "Uji PP-02", "type": "net", **isian})
    assert r.status_code == 422 and "harus angka" in r.text, r.text


async def test_satuan_yang_masih_dipakai_tidak_bisa_dinonaktifkan(klien, db, kepala_admin):
    h = {**kepala_admin, "X-Entity-Id": KSC}
    await db.uoms.insert_one({"id": "uom_pp02", "code": "gulungpp", "name": "Gulung PP", "aliases": [], "status": "active", "base_type": "count"})
    await db.sales_orders.insert_one({"id": "so_uom_pp02", "entity_id": KSC, "status": "draft", "items": [{"product_id": "x", "unit": "gulungpp"}]})
    r = await klien.patch("/api/uoms/uom_pp02", headers=h, json={"data": {"status": "inactive"}})
    assert r.status_code == 409 and "masih dipakai" in r.text, r.text
    assert (await db.uoms.find_one({"id": "uom_pp02"}))["status"] == "active"
    await db.sales_orders.delete_one({"id": "so_uom_pp02"})            # sudah tidak dipakai: boleh
    r = await klien.patch("/api/uoms/uom_pp02", headers=h, json={"data": {"status": "inactive"}})
    assert r.status_code == 200 and (await db.uoms.find_one({"id": "uom_pp02"}))["status"] == "inactive", r.text


async def test_toleransi_satuan_tidak_boleh_terbalik(klien, kepala_admin):
    h = {**kepala_admin, "X-Entity-Id": "all"}

    async def simpan(**nilai):
        return await klien.put("/api/config/values", headers=h, json={"items": [
            {"key": f"uom.{k}", "value": v, "scope_type": "global", "scope_id": "", "reason": "uji PP-02"} for k, v in nilai.items()]})
    r = await simpan(warn_pct=9, block_pct=3)
    assert r.status_code == 400 and "tidak boleh lebih besar" in r.text, r.text
    r = await simpan(warn_pct=9)                      # satu saja: dinilai bersama pasangannya yang berlaku (5%)
    assert r.status_code == 400 and "tidak boleh lebih besar" in r.text, r.text
    r = await simpan(warn_pct=3, block_pct=6)
    assert r.status_code == 200, r.text
    r = await simpan(warn_pct=6)                      # sama dengan batas blokir: boleh
    assert r.status_code == 200, r.text

    # "Pakai nilai bawaan sistem" menulis angka juga: bawaan batas tolak (5%) lebih kecil dari batas peringatan yang berlaku (6%).
    async def bawaan(k):
        return await klien.post("/api/config/values/reset", headers=h, json={"key": f"uom.{k}", "scope_type": "global", "scope_id": "", "reason": "uji PP-02"})
    r = await bawaan("block_pct")
    assert r.status_code == 400 and "tidak boleh lebih besar" in r.text, r.text
    from services import config_resolver
    assert float(await config_resolver.value_of("uom.block_pct")) == 6
    assert [(await bawaan(k)).status_code for k in ("warn_pct", "block_pct")] == [200, 200]


async def test_PG025_batas_pemeriksa_berlaku_di_tombolnya(klien, db, kepala_admin, akun, sesi):
    """Dulu Aturan Persetujuan "Verifikasi administratif pesanan" hanya dijaga jalan yang tidak punya tombol."""
    h = {**kepala_admin, "X-Entity-Id": KSC}
    await db.sales_orders.insert_one({"id": "so_pp02", "number": "KSC/SO-PP02", "entity_id": KSC, "status": "reserved", "items": [],
                                      "customer_name": "Uji", "shipping_address": {}, "pending_approvals": []})
    adm_sales = await sesi(await akun("sales_admin"))
    lepas = "/api/sales-orders/so_pp02/review-release"
    r = await klien.put("/api/approval-policies/so_verify", headers=h, json={
        "entity_id": KSC, "expected_version": 0, "reason": "uji PP-02",
        "levels": [{"level": 1, "tiers": [{"min_amount": 0, "roles": ["finance"]}]}]})
    assert r.status_code == 200, r.text
    r = await klien.post(lepas, headers=adm_sales, json={"hold": True})
    assert r.status_code == 403 and "Finance" in r.text, r.text
    assert not (await db.sales_orders.find_one({"id": "so_pp02"})).get("verification")
    r = await klien.post(lepas, headers=await sesi(await akun("finance")), json={"hold": True})
    assert r.status_code == 409 and r.json()["detail"]["checks"], r.text          # lolos batasnya; yang menahan tinggal isian pesanannya
    r = await klien.delete("/api/approval-policies/so_verify", headers=h, params={"entity_id": KSC, "reason": "uji PP-02 selesai"})
    assert r.status_code == 200, r.text
    r = await klien.post(lepas, headers=adm_sales, json={"hold": True})
    assert r.status_code == 409 and r.json()["detail"]["checks"], r.text


async def test_periksa_lepas_menyebut_izin_yang_kurang_dan_siapa_yang_berhak(klien, db, kepala_admin, akun, sesi):
    """Tombol "Periksa & lepas" menuntut dua izin; layar dan penolakannya membaca syarat yang sama."""
    h = {**kepala_admin, "X-Entity-Id": KSC}
    await db.sales_orders.insert_one({"id": "so_pp02w", "number": "KSC/SO-PP02W", "entity_id": KSC, "status": "reserved", "items": [],
                                      "customer_name": "Uji", "shipping_address": {}, "pending_approvals": []})
    lepas, periksa = "/api/sales-orders/so_pp02w/review-release", "/api/sales-orders/so_pp02w/verification"

    async def wewenang(k):
        r = await klien.get(periksa, headers=k)
        assert r.status_code == 200, r.text
        return r.json()["wewenang"]
    adm_sales, adm_sample, gudang = [await sesi(await akun(p)) for p in ("sales_admin", "sample_admin", "warehouse")]
    w = await wewenang(adm_sales)
    assert w["boleh"] and not w["pesan"] and "Admin Sales" in w["siapa"], w
    for siapa, kurang in ((adm_sample, "Verifikasi"), (gudang, "Konfirmasi")):   # Admin Sample: boleh melepas, tidak boleh memeriksa
        r = await klien.post(lepas, headers=siapa, json={"hold": True})
        assert r.status_code == 403 and f"“{kurang}”" in r.json()["detail"], r.text
        w = await wewenang(siapa)
        assert (w["boleh"], w["pesan"]) == (False, r.json()["detail"]) and "Admin Sales" in w["siapa"], w
    r = await klien.put("/api/approval-policies/so_verify", headers=h, json={
        "entity_id": KSC, "expected_version": 0, "reason": "uji PP-02", "levels": [{"level": 1, "tiers": [{"min_amount": 0, "roles": ["manager"]}]}]})
    assert r.status_code == 200, r.text
    w = await wewenang(adm_sales)
    r = await klien.post(lepas, headers=adm_sales, json={"hold": True})
    assert r.status_code == 403 and (w["boleh"], w["pesan"]) == (False, r.json()["detail"]) and len(w["siapa"]) == 1, (w, r.text)
    kp = (await klien.get("/api/sales/keep-pending", headers={**adm_sales, "X-Entity-Id": KSC}, params={"entity_id": KSC})).json()
    assert kp["wewenang"] == w, "layar Keep & Pending membaca jawaban yang sama"
    assert (await klien.delete("/api/approval-policies/so_verify", headers=h, params={"entity_id": KSC, "reason": "uji PP-02 selesai"})).status_code == 200
    # Sudah diperiksa: tinggal melepas, jadi izin memeriksa tidak ditanya lagi.
    await db.sales_orders.update_one({"id": "so_pp02w"}, {"$set": {"verification": {"status": "verified", "by": "Uji"}}})
    assert (await wewenang(adm_sample))["boleh"] is True


async def test_PG165_status_desain_tidak_lewat_isian_biasa(klien, db, kepala_admin):
    h = {**kepala_admin, "X-Entity-Id": KSC}
    await db.design_gallery.insert_one({"id": "dsgn_pp02", "title": "Uji PP-02", "code": "UJI-PP02", "entity_id": KSC, "status": "draft",
                                        "version": 1, "files": [], "tags": []})
    r = await klien.put("/api/design-gallery/dsgn_pp02", headers=h, json={"status": "approved"})
    assert r.status_code in (400, 422), r.text
    assert (await db.design_gallery.find_one({"id": "dsgn_pp02"}))["status"] == "draft"


async def test_hak_akses_dua_penyimpan_bersamaan(klien, db, kepala_admin):
    """Dulu versi matriks hanya dijaga cara lama. Dua admin menyimpan peran yang sama: satu berlaku, satu diminta memuat ulang;
    dua admin menyimpan peran berbeda: keduanya berlaku, tidak saling menimpa."""
    h = {**kepala_admin, "X-Entity-Id": KSC}

    async def baca(peran):
        return (await klien.get(f"/api/access/roles/{peran}", headers=h)).json()

    async def simpan(peran, awal, izin):
        isi = {**awal["permissions"], "uom": izin}
        return (await klien.patch(f"/api/access/roles/{peran}", headers=h, json={"permissions": isi, "expected_version": awal["version"]})).status_code
    awal = await baca("warehouse")
    hasil = await asyncio.gather(simpan("warehouse", awal, ["view", "create"]), simpan("warehouse", awal, ["view", "update"]))
    assert sorted(hasil) == [200, 409], hasil
    g, d = await baca("warehouse"), await baca("designer")
    hasil = await asyncio.gather(simpan("warehouse", g, []), simpan("designer", d, ["view", "create"]))
    assert hasil == [200, 200]
    assert not (await baca("warehouse"))["permissions"].get("uom") and "create" in (await baca("designer"))["permissions"]["uom"]
