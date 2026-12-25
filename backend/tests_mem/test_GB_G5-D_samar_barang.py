"""G5-D — penyamaran grade/LOT/asal hanya membaca barang yang disebut jawabannya, bukan seluruh master barang tiap menit."""
from tests_mem.g5d_catat import catat


async def test_hanya_barang_yang_disebut_yang_dibaca(aplikasi, db, monkeypatch):
    from services import field_visibility as fv
    await db.products.insert_many([{"id": f"prd_g5ds_{i}", "sku": f"S-{i}", "name": f"Katun Merah G{i % 3}", "grade": f"G{i % 3}",
                                    "variant_attrs": {"grade": f"G{i % 3}", "origin": "IMPOR", "color": "Merah"}} for i in range(200)])
    try:
        data = {"rows": [{"product_id": f"prd_g5ds_{i}", "product_name": f"Katun Merah G{i % 3}", "variant_label": f"IMPOR · Merah · G{i % 3}", "roll": {"id": "r1"}} for i in range(6)],
                "pesanan": {"id": "so_g5ds", "number": "SO-1", "items": [{"product_id": "prd_g5ds_7", "product_name": "Katun Merah G1"}]}}
        sembunyi = {"grade", "origin", "lot"}
        with catat(monkeypatch, db) as c:
            await fv.ensure_product_grades(data, sembunyi)
        assert sum(b.dokumen for b in c.baca("products")) == 7
        hasil = fv.redact(data, sembunyi)
        assert {(r["product_name"], r["variant_label"]) for r in hasil["rows"]} == {("Katun Merah", "Merah")}
        assert hasil["pesanan"]["items"][0]["product_name"] == "Katun Merah"
        # jawaban berikutnya: hanya barang yang belum dikenal yang dibaca; barang baru langsung disamarkan
        await db.products.insert_one({"id": "prd_g5ds_baru", "sku": "S-B", "name": "Katun Biru G9", "grade": "G9"})
        lagi = {"rows": [*data["rows"], {"product_id": "prd_g5ds_baru", "product_name": "Katun Biru G9"}]}
        with catat(monkeypatch, db) as c:
            await fv.ensure_product_grades(lagi, sembunyi)
            await fv.ensure_product_grades(lagi, sembunyi)
            await fv.ensure_product_grades(lagi, {"supplier"})
        assert [b.dokumen for b in c.baca("products")] == [1]
        assert fv.redact(lagi, sembunyi)["rows"][-1]["product_name"] == "Katun Biru"
    finally:
        await db.products.delete_many({"id": {"$regex": "^prd_g5ds_"}})
