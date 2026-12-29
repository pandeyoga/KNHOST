"""G6-B (gelombang besar, keputusan pemilik 6) — SATU pintu "Permintaan perubahan" pesanan penjualan.

Kenapa ada: koreksi pesanan dulu punya dua jalur (ubah pesanan oleh Admin Sales yang langsung berlaku tanpa persetujuan, dan
koreksi yang hanya bisa jumlah, harga, dan diskon). Sesudah uang muka masuk, menambah jumlah hanya lewat nota debit walau
barangnya belum disentuh gudang. Sekarang semua perubahan diajukan di sini dan diterapkan mesin yang sudah ada:

  pesanan & stok   `so_override_service.apply` (pencadangan lewat `alokasi_pesanan`)
  dokumen & putusan `amendment_service` (nomor, alasan, Aturan Persetujuan, pengusul ≠ pemutus, riwayat)
  nota otomatis    `credit_note_service.issue` sumber `perubahan_pesanan`

Aturan (keputusan 6): boleh diajukan selama barangnya BELUM DISIAPKAN gudang. Yang mengubah nilai menunggu persetujuan
(pengaturan `amendment.perubahan_nilai_wajib_setuju`), yang tidak mengubah nilai langsung berlaku. Barang sudah disiapkan →
ditolak dengan saran; koreksi harga/diskon saja tetap bisa, memakai koreksi yang sudah ada (nota bila sudah terbit).

NILAI. Pesanan = kesepakatan, jadi `items` dan `grand_total` berubah menjadi nilai baru, juga sesudah uang muka atau faktur.
Tagihan, jadwal, status bayar, dan pendapatan per surat jalan semuanya membaca pesanan. Bila Faktur Pajak sudah terbit, nota
debit/kredit terbit otomatis sebagai dokumen SELISIH terhadap faktur itu: tidak menambah tagihan, tidak menjadi baris bayar,
dan tidak dijurnal (nilainya sudah ada di pesanan; pendapatan diakui saat barang dikirim).

  konteks     apa yang boleh diubah sekarang, oleh siapa, dan sebabnya bila tidak.
  pratinjau   sebelum → sesudah, selisih, dampak stok, dampak faktur & pembayaran, siapa yang menyetujui. Tidak menulis.
  ajukan      periksa SEMUANYA dulu (`_rancang`), baru simpan: langsung berlaku atau menunggu persetujuan.
  nilai_ulang dipanggil `amendment_service.decide` sebelum disetujui: caranya ditentukan keadaan pesanan SAAT ITU (barang sudah
              disiapkan atau dikirim, faktur sudah terbit, uang sudah masuk), bukan keadaan saat diajukan.
  terapkan    dipanggil `amendment_service._apply`. Pesanan yang berubah sejak diajukan → 409.
  tutup_yang_mustahil  pesanan batal atau barangnya mulai disiapkan: permintaan yang tidak bisa berlaku lagi ditutup sendiri.

DUA ORANG BERSAMAAN. Mengajukan, memutus, dan menerapkan memegang kunci bersama pesanan (`kunci_pesanan`) dan membaca ulang
pesanannya di dalam kunci. Di atas itu pengusul mengirim penanda isi yang ia lihat (`version`); permintaan yang disetujui
belakangan dibandingkan dengan isi saat diajukan (`_berubah_sejak_diajukan`); dan dokumen hasil klaim harus sama persis dengan
yang dihitung (`_sesudah_klaim`). Berbeda di salah satunya → 409, belum ada yang ditulis.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import next_doc_number, now_iso, rupiah, safe_doc, timeline_entry
from db import db
from services import alokasi_pesanan as ap
from services import amendment_service as amd_svc
from services import atomic_claim as saga
from services import pesanan_ganti_kota as ganti_kota
from services import pintu_status
from services import minimum_potong
from services import so_override_service as mesin
from services import ubah_roll, ubah_sebagian
from services.config_service import compute_order_pricing, get_effective_settings
from services.field_visibility import nama_warna
from services.harga_pesanan import alasan_harga_akhir_nol
from services.kota import daftar_kota, kunci_kota, nama_kota
from services.pesanan_tuntas import kunci_pesanan
from services.baris_pesanan import dasar as baris_dasar
from services.rencana_kirim import nama_baris
from services.tax_config_service import potret_dokumen
from services.uom_service import faktor_pesanan, load_fixed_factors, to_base

logger = logging.getLogger(__name__)
JENIS = amd_svc.JENIS_PERUBAHAN
SUMBER_NOTA = "perubahan_pesanan"
KUNCI_WAJIB_SETUJU = "amendment.perubahan_nilai_wajib_setuju"
EPS = 0.01
#: isian kepala yang boleh diubah pengusul biasa; termin & pembayaran butuh izin `order.override`
HEADER_BAYAR = ("payment_term_code", *mesin.BAYAR_FIELDS)
#: status pesanan yang seluruh barangnya sudah keluar / selesai, dan yang sudah tidak berjalan
SUDAH_KELUAR = ("packed", "shipped", "dispatched", "delivered", "completed", "closed", "done")
MATI = ("cancelled", "expired", "rejected")
SARAN = [
    {"code": "susulan", "label": "Mau menambah barang",
     "text": "Buat pesanan baru sebagai kiriman susulan."},
    {"code": "retur", "label": "Mau mengurangi atau menukar barang",
     "text": "Lanjutkan pengiriman, lalu ajukan retur sesudah barangnya diterima toko."},
]
PESAN_BERUBAH = "Pesanan ini baru saja diubah orang lain. Muat ulang lalu coba lagi."
PESAN_KELUAR = ("Semua barang pesanan ini sudah keluar gudang, jadi barang dan jumlahnya tidak bisa diubah. Untuk menambah, buat pesanan baru. "
                "Untuk mengurangi atau menukar, ajukan retur sesudah barangnya diterima.")
PESAN_DIAJUKAN_BATAL = ("Pesanan ini sedang diajukan batal atau tutup sisa, jadi belum bisa diubah. Tunggu keputusannya, atau tarik permintaan itu dulu.")
#: PP-27 — kepala pesanan sesudah sebagian barangnya disiapkan: alamat dan tanggal punya pintunya sendiri
PESAN_KEPALA_KIRIM = ("Gudang sudah mulai menyiapkan pesanan ini, jadi alamat, cara, dan tanggalnya diubah bagian logistik di layar "
                      "Logistik. Barang dan jumlah yang belum disiapkan tetap bisa diubah di sini.")
PESAN_KEPALA_LAIN = ("Gudang sudah mulai menyiapkan pesanan ini, jadi termin, cara bayar, PPN, dan catatannya tidak bisa diubah lagi. "
                     "Barang dan jumlah yang belum disiapkan tetap bisa diubah.")
PESAN_HARGA_TERPISAH = ("Harga {barang} diajukan terpisah, karena barangnya sudah disiapkan gudang. Kirim dulu perubahan jumlahnya, lalu ajukan "
                        "harganya sendiri.")
LEPAS, PEGANG = "lepas", "pegang"
#: perubahan yang terjadi sendiri karena koreksinya; ditambahkan ke daftar perubahan permintaan sesudah berlaku
IKUTAN = ("special_price_cancelled", "city_release")
#: VP-3 — barang yang hanya pindah ke versi lain dari warna yang sama: jumlah, harga, dan nilainya tetap
PINDAH_VERSI = "pindah_versi"
HARGA_DISKON = (*mesin.PRICE_FIELDS, "order_discount_percent")


def tolak(pesan: str, kode: str = "", status: int = 400, **isi: Any) -> HTTPException:
    """Penolakan berkalimat siap tampil; `kode` untuk layar."""
    return HTTPException(status_code=status, detail={"code": kode, "message": pesan, **isi} if kode else pesan)


# ── Boleh diubah? ───────────────────────────────────────────────────────────────────────────────────────────────────
async def hambatan(order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """None = pesanannya masih bisa diubah; barang yang sudah disiapkan dinilai satu per satu saat dirancang (`_periksa_siap`, PP-27). Selain
    itu `{code, message, suggestions, price_only}`; `price_only` = koreksi harga/diskon saja masih bisa. `sementara` = halangannya hilang
    sendiri begitu permintaan lain diputus."""
    def sebab(code: str, message: str, saran: Optional[list] = None, price_only: bool = False, **lain: Any) -> Dict[str, Any]:
        return {"code": code, "message": message, "suggestions": saran or [], "price_only": price_only, **lain}
    status = order.get("status") or ""
    if order.get("order_type") == "sample":
        return sebab("sample", "Pesanan sample diurus Admin Sample. Ubah lewat layar Order Sample.")
    if status in MATI:
        return sebab("tidak_berjalan", "Pesanan ini sudah batal, jadi tidak bisa diubah. Buat pesanan baru.")
    if status == "draft":   # PP-28 (PG-718) — dulu mengubahnya mengunci roll untuk pesanan yang tidak jalan
        return sebab("belum_dipesan_ulang", "Barang pesanan ini sudah dilepas. Tekan Pesan ulang barangnya di rincian pesanan, lalu ubah pesanannya.")
    if status in SUDAH_KELUAR or order.get("closed_short"):
        return sebab("sudah_disiapkan", PESAN_KELUAR, SARAN, True)
    if status not in mesin.EDITABLE_STATUSES:
        return sebab("tidak_berjalan", "Pesanan ini tidak bisa diubah pada tahapnya yang sekarang. Muat ulang lalu periksa.")
    if (order.get("cancel_request") or {}).get("status") == "pending":   # PG-034 — nilainya sedang dinilai pemutus batal
        return sebab("diajukan_batal", PESAN_DIAJUKAN_BATAL, sementara=True)
    if await db.journal_entries.find_one({"source_type": "sales_order", "source_id": order["id"], "status": {"$ne": "void"}}, {"_id": 0, "id": 1}):
        return sebab("sudah_dibukukan", "Penjualan pesanan ini sudah masuk pembukuan sekaligus, jadi barang dan jumlahnya tidak bisa diubah. "
                                        + PESAN_KELUAR.split(". ", 1)[1], SARAN, True)
    return None


async def _halangan(order: Dict[str, Any], hanya_harga: bool) -> Optional[Dict[str, Any]]:
    """`hambatan`, ditambah: koreksi yang hanya harga atau diskon pada pesanan yang sebagian barangnya sudah disiapkan memakai koreksi harga yang
    sudah ada (nota bila sudah terbit), bukan mesin ubah pesanan."""
    h = await hambatan(order)
    if h or not hanya_harga or not (await ubah_sebagian.baca(order)).berjalan:
        return h
    return {"code": "sudah_disiapkan", "message": PESAN_KELUAR, "suggestions": SARAN, "price_only": True}


async def halangan_ganti(order: Dict[str, Any], barang: Iterable[str]) -> Optional[Dict[str, Any]]:
    """`hambatan`, atau barang-barang ini sudah (sebagian) diambil gudang, jadi tidak bisa dihapus atau diganti."""
    h = await hambatan(order)
    if h:
        return h
    siap = await ubah_sebagian.baca(order)
    return {"code": "sudah_disiapkan", "message": PESAN_KELUAR, "suggestions": SARAN, "price_only": True} if any(siap.diambil(p) > EPS for p in barang) else None


async def _nota_lama(order_id: str) -> str:
    """Nomor nota koreksi lama yang nilainya berdiri DI LUAR pesanan (terbit sebelum satu pintu ini, atau koreksi harga
    sesudah barang disiapkan)."""
    n = await db.credit_notes.find_one({"order_id": order_id, "source": {"$in": ["amendment", None]},
                                        "amendment_id": {"$nin": ["", None]}, "status": {"$ne": "void"}},
                                       {"_id": 0, "number": 1})
    return (n or {}).get("number", "")


async def _menunggu(order_id: str) -> Optional[Dict[str, Any]]:
    """Perubahan bernilai yang masih menunggu putusan (paling awal)."""
    return await db[amd_svc.AMD_COLL].find_one(
        {"doc_type": "sales_order", "doc_id": order_id, "status": {"$in": ["pending_approval", "approved"]}},
        {"_id": 0, "payload": 0}, sort=[("created_at", 1), ("id", 1)])


async def untuk_penyetuju(order_id: str, actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """PP-27 (PG-742) — permintaan perubahan yang masih menunggu, untuk orang yang sedang memutus pesanannya: apa yang diminta dan selisihnya."""
    a = await _menunggu(order_id)
    if not a:
        return None
    return {**{k: a.get(k) for k in ("id", "number", "proposed_by", "proposed_at", "approvers")}, "changes": await _saring_harga(a.get("changes") or [], actor),
            "delta": (a.get("impact") or {}).get("delta") or 0 if (await _izin(actor))["price"] else None}


async def _faktur(order_id: str, per_kiriman: bool = False) -> Optional[Dict[str, Any]]:
    """Faktur Pajak yang sedang berlaku (terbit, bukan dokumen retur). Faktur per Surat Jalan memuat barang yang sudah dikirim saja, jadi tidak
    ikut berubah dan tidak dihitung kecuali `per_kiriman`."""
    async for f in db.tax_invoices.find(
            {"order_id": order_id, "status": {"$in": ["normal", "pengganti"]}, "doc_kind": {"$ne": "retur"}, "trigger": {"$ne": "ongkir"}},
            {"_id": 0, "id": 1, "number": 1, "nsfp": 1, "trigger": 1, "items": 1}):
        baris = [b for b in f.pop("items", None) or [] if isinstance(b, dict)]
        if per_kiriman or not (baris and all(b.get("shipment_id") for b in baris)):
            return f
    return None


async def _izin(actor: Dict[str, Any]) -> Dict[str, bool]:
    from dependencies import has_permission
    from services import nominal
    return {"terms": await has_permission(actor, "order", "override"),
            "loosen_term": await has_permission(actor, "order", "release_unpaid"), "tax": await has_permission(actor, "order", "tax_override"),
            "price": "harga_jual" not in await nominal.tersembunyi_untuk(actor)}


async def _varian(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Warna/varian lain yang boleh dipesan pelaku untuk tiap barang pesanan (seinduk), beserta harga jualnya."""
    from services import customer_price_service, line_scope, rnd_gate
    from services import product_exclusivity as pexcl
    from services.product_supersede import exclude_superseded
    pids = [i.get("product_id") for i in order.get("items") or []]
    induk = {p["id"]: p["template_id"] async for p in db.products.find(
        {"id": {"$in": pids}, "template_id": {"$nin": ["", None]}}, {"_id": 0, "id": 1, "template_id": 1})}
    if not induk:
        return {}
    saring = exclude_superseded(line_scope.narrow(pexcl.visibility_query(actor), actor, ""))
    calon = [p async for p in db.products.find(
        {"$and": [saring, {"template_id": {"$in": list(set(induk.values()))}, "status": {"$ne": "inactive"},
                           "id": {"$nin": pids}, "bs_kiloan": {"$ne": True}}]}, {"_id": 0})]
    berharga = await rnd_gate.varian_berharga(order["entity_id"])
    calon = [p for p in calon if rnd_gate.is_orderable(p) or p["id"] in berharga]
    harga = await customer_price_service.resolve_many(order["entity_id"], order.get("customer_id"),
                                                      [p["id"] for p in calon], {p["id"]: p for p in calon}, include_special=True, quantity=0)
    isi = ("id", "sku", "name", "color", "color_hex", "grade", "origin", "lebar", "variant", "variant_attrs", "variant_label",
           "template_id", "base_unit", "kelompok_jual", "versi_pemasok")
    baris = [{**{k: p[k] for k in isi if k in p}, "price": float((harga.get(p["id"]) or {}).get("price") or p.get("price") or 0)}
             for p in calon]
    from services import versi_warna   # VP-3
    await versi_warna.tandai(baris)
    return {pid: [b for b in baris if b["template_id"] == t] for pid, t in induk.items()}


