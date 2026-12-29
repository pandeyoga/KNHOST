"""G2-D putaran 2 — isian yang disembunyikan dari pembacanya tidak tertimpa saat ia menyimpan (`services/isian_tersembunyi.py`).

Sapuan: tiap rute di `DAFTAR` dibuka sebagai akun yang harganya tertutup tetapi izinnya penuh, disimpan tanpa mengubah
apa pun (isian tersamar terkirim 0, kosong, atau tidak terkirim), lalu dokumennya harus sama persis."""
from __future__ import annotations

import copy
import typing

import pytest
from pydantic import BaseModel

import dependencies
import nominal_registry as reg
from core_utils import now_iso
from services import isian_tersembunyi as it, rnd_spec_service

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
MASK = reg.MASK


@pytest.fixture(scope="module")
async def u(db, akun, sesi):
    orang = {r: await akun(r) for r in ("warehouse", "manager", "md")}
    out = {r: await sesi(o) for r, o in orang.items()}
    out["admin"], out["id_gudang"] = await sesi("admin@kainnusantara.id"), orang["warehouse"]["id"]
    t = {"created_at": now_iso(), "updated_at": now_iso()}
    satu = {"entity_id": KSC, "status": "active", **t}
    kain = {"stage": "finished", "fabric_type": "woven", "gramasi": 120.0, "lebar": 1.5, "base_unit": "meter"}   # lengkap menurut aturan induk
    await db.suppliers.insert_one({"id": "sup_s", "code": "SUP-90011", "name": "PT Tenun Simpan", "payment_term_code": "NET30", "lead_time_days": 7,
                                   "phone": "62811111111", **satu})
    await db.products.insert_one({"id": "prod_s", "sku": "SMP-1", "name": "Kain Simpan", **kain, "lifecycle": "produksi",
                                  "harga_pokok": 13_680.0, "price": 60_000.0, "supplier": "PT Tenun Simpan", "reorder_point": 100, "reorder_qty": 2_000,
                                  "description": "lama", "template_id": "ptpl_s", "color": "Biru", "variant_attrs": {"color": "Biru"}, **satu})
    await db.products.insert_one({"id": "prod_b", "sku": "SMP-B", "name": "Bahan Simpan", "base_unit": "meter", "lifecycle": "produksi", **satu})
    await db.supplier_price_lists.insert_one({"id": "spl_s", "supplier_id": "sup_s", "product_id": "prod_s", "price": 33_333.0, "unit": "meter",
                                              "min_qty": 0, "lead_time_days": 5, "currency": "IDR", "notes": "daftar", **satu})
    await db.product_templates.insert_one({"id": "ptpl_s", "name": "Artikel Simpan", "sku_prefix": "SMP", "axes": [], **kain, "base_price": 60_000.0, "harga_pokok": 13_680.0,
                                           "description": "lama", **satu})
    await db.sample_price_master.insert_one({"template_id": "ptpl_s", "price_per_unit": 75_000.0, **t})
    await db.supplier_contracts.insert_one({
        "id": "ctr_s", "contract_number": "KTR-S", "partner_kind": "makloon", "partner_id": "mk_s", "partner_name": "Celup Simpan", "contract_type": "makloon",
        "process_type": "celup", "tariff_basis": "meter", "tariff_rate": 2_750.0, "min_charge": 500_000.0, "tariff_qty_source": "output",
        "aux_fees": [{"line_id": "aux_s", "code": "obat", "label": "Obat", "basis": "lumpsum", "amount": 150_000.0}], "title": "Kontrak Simpan", "refs": [], **satu})
    await db.supplier_items.insert_one({"id": "si_s", "supplier_id": "sup_s", "supplier_name": "PT Tenun Simpan", "product_id": "prod_s",
                                        "supplier_sku": "TS-1", "supplier_item_name": "Kain TS", "last_price": 31_000.0, "notes": "lama", **satu})
    await db.makloons.insert_one({"id": "mk_s", "name": "Celup Simpan", "default_tariff": 2_500.0, "tariff_unit": "output", "lead_time_days": 4, "notes": "lama", **satu})
    await db.process_recipes.insert_one({"id": "rcp_s", "name": "Celup S", "process_type": "dyeing", "default_tariff": 2_600.0, "aux_cost_default": 90_000.0,
                                         "yield_factor": 0.95, "notes": "lama", **satu})
    await db.mfg_boms.insert_one({"id": "bom_s", "name": "BOM S", "output_product_id": "prod_s", "is_primary": True, "overhead_per_unit": 750.0, "notes": "lama",
                                  "components": [{"material_product_id": "prod_b", "sku": "SMP-B", "name": "Bahan Simpan", "unit": "meter", "qty_per_unit": 1.0}], **satu})
    await db.md_specs.insert_one({"id": "spec_s", "number": "SPC-S", "title": "Spesifikasi S", "target_price": 71_000.0, "target": rnd_spec_service._clean_target({"gramasi": 120.0}),
                                  "notes": "lama", **{**satu, "status": "draft"}})
    await db.supplier_prepayments.insert_one({"id": "ump_s", "number": "UMP-S", "pihak_jenis": "pemasok", "pihak_id": "sup_s", "pihak_nama": "PT Tenun Simpan",
                                              "vendor_kind": "produk", "ledger": "usaha", "jenis": "uang_muka", "amount": 5_000_000.0, "alasan": "uang muka benang",
                                              "rencana_tanggal": "", "rencana_rekening_id": "", "notes": "lama", "attachments": [], "editors": [], "version": 1, "timeline": [], **{**satu, "status": "draft"}})
    await db.rfqs.insert_one({
        "id": "rfq_s", "rfq_number": "RFQ-S", "timeline": [],
        "items": [{"line_id": x, "product_id": "prod_s", "product_name": "Kain Simpan", "quantity": 100, "unit": "meter"} for x in ("L1", "L2")],
        "suppliers": [{"supplier_id": f"sup_{x}", "supplier_name": f"Pemasok {x}", "quote_status": "quoted", "lead_time_days": 9, "valid_until": "2027-01-31",
                       "note": "franko gudang", "quoted_by": "Budi", "quoted_by_id": o, "total": 5_000_000.0,
                       "lines": [{"line_id": "L1", "price": 30_500.0, "available": True, "note": "motif A"},
                                 {"line_id": "L2", "price": 19_500.0, "available": True, "note": ""}]}
                      for x, o in (("lain", "usr_lain"), ("sendiri", orang["warehouse"]["id"]))], **{**satu, "status": "open"}})
    await db.purchase_orders.insert_one({
        "id": "po_s", "po_number": "KSC/PO-S", "supplier_id": "sup_s", "supplier_name": "PT Tenun Simpan", "total_amount": 3_100_000.0, "refs": [],
        "items": [{"product_id": "prod_s", "product_name": "Kain Simpan", "quantity": 100.0, "unit": "meter", "price": 31_000.0, "discount_percent": 0,
                   "received_qty": 0.0}], **{**satu, "status": "approved"}})
    return out


