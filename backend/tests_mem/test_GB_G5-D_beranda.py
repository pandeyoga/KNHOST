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


async def test_capaian_saya_tidak_menghitung_sisa_piutang(aplikasi, klien, db, monkeypatch):
    """Beranda Sales, kartu capaian, dan aturan bonus hanya membaca omzet, uang masuk, dan target. Sisa piutang per tanggal (yang
    dulu dihitung lalu dibuang) dilewati; barisnya sama dengan tabel Capaian."""
    from services import incentive_achievement as iach, incentive_definitions as idef
    from services.incentive_me import ACH_PERSEN, ACH_UANG, capaian_saya
    sid = (await db.users.find_one({"email": "sales@kainnusantara.id"}, {"_id": 0, "id": 1}))["id"]
    await db.sales_targets.insert_one({"id": "tgt_g5d", "entity_id": "ent_ksc", "sales_id": sid, "period_type": "month",
                                       "period": "2026-11", "status": "active", "target_sales": 5_000_000, "target_collection": 4_000_000})
    per = await iach.resolve_period("ent_ksc", "month", "2026-11")
    tabel = await iach.achievement("ent_ksc", per, await idef.current_definition("ent_ksc"), iach.saringan([sid]), "sales", False)
    baris = next(r for r in tabel["rows"] if r["sales_id"] == sid)
    assert "sisa_piutang" in baris

    async def dilarang(*a, **k):
        raise AssertionError("sisa piutang tidak perlu dihitung di sini")
    monkeypatch.setattr(iach, "_piutang", dilarang)
    kartu = await capaian_saya("ent_ksc", sid, "2026-11")
    assert {k: kartu[k] for k in ACH_UANG} == {k: int(baris[k] or 0) for k in ACH_UANG}
    assert {k: kartu[k] for k in ACH_PERSEN} == {k: baris[k] for k in ACH_PERSEN}
