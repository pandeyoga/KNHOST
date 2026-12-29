"""PP-07 — isi pesanan pembelian yang dibaca petugas gudang: jumlah, satuan, dan jadwalnya terbaca, uangnya tidak.

Sapuan, bukan daftar isian: setiap angka uang yang terbaca di jawaban untuk Admin dicari di jawaban yang sama untuk petugas gudang, juga di
dalam kalimat. Isian baru yang memuat harga gagal di sini tanpa perlu didaftarkan dulu."""
import json
import re

import pytest

from pembantu_pp07 import barang, dunia, ke_po, permintaan

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
PERAN = ("warehouse", "warehouse_admin")
#: Isian angka yang bukan uang, sebesar apa pun.
BUKAN_UANG = re.compile(r"(^|_)(id|ids|number|code|npwp|phone|version|page|token|at|date)$")


def _angka(teks):
    """Angka di dalam teks, tanpa pemisah ribuan dan pecahan: "Rp 173.457,50" → 173457; 173457.5 → 173457."""
    out = set()
    for t in re.findall(r"\d[\d.,]*", str(teks)):
        t = t.rstrip(".,")
        t = re.sub(r"[.,](?=\d{3}(\D|$))", "", t)
        out.add(re.split(r"[.,]", t)[0].lstrip("0"))
    return out


def _uang(o, kunci=""):
    """Semua angka di atas 5.000 di isi JSON; jumlah barang di dunia uji ini di bawah 5.000."""
    if isinstance(o, dict):
        return set().union(*(_uang(v, k) for k, v in o.items())) if o else set()
    if isinstance(o, list):
        return set().union(*(_uang(v, kunci) for v in o)) if o else set()
    if isinstance(o, (int, float)) and not isinstance(o, bool) and abs(o) >= 5000 and not BUKAN_UANG.search(kunci):
        return {str(int(abs(o)))}
    return set()


@pytest.fixture(scope="module")
async def u(klien, kepala_admin, db, akun, sesi):
    h, d = kepala_admin, await dunia(db)
    pid, lain, tambah = await barang(db), await barang(db), await barang(db)
    dok = {}
    r = await klien.post("/api/purchase-orders/blanket", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["transit"], "price_includes_ppn": True,
                         "items": [{"product_id": pid, "contract_qty": 900, "unit": "yard", "contract_price": 173457}]})
    assert r.status_code == 200, r.text
    dok["kontrak"] = r.json()
    # PO dari permintaan yang memakai harga kontrak itu (nilai menurut kontrak), melebihi permintaannya, berdiskon, dengan barang harga ketikan
    pr = await permintaan(klien, h, d, pid, qty=300)
    r = await ke_po(klien, h, d, pr, over_reason="dijual per bal", order_discount_percent=3, price_includes_ppn=False, items=[
        {"product_id": pid, "quantity": 420}, {"product_id": lain, "quantity": 70, "unit": "yard", "price": 88123, "discount_percent": 7, "expected_grade": "A"}])
    assert r.status_code == 200, r.text
    po = r.json()["po"]
    # direvisi: harga diganti, barang ditambah, lalu barang dihapus
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h, json={"reason": "harga baru", "expected_version": 1, "items": [
        {"product_id": pid, "quantity": 410}, {"product_id": lain, "quantity": 70, "unit": "yard", "price": 91777, "discount_percent": 9},
        {"product_id": tambah, "quantity": 30, "unit": "yard", "price": 64321, "expected_grade": "A"}]})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h, json={"reason": "satu batal", "expected_version": 2, "items": [
        {"product_id": pid, "quantity": 410}, {"product_id": lain, "quantity": 70, "unit": "yard", "price": 95432, "discount_percent": 9}]})
    assert r.status_code == 200, r.text
    dok["po"] = (await klien.get(f"/api/purchase-orders/{po['id']}", headers=h)).json()
    r = await klien.post(f"/api/purchase-orders/{dok['kontrak']['id']}/call-off", headers=h, json={"items": [{"product_id": pid, "quantity": 55, "unit": "yard"}]})
    assert r.status_code == 200, r.text
    dok["tarikan"] = r.json()
    # kontrak lama terisi harga jual, lalu dipastikan orangnya
    r = await klien.post("/api/purchase-orders/blanket", headers=h, json={"supplier_id": d["sup2"], "warehouse_id": d["transit"],
                         "items": [{"product_id": lain, "contract_qty": 800, "unit": "yard", "contract_price": 95000}]})
    kid = r.json()["id"]
    await db.purchase_orders.update_one({"id": kid}, {"$unset": {"contract_items.0.harga_asal": ""}})
    r = await klien.post(f"/api/purchase-orders/{kid}/contract-prices", headers=h, json={"items": [{"product_id": lain, "contract_price": 71234}]})
    assert r.status_code == 200, r.text
    dok["dipastikan"] = r.json()
    return {"h": h, "d": d, "dok": dok, "pid": pid, **{r: await sesi(await akun(r)) for r in PERAN}}