@pytest.fixture
def izin_penuh(monkeypatch):
    """Peran gudang memegang semua izin; harga tetap tertutup karena sifat perannya (`TERTUTUP_BAGI_GUDANG`)."""
    from services import field_visibility as fv
    asli = dependencies.permission_matrix

    async def matriks():
        m = dict(await asli())
        m["warehouse"] = _gabung_izin(m)
        return m
    monkeypatch.setattr(dependencies, "permission_matrix", matriks)
    fv.invalidate()
    yield
    fv.invalidate()


def _gabung_izin(m):
    semua: typing.Dict[str, typing.List[str]] = {}
    for izin in m.values():
        for sumber, aksi in izin.items():
            semua[sumber] = sorted({*semua.get(sumber, []), *aksi} - {"*"})
    return semua


@pytest.fixture
def izin_kerja_penuh(monkeypatch):
    """Tiap peran bawaan memegang semua izin kerja; izin MELIHAT nilainya tetap milik perannya sendiri."""
    from core_utils import COST_SAFE_ROLES
    from services import field_visibility as fv
    asli, lihat, hpp = dependencies.permission_matrix, ("nominal", "costing", "field_visibility"), set(COST_SAFE_ROLES)

    async def matriks():
        m = dict(await asli())
        semua = {k: v for k, v in _gabung_izin(m).items() if k not in lihat}
        return {p: izin if "*" in izin else {**semua, **{k: izin[k] for k in lihat if k in izin}} for p, izin in m.items()}
    monkeypatch.setattr(dependencies, "permission_matrix", matriks)
    fv.invalidate()
    yield
    fv.invalidate()
    COST_SAFE_ROLES.clear()
    COST_SAFE_ROLES.update(hpp)


# ─── Pintunya sendiri ────────────────────────────────────────────────────────────────────────────────────────────────
ASLI = {"harga": 500.0, "judul": "A", "nol": 0, "baris": [{"line_id": "x", "harga": 5.0, "n": 1}, {"line_id": "y", "harga": 7.0, "n": 2}], "catat": "Rp 5.000 per meter"}
TAMPAK = {"harga": MASK, "judul": "A", "nol": MASK, "baris": [{"line_id": "x", "harga": MASK, "n": 1}, {"line_id": "y", "harga": MASK, "n": 2}],
          "catat": "Rp •••• per meter"}


