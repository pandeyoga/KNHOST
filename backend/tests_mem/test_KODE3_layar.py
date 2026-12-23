"""KODE Task 3 — data pendukung layar kode produk baru (spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md`
§5.1, R-12).

* Master kode singkat — kategori (`kode2`), pemasok (`kode_singkat`), PT (`kode_produk`) — membawa status kunci
  `{terkunci, contoh, alasan}` (`kode2_kunci`, `kode_singkat_kunci`, `kode_produk_kunci`) supaya layar menampilkan isian
  non-aktif beserta alasannya SEBELUM pengguna mencoba mengubahnya. Kalimatnya sama persis dengan penolakan 409
  `KODE_SUDAH_DIPAKAI` (satu sumber).
* Layar ACC spesifikasi R&D tahu cara SKU lahir (`kode_sku.mode`): `otomatis` (induk berkode baru — isian SKU tidak dipakai),
  `wajib` (induk format lama — SKU diketik), `konsep` (SKU konsep), `tanpa_induk` (ACC ditolak `INDUK_WAJIB`) — di rincian
  spesifikasi, panel Master data sample, dan antrean Persetujuan Saya.
"""
import uuid

from core_utils import now_iso
from services.book_date import tanggal_buku

KANDA, KSC = "ent_kanda", "ent_ksc"
YY = tanggal_buku()[2:4]
BEBAS = {"terkunci": False, "contoh": "", "alasan": ""}


def _pesan(r):
    d = r.json().get("detail")
    return d.get("message", "") if isinstance(d, dict) else str(d)


def _galat(r):
    d = r.json().get("detail")
    return d.get("code") if isinstance(d, dict) else d


async def _kategori(klien, hdr, nama, kode2):
    r = await klien.post("/api/product-categories", headers=hdr, json={"name": nama, "kode2": kode2, "base_unit": "meter"})
    assert r.status_code == 200, r.text
    return r.json()


async def _pemasok(klien, hdr, nama, kode):
    r = await klien.post("/api/suppliers", headers=hdr, json={"name": nama, "kode_singkat": kode, "entity_id": KSC})
    assert r.status_code == 200, r.text
    return r.json()


