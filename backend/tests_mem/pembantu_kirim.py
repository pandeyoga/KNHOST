"""G4-A — dunia uji rencana kirim: tiga artikel, toko dengan dua alamat, tempat ambil, sales, gudang, dan logistik.

Pesanan lewat `POST /api/sales-orders` → verifikasi → setujui → konfirmasi; ambil lewat `scan-pick`. FIXTURE: pelanggan,
barang, gudang, roll."""
from __future__ import annotations

import datetime as dt
import itertools
import uuid
from typing import Any, Dict, Iterable, List, Optional

from core_utils import now_iso

KSC, KANDA = "ent_ksc", "ent_kanda"
_n = itertools.count(1)


def uid(awal: str) -> str:
    return f"{awal}_g4a_{uuid.uuid4().hex[:8]}"


def hari(n: int) -> str:
    from services.book_date import tanggal_buku
    return (dt.date.fromisoformat(tanggal_buku()) + dt.timedelta(days=n)).isoformat()


async def buat_dunia(db, akun, sesi, kepala_admin, *, gerbang: bool = True) -> Dict[str, Any]:
    """`gerbang` = gudangnya bergerbang dan mengirim langsung, seperti Soreang: surat jalannya terbit dulu (`terbit_truk`, `kirim_muatan`), truknya
    berangkat kemudian (`/berangkat`). False = satu tekan: surat jalannya berlaku saat truknya berangkat."""
    from tests_mem.pembantu_plg import pelanggan
    pt = (KSC, KANDA)
    sales, sales2 = await akun("sales", entitas=pt), await akun("sales", entitas=pt)
    gdg = await akun("warehouse", entitas=pt)
    situs, wid = uid("site"), uid("wh")
    await db.warehouse_sites.insert_one({"id": situs, "name": "Gudang Kopo", "city": "Bandung", "is_active": True})
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Kopo A", "entity_id": KSC, "city": "Bandung", "site_id": situs,
                                    "is_active": True, "created_at": now_iso(), **({"gate_config": {"has_gate": True, "confirm_mode": "gate", "pairs": [
                                        {"name": "Pintu 1", "in_device_id": "", "out_device_id": f"dev_{wid}", "layout": "terpisah"}]}} if gerbang else {})})
    toko = {}
    for ent in pt:
        cus = await pelanggan(db, nama=f"Toko Sinar {ent}", ent=ent, sales_id=sales["id"], npwp="82.613.905.4-441.000")
        a2 = uid("adr")
        await db.customers.update_one({"id": cus["id"]}, {"$push": {"addresses": {
            "id": a2, "label": "Gudang Cimahi", "recipient_name": "Pak Dadang", "phone": "6281200000009",
            "address": "Jl. Cimahi No. 9", "city": "Cimahi"}}})
        toko[ent] = {"id": cus["id"], "a": cus["addresses"][0]["id"], "b": a2}
    sopir, h_sopir = await akun("driver", entitas=(KSC,)), None
    h_sopir = await sesi(sopir)
    log = await akun("warehouse_admin", entitas=pt)
    log2 = await akun("warehouse_admin", entitas=pt)
    mobil = []
    for i, plat in enumerate(("D 1234 AA", "D 5678 BB")):
        mobil.append(uid("vhc"))
        await db.fleet_vehicles.insert_one({"id": mobil[-1], "entity_id": KSC, "plate": f"{plat}{uuid.uuid4().hex[:3].upper()}",
                                            "type": "truck", "name": f"Truk {i + 1}", "status": "available", "created_at": now_iso()})
    return {"sopir": sopir, "h_sopir": h_sopir, "h_log": await sesi(log), "log": log, "h_log2": await sesi(log2), "mobil": mobil,
            "wid": wid, "situs": situs, "toko": toko, "sales": sales, "h_sales": await sesi(sales),
            "h_sales2": await sesi(sales2), "h_gdg": await sesi(gdg), "gdg": gdg, "adm": kepala_admin}


