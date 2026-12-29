"""PP-07 — setiap ANGKA yang dibaca petugas gudang di pesanan pembelian, retur ke pemasok, penerimaan, dan tagihan harus dikenal.

Kebalikan dari daftar isian uang: daftar itu selalu kalah cepat dari isian baru. Di sini tiap angka yang terbaca harus terdaftar sebagai BUKAN uang
(`nominal_registry.ANGKA_BUKAN_UANG`: jumlah, panjang, roll, hari, persen, urutan), selain itu MERAH: samarkan, atau daftarkan bila memang bukan uang."""
import re

import pytest

from core_utils import now_iso
from g4fix_kontrabon_bantu import siapkan, usaha_lunas_dengan_nota
from pembantu_bsk import baris_grn_tiruan, grn_po
from pembantu_pp07 import barang, dunia, po_lama, uid
from test_GB_PP07_gudang_tanpa_harga import PERAN, _alamat, u  # noqa: F401 — kontrak, permintaan, tarikan, dan revisi berharga
from test_PK28_gr_ir import bahan, buat_po, retur, tagih, terima, tutup_kurang  # noqa: F401

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
KELUARGA = ("/api/purchase-orders", "/api/purchase-returns", "/api/goods-receipts", "/api/inbound", "/api/vendor-bills", "/api/contra-bons", "/api/wms/tasks",
            "/api/returns/chain", "/api/po-variance-tasks", "/api/suppliers/{supplier_id}")


async def _roll(db, d, pid, panjang=40, **isi):
    rid = uid("roll")
    await db.inventory_rolls.insert_one({"id": rid, "roll_no": rid[-8:], "product_id": pid, "owner_entity_id": KSC, "warehouse_id": d["simpan"], "status": "available",
                                         "length_initial": panjang, "length_remaining": panjang, "length_reserved": 0, "unit": "yard", "grade": "A", "supplier_id": d["sup"],
                                         "created_at": now_iso(), **isi})
    return rid


async def _ok(r):
    assert r.status_code == 200, r.text[:400]
    return r.json()


