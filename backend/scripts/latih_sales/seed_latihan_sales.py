"""LATIHAN SALES (17 Des 2026) — skenario SETENGAH JALAN untuk akun Ayu Marketing (`user_sales_01`, PT Sukacita).

Tiap skenario punya toko sendiri ("Latihan Sales · …", pemegang = Ayu) dan dokumen yang sudah berjalan sampai titik
tertentu, sehingga sales tinggal melanjutkan di kelas:

  a  toko baru belum terverifikasi          f  pesanan terkirim sebagian + backorder
  b  toko siap dipesan (terverifikasi)      g  pesanan sample berjalan (sudah diteruskan ke gudang)
  c  pesanan baru, belum diajukan           h  pesanan terkirim, tagihan JATUH TEMPO hari ini
  d  pesanan menunggu persetujuan harga     i  pesanan terkirim, tagihan LEWAT TEMPO
  e  pesanan siap kirim (sudah dipick)      j  pesanan terkirim & LUNAS (omzet/komisi Ayu)
  k  pesanan khusus (OD) diajukan Ayu, menunggu persetujuan Manajer
  l  pesanan khusus (OD) disetujui & sudah diteruskan ke R&D (sample labdip berjalan)

Semua dokumen dibuat lewat ENDPOINT RESMI (klien ASGI dalam-proses, `scripts/demo_api.Session`), sebagai peran yang
semestinya: Ayu untuk langkah sales, Admin Sales / Manajer / Gudang / Finance / Admin Sample untuk langkah mereka. Sesi
peran = dokumen `sessions` SEMENTARA (bertanda `latih_sales_seed`, dihapus di akhir) — tidak ada login dengan sandi.

Satu-satunya ubahan langsung: skenario h & i (tanggal surat jalan ke belakang supaya tagihan jatuh tempo hari ini /
lewat tempo) — tanggal surat jalan, jurnal kirimnya, dan tanggal pesanan digeser konsisten, lalu jadwal tagihan
dibangun ulang oleh `billing_schedule_service.sync_order` (rumus resmi: tanggal surat jalan + termin).

  python scripts/latih_sales/seed_latihan_sales.py              # CEK (bawaan): rencana + prasyarat, tanpa menulis
  python scripts/latih_sales/seed_latihan_sales.py --terapkan   # buat skenario yang belum ada (idempoten)
"""
import argparse
import asyncio
import re
import secrets
import struct
import sys
import traceback
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]          # backend/
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from core_utils import new_id, now_iso  # noqa: E402
from db import db  # noqa: E402
from scripts.demo_api import ApiError, Session  # noqa: E402

KSC = "ent_ksc"
AYU = "user_sales_01"
FLAG = "latihan_sales_2026_12"            # dokumen `migrations` penanda per skenario
TANDA = "LATIHAN_SALES_2026_12"           # `training_batch` pada toko & pesanan latihan (pelacakan/pembersihan)
SESI = "latih_sales_seed"                 # penanda sesi sementara
AWALAN = "Latihan Sales · "
WIB = timezone(timedelta(hours=7))
KOLEKSI_HITUNG = ("customers", "sales_orders", "special_orders", "md_samples", "design_requests", "shipments", "journal_entries", "payment_plans", "ar_receipts",
                  "wms_tasks", "incentive_facts", "sessions")

# Peran → akun pilihan (email) lalu cadangan: akun aktif pertama ber-peran itu yang berhak atas PT Sukacita.
PERAN = {
    "sales": ("sales@kainnusantara.id", "sales"),
    "salesadmin": ("salesadmin@kainnusantara.id", "sales_admin"),
    "manager": ("manager@kainnusantara.id", "manager"),
    "warehouse": ("warehouse@kainnusantara.id", "warehouse"),
    "finance": ("finance@kainnusantara.id", "finance"),
    "sampleadmin": ("sampleadmin@kainnusantara.id", "sample_admin"),
    "admin": ("admin@kainnusantara.id", "admin"),   # hanya bila OD butuh tingkat persetujuan Direksi (skenario l)
}

# key, nama toko, PIC, kota, alamat, termin, telepon
TOKO = {
    "a": ("Toko Kain Melati Bandung", "Bu Rina", "Bandung", "Jl. Otto Iskandardinata No. 118, Bandung", "NET30"),
    "b": ("Toko Tekstil Cahaya Cimahi", "Pak Darman", "Cimahi", "Jl. Raya Cibabat No. 45, Cimahi", "NET30"),
    "c": ("Butik Anggrek Garut", "Bu Wulan", "Garut", "Jl. Ciledug No. 27, Garut", "NET30"),
    "d": ("Konveksi Sinar Jaya Tasikmalaya", "Pak Hendra", "Tasikmalaya", "Jl. HZ Mustofa No. 210, Tasikmalaya", "NET30"),
    "e": ("Toko Kain Sumber Rezeki Cirebon", "Bu Lilis", "Cirebon", "Jl. Pekiringan No. 63, Cirebon", "NET30"),
    "f": ("Grosir Kain Mutiara Sukabumi", "Pak Asep", "Sukabumi", "Jl. Ahmad Yani No. 88, Sukabumi", "NET30"),
    "g": ("Rumah Jahit Kenanga Bogor", "Bu Sari", "Bogor", "Jl. Suryakencana No. 152, Bogor", "NET30"),
    "h": ("Toko Kain Berkah Purwakarta", "Pak Ujang", "Purwakarta", "Jl. Kapten Halim No. 34, Purwakarta", "NET7"),
    "i": ("Konveksi Bintang Karawang", "Bu Neneng", "Karawang", "Jl. Tuparev No. 301, Karawang", "NET7"),
    "j": ("Toko Kain Lestari Subang", "Pak Yayan", "Subang", "Jl. Otto Iskandardinata No. 71, Subang", "NET30"),
    "k": ("Konveksi Seragam Mandiri Bekasi", "Pak Rahmat", "Bekasi", "Jl. Ir. H. Juanda No. 156, Bekasi", "NET30"),
    "l": ("Butik Batik Sekar Majalengka", "Bu Euis", "Majalengka", "Jl. KH Abdul Halim No. 49, Majalengka", "NET30"),
}