async def _induk(klien, hdr, kategori, supplier_id, *, pt=KANDA):
    body = {"name": f"Kain {kategori}", "category": kategori, "fabric_type": "woven", "stage": "finished",
            "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "base_price": 50000, "pt_pendaftar": pt,
            "asal": "lokal", "supplier_id": supplier_id,
            "axes": [{"key": "color", "label": "Warna", "options": [{"label": "Merah"}]}]}
    r = await klien.post("/api/product-templates", headers=hdr, json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _daftar_kategori(klien, hdr, cid):
    r = await klien.get("/api/product-categories", headers=hdr)
    assert r.status_code == 200, r.text
    return next(c for c in r.json() if c["id"] == cid)


async def _halaman_pemasok(klien, hdr, sid):
    r = await klien.get("/api/suppliers", headers=hdr, params={"page": 1, "page_size": 100})
    assert r.status_code == 200, r.text
    return next(s for s in r.json()["items"] if s["id"] == sid)


# ─── kunci master kode singkat tampil sebelum diubah ─────────────────────────────────────────────────────────────────

async def test_kunci_kategori_dan_pemasok_tampil_sesudah_dipakai(klien, kepala_admin, db):
    kat = await _kategori(klien, kepala_admin, "K3 Layar", "LY")
    assert kat["kode2_kunci"] == BEBAS, kat   # jawaban POST pun membawa status kunci
    sup = await _pemasok(klien, kepala_admin, "Pemasok Layar K3", "LYR")
    assert (await _daftar_kategori(klien, kepala_admin, kat["id"]))["kode2_kunci"] == BEBAS
    assert (await _halaman_pemasok(klien, kepala_admin, sup["id"]))["kode_singkat_kunci"] == BEBAS

    tpl = await _induk(klien, kepala_admin, "K3 Layar", sup["id"])
    kode = tpl["sku_prefix"]
    assert kode == f"KF-LY{YY}000001-L-LYR", kode

    k = (await _daftar_kategori(klien, kepala_admin, kat["id"]))["kode2_kunci"]
    assert k["terkunci"] is True and k["contoh"] == kode, k
    r = await klien.patch(f"/api/product-categories/{kat['id']}", headers=kepala_admin, json={"data": {"kode2": "LZ"}})
    assert r.status_code == 409 and _galat(r) == "KODE_SUDAH_DIPAKAI", r.text
    assert _pesan(r) == k["alasan"], (_pesan(r), k["alasan"])   # satu kalimat: layar = penolakan
    # PATCH lain (nama tetap) menjawab status kunci yang sama
    r = await klien.patch(f"/api/product-categories/{kat['id']}", headers=kepala_admin,
                          json={"data": {"description": "uji K3"}})
    assert r.status_code == 200 and r.json()["kode2_kunci"]["terkunci"] is True, r.text

    s = (await _halaman_pemasok(klien, kepala_admin, sup["id"]))["kode_singkat_kunci"]
    assert s["terkunci"] is True and s["contoh"] == kode and "LYR" in s["alasan"], s
    r = await klien.get(f"/api/suppliers/{sup['id']}", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["kode_singkat_kunci"] == s, r.text
    r = await klien.patch(f"/api/suppliers/{sup['id']}", headers=kepala_admin, json={"data": {"kode_singkat": "LYS"}})
    assert r.status_code == 409 and _pesan(r) == s["alasan"], r.text
    r = await klien.patch(f"/api/suppliers/{sup['id']}", headers=kepala_admin, json={"data": {"notes": "uji K3"}})
    assert r.status_code == 200 and r.json()["kode_singkat_kunci"]["terkunci"] is True, r.text

    # Daftar tanpa halaman (pemilih pembelian, s.d. 500 baris) tidak dihitung kuncinya.
    r = await klien.get("/api/suppliers", headers=kepala_admin)
    assert r.status_code == 200 and all("kode_singkat_kunci" not in x for x in r.json()), r.text


async def test_kunci_kode_pt_di_rincian_pt(klien, kepala_admin, db):
    r = await klien.get(f"/api/entities/{KSC}", headers=kepala_admin)
    assert r.status_code == 200, r.text
    ksc = r.json()
    assert ksc["kode_produk"] and ksc["kode_produk_kunci"] == BEBAS, ksc.get("kode_produk_kunci")

    kat = await _kategori(klien, kepala_admin, "K3 PT", "LP")
    sup = await _pemasok(klien, kepala_admin, "Pemasok PT K3", "LPT")
    tpl = await _induk(klien, kepala_admin, "K3 PT", sup["id"])
    r = await klien.get(f"/api/entities/{KANDA}", headers=kepala_admin)
    k = r.json()["kode_produk_kunci"]
    assert k["terkunci"] is True and k["contoh"].startswith("KF-") and "KF" in k["alasan"], k
    assert tpl["sku_prefix"].startswith("KF-LP")
    r = await klien.patch(f"/api/entities/{KANDA}", headers=kepala_admin, json={"data": {"kode_produk": "KX"}})
    assert r.status_code == 409 and _pesan(r) == k["alasan"], r.text
    r = await klien.patch(f"/api/entities/{KSC}", headers=kepala_admin, json={"data": {"phone": "081234567890"}})
    assert r.status_code == 200 and r.json()["kode_produk_kunci"] == BEBAS, r.text


# ─── cara SKU lahir saat ACC spesifikasi (layar ACC) ─────────────────────────────────────────────────────────────────

async def _spec(db, **kw):
    sid = f"spec_k3_{uuid.uuid4().hex[:8]}"
    doc = {"id": sid, "number": f"KSC/SPEC-K3-{sid[-4:]}", "entity_id": KSC, "title": "Kain R&D K3", "status": "review",
           "lifecycle": "konsep", "category": "K3 RnD", "base_unit": "meter", "sku_hint": "", "line_code": "",
           "target": {"stage": "finished", "fabric_type": "woven", "gramasi": 120, "lebar": 150, "grade": ""},
           "product_id": "", "sample_ids": [], "template_id": "", "target_product_id": "", "variant_attrs": {},
           "variant_options": {}, "new_axis_values": {}, "timeline": [], "target_price": 0,
           "created_by": "Pengaju Uji K3", "submitted_by": "Pengaju Uji K3", "created_at": now_iso(),
           "updated_at": now_iso()}
    doc.update(kw)
    await db.md_specs.insert_one(dict(doc))
    return doc


async def test_kode_sku_acc_di_layar_acc(klien, kepala_admin, db):
    kat = await _kategori(klien, kepala_admin, "K3 RnD", "RK")
    sup = await _pemasok(klien, kepala_admin, "Pemasok RnD K3", "RNK")
    baru = await _induk(klien, kepala_admin, kat["name"], sup["id"])
    await db.product_templates.insert_one({"id": "ptpl_k3_lama", "name": "Induk Lama K3", "sku_prefix": "KNWVN0097",
                                           "category": "K3 RnD", "fabric_type": "woven", "stage": "finished",
                                           "base_unit": "meter", "status": "active", "axes": [], "created_at": now_iso()})
    await db.products.insert_one({"id": "prod_k3_konsep", "sku": "KNWVN0097-KONSEP", "name": "Konsep K3",
                                  "template_id": "ptpl_k3_lama", "status": "active", "lifecycle": "konsep",
                                  "created_at": now_iso()})
    kasus = {
        "tanpa_induk": await _spec(db),
        "otomatis": await _spec(db, template_id=baru["id"], variant_attrs={"color": "Merah"},
                                variant_options={"color": baru["axes"][0]["options"][0]["code"]}),
        "wajib": await _spec(db, template_id="ptpl_k3_lama"),
        "konsep": await _spec(db, target_product_id="prod_k3_konsep"),
    }
    harap = {"tanpa_induk": ("", ""), "otomatis": (baru["id"], baru["sku_prefix"]),
             "wajib": ("ptpl_k3_lama", "KNWVN0097"), "konsep": ("ptpl_k3_lama", "KNWVN0097")}
    for mode, spec in kasus.items():
        r = await klien.get(f"/api/rnd/specs/{spec['id']}", headers=kepala_admin)
        assert r.status_code == 200, r.text
        k = r.json()["kode_sku"]
        assert (k["mode"], k["induk_id"], k["induk_kode"]) == (mode, *harap[mode]), (mode, k)
        assert k["sku"] == ("KNWVN0097-KONSEP" if mode == "konsep" else ""), k

    # Antrean Persetujuan Saya (tahap ACC desain) membawa hal yang sama per baris.
    r = await klien.get("/api/approvals/my-queue", headers=kepala_admin, params={"stage": "design_acc"})
    assert r.status_code == 200, r.text
    per_id = {x["id"]: x.get("kode_sku", {}) for x in r.json()["items"]}
    for mode, spec in kasus.items():
        assert per_id[spec["id"]].get("mode") == mode, (mode, per_id.get(spec["id"]))

    # Panel Master data sample: dibaca dari spesifikasi tersimpan (salinan di sample tidak memuat SKU konsep).
    from services import rnd_sample_service as smp
    for mode in ("otomatis", "konsep"):
        sp = kasus[mode]
        md = await smp.master_data_of({"spec": {"id": sp["id"], "template_id": sp["template_id"], "status": "review"}})
        assert md["kode_sku"]["mode"] == mode, md["kode_sku"]

    # Aturan sama dengan ACC sungguhan: tanpa induk → INDUK_WAJIB; otomatis → kode varian dari induk.
    r = await klien.post(f"/api/rnd/specs/{kasus['tanpa_induk']['id']}/approve", headers=kepala_admin,
                         json={"sku": "", "name": "", "price": 0, "note": "", "override_reason": "Uji wajib menyusul K3"})
    assert r.status_code == 400 and _galat(r) == "INDUK_WAJIB", r.text
    r = await klien.post(f"/api/rnd/specs/{kasus['otomatis']['id']}/approve", headers=kepala_admin,
                         json={"sku": "", "name": "", "price": 0, "note": "", "override_reason": "Uji wajib menyusul K3"})
    assert r.status_code == 200, r.text
    assert r.json()["product"]["sku"].startswith(baru["sku_prefix"] + "-"), r.json()["product"]["sku"]


async def test_kategori_lama_tanpa_kode2_tidak_terkunci(klien, kepala_admin, db):
    """Kategori lama tanpa `kode2` (isi awal belum lengkap) tidak pernah terkunci — admin bisa mengisinya."""
    await db.product_categories.insert_one({"id": "cat_k3_kosong", "code": "K3KOSONG", "name": "K3 Kosong", "kode2": "",
                                            "base_unit": "meter", "status": "active", "sort_order": 99})
    r = await klien.get("/api/product-categories", headers=kepala_admin)
    row = next(c for c in r.json() if c["id"] == "cat_k3_kosong")
    assert row["kode2_kunci"] == BEBAS, row
