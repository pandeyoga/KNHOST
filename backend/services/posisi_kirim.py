"""C6 — barang satu pesanan sampai mana: dipesan, sudah dikirim, dan sisanya. SATU perhitungan untuk rincian pesanan (komputer dan HP), daftar
pesanan, perjalanan pesanan, kartu pelanggan, dan rincian pengiriman. Hanya membaca; keadaannya tidak disimpan di mana pun.

  banyak(orders)   {id pesanan: posisi} dengan lima bacaan untuk satu halaman daftar
  rinci(order)     posisi satu pesanan beserta kirimannya satu per satu
  ringkas(posisi)  tiga angka kepalanya saja, untuk tanda di daftar

Tiap barang dihitung sekali, di keadaan yang paling jauh, dari tempat yang memang memegangnya:
  surat jalan   roll dan jumlah yang tercetak di suratnya; tahapnya `shipment_load_service.stage_of`
  retur         yang barangnya sudah kembali ke kita. Yang baru diajukan tetap "Sudah diterima"
  tugas ambil   yang belum naik surat jalan; diambil atau belum, dan di gedung mana (`jalur_kirim`)
  pesanan       yang tugasnya belum lahir (`fulfillment_status.belum_bertugas`), yang menunggu stok, dan yang sisanya ditutup

TERKIRIM = truknya sudah berangkat. Status pesanan dan jurnalnya berpegang pada surat jalan yang terbit, jadi di gudang bergerbang surat yang
terbit sebelum truknya jalan masih "Siap dimuat" di sini. Surat lama yang tidak punya catatan perjalanan disebut "Sudah keluar gudang". Yang gagal diantar terhitung sisa: barangnya masih harus dikirim lagi.

Panjang roll jarang persis sama dengan jumlah pesanannya, jadi `terkirim + sisa` boleh berbeda sedikit dari `dipesan`; selisih itu bukan
kekurangan. `roll: None` = jumlah rollnya memang belum diketahui (misalnya menunggu stok), bukan nol.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Set

from db import db
from services import jalur_kirim
from services import shipment_load_service as sls
from services.baris_pesanan import dasar
from services.rencana_kirim import nama_baris

EPS = 0.01
#: bukan `sisa`: kunci yang memuat kata itu dibaca penyamar harga sebagai sisa uang (`nominal_registry.POLA_UANG`)
TERKIRIM, SISA, DITUTUP = "terkirim", "belum_terkirim", "ditutup"
#: urut dari yang paling jauh: keadaan → (sebutan, kelompoknya)
BAGIAN: Dict[str, tuple] = {
    "diterima": ("Sudah diterima", TERKIRIM), "diretur": ("Diretur", TERKIRIM), "jalan": ("Di jalan", TERKIRIM), "keluar": ("Sudah keluar gudang", TERKIRIM), "gagal": ("Gagal diantar", SISA), "dimuat": ("Siap dimuat", SISA),
    "dibawa": ("Dibawa ke Transit", SISA), "gudang": ("Disiapkan gudang", SISA), "belum": ("Belum dilepas ke gudang", SISA), "stok": ("Menunggu stok", SISA), "ditutup": ("Sisa ditutup", DITUTUP)}
#: tahap surat jalan; selain itu truknya belum jalan. "" = surat lama (sebelum ALUR-KIRIM) yang perjalanannya tidak pernah dicatat
TAHAP = {"delivered": "diterima", "in_transit": "jalan", "failed": "gagal", "": "keluar"}
MATI = ("cancelled", "expired", "rejected")
SELESAI = ("done", "delivered", "completed")
#: pesanan yang tandanya berguna di daftar: sebagian barangnya sudah pernah naik surat jalan
BERTANDA = ("partially_shipped", "shipped")
_TUGAS = {"_id": 0, "id": 1, "order_id": 1, "product_id": 1, "line_product_id": 1, "product_name": 1, "sku": 1, "unit": 1, "warehouse_id": 1, "status": 1, "quantity": 1, "picked_qty": 1, "shipped_qty": 1,
          "allocation_id": 1, "task_subtype": 1, "roll_id": 1, "scan_log.scan_type": 1, "scan_log.roll_id": 1, "scan_log.rolls": 1, "scan_log.actual_qty": 1}


class _Hitung:
    """Isi satu pesanan: `{barang: {keadaan: [jumlah, roll]}}`. Roll yang sudah tercatat tidak dihitung lagi."""

    def __init__(self) -> None:
        self.isi: Dict[str, Dict[str, List[Any]]] = {}
        self.roll: Set[str] = set()

    def catat(self, barang: str, bagian: str, qty: float, roll: Optional[int]) -> None:
        if qty <= EPS and not roll:
            return
        x = self.isi.setdefault(barang, {}).setdefault(bagian, [0.0, 0])
        x[0] = round(x[0] + qty, 4)
        x[1] = None if roll is None or x[1] is None else x[1] + roll

    def baru(self, ids: Iterable[Any]) -> List[str]:
        out = [i for i in dict.fromkeys(ids) if i and i not in self.roll]
        self.roll.update(out)
        return out


def _surat(h: _Hitung, order: Dict[str, Any], sj: List[Dict[str, Any]], retur: List[Dict[str, Any]]) -> None:
    from services.return_rolls_service import _roll_claims
    keluar: Dict[tuple, List[tuple]] = {}      # (barang, keadaan) → [(roll, panjang)] yang sudah berangkat, jadi bisa kembali
    panjang: Dict[str, float] = {}
    for s in sj:
        pid, rolls = s.get("product_id") or "", s.get("rolls") or []
        bagian = "diterima" if order.get("status") in SELESAI else TAHAP.get(sls.stage_of(s), "dimuat")
        ids = h.baru(r.get("roll_id") for r in rolls)
        h.catat(pid, bagian, sls._jumlah(s), len(ids) if rolls else sls._roll_count(s))
        if BAGIAN[bagian][1] == TERKIRIM:
            keluar.setdefault((pid, bagian), []).extend((r["roll_id"], float(r.get("length") or 0)) for r in rolls if r.get("roll_id"))
            panjang.update({r["roll_id"]: float(r.get("length") or 0) for r in rolls if r.get("roll_id")})
    kembali: Dict[str, float] = {}
    lepas: Dict[str, float] = {}      # retur lama yang tidak menyebut rollnya
    for x in retur:
        for it in x.get("items") or []:
            klaim = _roll_claims(it, panjang)
            for rid, q in klaim.items():
                kembali[rid] = kembali.get(rid, 0.0) + q
            if not klaim:
                lepas[it.get("product_id") or ""] = lepas.get(it.get("product_id") or "", 0.0) + float(it.get("quantity_returned") or 0)
    for (pid, bagian), rolls in keluar.items():
        ada = h.isi.get(pid, {}).get(bagian)
        q = sum(min(kembali.get(rid, 0.0), n) for rid, n in rolls)
        if not ada or q + lepas.get(pid, 0.0) <= EPS:
            continue
        tanpa_roll = min(lepas.pop(pid, 0.0), max(ada[0] - q, 0.0))
        q = min(q + tanpa_roll, ada[0])
        utuh = sum(1 for rid, n in rolls if n and kembali.get(rid, 0.0) >= n - EPS)      # yang kembali sebagian: rollnya tetap di toko
        ada[0] = round(ada[0] - q, 4)
        ada[1] = None if ada[1] is None else ada[1] - utuh
        h.catat(pid, "diretur", q, utuh or None)


def _tugas(h: _Hitung, order: Dict[str, Any], tugas: List[Dict[str, Any]], jalur: Dict[str, Dict[str, Any]], dibawa: Set[str]) -> None:
    alok = {a.get("id"): [x.get("roll_id") for x in a.get("rolls") or []] for a in order.get("allocations") or []}
    for t in tugas:
        if t.get("status") == "cancelled":
            continue
        pid = t.get("product_id") or ""
        di = "gudang" if (jalur.get(t.get("warehouse_id")) or {}).get("cara") == jalur_kirim.TRANSIT else "dimuat"      # tempat muatnya sendiri: yang diambil siap dimuat
        jumlah, kirim = float(t.get("quantity") or 0), float(t.get("shipped_qty") or 0)
        if jumlah <= kirim + EPS:      # habis dikirim, atau ditutup ke yang terkirim: sisa pindaiannya bukan barang yang menunggu
            continue
        diambil = min(float(t.get("picked_qty") or 0), jumlah)
        belum, ada = jumlah - diambil, max(diambil - kirim, 0.0)
        if t.get("task_subtype") == "sample_cut":      # satu tugas potong = satu potongan
            h.baru([t.get("roll_id")])
            h.catat(pid, "dibawa" if t.get("roll_id") in dibawa else di, ada, 1 if ada > EPS else 0)
            h.catat(pid, "gudang", belum, 1 if belum > EPS and ada <= EPS else 0)
            continue
        pindai = {e["roll_id"]: float(e.get("actual_qty") or 0) for e in t.get("scan_log") or [] if e.get("scan_type") == "pick" and e.get("roll_id")}
        ambil = h.baru(pindai)
        for rid in ambil:
            h.catat(pid, "dibawa" if rid in dibawa else di, pindai[rid], 1)
        h.catat(pid, di, max(ada - sum(pindai[i] for i in ambil), 0.0), None)      # diambil tanpa pindai: rollnya belum disebut
        sisa = h.baru(alok.get(t.get("allocation_id")) or []) if belum > EPS else []
        h.catat(pid, "gudang", belum, len(sisa) or None)


def _pesanan(h: _Hitung, order: Dict[str, Any], tugas: List[Dict[str, Any]]) -> None:
    from services.fulfillment_status import belum_bertugas, open_backorder_qty
    alokasi, contoh = belum_bertugas(order, tugas)
    for a in alokasi:
        h.catat(a.get("product_id") or "", "belum", float(a.get("quantity") or 0), len(h.baru(x.get("roll_id") for x in a.get("rolls") or [])) or None)
    for i in contoh:
        h.catat(i.get("product_id") or "", "belum", dasar(i), 1)
    for pid in {i.get("product_id") or "" for i in order.get("items") or []}:
        antar = sum(float(i.get("intercompany_pending_qty") or 0) for i in order.get("items") or [] if (i.get("product_id") or "") == pid)
        h.catat(pid, "stok", (open_backorder_qty(order, pid) if pid else 0.0) + antar, None)


def _dipesan(h: _Hitung, order: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Barang pesanan menurut yang diminta toko semula, dan yang sisanya ditutup dicatat sebagai `ditutup`."""
    out: Dict[str, Dict[str, Any]] = {}
    for it, tutup in [*((i, False) for i in order.get("items") or []), *((i, True) for i in order.get("closed_lines") or [])]:
        pid, kini = it.get("product_id") or "", dasar(it)
        faktor = kini / float(it["quantity"]) if float(it.get("quantity") or 0) > 0 else 1.0
        asal = max(kini, float(it.get("base_quantity_ordered_original") or 0) or float(it.get("quantity_ordered_original") or 0) * faktor)
        roll, roll_asal = it.get("qty_rolls") or None, it.get("qty_rolls_ordered_original") or it.get("qty_rolls") or None
        b = out.setdefault(pid, {"product_id": pid, "product_name": nama_baris(it), "sku": it.get("sku") or "", "unit": it.get("base_unit") or it.get("unit") or "", "qty": 0.0, "roll": 0})
        b["qty"] = round(b["qty"] + asal, 2)
        b["roll"] = None if b["roll"] is None or roll_asal is None else b["roll"] + int(roll_asal)
        ditutup = asal if tutup else asal - kini
        if ditutup > EPS:
            h.catat(pid, "ditutup", ditutup, int(roll_asal) if tutup and roll_asal else int(roll_asal) - int(roll) if roll and roll_asal and roll_asal > roll else None)
    return out


