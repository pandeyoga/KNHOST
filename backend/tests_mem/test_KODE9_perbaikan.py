"""KODE perbaikan pasca-deploy (22 Des, tinjauan akhir) — I-3, M-1, M-3, M-4, M-6 + CLI `--batalkan` (persiapan iii).

* I-3  varian grade yang dibuat otomatis saat grade roll diubah TIDAK bisa dipesan (SO/PO/PR/katalog jual) sampai
       harganya ditinjau (simpan produk di Data SKU); pemegang izin ubah produk diberi tahu.
* M-1  cari bebas: peran tanpa visibilitas grade tidak bisa menyaring grade lewat akhiran nama ("… HITAM BS").
* M-3  penanda `ganti_varian_op` yang macet (proses mati) diselesaikan penyapu (saat start + job penjadwal).
* M-4  tanda label T4 (ganti kode) tidak menimpa kode yang TERCETAK dari tanda T7 (ganti grade); batal memulihkannya.
* M-6  ganti nama kategori ikut ke induk (format baru & lama); kunci identitas induk berkode baru membandingkan kode
       kategori (kode2), bukan ejaan nama.
* iii  `ganti_kode_produk.py --batalkan`: kalah CAS (`RuntimeError`) / induk terkunci → pesan bersih + kode keluar 4.

    python -m pytest -q -p no:cacheprovider -n0 backend/tests_mem/test_KODE9_perbaikan.py
"""
import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi import HTTPException

from core_utils import now_iso

KSC = "ent_ksc"
SUP = "sup_k9_ksb"
KAT = "K9 Kain"
ALASAN = "regrade QC ulang di gudang"


def _id(awal: str) -> str:
    return f"{awal}_k9{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def master(db):
    await db.product_categories.insert_one({"id": "cat_k9", "code": "K9 KAIN", "name": KAT, "kode2": "QZ",
                                            "base_unit": "meter", "status": "active", "sort_order": 98})
    await db.suppliers.insert_one({"id": SUP, "code": "SUP-K9001", "name": "Pemasok KSB K9", "kode_singkat": "KSB",
                                   "status": "active"})
    return True


def _warna(*labels):
    return {"key": "color", "label": "Warna", "options": [{"label": x} for x in labels]}


async def _induk(klien, h, axes, kategori: str = KAT) -> Dict[str, Any]:
    body = {"name": f"Kain K9 {uuid.uuid4().hex[:4]}", "category": kategori, "fabric_type": "woven", "stage": "finished",
            "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "base_price": 50000, "pt_pendaftar": KSC,
            "asal": "lokal", "supplier_id": SUP, "axes": axes}
    r = await klien.post("/api/product-templates", headers=h, json=body)
    assert r.status_code == 200, r.text
    tpl = r.json()
    r = await klien.post(f"/api/product-templates/{tpl['id']}/generate-variants", headers=h, json={})
    assert r.status_code == 200, r.text
    return {**tpl, "variants": {v["sku"]: v for v in r.json()["variants"]}}


async def _gudang(db) -> Dict[str, Any]:
    t = uuid.uuid4().hex[:6]
    bins = {k: f"bin_k9_{t}_{k}" for k in ("A", "B")}
    await db.warehouses.insert_one({
        "id": f"wh_k9_{t}", "code": f"K9-{t}", "name": f"Gudang Uji K9 {t}", "roles": ["storage"],
        "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
        "zones": [{"id": f"zone_k9_{t}", "name": "Zona Z", "code": "Z", "racks": [
            {"id": f"rack_k9_{t}", "name": "Rak R", "code": "R",
             "bins": [{"id": bid, "code": f"{k}-{t}", "name": k} for k, bid in bins.items()]}]}]})
    return {"id": f"wh_k9_{t}", "bins": bins}


