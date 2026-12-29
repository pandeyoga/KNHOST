"""G4-A — ongkos kirim yang benar-benar dibayar, per PT, dan siapa yang menanggungnya.

Satu catatan (`biaya_kirim`) = satu perjalanan (atau satu pengiriman tanpa perjalanan) untuk SATU PT. Truk yang membawa barang
dua PT menghasilkan dua catatan: ongkirnya dibagi ke tiap kiriman, bawaannya sebanding jumlah barang dan bisa diubah.

Catatan ini tidak menjurnal apa pun. Uangnya berjalan lewat pintu yang sudah ada:
  * dibayar KN ke ekspedisi  → draf tagihan biaya (`expense_bill_service`), disetujui dan dibayar bagian keuangan;
  * dibayar tunai            → draf pengeluaran kas kecil (`petty_expense_service`);
  * ditanggung pelanggan     → tagihan tambahan pesanannya (`ongkir_nota.py`), bila sakelar PT itu menyala.
Ongkir yang ditanggung pelanggan tetap dibayar KN dulu ke ekspedisi, jadi keduanya bisa terjadi pada catatan yang sama. Yang dibayar pelanggan
langsung ke kurirnya (`rencana_kirim.LANGSUNG`) tidak pernah masuk catatan: bukan biaya kita dan tidak ada yang ditagihkan.

KLIK DUA KALI. Id catatan, tagihan, dan pengeluaran kas ditentukan dari sumbernya, dan setiap perubahan memeriksa `versi`.
Satu catatan hanya punya satu dokumen bayar yang masih berlaku; yang dibatalkan boleh diganti.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import from_cents, new_id, now_iso, rupiah, to_cents
from db import db
from services import rencana_kirim as rk
from services.doc_events import catat_di_pesanan

COLL = "biaya_kirim"
MATI = ("cancelled", "void")
EPS = 0.005
#: draf yang sedang dibuat dianggap terputus sesudah sekian detik (batas teknis, bukan aturan usaha)
UMUR_PROSES = 120
DOKUMEN = {   # jenis dokumen bayar → (koleksi, isian nomor, status yang tidak berlaku lagi)
    "tagihan": ("vendor_bills", "bill_number", ("cancelled", "void", "voided")),
    "kas": ("petty_expenses", "number", ("dibatalkan", "ditolak", "dianulir")),
}
LABEL_DOKUMEN = {"tagihan": "Tagihan ekspedisi", "kas": "Kas kecil"}


def _teks(v: Any, maks: int = 200) -> str:
    return " ".join(str(v or "").split())[:maks]


def _uang(v: Any, label: str) -> float:
    try:
        n = round(float(v or 0), 2)
    except (TypeError, ValueError):
        raise rk.galat("ONGKIR_SALAH", f"{label} harus angka.")
    if n != n or n in (float("inf"), float("-inf")) or n < 0:
        raise rk.galat("ONGKIR_SALAH", f"{label} tidak boleh kurang dari nol.")
    return n


def _jejak(aksi: str, actor: Dict[str, Any], catatan: str = "") -> Dict[str, Any]:
    return {"aksi": aksi, "oleh": actor.get("name", ""), "oleh_id": actor.get("id", ""), "pada": now_iso(), "catatan": catatan}


async def ambil(biaya_id: str) -> Dict[str, Any]:
    d = await db[COLL].find_one({"id": biaya_id or "__none__"}, {"_id": 0})
    if not d:
        raise HTTPException(status_code=404, detail="Catatan ongkir tidak ditemukan.")
    return d


async def pagari(d: Dict[str, Any], ctx: Any) -> None:
    """Membuka satu catatan ongkir (pintunya dan obrolannya): PT catatannya, lalu pesanan sendiri bagi akun bercakupan "milik saya"."""
    from entity_scope import pastikan_akses
    from services import owner_scope
    from services.data_scope import own_scoped
    await pastikan_akses(d, COLL, ctx)
    if own_scoped(ctx.user) and not {r["order_id"] for r in d.get("rincian") or []} & set(await owner_scope.pesanan_saya(ctx.user)):
        raise HTTPException(status_code=403, detail="Catatan ongkir ini bukan untuk pesanan Anda.")


async def ubah(d: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any], aksi: str, catatan: str = "", *,
               juga: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Satu-satunya penulis perubahan catatan ongkir: ditolak bila catatannya sudah berubah sejak dibaca."""
    from services import pintu_status
    res = await pintu_status.tulis(COLL, {"id": d["id"], "versi": d["versi"], **(juga or {})}, {
        "$set": {**isi, "updated_at": now_iso()}, "$inc": {"versi": 1}, "$push": {"jejak": _jejak(aksi, actor, catatan)}}, aktor=actor, catatan=catatan)
    if not res.modified_count:
        raise rk.galat("STATE_CHANGED", "Catatan ongkir ini baru saja diubah orang lain. Muat ulang dulu.", 409)
    return await ambil(d["id"])


# ── sumber: perjalanan atau satu pengiriman ─────────────────────────────────────────────────────────────────────────
#: surat jalannya masih berlaku, atau truknya sudah jalan: gagal kirim lalu surat jalannya dibatalkan tetap berongkir
_BERONGKIR = {"$or": [{"status": {"$nin": list(MATI)}}, {"departed_at": {"$nin": [None, ""]}}]}


async def kiriman_truk(perjalanan_id: str) -> List[Dict[str, Any]]:
    """Pengiriman yang dibawa perjalanan ini, termasuk yang sesudah gagal kirim menjadi diambil sendiri (`truk_gagal`)."""
    return await db.logistics_deliveries.find({"$and": [{"$or": [{"perjalanan_id": perjalanan_id}, {"truk_gagal": perjalanan_id}]}, _BERONGKIR]},
                                              {"_id": 0}).sort([("number", 1)]).to_list(None)