async def konteks(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Isi layar sebelum apa pun diubah."""
    from services import payment_code_service as pcs
    from services.customer_identity import alamat_aktif
    from services.customer_service import _order_paid
    from services.wilayah_service import LOCATION_KEYS
    halangan = await hambatan(order)
    siap = await ubah_sebagian.baca(order)
    izin = await _izin(actor)
    cust = await db.customers.find_one({"id": order.get("customer_id")}, {
        "_id": 0, "id": 1, "name": 1, "pic_name": 1, "phone": 1, "addresses": 1, **{k: 1 for k in LOCATION_KEYS}}) or {}
    jual = (await get_effective_settings(order.get("entity_id") or "")).get("sales") or {}
    tunggu = await _menunggu(order["id"])
    faktur = await _faktur(order["id"])
    return {
        "order_id": order["id"], "number": order.get("number", ""),
        # isi pesanan yang dilihat pengusul + penandanya: dikirim balik bersama permintaan (`_cek_dilihat`)
        "order": _isi_layar(order, siap), "version": _penanda(order, izin["price"]),
        "mode": "tertutup" if halangan and not halangan["price_only"] else "harga_saja" if halangan else "semua",
        "blocked": halangan, "prepared": siap.berjalan, "kiriman": await _kiriman_layar(order, siap),
        "rolls": {} if halangan else await ubah_roll.pilihan(order, siap), "value_locked_reason": await pcs.alasan_kunci_ubah(order)
        or await amd_svc.alasan_rencana_cicilan(order["id"]),
        "old_note_number": "" if halangan else await _nota_lama(order["id"]),
        "pending": {**{k: tunggu.get(k) for k in ("id", "number", "proposed_by", "proposed_at")}, "can_withdraw": tunggu.get(
            "status") == "pending_approval" and bool(actor.get("id")) and tunggu.get("proposed_by_id") == actor["id"]} if tunggu else None,
        "can": {**izin, "line_discount": izin["price"] and bool(jual.get("allow_item_discount")),
                "order_discount": izin["price"] and bool(jual.get("allow_order_discount"))},
        "customer": cust, "addresses": alamat_aktif(cust), "cities": list((await daftar_kota()).values()),
        "invoice": {"number": faktur.get("number", "")} if faktur else None, "paid": round(_order_paid(order), 2),
        "reasons": await amd_svc.list_reasons("sales_order"), "variants": {} if halangan else await _varian(order, actor),
        **({"current_term": await mesin.current_term(order), **await pcs.receiving_options(order.get("entity_id") or "")}
           if izin["terms"] else {}),
    }


# ── Isi yang dilihat pengusul: dua orang mengubah pesanan yang sama ─────────────────────────────────────────────────
def _dasar(order: Dict[str, Any]) -> Dict[str, Any]:
    """Isi pesanan yang bisa diubah di sini: baris (barang, jumlah, harga, diskon), diskon pesanan, dan isian kepala."""
    return {"items": [[i.get("product_id"), round(float(i.get("quantity") or 0), 4), round(float(i.get("price") or 0), 2),
                       round(float(i.get("discount_percent") or 0), 4)] for i in order.get("items") or []],
            "order_discount_percent": round(float(order.get("order_discount_percent") or 0), 4),
            "header": {k: str(order.get(k) or "") for k in mesin.HEADER_LABEL}}


async def _kiriman_layar(order: Dict[str, Any], siap: "ubah_sebagian.Siap") -> List[Dict[str, Any]]:
    """Pesanan yang dipecah: jumlah tiap barang di tiap kiriman, dan berapa yang sudah disiapkan (satuan jual); [] bila satu kiriman."""
    from services import rencana_kirim as rk
    from services.rencana_tugas import rencana_mulai
    if not rk.dipecah(order):
        return []
    f = {i.get("product_id"): rk.faktor_dasar(i) for i in order.get("items") or []}
    return [{"id": r["id"], "ke": n, "kalimat": rk.kalimat(r), "tanggal": r.get("tanggal") or "", "baris": [
        {"product_id": b["product_id"], "qty": b["qty"], "disiapkan": round(siap.diambil(b["product_id"], r["id"], nyata=True) / f.get(b["product_id"], 1.0), 2)}
        for b in r["baris"]]} for n, r in enumerate(rk.baca(order, await rencana_mulai(order)), 1)]


def _isi_layar(order: Dict[str, Any], siap: "ubah_sebagian.Siap") -> Dict[str, Any]:
    from services.rencana_kirim import faktor_dasar
    baris = ("product_id", "product_name", "unit", "quantity", "price", "discount_percent", "purchase_mode", "qty_rolls", "backorder_qty")
    return {**{k: order.get(k) for k in (*mesin.HEADER_LABEL, "tax_override_reason", "is_pkp", "status", "order_discount_percent", "fulfillment_city",
                                         "shipping_address")},
            "items": [{**{k: i.get(k) for k in baris}, **_keadaan_baris(i, siap, faktor_dasar(i))} for i in order.get("items") or []]}


def _keadaan_baris(it: Dict[str, Any], siap: "ubah_sebagian.Siap", faktor: float) -> Dict[str, Any]:
    """Yang membatasi baris ini di layar, dalam satuan jual: sudah disiapkan, sedang di jalan, dan ada kendala ambil yang menunggu keputusan."""
    p = it.get("product_id") or ""
    nyata = siap.diambil(p, nyata=True)
    return {"disiapkan": round(nyata / faktor, 2), "di_jalan": round(siap.di_jalan(p) / faktor, 2), "kendala": siap.diambil(p) > nyata + EPS}


def _penanda(order: Dict[str, Any], lihat_harga: bool) -> str:
    """Penanda isi yang dilihat. Yang tidak boleh melihat harga mendapat penanda tanpa harga dan diskon."""
    isi = _dasar(order)
    if not lihat_harga:
        isi = {**isi, "items": [b[:2] for b in isi["items"]], "order_discount_percent": None}
    return hashlib.sha256(json.dumps(isi, sort_keys=True).encode()).hexdigest()[:20]


async def _cek_dilihat(order: Dict[str, Any], body: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Pesanan sudah berubah sejak dibuka pengusul → 409; tidak ada perubahan orang lain yang tertimpa diam-diam."""
    if body.get("version") and body["version"] != _penanda(order, (await _izin(actor))["price"]):
        raise tolak(PESAN_BERUBAH, "pesanan_berubah", 409)


def _berubah_sejak_diajukan(amd: Dict[str, Any], order: Dict[str, Any]) -> bool:
    """Isi yang disentuh permintaan ini sudah lain dari saat diajukan: baris dan diskon bila nilainya ikut berubah,
    dan tiap isian kepala yang diminta diganti (mis. alamatnya keburu diganti orang lain)."""
    isi = amd.get("payload") or {}
    dulu, kini = isi.get("dasar") or {}, _dasar(order)
    if amd.get("changes_value") and any(dulu.get(k) != kini[k] for k in ("items", "order_discount_percent")):
        return True
    minta = isi.get("permintaan") or {}
    if any(x.get("kiriman") for x in (*(minta.get("lines") or []), *(minta.get("add_items") or []))) and \
            dulu.get("rencana_versi", 0) != int(order.get("rencana_versi") or 0):   # PP-27 — kiriman yang disebut toko sudah dibagi ulang
        return True
    diminta = minta.get("header") or {}
    return any((dulu.get("header") or {}).get(k, "") != kini["header"].get(k, "") for k in diminta)


# ── Rancangan: semua diperiksa, belum ada yang ditulis ──────────────────────────────────────────────────────────────
def _urai(order: Dict[str, Any], body: Dict[str, Any]) -> Dict[str, Any]:
    """Isian layar → bentuk mesin: "ganti barang/warna" = hapus baris lama + tambah barang baru (`ganti_dari`)."""
    ada: Dict[str, List[Dict[str, Any]]] = {}
    for it in order.get("items") or []:
        ada.setdefault(it.get("product_id") or "", []).append(it)
    header = {k: v for k, v in (body.get("header") or {}).items() if v is not None}
    asing = [k for k in header if k not in mesin.HEADER_LABEL and k not in mesin.PAJAK_FIELDS]
    if asing:
        raise tolak("Ada isian yang tidak dikenal. Muat ulang lalu coba lagi.")
    lines, adds, dilihat = [], [], set()
    for ln in body.get("lines") or []:
        pid = ln.get("product_id") or ""
        if pid not in ada:
            raise tolak("Barang yang diubah tidak ada di pesanan ini. Muat ulang lalu coba lagi.")
        it = ada[pid][0]
        nama = it.get("product_name") or it.get("sku") or pid
        if pid in dilihat:
            raise tolak(f"{nama} diubah dua kali di permintaan yang sama.")
        if len(ada[pid]) > 1:
            raise tolak(f"{nama} ada di dua baris pesanan ini, jadi tidak bisa diubah di sini. Buat pesanan baru.")
        dilihat.add(pid)
        baru = (ln.get("replace_with") or "").strip()
        if baru == pid:
            raise tolak(f"Barang penggantinya sama dengan {nama}. Pilih barang atau warna lain.")
        if baru:
            q = ln.get("quantity")
            adds.append({"product_id": baru, "quantity": float(it.get("quantity") or 0) if q is None else float(q),
                         "price": ln.get("price"), "discount_percent": ln.get("discount_percent"), "ganti_dari": pid,
                         **({"kiriman": ln["kiriman"]} if ln.get("kiriman") else {}),
                         **({"per_roll": int(it.get("qty_rolls") or 0), "roll_ids": ln.get("roll_tambah") or []} if it.get("purchase_mode") == "roll" else {})})
            lines.append({"product_id": pid, "remove": True})
        elif ln.get("remove"):
            lines.append({"product_id": pid, "remove": True})
        else:
            lines.append({k: ln[k] for k in ("product_id", "quantity", "price", "discount_percent", "kiriman", *mesin.ROLL_FIELDS) if ln.get(k)
                          or (k in ("quantity", "price", "discount_percent") and ln.get(k) is not None)})
    for a in body.get("add_items") or []:
        adds.append({"product_id": a.get("product_id") or "", "quantity": float(a.get("quantity") or 0),
                     "price": a.get("price"), "discount_percent": a.get("discount_percent"),
                     "ganti_dari": a.get("ganti_dari") or "",   # terisi hanya saat permintaan tersimpan diterapkan
                     **({"kiriman": a["kiriman"]} if a.get("kiriman") else {})})
    return {"header": header, "lines": lines, "adds": adds, "order_discount_percent": body.get("order_discount_percent")}


async def _periksa_siap(order: Dict[str, Any], siap: "ubah_sebagian.Siap", header: Dict[str, Any], qty_plan: Dict[str, Any], faktor: Dict[str, float],
                        harga: List[Dict[str, Any]], diskon_ganti: bool, menambah: bool) -> None:
    """PP-27 — yang sudah disiapkan gudang tidak berubah; selebihnya boleh. Kalimatnya menyebut angkanya dan jalan keluarnya."""
    if not (siap.berjalan or siap.jalan):
        return
    by_pid = {i["product_id"]: i for i in order.get("items") or []}
    if siap.berjalan and any(f in header for f in mesin.KIRIM_FIELDS):
        raise tolak(PESAN_KEPALA_KIRIM, "sudah_disiapkan", 409)
    if siap.berjalan and header:
        raise tolak(PESAN_KEPALA_LAIN, "sudah_disiapkan", 409)
    for pid, q in qty_plan.items():
        it = by_pid[pid]
        if h := ubah_sebagian.batas(siap, pid, nama_baris(it) or pid, it.get("unit") or "", faktor[pid], 0.0 if q is None else round(q * faktor[pid], 2)):
            raise tolak(h["message"], h["code"], 409, **({"sementara": True} if h.get("sementara") else {"suggestions": SARAN}))
    sudah = [by_pid[c["product_id"]] for c in harga if siap.diambil(c["product_id"]) > EPS]
    if sudah or (diskon_ganti and siap.ada):
        raise tolak(PESAN_HARGA_TERPISAH.format(barang=nama_baris(sudah[0]) if sudah else "dan diskon pesanan"), "harga_terpisah", 409)
    if siap.keluar() > EPS and not menambah:
        nanti = sum(0.0 if qty_plan.get(i["product_id"], 1) is None else round(qty_plan[i["product_id"]] * faktor[i["product_id"]], 2)
                    if i["product_id"] in qty_plan else baris_dasar(i) for i in order.get("items") or [])
        if nanti - siap.keluar() <= EPS:
            raise tolak("Tidak ada lagi yang dikirim sesudah perubahan ini. Pakai Tutup sisa di rincian pesanan, supaya pesanannya selesai dan "
                        "kelebihan bayarnya dikembalikan.", "tutup_sisa", 409)


async def _periksa_baris(order: Dict[str, Any], qty_plan: Dict[str, Any], faktor: Dict[str, float]) -> None:
    """Pemeriksaan pendahuluan baris lama: jumlah yang sudah dijanjikan PT lain dan barang Pesanan Khusus."""
    by_pid = {i["product_id"]: i for i in order.get("items") or []}
    for pid, q in qty_plan.items():
        it = by_pid[pid]
        nama = it.get("product_name") or it.get("sku") or pid
        pend = float(it.get("intercompany_pending_qty") or 0)
        if pend > EPS and (q is None or q * faktor[pid] + EPS < pend):
            raise tolak(f"{nama}: {pend:g} {it.get('base_unit') or it.get('unit') or ''} sedang diproses dari PT lain, jadi "
                        "tidak bisa dihapus, diganti, atau dikurangi di bawah jumlah itu.", "antar_pt", 409)
        if q is None and it.get("special_order_item_id"):
            raise tolak(f"{nama} berasal dari Pesanan Khusus. Batalkan barangnya lewat Pesanan Khusus.", "pesanan_khusus", 409)


async def _barang(order: Dict[str, Any], sisa: List[Dict[str, Any]], add: Dict[str, Any], actor: Dict[str, Any],
                  boleh_harga: bool) -> Dict[str, Any]:
    """Satu barang tambahan/pengganti sesudah semua syarat membuat pesanan diperiksa. Isian `beku` = yang disetujui.

    Harganya selalu dinilai terhadap harga daftar dan batas harga barang ITU, juga bila harga dan jumlahnya sama dengan barang
    yang digantikan. `_setara` = pengganti yang harga daftarnya sama dan tidak di bawah batas: satu-satunya pergantian yang
    tidak mengubah nilai. `_bendera` = kalimat batas harga untuk penyetuju."""
    from services import customer_price_service, line_scope, rnd_gate
    from services import product_exclusivity as pexcl
    from services import special_order_phase2 as p2
    if float(add["quantity"] or 0) <= 0:
        raise tolak("Jumlah barang tambahan harus lebih dari nol.")
    pid, tempat = add["product_id"], "Permintaan perubahan"
    prod = await db.products.find_one({"id": pid}, {"_id": 0})
    if not prod or prod.get("status") == "inactive":
        raise tolak("Barang yang dipilih tidak ditemukan atau nonaktif.")
    nama = prod.get("name") or pid
    lama = next((i for i in order.get("items") or [] if i["product_id"] == add.get("ganti_dari")), None)
    if add.get("rolls"):   # PP-27 — pengganti barang per roll: jumlahnya = panjang rollnya
        panjang = round(sum(x["take_qty"] for x in add["rolls"]), 2)
        add["quantity"] = panjang / to_base(prod, 1.0, (lama or {}).get("unit") or prod.get("base_unit", "meter"), await load_fixed_factors(), precision=6)
    if order.get("quality_class") == "bs" or prod.get("bs_kiloan"):
        raise tolak("Barang BS dipilih per roll atau per karung. Buat Pesanan BS baru untuk barang ini.", "pesanan_bs")
    await rnd_gate.assert_orderable([prod], entity_id=order.get("entity_id") or "", where=tempat)
    pexcl.assert_can_order(actor, prod)
    hanya_stok = p2.assert_customer_allowed(prod, order.get("customer_id") or "", where=tempat) == "grandfathered"
    line_scope.assert_can_order(actor, prod)
    baru = await mesin._new_item({**order, "items": sisa}, add, actor)
    beku: Dict[str, Any] = {k: baru[k] for k in ("unit", "price", "discount_percent", "quantity", "base_quantity",
                                                 "price_source", "price_record_id")}
    setara = False
    if lama:
        harga = await customer_price_service.untuk_pesanan(order["entity_id"], order.get("customer_id"), {
            lama["product_id"]: float(lama.get("base_quantity") or lama.get("quantity") or 0)}, {
            p["id"]: p async for p in db.products.find({"id": lama["product_id"]}, {"_id": 0})})
        satuan, tetap = lama.get("unit") or baru["unit"], await load_fixed_factors()
        beku.update({"unit": satuan, "base_quantity": to_base(prod, baru["quantity"], satuan, tetap),
                     "price": round(float(baru["price"]) * to_base(prod, 1.0, satuan, tetap, precision=6), 2)})
    daftar = float(beku["price"] or 0)
    if lama:
        # Harga daftarnya sama (mis. hanya beda warna) → harga & diskon baris lama ikut. Harga khusus disetujui untuk satu
        # barang, jadi tidak ikut pindah.
        setara = abs(float((harga.get(lama["product_id"]) or {}).get("price") or 0) - float(baru["price"])) < EPS and not (
            lama.get("special_price") or lama.get("price_approval_id") or lama.get("special_order_price"))
        if setara:
            beku.update({"price": float(lama.get("price") or 0), "discount_percent": float(lama.get("discount_percent") or 0),
                         "price_source": lama.get("price_source") or beku["price_source"]})
        if lama.get("required_grade"):
            beku["required_grade"] = lama["required_grade"]
        if add.get("rolls"):
            beku.update({"purchase_mode": "roll", "qty_rolls": len(add["rolls"]), "roll_lines": add["rolls"], "base_quantity": panjang})
    for f in mesin.PRICE_FIELDS:
        if add.get(f) is not None and abs(float(add[f]) - float(beku[f] or 0)) > 0.0001:
            if not boleh_harga:
                await _wajib_lihat_harga(actor)
            beku[f] = float(add[f])
            beku["price_source"] = "permintaan_perubahan"
            setara = False
    # harga daftar nol sudah diputus aturan PT di `mesin._new_item`
    if beku["price"] < 0 or beku["price"] <= 0 < float(baru["price"]):
        raise tolak(f"Harga {nama} harus lebih dari nol.")
    hasil = {**baru, **beku}
    potongan = daftar - float(beku["price"]) * (1 - float(beku["discount_percent"] or 0) / 100)
    bendera = await amd_svc._price_guard_flags([hasil], [], order.get("entity_id") or "") if potongan > 0.005 else []
    setara = setara and not bendera
    return {**hasil, "_beku": beku, "_ganti_dari": add.get("ganti_dari") or "", "_hanya_stok": hanya_stok,
            "_template": prod.get("template_id") or "", "_setara": setara, "_bendera": bendera,
            "_potongan": 0.0 if setara else round(max(potongan, 0.0) * float(beku["quantity"]), 2)}


async def _wajib_lihat_harga(actor: Dict[str, Any]) -> None:
    from services import nominal
    await nominal.wajib_lihat(actor, "harga_jual", "mengubah harga atau diskon baris pesanan")


async def _hitung(order: Dict[str, Any], items: List[Dict[str, Any]], diskon: float) -> Dict[str, Any]:
    return await compute_order_pricing(items, entity_id=order.get("entity_id") or "", order_discount_percent=diskon,
                                       tax_override=(order.get("tax_override") or None), snapshot=potret_dokumen(order))


def _nilai(d: Dict[str, Any]) -> Dict[str, float]:
    return {k: round(float(d.get(k) or 0), 2) for k in ("grand_total", "total_amount", "net_subtotal", "ppn_amount")}


def _sisi(it: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not it:
        return None
    return {"quantity": float(it.get("quantity") or 0), "unit": it.get("unit") or "", "price": float(it.get("price") or 0),
            "discount_percent": float(it.get("discount_percent") or 0),
            "line_total": round(float(it.get("line_total", it.get("subtotal")) or 0), 2)}


async def _rancang(order: Dict[str, Any], body: Dict[str, Any], actor: Dict[str, Any], izin: Dict[str, bool],
                   beku: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Periksa seluruh permintaan dan hitung hasilnya TANPA menulis. `beku` = barang baru yang sudah disetujui (saat
    diterapkan), jadi harga daftarnya tidak dibaca ulang."""
    u = _urai(order, body)
    siap = await ubah_sebagian.baca(order)
    per_roll = await ubah_roll.hitung(order, u["lines"], siap, actor, tersimpan=beku is not None)
    if any(u["header"].get(f) is not None for f in HEADER_BAYAR) and not izin["terms"]:
        from dependencies import denied
        raise denied([("order", "override")], detail="Termin dan cara bayar diubah oleh Admin Sales. Minta Admin Sales "
                                                     "mengajukannya, atau minta Admin menambahkan aksesnya.")
    if beku is None and u["header"].get("tax_override") is not None and str(u["header"]["tax_override"]) != str(order.get("tax_override") or ""):
        if not izin["tax"]:   # PP-10 — izin yang sama dengan membuat pesanan tanpa PPN
            from dependencies import denied
            raise denied([("order", "tax_override")], detail="Pesanan tanpa PPN hanya diajukan oleh yang berizin. Minta Manajer mengajukannya.")
        u["header"]["tax_override_by"] = actor.get("name") or ""
    if siap.berjalan and (kepala := {k: v for k, v in u["header"].items() if k in mesin.HEADER_LABEL and str(v).strip() != str(order.get(k) or "")}):
        await _periksa_siap(order, siap, kepala, {}, {}, [], False, True)   # sebelum isian alamatnya diperiksa
    header_patch, perubahan = await mesin._header(order, u["header"], can_loosen_term=izin["loosen_term"])
    _by, qty_plan, harga, beda = mesin._plan_lines(order, u["lines"])
    ganti = {a["ganti_dari"] for a in u["adds"] if a.get("ganti_dari")}
    perubahan += [c for c in beda if not (c["field"] == "remove" and c["product_id"] in ganti)]
    faktor = await faktor_pesanan(order.get("items") or [])
    await _periksa_baris(order, qty_plan, faktor)
    diskon_lama = float(order.get("order_discount_percent") or 0)
    diskon = diskon_lama if u["order_discount_percent"] is None else float(u["order_discount_percent"])
    diskon_ganti = abs(diskon - diskon_lama) > 0.0001
    await _periksa_siap(order, siap, {}, qty_plan, faktor, harga, diskon_ganti, bool(u["adds"]))
    if (harga or diskon_ganti) and not izin["price"]:
        await _wajib_lihat_harga(actor)
    lama = {i["product_id"]: i for i in order.get("items") or []}
    items = [dict(i) for i in order.get("items") or [] if qty_plan.get(i["product_id"], 1) is not None]
    by_pid = {i["product_id"]: i for i in items}
    for pid, q in qty_plan.items():
        if q is not None:
            by_pid[pid].update({"quantity": q, "base_quantity": round(q * faktor[pid], 2)})
    for c in harga:
        it = by_pid[c["product_id"]]
        nama = nama_baris(it) or it.get("sku") or c["product_id"]
        if c["field"] == "price" and c["to"] <= 0:
            raise tolak(f"Harga {nama} harus lebih dari nol.")
        if c["field"] == "discount_percent" and not 0 <= c["to"] <= 100:
            raise tolak(f"Diskon {nama} harus antara 0 dan 100 persen.")
        perubahan.append(mesin._chg(nama, c["field"], amd_svc.FIELD_LABEL[c["field"]], float(it.get(c["field"]) or 0),
                                    c["to"], c["product_id"]))
        it[c["field"]] = c["to"]
    if diskon_ganti:
        if not 0 <= diskon <= 100:
            raise tolak("Diskon pesanan harus antara 0 dan 100 persen.")
        perubahan.append(mesin._chg("Pesanan", "order_discount_percent", amd_svc.FIELD_LABEL["order_discount_percent"],
                                    diskon_lama, diskon))
    from services import versi_warna
    baru: List[Dict[str, Any]] = []
    for n, a in enumerate(u["adds"]):
        if beku is not None:
            it = await mesin._new_item({**order, "items": items + baru}, {**a, "beku": beku[n]["beku"]}, actor)
            it.update({"_beku": beku[n]["beku"], "_ganti_dari": a.get("ganti_dari") or "", "_hanya_stok": False,
                       "_template": "", "_setara": bool(beku[n].get("setara")), "_bendera": [], "_potongan": 0.0})
        else:
            await ubah_roll.pengganti(order, a, siap)
            it = await _barang(order, items + baru, a, actor, izin["price"])
        await versi_warna.tandai_baris([it])   # VP-3 — dua versi bernama sama: dampak dan riwayatnya menyebut versinya
        if it.get("versi_warna"):    # nama penggantinya tidak ikut disaring untuk yang tidak melihat mutu, jadi ditulis tanpa mutu
            p = await db.products.find_one({"id": it["product_id"]}, {"_id": 0}) or {}
            it["_nama_versi"] = nama_baris({**it, "product_name": nama_warna(p)})
        baru.append(it)
        asal = lama.get(it["_ganti_dari"])
        if asal:
            p = await db.products.find_one({"id": asal["product_id"]}, {"_id": 0}) or {}
            warna = bool(it["_template"]) and it["_template"] == p.get("template_id")
            dari, ke = nama_baris(asal), nama_baris(it)
            if asal.get("versi_warna") or it.get("versi_warna"):   # riwayatnya dibaca juga oleh yang tidak melihat mutu
                dari, ke = nama_baris({**asal, "product_name": nama_warna(p)}), it.get("_nama_versi") or nama_warna(
                    await db.products.find_one({"id": it["product_id"]}, {"_id": 0}) or {"name": ke})
            c = mesin._chg(nama_baris(asal) or asal["product_id"], "replace", "Ganti warna" if warna else
                           "Ganti barang", dari, ke, asal["product_id"])
            perubahan.append({**c, "to_product_id": it["product_id"], "quantity_from": float(asal.get("quantity") or 0),
                              "quantity_to": it["quantity"], "unit": it["unit"]})
        else:
            perubahan.append(mesin._chg(nama_baris(it), "add", "Tambah barang", 0, it["quantity"], it["product_id"]))
    if not perubahan:
        raise tolak("Belum ada yang diubah.")
    semua = items + [{k: v for k, v in b.items() if not k.startswith("_")} for b in baru]
    if not semua:
        raise tolak("Semua barang dihapus. Bila pesanannya tidak jadi, batalkan pesanan ini.")
    # G1-I — sebelum pesan sakelar diskon: harga akhir Rp0 ditolak dinyalakan atau tidak sakelarnya
    if alasan := alasan_harga_akhir_nol(order.get("items") or [], diskon_lama, items, diskon, tambahan=baru):
        raise tolak(alasan)
    # VP-3 — pindah atau campur versi warna: orang toko yang setuju ikut tercatat
    setuju = body["versi_setuju"] if beku is not None and "versi_setuju" in body else await versi_warna.periksa_perubahan(
        order, semua, body.get("versi_approval"), actor)
    if beku is None:   # sama dengan membuat pesanan; yang sudah disetujui tidak ditolak karena pengaturannya berganti
        ubah = [i for i in items if qty_plan.get(i["product_id"])] + baru
        await minimum_potong.periksa([i for i in ubah if i.get("purchase_mode") != "roll" and not i.get("is_sample")], order.get("entity_id") or "")
    rencana = await ubah_sebagian.susun_rencana(
        order, semua, {*qty_plan, *(b["product_id"] for b in baru)}, {x["product_id"]: x["kiriman"] for x in (*u["lines"], *u["adds"]) if x.get("kiriman")},
        {b["product_id"]: b["_ganti_dari"] for b in baru if b["_ganti_dari"]}, siap,
        {x["product_id"]: x["roll_lepas"] for x in u["lines"] if x.get("roll_lepas")}) if qty_plan or baru or any(x.get("kiriman") for x in u["lines"]) else None
    ppn_ganti = "tax_override" in header_patch
    baris_berubah = bool(qty_plan or baru or harga or diskon_ganti or ppn_ganti)
    dihitung = await _hitung({**order, **header_patch}, semua, diskon) if baris_berubah else order
    if harga or baru or diskon_ganti:
        await _diskon_boleh(order, harga, diskon_ganti, baru)
    hasil = {i["product_id"]: i for i in dihitung.get("items") or []}
    rincian = _rincian(lama, hasil, qty_plan, harga, baru)
    if qty_plan or baru:
        pindah = await versi_warna.pindah_versi(order.get("items") or [], dihitung.get("items") or [])
        for x in rincian:
            if x["product_id"] in pindah and x["action"] != "ganti":
                x["action"] = PINDAH_VERSI
    naik, turun = (sum(max(arah * x["delta"], 0) for x in rincian) for arah in (1, -1))
    sebelum, sesudah = _nilai(order), _nilai(dihitung)
    delta = round(sesudah["grand_total"] - sebelum["grand_total"], 2)
    # bernilai = ada baris yang berubah jumlah/harganya, walau totalnya kebetulan sama; ganti warna seharga tidak.
    # Bobot = nilai mutlak yang dinilai jenjang persetujuan, termasuk potongan barang baru terhadap harga daftarnya.
    bernilai = baris_berubah and (diskon_ganti or abs(delta) >= EPS or any(x["action"] not in ("ganti", PINDAH_VERSI) for x in rincian))
    hanya_harga = bernilai and bool(harga or diskon_ganti) and not (qty_plan or baru or header_patch)
    return {"order": order, "urai": u, "header_patch": header_patch, "changes": perubahan, "lines": rincian,
            "items": semua, "baru": baru, "qty_plan": qty_plan, "priced": dihitung, "diskon": diskon,
            "diskon_ganti": diskon_ganti, "before": sebelum, "after": sesudah, "delta": delta, "bernilai": bernilai,
            "persen": round(abs(delta) / sebelum["grand_total"] * 100, 4) if sebelum["grand_total"] else 0.0,
            "bobot": round(max(abs(delta), naik, turun, sum(b["_potongan"] for b in baru)), 2), "hanya_harga": hanya_harga,
            "bendera": [x for b in baru for x in b["_bendera"]] + _jadi_nol(sebelum, sesudah, semua) + await _di_bawah_minimum(items, qty_plan, harga),
            "rencana": rencana, "siap": siap, "per_roll": per_roll, "turun": _yang_turun(lama, semua, u["lines"]),
            "harga_berubah": bool(harga or diskon_ganti or any(
                b["_beku"].get("price_source") == "permintaan_perubahan" for b in baru)),
            "ppn_berubah": ppn_ganti, "termin_berubah": "payment_term_code" in header_patch, "versi_setuju": setuju, "versi_cabut": body.get("versi_cabut") or ""}


def _yang_turun(lama: Dict[str, Any], semua: List[Dict[str, Any]], lines: List[Dict[str, Any]]) -> List[str]:
    """Barang yang diminta dikurangi, dihapus, diganti, atau dilepas rollnya: tidak diambil gudang selama permintaannya menunggu."""
    kini = {i["product_id"]: baris_dasar(i) for i in semua}
    lepas = {ln["product_id"] for ln in lines if ln.get("roll_lepas")}
    return [p for p, it in lama.items() if p in lepas or kini.get(p, 0.0) < baris_dasar(it) - EPS]


async def _di_bawah_minimum(items: List[Dict[str, Any]], qty_plan: Dict[str, Any], harga: List[Dict[str, Any]]) -> List[str]:
    """PG-748 — jumlah barang berharga khusus turun di bawah jumlah minimum harga khususnya: pemutusnya melihat minimum dan harga biasanya."""
    out = []
    ganti_harga = {c["product_id"] for c in harga if c["field"] == "price"}
    for it in items:
        if not (it.get("special_price") and it.get("price_approval_id") and qty_plan.get(it["product_id"])) or it["product_id"] in ganti_harga:
            continue
        izin = await db.price_approvals.find_one({"id": it["price_approval_id"]}, {"_id": 0, "min_quantity": 1}) or {}
        batas = float(izin.get("min_quantity") or 0)
        if batas > 0 and baris_dasar(it) + EPS < batas:
            biasa = float(it.get("normal_price") or 0)
            out.append(f"Harga khusus {nama_baris(it)} berlaku untuk minimal {batas:g} {it.get('base_unit') or it.get('unit') or ''}. Jumlahnya menjadi "
                       f"{baris_dasar(it):g}, dan harganya tetap {rupiah(float(it.get('price') or 0))}" + (f" (harga biasa {rupiah(biasa)})." if biasa else "."))
    return out


def _jadi_nol(sebelum: Dict[str, float], sesudah: Dict[str, float], items: List[Dict[str, Any]]) -> List[str]:
    """Yang tersisa hanya barang yang sejak dulu Rp0 (mis. bonus): boleh, tetapi penyetuju harus melihatnya dengan jelas."""
    if sesudah["grand_total"] >= EPS or sebelum["grand_total"] < EPS:
        return []
    nama = list(dict.fromkeys(i.get("product_name") or i.get("sku") or "" for i in items))
    return [f"Nilai pesanan menjadi Rp0: yang tersisa hanya {', '.join(nama[:3])} yang harganya Rp0. Bila pesanannya tidak jadi, "
            "batalkan pesanannya."]


async def _diskon_boleh(order, harga, diskon_ganti, baru) -> None:
    """Diskon yang sedang dimatikan tidak akan mengubah nilai — dikatakan, bukan diterima diam-diam."""
    jual = (await get_effective_settings(order.get("entity_id") or "")).get("sales") or {}
    baris = any(c["field"] == "discount_percent" and c["to"] > 0 for c in harga) or any(
        b["_beku"].get("price_source") == "permintaan_perubahan" and float(b.get("discount_percent") or 0) > 0 for b in baru)
    if baris and not jual.get("allow_item_discount"):
        raise tolak("Diskon per barang sedang dimatikan untuk PT ini. Ubah harga satuannya, atau minta Admin menyalakan "
                    "diskon per baris di Pengaturan.", "diskon_mati")
    if diskon_ganti and not jual.get("allow_order_discount"):
        raise tolak("Diskon pesanan sedang dimatikan untuk PT ini. Ubah harga satuannya, atau minta Admin menyalakan diskon "
                    "pesanan di Pengaturan.", "diskon_mati")


def _rincian(lama: Dict[str, Any], hasil: Dict[str, Any], qty_plan: Dict[str, Any], harga: List[Dict[str, Any]],
             baru: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris yang tersentuh: sebelum → sesudah + selisihnya (tanpa PPN). `ganti` = barang lain yang harga daftarnya sama
    (`_setara`), jumlah & harga tetap; pergantian lain (`ganti_nilai`) mengubah nilai walau angkanya kebetulan sama."""
    out: List[Dict[str, Any]] = []
    ganti = {b["_ganti_dari"]: b for b in baru if b["_ganti_dari"]}
    sentuh = list(dict.fromkeys([*qty_plan, *(c["product_id"] for c in harga)]))
    for pid in sentuh + [b["product_id"] for b in baru if not b["_ganti_dari"]]:
        a, g = lama.get(pid), ganti.get(pid)
        b = hasil.get(g["product_id"]) if g else hasil.get(pid)
        s, t = _sisi(a), _sisi(b)
        sama = bool(s and t) and all(abs(s[k] - t[k]) < 0.0001 for k in ("quantity", "price", "discount_percent"))
        aksi = ("tambah" if not a else "hapus" if not b else "ubah" if not g else
                "ganti" if sama and g["_setara"] else "ganti_nilai")
        out.append({"product_id": pid, "product_name": nama_baris(a or b or {}) or pid, "action": aksi,
                    **({"to_product_id": g["product_id"], "to_product_name": g.get("_nama_versi") or g["product_name"]} if g else {}),
                    "before": s, "after": t,
                    "delta": round((t or {}).get("line_total", 0) - (s or {}).get("line_total", 0), 2)})
    return out


# ── Dampak stok ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def _kota_lain(r: Dict[str, Any], pilihan: str) -> Optional[Dict[str, Any]]:
    """Alamat atau cara ambil berubah → roll yang dipegang di luar kota yang baru (`pesanan_ganti_kota`). Diambil sendiri:
    selalu dilepas dan dicarikan gantinya di kota tempat ambil. Dikirim: pengguna memilih, bawaannya tetap dipegang."""
    order, patch = r["order"], r["header_patch"]
    if not {"shipping_address", "fulfillment_method", "fulfillment_site_id"} & set(patch):
        return None
    kepala = {**order, **patch}
    if patch.get("shipping_address"):
        kepala["shipping_city"] = patch["shipping_address"].get("city") or order.get("customer_city", "")
    if kepala.get("fulfillment_method") == "ambil":
        dampak = await ganti_kota.rencana(order, kepala, r["qty_plan"])
        if any(d["blocked"] for d in dampak):
            raise tolak(" ".join(d["message"] for d in dampak if d["blocked"]), "roll_kota_lain")
        if not dampak:
            return None
        return {"city": dampak[0]["city"], "city_key": kunci_kota(kepala.get("fulfillment_city")), "pickup": True,
                "can_choose": False, "choice": LEPAS, "lines": [_baris_kota(d) for d in dampak]}
    kota = kunci_kota(ap.kota_kirim(kepala))
    if not kota:
        return None
    k = {"city": nama_kota(kota), "city_key": kota, "pickup": False, "can_choose": kota in await daftar_kota()}
    dampak = await ganti_kota.rencana(order, {**kepala, **_pindah_kota({**k, "choice": LEPAS})}, r["qty_plan"], kota)
    return {**k, "choice": LEPAS if k["can_choose"] and pilihan == LEPAS else PEGANG,
            "lines": [_baris_kota(d) for d in dampak]} if dampak else None


def _baris_kota(d: Dict[str, Any]) -> Dict[str, Any]:
    return {**{k: d[k] for k in ("product_id", "product_name", "unit", "needed_qty", "message")},
            "quantity": d["released_qty"], "cities": list(d["from_cities"])}


async def _dampak_stok(r: Dict[str, Any], kota: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Perkiraan cadangan sesudah perubahan (tidak mencadangkan apa pun)."""
    order, patch = r["order"], r["header_patch"]
    nanti = {**order, "items": r["items"], **{f: patch[f] for f in (
        "fulfillment_method", "fulfillment_site_id", "fulfillment_city") if f in patch}, **_pindah_kota(kota)}
    if patch.get("shipping_address"):
        nanti["shipping_city"] = patch["shipping_address"].get("city") or order.get("customer_city", "")
    ctx = await ap.dari_pesanan(nanti)
    dilepas = {b["product_id"]: b for b in (kota or {}).get("lines") or [] if kota["choice"] == LEPAS}
    lepas = {pid: b["quantity"] for pid, b in dilepas.items()}
    lama = {i["product_id"]: i for i in order.get("items") or []}
    sesudah = {i["product_id"]: i for i in r["items"]}
    baris = []
    for pid in dict.fromkeys([*r["qty_plan"], *(b["product_id"] for b in r["baru"]), *lepas]):
        it = sesudah.get(pid) or lama[pid]
        pegang = mesin._qty(await mesin._held(order["id"], pid)) if pid in lama else 0.0
        butuh = 0.0 if pid not in sesudah else round(
            float(it.get("base_quantity") or it.get("quantity") or 0) - float(it.get("intercompany_pending_qty") or 0) - r["siap"].keluar(pid), 2)
        lama_kurang = 0.0
        if pid in dilepas and pid not in r["qty_plan"]:   # hanya yang dilepas yang dicarikan ganti; kekurangan lama tetap menunggu
            lama_kurang = round(max(0.0, butuh - (pegang - lepas[pid]) - dilepas[pid]["needed_qty"]), 2)
            butuh = round(butuh - lama_kurang, 2)
        tetap = round(min(butuh, pegang - lepas.get(pid, 0.0)), 2)
        tambah, info = 0.0, {}
        if pid in r["per_roll"] and pid in sesudah:   # PP-27 — rollnya sudah ditunjuk: tidak ada yang dicarikan sendiri
            turun, tambah = r["per_roll"][pid]
            tetap = round(pegang - turun, 2)
        elif butuh - tetap > EPS:
            info = await ap.pratinjau(ctx, pid, round(butuh - tetap, 2))
            tambah = float(info.get("reserved_qty") or 0)
            if lepas.get(pid) and kota and not kota["pickup"]:   # roll yang dilepas masih boleh dipakai lagi
                tambah = min(butuh - tetap, tambah + lepas[pid])
        kurang = round(max(butuh - tetap - tambah, 0.0) + lama_kurang, 2)
        baris.append({"product_id": pid, "product_name": nama_baris(it) or pid,
                      "unit": it.get("base_unit") or it.get("unit") or "", "held_before": pegang,
                      "held_after": round(tetap + tambah, 2), "reserved_more": round(tambah, 2),
                      "released": round(pegang - tetap, 2), "waiting": kurang,
                      "waiting_lot": round(float(info.get("lot_blocked_qty") or 0), 2) > EPS,
                      "city_note": info.get("city_note") or "",
                      "stock_elsewhere": (info.get("stock_elsewhere") or []) if kurang > EPS else []})
        if kurang > EPS and any(b["product_id"] == pid and b["_hanya_stok"] for b in r["baru"]):
            raise tolak(f"{it.get('product_name') or pid} hanya boleh dijual dari stok yang ada. Yang tersedia "
                        f"{round(tambah, 2):g} {it.get('base_unit') or ''}.", "hanya_stok")
    return {"lines": baris, "other_city": kota}


def _pindah_kota(kota: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Dikirim dan roll kota lain dilepas: stok dicari mulai dari kota tujuan."""
    if not kota or kota["choice"] != LEPAS or kota["pickup"]:
        return {}
    return {"fulfillment_city": kota["city_key"], "fulfillment_site_id": ""}


# ── Persetujuan & dampak uang ───────────────────────────────────────────────────────────────────────────────────────
async def _peran_harga() -> List[str]:
    from services import approval_policy_service as aps
    m, a = amd_svc.PRICE_EDIT_PERMISSION.split(".")
    return [rid for rid, ada in (await aps._role_permission_index([(m, a)])).items() if ada]


async def _putusan(r: Dict[str, Any]) -> Dict[str, Any]:
    """Perlu persetujuan? siapa? → field dokumen permintaan (`amendment_service.evaluate_policy`, Aturan Persetujuan)."""
    from services import approval_policy_service as aps
    order = r["order"]
    eid = order.get("entity_id") or ""
    policy = await amd_svc.policy_snapshot(eid)
    out: Dict[str, Any] = {"policy": policy, "requires_approval": False, "required_role": "", "approval_amount": 0.0,
                           "approval_permission": "", "extra_permission": "", "approvers": [], "roles": [], "explain": []}
    if not r["bernilai"]:
        out["explain"] = ["Nilai pesanan tidak berubah, jadi langsung berlaku."]
        return out
    dasar, sebelumnya = await amd_svc._prior_amendment_load(order["id"], r["before"]["grand_total"])
    v = amd_svc.evaluate_policy(r["delta"], dasar, policy, False, cumulative_abs=sebelumnya + r["bobot"])
    bendera = await amd_svc._price_guard_flags(
        [i for i in r["items"] if i["product_id"] in {c["product_id"] for c in r["changes"]
                                                      if c["field"] in mesin.PRICE_FIELDS}],
        order.get("items") or [], eid) if r["harga_berubah"] else []
    bendera += r["bendera"]   # barang tambahan/pengganti di bawah batas harganya, dan pesanan yang jadi Rp0
    out.update({"requires_approval": bool(v["requires_approval"] or bendera), "approval_amount": v["approval_amount"],
                "required_role": v["required_role"] or (policy["approver_role"] if bendera else ""),
                "explain": [e for e in v["explain"] if not (bendera and e.startswith("Dampak di bawah"))] + bendera})
    if not out["requires_approval"]:
        return out
    batas = float(policy["admin_approval_above"] or 0)
    if r["hanya_harga"] and not 0 < batas <= v["approval_amount"]:   # di atas batas: jenjangnya sama dengan ubah jumlah
        roles = await _peran_harga()
        out.update({"approval_permission": amd_svc.PRICE_EDIT_PERMISSION, "roles": roles, "approvers": aps._labels(roles)})
        return out
    roles = await aps.roles_allowed("amendment", eid or None, v["approval_amount"])
    out["approvers"] = await aps.who_can_decide("amendment", eid or None, v["approval_amount"])
    if r["harga_berubah"]:   # harga ikut berubah → pemutusnya juga harus boleh menyetujui harga
        boleh = await _peran_harga()
        out["extra_permission"] = amd_svc.PRICE_EDIT_PERMISSION
        roles = [x for x in roles or boleh if x in boleh]
        out["approvers"] = aps._labels(roles) or out["approvers"]
    out["roles"] = roles
    return out


async def _dampak_uang(r: Dict[str, Any]) -> Dict[str, Any]:
    from services.customer_service import _order_grand_total, _order_paid
    order, delta = r["order"], r["delta"]
    dibayar = round(_order_paid(order), 2)
    nilai_lama = round(_order_grand_total(order), 2)
    bayar = {"paid": dibayar, "due_before": round(nilai_lama - dibayar, 2), "due_after": round(nilai_lama + delta - dibayar, 2)}
    bayar["overpaid_after"] = round(max(-bayar["due_after"], 0.0), 2)
    faktur = await _faktur(order["id"])
    if not faktur or not r["bernilai"] or abs(delta) < EPS:
        return {"payment": bayar, "invoice": None, "invoice_number": (faktur or {}).get("number", "")}
    ppn = round(abs(r["after"]["ppn_amount"] - r["before"]["ppn_amount"]), 2)
    return {"payment": bayar, "invoice_number": faktur.get("number", ""), "invoice": {
        "number": faktur.get("number", ""), "note_kind": "debit_note" if delta > 0 else "credit_note",
        "note_amount": abs(delta), "note_net": round(abs(delta) - ppn, 2), "note_ppn": ppn}}


async def _periksa_nilai(r: Dict[str, Any]) -> None:
    """Yang menahan perubahan NILAI, diperiksa saat pratinjau, diajukan, dan diterapkan."""
    order = r["order"]
    if r["bernilai"] or r["termin_berubah"]:
        from services import payment_code_service as pcs
        kunci = await pcs.alasan_kunci_ubah(order)   # G2-A T3 (M4)
        if kunci:
            raise tolak(kunci)
    if r["bernilai"]:
        nota = await _nota_lama(order["id"])
        if nota:
            raise tolak(f"Pesanan ini sudah punya nota koreksi {nota}, jadi nilainya tidak bisa diubah lagi di sini. Buat "
                        "pesanan baru untuk tambahannya, atau ajukan retur sesudah barangnya diterima.", "nota_lama", 409)
    if r["ppn_berubah"] and await _faktur(order["id"], True):
        raise tolak("Faktur pajak pesanan ini sudah terbit, jadi PPN-nya tidak bisa diubah lagi. Batalkan fakturnya dulu bila memang keliru.",
                    "faktur_terbit", 409)
    if abs(r["delta"]) >= EPS:
        cicilan = await amd_svc.alasan_rencana_cicilan(order["id"])
        if cicilan:
            raise tolak(cicilan, "rencana_cicilan", 409)


async def _susun(order: Dict[str, Any], body: Dict[str, Any], actor: Dict[str, Any],
                 izin: Optional[Dict[str, bool]] = None) -> Dict[str, Any]:
    """Rancangan lengkap + dampak. Dipakai pratinjau, ajukan, dan nilai ulang, jadi semuanya memakai pemeriksaan yang sama."""
    r = await _rancang(order, body, actor, izin or await _izin(actor))
    await _periksa_nilai(r)
    if r["bernilai"]:
        r["tunggu"] = await _menunggu(order["id"])
    r["kota"] = await _kota_lain(r, str(body.get("other_city_rolls") or ""))
    r["stok"] = await _dampak_stok(r, r["kota"])
    r["putusan"] = await _putusan(r)
    r["uang"] = await _dampak_uang(r)
    return r


def _tolak_bila_menunggu(r: Dict[str, Any]) -> None:
    t = r.get("tunggu")
    if t:
        raise tolak(f"Permintaan {t.get('number')} dari {t.get('proposed_by') or 'pengguna lain'} masih menunggu persetujuan. "
                    "Tunggu putusannya, atau minta penyetuju menolaknya dulu.", "masih_menunggu", 409, number=t.get("number"))


async def _saring_harga(baris: List[Dict[str, Any]], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Baris perubahan harga untuk pembaca yang tidak boleh melihat harga jual (kuncinya `from`/`to`, jadi tidak
    tertangkap penyamar umum)."""
    from nominal_registry import MASK
    from services import nominal
    if "harga_jual" not in await nominal.tersembunyi_untuk(actor):
        return baris
    return [{**c, "from": MASK, "to": MASK} if c.get("field") == "price" else c for c in baris]


async def untuk_layar(amd: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Dokumen permintaan untuk layar: tanpa isian internal dan jalur berkas; harga disamarkan bila perlu."""
    out = {k: v for k, v in (amd or {}).items() if k not in ("payload", "nota_basis")}
    out["changes"] = await _saring_harga(out.get("changes") or [], actor)
    out["attachments"] = [{k: v for k, v in a.items() if k != "path"} for a in out.get("attachments") or []
                          if isinstance(a, dict) and not a.get("is_deleted")]
    return out


def _hanya_harga(order: Dict[str, Any], body: Dict[str, Any]) -> bool:
    """Yang diminta hanya harga atau diskon: tidak ada jumlah, roll, kiriman, barang, atau isian kepala yang berubah."""
    by_pid = {i.get("product_id"): i for i in order.get("items") or []}
    baris = body.get("lines") or []
    return _hanya_harga_body(body) and (bool(body.get("order_discount_percent") is not None) or any(
        ln.get(f) is not None for ln in baris for f in mesin.PRICE_FIELDS)) and not any(
        ln.get("kiriman") or any(ln.get(f) for f in mesin.ROLL_FIELDS) or (ln.get("quantity") is not None and abs(
            float(ln["quantity"]) - float((by_pid.get(ln.get("product_id")) or {}).get("quantity") or 0)) > 0.0001) for ln in baris)


def _hanya_harga_body(body: Dict[str, Any]) -> bool:
    baris = body.get("lines") or []
    return not ({k: v for k, v in (body.get("header") or {}).items() if v is not None} or body.get("add_items")) and all(
        not ln.get("remove") and not ln.get("replace_with") for ln in baris)


async def _harga_saja(order: Dict[str, Any], body: Dict[str, Any], halangan: Dict[str, Any], actor: Dict[str, Any]
                      ) -> Tuple[List[Dict[str, Any]], Optional[float]]:
    """Barang sudah disiapkan: hanya harga/diskon yang diteruskan ke koreksi yang sudah ada; selain itu ditolak + saran."""
    by_pid = {i["product_id"]: i for i in order.get("items") or []}
    ubah_jumlah = any(ln.get("quantity") is not None and abs(float(ln["quantity"]) - float(
        (by_pid.get(ln.get("product_id")) or {}).get("quantity") or 0)) > 0.0001 for ln in body.get("lines") or [])
    if not halangan["price_only"] or not _hanya_harga_body(body) or ubah_jumlah:
        raise tolak(halangan["message"], halangan["code"], 409, suggestions=halangan["suggestions"])
    if not (await _izin(actor))["price"]:
        await _wajib_lihat_harga(actor)
    return ([{"product_id": ln["product_id"], "field": f, "to": float(ln[f])} for ln in body.get("lines") or []
             for f in mesin.PRICE_FIELDS if ln.get(f) is not None], body.get("order_discount_percent"))


async def pratinjau(order: Dict[str, Any], body: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    await _cek_dilihat(order, body, actor)
    halangan = await _halangan(order, _hanya_harga(order, body))
    if halangan:
        return await _pratinjau_harga_saja(order, body, halangan, actor)
    r = await _susun(order, body, actor)
    p = r["putusan"]
    return {
        "mode": "semua", "changes": await _saring_harga(r["changes"], actor), "lines": r["lines"],
        "changes_value": r["bernilai"], "requires_approval": p["requires_approval"], "approvers": p["approvers"],
        "approval_permission": p["approval_permission"], "explain": p["explain"], "method": "re_derive",
        "method_label": _label_cara(r), "issued": False, "issued_reason": "", "policy": p["policy"],
        "required_role": p["required_role"], "approval_amount": p["approval_amount"],
        "before": r["before"], "after": r["after"],
        "impact": {"amount_before": r["before"]["grand_total"], "amount_after": r["after"]["grand_total"],
                   "delta": r["delta"], "delta_pct": r["persen"]},
        "returned_notes": [], "stock": r["stok"], **r["uang"],
        "pending": {k: r["tunggu"].get(k) for k in ("id", "number", "proposed_by")} if r.get("tunggu") else None,
    }


async def _pratinjau_harga_saja(order, body, halangan, actor) -> Dict[str, Any]:
    from services import approval_policy_service as aps
    changes, diskon = await _harga_saja(order, body, halangan, actor)
    pv = await amd_svc.preview("sales_order", order["id"], changes, "", diskon)
    wajib = pv["requires_approval"] or bool(pv["policy"].get("perubahan_nilai_wajib_setuju"))
    r = {"order": order, "delta": pv["impact"]["delta"], "bernilai": True, "before": pv["before"], "after": pv["after"]}
    uang = await _dampak_uang(r)
    if pv["method"] != "re_derive" and not uang["invoice"]:
        uang["invoice"] = {"number": "", "note_kind": pv["method"], "note_amount": abs(pv["impact"]["delta"])}
    return {"mode": "harga_saja", "changes": await _saring_harga(pv["changes"], actor), "lines": [], "changes_value": True,
            "requires_approval": wajib, "approval_permission": "", "method": pv["method"],
            **{k: pv[k] for k in ("method_label", "issued", "issued_reason", "policy", "required_role", "approval_amount")},
            "approvers": await aps.who_can_decide("amendment", order.get("entity_id") or None, pv["approval_amount"])
            if wajib else [], "explain": pv["explain"], "before": pv["before"], "after": pv["after"], "impact": pv["impact"],
            "returned_notes": pv["returned_notes"], "stock": {"lines": [], "other_city": None}, "pending": None, **uang}


# ── Ajukan ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _alasan_bawaan(r: Dict[str, Any]) -> str:
    f = {c["field"] for c in r["changes"]}
    if f <= {"price"}:
        return "price_correction"
    if f <= {"discount_percent", "order_discount_percent"}:
        return "discount_grant"
    return "qty_adjustment" if f <= {"quantity"} else "permintaan_toko"


async def _alasan(kode: str, bawaan: str) -> Dict[str, Any]:
    if kode:
        return await amd_svc._reason_or_fail(kode, "sales_order")
    await amd_svc.ensure_reasons()
    # alasan bawaan yang dimatikan Admin tidak boleh menghentikan permintaan yang memang tidak memilih alasan
    return safe_doc(await db[amd_svc.REASON_COLL].find_one({"code": bawaan}, {"_id": 0})) or {"code": bawaan, "label": "Permintaan toko"}


def _label_cara(r: Dict[str, Any]) -> str:
    nota = r["uang"]["invoice"]
    if not r["bernilai"]:
        return "Langsung berlaku, nilai tetap"
    return "Pesanan dihitung ulang" + ("" if not nota else (
        ", Nota Debit terbit otomatis" if nota["note_kind"] == "debit_note" else ", Nota Kredit terbit otomatis"))


def _isi_dokumen(order: Dict[str, Any], r: Dict[str, Any]) -> Dict[str, Any]:
    """Isi dokumen permintaan yang berasal dari rancangan: dipakai saat diajukan dan saat dinilai ulang."""
    p = r["putusan"]
    return {
        "changes": r["changes"], "before": r["before"], "after": r["after"],
        "impact": {"amount_before": r["before"]["grand_total"], "amount_after": r["after"]["grand_total"],
                   "delta": r["delta"], "delta_pct": r["persen"]},
        "method": "re_derive", "method_label": _label_cara(r), "issued": False, "issued_reason": "", "explain": p["explain"],
        "returned_notes": [], "nota_basis": {},   # barang diretur = sudah terkirim: nilainya lewat koreksi harga, bukan di sini
        "required_role": p["required_role"], "approval_amount": p["approval_amount"], "bobot": r["bobot"],
        "jenis": JENIS, "changes_value": r["bernilai"], "lines": r["lines"], "approvers": p["approvers"],
        "stock_impact": r["stok"], "payment_impact": r["uang"]["payment"], "invoice_impact": r["uang"]["invoice"],
        "approval_permission": p["approval_permission"], "extra_permission": p["extra_permission"],
        "tahan_ambil": ubah_sebagian.tahan_ambil(r["turun"], (r["rencana"] or {}).get("turun") or {},
                                                 any(f in r["header_patch"] for f in mesin.KIRIM_FIELDS)),
        "payload": {"permintaan": {
            "header": r["urai"]["header"], "lines": r["urai"]["lines"],
            "add_items": [{**{k: a[k] for k in ("product_id", "quantity", "kiriman") if k in a},
                           "ganti_dari": a.get("ganti_dari") or "", "beku": b["_beku"], "setara": b["_setara"]}
                          for a, b in zip(r["urai"]["adds"], r["baru"])],
            "order_discount_percent": r["diskon"] if r["diskon_ganti"] else None,
            "other_city_rolls": (r["kota"] or {}).get("choice", ""), "versi_setuju": r["versi_setuju"],
            **({"versi_cabut": r["versi_cabut"]} if r["versi_cabut"] else {})},
            "dasar": {**_dasar(order), "rencana_versi": int(order.get("rencana_versi") or 0)}, "updated_at": order.get("updated_at")}}


async def ajukan(order: Dict[str, Any], body: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Simpan permintaan → dokumen (`auto_applied` = sudah berlaku, `pending_approval` = menunggu). `order` hanya menunjuk
    pesanannya; yang dinilai selalu dibaca ulang di dalam kunci."""
    async with kunci_pesanan(order["id"], "ubah pesanan"):
        return await _ajukan(await amd_svc._load_order(order["id"]), body, actor)


async def _ajukan(order: Dict[str, Any], body: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    note = (body.get("note") or "").strip()
    await _cek_dilihat(order, body, actor)
    halangan = await _halangan(order, _hanya_harga(order, body))
    if halangan:
        changes, diskon = await _harga_saja(order, body, halangan, actor)
        _tolak_bila_menunggu({"tunggu": await _menunggu(order["id"])})
        alasan = await _alasan(body.get("reason_code") or "", "price_correction" if changes else "discount_grant")
        return await amd_svc.propose("sales_order", order["id"], alasan["code"], changes, actor, note=note,
                                     attachments=body.get("attachments"), order_discount_percent=diskon, wajib_setuju=True)
    r = await _susun(order, body, actor)
    _tolak_bila_menunggu(r)
    p = r["putusan"]
    batas = float(p["policy"].get("require_note_above") or 0)
    if batas > 0 and abs(r["delta"]) >= batas and not note:
        raise tolak(f"Perubahan sebesar {rupiah(abs(r['delta']))} wajib diberi catatan (batasnya {rupiah(batas)}).")
    alasan = await _alasan(body.get("reason_code") or "", _alasan_bawaan(r))
    isi = _isi_dokumen(order, r)
    amd = await amd_svc._amd_doc({
        **isi, "entity_id": order.get("entity_id") or "", "doc_type": "sales_order", "doc_id": order["id"],
        "doc_number": order.get("number", ""), "policy": p["policy"], "requires_approval": p["requires_approval"],
        "_new_items": [], "_order_discount_percent": r["diskon"],
    }, alasan["code"], alasan["label"], bool(alasan.get("affects_master")), actor, note, body.get("attachments"))
    amd.update(isi)
    await db[amd_svc.AMD_COLL].insert_one(dict(amd))
    amd_svc.pegang_penerapan(amd)
    if not p["requires_approval"]:
        return await amd_svc.jalankan(amd, actor, auto=True)
    await _mengalah(amd)
    from services import doc_refs_service as _refs
    await _refs.safe_link(("doc_amendment", amd["id"]), ("sales_order", order["id"]), "amends", note=alasan["label"])
    await _beri_tahu_penyetuju(amd, p["roles"])
    await _kabari_gudang(amd)
    return await amd_svc.get_amendment(amd["id"])


async def _hapus(amd_id: str) -> None:
    """Permintaan yang tidak jadi tercatat: tautannya disapu dulu, lalu dokumennya."""
    from services import doc_refs_service as _refs
    await _refs.safe_unlink_all("doc_amendment", amd_id)
    await db[amd_svc.AMD_COLL].delete_one({"id": amd_id})


async def _mengalah(amd: Dict[str, Any]) -> None:
    """Dua permintaan bernilai diajukan bersamaan: hanya yang paling awal bertahan."""
    awal = await _menunggu(amd["doc_id"])
    if awal and awal["id"] != amd["id"]:
        await _hapus(amd["id"])
        _tolak_bila_menunggu({"tunggu": awal})


# ── Bentuk lama ─────────────────────────────────────────────────────────────────────────────────────────────────────
def dari_bentuk_lama(changes: List[Dict[str, Any]], diskon: Optional[float] = None) -> Dict[str, Any]:
    """Perubahan berbentuk `{product_id, field, to}` (rute `/amendments`, usulan lama) → isian permintaan perubahan."""
    baris: Dict[str, Dict[str, Any]] = {}
    for c in changes:
        f = c.get("field")
        if f == "order_discount_percent":
            diskon = float(c.get("to") or 0)
        elif f in amd_svc.EDITABLE_FIELDS:
            pid = c.get("product_id") or ""
            baris.setdefault(pid, {"product_id": pid})[f] = float(c.get("to") or 0)
        else:
            raise amd_svc.AmendmentError(f"Isian '{f}' tidak bisa dikoreksi di sini. Yang bisa: jumlah, harga, dan diskon.")
    return {"lines": list(baris.values()), "order_discount_percent": diskon}


# ── Nilai ulang saat disetujui (dipanggil `amendment_service.decide`, kunci pesanan sudah dipegang) ─────────────────
def _harga_diskon_saja(amd: Dict[str, Any]) -> bool:
    return bool(amd.get("changes")) and all(c.get("field") in HARGA_DISKON for c in amd["changes"])


async def _sebab_tidak_bisa(amd: Dict[str, Any], order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Halangan yang membuat permintaan ini tidak bisa berlaku pada keadaan pesanan sekarang; None = masih bisa. Koreksi harga pesanan sample
    (cara lama) tetap boleh. PP-27 — yang dinilai isi permintaannya sendiri: barang LAIN yang diambil gudang tidak menutupnya."""
    harga_saja = _harga_diskon_saja(amd)
    h = await _halangan(order, harga_saja)
    if h:
        return None if harga_saja and (h["price_only"] or h["code"] == "sample") else h
    if harga_saja:
        return None
    siap = await ubah_sebagian.baca(order)
    minta = (amd.get("payload") or {}).get("permintaan")
    try:
        u = _urai(order, minta or dari_bentuk_lama(amd.get("changes") or []))
        if any(set(ln.get("roll_lepas") or []) & siap.tetap for ln in u["lines"]):
            raise tolak("Roll yang diminta dilepas sudah disiapkan gudang.", "sudah_disiapkan", 409, suggestions=SARAN)
        _by, qty_plan, _harga, _beda = mesin._plan_lines(order, u["lines"])
        kepala = {k: v for k, v in u["header"].items() if k in mesin.HEADER_LABEL and str(v).strip() != str(order.get(k) or "")}
        await _periksa_siap(order, siap, kepala, qty_plan, await faktor_pesanan(order.get("items") or []), [], False, True)
    except HTTPException as exc:
        d = exc.detail if isinstance(exc.detail, dict) else {"message": exc.detail}
        return {"code": d.get("code") or "tidak_berlaku", "message": d.get("message") or "", "suggestions": d.get("suggestions") or [], "price_only": False,
                "sementara": bool(d.get("sementara"))} \
            if exc.status_code == 409 else None   # isinya sudah lain: pemutusnya mendapat kalimatnya saat menyetujui
    except (mesin.OverrideError, amd_svc.AmendmentError):
        return None
    return None


async def nilai_ulang(amd: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Permintaan dinilai ulang pada keadaan pesanan SEKARANG → dokumennya (tersimpan bila berubah). Hasil akhirnya sama
    dengan bila koreksi itu baru diajukan sekarang:
      barang belum disiapkan      pesanan dihitung ulang, nota otomatis bila fakturnya sudah terbit (`terapkan`);
      barang sudah disiapkan      koreksi harga/diskon saja: dihitung ulang, atau nota bila pesanannya sudah terbit;
      tidak bisa dikoreksi lagi   permintaannya ditutup beserta sebabnya, 409."""
    order = await amd_svc._load_order(amd["doc_id"])
    from services import versi_warna
    if gugur := await versi_warna.penyatuan_gugur(amd, order):   # VP-3 — toko setuju lagi sebelum penyatuannya diputus
        await _tutup(amd, gugur, actor)
        raise tolak(f"Permintaan {amd['number']} ditutup. {gugur}", "versi_setuju_lagi", 409)
    sebab = await _sebab_tidak_bisa(amd, order)
    if sebab and sebab.get("sementara"):
        raise tolak(f"Permintaan {amd['number']} belum bisa disetujui. {sebab['message']}", sebab["code"], 409)
    if sebab:
        await _tutup(amd, sebab["message"], actor)
        raise tolak(f"Permintaan {amd['number']} ditutup karena tidak bisa berlaku lagi. {sebab['message']}",
                    sebab["code"], 409, suggestions=sebab["suggestions"])
    halangan = await _halangan(order, _harga_diskon_saja(amd))
    if not halangan and amd.get("jenis") == JENIS:
        return amd   # `terapkan` memeriksa dan menghitung semuanya dari pesanan sekarang
    try:
        if not halangan and not await _nota_lama(order["id"]):
            amd_svc._assert_isi_masih_sama(amd, order)
            isi = dari_bentuk_lama(amd["changes"])
            r = await _susun(order, isi, actor, {"terms": True, "loosen_term": True, "price": True})
            baru = {**_isi_dokumen(order, r), "policy_snapshot": r["putusan"]["policy"]}
        elif _harga_diskon_saja(amd):
            baru = await amd_svc.nilai_ulang_harga(amd, order)
        else:   # jumlah tidak pernah dikoreksi lewat nota: stoknya tidak ikut dipesan
            sebab = (f"Pesanan ini sudah punya nota koreksi {await _nota_lama(order['id'])}, jadi jumlahnya tidak bisa diubah "
                     "lagi. Buat pesanan baru untuk tambahannya, atau ajukan retur sesudah barangnya diterima.")
            await _tutup(amd, sebab, actor)
            raise tolak(f"Permintaan {amd['number']} ditutup. {sebab}", "nota_lama", 409)
    except mesin.OverrideError as exc:
        raise amd_svc.AmendmentError(str(exc)) from exc
    dulu = {k: amd.get(k) for k in ("jenis", "method", "before", "after", "approval_amount", "approval_permission")}
    beda = dulu["method"] != baru["method"] or any(
        abs(float((dulu[s] or {}).get("grand_total") or 0) - baru[s]["grand_total"]) >= EPS for s in ("before", "after"))
    if beda:
        baru["explain"] = [*baru["explain"], "Dinilai ulang saat disetujui: keadaan pesanan berubah sejak permintaan ini "
                                             f"diajukan. {baru['method_label']}."]
        baru["nilai_diajukan"] = amd.get("nilai_diajukan") or dulu
    await db[amd_svc.AMD_COLL].update_one({"id": amd["id"], "status": "pending_approval"},
                                          {"$set": {**baru, "updated_at": now_iso()}})
    return {**amd, **baru}


async def _tutup(amd: Dict[str, Any], sebab: str, actor: Optional[Dict[str, Any]] = None) -> None:
    """Tutup permintaan yang masih menunggu, beserta sebabnya; pengusul dikabari dan notifikasi penyetuju padam."""
    now = now_iso()
    res = await pintu_status.tulis("doc_amendments", {"id": amd["id"], "status": "pending_approval"}, {"$set": {
        "status": "rejected", "closed_by_system": True, "decided_by": "Sistem", "decided_by_id": "", "decided_at": now,
        "decision_note": f"Ditutup sendiri: {sebab}", "updated_at": now}}, aktor=actor)
    if not res.modified_count:
        return
    await amd_svc._close_approval_notice(amd["id"], "ditutup", actor or {"name": "Sistem"})
    if amd.get("proposed_by_id"):
        await _kirim(notif_type="order_change_rejected", title=f"Perubahan {amd.get('doc_number')} ditutup",
                     body=f"{amd['number']} tidak bisa berlaku lagi. {sebab}"[:400], severity="warning", recipient_role="",
                     recipient_user=amd["proposed_by_id"], link="orders", entity_id=amd.get("entity_id") or None, ref=amd["id"])


async def tutup_penyatuan(order: Dict[str, Any], actor: Dict[str, Any]) -> int:
    """VP-3 — toko setuju lagi campur versi: permintaan penyatuan yang masih menunggu ditutup, supaya tidak menghapus versi yang jadi dipakai."""
    from services import versi_warna
    n = 0
    async for amd in db[amd_svc.AMD_COLL].find({"doc_type": "sales_order", "doc_id": order["id"], "status": "pending_approval",
                                                "payload.permintaan.versi_cabut": {"$exists": True}}, {"_id": 0}):
        if gugur := await versi_warna.penyatuan_gugur(amd, order):
            await _tutup(amd, gugur, actor)
            n += 1
    return n


async def tutup_yang_mustahil(order_id: str) -> int:
    """Pesanan batal, ditutup sisanya, atau barangnya mulai disiapkan → permintaan yang tidak bisa berlaku lagi ditutup
    sendiri, tidak menggantung di daftar penyetuju. Koreksi harga saja tetap menunggu selama masih bisa. Tidak pernah
    menggagalkan pekerjaan yang memanggilnya."""
    n = 0
    try:
        tunggu = await db[amd_svc.AMD_COLL].find(
            {"doc_type": "sales_order", "doc_id": order_id, "status": "pending_approval"}, {"_id": 0}).to_list(50)
        if not tunggu:
            return 0
        order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
        for amd in tunggu if order else []:
            sebab = await _sebab_tidak_bisa(amd, order)
            if sebab and not sebab.get("sementara"):
                await _tutup(amd, sebab["message"])
                n += 1
    except Exception as exc:  # noqa: BLE001
        logger.warning("[G6-B] permintaan perubahan pesanan %s gagal diperiksa untuk ditutup: %s", order_id, exc)
    return n


# ── Selama menunggu: gudang (PP-27, PG-1253) ─────────────────────────────────────────────
LABEL_DITAHAN = "Ditahan: menunggu persetujuan perubahan"


async def _menahan(order_ids: Iterable[str]) -> Dict[str, List[Dict[str, Any]]]:
    """{pesanan: permintaan yang menahan pengambilan barangnya}. Satu kueri untuk seluruh daftar."""
    ids, out = [x for x in dict.fromkeys(order_ids) if x], {}
    async for a in db[amd_svc.AMD_COLL].find(
            {"doc_type": "sales_order", "doc_id": {"$in": ids}, "status": {"$in": ["pending_approval", "approved"]}, "tahan_ambil.0": {"$exists": True}},
            {"_id": 0, "id": 1, "number": 1, "doc_id": 1, "tahan_ambil": 1, "approvers": 1}) if ids else _kosong():
        out.setdefault(a["doc_id"], []).append(a)
    return out


async def _kosong():
    for _ in ():
        yield _


async def tugas_ditahan(tasks: List[Dict[str, Any]]) -> Dict[str, str]:
    """{id tugas: kalimatnya} untuk daftar gudang."""
    minta = await _menahan(t.get("order_id") for t in tasks if t.get("flow_type") == "outbound")
    out = {}
    for t in tasks:
        a = ubah_sebagian.tertahan(t, minta.get(t.get("order_id")) or [])
        if a:
            out[t["id"]] = _kalimat_ditahan(a)
    return out


def _atau(xs: List[str]) -> str:
    return xs[0] if len(xs) == 1 else f"{', '.join(xs[:-1])} atau {xs[-1]}" if xs else ""


def _kalimat_ditahan(amd: Dict[str, Any]) -> str:
    return (f"Toko minta barang ini diubah ({amd['number']}), dan permintaannya masih menunggu persetujuan {_atau(amd.get('approvers') or []) or 'Manajer'}. "
            "Jangan diambil dulu. Barang lain di pesanan ini boleh dilanjutkan.")


async def tolak_bila_ditahan(task: Dict[str, Any]) -> None:
    """Pintu tahan pindai dan maju tahap: barang yang diminta dikurangi tidak diambil dulu, jadi permintaannya tidak mati karena satu pindaian."""
    a = ubah_sebagian.tertahan(task, (await _menahan([task.get("order_id") or ""])).get(task.get("order_id")) or [])
    if a:
        raise tolak(_kalimat_ditahan(a), "menunggu_perubahan", 409, number=a["number"])


async def _kabari_gudang(amd: Dict[str, Any], sesudah: str = "") -> None:
    """Gudang tahu barang mana yang ditahan, dan kapan boleh lanjut. Hanya pesanan yang tugas ambilnya memang tertahan."""
    if not amd.get("tahan_ambil"):
        return
    tugas = [t async for t in db.wms_tasks.find({"order_id": amd["doc_id"], "flow_type": "outbound", "status": {"$ne": "cancelled"}}, {"_id": 0})]
    kena = list(dict.fromkeys(t.get("product_name") or "" for t in tugas if ubah_sebagian.tertahan(t, [amd])))
    if not kena:
        return
    await ubah_sebagian.kabari_gudang(
        [t for t in tugas if t.get("product_name") in kena], entity_id=amd.get("entity_id") or None, notif_type="ubah_pesanan_gudang",
        severity="info" if sesudah else "warning", ref=f"{amd['id']}:{sesudah or 'menunggu'}",
        title=f"{amd['doc_number']}: {'lanjutkan pengambilan' if sesudah else 'tahan dulu ' + ', '.join(kena[:3])}",
        body=f"{amd['number']} {sesudah}. {', '.join(kena[:3])} boleh diambil lagi." if sesudah else _kalimat_ditahan(amd))


async def tarik(amd_id: str, actor: Dict[str, Any], alasan: str = "") -> Dict[str, Any]:
    """PP-27 (PG-1259) — pengusul menarik permintaannya sendiri selama belum diputus."""
    amd = safe_doc(await db[amd_svc.AMD_COLL].find_one({"id": amd_id}, {"_id": 0}))
    if not amd:
        raise HTTPException(status_code=404, detail="Permintaan tidak ditemukan.")
    if str(amd.get("proposed_by_id") or "") != str(actor.get("id") or "-"):
        raise HTTPException(status_code=403, detail=f"{amd['number']} hanya bisa ditarik pengusulnya, {amd.get('proposed_by') or 'orang lain'}. "
                                                    "Bila tidak jadi, minta penyetujunya menolak.")
    async with kunci_pesanan(amd["doc_id"] if amd.get("doc_type") == "sales_order" else "", "menarik permintaan perubahan"):
        now = now_iso()
        res = await pintu_status.tulis("doc_amendments", {"id": amd_id, "status": "pending_approval"}, {"$set": {
            "status": "withdrawn", "decided_by": actor.get("name", ""), "decided_by_id": actor.get("id", ""), "decided_at": now,
            "decision_note": (alasan or "").strip()[:400], "updated_at": now}}, aktor=actor)
    if not res.modified_count:
        raise HTTPException(status_code=409, detail=f"{amd['number']} sudah diputus atau ditarik, jadi tidak bisa ditarik lagi. Muat ulang.")
    await amd_svc._close_approval_notice(amd_id, "ditarik", actor)
    await _kabari_gudang(amd, "ditarik pengusulnya")
    return await amd_svc.get_amendment(amd_id)


# ── Terapkan (dipanggil `amendment_service._apply`) ─────────────────────────────────────────────────────────────────
async def terapkan(amd: Dict[str, Any], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Terapkan permintaan ke pesanan → `result_refs`. Semua syarat diperiksa lagi terhadap pesanan TERKINI; nota terbit
    sesudah pesanan terkunci dan sebelum stok disentuh, dan dibatalkan bila perubahannya tidak jadi tersimpan. Faktur dibaca
    di dalam kunci bersama, dan penerbit faktur menunggu kunci yang sama, jadi keduanya tidak bisa saling melewatkan.

    Tahan mati (G7-T): batasnya satu tulisan pesanan (`applied_change_ids`). Mati sebelum itu → `urungkan`, lalu dinilai
    dan diterapkan lagi; sesudahnya → tinggal turunannya (`mesin.rampungkan`, `_rampungkan`)."""
    async with kunci_pesanan(amd["doc_id"], "ubah pesanan"):
        if await amd_svc.sudah_berlaku(amd):   # diteruskan sesudah terhenti
            await mesin.rampungkan(amd["doc_id"], amd[saga.LOCK]["langkah"], actor)
        else:
            await _ubah_pesanan(amd, actor)
        return await _rampungkan(amd, actor)


def ref_pesanan(amd: Dict[str, Any]) -> Dict[str, Any]:
    return {"rel": "applied_to", "doc_type": "sales_order", "doc_id": amd["doc_id"], "doc_number": amd.get("doc_number", ""),
            "note": "pesanan diperbarui"}


async def urungkan(amd: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Penerapan yang mati sebelum pesanannya tersimpan: notanya dibatalkan dan rollnya dikembalikan."""
    await _batalkan_nota(amd, actor)
    await mesin.urungkan(amd["doc_id"], amd["id"])


async def _batalkan_nota(amd: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import credit_note_service as cns
    nota = await amd_svc.nota_permintaan(amd["id"])
    if nota:
        await cns.void(nota["id"], "Perubahan pesanan tidak jadi tersimpan", actor)


def _keluar_jadwal(order: Dict[str, Any], rencana: Optional[Dict[str, Any]]) -> List[str]:
    """PP-27 — kiriman yang jadi kosong dan sudah dijadwalkan logistik: keluar dari perjalanannya sesudah perubahannya tersimpan."""
    from services import rencana_kirim as rk
    batal = set((rencana or {}).get("batal") or [])
    return [r["id"] for r in rk.hidup(order) if r.get("id") in batal and r.get("status") == rk.FINAL]


async def _ubah_pesanan(amd: Dict[str, Any], actor: Dict[str, Any]) -> None:
    order = await amd_svc._load_order(amd["doc_id"])
    asli = {k: v for k, v in copy.deepcopy(order).items() if k != saga.LOCK}
    minta = (amd.get("payload") or {}).get("permintaan") or {}
    halangan = await hambatan(order)
    if halangan:
        raise tolak(halangan["message"], halangan["code"], 409, suggestions=halangan["suggestions"])
    if _berubah_sejak_diajukan(amd, order):
        if not amd.get("requires_approval"):
            raise tolak(PESAN_BERUBAH, "pesanan_berubah", 409)
        raise tolak(f"Isi pesanan {order.get('number')} sudah berubah sejak permintaan ini diajukan. Tolak permintaan ini, "
                    "lalu ajukan lagi dari isi yang terbaru.", "pesanan_berubah", 409)
    try:
        r = await _rancang(order, {**minta, "lines": minta["lines"], "add_items": minta["add_items"]}, actor,
                           {"terms": True, "loosen_term": True, "price": True}, beku=minta["add_items"])
    except mesin.OverrideError as exc:
        raise amd_svc.AmendmentError(str(exc)) from exc
    if abs(r["after"]["grand_total"] - float(amd["after"]["grand_total"])) > 1:
        raise tolak("Hitungan nilai pesanan tidak sama lagi dengan yang diajukan. Tolak permintaan ini, lalu ajukan lagi.",
                    "nilai_berbeda", 409)
    await _periksa_nilai(r)
    r["uang"] = await _dampak_uang(r)   # uang & faktur SAAT INI, bukan saat diajukan
    kota = _pindah_kota(await _kota_lain(r, minta.get("other_city_rolls") or ""))
    await amd_svc.keadaan_awal(amd, order, kini={
        "payment_impact": r["uang"]["payment"], "invoice_impact": r["uang"]["invoice"], "method_label": _label_cara(r),
        **({"kiriman_batal": dilepas} if (dilepas := _keluar_jadwal(order, r["rencana"])) else {})})
    faktur = await _faktur(order["id"]) if r["bernilai"] and abs(r["delta"]) >= EPS else None

    async def _sesudah_klaim(terkunci: Dict[str, Any]) -> None:
        """Hitungan di atas hanya sah bila dokumen hasil klaim sama persis dengan yang dihitung; berbeda → 409, belum ada
        stok, nota, atau isi pesanan yang disentuh."""
        if {k: v for k, v in safe_doc(terkunci).items() if k != saga.LOCK} != asli:
            raise tolak(PESAN_BERUBAH, "pesanan_berubah", 409)
        if faktur:
            await _terbitkan_nota(amd, order, r, faktur, actor)

    async def _sebelum_simpan(diff: List[Dict[str, Any]], dampak: List[Dict[str, Any]]) -> None:
        ikutan = [c for c in diff if c["field"] in IKUTAN]
        if ikutan and saga.LOCK in amd:
            await saga.catat(amd_svc.AMD_COLL, amd, ikutan=ikutan, hasil_kota=[
                {k: v for k, v in d.items() if not isinstance(v, dict)} for d in dampak])

    async def _batalkan() -> None:
        await _batalkan_nota(amd, actor)

    body = {"header": minta.get("header") or {}, "lines": minta["lines"], "add_items": minta["add_items"],
            "note": amd.get("note") or amd["reason_label"]}
    try:
        await mesin.apply(order["id"], body, actor, can_loosen_term=True, permintaan={
            "amendment_id": amd["id"], "updated_at": order.get("updated_at"),
            "bila_berubah": {"code": "pesanan_berubah", "message": PESAN_BERUBAH},
            "kunci_nilai": r["bernilai"] or r["termin_berubah"],
            "order_discount_percent": minta.get("order_discount_percent"), "lepas_kota": kota.get("fulfillment_city", ""),
            "header_tambahan": kota, "rencana": r["rencana"], "nomor": amd["number"], "versi_setuju": r["versi_setuju"], "sesudah_klaim": _sesudah_klaim, "sebelum_simpan": _sebelum_simpan, "gagal": _batalkan,
            "riwayat": {"$set": {"last_amendment_id": amd["id"], "last_amendment_number": amd["number"]},
                        "$inc": {"amendment_count": 1}, "$addToSet": {"applied_change_ids": amd["id"]},
                        "$push": {"timeline": timeline_entry(
                            "amended", f"Permintaan perubahan {amd['number']} berlaku", actor.get("name", ""), _ringkas(amd)),
                                  **({"versi_approvals": {"$each": r["versi_setuju"]}} if r["versi_setuju"] else {})}}})
    except mesin.OverrideError as exc:
        raise amd_svc.AmendmentError(str(exc)) from exc


async def _rampungkan(amd: Dict[str, Any], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Sesudah pesanan tersimpan: isi dokumen permintaan, tautan, nota, dan kabar. Aman diulang."""
    from services import credit_note_service as cns
    from services import doc_refs_service as _refs
    langkah = (amd.get(saga.LOCK) or {}).get("langkah") or {}
    kini = dict(langkah.get("kini") or {})
    if langkah.get("ikutan"):
        kini["changes"] = [c for c in amd["changes"] if c.get("field") not in IKUTAN] + langkah["ikutan"]
        kini["city_result"] = langkah.get("hasil_kota") or []
    await db[amd_svc.AMD_COLL].update_one({"id": amd["id"]}, {"$set": {**kini, "updated_at": now_iso()}})
    amd = {**amd, **kini}
    order = await amd_svc._load_order(amd["doc_id"])
    refs = [ref_pesanan(amd)]
    await _refs.safe_link(("doc_amendment", amd["id"]), ("sales_order", order["id"]), "amends", note=amd["reason_label"])
    nota = await amd_svc.nota_permintaan(amd["id"]) if amd.get("changes_value") else None
    if nota:
        await cns.settle(nota["id"], actor)
        await _refs.safe_link(("credit_note", nota["id"]), ("sales_order", order["id"]), "corrects", note=amd["reason_label"])
        await _refs.safe_link(("credit_note", nota["id"]), ("doc_amendment", amd["id"]), "issued_by", note=amd["reason_label"])
        refs.append({"rel": "issued", "doc_type": nota["kind"], "doc_id": nota["id"], "doc_number": nota["number"],
                     "note": rupiah(nota["gross_amount"])})
    from services import ar_receipt_service as _ars   # P1-F — kelebihan uang mukanya menjadi titipan pelanggan (sekali per permintaan)
    dipindah = await _ars.kelebihan_harga_turun_ke_titipan(order["id"], actor, amd)
    await _beri_tahu_finance(amd, await amd_svc._load_order(amd["doc_id"]), dipindah)
    await _kabari_sales(amd, order, actor)
    if amd.get("kiriman_batal"):
        from services import perjalanan_service
        await perjalanan_service.rencana_berubah(order, amd["kiriman_batal"], actor)
    if amd.get("requires_approval"):
        await _kabari_gudang(amd, "disetujui")
    return refs


async def _terbitkan_nota(amd: Dict[str, Any], order: Dict[str, Any], r: Dict[str, Any], faktur: Dict[str, Any],
                          actor: Dict[str, Any]) -> Dict[str, Any]:
    """Nota debit/kredit selisih terhadap faktur yang sudah terbit (dokumen; nilainya sudah ada di pesanan)."""
    return await _nota_selisih(
        order, r["delta"], r["after"]["ppn_amount"] - r["before"]["ppn_amount"], amd["changes"], faktur, actor,
        {"amendment_id": amd["id"], "amendment_number": amd["number"], "reason_code": amd["reason_code"],
         "reason_label": amd["reason_label"], "note": amd.get("note", "")})


async def _nota_selisih(order: Dict[str, Any], delta: float, ppn_delta: float, changes: List[Dict[str, Any]],
                        faktur: Dict[str, Any], actor: Dict[str, Any], refs: Dict[str, Any], note_id: str = "") -> Dict[str, Any]:
    from services import credit_note_service as cns
    from services.book_date import periksa_periode_dokumen_409
    ada = await db.credit_notes.find_one({"id": note_id}, {"_id": 0}) if note_id else None
    if ada:   # diteruskan sesudah prosesnya mati: notanya sudah terbit
        return ada
    kind = "debit_note" if delta > 0 else "credit_note"
    await periksa_periode_dokumen_409(order.get("entity_id") or "", None,   # sebelum nomor diambil
                                      jenis="nota debit" if kind == "debit_note" else "nota kredit")
    ppn = round(abs(ppn_delta), 2)
    nomor = await next_doc_number("credit_notes", "number", "DN-" if kind == "debit_note" else "CN-",
                                  entity_id=order.get("entity_id") or None)
    return await cns.issue(
        kind=kind, source=SUMBER_NOTA, order=order, number=nomor, net=round(abs(delta) - ppn, 2), ppn=ppn, actor=actor,
        lines=[{k: c.get(k) for k in ("product_id", "product_name", "field", "label", "from", "to")} for c in changes],
        refs={**refs, "tax_invoice_id": faktur.get("id", ""), "tax_invoice_number": faktur.get("number", "")},
        extra={"direction": "increase" if delta > 0 else "decrease"}, note_id=note_id)


async def nota_barang_kurang(order: Dict[str, Any], harga: Dict[str, Any], task: Dict[str, Any], jumlah: float,
                             faktur: Dict[str, Any], actor: Dict[str, Any], catatan: str, note_id: str = "") -> Dict[str, Any]:
    """G6-B — jumlah pesanan berfaktur diturunkan putusan kendala ambil di gudang: nota selisih yang sama dengan koreksi pesanan.
    `order` = sebelum diturunkan, `harga` = hitungan sesudahnya. Kunci pesanan sudah dipegang."""
    from services import credit_note_service as cns
    from services import doc_refs_service as _refs
    from services import faktur_koreksi
    label = "Barang kurang saat diambil di gudang"
    nota = await _nota_selisih(
        order, float(harga["grand_total"]) - float(order.get("grand_total") or 0),
        float(harga["ppn_amount"]) - float(order.get("ppn_amount") or 0),
        [{"product_id": task.get("product_id"), "product_name": task.get("product_name"), "field": "quantity", "label": "Jumlah",
          "from": task.get("quantity"), "to": jumlah}],
        faktur, actor, {"reason_code": "", "reason_label": label, "note": catatan, "wms_task_id": task["id"]}, note_id)
    nota = await cns.settle(nota["id"], actor)
    await _refs.safe_link(("credit_note", nota["id"]), ("sales_order", order["id"]), "corrects", note=label)
    await faktur_koreksi.segarkan_aman(order["id"])   # nilainya ada di pesanan, notanya dokumen saja: tandanya disamakan di sini
    return nota


# ── Pemberitahuan ───────────────────────────────────────────────────────────────────────────────────────────────────
def _ringkas(amd: Dict[str, Any]) -> str:
    d = float((amd.get("impact") or {}).get("delta") or 0)
    n = len(amd.get("changes") or [])
    return f"{n} perubahan" + (f", nilai {'naik' if d > 0 else 'turun'} {rupiah(abs(d))}" if abs(d) >= EPS else ", nilai tetap")


async def _kirim(**kw: Any) -> None:
    try:
        from services import notification_service as ns
        await ns.create_notification(**kw)
    except Exception as exc:  # noqa: BLE001 — pemberitahuan tidak membatalkan perubahan
        logger.warning("[G6-B] pemberitahuan gagal dikirim: %s", exc)


async def _beri_tahu_penyetuju(amd: Dict[str, Any], roles: List[str]) -> None:
    for role in roles or [amd.get("required_role") or "manager"]:
        await _kirim(notif_type="amendment_approval", title=f"Perubahan {amd['doc_number']} menunggu persetujuan",
                     body=f"{amd['number']} dari {amd['proposed_by']}: {_ringkas(amd)}.", severity="warning",
                     recipient_role=role, entity_id=amd.get("entity_id") or None, link="amendments", ref=amd["id"],
                     action_type="amendment", action_id=amd["id"], action_role=role)


async def _beri_tahu_finance(amd, order, jadi_titipan: float = 0.0) -> None:
    """Uang yang lebih. Faktur terbit yang nilainya berubah dikabarkan `faktur_koreksi.segarkan`, satu pintu dengan koreksi harga.
    P1-F — yang sudah menjadi titipan pelanggan (`jadi_titipan`) dikabarkan pintu titipannya sendiri."""
    bayar = amd.get("payment_impact") or {}
    if float(bayar.get("overpaid_after") or 0) - jadi_titipan >= EPS:
        await _kirim(notif_type="order_change_finance", title=f"Nilai {order.get('number')} berubah",
                     body=f"Pembayaran {order.get('number')} sekarang lebih {rupiah(bayar['overpaid_after'] - jadi_titipan)}. Pakai "
                          "untuk tagihan lain lewat Kasus Keuangan, pilih Pindahkan alokasi ke pesanan yang benar.",
                     severity="warning", recipient_role="finance", entity_id=order.get("entity_id") or None, link="orders",
                     ref=amd["id"])


async def _kabari_sales(amd: Dict[str, Any], order: Dict[str, Any], actor: Dict[str, Any]) -> None:
    try:
        await mesin.notify_sales(order, actor, f"{order.get('number')} sudah diperbarui",
                                 f"{amd['number']}: {_ringkas(amd)}. {amd.get('note') or ''}".strip())
    except Exception as exc:  # noqa: BLE001
        logger.warning("[G6-B] kabar ke sales gagal: %s", exc)


async def kabari_ditolak(amd: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Pengusul tahu permintaannya ditolak beserta alasannya (yang disetujui dikabari `_kabari_sales`), dan gudang boleh lanjut."""
    await _kabari_gudang(amd, "ditolak")
    if amd.get("proposed_by_id") and amd["proposed_by_id"] != actor.get("id"):
        await _kirim(notif_type="order_change_rejected", title=f"Perubahan {amd.get('doc_number')} ditolak",
                     body=f"{amd['number']} ditolak {actor.get('name', '')}. {amd.get('decision_note') or ''}".strip()[:400],
                     severity="warning", recipient_role="", recipient_user=amd["proposed_by_id"], link="orders",
                     entity_id=amd.get("entity_id") or None, ref=amd["id"])