async def _roll(db, pid: str) -> Dict[str, Any]:
    from services.roll_service import create_inbound_roll
    wh = await _gudang(db)
    roll = await create_inbound_roll(pid, wh["id"], KSC, 40.0, lot="LOT 9", dye_lot="LOT 9", unit_cost=10000.0,
                                     bin_id=wh["bins"]["A"])
    return await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})


# ═══ I-3 — varian grade otomatis tidak bisa dipesan sampai harganya ditinjau ═════════════════════════════════════════
async def test_varian_grade_otomatis_tidak_bisa_dipesan_sampai_harga_ditinjau(klien, kepala_admin, db, master,
                                                                               monkeypatch):
    from services import rnd_gate
    ind = await _induk(klien, kepala_admin, [_warna("Hitam")])
    art = ind["sku_prefix"]
    a = await db.products.find_one({"sku": f"{art}-001-A"}, {"_id": 0})
    roll = await _roll(db, a["id"])
    r = await klien.post(f"/api/inventory/rolls/{roll['id']}/grade-override", headers=kepala_admin,
                         json={"grade": "B", "reason": ALASAN})
    assert r.status_code == 200, r.text
    assert r.json()["varian"]["varian_dibuat"] is True
    b = await db.products.find_one({"sku": f"{art}-001-B"}, {"_id": 0})
    assert b["needs_review"] and b["dibuat_dari"]["sebab"] == "ganti_grade_roll" and b["price"] == 50000
    assert rnd_gate.is_orderable(a) and not rnd_gate.is_orderable(b)
    assert rnd_gate.menunggu_harga_grade(b) and not rnd_gate.menunggu_harga_grade(a)
    with pytest.raises(HTTPException) as e:
        await rnd_gate.assert_orderable([a, b], where="Pesanan Penjualan")
    assert e.value.status_code == 400 and "menunggu penetapan harga" in e.value.detail and b["sku"] in e.value.detail
    assert "Pesanan Penjualan" in e.value.detail and "admin" not in e.value.detail.lower()
    with pytest.raises(HTTPException):   # jalur by-id (PR/PO lama) memakai aturan yang sama
        await rnd_gate.assert_orderable_ids([b["id"]], where="PO")
    # mode penegakan R&D "off"/"warn" mengatur tahap R&D, bukan harga: varian ini tetap ditolak
    for mode in ("off", "warn"):
        async def _mode(_eid="", m=mode):
            return m
        monkeypatch.setattr(rnd_gate, "enforcement_mode", _mode)
        with pytest.raises(HTTPException):
            await rnd_gate.assert_orderable([b], where="Pesanan Penjualan")
    monkeypatch.undo()
    # katalog jual (POS / Sales Portal) tidak menawarkannya
    r = await klien.get("/api/products", headers=kepala_admin, params={"orderable_only": "true", "q": art})
    ids = {p["id"] for p in r.json()}
    assert a["id"] in ids and b["id"] not in ids, ids
    # pemegang izin ubah produk diberi tahu (per orang, sekali per varian)
    notes = await db.notifications.find({"type": "varian_grade_menunggu_harga"}, {"_id": 0}).to_list(None)
    assert notes and all(n["recipient_user"] for n in notes) and b["sku"] in notes[0]["body"], notes
    assert {n["ref"].split("#")[0] for n in notes} == {b["id"]}
    # harganya ditetapkan di Harga per PT untuk semua PT (A13, 28 Des 2026; dulu lewat Data SKU) → boleh dipesan
    r = await klien.post("/api/pricelist", headers=kepala_admin, json={"product_id": b["id"], "sell_price": 30000, "entity_id": KSC, "semua_pt": True, "alasan": "harga grade B"})
    assert r.status_code == 200, r.text
    b2 = await db.products.find_one({"id": b["id"]}, {"_id": 0})
    assert b2["price"] == 30000 and rnd_gate.is_orderable(b2)
    assert await rnd_gate.assert_orderable([b2], where="Pesanan Penjualan") == []