async def barang(db, d: Dict[str, Any], nama: str, *, ent: str = KSC, rol: Iterable[float] = (50, 50), harga: float = 10000,
                 lot: str = "") -> str:
    pid = uid("prd")
    await db.products.insert_one({"id": pid, "sku": pid.upper()[-12:], "name": nama, "price": harga, "base_unit": "meter",
                                  "status": "active", "lifecycle": "produksi", "category": "uji", "is_active": True})
    lot = lot or f"L-{next(_n)}"
    for m in rol:
        rid, tag = uid("roll"), uid("tag")
        await db.rfid_tags.insert_one({"id": tag, "epc": uuid.uuid4().hex[:24].upper(), "status": "active", "roll_id": rid,
                                       "owner_entity_id": ent})
        await db.inventory_rolls.insert_one({
            "id": rid, "roll_no": f"R-G4A-{next(_n)}", "product_id": pid, "owner_entity_id": ent, "rfid_tag_id": tag,
            "warehouse_id": d["wid"], "status": "available", "active_movement": None, "length_remaining": float(m),
            "length_initial": float(m), "length": float(m), "unit": "meter", "lot": lot, "unit_cost": 4000,
            "grade": "A", "created_at": now_iso()})
    return pid


async def so_kini(db, oid: str) -> Dict[str, Any]:
    return await db.sales_orders.find_one({"id": oid}, {"_id": 0})


async def buat(klien, d, items: List[tuple], *, ent: str = KSC, rencana=None, **kw):
    """POST pesanan mentah (jawaban HTTP). `items` = [(barang, jumlah)]."""
    t = d["toko"][ent]
    body = {"customer_id": t["id"], "shipping_address_id": t["a"], "entity_id": ent, "payment_term_code": "NET30",
            "items": [{"product_id": p, "quantity": q, "unit": "meter"} for p, q in items], **kw}
    if rencana is not None:
        body["rencana_kirim"] = rencana
    return await klien.post("/api/sales-orders", headers=d["h_sales"], json=body)


async def konfirmasi(klien, d, oid: str) -> None:
    for langkah, isi in (("review-release", {"note": "uji", "hold": True}), ("approve", None), ("review-release", {})):
        r = await klien.post(f"/api/sales-orders/{oid}/{langkah}", headers=d["adm"], **({"json": isi} if isi is not None else {}))
        assert r.status_code == 200, (langkah, r.text)


async def pesan(klien, db, d, items: List[tuple], *, rencana=None, jadi: bool = True, **kw) -> Dict[str, Any]:
    r = await buat(klien, d, items, rencana=rencana, **kw)
    assert r.status_code == 200, r.text
    if jadi:
        await konfirmasi(klien, d, r.json()["id"])
    return await so_kini(db, r.json()["id"])


def abc(d, a: str, b: str, c: str, ent: str = KSC) -> List[Dict[str, Any]]:
    """Contoh pemilik: A 50 ke alamat A tanggal A kurir A; B 50 ke alamat B tanggal B kurir B; C diambil sendiri."""
    t = d["toko"][ent]
    return [{"baris": [{"line_id": a, "qty": 50}], "cara": "kirim", "address_id": t["a"], "tanggal": hari(1),
             "kurir": {"jenis": "armada"}},
            {"baris": [{"line_id": b, "qty": 50}], "cara": "kirim", "address_id": t["b"], "tanggal": hari(3),
             "kurir": {"jenis": "kurir_pelanggan"}},
            {"baris": [{"line_id": c, "qty": 50}], "cara": "ambil", "lokasi_ambil": d["situs"], "tanggal": hari(0)}]


async def tugas(db, oid: str) -> List[Dict[str, Any]]:
    return [t async for t in db.wms_tasks.find({"order_id": oid, "flow_type": "outbound", "status": {"$ne": "cancelled"}},
                                               {"_id": 0}).sort([("created_at", 1)])]


async def ambil_semua(klien, db, d, oid: str, *, rencana_id: str = "", rencana=None) -> None:
    """Gudang memindai semua roll milik tugas pesanan ini (atau satu kirimannya)."""
    so = await so_kini(db, oid)
    per = {a["id"]: a for a in so["allocations"]}
    for t in await tugas(db, oid):
        if rencana_id and t.get("rencana_id") != rencana_id:
            continue
        for e in per[t["allocation_id"]]["rolls"]:
            r = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"],
                                 params={"roll_id": e["roll_id"]})
            assert r.status_code == 200, r.text