def pernah_gagal(k: Dict[str, Any], order_id: str = "") -> bool:
    """Truk pengiriman ini sudah jalan tetapi barangnya (barang `order_id`) tidak sampai: gagal kirim, dan sesudahnya boleh jadi
    diambil sendiri atau surat jalannya dibatalkan."""
    if not k.get("departed_at"):
        return False
    return k.get("status") in ("failed", *MATI) or k.get("mode") == "self_pickup" or bool(order_id and k.get("order_ids") and order_id not in k["order_ids"])


def bisa_dicatat(k: Dict[str, Any]) -> bool:
    """Pengiriman TANPA perjalanan yang ongkirnya dicatat dari sini; yang memakai perjalanan dicatat dari perjalanannya."""
    if k.get("perjalanan_id") or (k.get("truk_gagal") and k.get("mode") == "self_pickup"):
        return False
    return pernah_gagal(k) if k.get("mode") == "self_pickup" or k.get("status") in MATI else bool(k.get("shipment_ids"))


def tanpa_ongkir(p: Dict[str, Any]) -> bool:
    """Pelanggan atau kurirnya mengambil sendiri di tempat muat: pengiriman "Diambil pelanggan" (ALUR-KIRIM), atau pengiriman lama yang diambil
    sendiri dan truknya tidak pernah jalan."""
    from services.perjalanan_service import DIAMBIL
    return p.get("mode") == DIAMBIL or (p.get("mode") == "self_pickup" and not pernah_gagal(p))