JUDUL = {
    "a": "Toko baru belum terverifikasi (sales melengkapi foto & lokasi)",
    "b": "Toko siap dipesan (terverifikasi, alamat & termin NET30)",
    "c": "Pesanan baru (stok sudah dipegang) — belum diajukan/divalidasi",
    "d": "Pesanan menunggu persetujuan harga khusus (diskon > 10%)",
    "e": "Pesanan sudah dialokasi & dipick — siap kirim",
    "f": "Pesanan terkirim sebagian + sisa backorder",
    "g": "Pesanan sample (gratis) sudah diteruskan ke gudang",
    "h": "Pesanan terkirim, tagihan NET7 jatuh tempo HARI INI",
    "i": "Pesanan terkirim, tagihan NET7 LEWAT TEMPO",
    "j": "Pesanan terkirim & LUNAS (omzet/komisi Ayu)",
    "k": "Pesanan khusus (motif pelanggan, printing) diajukan — menunggu persetujuan Manajer",
    "l": "Pesanan khusus (warna baru, labdip) disetujui — sample R&D berjalan",
}
URUTAN = list(TOKO)
GESER_HARI = {"h": 7, "i": 16}            # surat jalan h = hari ini − 7 (NET7 → jatuh tempo hari ini); i = − 16


def log(msg: str) -> None:
    print(msg, flush=True)


def hari_ini() -> datetime:
    return datetime.now(WIB)


def tgl(n: int = 0) -> str:
    return (hari_ini() + timedelta(days=n)).strftime("%Y-%m-%d")


def nama_toko(k: str) -> str:
    return AWALAN + TOKO[k][0]


def png_foto() -> bytes:
    """Foto toko tiruan (PNG 96×64 polos) — cukup untuk lolos pemeriksaan berkas unggahan."""
    w, h = 96, 64
    raw = b"".join(b"\x00" + bytes((200, 160, 90)) * w for _ in range(h))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


# ─── Sesi sementara per peran ───────────────────────────────────────────────────────────────────────────────────────
class Sesi:
    def __init__(self) -> None:
        import httpx
        from server import app
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 50000)),
                                        base_url="http://latih-sales.local", timeout=600)
        self._s: Dict[str, Session] = {}
        self.akun: Dict[str, Dict[str, Any]] = {}

    async def __call__(self, peran: str) -> Session:
        if peran in self._s:
            return self._s[peran]
        user = self.akun.get(peran) or await cari_akun(peran)
        if not user:
            raise RuntimeError(f"Tidak ada akun aktif untuk peran {peran}.")
        token = secrets.token_urlsafe(32)
        await db.sessions.insert_one({"id": new_id("session"), "token": token, "user_id": user["id"],
                                      "created_at": now_iso(), SESI: True,
                                      "expires_at": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()})
        self._s[peran] = Session(self.client, token, user)
        return self._s[peran]

    async def unggah(self, peran: str, path: str, files: Dict[str, Any], data: Dict[str, str]) -> Any:
        s = await self(peran)
        self.client.cookies.clear()
        r = await self.client.post(f"/api{path}", files=files, data=data,
                                   headers={"Authorization": f"Bearer {s.token}", "X-Entity-Id": KSC})
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except Exception:  # noqa: BLE001
                detail = r.text
            raise ApiError("POST", path, r.status_code, detail)
        return r.json()

    async def tutup(self) -> None:
        await db.sessions.delete_many({SESI: True})
        await self.client.aclose()


async def cari_akun(peran: str) -> Optional[Dict[str, Any]]:
    email, role = PERAN[peran]
    proj = {"_id": 0, "password_hash": 0}
    if peran == "sales":
        return await db.users.find_one({"id": AYU, "status": "active"}, proj)
    u = await db.users.find_one({"email": email, "status": "active", "allowed_entity_ids": KSC}, proj)
    if u:
        return u
    return await db.users.find_one({"role": role, "status": "active", "allowed_entity_ids": KSC,
                                    "training_batch": {"$exists": False}}, proj, sort=[("created_at", 1)])


# ─── Prasyarat: produk & roll ────────────────────────────────────────────────────────────────────────────────────────
ROLL_BEBAS = {"owner_entity_id": KSC, "status": "available", "grade": "A", "stage": "finished", "reserved_ref": None,
              "length_reserved": {"$in": [None, 0]}, "quality_class": {"$ne": "bs"}}