def test_isian_kosong_dikembalikan_dan_isian_tampak_ditulis():
    for kosong in (0, "", None, "0", 0.0):
        assert it.pulihkan({"harga": kosong, "judul": "B"}, ASLI, TAMPAK) == {"harga": 500.0, "judul": "B"}
    assert it.pulihkan({"judul": "B"}, ASLI, TAMPAK) == {"judul": "B"}, "ubahan sebagian: yang tidak dikirim tidak ditambahkan"
    assert it.pulihkan({"judul": "B"}, ASLI, TAMPAK, it.SEMUA)["harga"] == 500.0
    assert it.pulihkan({"nol": 9}, ASLI, TAMPAK) == {"nol": 9}, "isian yang masih kosong boleh diisi pertama kali"
    assert it.pulihkan({"catat": "Rp •••• per meter"}, ASLI, TAMPAK) == {"catat": "Rp 5.000 per meter"}
    assert it.pulihkan({"catat": "tulisan baru"}, ASLI, TAMPAK) == {"catat": "tulisan baru"}


def test_baris_dicocokkan_menurut_pengenalnya():
    baru = it.pulihkan({"baris": [{"line_id": "y", "harga": 0, "n": 9}, {"line_id": "x", "n": 1}, {"line_id": "z", "harga": 3}]}, ASLI, TAMPAK)
    assert baru == {"baris": [{"line_id": "y", "harga": 7.0, "n": 9}, {"line_id": "x", "n": 1, "harga": 5.0}, {"line_id": "z", "harga": 3}]}
    assert it.pulihkan({"baris": [{"line_id": "x", "n": 1}]}, ASLI, TAMPAK, it.TIDAK) == {"baris": [{"line_id": "x", "n": 1}]}


def test_yang_tidak_melihat_tidak_bisa_mengganti():
    for isi in ({"harga": 1}, {"harga": 500.0}, {"baris": [{"line_id": "x", "harga": 6}]}):
        with pytest.raises(it.IsianTertutup, match="tidak tampil untuk akun Anda"):
            it.pulihkan(isi, ASLI, TAMPAK)
    assert it.pulihkan({"harga": 1}, ASLI, TAMPAK, ketikan_lolos=True) == {"harga": 1}


# ─── Sapuan: buka → simpan tanpa mengubah → dokumen sama ─────────────────────────────────────────────────────────────
#: jalur tulis → (jalur baca, bentuk badan dari yang dibaca)
def _model(t):
    if isinstance(t, type) and issubclass(t, BaseModel):
        return t
    return next((m for a in typing.get_args(t) if (m := _model(a))), None)


def _isi(m, d):
    out = {}
    for k, f in m.model_fields.items():
        if k in d:
            s, v = _model(f.annotation), d[k]
            out[k] = [_isi(s, x) for x in v] if s and isinstance(v, list) else _isi(s, v) if s and isinstance(v, dict) else v
    return out


def _kirim(v, cara):
    """Isian bertanda menjadi yang dikirim layar: 0, kosong, atau tidak dikirim."""
    if isinstance(v, dict):
        return {k: _kirim(x, cara) for k, x in v.items() if not (cara == "hilang" and x in (MASK, reg.MASK_RP))}
    if isinstance(v, list):
        return [_kirim(x, cara) for x in v]
    return {"nol": 0, "kosong": None, "hilang": None}[cara] if v == MASK else v


STEMPEL = {"_id", "updated_at", "updated_by", "timeline", "version", "history", "last_edited_at", "last_edited_by", "editors"}
BUKA = [("PATCH", "/api/supplier-contracts/ctr_s", "supplier_contracts", "title"), ("PATCH", "/api/supplier-items/si_s", "supplier_items", "notes"),
        ("PATCH", "/api/supplier-price-list/spl_s", "supplier_price_lists", "notes"), ("PATCH", "/api/suppliers/sup_s", "suppliers", "phone"),
        ("PATCH", "/api/makloons/mk_s", "makloons", "notes"), ("PATCH", "/api/process-recipes/rcp_s", "process_recipes", "notes"),
        ("PATCH", "/api/production/boms/bom_s", "mfg_boms", "notes"), ("PATCH", "/api/products/prod_s", "products", "description"),
        ("PATCH", "/api/product-templates/ptpl_s", "product_templates", "description"), ("PUT", "/api/sample-prices/ptpl_s", "sample_price_master", ""),
        ("PATCH", "/api/rnd/specs/spec_s", "md_specs", "notes"), ("PATCH", "/api/supplier-prepayments/ump_s", "supplier_prepayments", "notes")]


