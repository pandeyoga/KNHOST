"""G6-C — mengajukan retur jual dalam satu kali isi (komputer dan HP).

Keputusan 8 gelombang besar: satu alur ringkas; alasan dan bukti ditanya satu kali. Yang diisi petugas hanya: barang/roll +
jumlah → alasan (satu untuk semua, atau per barang) → foto → permintaan toko → cara barang kembali. Sisanya diturunkan di
sini: jenis retur (dari permintaan toko), alasan dokumen & penanggung ongkir (dari alasan barang), tanda "sudah dipotong"
(jumlah kurang dari panjang kirim), tanggal kembali. Kondisi, nilai, dan nasib barang diputuskan penyetuju / QC.

* `isi_form(pesanan)` — semua yang dibutuhkan form dalam satu jawaban.
* `cari_roll(kode)` — hasil pindai/ketik → pesanan milik pelaku yang rollnya masih bisa diretur.
* Barang lama yang kirimannya tidak mencatat nomor roll (`unnumbered[]`) diisi jumlahnya saja; returnya memakai alur lama
  (uang sesudah QC) karena tidak ada roll untuk dilacak.
* `ajukan(isi)` — SATU permintaan = SATU retur yang langsung diajukan. Semua diperiksa dulu; yang salah tidak menyimpan apa
  pun. Karena utuh dalam satu permintaan, kiriman ulang (sinyal lemah, antrean HP) tidak pernah membuat retur setengah jadi.

Penomoran, batas klaim, alur, dan tahap barang tetap milik `return_service.create_return`; pagar pemilik di router.

Dokumen retur mendapat: `customer_wish` + `customer_wish_label`, dan `return_plan` (cara barang kembali, dibaca linimasa
perjalanan): `{cara, cara_label, date: "YYYY-MM-DD", address_id, address: {…potret} | {}, set_by, set_at}`.
"""
import base64
import binascii
import copy
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from entity_scope import EntityContext
from services import customer_identity as ci, owner_scope, return_qc2_flow as qflow, storage_service as storage
from services.book_date import tanggal_buku
from services.return_qc2_flow import galat
from services.return_qc2_precheck import (
    CARA_PINDAI, PESAN_SUDAH_DIKLAIM, SO_BOLEH_RETUR, _roll_dikenal, foto_minimal,
)
from services.return_rolls_service import ACTIVE, EPS, assert_shipped_items, order_lock, returnable

#: permintaan toko → (label, jenis retur). Jenis `bs` & `komplain` tetap terbaca di retur lama, tidak ditanyakan lagi.
#: "Perbaikan" (`garansi`) belum punya jalur kerja, jadi tidak ditawarkan; dokumen yang terlanjur memakainya tetap terbaca
#: dari labelnya sendiri (`customer_wish_label`).
PERMINTAAN: Dict[str, Tuple[str, str]] = {
    "ganti_barang": ("Ganti barang", "penggantian"),
    "nota_kredit": ("Nota kredit", "retur"),
}
#: cara barang kembali → (label, tanggal bawaan = hari ini + n)
CARA_KEMBALI: Dict[str, Tuple[str, int]] = {
    "dijemput": ("Dijemput", 1),
    "dikirim_toko": ("Dikirim toko", 0),
    "diantar_sales": ("Diantar sales", 0),
}
FOTO_MAKS = 10
#: kiriman dari antrean HP bisa sampai beberapa hari sesudah diisi; lewat dari ini = salah isi
HARI_MUNDUR = 7
#: alasan penampung ("Lain-lain (tulis di catatan)"): tanpa catatan, penyetuju tidak tahu sebabnya
ALASAN_LAIN = "lain"
_NAMA_BERKAS = re.compile(r"[^\w.\-]+")


def _tolak(pesan: str) -> HTTPException:
    return HTTPException(status_code=400, detail=pesan)


def _hari_ini() -> date:
    return date.fromisoformat(tanggal_buku())


async def _foto_wajib(entity_id: str, lewat_batas: bool) -> int:
    """`lewat_batas` — pengecualian batas waktu butuh foto (LN-083); penyetuju memakainya dari form ini."""
    from services import return_evidence_service as bukti
    wajib = lewat_batas or (await bukti.policy(entity_id)).get("submit")
    return max(await foto_minimal(entity_id), 1 if wajib else 0)