async def produk_berstok(n: int = 12, min_roll: int = 20) -> List[Dict[str, Any]]:
    """Produk jadi PT Sukacita (harga PT aktif, produk aktif & produksi) dengan banyak roll bebas di satu gudang."""
    rows = await db.inventory_rolls.aggregate([
        {"$match": {**ROLL_BEBAS, "line_code": {"$in": ["woven", "printing"]}}},
        {"$group": {"_id": {"p": "$product_id", "w": "$warehouse_id"}, "n": {"$sum": 1}}},
        {"$match": {"n": {"$gte": min_roll}}}, {"$sort": {"n": -1}}, {"$limit": 80}]).to_list(80)
    out, seen = [], set()
    for r in rows:
        pid = r["_id"]["p"]
        if pid in seen:
            continue
        p = await db.products.find_one({"id": pid, "status": "active"}, {"_id": 0})
        if not p or (p.get("lifecycle") or "produksi") != "produksi" or p.get("special_order_id") or p.get("exclusive"):
            continue
        if not await db.entity_prices.find_one({"entity_id": KSC, "product_id": pid, "status": "active"}, {"_id": 1}):
            continue
        seen.add(pid)
        out.append({**p, "_wh": r["_id"]["w"], "_rolls": r["n"]})
        if len(out) >= n:
            break
    return out


async def produk_kosong(berstok_ids: List[str]) -> Optional[Dict[str, Any]]:
    """Produk jadi aktif berharga (harga umum) yang TIDAK punya roll di PT Sukacita (baris backorder skenario f)."""
    async for p in db.products.find({"status": "active", "stage": "finished", "line_code": {"$in": ["woven", "printing"]},
                                     "price": {"$gt": 0}}, {"_id": 0}).sort("sku", 1):
        pid = p["id"]
        if pid in berstok_ids:
            continue
        if (p.get("lifecycle") or "produksi") != "produksi" or p.get("special_order_id") or p.get("exclusive"):
            continue
        if await db.inventory_rolls.find_one({"product_id": pid, "owner_entity_id": KSC,
                                              "status": {"$in": ["available", "reserved"]}}, {"_id": 1}):
            continue
        return p
    return None


async def produk_berkomisi() -> Optional[Dict[str, Any]]:
    """Produk ber-tarif insentif aktif (kategori di `incentive_rates`) dengan roll bebas PT Sukacita — untuk skenario j,
    supaya komisi Ayu tidak Rp 0. Tidak ada → None (j memakai produk biasa; komisi tampil Rp 0, omzet tetap tampil)."""
    kat = [r["category"] for r in await db.incentive_rates.find(
        {"status": "active", "entity_id": {"$in": ["all", KSC]}, "category": {"$nin": [None, ""]}},
        {"_id": 0, "category": 1}).to_list(100)]
    if not kat:
        return None
    pids = [p["id"] for p in await db.products.find({"status": "active", "category": {"$in": kat}, "price": {"$gt": 0}},
                                                     {"_id": 0, "id": 1}).to_list(500)]
    rows = await db.inventory_rolls.aggregate([
        {"$match": {**ROLL_BEBAS, "product_id": {"$in": pids}}},
        {"$group": {"_id": {"p": "$product_id", "w": "$warehouse_id"}, "n": {"$sum": 1}}},
        {"$sort": {"n": -1}}, {"$limit": 10}]).to_list(10)
    for r in rows:
        p = await db.products.find_one({"id": r["_id"]["p"]}, {"_id": 0})
        if p and (p.get("lifecycle") or "produksi") == "produksi" and not p.get("special_order_id") and not p.get("exclusive"):
            return {**p, "_wh": r["_id"]["w"], "_rolls": r["n"]}
    return None


async def roll_untuk(p: Dict[str, Any], n: int) -> List[Dict[str, Any]]:
    return await db.inventory_rolls.find({**ROLL_BEBAS, "product_id": p["id"], "warehouse_id": p["_wh"]},
                                         {"_id": 0, "id": 1, "roll_no": 1, "length_remaining": 1}
                                         ).sort("created_at", 1).to_list(n)


def baris_roll(p: Dict[str, Any], rolls: List[Dict[str, Any]], **lain: Any) -> Dict[str, Any]:
    q = round(sum(float(r["length_remaining"]) for r in rolls), 2)
    return {"product_id": p["id"], "quantity": q, "unit": p.get("base_unit") or "yard", "purchase_mode": "roll",
            "roll_lines": [{"roll_id": r["id"], "take_qty": r["length_remaining"]} for r in rolls],
            "qty_rolls": len(rolls), **lain}