def _rute_app():
    from server import app

    def jalan(rs):
        for r in rs:
            if hasattr(r, "routes") and not hasattr(r, "methods"):
                yield from jalan(r.routes)
            else:
                yield r
    for r in jalan(app.routes):
        for me in set(getattr(r, "methods", ()) or ()) & {"PUT", "PATCH", "POST"}:
            b = r.body_field
            if b is not None:
                yield me, r.path, _model(getattr(b, "type_", None) or b.field_info.annotation)


async def _tampak(db, path, koleksi, kepala):
    """Dokumen seperti yang dibaca akun itu (aturan respons yang sama)."""
    from services import redaksi_respons as rr
    id_ = path.rsplit("/", 1)[1]
    asli = await db[koleksi].find_one({"template_id" if koleksi == "sample_price_master" else "id": id_})
    asli.pop("_id")
    return asli, await rr.terapkan(copy.deepcopy(asli), await rr.samaran(path, kepala["Authorization"].split()[1]))


@pytest.mark.parametrize("cara", ["nol", "kosong", "hilang"])
@pytest.mark.parametrize("metode,path,koleksi,teks", BUKA, ids=[b[1].split("/")[2] + "/" + b[2] for b in BUKA])
async def test_simpan_tanpa_mengubah_dokumen_tetap_sama(klien, db, u, izin_penuh, metode, path, koleksi, teks, cara):
    model = next(m for me, p, m in _rute_app() if me == metode and p.count("{") == 1 and it._pola(p).match(path))
    asli, tampak = await _tampak(db, path, koleksi, u["warehouse"])
    data = {k: v for k, v in tampak.items() if k not in ("id", "code", "status", "sku", "name", "template_id", "variant_attrs")} \
        if model.__name__ == "GenericPatch" else _isi(model, tampak)
    assert MASK in str(data) or model.__name__ == "GenericPatch" and koleksi in ("suppliers",), "contoh ini memang memuat isian tersamar"
    data = _kirim(data, cara)
    r = await klien.request(metode, path, headers=u["warehouse"], json={"data": data} if model.__name__ == "GenericPatch" else data)
    kini = await db[koleksi].find_one({k: asli[k] for k in ("id", "template_id") if k in asli})
    assert {k: v for k, v in kini.items() if k not in STEMPEL and k in asli} == {k: v for k, v in asli.items() if k not in STEMPEL}, r.text[:300]
    if koleksi == "sample_price_master" and cara != "nol":
        return   # satu-satunya isiannya memang wajib
    assert r.status_code == 200, r.text[:300]


async def test_pintu_tidak_menggagalkan_simpanan_yang_tanpanya_diterima(klien, db, u, akun, sesi, izin_kerja_penuh, monkeypatch):
    """Tiap rute × tiap peran bawaan: bila rutenya menerima simpanan tanpa ubahan, pemeriksaan izin di dalam
    rute itu tidak boleh menganggap isian yang dikembalikan pintu sebagai ketikan orangnya."""
    import penjaga_isian
    from services import redaksi_respons as rr

    async def lewati(_metode, _path, mentah, _token):
        return mentah
    diterima, gagal = set(), []
    for peran in [p for p in await dependencies.permission_matrix() if p not in ("admin", "super_admin")]:
        kepala = await sesi(await akun(peran))
        for metode, path, koleksi, _teks in BUKA:
            asli, tampak = await _tampak(db, path, koleksi, kepala)
            if tampak == asli:
                continue
            model = next(m for me, p, m in _rute_app() if me == metode and p.count("{") == 1 and it._pola(p).match(path))
            data = {k: v for k, v in tampak.items() if k not in ("id", "code", "status", "sku", "name", "template_id", "variant_attrs", rr.nreg.FLAG)} \
                if model.__name__ == "GenericPatch" else _isi(model, tampak)
            for cara in ("nol", "hilang"):
                isi = _kirim(data, cara)
                kode = {}
                for pintu in ("tanpa", "dengan"):
                    with monkeypatch.context() as m:
                        if pintu == "tanpa":
                            m.setattr(it, "jaga", lewati)
                        r = await klien.request(metode, path, headers=kepala, json={"data": isi} if model.__name__ == "GenericPatch" else isi)
                    kode[pintu] = r.status_code
                    saring = {k: asli[k] for k in ("id", "template_id") if k in asli}
                    kini = await db[koleksi].find_one(saring)
                    await db[koleksi].replace_one({"_id": kini["_id"]}, {**asli, "_id": kini["_id"]})
                    if pintu == "dengan" and r.status_code == 200 and {k: kini.get(k) for k in asli if k not in STEMPEL} != {k: v for k, v in asli.items() if k not in STEMPEL}:
                        gagal.append(f"{peran} {metode} {path} ({cara}): isinya berubah")
                    if pintu == "tanpa":
                        penjaga_isian.CATATAN.clear()   # tanpa pintunya memang merusak; itu yang dilihat penjaganya
                if kode["tanpa"] == 200:
                    diterima.add((peran, path))
                    if kode["dengan"] != 200:
                        gagal.append(f"{peran} {metode} {path} ({cara}): {kode['dengan']} {r.text[:120]}")
    assert not gagal, "\n".join(gagal)
    assert len({x for x, _ in diterima}) >= 5 and len({x for _, x in diterima}) >= 8, sorted(diterima)