# ── logistik ────────────────────────────────────────────────────────────────────────────────────────────────────────
PNG = b"\x89PNG\r\n\x1a\n" + b"foto uji"


async def rencana(klien, d, oid: str) -> Dict[str, Any]:
    r = await klien.get(f"/api/sales-orders/{oid}/rencana-kirim", headers=d["h_log"])
    assert r.status_code == 200, r.text
    return r.json()


def armada(d, i: int = 0, **kw) -> Dict[str, Any]:
    return {"mode": "own_fleet", "vehicle_id": d["mobil"][i], "driver_user_id": d["sopir"]["id"], "tanggal": hari(1),
            "alasan": "Ikut jadwal truk", **kw}


async def perjalanan(klien, d, isi: Dict[str, Any], muatan: List[Dict[str, Any]], *, pid: str = "", status: int = 200) -> Dict[str, Any]:
    r = await getattr(klien, "put" if pid else "post")("/api/logistics/perjalanan" + (f"/{pid}" if pid else ""), headers=d["h_log"],
                                                       json={**isi, "muatan": muatan})
    assert r.status_code == status, r.text
    return r.json()


# ── PP-03: satu truk, satu daftar roll ──────────────────────────────────────────────────────────────────────────────
async def layar_muat(klien, d, oid: str, *, rid: str = "", pj: str = "", wid: str = "", h=None) -> Dict[str, Any]:
    """Yang dilihat petugas di layar Muat: truknya, daftar rollnya, dan hasil ceknya."""
    r = await klien.get(f"/api/outbound/so/{oid}/loading-check", headers=h or d["h_gdg"],
                        params={"warehouse_id": wid or d["wid"], "rencana_id": rid, "perjalanan_id": pj})
    assert r.status_code == 200, r.text
    return r.json()


async def kiriman(klien, d, oid: str) -> List[Dict[str, Any]]:
    return (await rencana(klien, d, oid))["rencana"]


class Jawaban:
    """Jawaban Berangkat/Serahkan beserta surat jalan yang baru berlaku: `json()` = {shipment_no, lines, qty, shipments, perjalanan, belum}."""

    def __init__(self, r, isi=None):
        self.r, self.isi, self.status_code, self.text = r, isi, r.status_code, r.text

    def json(self):
        return self.isi if self.isi is not None else self.r.json()


async def susun_truk(klien, d, oid: str, r: Dict[str, Any], *, status: int = 200, **kw) -> Dict[str, Any]:
    """Pengiriman untuk satu kiriman; kendaraan dan sopirnya truk uji kecuali disebut."""
    baris, roll = kw.pop("baris", None), kw.pop("roll_ids", None)
    tgl = r.get("tanggal") if (r.get("tanggal") or "") >= hari(0) else hari(0)
    eks = r.get("kurir") or {}
    angkut = {"mode": "expedition", "ekspedisi_id": eks.get("ekspedisi_id"), "service_level": eks.get("layanan") or ""} if eks.get("jenis") == "ekspedisi" else {
        "mode": "diambil"} if r.get("cara") == "ambil" or eks.get("jenis") == "kurir_pelanggan" else {"mode": "own_fleet", "vehicle_plate": f"D {next(_n) + 1000} UJ", "driver_name": f"Pak Uji {next(_n)}"}
    return await perjalanan(klien, d, {**angkut, "tanggal": tgl, "alasan": "Ikut jadwal truk", "warehouse_id": d["wid"], **kw}, [
        {"order_id": oid, "rencana_id": r["id"], "versi": r["versi"], **({"baris": baris} if baris else {}), **({"roll_ids": roll} if roll is not None else {})}], status=status)


