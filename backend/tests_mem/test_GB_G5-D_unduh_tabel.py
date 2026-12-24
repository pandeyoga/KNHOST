"""G5-D — daftar yang barisnya dihitung server (margin, papan stok, daftar harga) tidak punya dataset di Pusat Export. Tombol
Unduh-nya tetap harus menawarkan Excel: baris yang sudah tampil bagi pengguna dikirim balik dan dijadikan berkas .xlsx."""
import io

from openpyxl import load_workbook

TABEL = {"label": "Papan stok", "columns": ["Produk", "Tersedia"], "rows": [["Kain A", 12.5], ["=1+1", None], ["Kain C", -3]]}


async def test_tabel_layar_menjadi_excel(aplikasi, klien, db, kepala_admin):
    r = await klien.post("/api/export-center/tabel", headers=kepala_admin, json=TABEL)
    assert r.status_code == 200, r.text
    assert "papan-stok_" in r.headers["content-disposition"] and r.headers["x-export-rows"] == "3"
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Ringkasan", "Data"]
    data = [[c.value for c in b] for b in wb["Data"].iter_rows()]
    assert data == [["Produk", "Tersedia"], ["Kain A", 12.5], ["=1+1", None], ["Kain C", -3]]
    assert wb["Data"]["A3"].data_type == "s"   # tulisan berawalan "=" tetap tulisan, bukan rumus
    assert ["Total baris", 3] in [[c.value for c in b][:2] for b in wb["Ringkasan"].iter_rows()]
    assert await db.audit_logs.count_documents({"action": "export.tabel"}) == 1


async def test_tabel_kosong_atau_berbeda_lebar_ditolak(aplikasi, klien, kepala_admin):
    for salah in ({**TABEL, "columns": []}, {**TABEL, "rows": [["satu"]]}):
        r = await klien.post("/api/export-center/tabel", headers=kepala_admin, json=salah)
        assert r.status_code == 422, r.text


async def test_tabel_butuh_izin_unduh(aplikasi, klien, db, kepala_admin, monkeypatch):
    import dependencies
    asli = dependencies.require_permission
    dicek = []

    async def catat(request, modul, aksi, *a, **k):
        dicek.append((modul, aksi))
        return await asli(request, modul, aksi, *a, **k)
    from routers import export_center
    monkeypatch.setattr(export_center, "require_permission", catat)
    await klien.post("/api/export-center/tabel", headers=kepala_admin, json=TABEL)
    assert dicek == [("data_export", "export")]