async def test_harga_yang_tertutup_tidak_bisa_diketik_ulang(klien, db, u, izin_penuh):
    r = await klien.patch("/api/supplier-contracts/ctr_s", headers=u["warehouse"], json={"tariff_rate": 1})
    assert r.status_code == 403 and "Tarif sudah terisi" in r.json()["detail"], r.text[:300]
    r = await klien.patch("/api/products/prod_s", headers=u["warehouse"], json={"data": {"price": 1}})
    assert r.status_code == 403 and "Harga sudah terisi" in r.json()["detail"], r.text[:300]
    assert (await db.products.find_one({"id": "prod_s"}))["price"] == 60_000.0
    r = await klien.patch("/api/supplier-contracts/ctr_s", headers=u["admin"], json={"tariff_rate": 2_800, "dilihat": {"tariff_rate": (await db.supplier_contracts.find_one({"id": "ctr_s"}))["tariff_rate"]}})
    assert r.status_code == 200, "yang melihat tarifnya tetap bisa menyimpannya"


async def test_revisi_po_tanpa_melihat_harga(klien, db, u, izin_penuh):
    isi = {"items": [{"product_id": "prod_s", "quantity": 100, "unit": "meter", "price": 0}], "reason": "simpan tanpa ubahan"}
    r = await klien.post("/api/purchase-orders/po_s/amend", headers=u["warehouse"], json=isi)
    assert r.status_code < 500, r.text[:300]
    assert (await db.purchase_orders.find_one({"id": "po_s"}))["items"][0]["price"] == 31_000.0


async def test_baris_penerimaan_dan_pendaftaran_dijaga_di_pintunya(db, u, monkeypatch):
    """Rute yang menimpa satu baris atau seluruh isi: yang diteruskan ke rutenya memuat nilai tersimpan."""
    import json
    from services import field_visibility as fv
    sandi = u["warehouse"]["Authorization"].split()[1]
    baris = {"product_id": "prod_s", "qty": 5.0, "price": 31_000.0}
    await db.goods_receipts.insert_one({"id": "grn_s", "entity_id": KSC, "lines": [{"line_no": 1, **baris}, {"line_no": 2, **baris, "price": 7_000.0}]})
    await db.manual_receipts.insert_one({"id": "mr_s", "entity_id": KSC, "lines": [{"line_id": "a", **baris}]})
    await db.initial_registration_lines.insert_one({"id": "irl_s", "session_id": "ses_s", "entity_id": KSC, "lot": "L-9", "grade": "B", "qty": 5.0})

    async def lewat(metode, jalur, isi):
        return json.loads(await it.jaga(metode, jalur, json.dumps(isi).encode(), sandi))
    assert (await lewat("PATCH", "/api/goods-receipts/grn_s/lines/2", {"qty": 6, "price": 0}))["price"] == 7_000.0
    assert (await lewat("PUT", "/api/inventory/manual-receipts/mr_s", {"lines": [{"line_id": "a", "qty": 6, "price": 0}]}))["lines"][0]["price"] == 31_000.0

    async def tutup(_token):
        return {"lot", "grade"}
    monkeypatch.setattr(fv, "hidden_for_token", tutup)
    alamat = "/api/registration/sessions/ses_s/lines/irl_s"
    assert await lewat("PATCH", alamat, {"qty": 6, "lot": "", "grade": None}) == {"qty": 6, "lot": "L-9", "grade": "B"}
    assert await lewat("PATCH", alamat, {"lot": "L-10"}) == {"lot": "L-10"}, "yang dibaca petugas dari labelnya tetap bisa ditulis"
    assert await lewat("PATCH", alamat, {"qty": 6}) == {"qty": 6}