async def siap_dimuat(klien, d, oid: str, *, h=None) -> List[Dict[str, Any]]:
    """Baris Siap dimuat pesanan ini, dari semua tempat muat."""
    r = await klien.get("/api/logistics/siap-dimuat", headers=h or d["h_log"])
    assert r.status_code == 200, r.text
    return [{**k, "tempat": t["warehouse_id"]} for t in r.json()["tempat"] for k in t["kiriman"] if k["order_id"] == oid and not k["surat_lama"]]


def _sejatah(rolls: List[Dict[str, Any]], jatah: Dict[str, float]) -> List[str]:
    """Roll utuh yang pas dengan jumlah tiap barang di truk ini; tanpa jatah = semuanya."""
    ids, sisa = [], dict(jatah)
    for x in sorted(rolls, key=lambda x: -x["panjang"]):
        if not jatah or sisa.get(x["product_id"], 0) >= x["panjang"] - 0.01:
            sisa[x["product_id"]] = sisa.get(x["product_id"], 0) - x["panjang"]
            ids.append(x["roll_id"])
    return ids


async def isi_pengiriman(klien, d, pid: str, *, roll: Optional[Dict[str, List[str]]] = None, h=None, tambah: bool = False, tempat: str = ""):
    """Buat pengiriman pada truk yang sudah direncanakan: barang yang siap dimuat dipilihkan rollnya, jadi suratnya bernomor. `roll` = {id
    pesanan: roll}; tanpa itu roll yang siap, sebanyak jatah truknya. `tambah` = yang sudah dipilih, ditambah semua yang siap. `tempat` = tempat muatnya bila bukan gudang kiriman pertama. Kiriman yang belum siap tidak
    menyebut rollnya, seperti layarnya. → jawaban mentah."""
    from db import db
    from services import perjalanan_service as ps
    p = await ps.ambil(pid)
    muatan, tempat = [], tempat or p.get("warehouse_id") or ""
    for m in p["muatan"]:
        punya = [x["roll_id"] for isi in (m.get("roll") or {}).values() for x in isi]
        k = next((k for k in await siap_dimuat(klien, d, m["order_id"]) if k["rencana_id"] == m["rencana_id"] and (not tempat or k["tempat"] == tempat)), None)
        tempat = tempat or (k or {}).get("tempat", "")
        ids = (roll or {}).get(m["order_id"])
        if ids is None:
            so = await so_kini(db, m["order_id"])
            per = {x.get("id") or x["product_id"]: x["product_id"] for x in so["items"]}
            jatah: Dict[str, float] = {}
            for b in m.get("baris") or []:
                jatah[per.get(b["line_id"], b["line_id"])] = jatah.get(per.get(b["line_id"], b["line_id"]), 0.0) + float(b["qty"])
            if tambah and punya:
                milik = {x["id"] async for x in db.inventory_rolls.find({"id": {"$in": punya}, "reserved_ref.id": m["order_id"]}, {"_id": 0, "id": 1})}
                ids = [*(i for i in punya if i in milik), *(x["roll_id"] for x in (k["rolls"] if k else []))]
            else:
                ids = punya or _sejatah(k["rolls"] if k else [], jatah)
        r = next(x for x in await kiriman(klien, d, m["order_id"]) if x["id"] == m["rencana_id"])
        muatan.append({"id": m["id"], "order_id": m["order_id"], "rencana_id": m["rencana_id"], "versi": r["versi"], **({"roll_ids": ids} if ids or k else {}),
                       **({"surat_lama": m["surat_lama"]["shipment_no"]} if m.get("surat_lama") else {})})
    n = next(_n)
    truk = {"mode": p["mode"], "vehicle_id": p.get("vehicle_id") or "", "vehicle_plate": p.get("vehicle_plate") or f"D {n + 1000} UJ", "driver_user_id": p.get("driver_user_id") or "",
            "driver_name": p.get("driver_name") or f"Pak Uji {n}", "ekspedisi_id": p.get("ekspedisi_id") or "", "service_level": p.get("service_level") or "", "tracking_no": p.get("tracking_no") or ""}
    r = await klien.put(f"/api/logistics/perjalanan/{pid}", headers=h or d["h_log"], json={**truk, "versi": p["versi"], "tanggal": p["tanggal"], "alasan": "Ikut jadwal truk", "warehouse_id": tempat or d["wid"], "muatan": muatan})
    if r.status_code == 200 and not r.json()["photos"]:
        await db.perjalanan_kirim.update_one({"id": pid}, {"$set": {"photos": [{"id": "f1", "kind": "load", "filename": "muat.jpg", "at": now_iso(), "by": "uji", "path": "x"}]}})
    return r