async def sumber(jenis: str, sumber_id: str) -> Dict[str, Any]:
    """Perjalanan/pengiriman beserta kiriman yang benar-benar dibawanya."""
    if jenis == "perjalanan":
        from services import perjalanan_service
        p = await perjalanan_service.ambil(sumber_id)
        kiriman = await kiriman_truk(sumber_id)
    elif jenis == "pengiriman":
        p = await db.logistics_deliveries.find_one({"id": sumber_id or "__none__", **_BERONGKIR}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Pengiriman tidak ditemukan.")
        if p.get("perjalanan_id"):
            return await sumber("perjalanan", p["perjalanan_id"])
        if p.get("truk_gagal") and p.get("mode") == "self_pickup":      # truknya milik perjalanan itu; pengirimannya sendiri kini diambil pelanggan
            return await sumber("perjalanan", p["truk_gagal"])
        kiriman = [p]
        if pernah_gagal(p):      # gagal lalu diambil sendiri: ongkirnya milik truk yang gagal
            p = {**p, **(p.get("angkut_gagal") or {})}
    else:
        raise HTTPException(status_code=404, detail="Pengiriman tidak ditemukan.")
    if tanpa_ongkir(p):
        raise rk.galat("TANPA_ONGKIR", "Barang ini diambil sendiri oleh pelanggan, jadi tidak ada ongkirnya.")
    if not kiriman:
        raise rk.galat("SJ_BELUM_TERBIT", f"Surat jalan {p.get('number', '')} belum terbit. Ongkirnya dicatat sesudah itu.")
    gudang = p.get("warehouse_id") or ""
    if jenis == "perjalanan" and (not gudang or p.get("gudang_otomatis")):      # barang beberapa gudang: ongkirnya terbuka bagi semuanya
        asal = [w for w in await db.shipments.distinct("warehouse_id", {"id": {"$in": [i for k in kiriman for i in _dibawa(k)]}}) if w]
        gudang = asal[0] if len(asal) == 1 else ""
    eks = await db.ekspedisi.find_one({"id": p.get("ekspedisi_id") or "__none__"}, {"_id": 0, "id": 1, "nama": 1, "supplier_id": 1}) or {}
    return {"jenis": jenis, "id": sumber_id, "number": p.get("number", ""), "mode": p.get("mode", ""), "warehouse_id": gudang,
            "ekspedisi_id": eks.get("id", ""), "pengangkut": eks.get("nama") or p.get("courier_name") or p.get("vehicle_plate") or "",
            "supplier_id": eks.get("supplier_id") or "", "tracking_no": ", ".join(dict.fromkeys(k["tracking_no"] for k in kiriman if k.get("tracking_no"))),
            "perkiraan": round(sum(float(k.get("shipping_cost") or 0) for k in kiriman), 2), "kiriman": kiriman}


def _dibawa(k: Dict[str, Any]) -> List[str]:
    """Surat jalan yang dibawa satu pengiriman; yang dibatalkan sesudah truknya jalan ada di `sj_gagal`."""
    return [*(k.get("shipment_ids") or []), *(k.get("sj_gagal") or [])]


async def _baris(kiriman: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Satu baris per pesanan yang dibawa: tujuan, nomor surat jalan, jumlah barang, dan siapa penanggung ongkirnya."""
    muat: Dict[Tuple[str, str], Dict[str, Any]] = {}
    # sudah jalan lalu gagal: surat jalannya bisa sudah pindah ke truk lain atau dibatalkan, tetapi truk ini tetap berongkir
    jalan = {i: k["id"] for k in kiriman if k.get("departed_at") for i in _dibawa(k)}
    async for s in db.shipments.find({"$or": [{"id": {"$in": list(jalan)}}, {"logistics_id": {"$in": [k["id"] for k in kiriman]}, "status": {"$nin": list(MATI)}}]},
                                     {"_id": 0, "id": 1, "logistics_id": 1, "order_id": 1, "shipment_no": 1, "qty": 1}).sort("shipment_no", 1):
        m = muat.setdefault((jalan.get(s["id"], s.get("logistics_id")), s["order_id"]), {"qty": 0.0, "sj": []})
        m["qty"] = round(m["qty"] + float(s.get("qty") or 0), 2)
        if s.get("shipment_no") not in m["sj"]:
            m["sj"].append(s.get("shipment_no"))
    orders = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": list({k[1] for k in muat})}}, {"_id": 0})}
    out = []
    for k in kiriman:
        for (lid, oid), m in muat.items():
            o = orders.get(oid)
            if lid != k["id"] or not o:
                continue
            r = rk.satu(o, k.get("rencana_id") or "") or {}
            out.append({"id": f"{lid}:{oid}", "logistics_id": lid, "logistics_number": k.get("number", ""), "order_id": oid,
                        "order_number": o.get("number", ""), "customer_id": o.get("customer_id", ""), "customer_name": o.get("customer_name", ""),
                        "entity_id": o.get("entity_id", ""), "rencana_id": r.get("id", ""), "shipment_nos": m["sj"], "qty": m["qty"],
                        "ditanggung": (r.get("ongkir") or {}).get("ditanggung") or "kn"})
    return out


async def nama_baris(d: Dict[str, Any], r: Dict[str, Any]) -> str:
    """Nama baris ongkir di tagihan dan faktur: surat jalan, nomor truknya, dan hari berangkatnya. Truk yang gagal dan penggantinya
    membawa surat jalan yang sama, jadi nomor surat jalan saja terbaca seperti tertagih dua kali."""
    from services.pdf_resolvers import fmt_date
    k = await db.logistics_deliveries.find_one({"id": r.get("logistics_id") or ""}, {"_id": 0}) or {}
    return f"Ongkos kirim {', '.join(r['shipment_nos'])}, {d['sumber']['number']} {fmt_date(k.get('departed_at') or d['tanggal'])}" \
        + (" (gagal kirim)" if pernah_gagal(k, r["order_id"]) else "")


def bagi(total: float, bobot: List[float]) -> List[float]:
    """Bagi `total` sebanding `bobot` sampai rupiah; sisa pembulatan ke yang terbesar, jadi jumlahnya selalu = `total`."""
    if not bobot:
        return []
    sen, jumlah = to_cents(total), sum(bobot)
    if jumlah <= 0:
        bobot, jumlah = [1.0] * len(bobot), float(len(bobot))
    out = [int(sen * b / jumlah) // 100 * 100 for b in bobot]
    out[max(range(len(bobot)), key=lambda i: bobot[i])] += sen - sum(out)
    return [from_cents(x) for x in out]


def _bagikan(total: float, rows: List[Dict[str, Any]]) -> None:
    """Isi `amount` tiap kiriman sebanding jumlah barangnya. Yang dibayar pelanggan langsung ke kurirnya tidak mendapat bagian."""
    kita = [r for r in rows if r["ditanggung"] != rk.LANGSUNG]
    for r in rows:
        r["amount"] = 0.0
    for r, n in zip(kita, bagi(total, [r["qty"] for r in kita])):
        r["amount"] = n


async def rancang(jenis: str, sumber_id: str, amount: float = 0) -> Dict[str, Any]:
    """Isian awal form: kiriman yang dibawa dan pembagian ongkirnya. Tidak menulis apa pun."""
    s = await sumber(jenis, sumber_id)
    rows = await _baris(s["kiriman"])
    total = _uang(amount, "Ongkir") or s["perkiraan"]
    _bagikan(total, rows)
    ada = await db[COLL].find({"sumber.jenis": s["jenis"], "sumber.id": s["id"], "status": "dicatat"}, {"_id": 0}).to_list(20)
    return {"sumber": {k: v for k, v in s.items() if k != "kiriman"}, "amount": total, "baris": rows, "tercatat": await lengkapi(ada)}


# ── PP-15 (PG-368) — barang pengganti retur dikirim lewat pesanan biasa: satu perjalanan satu catatan ongkir ──────────────
async def tolak_bila_pengganti_tercatat(ret: Dict[str, Any]) -> None:
    """Dari rincian retur: ongkir pesanan penggantinya sudah dicatat di pengirimannya → `ValueError`."""
    oid = ret.get("replacement_order_id") or ""
    d = await db[COLL].find_one({"rincian.order_id": oid, "status": "dicatat"}, {"_id": 0}) if oid else None
    if d:
        nilai = sum(r["amount"] for r in d["rincian"] if r["order_id"] == oid)
        raise ValueError(f"Ongkir barang pengganti ini sudah dicatat di {d['sumber']['number']} ({rupiah(nilai)}, {d.get('pengangkut') or 'pengangkut belum diisi'}). Kosongkan "
                         "ongkir pengganti di retur ini; bila yang di sana keliru, batalkan dulu di Logistik › Ongkir.")


async def _tolak_bila_di_retur(rows: List[Dict[str, Any]]) -> None:
    """Dari pengiriman: ongkir pesanan pengganti ini sudah dicatat di rincian returnya → 409."""
    async for ret in db.sales_returns.find({"replacement_order_id": {"$in": [r["order_id"] for r in rows if r["amount"] > EPS]}}, {"_id": 0, "number": 1, "logistics_costs": 1}):
        c = next((c for c in (ret.get("logistics_costs") or {}).get("costs") or [] if c.get("type") == "replacement_shipping" and float(c.get("amount") or 0) > EPS), None)
        if c:
            raise rk.galat("SUDAH_DICATAT", f"Ongkir barang pengganti retur {ret.get('number') or ''} sudah dicatat di rincian returnya ({rupiah(c['amount'])}). Pakai salah satu saja: "
                           "kosongkan yang di retur, atau jangan catat lagi di sini.", 409)


# ── mencatat ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _id(s: Dict[str, Any], entity_id: str, urut: int) -> str:
    return "okr_" + hashlib.sha1(f"{s['jenis']}:{s['id']}:{entity_id}:{urut}".encode()).hexdigest()[:12]


def _sama(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    def inti(d: Dict[str, Any]) -> Any:
        return (d["amount"], d["tanggal"], sorted((r["id"], r["amount"], r["ditanggung"]) for r in d["rincian"]))
    return inti(a) == inti(b)


async def _catat_di_pesanan(d: Dict[str, Any], kejadian: str, actor: Dict[str, Any], alasan: str = "") -> None:
    """Riwayat tiap pesanan yang dibawa. Nominalnya tidak disebut: hanya untuk yang boleh membuka Logistik."""
    per: Dict[str, List[str]] = {}
    for r in d["rincian"]:
        per.setdefault(r["order_id"], []).append(rk.PENANGGUNG[r["ditanggung"]])
    for oid, siapa in per.items():
        isi = " · ".join(x for x in (d["pengangkut"], *(dict.fromkeys(siapa) if not alasan else ()), alasan) if x)
        await catat_di_pesanan(oid, kejadian, f"{d['id']}:{oid}", f"{d['sumber']['number']}: {isi}.", aktor=actor)


async def catat(isi: Dict[str, Any], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Catat ongkir nyata satu perjalanan/pengiriman → satu catatan per PT."""
    from services.book_date import tanggal_buku
    s = await sumber(isi.get("jenis") or "", isi.get("sumber_id") or "")
    total = _uang(isi.get("amount"), "Ongkir")
    if total <= EPS:
        raise rk.galat("ONGKIR_SALAH", "Isi ongkir yang dibayar.")
    try:
        tanggal = tanggal_buku(isi.get("tanggal") or None)
    except ValueError:
        raise rk.galat("TANGGAL_SALAH", "Tanggal ongkir tidak dikenali. Pilih tanggal dari kalender.")
    rows = await _baris(s["kiriman"])
    masukan = {str(b.get("id") or ""): b for b in isi.get("bagi") or []}
    asing = set(masukan) - {r["id"] for r in rows}
    if asing:
        raise rk.galat("STATE_CHANGED", "Kiriman di perjalanan ini baru saja berubah. Muat ulang dulu.", 409)
    for r in rows:
        r["ditanggung"] = (masukan.get(r["id"]) or {}).get("ditanggung") or r["ditanggung"]
        if r["ditanggung"] not in rk.PENANGGUNG:
            raise rk.galat("ONGKIR_SALAH", f"Pilih siapa yang menanggung ongkir {r['customer_name']}.")
    _bagikan(total, rows)
    for r in rows:
        if masukan:
            r["amount"] = _uang((masukan.get(r["id"]) or {}).get("amount"), f"Ongkir {r['customer_name']}")
        if r["ditanggung"] == rk.LANGSUNG and r["amount"] > EPS:
            raise rk.galat("ONGKIR_LANGSUNG", f"Ongkir {r['customer_name']} dibayar pelanggan langsung ke ekspedisi, jadi bukan biaya kita. Kosongkan nominalnya, atau ganti "
                                              "penanggungnya bila ternyata kita yang membayar.")
        r["nota"] = None
    rows = [r for r in rows if r["ditanggung"] != rk.LANGSUNG]
    if not rows:
        raise rk.galat("ONGKIR_LANGSUNG", f"Ongkir {s['number']} dibayar pelanggan langsung ke ekspedisi, jadi tidak ada yang dicatat. Bila ternyata kita yang membayar, ganti "
                                          "penanggungnya di sini.", 409)
    if to_cents(sum(r["amount"] for r in rows)) != to_cents(total):
        raise rk.galat("PEMBAGIAN_SALAH", "Jumlah ongkir tiap kiriman belum sama dengan total yang dibayar.")
    await _tolak_bila_di_retur(rows)
    kepala = {"sumber": {k: s[k] for k in ("jenis", "id", "number")}, "mode": s["mode"], "warehouse_id": s["warehouse_id"],
              "ekspedisi_id": s["ekspedisi_id"], "pengangkut": s["pengangkut"], "supplier_id": s["supplier_id"], "tanggal": tanggal,
              "nomor_tagihan": _teks(isi.get("nomor_tagihan"), 60), "catatan": _teks(isi.get("catatan"), 300)}
    baru = []
    for ent in dict.fromkeys(r["entity_id"] for r in rows):
        milik = [r for r in rows if r["entity_id"] == ent]
        jumlah = round(sum(r["amount"] for r in milik), 2)
        if jumlah > EPS:
            urut = await db[COLL].count_documents({"sumber.jenis": s["jenis"], "sumber.id": s["id"], "entity_id": ent, "status": "batal"})
            baru.append({**kepala, "id": _id(s, ent, urut), "entity_id": ent, "rincian": milik, "amount": jumlah, "bukti": [], "dokumen": [],
                         "status": "dicatat", "versi": 1, "jejak": [_jejak("catat", actor)], "created_by": actor.get("name", ""),
                         "created_at": now_iso(), "updated_at": now_iso()})
    lama = {d["entity_id"]: d async for d in db[COLL].find({"sumber.jenis": s["jenis"], "sumber.id": s["id"], "status": "dicatat"}, {"_id": 0})}
    if any(e not in {b["entity_id"] for b in baru} for e in lama) or any(b["entity_id"] in lama and not _sama(b, lama[b["entity_id"]]) for b in baru):
        raise rk.galat("SUDAH_DICATAT", f"Ongkir {s['number']} sudah dicatat dengan angka lain. Batalkan catatan yang lama dulu bila salah.", 409)
    for b in baru:
        await db[COLL].update_one({"id": b["id"]}, {"$setOnInsert": b}, upsert=True)
        if not _sama(b, await ambil(b["id"])):
            raise rk.galat("SUDAH_DICATAT", f"Ongkir {s['number']} baru saja dicatat orang lain dengan angka berbeda. Muat ulang dulu.", 409)
        await _catat_di_pesanan(b, "ongkir_dicatat", actor)
    return await lengkapi([await ambil(b["id"]) for b in baru])


async def batalkan(biaya_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from input_rules import require_reason
    from services import pintu_status
    alasan = require_reason(alasan, label="Alasan membatalkan catatan ongkir")
    d = await ambil(biaya_id)
    if d["status"] == "batal":
        raise rk.galat("SUDAH_BATAL", "Catatan ongkir ini sudah dibatalkan.", 409)
    siap = (await lengkapi([d]))[0]
    if siap["dokumen_aktif"]:
        a = siap["dokumen_aktif"]
        raise rk.galat("ADA_DOKUMEN", f"{LABEL_DOKUMEN[a['jenis']]} {a['number']} masih berlaku. Batalkan itu dulu, baru catatan ongkirnya.", 409)
    if any(r.get("nota") for r in d["rincian"]):
        raise rk.galat("ADA_TAGIHAN", "Ongkir ini sudah ditagihkan ke pelanggan. Batalkan tagihannya dulu.", 409)
    res = await pintu_status.tulis(COLL, {"id": biaya_id, "status": "dicatat", "versi": d["versi"]}, {
        "$set": {"status": "batal", "alasan_batal": alasan, "updated_at": now_iso()}, "$inc": {"versi": 1},
        "$push": {"jejak": _jejak("batal", actor, alasan)}}, aktor=actor, catatan=alasan)
    if not res.modified_count:
        raise rk.galat("STATE_CHANGED", "Catatan ongkir ini baru saja diubah orang lain. Muat ulang dulu.", 409)
    await _catat_di_pesanan(d, "ongkir_batal", actor, alasan)
    return (await lengkapi([await ambil(biaya_id)]))[0]


async def tambah_bukti(biaya_id: str, filename: str, content_type: str, data: bytes, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import storage_service as storage
    d = await ambil(biaya_id)
    if d["status"] != "dicatat":
        raise rk.galat("SUDAH_BATAL", "Catatan ongkir ini sudah dibatalkan.", 409)
    try:
        ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    att = {"id": new_id("att"), "filename": filename or "bukti", "content_type": ct, "size": len(data), "uploaded_by": actor.get("name", ""),
           "uploaded_by_id": actor.get("id", ""), "uploaded_at": now_iso()}
    att["path"] = f"{COLL}/{biaya_id}/{att['id']}.{storage.ext_of(filename)}"
    await storage.put_object(att["path"], data, ct)
    await db[COLL].update_one({"id": biaya_id}, {"$push": {"bukti": att}, "$set": {"updated_at": now_iso()}})
    return {k: v for k, v in att.items() if k != "path"}


async def _salin_bukti(d: Dict[str, Any], folder: str) -> List[Dict[str, Any]]:
    from services import storage_service as storage
    out = []
    for a in d.get("bukti") or []:
        try:
            data, _ = await storage.get_object(a["path"])
        except (FileNotFoundError, ValueError):
            continue
        path = f"{folder}/{a['id']}.{storage.ext_of(a['filename'])}"
        await storage.put_object(path, data, a["content_type"])
        out.append({**a, "path": path})
    return out


# ── dokumen bayar: tagihan ekspedisi atau kas kecil ─────────────────────────────────────────────────────────────────
async def _nyata(dok: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    koleksi, nomor, mati = DOKUMEN[dok["jenis"]]
    x = await db[koleksi].find_one({"id": dok["id"]}, {"_id": 0, "id": 1, nomor: 1, "status": 1})
    return x and {**dok, "number": x.get(nomor) or "", "status": x.get("status") or "", "berlaku": x.get("status") not in mati}


async def _pesan_tempat(d: Dict[str, Any], jenis: str, actor: Dict[str, Any], dok_id: str = "") -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Tandai catatan ini sedang dibuatkan dokumen bayar `jenis` → (catatan, tanda). Tagihan dan kas tidak bisa lahir berdua."""
    if d["status"] != "dicatat":
        raise rk.galat("SUDAH_BATAL", "Catatan ongkir ini sudah dibatalkan.", 409)
    dok = list(d["dokumen"])
    if dok:
        x = await _nyata(dok[-1])
        if x and x["berlaku"]:
            raise rk.galat("SUDAH_ADA", f"{LABEL_DOKUMEN[x['jenis']]} {x['number']} sudah dibuat untuk ongkir ini.", 409)
        if not x and dok[-1]["jenis"] == jenis and dok_id in ("", dok[-1]["id"]):
            return d, dok[-1]                      # percobaan sebelumnya terputus: teruskan dengan id yang sama
        if not x:
            batas = (datetime.now(timezone.utc) - timedelta(seconds=UMUR_PROSES)).isoformat()
            if str(dok[-1].get("pada") or "") > batas:
                raise rk.galat("SEDANG_DIBUAT", f"{LABEL_DOKUMEN[dok[-1]['jenis']]} untuk ongkir ini sedang dibuat. Tunggu sebentar.", 409)
            dok.pop()
    n = sum(1 for x in d["jejak"] if x["aksi"].startswith("dokumen"))
    kunci = f"{d['id']}:{jenis}:{n}"
    if jenis == "kas":
        from services import petty_expense_service as pes
        did = pes._id_dari_kunci(d["entity_id"], kunci)   # noqa: SLF001 — id yang akan dipakai `pes.buat` untuk kunci ini
    else:
        did = dok_id or "vbill_" + hashlib.sha1(kunci.encode()).hexdigest()[:12]
    tanda = {"jenis": jenis, "id": did, "kunci": kunci, "pada": now_iso()}
    return await ubah(d, {"dokumen": [*dok, tanda]}, actor, f"dokumen_{jenis}"), tanda


async def _lepas_tempat(d: Dict[str, Any], tanda: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Pembuatan ditolak (isian salah, sakelar mati): tandanya dilepas supaya bisa memilih cara lain."""
    if not await _nyata(tanda):
        await ubah(await ambil(d["id"]), {"dokumen": [x for x in d["dokumen"] if x["id"] != tanda["id"]]}, actor, "lepas")


# ── PP-15 (PG-366, 1001, 1002) — satu faktur ekspedisi untuk satu atau beberapa catatan ongkir ─────────────────────────────
async def belum_dibayar(entity_id: str, supplier_id: str) -> List[Dict[str, Any]]:
    """Catatan ongkir ekspedisi ini yang belum punya tagihan atau kas, terbaru dulu: `[{id, number, tanggal, amount, pengangkut}]`."""
    if not supplier_id:
        return []
    eks = [e["id"] async for e in db.ekspedisi.find({"supplier_id": supplier_id}, {"_id": 0, "id": 1})]
    rows = await db[COLL].find({"entity_id": entity_id, "status": "dicatat", "$or": [{"supplier_id": supplier_id}, {"ekspedisi_id": {"$in": eks}}]},
                               {"_id": 0}).sort("tanggal", -1).to_list(500)
    out = []
    for d in rows:
        dok = [await _nyata(x) for x in d.get("dokumen") or []]
        if not any(x and x["berlaku"] for x in dok):
            out.append({"id": d["id"], "number": d["sumber"]["number"], "tanggal": d["tanggal"], "amount": d["amount"], "pengangkut": d.get("pengangkut") or ""})
    return out


async def tanya_belum_dibayar(entity_id: str, supplier_id: str, nama: str) -> None:
    """Tagihan ke ekspedisi diketik tanpa menyebut perjalanannya, padahal ada ongkirnya yang belum dibayar → ditanya dulu."""
    from services import mungkin_kembar as mk
    if mk.dijawab_tetap():
        return
    if ada := await belum_dibayar(entity_id, supplier_id):
        raise mk.tolak(f"{nama} punya {len(ada)} catatan ongkir yang belum dibayar, terakhir {ada[0]['number']} ({rupiah(ada[0]['amount'])}). Centang ongkir yang ditagih faktur "
                       "ini, supaya tidak dibayar dua kali.", [{"jenis": "ongkir", "id": x["id"], "nomor": x["number"], "tanggal": x["tanggal"], "nilai": x["amount"]} for x in ada[:5]])


async def tanya_kas_kecil(entity_id: str, pihak: str, nominal: float) -> None:
    """Kas kecil diketik langsung untuk kurir yang ongkirnya sudah dicatat dan belum dibayar, nilainya sama → ditanya dulu."""
    from services import mungkin_kembar as mk
    from services.isi_tagihan import kunci_nama
    k = kunci_nama(pihak)
    if not k or mk.dijawab_tetap():
        return
    async for d in db[COLL].find({"entity_id": entity_id, "status": "dicatat"}, {"_id": 0}).sort("tanggal", -1):
        if kunci_nama(d.get("pengangkut")) == k and to_cents(d["amount"]) == to_cents(nominal) and not any(x and x["berlaku"] for x in [await _nyata(y) for y in d.get("dokumen") or []]):
            raise mk.tolak(f"Ongkir {d['sumber']['number']} ke {d['pengangkut']} ({rupiah(d['amount'])}) sudah dicatat dan belum dibayar. Bayar dari Logistik › Ongkir, supaya catatannya ikut "
                           "terbayar.", [{"jenis": "ongkir", "id": d["id"], "nomor": d["sumber"]["number"], "tanggal": d["tanggal"], "nilai": d["amount"]}])


def _pesan_beda(jumlah: float, neto: float) -> str:
    return (f"Nilai tagihannya {rupiah(neto)} (sebelum PPN), sedangkan ongkir yang ditagihnya {rupiah(jumlah)}. Samakan nilainya, atau betulkan catatan ongkirnya dulu di "
            "Logistik › Ongkir.")


def _neto(isi: Dict[str, Any]) -> int:
    return to_cents(isi.get("grand_total") or 0) - to_cents(isi.get("ppn_amount") or 0)


async def pesan_untuk_tagihan(ids: List[str], bill_id: str, isi: Dict[str, Any], entity_id: str, actor: Dict[str, Any]) -> None:
    """Pesan semua catatan ongkir untuk satu tagihan, semua atau tidak sama sekali. Prosesnya mati sebelum tagihannya lahir → tandanya gugur
    sendiri (`UMUR_PROSES`), sama dengan tagihan yang dibuat dari satu catatan."""
    rows = [await ambil(i) for i in dict.fromkeys(ids)]
    if any(d["entity_id"] != entity_id for d in rows):
        raise rk.galat("ONGKIR_SALAH", "Catatan ongkir yang dipilih milik PT lain.")
    if sum(to_cents(d["amount"]) for d in rows) != _neto(isi):
        raise rk.galat("ONGKIR_SALAH", _pesan_beda(sum(d["amount"] for d in rows), from_cents(_neto(isi))))
    try:
        for d in rows:
            await _pesan_tempat(d, "tagihan", actor, bill_id)
    except HTTPException:
        await lepas_tagihan(bill_id, actor)
        raise


async def lepas_tagihan(bill_id: str, actor: Dict[str, Any]) -> None:
    """Tagihannya tidak jadi lahir → catatan ongkirnya bebas lagi."""
    async for d in db[COLL].find({"dokumen.id": bill_id}, {"_id": 0}):
        await _lepas_tempat(d, next(x for x in d["dokumen"] if x["id"] == bill_id), actor)


async def periksa_nilai_tagihan(bill_id: str, isi: Dict[str, Any]) -> None:
    """Tagihan yang menagih ongkir dibetulkan: nomor, tanggal, dan PPN bebas; nilainya tetap sama dengan catatan ongkirnya."""
    rows = await db[COLL].find({"status": "dicatat", "dokumen.id": bill_id}, {"_id": 0, "amount": 1}).to_list(200)
    if rows and sum(to_cents(d["amount"]) for d in rows) != _neto(isi):
        raise rk.galat("ONGKIR_SALAH", _pesan_beda(sum(d["amount"] for d in rows), from_cents(_neto(isi))), 409)


def _uraian(d: Dict[str, Any]) -> str:
    return f"Ongkir {d['sumber']['number']}" + (f" · {d['pengangkut']}" if d.get("pengangkut") else "") \
        + f" · {', '.join(dict.fromkeys(r['order_number'] for r in d['rincian']))}"


async def buat_tagihan(biaya_id: str, isi: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Draf tagihan biaya ke ekspedisi. Hutangnya baru dibukukan saat tagihan itu disetujui bagian keuangan."""
    from services import expense_bill_service as ebs
    d = await ambil(biaya_id)
    await ebs.periksa_aktif(d["entity_id"])
    akun = isi.get("expense_account_code") or await _akun_beban(d["entity_id"])
    d, tanda = await _pesan_tempat(d, "tagihan", actor)
    try:
        await ebs.buat({"vendor_id": isi.get("supplier_id") or d.get("supplier_id") or "", "supplier_invoice_no": _teks(
            isi.get("nomor_tagihan") or d.get("nomor_tagihan"), 60), "bill_date": isi.get("tanggal") or d["tanggal"],
            "due_date": isi.get("jatuh_tempo") or "", "lines": [{"description": _uraian(d)[:200], "amount": d["amount"], "expense_account_code": akun}],
            "tax_mode": "non_ppn", "notes": d.get("catatan") or ""}, actor, d["entity_id"], bill_id=tanda["id"],
            lampiran=await _salin_bukti(d, f"vendor_bills/{tanda['id']}"))
    except HTTPException:
        await _lepas_tempat(d, tanda, actor)
        raise
    return (await lengkapi([await ambil(biaya_id)]))[0]


async def buat_kas(biaya_id: str, isi: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Draf pengeluaran kas kecil. Uangnya baru keluar saat draf itu dicatat di layar Kas Kecil."""
    from services import petty_expense_service as pes
    d, tanda = await _pesan_tempat(await ambil(biaya_id), "kas", actor)
    try:
        await pes.buat({"tanggal": isi.get("tanggal") or d["tanggal"], "account_id": isi.get("account_id") or "", "category": isi.get("category") or "",
                        "uraian": _uraian(d), "amount": d["amount"], "pihak": d.get("pengangkut") or "", "ppn_termasuk": 0}, actor,
                       d["entity_id"], idem_key=tanda["kunci"])
    except HTTPException:
        await _lepas_tempat(d, tanda, actor)
        raise
    bukti = await _salin_bukti(d, f"petty_expenses/{tanda['id']}")
    if bukti:
        await db.petty_expenses.update_one({"id": tanda["id"], "status": "draf", "lampiran": []}, {"$set": {"lampiran": bukti}})
    return (await lengkapi([await ambil(biaya_id)]))[0]


async def _akun_beban(entity_id: str) -> str:
    from services import gl_mapping_service as glm
    return await glm.account_for("retur.ongkir_perusahaan", entity_id or None)


# ── pembaca ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def lengkapi(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Keadaan dokumen terkait dibaca dari dokumennya sendiri, jadi pembatalan di sana langsung terlihat di sini."""
    from services import ongkir_nota
    aktif = {e: await ongkir_nota.aturan(e) for e in {r["entity_id"] for r in rows}}
    nota = {n["id"]: n async for n in db.credit_notes.find(
        {"id": {"$in": [x["nota"]["id"] for r in rows for x in r["rincian"] if x.get("nota")]}},
        {"_id": 0, "id": 1, "number": 1, "status": 1, "gl_status": 1, "gross_amount": 1, "di_faktur": 1})}
    terhenti = {(n["doc_id"], n["isi"]["baris_id"]) async for n in db.niat_transaksi.find(
        {"jenis": ongkir_nota.TAGIH, "doc_id": {"$in": [r["id"] for r in rows]}, "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 0, "doc_id": 1, "isi.baris_id": 1})}

    def tuntas(d: Dict[str, Any], x: Dict[str, Any]) -> str:
        """"" | "tagih" | "batal": langkah yang berhenti di tengah dan masih harus diteruskan."""
        if x["nota"].get("batal"):
            return "batal"
        return "tagih" if (d["id"], x["id"]) in terhenti or (nota.get(x["nota"]["id"]) or {}).get("status") != "posted" else ""
    from services import gl_service as gl
    from services.work_labels import entity_names
    pt = await entity_names(aktif)
    batal = set(await db.sales_orders.distinct("id", {"id": {"$in": list({x["order_id"] for r in rows for x in r["rincian"]})}, "status": {"$in": list(gl.DEAD_STATUSES)}}))
    truk = {k["id"]: k async for k in db.logistics_deliveries.find({"id": {"$in": list({x.get("logistics_id") or "" for r in rows for x in r["rincian"]})}}, {
        "_id": 0, "id": 1, "status": 1, "mode": 1, "departed_at": 1, "order_ids": 1})}
    out = []
    for r in rows:
        dok = [x for x in [await _nyata(k) for k in r.get("dokumen") or []] if x]
        baris = [{**x, "nota": ({**x["nota"], **(nota.get(x["nota"]["id"]) or {}), "belum_tuntas": tuntas(r, x)} if x.get("nota") else None),
                  "pesanan_batal": x["order_id"] in batal, "gagal": pernah_gagal(truk.get(x.get("logistics_id")) or {}, x["order_id"])} for x in r["rincian"]]
        kini = next((x for x in reversed(dok) if x["berlaku"]), None)
        hidup = r["status"] == "dicatat"
        out.append({**{k: v for k, v in r.items() if k not in ("bukti", "dokumen", "rincian")}, "entity_name": pt.get(r["entity_id"], ""), "rincian": baris, "dokumen": dok,
                    "bukti": [{k: v for k, v in b.items() if k != "path"} for b in r.get("bukti") or []], "dokumen_aktif": kini,
                    "ditanggung_kn": round(sum(x["amount"] for x in baris if x["ditanggung"] == "kn"), 2),
                    "ditanggung_pelanggan": round(sum(x["amount"] for x in baris if x["ditanggung"] == "pelanggan"), 2),
                    "tagih_aktif": aktif[r["entity_id"]]["tagih_aktif"], "ppn_aktif": aktif[r["entity_id"]]["ppn_aktif"],
                    "perlu_dokumen": hidup and not kini,
                    "perlu_tagih": hidup and any(x["ditanggung"] == "pelanggan" and x["amount"] > 0 and not x.get("nota") and not x["pesanan_batal"] for x in baris)})
    return out


async def daftar(cakupan: Dict[str, Any], *, kelompok: str = "", dari: str = "", sampai: str = "", q: str = "", page: int = 1,
                 page_size: int = 25) -> Dict[str, Any]:
    import re

    from pagination import envelope
    syarat: List[Dict[str, Any]] = [cakupan]
    if dari or sampai:
        syarat.append({"tanggal": {**({"$gte": dari[:10]} if dari else {}), **({"$lte": sampai[:10]} if sampai else {})}})
    if q.strip():
        pola = {"$regex": re.escape(q.strip()), "$options": "i"}
        syarat.append({"$or": [{k: pola} for k in ("sumber.number", "pengangkut", "nomor_tagihan", "rincian.order_number", "rincian.customer_name",
                                                   "rincian.shipment_nos")]})
    rows = await lengkapi(await db[COLL].find({"$and": syarat}, {"_id": 0}).sort([("tanggal", -1), ("id", 1)]).to_list(None))
    pilih = {"dokumen": lambda r: r["perlu_dokumen"], "tagih": lambda r: r["perlu_tagih"], "batal": lambda r: r["status"] == "batal",
             "": lambda r: r["status"] != "batal"}
    hitung = {k or "semua": sum(1 for r in rows if f(r)) for k, f in pilih.items()}
    cocok = [r for r in rows if pilih.get(kelompok, pilih[""])(r)]
    return {**envelope(cocok[(page - 1) * page_size:page * page_size], len(cocok), page, page_size), "counts": hitung,
            "total_amount": round(sum(r["amount"] for r in cocok), 2)}


async def per_pengiriman(ids: List[str]) -> Dict[str, float]:
    """{pengiriman: ongkir yang tercatat dibayar untuknya}, dibaca riwayat pengiriman."""
    out: Dict[str, float] = {}
    async for d in db[COLL].find({"status": "dicatat", "rincian.logistics_id": {"$in": ids}}, {"_id": 0, "rincian": 1}):
        for r in d["rincian"]:
            out[r["logistics_id"]] = round(out.get(r["logistics_id"], 0.0) + r["amount"], 2)
    return out


async def per_pesanan(order_ids: List[str]) -> Dict[str, Dict[str, float]]:
    """{pesanan: {ongkir, belum_ditagih}}, dibaca laporan untung per pesanan. `ongkir` = biaya kita: yang ditanggung KN, ditambah
    yang ditanggung pelanggan tetapi belum ditagihkan (`belum_ditagih`), karena sampai ditagih uangnya keluar dari kita."""
    out: Dict[str, Dict[str, float]] = {}
    async for d in db[COLL].find({"status": "dicatat", "rincian.order_id": {"$in": order_ids}}, {"_id": 0, "rincian": 1}):
        for r in d["rincian"]:
            if r["order_id"] not in order_ids:
                continue
            nota = r.get("nota") or {}
            belum = 0.0 if r["ditanggung"] == "kn" else max(r["amount"] - (0.0 if nota.get("batal") else float(nota.get("net") or 0)), 0.0)
            biaya = r["amount"] if r["ditanggung"] == "kn" else belum
            if biaya > EPS:
                x = out.setdefault(r["order_id"], {"ongkir": 0.0, "belum_ditagih": 0.0})
                x["ongkir"], x["belum_ditagih"] = round(x["ongkir"] + biaya, 2), round(x["belum_ditagih"] + belum, 2)
    return out
