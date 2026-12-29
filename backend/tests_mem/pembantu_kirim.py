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


async def buat_dunia(db, akun, sesi, kepala_admin) -> Dict[str, Any]:
    from tests_mem.pembantu_plg import pelanggan
    pt = (KSC, KANDA)
    sales, sales2 = await akun("sales", entitas=pt), await akun("sales", entitas=pt)
    gdg = await akun("warehouse", entitas=pt)
    situs, wid = uid("site"), uid("wh")
    await db.warehouse_sites.insert_one({"id": situs, "name": "Gudang Kopo", "city": "Bandung", "is_active": True})
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Kopo A", "entity_id": KSC, "city": "Bandung", "site_id": situs,
                                    "is_active": True, "created_at": now_iso()})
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


async def susun_truk(klien, d, oid: str, r: Dict[str, Any], *, status: int = 200, **kw) -> Dict[str, Any]:
    """Perjalanan untuk satu kiriman; kendaraan dan sopirnya "Tentukan nanti" kecuali disebut."""
    baris = kw.pop("baris", None)
    tgl = r.get("tanggal") if (r.get("tanggal") or "") >= hari(0) else hari(0)
    eks = r.get("kurir") or {}
    angkut = {"mode": "expedition", "ekspedisi_id": eks.get("ekspedisi_id"), "service_level": eks.get("layanan") or ""} if eks.get("jenis") == "ekspedisi" else {"mode": "own_fleet"}
    return await perjalanan(klien, d, {**angkut, "tanggal": tgl, "alasan": "Ikut jadwal truk", **kw}, [
        {"order_id": oid, "rencana_id": r["id"], "versi": r["versi"], **({"baris": baris} if baris else {})}], status=status)


async def kirim_muatan(klien, d, oid: str, *, rid: str = "", pj: str = "", wid: str = "", roll_ids=None, h=None):
    """Tekan Berangkatkan dengan daftar roll yang tampil di layar → jawaban mentah. Kiriman yang diantar dan belum punya truk disusunkan
    perjalanannya dulu, seperti yang harus dilakukan orangnya."""
    lihat = await layar_muat(klien, d, oid, rid=rid, pj=pj, wid=wid, h=h)
    if lihat["perlu_truk"]:
        r = next(x for x in await kiriman(klien, d, oid) if not rid or x["id"] == rid)
        pj = (await susun_truk(klien, d, oid, r))["id"]
        lihat = await layar_muat(klien, d, oid, rid=rid, pj=pj, wid=wid, h=h)
    roll = roll_ids if roll_ids is not None else [x["id"] for x in lihat["rolls"] or lihat["calon"]]
    return await klien.post(f"/api/outbound/so/{oid}/dispatch-batch", headers=h or d["h_gdg"], json={"roll_ids": roll}, params={
        "warehouse_id": wid or d["wid"], **({"rencana_id": rid} if rid else {}), **({"perjalanan_id": lihat["perjalanan_id"]} if lihat["perjalanan_id"] else {})})


async def kirim_semua(klien, d, oid: str, *, wid: str = "", h=None) -> List[Any]:
    """Semua kiriman pesanan ini yang barangnya sudah diambil di gudang itu, satu per satu."""
    ks = await kiriman(klien, d, oid)
    out = []
    for r in ks:
        rid = r["id"] if len(ks) > 1 else ""
        if (await layar_muat(klien, d, oid, rid=rid, wid=wid, h=h))["rolls"]:
            out.append(await kirim_muatan(klien, d, oid, rid=rid, wid=wid, h=h))
    return out


async def terbit_truk(klien, d, pid: str, *, h=None, status: Optional[int] = 200):
    """Tekan "Terbitkan surat jalan" di rincian perjalanan: roll yang tampil di layar itu ikut dikirim. `status` None = jawaban mentah;
    yang tidak boleh melihat perjalanannya memakai daftar yang dilihat logistik (alamatnya dipanggil langsung)."""
    h = h or d["h_log"]
    p = await klien.get(f"/api/logistics/perjalanan/{pid}", headers=h)
    if p.status_code != 200 and status is None:
        p = await klien.get(f"/api/logistics/perjalanan/{pid}", headers=d["h_log"])
    assert p.status_code == 200, p.text
    muatan = [{"order_id": m["order_id"], "rencana_id": m["rencana_id"], "warehouse_id": g["warehouse_id"], "roll_ids": [x["id"] for x in g["rolls"]]}
              for m in p.json()["muatan"] for g in m["isi_truk"]]
    r = await klien.post(f"/api/logistics/perjalanan/{pid}/surat-jalan", headers=h, json={"muatan": muatan})
    assert status is None or r.status_code == status, r.text
    return r


async def isi_sesuai_jatah(klien, d, pid: str, *, h=None) -> None:
    """Gudang memilih roll untuk truk yang jatahnya sebagian: roll utuh yang pas dengan jumlah tiap barang di perjalanannya."""
    p = (await klien.get(f"/api/logistics/perjalanan/{pid}", headers=h or d["h_log"])).json()
    for m in p["muatan"]:
        for g in m["isi_truk"]:
            if g["sumber"] != "belum_dipilih":
                continue
            rid = m["rencana_id"] if m.get("dari", 1) > 1 else ""
            lihat = await layar_muat(klien, d, m["order_id"], rid=rid, pj=pid, wid=g["warehouse_id"], h=h)
            sisa, ids = dict(lihat["jatah"]), []
            for x in sorted(lihat["calon"], key=lambda x: -x["panjang"]):
                if sisa.get(x["product_id"], 0) >= x["panjang"] - 0.01:
                    sisa[x["product_id"]] -= x["panjang"]
                    ids.append(x["id"])
            assert not any(v > 0.01 for v in sisa.values()), (sisa, lihat["calon"])
            await pilih_roll(klien, d, m["order_id"], pid, rid=rid, wid=g["warehouse_id"], h=h, tambah=ids)


async def pilih_roll(klien, d, oid: str, pj: str, *, rid: str = "", wid: str = "", h=None, status: int = 200, **kw) -> Dict[str, Any]:
    r = await klien.post(f"/api/outbound/so/{oid}/loading-check/rolls", headers=h or d["h_gdg"], json={
        "warehouse_id": wid or d["wid"], "rencana_id": rid, "perjalanan_id": pj, **kw})
    assert r.status_code == status, r.text
    return r.json()


async def sj_tanpa_truk(d, oid: str, *, wid: str = "") -> Dict[str, Any]:
    """FIXTURE: surat jalan yang tidak menunjuk perjalanan. Sejak PP-03 kiriman yang diantar selalu lewat truknya, jadi bentuk ini tinggal ada
    pada surat jalan dari sebelumnya (dan yang dibawa kurir pelanggan); pengirimannya masih dicatat dengan "Buat pengiriman"."""
    from services import terbit_sj
    return await terbit_sj.terbitkan(oid, wid or d["wid"], d["gdg"])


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