async def isi_sesuai_jatah(klien, d, pid: str, *, h=None) -> None:
    r = await isi_pengiriman(klien, d, pid, h=h)
    assert r.status_code == 200, r.text


async def berangkatkan(klien, d, pid: str, *, h=None, setuju_kurang: bool = True, roll_ids: Optional[List[str]] = None, terbit: bool = False) -> Jawaban:
    """Tekan tombol utamanya: Berangkat, Diserahkan ke kurir, atau Serahkan dengan kode. `terbit` = berhenti sesudah surat jalannya berlaku, bila
    gudangnya bergerbang dan mengirim langsung."""
    from db import db
    p, h = await db.perjalanan_kirim.find_one({"id": pid}, {"_id": 0}), h or d["h_log"]
    lama = {s["id"] async for s in db.shipments.find({"perjalanan_id": pid}, {"_id": 0, "id": 1})}
    from services import jalur_kirim
    if terbit and p.get("warehouse_id") and (await jalur_kirim.satu(p["warehouse_id"]))["lewat_gerbang"]:
        r = await klien.post(f"/api/logistics/perjalanan/{pid}/{'serahkan' if p['mode'] == 'diambil' else 'berangkat'}", headers=h, json={"tahap": "surat_jalan", "roll_ids": roll_ids})
    elif p["mode"] == "diambil":
        r = await klien.post(f"/api/logistics/perjalanan/{pid}/serahkan", headers=h, json={"kode": p["kode_ambil"], "nama_pengambil": "Pak Joko"})
    else:
        r = await klien.post(f"/api/logistics/perjalanan/{pid}/berangkat", headers=h, json={"tahap": "berangkat", "setuju_kurang": setuju_kurang, "roll_ids": roll_ids})
    if r.status_code != 200:
        return Jawaban(r)
    s = [x async for x in db.shipments.find({"perjalanan_id": pid, "id": {"$nin": list(lama)}, "status": {"$ne": "cancelled"}}, {"_id": 0})]
    return Jawaban(r, {"shipment_no": s[0]["shipment_no"] if s else "", "lines": len(s), "qty": round(sum(x["qty"] for x in s), 2), "shipments": s, "perjalanan": r.json(), "belum": [],
                       "terbit": [{"shipment_no": no, "order_id": x["order_id"], "rencana_id": x.get("rencana_id") or "", "warehouse_id": x["warehouse_id"], "shipment_ids": [y["id"] for y in s if y["shipment_no"] == no],
                                   "lines": sum(1 for y in s if y["shipment_no"] == no), "qty": round(sum(y["qty"] for y in s if y["shipment_no"] == no), 2)}
                                  for no, x in {x["shipment_no"]: x for x in s}.items()]})


async def sampai_berangkat(klien, d, oid: str, **kw) -> Jawaban:
    """Kirim sampai berangkat: Buat pengiriman untuk barang pesanan ini yang sudah di tempat muatnya, surat jalannya berlaku, dan truknya jalan (atau
    barangnya diserahkan dengan kode). Pakai ini bila yang diuji akibatnya: stok, jurnal, tagihan, dan status."""
    r = await kirim_muatan(klien, d, oid, **kw)
    if r.status_code != 200 or r.json()["perjalanan"]["status"] != "disusun":
        return r
    awal = r.json()
    r = await berangkatkan(klien, d, awal["perjalanan"]["id"], h=kw.get("h"))
    return r if r.status_code != 200 else Jawaban(r.r, {**awal, "perjalanan": r.json()["perjalanan"]})


async def pengiriman_lama(ids: List[str], pt: str = KSC, **isi) -> Dict[str, Any]:
    """FIXTURE: pengiriman untuk surat jalan versi lama (`surat_lama`), dari sebelum pintu "Buat pengiriman" ditutup. Mesinnya sama."""
    from services import logistics_service as lg
    return await lg.create_delivery({"shipment_ids": ids, "mode": "own_fleet", **isi}, {"id": "u_uji", "name": "Uji"}, pt)