# ─── Langkah bersama ─────────────────────────────────────────────────────────────────────────────────────────────────
class Ctx:
    def __init__(self, sesi: Sesi, produk: List[Dict[str, Any]], kosong: Optional[Dict[str, Any]],
                 komisi: Optional[Dict[str, Any]] = None):
        self.sesi, self.produk, self.kosong, self.komisi = sesi, produk, kosong, komisi
        self.state: Dict[str, Any] = {}

    def prod(self, k: str) -> Dict[str, Any]:
        if k == "j" and self.komisi:
            return self.komisi
        return self.produk[URUTAN.index(k) % len(self.produk)]

    async def simpan(self, k: str, **isi: Any) -> None:
        self.state.setdefault(k, {}).update(isi)
        await db.migrations.update_one({"id": FLAG}, {"$set": {f"progres.{k}": self.state[k], "updated_at": now_iso()}},
                                       upsert=True)

    async def toko(self, k: str) -> Dict[str, Any]:
        """Toko latihan skenario k — dibuat AYU lewat `POST /customers` (pemegang = Ayu), dipakai ulang bila sudah ada."""
        c = await db.customers.find_one({"name": nama_toko(k)}, {"_id": 0})
        if not c:
            nama, pic, kota, alamat, termin = TOKO[k]
            net = int(re.sub(r"\D", "", termin) or 30)
            ayu = await self.sesi("sales")
            c = await ayu.post("/customers", {
                "name": nama_toko(k), "pic_name": pic, "phone": f"08122017{URUTAN.index(k) + 10:04d}",
                "city": kota, "address": alamat, "province": "Jawa Barat", "country": "Indonesia",
                "segment": "Retail", "entity_id": KSC, "alasan_kembar": "Toko latihan sales (data latihan kelas)",
                "payment_profile": {"allowed_methods": ["tunai", "tempo"], "default_method": "tempo", "term_days": net}},
                entity=KSC)
            c = await db.customers.find_one({"id": c["id"]}, {"_id": 0})
        await db.customers.update_one({"id": c["id"]}, {"$set": {"training_batch": TANDA, "training_skenario": k}})
        await self.simpan(k, toko=c["name"], toko_id=c["id"])
        return c

    async def verifikasi(self, k: str, c: Dict[str, Any]) -> None:
        """Ayu mengirim foto & lokasi toko, Manajer memutus terverifikasi (dua orang berbeda)."""
        st = (c.get("verification") or {}).get("status") or "belum"
        if st == "terverifikasi":
            return
        if st != "menunggu":
            await self.sesi.unggah("sales", f"/customers/{c['id']}/verification",
                                   {"file": ("foto-depan-toko.png", png_foto(), "image/png")},
                                   {"lat": "-6.8722", "lng": "107.5425", "accuracy_m": "12",
                                    "captured_at": hari_ini().isoformat()})
        mgr = await self.sesi("manager")
        await mgr.post(f"/customers/{c['id']}/verification/decide",
                       {"hasil": "terverifikasi", "note": "Foto depan toko dan titik lokasi sesuai (latihan)."}, entity=KSC)

    async def pesanan(self, k: str, c: Dict[str, Any], items: List[Dict[str, Any]], **lain: Any) -> Dict[str, Any]:
        """SO dibuat AYU (`POST /sales-orders`); id disimpan segera supaya jalan ulang tidak menggandakan."""
        sid = (self.state.get(k) or {}).get("so_id")
        if sid:
            return await db.sales_orders.find_one({"id": sid}, {"_id": 0})
        ayu = await self.sesi("sales")
        body = {"customer_id": c["id"], "shipping_address_id": ((c.get("addresses") or [{}])[0]).get("id", ""),
                "items": items, "entity_id": KSC, "payment_term_code": TOKO[k][4], "allow_backorder": False,
                "confirm_mixed_lot": True, "delivery_date": tgl(3), **lain}
        so = await ayu.post("/sales-orders", body, entity=KSC)
        await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"training_batch": TANDA, "training_skenario": k}})
        await self.simpan(k, so=so.get("number"), so_id=so["id"])
        return so

    async def so(self, oid: str) -> Dict[str, Any]:
        return await db.sales_orders.find_one({"id": oid}, {"_id": 0})

    async def majukan(self, oid: str, sampai: str) -> Dict[str, Any]:
        """Majukan SO dari status sekarang: periksa Admin Sales → (ajukan) → setuju Manajer → konfirmasi → pick →
        kirim → diterima. `sampai`: diajukan | dikonfirmasi | dipick | dikirim | diterima."""
        sa, mgr = await self.sesi("salesadmin"), await self.sesi("manager")
        so = await self.so(oid)
        if so["status"] in ("reserved", "waiting_stock", "draft", "waiting_approval") and not so.get("verified_at") \
                and not (so.get("verification") or {}).get("verified"):
            try:
                await sa.post(f"/sales-orders/{oid}/review-release", {"note": "Alamat, termin & isi pesanan lengkap (latihan)", "hold": True},
                              entity=KSC)
            except ApiError as e:
                log(f"      (periksa admin: {str(e.detail)[:160]})")
            so = await self.so(oid)
        if sampai == "diajukan":
            if so["status"] != "waiting_approval":
                await (await self.sesi("sales")).post(f"/sales-orders/{oid}/submit-for-approval", {}, entity=KSC)
            return await self.so(oid)
        if so["status"] in ("reserved", "waiting_stock", "waiting_approval"):
            if so["status"] != "waiting_approval" and (so.get("approval_required") or so.get("pending_approvals")):
                try:
                    await sa.post(f"/sales-orders/{oid}/submit-for-approval", {}, entity=KSC)
                except ApiError as e:
                    log(f"      (ajukan: {str(e.detail)[:160]})")
            await mgr.post(f"/sales-orders/{oid}/approve", {"note": "Disetujui (latihan)"}, entity=KSC)
            so = await self.so(oid)
        if so["status"] == "approved":
            await sa.post(f"/sales-orders/{oid}/review-release", {}, entity=KSC)
            so = await self.so(oid)
        if sampai == "dikonfirmasi":
            return so
        wh = await self.sesi("warehouse")
        if so["status"] in ("confirmed", "partially_picked"):
            picked: set = set()
            for t in await db.wms_tasks.find({"order_id": oid, "flow_type": "outbound"}, {"_id": 0}).to_list(50):
                try:
                    await wh.post(f"/outbound/tasks/{t['id']}/release", {}, entity=KSC)
                except ApiError:
                    pass
                need = float(t.get("quantity") or 0) - float(t.get("picked_qty") or 0)
                for r in await db.inventory_rolls.find({"reserved_ref.id": oid, "product_id": t.get("product_id"),
                                                        "warehouse_id": t.get("warehouse_id")},
                                                       {"_id": 0, "id": 1, "roll_no": 1, "length_remaining": 1,
                                                        "status": 1}).to_list(500):
                    if need <= 0.01 or r["id"] in picked or r.get("status") == "picked":
                        continue
                    await wh.call("POST", f"/outbound/tasks/{t['id']}/scan-pick", json={}, entity=KSC,
                                  params={"roll_id": r.get("roll_no") or r["id"]})
                    picked.add(r["id"])
                    need -= float(r.get("length_remaining") or 0)
            so = await self.so(oid)
        if sampai == "dipick":
            return so
        if so["status"] in ("picked", "partially_picked"):
            # Roll latihan belum bertag RFID → Final Loading Check lewat pengecualian berizin (tercatat audit).
            await mgr.post(f"/outbound/so/{oid}/loading-check/override",
                           {"reason": "Data latihan sales: roll belum bertag RFID, muatan dicek manual"}, entity=KSC)
            for t in await db.wms_tasks.find({"order_id": oid, "flow_type": "outbound"}, {"_id": 0}).to_list(50):
                if float(t.get("picked_qty") or 0) <= 0.01 or t.get("status") in ("dispatched", "done", "completed"):
                    continue
                try:
                    await wh.post(f"/outbound/tasks/{t['id']}/dispatch", {}, entity=KSC)
                except ApiError as e:
                    log(f"      (kirim tugas {t.get('id')}: {str(e.detail)[:160]})")
            so = await self.so(oid)
        if sampai == "diterima" and so["status"] == "shipped":
            await sa.post(f"/sales-orders/{oid}/mark-delivered", {}, entity=KSC)
            so = await self.so(oid)
        return so