async def test_klaim_pengajuan_harga_dan_harga_pic_dijaga_di_pintunya(db, u):
    import json
    sandi = u["warehouse"]["Authorization"].split()[1]
    await db.return_supplier_claims.insert_one({"id": "krp_s", "entity_id": KSC, "ongkir_amount": 90_000.0, "lines": [
        {"roll_id": "r1", "qty": 5.0, "unit_price": 31_000.0}, {"roll_id": "r2", "qty": 5.0, "unit_price": 7_000.0}]})
    await db.price_approvals.insert_one({"id": "pa_s", "entity_id": KSC, "requested_price": 58_000.0, "reason": "langganan"})
    await db.special_orders.insert_one({"id": "od_s", "entity_id": KSC, "pricing_input": {"item_prices": {"i1": 5_000.0}, "unit_price": 71_000.0, "note": ""}})

    async def lewat(metode, jalur, isi):
        return json.loads(await it.jaga(metode, jalur, json.dumps(isi).encode(), sandi))
    alamat = "/api/sales-returns-claims/krp_s/check"
    assert [b["unit_price"] for b in (await lewat("POST", alamat, {"lines": [{"roll_id": "r2", "unit_price": 0}, {"roll_id": "r1"}]}))["lines"]] == [7_000.0, 31_000.0]
    assert await lewat("PATCH", "/api/price-approvals/pa_s", {"data": {"requested_price": 0, "reason": "baru"}}) == {"data": {"requested_price": 58_000.0, "reason": "baru"}}
    assert (await lewat("POST", "/api/special-orders/od_s/pic-prices", {"unit_price": None, "note": "x"}))["unit_price"] == 71_000.0
    for jalur, isi in ((alamat, {"lines": [{"roll_id": "r1", "unit_price": 1}]}), ("/api/special-orders/od_s/pic-prices", {"unit_price": 5})):
        with pytest.raises(it.IsianTertutup):
            await lewat("POST", jalur, isi)


# ─── Penawaran RFQ ───────────────────────────────────────────────────────────────────────────────────────────────────
async def test_penawaran_orang_lain_tidak_diubah_yang_tidak_melihat_harganya(klien, db, u):
    asli = await db.rfqs.find_one({"id": "rfq_s"}, {"_id": 0})
    # harga yang diketik ditolak pintu tulis-balik; simpan tanpa mengetik apa pun ditolak rutenya (menyebut pencatatnya)
    for baris, sebab in (([{"line_id": "L1", "price": 30_500}, {"line_id": "L2", "price": 0, "available": False}], "tidak tampil untuk akun Anda"),
                         ([{"line_id": "L1", "price": 0}], "Budi")):
        r = await klien.post("/api/rfqs/rfq_s/quote", headers=u["warehouse"], json={"supplier_id": "sup_lain", "lines": baris})
        assert r.status_code == 403 and sebab in r.json()["detail"], r.text[:300]
    assert await db.rfqs.find_one({"id": "rfq_s"}, {"_id": 0}) == asli


async def test_penawaran_sendiri_diubah_tanpa_menghilangkan_isi_lain(klien, db, u):
    r = await klien.post("/api/rfqs/rfq_s/quote", headers=u["warehouse"], json={"supplier_id": "sup_sendiri", "lines": [
        {"line_id": "L1", "price": 31_000}, {"line_id": "L2", "price": 19_500}]})
    assert r.status_code == 200, r.text[:300]
    s = (await db.rfqs.find_one({"id": "rfq_s"}))["suppliers"][1]
    assert (s["note"], s["valid_until"], s["lead_time_days"], s["total"]) == ("franko gudang", "2027-01-31", 9, 5_050_000.0)
    assert s["lines"][0] == {"line_id": "L1", "price": 31_000.0, "available": True, "note": "motif A"}
    r = await klien.post("/api/rfqs/rfq_s/quote", headers=u["md"], json={"supplier_id": "sup_lain", "lines": [{"line_id": "L1", "price": 30_000}], "note": "baru"})
    assert r.status_code == 200, "yang melihat harganya tetap boleh: " + r.text[:200]
    s = (await db.rfqs.find_one({"id": "rfq_s"}))["suppliers"][0]
    assert s["note"] == "baru" and [x["price"] for x in s["lines"]] == [30_000.0, 19_500.0]


# ─── Permintaan pembelian dari Saran beli ────────────────────────────────────────────────────────────────────────────
async def test_nilai_permintaan_tidak_bergantung_pada_yang_melihat_harga(klien, db, u):
    """Dari baris Saran beli yang sama, nilai dan peran penyetujunya sama walau pembuatnya tidak melihat harga."""
    hasil = {}
    for peran in ("md", "warehouse"):
        saran = (await klien.get(f"/api/purchase-requisitions/reorder-suggestions?entity_id={KSC}", headers=u[peran])).json()["items"]
        s = next(x for x in saran if x["product_id"] == "prod_s")
        assert s["est_price"] == (33_333.0 if peran == "md" else MASK)
        r = await klien.post("/api/purchase-requisitions", headers=u[peran], json={
            "items": [{"product_id": "prod_s", "quantity": 2_000, "unit": s["unit"], "est_price": 0 if s["est_price"] == MASK else s["est_price"]}],
            "warehouse_id": "", "entity_id": KSC, "preferred_supplier_id": s["preferred_supplier_id"], "source": "manual", "submit_now": True,
            "over_reason": "uji", "reason": "stok menipis"})
        assert r.status_code == 200, r.text[:300]
        d = await db.purchase_requisitions.find_one({"id": r.json()["id"]})
        hasil[peran] = (d["total_est_amount"], d["required_approval_role"], d["approval_required"])
        await db.purchase_requisitions.delete_one({"id": d["id"]})
        if peran == "warehouse":
            assert d["items"][0]["est_price_source"] == "harga_daftar" and "33333" not in r.text.replace(".", ""), "dan tetap tidak tampil baginya"
    assert hasil["md"][0] == 66_666_000.0 and hasil["warehouse"] == hasil["md"], hasil