async def kirim_muatan(klien, d, oid: str, *, rid: str = "", pj: str = "", wid: str = "", roll_ids=None, h=None, izin: bool = False):
    """Satu kiriman yang barangnya sudah di tempat muatnya: Buat pengiriman, lalu Berangkat (atau Serahkan). `pj` = pengiriman yang sudah
    direncanakan; ditekan lagi memakai pengirimannya yang belum berangkat. → `Jawaban`, atau jawaban mentah yang menolaknya."""
    from db import db
    h, ks, lagi = h or d["h_log"], await kiriman(klien, d, oid), False
    if not pj:
        k = next((k for k in await siap_dimuat(klien, d, oid) if (not rid or k["rencana_id"] == rid) and (not wid or k["tempat"] == wid)), None)
        r = next(x for x in ks if x["id"] == (rid or (k or {}).get("rencana_id") or ks[0]["id"]))
        ada = await db.perjalanan_kirim.find({"status": "disusun", "muatan": {"$elemMatch": {"order_id": oid, "rencana_id": r["id"]}}, **({"warehouse_id": wid} if wid else {})}, {"_id": 0, "id": 1}).to_list(None)
        terbit = await db.shipments.distinct("perjalanan_id", {"order_id": oid, "status": {"$ne": "cancelled"}})
        pj = next((x["id"] for x in ada if x["id"] not in terbit), "")
        lagi = bool(pj)
        pj = pj or (await susun_truk(klien, d, oid, r, **({"warehouse_id": k["tempat"]} if k else {"warehouse_id": wid} if wid else {})))["id"]
    x = await isi_pengiriman(klien, d, pj, roll={oid: roll_ids} if roll_ids is not None else None, tambah=lagi)
    if izin and x.status_code == 200:      # roll tanpa tag: izin kirim untuk muatan ini saja
        for w, ids in ((w, [y["roll_id"] for y in isi]) for m in (await db.perjalanan_kirim.find_one({"id": pj}))["muatan"] for w, isi in (m.get("roll") or {}).items()):
            z = await klien.post(f"/api/outbound/so/{oid}/loading-check/override", headers=h, json={"warehouse_id": w, "rencana_id": rid, "perjalanan_id": pj, "roll_ids": ids, "reason": "Dicek satu per satu, belum bertag"})
            assert z.status_code == 200, z.text
    return Jawaban(x) if x.status_code != 200 else await berangkatkan(klien, d, pj, h=h, terbit=True)


async def kirim_semua(klien, d, oid: str, *, wid: str = "", h=None) -> List[Any]:
    """Semua kiriman pesanan ini yang barangnya sudah di tempat muatnya, satu per satu."""
    return [await kirim_muatan(klien, d, oid, rid=k["rencana_id"], wid=k["tempat"], h=h) for k in await siap_dimuat(klien, d, oid) if not wid or k["tempat"] == wid]


async def terbit_truk(klien, d, pid: str, *, h=None, status: Optional[int] = 200):
    """Isi truk yang sudah direncanakan dengan barang yang siap, lalu berlakukan surat jalannya. `status` None = jawaban mentah."""
    r = await isi_pengiriman(klien, d, pid)
    r = Jawaban(r) if r.status_code != 200 else await berangkatkan(klien, d, pid, h=h, terbit=True)
    assert status is None or r.status_code == status, r.text
    return r


async def pilih_roll(klien, d, oid: str, pj: str, *, rid: str = "", wid: str = "", h=None, status: int = 200, **kw) -> Dict[str, Any]:
    r = await klien.post(f"/api/outbound/so/{oid}/loading-check/rolls", headers=h or d["h_gdg"], json={
        "warehouse_id": wid or d["wid"], "rencana_id": rid, "perjalanan_id": pj, **kw})
    assert r.status_code == status, r.text
    return r.json()