# ─── Penggeseran tanggal (h, i) ──────────────────────────────────────────────────────────────────────────────────────
def _geser_teks(v: Any, lama: List[str], baru: str) -> Any:
    if isinstance(v, str):
        for d in lama:
            if v.startswith(d):
                return baru + v[len(d):]
    return v


async def geser_tanggal(oid: str, hari: int) -> Dict[str, Any]:
    """Tanggal surat jalan pesanan + jurnal kirimnya + tanggal pesanan dimundurkan `hari` hari (tanggal yang sama untuk
    semua; jam dibiarkan), lalu jadwal tagihan dibangun ulang dengan rumus resmi. Hanya isian tanggal bernilai HARI INI
    (UTC/WIB) yang diganti — isian lain tidak disentuh."""
    from services import billing_schedule_service as bss
    from services import customer_balance_service as cbs
    target = tgl(-hari)
    lama = sorted({tgl(0), datetime.now(timezone.utc).strftime("%Y-%m-%d")})
    tutup = await db.period_closings.find_one({"entity_id": {"$in": [KSC, "all", None]}, "status": "closed",
                                               "period_start": {"$lte": target}, "period_end": {"$gte": target}})
    if tutup:
        raise RuntimeError(f"Periode {target} sudah ditutup — tanggal tidak digeser.")
    ubah: Dict[str, int] = {}

    async def geser_dok(coll: str, q: Dict[str, Any]) -> None:
        async for d in db[coll].find(q, {"_id": 1}):
            full = await db[coll].find_one({"_id": d["_id"]})
            sets = {k: _geser_teks(v, lama, target) for k, v in full.items()
                    if k != "_id" and isinstance(v, str) and _geser_teks(v, lama, target) != v}
            hist = full.get("status_history")
            if isinstance(hist, list):
                baru = [{kk: _geser_teks(vv, lama, target) for kk, vv in h.items()} if isinstance(h, dict) else h
                        for h in hist]
                if baru != hist:
                    sets["status_history"] = baru
            if sets:
                await db[coll].update_one({"_id": d["_id"]}, {"$set": sets})
                ubah[coll] = ubah.get(coll, 0) + 1

    so = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    sj_ids = [s["id"] for s in await db.shipments.find({"order_id": oid}, {"_id": 0, "id": 1}).to_list(50)]
    await geser_dok("sales_orders", {"id": oid})
    await geser_dok("shipments", {"order_id": oid})
    await geser_dok("journal_entries", {"source_id": {"$in": sj_ids + [oid]}})
    await geser_dok("wms_tasks", {"order_id": oid})
    await geser_dok("payment_codes", {"order_id": oid})
    await bss.sync_order(oid, alasan="latihan sales: tanggal surat jalan digeser")
    from services import payment_plan_service as plans
    plan = await plans.get_active("sales_order", oid) or {}
    due = sorted({ln.get("due_date") for ln in plan.get("lines") or [] if ln.get("due_date")})
    if len(due) == 1:   # kode bayar surat jalan ikut jatuh tempo jadwal tagihan yang baru
        r = await db.payment_codes.update_many({"order_id": oid, "due_date": {"$exists": True, "$ne": due[0]}},
                                               {"$set": {"due_date": due[0]}})
        if r.modified_count:
            ubah["payment_codes.due_date"] = r.modified_count
    await cbs.refresh_safe(so["customer_id"], so["entity_id"])
    return {"tanggal_surat_jalan": target, "jatuh_tempo": due, "dokumen_diubah": ubah}


# ─── Skenario ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def sk_a(cx: Ctx) -> Dict[str, Any]:
    c = await cx.toko("a")
    return {"toko": c["name"], "verifikasi": (c.get("verification") or {}).get("status") or "belum"}