# ═══ M-1 — cari nama tidak membocorkan grade ═══════════════════════════════════════════════════════════════════════════
async def test_cari_nama_tidak_menyaring_grade_tersembunyi(klien, kepala_admin, db, peran_tanpa_acuan, akun, sesi):
    from services import kode_produk_service as kps
    from services.field_visibility import hidden_for_user
    pid = _id("prod")
    sku = "ST-QZ26000077-L-KSB-001-BS"
    await db.products.insert_one({"id": pid, "sku": sku, "name": "Kain K9 Cari HITAM BS", "grade": "BS",
                                  "variant_attrs": {"color": "HITAM", "grade": "BS"}, "status": "active",
                                  "base_unit": "meter", "exclusivity": "umum"})
    p = await db.products.find_one({"id": pid}, {"_id": 0})
    assert kps.cocok_cari_produk(p, "BS", {"grade"}) is None
    assert kps.cocok_cari_produk(p, "HITAM BS", {"grade"}) is None
    assert kps.cocok_cari_produk(p, "hitam", {"grade"}) == "name"          # nama tanpa grade tetap bisa dicari
    assert kps.cocok_cari_produk(p, "HITAM BS", set()) == "name"            # yang boleh melihat grade: seperti dulu
    rid = await peran_tanpa_acuan({"product": ["view"]}, label="Lihat Produk K9")
    user = await akun(rid)
    assert "grade" in await hidden_for_user(user)
    h = await sesi(user)
    r = await klien.get("/api/products", headers=h, params={"q": "BS"})
    assert r.status_code == 200, r.text
    assert pid not in {x["id"] for x in r.json()}
    r = await klien.get("/api/products", headers=h, params={"q": "Cari HITAM"})
    assert pid in {x["id"] for x in r.json()}
    r = await klien.get("/api/products", headers=kepala_admin, params={"q": "HITAM BS"})
    assert pid in {x["id"] for x in r.json()}


# ═══ M-3 — penyapu penanda pindah varian yang macet ══════════════════════════════════════════════════════════════════
async def test_penyapu_ganti_varian_macet(klien, kepala_admin, db, master):
    from services import grade_variant_service as gvs
    from services import scheduler_service
    ind = await _induk(klien, kepala_admin, [_warna("Biru")])
    art = ind["sku_prefix"]
    a = await db.products.find_one({"sku": f"{art}-001-A"}, {"_id": 0})

    async def _macet(umur_detik: int) -> Dict[str, Any]:
        roll = await _roll(db, a["id"])
        await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"grade": "B"}})
        roll = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
        rencana = await gvs.siapkan(roll, "B", actor={"id": "u_k9", "name": "Uji K9"}, reason=ALASAN, source="uji")
        await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": gvs.tulisan(rencana)})   # proses mati di sini
        at = (datetime.now(timezone.utc) - timedelta(seconds=umur_detik)).isoformat()
        await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {f"{gvs.OP}.at": at}})
        return roll
    tua, muda = await _macet(gvs.SEWA_TTL + 60), await _macet(5)
    out = await gvs.sapu_ganti_varian_macet()
    assert out["selesai"] == 1 and out["gagal"] == 0, out
    t = await db.inventory_rolls.find_one({"id": tua["id"]}, {"_id": 0})
    assert gvs.OP not in t and t["product_id"] != a["id"]
    assert await db.inventory_movements.count_documents({"roll_id": tua["id"],
                                                         "movement_type": "ganti_varian_grade"}) == 2
    assert gvs.OP in await db.inventory_rolls.find_one({"id": muda["id"]}, {"_id": 0})   # masih muda: tidak disentuh
    assert (await gvs.sapu_ganti_varian_macet())["selesai"] == 0                          # idempoten
    job = scheduler_service.JOB_MAP["grade_varian_sweep"]
    assert job["kind"] == "interval" and callable(job["fn"])
    await db.inventory_rolls.update_one({"id": muda["id"]}, {"$set": {
        f"{gvs.OP}.at": (datetime.now(timezone.utc) - timedelta(seconds=gvs.SEWA_TTL + 60)).isoformat()}})
    res = await job["fn"]()
    assert res["selesai"] == 1 and gvs.OP not in await db.inventory_rolls.find_one({"id": muda["id"]}, {"_id": 0})