def _bisa_diretur(data: Dict[str, Any]) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """(roll bernomor per id, barang tanpa nomor roll per produk) yang masih punya sisa."""
    return ({r["roll_id"]: r for r in data["rolls"] if r["roll_no"] and r["remaining"] > EPS},
            {p["product_id"]: p for p in data["products"] if p["unnumbered"] > EPS})


async def _kebijakan(order: Dict[str, Any], items: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    from services.return_policy_service import check_sales_return_eligibility
    return await check_sales_return_eligibility(order, items=items)


def _permintaan_boleh(kebijakan: Dict[str, Any]) -> List[str]:
    izin = kebijakan.get("allowed_return_types") or []
    return [k for k, (_, jenis) in PERMINTAAN.items() if not izin or jenis in izin]


def _pastikan_status(order: Dict[str, Any]) -> None:
    if order.get("status") not in SO_BOLEH_RETUR:
        raise _tolak(f"Pesanan {order.get('number') or ''} belum punya barang terkirim, jadi belum bisa diretur.")


# ─── Baca ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def isi_form(order: Dict[str, Any], ctx: EntityContext) -> Dict[str, Any]:
    from services import master_registry as mr
    _pastikan_status(order)
    pt = order.get("entity_id") or ""
    toko = await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0}) or {}
    alamat = ci.alamat_aktif(toko)
    asal = (order.get("shipping_address") or {}).get("id") or ""
    if not await owner_scope.milik(ctx.user, "customers", toko):   # toko sudah pindah sales → hanya alamat pesanan ini
        alamat = [a for a in alamat if a.get("id") == asal]
    kebijakan = await _kebijakan(order)
    rolls, lepas = _bisa_diretur(await returnable(order["id"]))
    from services.return_policy_service import batas_per_roll
    batas = await batas_per_roll(order, int(kebijakan.get("policy_window_days") or 0))   # C43 — diterima bertahap: tiap roll batasnya sendiri
    lewat = not kebijakan.get("within_window") or bool(kebijakan.get("blocked"))
    return {
        "order": {k: order.get(k) for k in ("id", "number", "customer_id", "customer_name", "entity_id", "created_at")},
        "customer": {**{k: toko.get(k) or "" for k in ("id", "name", "pic_name", "phone", "city")}, "addresses": alamat},
        "address_id": asal if any(a.get("id") == asal for a in alamat) else "",
        "rolls": [{**r, **batas.get(r["roll_id"], {"batas_retur": "", "lewat_batas": False})} for r in rolls.values()],
        "unnumbered": [{**{k: p[k] for k in ("product_id", "product_name", "sku", "color", "unit")}, "remaining": p["unnumbered"]}
                       for p in lepas.values()],
        "reasons": [{"value": a["value"], "label": a["label"], "ongkir_ditanggung": a["ongkir_ditanggung"],
                     "butuh_catatan": a["value"] == ALASAN_LAIN}
                    for a in await mr.complaint_reason_options(pt)],
        "wishes": [{"value": k, "label": PERMINTAAN[k][0]} for k in _permintaan_boleh(kebijakan)],
        "methods": [{"value": k, "label": label, "date": (_hari_ini() + timedelta(days=n)).isoformat()}
                    for k, (label, n) in CARA_KEMBALI.items()],
        "photo_min": await _foto_wajib(pt, lewat), "photo_max": FOTO_MAKS,
        "window": {"within": bool(kebijakan.get("within_window")), "blocked": bool(kebijakan.get("blocked")),
                   "deadline": kebijakan.get("deadline") or "", "days": kebijakan.get("window_days")},
    }