async def sk_b(cx: Ctx) -> Dict[str, Any]:
    c = await cx.toko("b")
    await cx.verifikasi("b", c)
    c = await db.customers.find_one({"id": c["id"]}, {"_id": 0})
    return {"toko": c["name"], "verifikasi": (c.get("verification") or {}).get("status")}


async def _so_roll(cx: Ctx, k: str, n_roll: int = 1, **baris: Any) -> Dict[str, Any]:
    c = await cx.toko(k)
    if k not in ("a",):
        await cx.verifikasi(k, c)
        c = await db.customers.find_one({"id": c["id"]}, {"_id": 0})
    if (cx.state.get(k) or {}).get("so_id"):
        return await cx.so(cx.state[k]["so_id"])
    p = cx.prod(k)
    rolls = await roll_untuk(p, n_roll)
    if len(rolls) < n_roll:
        raise RuntimeError(f"roll bebas {p.get('sku')} kurang ({len(rolls)}/{n_roll})")
    return await cx.pesanan(k, c, [baris_roll(p, rolls, **baris)])


def ringkas_so(so: Dict[str, Any]) -> Dict[str, Any]:
    return {"so": so.get("number"), "status": so.get("status"), "sub_status": so.get("sub_status"),
            "total": round(float(so.get("grand_total") or 0), 2), "termin": so.get("payment_term_code")}


async def sk_c(cx: Ctx) -> Dict[str, Any]:
    so = await _so_roll(cx, "c", 1)
    return ringkas_so(await cx.so(so["id"]))


async def sk_d(cx: Ctx) -> Dict[str, Any]:
    p = cx.prod("d")
    harga = float((await db.entity_prices.find_one({"entity_id": KSC, "product_id": p["id"], "status": "active"},
                                                   {"_id": 0, "sell_price": 1}) or {}).get("sell_price") or p.get("price") or 0)
    minta = round(harga * 0.85)
    so = await _so_roll(cx, "d", 2, requested_price=minta,
                        special_price_reason="Toko minta diskon 15% untuk ambil 2 roll sekaligus (latihan)")
    so = await cx.majukan(so["id"], "diajukan")
    return {**ringkas_so(so), "harga_normal": harga, "harga_diminta": minta}


async def sk_e(cx: Ctx) -> Dict[str, Any]:
    so = await _so_roll(cx, "e", 2)
    return ringkas_so(await cx.majukan(so["id"], "dipick"))


async def sk_f(cx: Ctx) -> Dict[str, Any]:
    c = await cx.toko("f")
    await cx.verifikasi("f", c)
    c = await db.customers.find_one({"id": c["id"]}, {"_id": 0})
    if not (cx.state.get("f") or {}).get("so_id"):
        p = cx.prod("f")
        rolls = await roll_untuk(p, 1)
        kosong = cx.kosong
        if not kosong:
            raise RuntimeError("tidak ada produk tanpa stok untuk baris backorder")
        items = [baris_roll(p, rolls), {"product_id": kosong["id"], "quantity": 150, "unit": kosong.get("base_unit") or "yard"}]
        so = await cx.pesanan("f", c, items, allow_backorder=True)
    so = await cx.majukan(cx.state["f"]["so_id"], "dikirim")
    return {**ringkas_so(so), "backorder": [{"produk": b.get("product_name"), "qty": b.get("backorder_qty")}
                                            for b in so.get("backorders") or []]}


async def sk_g(cx: Ctx) -> Dict[str, Any]:
    c = await cx.toko("g")
    await cx.verifikasi("g", c)
    c = await db.customers.find_one({"id": c["id"]}, {"_id": 0})
    p = cx.prod("g")
    so = await cx.pesanan("g", c, [{"product_id": p["id"], "quantity": 2, "unit": p.get("base_unit") or "yard",
                                    "is_sample": True, "sample_kind": "standard"}],
                          order_type="sample", sample_billing="free")
    so = await cx.so(so["id"])
    if so["status"] == "approved":
        await (await cx.sesi("sampleadmin")).post(f"/sample-orders/{so['id']}/confirm", {}, entity=KSC)
    return ringkas_so(await cx.so(so["id"]))


async def _terkirim(cx: Ctx, k: str) -> Dict[str, Any]:
    so = await _so_roll(cx, k, 1)
    return await cx.majukan(so["id"], "diterima")


async def sk_h(cx: Ctx) -> Dict[str, Any]:
    so = await _terkirim(cx, "h")
    if not (cx.state.get("h") or {}).get("geser"):
        await cx.simpan("h", geser=await geser_tanggal(so["id"], GESER_HARI["h"]))
    return {**ringkas_so(await cx.so(so["id"])), **cx.state["h"]["geser"]}


async def sk_i(cx: Ctx) -> Dict[str, Any]:
    so = await _terkirim(cx, "i")
    if not (cx.state.get("i") or {}).get("geser"):
        await cx.simpan("i", geser=await geser_tanggal(so["id"], GESER_HARI["i"]))
    return {**ringkas_so(await cx.so(so["id"])), **cx.state["i"]["geser"]}