def _jumlah(pasangan: Iterable[tuple]) -> Dict[str, Any]:
    """[(jumlah, satuan, roll)] → `{roll, jumlah: [{qty, unit}]}`; satuannya tidak pernah dicampur."""
    per: Dict[str, float] = {}
    roll: Optional[int] = 0
    for q, unit, r in pasangan:
        per[unit] = per.get(unit, 0.0) + q
        roll = None if roll is None or r is None else roll + r
    return {"roll": roll, "jumlah": [{"qty": round(q, 2), "unit": u} for u, q in per.items() if q > EPS]}


def _susun(order: Dict[str, Any], h: _Hitung, dipesan: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    for pid in h.isi:      # dikirim di luar barisnya (data lama): tetap disebut
        dipesan.setdefault(pid, {"product_id": pid, "product_name": "", "sku": "", "unit": "", "qty": 0.0, "roll": None})
    for pid, b in dipesan.items():
        isi = h.isi.get(pid, {})
        tahu = [x[1] for k, x in isi.items() if k != "stok"]
        if "stok" in isi and b["roll"] and None not in tahu and b["roll"] > sum(tahu):
            isi["stok"][1] = b["roll"] - sum(tahu)      # toko menyebut jumlah rollnya: sisanya yang menunggu stok
        if b["roll"] is None:
            semua = [x[1] for x in isi.values()]
            b["roll"] = sum(semua) if semua and None not in semua else None

    def rangkum(pids: Iterable[str]) -> Dict[str, Any]:
        pids = list(pids)

        def kumpul(kunci: Iterable[str]) -> Dict[str, Any]:
            return _jumlah((h.isi[p][k][0], dipesan[p]["unit"], h.isi[p][k][1]) for p in pids for k in kunci if k in h.isi.get(p, {}))
        bagian = [{"kunci": k, "label": label, "kelompok": kel, **kumpul([k])} for k, (label, kel) in BAGIAN.items() if any(k in h.isi.get(p, {}) for p in pids)]
        return {"dipesan": _jumlah((dipesan[p]["qty"], dipesan[p]["unit"], dipesan[p]["roll"]) for p in pids),
                **{kel: kumpul([k for k, (_l, g) in BAGIAN.items() if g == kel]) for kel in (TERKIRIM, SISA)}, "bagian": [b for b in bagian if b["roll"] or b["jumlah"]]}
    return {"order_id": order["id"], **rangkum(dipesan), "barang": [{**{k: b[k] for k in ("product_id", "product_name", "sku", "unit")}, **rangkum([p])} for p, b in dipesan.items()]}


async def banyak(orders: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Pesanan yang batal atau kedaluwarsa tidak punya posisi."""
    orders = [o for o in orders if o.get("status") not in MATI]
    ids = [o["id"] for o in orders]
    if not ids:
        return {}

    async def per(coll: Any, saring: Dict[str, Any], kolom: Dict[str, int]) -> Dict[str, List[Dict[str, Any]]]:
        out: Dict[str, List[Dict[str, Any]]] = {}
        async for d in coll.find({"order_id": {"$in": ids}, **saring}, kolom).sort([("created_at", 1), ("id", 1)]):
            out.setdefault(d["order_id"], []).append(d)
        return out
    tugas = await per(db.wms_tasks, {"flow_type": "outbound"}, _TUGAS)
    sj = await per(db.shipments, {"status": {"$nin": list(sls.INACTIVE)}}, {"_id": 0, "id": 1, "order_id": 1, "product_id": 1, "qty": 1, "quantity": 1, "status": 1, "logistics_status": 1, "qty_rolls": 1, "rolls.roll_id": 1, "rolls.length": 1})
    from services.return_rolls_service import ACTIVE
    retur = await per(db.sales_returns, {"status": {"$in": ACTIVE}, "$or": [{"goods_arrived_at": {"$nin": [None, ""]}}, {"status": "inspected"}]},
                      {"_id": 0, "order_id": 1, "items": 1}) if sj else {}
    diambil = {e["roll_id"] for rows in tugas.values() for t in rows for e in t.get("scan_log") or [] if e.get("scan_type") == "pick" and e.get("roll_id")} | {t["roll_id"] for rows in tugas.values() for t in rows if t.get("roll_id")}
    dibawa = {r["id"] async for r in db.inventory_rolls.find({"id": {"$in": list(diambil)}, "status": "in_transit_transfer"}, {"_id": 0, "id": 1})} if diambil else set()
    jalur = await jalur_kirim.semua() if tugas else {}
    out = {}
    for o in orders:
        h, t = _Hitung(), tugas.get(o["id"], [])
        _surat(h, o, sj.get(o["id"], []), retur.get(o["id"], []))
        _tugas(h, o, t, jalur, dibawa)
        _pesanan(h, o, t)
        out[o["id"]] = _susun(o, h, _dipesan(h, o))
    return out


def ringkas(p: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    return {k: p[k] for k in ("dipesan", TERKIRIM, SISA, "bagian")} if p else None


def sebut(x: Dict[str, Any]) -> str:
    """"19 roll"; rollnya belum diketahui → jumlahnya."""
    from core_utils import qty_num_id
    return f"{qty_num_id(x['roll'])} roll" if x["roll"] else " + ".join(f"{qty_num_id(j['qty'])} {j['unit']}".strip() for j in x["jumlah"])


def kalimat(p: Optional[Dict[str, Any]]) -> str:
    """"Terkirim 19 roll, sisa 5 roll"; "" bila belum ada yang berangkat atau tidak ada sisanya."""
    return f"Terkirim {sebut(p[TERKIRIM])}, sisa {sebut(p[SISA])}" if p and p[TERKIRIM]["jumlah"] and p[SISA]["jumlah"] else ""


async def rinci(order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Posisi satu pesanan + `kiriman`: satu baris per surat jalan ("Pengiriman ke-n"), isinya sama dengan yang tercetak."""
    p = (await banyak([order])).get(order["id"])
    if not p:
        return None
    selesai = order.get("status") in SELESAI
    kiriman = []
    for x in await sls.loads_for_order(order["id"]):
        if x["status"] == "cancelled":
            continue
        kunci = "diterima" if selesai else TAHAP.get(x["stage"], "dimuat")
        kiriman.append({"id": x["id"], "ke": x["seq"], "shipment_no": x["shipment_no"], "roll": x["qty_rolls"], "qty_text": x["qty_text"], "kunci": kunci, "label": BAGIAN[kunci][0], "pada": x["created_at"],
                        "gudang": x["warehouse_name"], "pengangkut": (x.get("logistics") or {}).get("carrier") or "", "barang": [{"product_name": b["product_name"], "roll": b["rolls"], "qty": b["qty"], "unit": b["unit"]} for b in x["products"]]})
    return {**p, "kiriman": kiriman}


async def per_pesanan(order_ids: Iterable[Any]) -> List[Dict[str, Any]]:
    """Tiga angka tiap pesanan yang barangnya ada di satu pengiriman, urut seperti disebut di pengirimannya."""
    ids = [i for i in dict.fromkeys(order_ids) if i]
    orders = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": ids}}, {"_id": 0})} if ids else {}
    per = await banyak(orders.values())
    return [{"order_id": i, "order_number": orders[i].get("number", ""), **(ringkas(per[i]) or {})} for i in ids if i in per]


async def tandai(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris daftar pesanan + `posisi`: hanya pesanan yang barangnya sudah pernah naik surat jalan, supaya daftarnya tetap ringan."""
    per = await banyak([o for o in rows if o.get("status") in BERTANDA])
    return [{**o, "posisi": ringkas(per[o["id"]])} if o.get("id") in per else o for o in rows]