@pytest.fixture(scope="module")
async def angka(klien, kepala_admin, db, bahan, u):  # noqa: F811
    """Dokumen yang isiannya terisi semua: PO ditutup dengan selisih ke dua arah, retur yang sudah dibukukan, dan penerimaan berselisih."""
    h, d = kepala_admin, await dunia(db)
    out = {k: [] for k in ("po", "retur", "grn", "tugas", "faktur", "pemasok", "kontrabon")}
    # ditutup: tagihan dan pembayarannya melebihi yang diterima, ada returnya
    lebih = await buat_po(db, bahan, ppn=True, diskon_baris=5, diskon_kepala=2)
    out["tugas"].append(await terima(klien, h, db, bahan, lebih, 60))
    f = await _ok(await tagih(klien, bahan, lebih, 60, 13_000, setujui=h))
    out["retur"].append(await retur(klien, bahan, lebih, 7, 9_500, setujui=h))
    await db.vendor_bills.update_one({"id": f["id"]}, {"$set": {"amount_paid": f["grand_total"], "status": "paid"}})
    await db.purchase_orders.update_one({"id": lebih["id"]}, {"$set": {"amount_paid": 77_777, "dp_amount": 33_333}})
    await tutup_kurang(klien, h, lebih)
    # ditutup: barang diterima belum ditagih
    kurang = await buat_po(db, bahan, ppn=True)
    out["tugas"].append(await terima(klien, h, db, bahan, kurang, 50))
    await tutup_kurang(klien, h, kurang)
    s = (await db.purchase_orders.find_one({"id": lebih["id"]}))["close_settlement"], (await db.purchase_orders.find_one({"id": kurang["id"]}))["close_settlement"]
    assert s[0]["over_billed"] > 0 and s[0]["over_paid"] > 0 and s[0]["paid_total"] > 0 and s[1]["unbilled_received"] > 0, s
    out["po"] += [lebih["id"], kurang["id"]]
    out["faktur"].append(f["id"])
    # retur roll tanpa biaya dan berbiaya lain dari harga notanya, dibukukan; satu lagi dibatalkan sesudahnya
    pid = await barang(db)
    await po_lama(db, d, pid, harga=50_000, unit="yard")
    for biaya, batal in ((None, False), (38_765, False), (61_234, True)):
        rid = await _roll(db, d, pid, **({"unit_cost": biaya} if biaya else {}))
        x = await _ok(await klien.post("/api/purchase-returns", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"], "entity_id": KSC, "reason": "cacat", "submit_now": True,
                      "items": [{"product_id": pid, "quantity": 0, "unit": "yard", "reason": "cacat", "roll_ids": [rid], "price": 42_000}]}))
        await _ok(await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=h, json={}))
        if batal:
            await _ok(await klien.post(f"/api/purchase-returns/{x['id']}/reverse", headers=h, json={"notes": "salah barang"}))
        elif biaya is None:
            assert (await db.purchase_returns.find_one({"id": x["id"]}))["book_value_diff"], "selisih nilai buku harus terisi"
        out["retur"].append(x["id"])
    # menunggu harga, lalu diisi dan diganti; satu lagi tetap menunggu; satu lewat pemasok sampai diterima sebagian
    lain = await barang(db)
    for isi in ((), (31_111, 32_222)):
        x = await _ok(await klien.post("/api/purchase-returns", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"], "entity_id": KSC, "reason": "cacat", "submit_now": True,
                      "items": [{"product_id": lain, "quantity": 0, "unit": "yard", "reason": "cacat", "roll_ids": [await _roll(db, d, lain)]}]}))
        for p in isi:
            await _ok(await klien.post(f"/api/purchase-returns/{x['id']}/price", headers=h, json={"prices": [{"line": 0, "price": p}]}))
        out["retur"].append(x["id"])
    r = [await _roll(db, d, pid, 30, unit_cost=48_765) for _ in "12"]
    x = await _ok(await klien.post("/api/purchase-returns", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"], "entity_id": KSC, "reason": "cacat", "submit_now": True, "supplier_flow": True,
                  "items": [{"product_id": pid, "quantity": 0, "unit": "yard", "reason": "cacat", "roll_ids": r}]}))
    await _ok(await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=h, json={}))
    await _ok(await klien.post(f"/api/purchase-returns/{x['id']}/ship-to-supplier", headers=h, json={"ship_method": "expedition", "carrier": "Ekspedisi", "tracking_no": "R-1"}))
    await _ok(await klien.post(f"/api/purchase-returns/{x['id']}/supplier-accept", headers=h, json={"outcome": "ap_credit", "rejected_rolls": [{"roll_id": r[0], "reason": "masih bagus"}]}))
    out["retur"].append(x["id"])
    # penerimaan yang jumlahnya berselisih, dengan PO dan tugasnya
    g = await grn_po(klien, h, db, KSC, [(40.0, "A"), (33.5, "B")], harga=27_777)
    out["grn"].append(g["grn"]["id"])
    out["po"].append(g["po"]["id"])
    out["tugas"].append(g["task_id"])
    # penerimaan lain: ditutup sampai stoknya terbit, dan dibatalkan
    for tutup in (True, False):
        x = await grn_po(klien, h, db, KSC, [(25.0, "A")], harga=26_666)
        v = {"expected_version": (await db.goods_receipts.find_one({"id": x["grn"]["id"]}))["version"]}
        if not tutup:
            v = {"expected_version": (await _ok(await klien.post(f"/api/goods-receipts/{x['grn']['id']}/reopen-count", headers=h, json={**v, "reason": "hitung ulang"})))["version"]}
        with baris_grn_tiruan():
            await _ok(await klien.post(f"/api/goods-receipts/{x['grn']['id']}/{'close' if tutup else 'cancel'}", headers=h, json={**v, **({} if tutup else {"reason": "salah surat jalan"})}))
        out["grn"].append(x["grn"]["id"])
        out["po"].append(x["po"]["id"])
        out["tugas"].append(x["task_id"])
    # ditolak saat diperiksa, dikembalikan ke pemasok, dan disetujui
    tolak = await buat_po(db, bahan, ppn=True)
    tid = uid("tsk")
    await db.wms_tasks.insert_one({"id": tid, "flow_type": "inbound", "source_type": "purchase_order", "status": "qc_pending", "po_id": tolak["id"], "po_number": tolak["po_number"], "product_id": bahan["pid"],
                                   "warehouse_id": bahan["wid"], "entity_id": KSC, "expected_qty": 100, "received_qty": 100, "unit": "meter", "qc_plan": {"mode": "none"}, "created_at": now_iso()})
    await _roll(db, {"simpan": bahan["wid"], "sup": bahan["sid"]}, bahan["pid"], 100, status="quarantine", qc_task_id=tid, po_id=tolak["id"], unit="meter", unit_cost=10_123)
    await _ok(await klien.post(f"/api/inbound/tasks/{tid}/qc-decision", headers=h, json={"accept_qty": 0, "reject_qty": 100, "reject_disposition": "return", "reason": "Warna belang",
                               "return_remedy": "bill_cut", "return_remedy_reason": "dipotong saja tagihannya"}))
    x = await db.purchase_returns.find_one({"po_id": tolak["id"]})
    await _ok(await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=h, json={}))
    out["retur"].append(x["id"])
    out["po"].append(tolak["id"])
    out["tugas"].append(tid)
    # kontrabon yang dipotong nota debit dan sudah dibayar
    cb, sup, bid, rid = await usaha_lunas_dengan_nota(klien, db, (await siapkan(klien, db, h, "PP07"))["h"])
    out["kontrabon"].append(cb["id"])
    out["faktur"].append(bid)
    out["retur"].append(rid)
    out["pemasok"].append(sup)
    out["pemasok"] += [bahan["sid"], d["sup"], g["po"]["supplier_id"]]
    out["po"] += [x["id"] for x in u["dok"].values()]
    return out