# ═══ M-4 — tanda label ganti kode tidak menimpa kode yang tercetak (tanda ganti grade) ══════════════════════════════════
async def test_tanda_label_ganti_kode_menjaga_kode_tercetak(db):
    from services import kode_migrasi_service as kms
    pid = _id("prod")
    wh = (await _gudang(db))["id"]

    async def _r(rid, **x):
        await db.inventory_rolls.insert_one({"id": rid, "roll_no": rid.upper(), "product_id": pid, "warehouse_id": wh,
                                             "owner_entity_id": KSC, "status": "available", "length_remaining": 10.0,
                                             "rfid_tag_id": f"rtag_{rid}", **x})
    t7 = {"sebab": "grade_varian", "kode_lama": "KT-TERCETAK-A", "kode_baru": "KT-LAMA-B", "batch": "gvg_1", "at": now_iso()}
    sama = {"sebab": "grade_varian", "kode_lama": "KF-BARU-002", "kode_baru": "KT-LAMA-B", "batch": "gvg_2", "at": now_iso()}
    await _r("r_k9_polos")
    await _r("r_k9_t7", label_cetak_ulang=dict(t7))
    await _r("r_k9_sama", label_cetak_ulang=dict(sama))
    n = await kms._tandai_label(pid, "KT-LAMA-B", "KF-BARU-002", "batch_t4")
    assert n == 3

    async def _flag(rid):
        return (await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})).get("label_cetak_ulang")
    polos, dua = await _flag("r_k9_polos"), await _flag("r_k9_t7")
    assert (polos["kode_lama"], polos["kode_baru"], polos["batch"]) == ("KT-LAMA-B", "KF-BARU-002", "batch_t4")
    assert "sebelum" not in polos
    assert (dua["kode_lama"], dua["kode_baru"], dua["batch"]) == ("KT-TERCETAK-A", "KF-BARU-002", "batch_t4"), dua
    assert dua["sebelum"] == t7                                       # tanda T7 disimpan untuk --batalkan
    assert await _flag("r_k9_sama") is None                           # label sudah mencetak kode baru → padam
    await db.inventory_rolls.delete_one({"id": "r_k9_sama"})   # (tanpa tanda = tak bisa dibedakan; kasus teoretis)
    assert await kms._tandai_label(pid, "KT-LAMA-B", "KF-BARU-002", "batch_t4") == 0   # lanjut: tidak ditimpa lagi
    assert (await _flag("r_k9_t7"))["sebelum"] == t7
    # --batalkan: tanda T4 padam, tanda T7 yang ditimpa kembali
    assert await kms._pulihkan_tanda_label(pid, "KF-BARU-002") == 2
    assert await _flag("r_k9_polos") is None and await _flag("r_k9_t7") == t7


