"""G5-D — beranda diminta per bagian: gabungan bagiannya sama persis dengan beranda utuh, dan bagian utama tidak menghitung stok
semua barang atau grafik 6 bulan."""


async def _ambil(klien, h, url, **p):
    r = await klien.get(url, headers=h, params=p)
    assert r.status_code == 200, r.text
    return r.json()


async def test_beranda_admin_per_bagian_sama_dengan_utuh(aplikasi, klien, kepala_admin, monkeypatch):
    from services import home_service as hs
    utuh = await _ambil(klien, kepala_admin, "/api/home/admin")
    stok = await _ambil(klien, kepala_admin, "/api/home/admin", bagian="stok")
    assert set(stok) == {"low_stock", "reorder"} and {k: utuh[k] for k in stok} == stok

    async def dilarang(*a, **k):
        raise AssertionError("bagian utama tidak boleh menghitung stok semua barang")
    monkeypatch.setattr(hs, "reorder_suggestions", dilarang)
    utama = await _ambil(klien, kepala_admin, "/api/home/admin", bagian="utama")
    assert set(utama) | set(stok) == set(utuh) and not set(utama) & set(stok)
    assert {k: utama[k] for k in ("sales", "ar", "approvals_pending", "incentive_payout")} == {
        k: utuh[k] for k in ("sales", "ar", "approvals_pending", "incentive_payout")}


async def test_beranda_sales_grafik_diminta_terpisah(aplikasi, klien, kepala_admin, monkeypatch):
    from services import home_service as hs
    url = "/api/home/sales"
    utuh = await _ambil(klien, kepala_admin, url)
    riwayat = await _ambil(klien, kepala_admin, url, bagian="riwayat")
    assert riwayat == {"history": utuh["history"]}

    async def dilarang(*a, **k):
        raise AssertionError("bagian utama tidak boleh menghitung grafik 6 bulan")
    monkeypatch.setattr(hs.sf, "commission_history", dilarang)
    utama = await _ambil(klien, kepala_admin, url, bagian="utama")
    assert utama["history"] == [] and {k: v for k, v in utama.items() if k != "history"} == {
        k: v for k, v in utuh.items() if k != "history"}