async def cari_roll(kode: str, ctx: EntityContext) -> Dict[str, Any]:
    """Roll di kiriman pesanan milik pelaku. Roll pesanan orang lain ditolak tanpa menyebut toko atau pesanannya."""
    _, dikenal = await _roll_dikenal(kode)
    ids = {r["id"] for r in dikenal}
    nomor = dikenal[0].get("roll_no") or dikenal[0]["id"]
    kiriman = await db.shipments.find({"rolls.roll_id": {"$in": list(ids)}, "status": {"$ne": "cancelled"}},
                                      {"_id": 0, "order_id": 1, "created_at": 1}).to_list(50)
    kiriman.sort(key=lambda s: str(s.get("created_at") or ""), reverse=True)   # surat jalan terbaru dulu
    klaim = ""
    ketemu = False
    for oid in dict.fromkeys(s["order_id"] for s in kiriman if s.get("order_id")):
        order = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
        try:
            await owner_scope.pagari(order, "sales_orders", ctx)
        except HTTPException:
            continue
        ketemu = ketemu or bool(order)
        for r in (await returnable(oid))["rolls"]:
            if r["roll_id"] in ids and r["remaining"] > EPS:
                return {"roll_id": r["roll_id"], "roll_no": r["roll_no"] or nomor, "order_id": oid,
                        "order_number": order.get("number") or ""}
        ret = await db.sales_returns.find_one(
            {"order_id": oid, "status": {"$in": ACTIVE}, "items.roll_ids": {"$in": list(ids)}}, {"_id": 0, "number": 1},
            sort=[("created_at", -1)])
        klaim = klaim or (ret or {}).get("number") or ""
    if ketemu:
        raise galat(409, "ROLL_SUDAH_DIKLAIM", PESAN_SUDAH_DIKLAIM.format(roll=nomor, nomor=klaim))
    raise galat(409, "ROLL_BUKAN_PESANAN_ANDA",
                f"Roll {nomor} tidak ada di kiriman pesanan Anda. Periksa nomor di labelnya.")


# ─── Ajukan ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _alasan_sah(items: List[Dict[str, Any]], pt: str) -> Dict[str, Dict[str, Any]]:
    from services import master_registry as mr
    aktif = {a["value"]: a for a in await mr.complaint_reason_options(pt)}
    if any((x.get("reason") or "") not in aktif for x in items):
        raise _tolak("Pilih alasan retur untuk setiap barang.")
    return aktif


def _alasan_dokumen(items: List[Dict[str, Any]], alasan: Dict[str, Dict[str, Any]]) -> str:
    """Satu alasan untuk dokumen. Alasannya campur → yang ongkirnya ditanggung KN didahulukan (toko tidak dibebani ongkir
    karena kesalahan KN), lalu jumlah terbanyak, lalu yang lebih dulu diisi. Penyetuju masih bisa mengubahnya."""
    jumlah: Dict[str, float] = {}
    for x in items:
        jumlah[x["reason"]] = jumlah.get(x["reason"], 0.0) + float(x["quantity"])
    urut = list(jumlah)
    return min(urut, key=lambda k: (alasan[k]["ongkir_ditanggung"] == "pelanggan", -jumlah[k], urut.index(k)))