ISIAN = {"po_id": "po", "blanket_id": "po", "return_id": "retur", "doc_id": "retur", "grn_id": "grn", "task_id": "tugas", "bill_id": "faktur", "supplier_id": "pemasok", "cb_id": "kontrabon"}


def alamat_baca(angka):  # noqa: F811
    """Semua rute baca keluarga dokumen ini, dari daftar rute aplikasinya: rute baru ikut tersapu sendiri."""
    from server import app
    out = []
    for rute in app.routes:
        p, metode = getattr(rute, "path", ""), getattr(rute, "methods", None) or set()
        if "GET" not in metode or not p.startswith(KELUARGA):
            continue
        isian = re.findall(r"\{(\w+)\}", p)
        if len(isian) > 1 or (isian and isian[0] not in ISIAN):
            continue
        if not isian:
            out.append((p, p))
        else:
            out += [(p, p.replace("{%s}" % isian[0], i)) for i in angka[ISIAN[isian[0]]]]
    daftar = [("/api/purchase-orders", f"/api/purchase-orders?page=1&page_size=50&q={x}") for x in ("PK28", "BSK")]
    return [*out, *daftar, ("/api/purchase-returns", "/api/purchase-returns?page=1&page_size=100"), ("/api/goods-receipts", "/api/goods-receipts?page=1&page_size=50"),
            *((f"/api/documents/{j}", f"/api/documents/{j}/{jenis}/{i}") for j in ("trace", "refs", "kejadian", "relations")
              for jenis, k in (("purchase_order", "po"), ("purchase_return", "retur"), ("grn", "grn")) for i in angka[k][:4])]


def daun(o, jejak=""):
    if isinstance(o, dict):
        ubah = o.get("field") if isinstance(o.get("field"), str) and "to" in o else ""   # riwayat perubahan: artinya di isian yang berubah
        for k, v in o.items():
            yield from daun(v, f"{jejak}.{k}[{ubah}]" if ubah and k in ("from", "to") else f"{jejak}.{k}")
    elif isinstance(o, list):
        for v in o:
            yield from daun(v, jejak)
    elif isinstance(o, (int, float)) and not isinstance(o, bool):
        yield jejak, o


async def test_setiap_angka_yang_dibaca_petugas_gudang_dikenal(klien, akun, sesi, angka):  # noqa: F811
    from services import nominal
    asing, dibuka, angka_dibaca = {}, {}, 0
    for peran in PERAN:
        h = await sesi(await akun(peran))
        for rute, alamat in alamat_baca(angka):
            r = await klien.get(alamat, headers=h)
            assert r.status_code < 500, (alamat, r.text[:200])
            if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
                continue
            dibuka[rute] = dibuka.get(rute, 0) + 1
            for jejak, v in daun(r.json()):
                angka_dibaca += 1
                if not nominal.angka_bukan_uang(jejak, rute):
                    asing.setdefault(f"{rute} {jejak}", v)
    assert {"/api/purchase-orders/{po_id}", "/api/purchase-orders/{po_id}/close-settlement", "/api/purchase-returns/{return_id}", "/api/goods-receipts/{grn_id}"} <= set(dibuka), sorted(dibuka)
    assert angka_dibaca > 500, angka_dibaca
    assert not asing, "Angka yang belum dikenal terbaca petugas gudang (samarkan, atau daftarkan di ANGKA_BUKAN_UANG):\n" + "\n".join(f"{k} = {v}" for k, v in sorted(asing.items()))