def _alamat(dok):
    """Semua pembacaan PO: rincian, daftar, papan, jejak, cetak, dan unduhan."""
    from server import app
    semua = []
    for x in dok.values():
        for rute in app.routes:
            p, metode = getattr(rute, "path", ""), getattr(rute, "methods", None) or set()
            if "GET" in metode and re.search(r"\{(po_id|blanket_id)\}", p) and p.count("{") == 1:
                semua.append(re.sub(r"\{\w+\}", x["id"], p))
        nomor = x["po_number"]
        semua += [f"/api/documents/{j}/purchase_order/{x['id']}" for j in ("trace", "refs", "kejadian", "relations")]
        semua += [f"/api/documents/trace/purchase_order/{x['id']}/print?format=html", f"/api/pdf/render/purchase_order/{x['id']}?format=html",
                  f"/api/purchase-orders?q={nomor}", f"/api/purchase-orders?page=1&page_size=20&q={nomor}", f"/api/purchase-orders/blanket?q={nomor}",
                  f"/api/purchase-orders/board?q={nomor}", f"/api/documents/trace-search?q={nomor}", f"/api/wms/tasks?q={nomor}"]
    return list(dict.fromkeys([*semua, "/api/purchase-orders/payables/summary", "/api/purchase-orders/blanket"]))


async def test_tidak_ada_angka_harga_po_yang_terbaca_petugas_gudang(klien, u):
    uang = set().union(*(_uang(x) for x in u["dok"].values()))
    for x in list(u["dok"].values()):
        uang |= _uang((await klien.get(f"/api/purchase-orders/{x['id']}", headers=u["h"])).json())
    assert {"173457", "95432", "91777", "88123", "64321", "71234"} <= uang, sorted(uang)
    bocor, dibuka = [], 0
    for alamat in _alamat(u["dok"]):
        for peran in PERAN:
            r = await klien.get(alamat, headers=u[peran])
            if r.status_code in (403, 404, 405, 400, 410, 422):   # 410 = alamat lama yang sudah ditutup (PP-02)
                continue
            assert r.status_code == 200, (alamat, r.status_code, r.text[:200])
            dibuka += 1
            isi = r.text
            if "json" in r.headers.get("content-type", ""):
                daun = []

                def jalan(o, jejak):
                    if isinstance(o, dict):
                        for k, v in o.items():
                            jalan(v, f"{jejak}.{k}")
                    elif isinstance(o, list):
                        for v in o:
                            jalan(v, f"{jejak}[]")
                    elif o is not None and not isinstance(o, bool):
                        daun.append((jejak, o))
                jalan(json.loads(isi), "")
                bocor += [(alamat.split("?")[0].replace(next((x["id"] for x in u["dok"].values() if x["id"] in alamat), "-"), "{id}"), peran, j, str(v)[:120])
                          for j, v in daun if _angka(v) & uang and not re.search(r"_id$|\.id$", j)]
            elif _angka(re.sub(r"<(style|script).*?</\1>", "", isi, flags=re.S)) & uang:
                bocor.append((alamat, peran, "berkas", sorted(_angka(isi) & uang)[:5]))
    assert dibuka > 20, dibuka
    assert not bocor, "\n".join(sorted({f"{a} {j}: {v}" for a, _p, j, v in bocor}))


async def test_petugas_gudang_tetap_membaca_jumlah_dan_jadwalnya(klien, u):
    po = (await klien.get(f"/api/purchase-orders/{u['dok']['po']['id']}", headers=u["warehouse"])).json()
    it = next(i for i in po["items"] if i["product_id"] == u["pid"])
    assert (it["quantity"], it["unit"]) == (410, "yard") and po["supplier_name"] and po["expected_delivery_date"]
    assert it["over_request"]["reason"] == "dijual per bal"
    ubah = [c for a in po["amendments"] for c in a["changes"]]
    assert next(c for c in ubah if c["field"] == "item_qty")["to"] == 410, "perubahan jumlah tetap terbaca"
    assert {"item_price", "item_add", "item_remove"} <= {c["field"] for c in ubah}


@pytest.mark.parametrize("peran", PERAN)
async def test_unduhan_po_tanpa_angka_harga(klien, u, peran):
    """Baris unduhan daftar PO (isi yang sama dengan berkasnya): uangnya tertutup, atau unduhannya memang tidak dibuka bagi petugas gudang."""
    uang = set().union(*(_uang(x) for x in u["dok"].values()))
    r = await klien.post("/api/export-center/preview", headers=u[peran], json={"dataset": "purchase_orders", "limit": 50})
    assert r.status_code in (200, 403), (r.status_code, r.text[:200])
    if r.status_code == 200:
        assert u["dok"]["po"]["po_number"] in r.text and not _angka(r.text) & uang, r.text[:600]