# ═══ M-6 — ganti nama kategori & induk berkode baru ══════════════════════════════════════════════════════════════════
async def test_ganti_nama_kategori_ikut_ke_induk_dan_kunci_banding_kode2(klien, kepala_admin, db, master):
    from services import product_template_service as pts
    await db.product_categories.insert_one({"id": "cat_k9r", "code": "K9 RAJUT", "name": "K9 Rajut", "kode2": "QR",
                                            "base_unit": "meter", "status": "active", "sort_order": 99})
    ind = await _induk(klien, kepala_admin, [_warna("Merah")], kategori="K9 Rajut")
    lama = await db.product_templates.insert_one({"id": _id("tpl"), "name": "Induk lama K9", "sku_prefix": "K9LAMA",
                                                  "category": "K9 Rajut", "axes": [], "status": "active"})
    del lama
    r = await klien.patch("/api/product-categories/cat_k9r", headers=kepala_admin, json={"data": {"name": "K9 Rajut Baru"}})
    assert r.status_code == 200, r.text
    assert (await db.product_templates.find_one({"id": ind["id"]}, {"_id": 0}))["category"] == "K9 Rajut Baru"
    assert (await db.product_templates.find_one({"sku_prefix": "K9LAMA"}, {"_id": 0}))["category"] == "K9 Rajut Baru"
    assert {p["category"] async for p in db.products.find({"template_id": ind["id"]}, {"_id": 0})} == {"K9 Rajut Baru"}
    # menyimpan induk dengan nama kategori baru (layar mengirimnya) bukan "ganti identitas"
    r = await klien.patch(f"/api/product-templates/{ind['id']}", headers=kepala_admin, json={"category": "K9 Rajut Baru"})
    assert r.status_code == 200, r.text
    # induk dengan nama kategori basi (diganti sebelum perbaikan): nama baru kode2 sama → diterima & ejaan diperbarui
    await db.product_templates.update_one({"id": ind["id"]}, {"$set": {"category": "K9 Rajut"}})
    r = await klien.patch(f"/api/product-templates/{ind['id']}", headers=kepala_admin, json={"category": "k9 rajut baru"})
    assert r.status_code == 200, r.text
    assert (await db.product_templates.find_one({"id": ind["id"]}, {"_id": 0}))["category"] == "K9 Rajut Baru"
    # kategori LAIN (kode2 berbeda) tetap terkunci
    r = await klien.patch(f"/api/product-templates/{ind['id']}", headers=kepala_admin, json={"category": KAT})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "IDENTITAS_KODE_TERKUNCI", r.text
    tpl = await db.product_templates.find_one({"id": ind["id"]}, {"_id": 0})
    peta = await pts.peta_kode_kategori()
    assert pts.identitas_kode_berubah(tpl, {"category": "K9 RAJUT BARU"}, peta) == []
    assert pts.identitas_kode_berubah(tpl, {"category": KAT}, peta) == ["category"]
    assert pts.identitas_kode_berubah(tpl, {"category": "Kategori Tak Ada"}, peta) == ["category"]
    # varian baru mewarisi nama kategori baru
    r = await klien.patch(f"/api/product-templates/{ind['id']}", headers=kepala_admin,
                          json={"axes": [_warna("Merah", "Hijau")]})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/product-templates/{ind['id']}/generate-variants", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    assert {p["category"] async for p in db.products.find({"template_id": ind["id"]}, {"_id": 0})} == {"K9 Rajut Baru"}


# ═══ iii — CLI --batalkan: kalah CAS / induk terkunci → pesan bersih + kode keluar ═══════════════════════════════════
def _cli():
    path = Path(__file__).resolve().parents[1] / "scripts" / "ganti_kode_produk.py"
    spec = importlib.util.spec_from_file_location("ganti_kode_produk_k9", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_cli_batalkan_galat_cas_pesan_bersih(monkeypatch, capsys):
    cli = _cli()

    async def _cas(*_a, **_k):
        raise RuntimeError("Produk KF-QZ26000001-L-KSB-001 berubah saat dibatalkan — salinannya tidak disentuh; ulangi.")

    async def _kunci(*_a, **_k):
        raise HTTPException(status_code=409, detail={"code": "SAGA_IN_PROGRESS", "message": "Induk sedang diproses"})
    for fn, kata in ((_cas, "berubah saat dibatalkan"), (_kunci, "Induk sedang diproses")):
        monkeypatch.setattr(cli.kms, "batalkan_artikel", fn)
        assert cli.main(["--batalkan", "tpl_k9", "--backup-ok"]) == 4
        err = capsys.readouterr().err
        assert kata in err and "Traceback" not in err and "--batalkan" in err, err