# ─── Kelengkapan daftar ──────────────────────────────────────────────────────────────────────────────────────────────
#: Rute yang menulis isian yang bisa tersamar tetapi bukan menimpa yang tersimpan, beserta alasannya.
BUKAN_TIMPA = {
    "PUT /api/config/values": "yang dibaca hanya konteks cakupan pengaturannya",
    "PATCH /api/logistics/deliveries/{delivery_id}": "ongkos yang diisi petugasnya sendiri tidak disamarkan baginya",
    "PATCH /api/warehouses/{warehouse_id}": "daftar isian yang diterima (`allowed`) hanya profil, alamat, dan struktur gudang; tidak ada uang atau atribut stok",
    "PUT /api/inbound/qc/tasks/{task_id}/plan": "hanya cara cek, persen, dan jumlah minimum roll",
    "PUT /api/product-templates/{template_id}/restock-source": "hanya sumber, lama kirim, dan catatan",
}


#: POST ke satu dokumen yang badannya memuat isian yang bisa tersamar tetapi tidak menimpa isian tersimpan yang sama. Penjaga saat
#: berjalan (`penjaga_isian`) tetap memeriksa hasil tulisannya.
_UANG_BARU = "jumlah transaksi baru yang diketik saat itu juga"
_CATATAN_LAPANGAN = "yang dibaca petugas dari barangnya; kosong = tidak diubah atau ditolak"
_DOKUMEN_BARU = "melahirkan dokumen baru; harga kosong dihitung server atau ditolak"
_NILAI_SENDIRI = "rutenya menilai sendiri siapa yang boleh mengisi nilainya"
_TANPA_NILAI = "badan bebas tanpa uang atau atribut stok (keputusan, alasan, nama)"
POST_BUKAN_TIMPA = {
    **dict.fromkeys(("/api/contra-bons/{cb_id}/decide", "/api/contra-bons/{cb_id}/deductions", "/api/contra-bons/{cb_id}/pay", "/api/vendor-bills/{bill_id}/pay", "/api/interco/charges/{charge_id}/settle",
                     "/api/interco/loans/{loan_id}/repay", "/api/makloon-orders/{mko_id}/claim", "/api/makloon-orders/{mko_id}/steps/{seq}/service-invoice",
                     "/api/repair-orders/{ro_id}/service-invoice",
                     "/api/sales-orders/{order_id}/payment-reports", "/api/sales-orders/{order_id}/request-special-price",
                     "/api/sales-returns/{return_id}/compensation", "/api/supplier-prepayments/{ump_id}/forfeit", "/api/supplier-prepayments/{ump_id}/return",
                     "/api/credit-notes/{cn_id}/finance-review", "/api/vendor-bills/{bill_id}/pay"), _UANG_BARU),
    **dict.fromkeys(("/api/goods-receipts/{grn_id}/lines", "/api/goods-receipts/{grn_id}/lines/{line_no}/rolls", "/api/goods-receipts/{grn_id}/lines/{line_no}/scan-label",
                     "/api/inbound/rolls/{roll_id}/confirm-measure", "/api/inbound/rolls/{roll_id}/inspect", "/api/inbound/tasks/{task_id}/complete",
                     "/api/inbound/tasks/{task_id}/scan-label", "/api/inbound/tasks/{task_id}/scan-receive", "/api/inspections/{ins_id}/lines/{line_id}/inspect",
                     "/api/inventory/rolls/{roll_id}/grade-override", "/api/lots/{lot_id}/split", "/api/purchase-returns/{return_id}/goods-back",
                     "/api/purchase-returns/{return_id}/supplier-rejected-goods-back", "/api/registration/sessions/{sid}/lines",
                     "/api/sales-returns/{return_id}/quarantine/release",
                     "/api/sales-orders/{order_id}/lot-approval",
                     # STOK-1 — raknya dipindai atau dipilih orang di tempat, bukan isian yang ditampilkan lalu dikirim balik
                     "/api/inbound/rolls/{roll_id}/putaway", "/api/inventory/rolls/{roll_id}/fix-location", "/api/transfers/{transfer_id}/receive",
                     "/api/cycle-count/sessions/{session_id}/roll-scans"), _CATATAN_LAPANGAN),
    **dict.fromkeys(("/api/rnd/samples/{sample_id}/decide", "/api/rnd/samples/{sample_id}/spec", "/api/rnd/specs/{spec_id}/approve", "/api/sales-orders/{order_id}/repeat-restock",
                     "/api/special-orders/{order_id}/create-pr", "/api/suppliers/{supplier_id}/price-list", "/api/product-templates/{template_id}/routes",
                     "/api/special-orders/{order_id}/fulfillment/{item_key}/makloon-route"), _DOKUMEN_BARU),
    **dict.fromkeys(("/api/makloon-orders/{mko_id}/receive", "/api/makloon-orders/{mko_id}/record-service", "/api/purchase-orders/{blanket_id}/call-off",
                     "/api/rfqs/{rfq_id}/award", "/api/special-orders/{order_id}/lock-price"), _NILAI_SENDIRI),
    **dict.fromkeys(("/api/inventory/rolls/{roll_id}/hold", "/api/inventory/rolls/{roll_id}/release", "/api/outbound/loading-check/{session_id}/cancel",
                     "/api/outbound/loading-check/{session_id}/scan", "/api/outbound/loading-check/{session_id}/scan-label", "/api/outbound/so/{order_id}/loading-check/override",
                     "/api/outbound/so/{order_id}/loading-check/simulate-tags", "/api/po-variance-tasks/{task_id}/decide",
                     "/api/rfid/passages/{passage_id}/acknowledge", "/api/supplier-items/{sid}/resolve-review", "/api/wms/tasks/{task_id}/takeover",
                     "/api/outbound/so/{order_id}/roll/{roll_id}/izin-kirim"), _TANPA_NILAI),
    **dict.fromkeys(("/api/makloon-orders/{mko_id}/claim/approve", "/api/makloon-orders/{mko_id}/claim/reject", "/api/purchase-returns/{return_id}/approve",
                     "/api/purchase-returns/{return_id}/supplier-accept"),
                    "angka yang dilihat pemutus hanya dibandingkan, tidak ditulis"),
}