def _susun_tanpa_roll(items: List[Dict[str, Any]], lepas: Dict[str, Dict[str, Any]],
                      alasan: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Barang lama tanpa nomor roll → satu baris retur per produk, hanya jumlah."""
    out: Dict[str, Dict[str, Any]] = {}
    for x in items:
        p = lepas.get(x["product_id"])
        if not p:
            raise _tolak("Ada barang yang harus dipilih rollnya, atau sudah tidak bisa diretur. Muat ulang daftar barangnya.")
        if p["product_id"] in out:
            raise _tolak(f"{p['product_name']} tercantum dua kali.")
        qty = round(float(x["quantity"]), 2)
        if qty <= 0 or qty > p["unnumbered"] + EPS:
            raise _tolak(f"Jumlah {p['product_name']} harus lebih dari 0 dan paling banyak {p['unnumbered']:g} {p['unit']}.")
        out[p["product_id"]] = {"product_id": p["product_id"], "product_name": p["product_name"], "unit": p["unit"],
                                "quantity_returned": qty, "reason": alasan[x["reason"]]["label"], "condition": "ok"}
    return list(out.values())


def _susun_barang(items: List[Dict[str, Any]], tersedia: Dict[str, Dict[str, Any]], alasan: Dict[str, Dict[str, Any]],
                  *, qc2: bool) -> List[Dict[str, Any]]:
    """Isian per roll → baris retur per produk (bentuk yang sama dengan pemeriksaan awal lama)."""
    per_produk: Dict[str, Dict[str, Any]] = {}
    dilihat = set()
    for x in items:
        r = tersedia.get(x["roll_id"])
        if not r:
            raise _tolak("Ada roll yang tidak bisa diretur dari pesanan ini. Muat ulang daftar rollnya.")
        no = r["roll_no"] or r["roll_id"]
        if r["roll_id"] in dilihat:
            raise _tolak(f"Roll {no} tercantum dua kali.")
        dilihat.add(r["roll_id"])
        qty = round(float(x["quantity"]), 2)
        if qty <= 0 or qty > r["remaining"] + EPS:
            raise _tolak(f"Jumlah roll {no} harus lebih dari 0 dan paling banyak {r['remaining']:g} {r['unit']}.")
        potong = qty < r["shipped_qty"] - EPS
        cara = x.get("scan_method") if x.get("scan_method") in CARA_PINDAI else "pilih"
        hilang = bool(x.get("label_missing"))
        rinci = {"reason": alasan[x["reason"]]["label"], "reason_code": x["reason"], "condition": "ok",
                 "hangtag_missing": hilang, "cut_by_customer": potong}
        if qc2:
            rinci.update(scan_method=cara, label_missing=hilang, est_length=qty if potong else None,
                         shipped_qty=r["shipped_qty"])
        it = per_produk.setdefault(r["product_id"], {
            "product_id": r["product_id"], "product_name": r["product_name"], "unit": r["unit"], "quantity_returned": 0.0,
            "reason": "", "condition": "ok", "roll_ids": [], "roll_qtys": {}, "roll_details": {}})
        it["roll_ids"].append(r["roll_id"])
        it["roll_qtys"][r["roll_id"]] = qty
        it["roll_details"][r["roll_id"]] = rinci
        it["quantity_returned"] = round(it["quantity_returned"] + qty, 2)
    return list(per_produk.values())


async def _rencana_kembali(isi: Dict[str, Any], order: Dict[str, Any], nama: str) -> Dict[str, Any]:
    cara = isi.get("cara") or ""
    if cara not in CARA_KEMBALI:
        raise _tolak("Pilih bagaimana barang kembali: dijemput, dikirim toko, atau diantar sales.")
    label, n = CARA_KEMBALI[cara]
    hari = str(isi.get("date") or "").strip()
    try:
        tanggal = date.fromisoformat(hari) if hari else _hari_ini() + timedelta(days=n)
    except ValueError:
        raise _tolak("Tanggal barang kembali tidak terbaca. Pilih tanggalnya lagi.")
    if tanggal < _hari_ini() - timedelta(days=HARI_MUNDUR):
        raise _tolak("Tanggal barang kembali sudah lewat. Pilih tanggal lain.")
    alamat: Dict[str, Any] = {}
    if cara == "dijemput":
        toko = await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0}) or {}
        aid = isi.get("address_id") or ""
        if aid and not any(a.get("id") == aid for a in toko.get("addresses") or []):
            raise _tolak("Alamat penjemputan tidak ditemukan. Pilih alamatnya lagi.")
        potret = ci.alamat_pesanan(toko, aid)
        alamat = {k: v for k, v in potret.items() if k not in ("is_primary", "is_billing", "archived_at")}
    return {"cara": cara, "cara_label": label, "date": tanggal.isoformat(), "address_id": alamat.get("id") or "",
            "address": alamat, "set_by": nama, "set_at": now_iso()}


def _baca_foto(photos: List[Dict[str, Any]], minimal: int) -> List[Tuple[str, str, bytes]]:
    if len(photos) < minimal:
        raise _tolak(f"Foto barang belum ada. Tambahkan minimal {minimal} foto." if not photos
                     else f"Foto kurang: ada {len(photos)}, minimal {minimal}.")
    if len(photos) > FOTO_MAKS:
        raise _tolak(f"Foto paling banyak {FOTO_MAKS}.")
    out = []
    for i, p in enumerate(photos, 1):
        nama = _NAMA_BERKAS.sub("-", str(p.get("name") or "").rsplit("/", 1)[-1])[-80:].strip("-.") or f"foto-{i}.jpg"
        try:
            data = base64.b64decode(str(p.get("data") or "").rsplit(",", 1)[-1], validate=True)
            tipe = storage.validate_upload(nama, p.get("type") or "", len(data), data[:16])
        except (binascii.Error, ValueError) as exc:
            raise _tolak(f"Foto {i} tidak terbaca. Ambil ulang fotonya, lalu kirim lagi.") from exc
        out.append((nama, tipe, data))
    return out


async def _simpan_foto(sesi: str, foto: List[Tuple[str, str, bytes]], nama: str) -> List[Dict[str, Any]]:
    out = []
    for berkas, tipe, data in foto:
        aid = new_id("att")
        path = f"sales_returns/{sesi}/{aid}-{berkas}"
        hasil = await storage.put_object(path, data, tipe)
        out.append({"id": aid, "filename": berkas, "url": hasil.get("url", ""), "path": path, "size": len(data),
                    "content_type": tipe, "uploaded_by": nama, "uploaded_at": now_iso(), "is_deleted": False,
                    "roll_id": ""})   # kosong = foto untuk seluruh retur
    return out


async def ajukan(isi: Dict[str, Any], order: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Periksa semuanya → simpan foto → satu retur berstatus menunggu persetujuan. ValueError → 400 di router."""
    from services import return_service
    _pastikan_status(order)
    pt, nama = order.get("entity_id") or "", aktor.get("name") or aktor.get("email") or ""
    items = isi.get("items") or []
    if not items or not all(x.get("roll_id") or x.get("product_id") for x in items):
        raise _tolak("Centang minimal satu barang yang dikembalikan.")
    alasan = await _alasan_sah(items, pt)
    if any(x["reason"] == ALASAN_LAIN for x in items) and not str(isi.get("notes") or "").strip():
        raise _tolak("Tulis alasannya di catatan.")
    minta = isi.get("wish") or ""
    if minta not in PERMINTAAN:
        raise _tolak("Pilih yang diminta toko: ganti barang atau nota kredit.")
    kebijakan = await _kebijakan(order, [{"product_id": x.get("product_id") or "", "roll_ids": [x["roll_id"]] if x.get("roll_id") else []} for x in items])
    if minta not in _permintaan_boleh(kebijakan):
        raise _tolak(f"Kebijakan retur toko ini tidak menerima permintaan {PERMINTAAN[minta][0].lower()}. "
                     "Pilih permintaan lain.")
    rencana = await _rencana_kembali(isi.get("return_plan") or {}, order, nama)
    foto = _baca_foto(isi.get("photos") or [], await _foto_wajib(
        pt, not kebijakan.get("within_window") or bool(kebijakan.get("blocked"))))
    tanpa_roll = [x for x in items if not x.get("roll_id")]
    qc2 = not tanpa_roll and bool(await qflow.flow_for_new(pt))
    async with order_lock(order["id"]):
        rolls, lepas = _bisa_diretur(await returnable(order["id"]))
        barang = (_susun_barang([x for x in items if x.get("roll_id")], rolls, alasan, qc2=qc2)
                  + _susun_tanpa_roll(tanpa_roll, lepas, alasan))
        await assert_shipped_items(order["id"], copy.deepcopy(barang))
        sesi = new_id("rqcs")
        lampiran: List[Dict[str, Any]] = []
        tambahan = {"created_by_id": aktor.get("id") or "", "customer_wish": minta,
                    "customer_wish_label": PERMINTAAN[minta][0], "return_plan": rencana}
        if qc2:   # tanda per roll datang dari form ini (bukan tebakan "dipilih manual = label hilang")
            tambahan["precheck"] = {"session_id": sesi, "place": "", "warehouse_id": "", "by_id": aktor.get("id") or "",
                                    "by_name": nama, "at": now_iso()}
        try:
            lampiran = await _simpan_foto(sesi, foto, nama)
            return await return_service.create_return(
                order_id=order["id"], return_type=PERMINTAAN[minta][1], items=barang,
                notes=str(isi.get("notes") or "").strip(), entity_id=pt, created_by=nama, submit_now=True,
                complaint_code=_alasan_dokumen(items, alasan), extra={**tambahan, "attachments": lampiran},
                tanpa_roll=bool(tanpa_roll), hangtag_missing=any(x.get("label_missing") for x in tanpa_roll))
        except Exception:
            for a in lampiran:   # returnya tidak lahir → fotonya tidak ditinggal
                await storage.delete_object(a["path"])
            raise