async def surat_lama(klien, d, oid: str, *, wid: str = "", izin: bool = False) -> Dict[str, Any]:
    """FIXTURE: surat jalan versi lama, terbit sebelum ada pengirimannya. Dibuat dengan mesin yang sama, lalu tautan pengirimannya dilepas."""
    from db import db
    x = await kirim_muatan(klien, d, oid, wid=wid, izin=izin)
    assert x.status_code == 200, x.text
    x = x.json()
    pj = x["shipments"][0]["perjalanan_id"]
    await db.shipments.update_many({"perjalanan_id": pj}, {"$unset": {"perjalanan_id": "", "logistics_id": "", "logistics_status": "", "delivery_id": ""}})
    await db.logistics_deliveries.delete_many({"perjalanan_id": pj})
    await db.perjalanan_kirim.delete_one({"id": pj})
    return {**x, "shipments": [s async for s in db.shipments.find({"id": {"$in": [s["id"] for s in x["shipments"]]}}, {"_id": 0})]}


async def muat_truk(klien, d, oid: str, isi: Dict[str, List[float]], *, rid: str = "", wid: str = "", h=None) -> None:
    """Gudang memilih roll tiap truk menurut panjangnya: `isi` = {id perjalanan: [panjang roll, …]}."""
    for pj, panjang in isi.items():
        lihat = await layar_muat(klien, d, oid, rid=rid, pj=pj, wid=wid, h=h)
        calon = [*lihat["rolls"], *lihat["calon"]]
        ids = []
        for p in panjang:
            x = next(c for c in calon if float(c["panjang"]) == float(p) and c["id"] not in ids)
            ids.append(x["id"])
        await pilih_roll(klien, d, oid, pj, rid=rid, wid=wid, h=h, tambah=ids)


async def sj(db, oid: str, *, hidup: bool = True) -> List[Dict[str, Any]]:
    return [s async for s in db.shipments.find({"order_id": oid, **({"status": {"$ne": "cancelled"}} if hidup else {})}, {"_id": 0}).sort(
        [("created_at", 1), ("shipment_no", 1)])]


# ── ongkir ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def atur(kunci, nilai, *, semua_pt=False):
    from services import config_resolver as resolver
    ruang = {"scope_type": "global"} if semua_pt else {"scope_type": "entity", "scope_id": KSC}
    await resolver.set_value(kunci, nilai, **ruang, actor="uji", reason="uji G4-A")


async def kirim(klien, db, d, *so_barang, ditanggung="kn", i=0):
    """Perjalanan ber-surat jalan untuk pesanan-pesanan ini; penanggung ongkir ditetapkan logistik."""
    muatan = []
    for so in so_barang:
        r = (await rencana(klien, d, so["id"]))["rencana"][0]
        x = await klien.post(f"/api/logistics/rencana/{so['id']}/{r['id']}/tetapkan", headers=d["h_log"], json={
            "versi": r["versi"], "ongkir": {"perkiraan": 0, "ditanggung": ditanggung}, "alasan": "Sesuai kesepakatan toko"})
        assert x.status_code == 200, x.text
        muatan.append({"order_id": so["id"], "rencana_id": r["id"], "versi": x.json()["versi"]})
        await ambil_semua(klien, db, d, so["id"])
    p = await perjalanan(klien, d, armada(d, i, driver_user_id=""), muatan)
    x = await terbit_truk(klien, d, p["id"])
    assert not x.json()["belum"], x.text
    return p


async def catat(klien, d, p, amount, *, status=200, **kw):
    r = await klien.post("/api/logistics/ongkir", headers=d["h_log"], json={"jenis": "perjalanan", "sumber_id": p["id"], "amount": amount, **kw})
    assert r.status_code == status, r.text
    return r.json()


async def jurnal(db, **saring):
    per = {}
    async for je in db.journal_entries.find({**saring, "status": {"$ne": "void"}}, {"_id": 0, "lines": 1}):
        for li in je["lines"]:
            per[li["account_code"]] = round(per.get(li["account_code"], 0) + float(li.get("debit") or 0) - float(li.get("credit") or 0), 2)
    return {k: v for k, v in per.items() if v}