async def sk_j(cx: Ctx) -> Dict[str, Any]:
    so = await _terkirim(cx, "j")
    so = await cx.so(so["id"])
    if so.get("payment_status") != "paid":
        bank = await db.bank_accounts.find_one({"entity_id": KSC, "account_type": "bank", "is_active": {"$ne": False}},
                                               {"_id": 0, "id": 1}, sort=[("created_at", 1)])
        fin = await cx.sesi("finance")
        total = round(float(so.get("grand_total") or 0), 2)
        body = {"customer_id": so["customer_id"], "amount": total, "method": "transfer", "entity_id": KSC,
                "reference_no": f"TRF-LATIH-{so['number'][-5:]}", "notes": f"Pelunasan {so['number']} (latihan sales)",
                "allocations": [{"order_id": so["id"], "amount": total}]}
        if bank:
            body["account_id"] = bank["id"]
        rc = await fin.post("/ar-receipts", body, entity=KSC)
        await cx.simpan("j", kwitansi=rc.get("number") or (rc.get("receipt") or {}).get("number"))
        so = await cx.so(so["id"])
    return {**ringkas_so(so), "pembayaran": so.get("payment_status"), "kwitansi": cx.state["j"].get("kwitansi")}


async def _pesanan_khusus(cx: Ctx, k: str, judul: str, items: List[Dict[str, Any]], catatan: str) -> Dict[str, Any]:
    """OD dibuat & DIAJUKAN oleh AYU (`POST /special-orders`, `submit_for_approval`); id disimpan segera."""
    c = await cx.toko(k)
    await cx.verifikasi(k, c)
    c = await db.customers.find_one({"id": c["id"]}, {"_id": 0})
    oid = (cx.state.get(k) or {}).get("od_id")
    if oid:
        return await db.special_orders.find_one({"id": oid}, {"_id": 0})
    ayu = await cx.sesi("sales")
    od = await ayu.post("/special-orders", {
        "customer_id": c["id"], "title": judul, "entity_id": KSC, "detail_level": "reference",
        "reference_notes": catatan, "items": items, "expected_delivery": tgl(30),
        "shipping_address_id": ((c.get("addresses") or [{}])[0]).get("id", ""), "notes": catatan,
        "submit_for_approval": True}, entity=KSC)
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"training_batch": TANDA, "training_skenario": k}})
    await cx.simpan(k, od=od.get("number"), od_id=od["id"])
    return await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})


def ringkas_od(od: Dict[str, Any]) -> Dict[str, Any]:
    return {"od": od.get("number"), "status": od.get("status"), "approval": od.get("approval_status"),
            "total_target": round(float(od.get("total_amount") or 0), 2),
            "design_request": od.get("design_request_id") or "",
            "sample": ", ".join(od.get("sample_numbers") or [])}


async def sk_k(cx: Ctx) -> Dict[str, Any]:
    od = await _pesanan_khusus(cx, "k", "Kain seragam motif logo pelanggan", [{
        "source_type": "customer_reference", "description": "Printing motif logo perusahaan pelanggan di kain dasar putih",
        "request_types": ["printing"], "quantity": 300, "unit": "meter", "target_price": 28000,
        "notes": "File logo dikirim pelanggan lewat WA; warna biru dongker & kuning"}],
        "Pelanggan minta kain seragam dengan motif logo sendiri, 300 m (latihan)")
    if od.get("status") != "pending_approval":
        raise RuntimeError(f"OD {od.get('number')} berstatus {od.get('status')} — bukan menunggu persetujuan "
                           "(Aturan Persetujuan pesanan khusus menyetujui otomatis?)")
    return ringkas_od(od)


async def sk_l(cx: Ctx) -> Dict[str, Any]:
    p = cx.prod("l")
    od = await _pesanan_khusus(cx, "l", f"{p.get('name')} warna khusus", [{
        "source_type": "parent_product", "source_product_id": p["id"],
        "description": f"{p.get('name')} dengan warna hijau botol sesuai potongan kain pelanggan",
        "request_types": ["labdip"], "quantity": 400, "unit": p.get("base_unit") or "yard", "target_price": 23000,
        "notes": "Contoh warna dititipkan pelanggan ke sales"}],
        "Pelanggan minta warna baru di luar katalog, 400 yd (latihan)")
    for peran in ("manager", "admin"):   # tingkat 1 Manajer; tingkat 2 Direksi bila nilainya melewati ambang
        if od.get("status") != "pending_approval":
            break
        await (await cx.sesi(peran)).post(f"/special-orders/{od['id']}/approve",
                                          {"notes": "Disetujui — lanjut labdip ke R&D (latihan)"}, entity=KSC)
        od = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    if od.get("status") in ("draft", "pending_approval", "cancelled"):
        raise RuntimeError(f"OD {od.get('number')} masih {od.get('status')}")
    return ringkas_od(od)


SKENARIO = {"a": sk_a, "b": sk_b, "c": sk_c, "d": sk_d, "e": sk_e, "f": sk_f, "g": sk_g, "h": sk_h, "i": sk_i, "j": sk_j, "k": sk_k, "l": sk_l}


# ─── Cek & jalankan ──────────────────────────────────────────────────────────────────────────────────────────────────
async def hitung() -> Dict[str, int]:
    return {c: await db[c].count_documents({}) for c in KOLEKSI_HITUNG}