def _contoh(m, d=0):
    o = {}
    for k, f in m.model_fields.items():
        s, teks = _model(f.annotation), str(f.annotation)
        if s and d < 4:
            o[k] = [_contoh(s, d + 1)] if "ist[" in teks else _contoh(s, d + 1)
        else:
            o[k] = 12_345.0 if any(x in teks for x in ("float", "ecimal", "int")) else "x"
    return o


def test_semua_rute_yang_menimpa_isian_tersamar_terdaftar():
    from services import field_visibility as fv, nominal
    import re
    terdaftar = {(r.metode, re.sub(r"\?P<\w+>", "", it._pola(r.jalur).pattern)) for r in it.DAFTAR}
    kurang, dikenal = [], set()
    for metode, path, m in _rute_app():
        dikenal.add(path if metode == "POST" else f"{metode} {path}")
        if f"{metode} {path}" in BUKAN_TIMPA or metode == "POST" and ("{" not in path or path in POST_BUKAN_TIMPA):
            continue   # POST tanpa pengenal melahirkan dokumen; impor diperiksa `test_GB_G2-D_impor`
        if (metode, "^" + re.sub(r"\{\w+\}", "([^/]+)", path) + "$") in terdaftar:
            continue
        if m is None or m.__name__ == "GenericPatch":
            if nominal.saring_gudang(path) or nominal.jalur_untuk(path):
                kurang.append(f"{metode} {path} (badan bebas)")
            continue
        s = _contoh(m)
        t = nominal.buang_hpp(copy.deepcopy(s), path)
        if nominal.saring_gudang(path):
            t = nominal.samarkan_gudang(t, path, "")
        jenis = nominal.jalur_untuk(path)
        if jenis:
            t = nominal.samarkan_jalur(t, jenis, nominal.kena_jalur(jenis, frozenset(reg.AKTIF)), path=path)
        if not path.startswith(fv.EXEMPT_PREFIXES):
            t = fv.redact(t, set(fv.FIELDS))
        if {k: v for k, v in t.items() if k != reg.FLAG} != s:
            kurang.append(f"{metode} {path}")
    basi = ({*BUKAN_TIMPA, *POST_BUKAN_TIMPA}) - dikenal
    assert not basi, f"alasan untuk rute yang sudah tidak ada: {sorted(basi)}"
    assert not kurang, "daftarkan di services/isian_tersembunyi.DAFTAR: " + ", ".join(sorted(kurang))