async def cek(produk: List[Dict[str, Any]], kosong: Optional[Dict[str, Any]], mig: Dict[str, Any],
              komisi: Optional[Dict[str, Any]] = None) -> bool:
    ok = True
    log("== Prasyarat ==")
    for peran in PERAN:
        u = await cari_akun(peran)
        log(f"  akun {peran:<12} {'OK ' + u['email'] + ' (' + u['role'] + ')' if u else 'TIDAK ADA'}")
        ok &= bool(u)
    for code in ("NET7", "NET30"):
        t = await db.payment_terms.find_one({"code": code}, {"_id": 0, "net_days": 1})
        log(f"  termin {code:<11} {'OK net ' + str(t.get('net_days')) + ' hari' if t else 'TIDAK ADA'}")
        ok &= bool(t)
    log(f"  produk berstok   {len(produk)} produk (≥ 20 roll bebas di satu gudang PT Sukacita)")
    ok &= len(produk) >= 1
    for k in URUTAN:
        if k in ("a", "b", "k"):
            continue
        p = produk[URUTAN.index(k) % len(produk)] if produk else None
        if k == "j" and komisi:
            p = komisi
        if p:
            log(f"    {k}: {p.get('sku')} · {p.get('name')} · {p['_rolls']} roll bebas · gudang {p['_wh']}")
    log(f"  produk ber-tarif komisi (j): {komisi.get('sku') + ' · ' + komisi.get('name') + ' · kategori ' + str(komisi.get('category')) if komisi else 'TIDAK ADA — j memakai produk biasa (komisi Rp 0, omzet tetap tampil)'}")
    log(f"  produk tanpa stok (baris backorder f): {kosong.get('sku') + ' · ' + kosong.get('name') if kosong else 'TIDAK ADA'}")
    bank = await db.bank_accounts.find_one({"entity_id": KSC, "account_type": "bank", "is_active": {"$ne": False}},
                                           {"_id": 0, "name": 1, "bank_name": 1})
    log(f"  rekening bank PT Sukacita (pelunasan j): {bank or 'TIDAK ADA (kwitansi tanpa rekening)'}")
    for k, n in GESER_HARI.items():
        target = tgl(-n)
        tutup = await db.period_closings.find_one({"entity_id": {"$in": [KSC, "all", None]}, "status": "closed",
                                                   "period_start": {"$lte": target}, "period_end": {"$gte": target}})
        log(f"  periode {target} (surat jalan {k}): {'DITUTUP — skenario ' + k + ' akan gagal' if tutup else 'terbuka'}")
        ok &= not tutup
    from services.config_resolver import value_of
    log("== Pengaturan terkait (tidak diubah skrip) ==")
    for key in ("pelanggan.verifikasi_sebelum_order", "pelanggan.wajib_foto_lokasi", "ar.periksa_kredit_pesanan_dibuat",
                "sales.allow_partial_shipment", "payment.wajib_cara_bayar_di_pesanan"):
        try:
            log(f"  {key} = {await value_of(key, {'entity_id': KSC})}")
        except Exception as e:  # noqa: BLE001
            log(f"  {key} = ? ({e})")
    log("== Skenario ==")
    done = mig.get("done") or {}
    for k in URUTAN:
        log(f"  {k}. {'SUDAH ADA' if k in done else 'akan dibuat'} — {JUDUL[k]} — toko \"{nama_toko(k)}\" (PIC {TOKO[k][1]})"
            + (f" — {done[k]}" if k in done else ""))
    return ok


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--terapkan", action="store_true", help="buat skenario yang belum ada (tanpa ini: hanya cek)")
    ap.add_argument("--hanya", default="", help="huruf skenario dipisah koma, mis. c,d")
    a = ap.parse_args()
    log(f"DB: {db.name} · hari ini (WIB) {tgl(0)} · mode {'TERAPKAN' if a.terapkan else 'CEK (tanpa menulis)'}")
    mig = await db.migrations.find_one({"id": FLAG}, {"_id": 0}) or {}
    produk = await produk_berstok()
    kosong = await produk_kosong([p["id"] for p in produk])
    komisi = await produk_berkomisi()
    siap = await cek(produk, kosong, mig, komisi)
    sebelum = await hitung()
    if not a.terapkan:
        log("\nCEK selesai — tidak ada yang diubah. Jalankan dengan --terapkan untuk membuat skenario."
            + ("" if siap else " (PERHATIAN: ada prasyarat yang belum terpenuhi)"))
        return
    pilih = [x.strip() for x in a.hanya.split(",") if x.strip()] or URUTAN
    sesi = Sesi()
    cx = Ctx(sesi, produk, kosong, komisi)
    cx.state = dict(mig.get("progres") or {})
    done = dict(mig.get("done") or {})
    gagal = []
    try:
        for k in pilih:
            if k in done:
                log(f"{k}. dilewati (sudah ada) — {done[k]}")
                continue
            try:
                res = await SKENARIO[k](cx)
                done[k] = res
                await db.migrations.update_one({"id": FLAG}, {"$set": {f"done.{k}": res, "updated_at": now_iso()}},
                                               upsert=True)
                log(f"{k}. OK — {res}")
            except Exception as e:  # noqa: BLE001
                gagal.append(k)
                log(f"{k}. GAGAL — {e}")
                if not isinstance(e, ApiError):
                    traceback.print_exc()
    finally:
        await asyncio.sleep(2)   # tugas latar (notifikasi) selesai dulu
        await sesi.tutup()
    sesudah = await hitung()
    log("\n== Hitungan per koleksi (sebelum → sesudah) ==")
    for c in KOLEKSI_HITUNG:
        log(f"  {c:<18} {sebelum[c]:>7} → {sesudah[c]:>7}  ({sesudah[c] - sebelum[c]:+d})")
    if gagal:
        sys.exit(f"\nSelesai dengan {len(gagal)} skenario gagal: {', '.join(gagal)} (jalankan ulang sesudah diperbaiki)")
    log("\nSELESAI — semua skenario latihan sales siap.")


if __name__ == "__main__":
    asyncio.run(main())
