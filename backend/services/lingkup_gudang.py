"""LINGKUP GUDANG — orang gudang bekerja per GUDANG, bukan per PT (keputusan pemilik, unit G3-A).

Kalimat pemilik: "tidak ada saringan atau pagar PT untuk orang gudang". Satu gudang dipakai beberapa PT; petugasnya
melihat dan mengerjakan SEMUA barang serta transaksi yang ada di gudangnya. Kepemilikan roll, harga modal, dan jurnal
tetap per PT di belakang layar: PT diambil dari dokumen atau rollnya, bukan dari pilihan PT di layar.

─── Siapa ──────────────────────────────────────────────────────────────────────────────────────────────────────────
Peran bersifat "Lingkup kerja = Per gudang, semua PT" (`role_registry.lingkup_kerja_of`, diatur di Peran & Hak Akses).
Bawaannya menyala untuk Gudang, Admin Gudang, QC, dan MD Quality. TIDAK ada pemeriksaan nama peran. Peran lain
(sales, keuangan, admin sales, manajer …) tetap mengikuti PT yang ditugaskan.

─── Di mana ────────────────────────────────────────────────────────────────────────────────────────────────────────
Hanya di PINTU GUDANG (`PINTU_GUDANG`, awalan jalur API pekerjaan gudang). Di luar daftar itu — kontrabon, tagihan,
kas, HR, daftar pesanan sales — akun gudang tetap dipagari PT penugasannya. Jalur baru yang lupa didaftarkan otomatis
memakai aturan lama (tertutup), bukan terbuka.

─── Pagarnya ───────────────────────────────────────────────────────────────────────────────────────────────────────
Gudang yang ditugaskan pada akun: `users.location_warehouse_ids`; kosong = semua gudang di `users.location_site_ids`
(`location_scope.warehouse_ids_for`, berlaku bila pengaturan "Petugas gudang hanya lihat lokasinya" menyala; pengawas
gudang melihat semua lokasi, DEC-09). Dokumen yang tidak mencatat gudangnya dinilai dari kaitan fisiknya (tugas, surat
jalan, roll) lewat `KLAUSA`; yang tidak berkaitan tetap dipagari PT penugasan.

─── Menu Gudang & Logistik untuk peran lain (T-41, 28 Des 2026) ─────────────────────────────────────────────────────
Kalimat pemilik: "gudang kan tidak per entitas". Di menu itu Admin, Manajer, Finance, Sales, dan peran lain juga bekerja menurut
gudang: layarnya mengirim kepala `X-Lingkup-Kerja: gudang`, dan di pintu gudang permintaannya diperlakukan sama dengan orang
gudang, dengan satu beda: PT-nya tetap hanya PT PENUGASAN akunnya (`EntityContext.menu_gudang`). Jadi tidak ada orang yang melihat
PT baru. Layar Keuangan, Pembelian, dan Penjualan tidak mengirim kepala itu, jadi alamat yang sama tetap menurut PT di sana.
* PT pemilik = saringan: `X-Lingkup-Kerja: gudang:<id PT>`. Hanya menyaring DAFTAR (GET), tidak pernah menjadi pagar.
* Gudang = pilihan di bilah atas (`location_scope.view_for`). Semua daftar menyaring ke sana (`entity_scope.saring_tampilan`), untuk
  orang gudang dan peran lain, supaya dua orang yang melihat gudang yang sama melihat isi yang sama.

─── Cara memakai (G3-B, G3-C, G4-A dan pintu gudang baru) ──────────────────────────────────────────────────────────
1. Daftarkan awalan jalurnya di `PINTU_GUDANG`.
2. Ambil `ctx = await entity_ctx(request)`; pakai pembantu yang sudah ada apa adanya — `resolve_work_scope`,
   `resolve_list_scope`, `guard_doc`, `assert_entity_access` — semuanya sudah mengenal lingkup gudang. JANGAN menulis
   `ctx.active_entity_id` ke dokumen: pakai PT dari dokumen/roll (`pt_tunggal`, `pisah_per_pt`).
3. Perlu daftar gudangnya:            `ids = await lingkup_gudang(ctx)`            (None = semua gudang)
   Perlu tahu boleh/tidak:            `if await boleh_di_gudang(ctx, gudang_id): …`
   Perlu menolak dengan pesan jelas:  `await wajib_di_gudang(ctx, gudang_id, "memuat barang di gudang ini")`
   Memilih gudang untuk aksi tulis:   `await whscope.assert_usable(gudang_id, ctx.pt_izin_gudang, action="…")`
   Menambah antrean gudang di meja:   `{**await saring_antrean(scope, "<koleksi>"), …}`, bukan `scope` langsung
"""
from __future__ import annotations

import re
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Set, Tuple

from fastapi import HTTPException

from db import db

GUDANG = "gudang"

#: Pintu gudang: (awalan jalur sebagai regex, keterangan). Menambah baris = memperluas yang dilihat orang gudang lintas PT;
#: isinya harus pekerjaan fisik gudang. Uang (harga jual, harga modal, nilai) disaring `services/nominal.py`.
PINTU_GUDANG: Tuple[Tuple[str, str], ...] = (
    (r"/api/inventory(/|$)", "stok, roll, mutasi, penempatan, barang masuk & keluar manual"),
    (r"/api/stock(/|$)", "stok per ember, tahanan stok, angka stok"),
    (r"/api/rolls(/|$)", "rincian roll"),
    (r"/api/lots(/|$)", "registri lot"),
    (r"/api/pegging/rolls", "roll yang ditandai untuk pesanan"),
    (r"/api/wms(/|$)", "tugas gudang dan daftar kerja gudang"),
    (r"/api/inbound(/|$)", "penerimaan barang"),
    (r"/api/goods-receipts(/|$)", "penerimaan barang per surat jalan pemasok"),
    (r"/api/receiving/uom-settings$", "cara menghitung saat penerimaan"),
    (r"/api/outbound(/|$)", "ambil, kemas, periksa muat, kirim"),
    (r"/api/shipments(/|$)", "surat jalan"),
    (r"/api/logistics(/|$)", "pengiriman dan armada"),
    (r"/api/transfers(/|$)", "pindah gudang"),
    (r"/api/picking-list(/|$)", "picking list per gudang"),   # ALUR-KIRIM
    (r"/api/bawaan(/|$)", "barang pesanan yang dibawa ke Transit"),
    (r"/api/putaway-orders(/|$)", "perintah penempatan"),
    (r"/api/cutting(/|$)", "potong"),
    (r"/api/cycle-count(/|$)", "opname"),
    (r"/api/registration(/|$)", "pendaftaran awal gudang"),
    (r"/api/warehouses(/|$)", "gudang dan raknya"),
    (r"/api/warehouse-sites(/|$)", "lokasi gudang"),
    (r"/api/warehouse-admin/desk$", "Meja Gudang"),
    (r"/api/home/warehouse$", "papan tunggu gudang"),
    (r"/api/dashboard$", "data awal aplikasi: gudang, stok, pesanan yang barangnya ada di gudang"),
    (r"/api/desks/me$", "Meja Saya petugas gudang"),
    (r"/api/kerja/(kotak$|obrolan/(?!kanal/)|pesan/|berkas/)", "Kotak Kerja dan obrolan tugas/dokumen (kanal tetap per PT)"),   # G8-B
    (r"/api/todo/tasks/", "satu tugas; PT lain hanya tugas tim gudangnya (`todo_service.saring_pt`)"),
    (r"/api/location-scope$", "bilah lokasi"),
    (r"/api/rfid(/|$)", "tag, printer, gerbang"),
    (r"/api/handheld(/|$)", "alat pindai gudang"),
    (r"/api/labels(/|$)", "label"),
    (r"/api/qc(/|$)", "pemeriksaan mutu"),
    (r"/api/inspections(/|$)", "surat perintah inspeksi"),
    (r"/api/bs(/|$)", "barang BS"),
    (r"/api/repair-orders(/|$)", "perbaikan dan celup ulang roll"),
    (r"/api/sales-returns-manifests(/|$)", "jemput retur"),
    (r"/api/sales-returns(/|$)", "terima, periksa, dan simpan barang retur"),
    (r"/api/sales-returns-claims(/|$)", "klaim barang retur ke pemasok"),
    (r"/api/returns/chain/", "jejak barang retur"),
    (r"/api/purchase-returns(/|$)", "kirim retur ke pemasok"),
    (r"/api/makloon-orders(/|$)", "kirim dan terima barang makloon"),
    (r"/api/makloon-wip(/|$)", "barang di mitra makloon"),
    (r"/api/material-reservations$", "bahan yang dicadangkan"),
    (r"/api/sales-orders/[^/]+/mark-delivered$", "barang sudah diterima pelanggan"),
    (r"/api/live(/|$)", "kabar perubahan layar"),
)
#: Pintu yang hanya terbuka untuk MEMBACA satu dokumen yang barangnya ada di gudang (dokumennya tetap diperiksa kaitan
#: gudangnya, nominalnya disamarkan). Mengubahnya tetap memakai aturan PT biasa.
PINTU_BACA: Tuple[Tuple[str, str], ...] = (
    (r"/api/todo/tasks$", "daftar tugas"),   # G8-B — membuat tugas tetap atas nama PT penugasannya
    # Hanya jenis cetak pekerjaan gudang; jenis lain (kontrabon, faktur, nota antar-PT, …) ikut aturan PT dokumennya.
    (r"/api/pdf/render/(transfer|cycle_count|picking_list|delivery_note|shipment|surat_jalan_siap|manual_issue|delivery_manifest|trip_recap|put_away|"
     r"po_receipt|goods_receipt|inspection_spk|makloon_sj|makloon_spk|purchase_return|sales_return)/", "cetak dokumen gudang"),
    (r"/api/documents/(relations|refs|trace)/", "riwayat dokumen gudang"),
    (r"/api/sales-orders/[^/]+$", "rincian pesanan yang barangnya ada di gudang"),
    (r"/api/purchase-orders/[^/]+$", "rincian pesanan pembelian yang barangnya datang ke gudang"),
)
#: T-41 — alamat bersama yang ikut lingkup gudang HANYA bila dipanggil dari menu Gudang & Logistik (kepala `X-Lingkup-Kerja`), supaya
#: unduhannya memuat baris yang sama dengan layarnya. Koleksi di luar pekerjaan gudang tetap PT penugasan (`pt_terjangkau`).
PINTU_DARI_MENU: Tuple[Tuple[str, str], ...] = (
    (r"/api/export-center/(quick|preview|jobs)$", "unduhan daftar gudang"),
)
#: Daftar unduhan yang isinya pekerjaan gudang, disebut satu per satu: hanya ini yang boleh memuat semua PT di gudangnya. Daftar lain
#: (pesanan, pembelian, uang, …) dan daftar baru yang belum didaftarkan di sini tetap menurut PT orangnya, walau kepalanya ada.
UNDUHAN_GUDANG = frozenset({
    "inventory_rolls", "inventory_balances", "inventory_lots", "inventory_movements", "goods_receipts", "wms_tasks", "warehouse_transfers",
    "putaway_orders", "cycle_count_sessions", "inspections", "repair_orders", "shipments", "logistics_deliveries", "warehouses", "warehouse_sites",
    "rfid_tags", "rfid_reads", "rfid_print_jobs", "rfid_incidents", "rfid_devices", "rfid_passages", "rfid_cycle_counts"})
KEPALA_LINGKUP = "X-Lingkup-Kerja"
_PINTU = [re.compile("^" + rx) for rx, _ in PINTU_GUDANG]
_MENU = [re.compile("^" + rx) for rx, _ in PINTU_DARI_MENU]
_BACA = [re.compile("^" + rx) for rx, _ in PINTU_BACA]
#: Jalur yang cocok pola "satu dokumen" di atas tetapi sebenarnya daftar/ringkasan milik bagian lain.
_BUKAN_PINTU = re.compile(r"^/api/(sales-orders/(stats|frequent-products|preview-)|"
                          r"purchase-orders/(payables|status-counts|board|blanket|summary))")


def bekerja_per_gudang(user: Any) -> bool:
    """Akun (dokumen `users`) atau peran (teks) ini bekerja per gudang untuk semua PT? Dari sifat peran, bukan namanya."""
    from role_registry import lingkup_kerja_of
    role = user if isinstance(user, str) else (user or {}).get("role")
    return lingkup_kerja_of(role) == GUDANG


def pintu_gudang(path: str, method: str = "GET") -> bool:
    """Jalur API ini pekerjaan gudang? (`PINTU_BACA` hanya untuk GET)"""
    p = path or ""
    if any(rx.search(p) for rx in _PINTU):
        return True
    return method.upper() in ("GET", "HEAD") and any(rx.search(p) for rx in _BACA) and not _BUKAN_PINTU.search(p)


def lingkup_diminta(request: Any) -> Tuple[bool, str]:
    """(dibuka dari menu Gudang & Logistik?, id PT penyaring atau "") dari kepala `X-Lingkup-Kerja`."""
    isi = str((getattr(request, "headers", None) or {}).get(KEPALA_LINGKUP) or "").strip()
    nama, _, pt = isi.partition(":")
    return nama.strip().lower() == GUDANG, ("" if pt.strip() == "all" else pt.strip()[:80])


async def _unduhan_gudang(request: Any) -> bool:
    """Permintaan unduhan ini untuk daftar gudang (`UNDUHAN_GUDANG`)? Isinya tak terbaca → tidak."""
    if not any(rx.search(request.url.path or "") for rx in _MENU):
        return False
    from services.badan_permintaan import baca_json
    try:
        isi = await baca_json(request)
    except Exception:  # noqa: BLE001 — bukan JSON: ditolak pembaca isian rutenya
        return False
    return isinstance(isi, dict) and isi.get("dataset") in UNDUHAN_GUDANG


async def pt_unduhan(user: Dict[str, Any], hasil: Dict[str, Any]) -> Tuple[List[str], Optional[List[str]]]:
    """(PT, gudang) yang boleh dibaca akun ini SEKARANG untuk berkas unduhan yang dulu diminta dari menu gudang; aturannya sama dengan
    saat memintanya, supaya berkas besar yang dibuat di latar bisa diambil. Gudang `None` = semua."""
    from entity_scope import penugasan_pt
    if not hasil.get("lingkup_gudang") or hasil.get("dataset") not in UNDUHAN_GUDANG or not bekerja_per_gudang(user):
        return list(await penugasan_pt(user)), None
    from services.entity_context_service import all_active_entity_ids
    return list(await all_active_entity_ids()), await lingkup_gudang(user)


async def siapkan(request: Any, user: Dict[str, Any]) -> None:
    """Dipanggil `dependencies.current_user` satu kali per permintaan: akun yang bekerja per gudang di pintu gudang boleh
    membaca dan menulis untuk semua PT aktif selama permintaan ini (dibaca `entity_scope.allowed_entities_for` dan
    penjaga PT lain lewat `request_context.pt_gudang`). T-41 — akun lain yang membukanya dari menu Gudang & Logistik: semua PT
    PENUGASANNYA. Selain itu catatannya dikosongkan.

    Obrolan dokumen (`dokumen_kerja.konteks_sesi`) menaruh alamat pintu DOKUMENNYA di `request.state.pintu_dokumen`: yang
    dinilai lalu pintu itu."""
    import request_context
    dokumen = getattr(getattr(request, "state", None), "pintu_dokumen", "")
    menu, _pt = lingkup_diminta(request)
    unduhan = menu and await _unduhan_gudang(request)
    pintu = pintu_gudang(dokumen) if dokumen else (pintu_gudang(request.url.path, request.method) or unduhan)
    if unduhan:   # dibaca seperti daftarnya, walau dikirim POST
        request.state.baca_daftar = True
    if pintu and bekerja_per_gudang(user):
        from services.entity_context_service import all_active_entity_ids
        request_context.set_pt_gudang(user.get("id") or "", await all_active_entity_ids())
    elif pintu and menu:
        from entity_scope import penugasan_pt
        request_context.set_pt_gudang(user.get("id") or "", await penugasan_pt(user))
    else:
        request_context.set_pt_gudang("", None)


# ─── Lingkup & izin gudang ──────────────────────────────────────────────────────────────────────────────────────────
async def lingkup_gudang(ctx: Any) -> Optional[List[str]]:
    """Gudang yang menjadi tempat kerja akun ini. `None` = semua gudang (pengawas gudang, akun tanpa pembatasan lokasi);
    `[]` = belum ditugaskan ke gudang mana pun; selain itu daftar id gudang.

    `ctx` = `EntityContext` (atau dokumen akun, untuk layanan yang tidak punya konteks permintaan)."""
    from services.location_scope import warehouse_ids_for
    if isinstance(ctx, dict):
        return await warehouse_ids_for(ctx)
    return getattr(ctx, "warehouse_ids", None)


async def boleh_di_gudang(ctx: Any, warehouse_id: Optional[str]) -> bool:
    """Akun ini boleh bekerja di gudang itu — tanpa melihat PT. Gudang kosong = tidak ada yang dipagari."""
    if not warehouse_id:
        return True
    ids = await lingkup_gudang(ctx)
    return ids is None or warehouse_id in ids


async def wajib_di_gudang(ctx: Any, warehouse_id: Optional[str], aksi: str = "mengerjakan ini") -> None:
    """403 dengan nama gudangnya bila `boleh_di_gudang` = tidak."""
    if not await boleh_di_gudang(ctx, warehouse_id):
        from services.location_scope import assert_warehouse
        await assert_warehouse(ctx if isinstance(ctx, dict) else ctx.user, warehouse_id or "", aksi)


async def wajib_barang_retur(ctx: Any, ret: Dict[str, Any], aksi: str, roll_id: str = "") -> None:
    """Retur pelanggan tidak menyimpan gudang: petugas berlokasi hanya mengerjakannya bila barang yang sudah kembali
    (`roll_id` = satu roll tertentu) ada di gudang tempat kerjanya. Barang belum kembali → aturan dokumennya saja."""
    ids = await lingkup_gudang(ctx)
    if ids is None:
        return
    q: Dict[str, Any] = {"id": roll_id} if roll_id else {"return_id": (ret or {}).get("id"), "origin_type": "return"}
    tempat = sorted(str(w) for w in await db.inventory_rolls.distinct("warehouse_id", q) if w)
    if tempat and not set(tempat) & set(ids):
        await wajib_di_gudang(ctx, tempat[0], aksi)


async def pt_gudang_disebut(ctx: Any, user: Dict[str, Any], filters: Any) -> Optional[List[str]]:
    """T-41 — Tanya KN: pertanyaan stok, pengiriman, atau kedatangan yang menyebut GUDANG dijawab menurut gudang itu, dengan PT yang sama
    seperti layar gudangnya: PT penugasan, atau semua PT bagi petugas di gudang tempat kerjanya. `None` = tidak menyebut gudang, atau
    gudangnya di luar tempat kerja petugas; jawabannya tetap menurut PT yang dibuka."""
    disebut = {str(v) for f in filters or [] if f.get("dimension") == "warehouse" and f.get("op") != "not_in" for v in f.get("values") or []}
    ids = getattr(ctx, "warehouse_ids", None)
    if not disebut or (ids is not None and not disebut <= set(ids)):
        return None
    if bekerja_per_gudang(user):
        from services.entity_context_service import all_active_entity_ids
        return await all_active_entity_ids()
    return list(ctx.allowed_entity_ids or [])


def gudang_dilihat(ctx: Any) -> Optional[List[str]]:
    """T-41 — gudang yang sedang DILIHAT, untuk daftar dan angka: pilihan di bilah atas, atau tempat kerja akunnya. `None` = semua
    gudang. Bukan pagar: tindakan atas satu dokumen tetap memakai `lingkup_gudang`/`wajib_di_gudang`."""
    lihat = getattr(ctx, "gudang_tampil", None)
    return list(lihat["ids"]) if lihat and lihat.get("ids") is not None else getattr(ctx, "warehouse_ids", None)


def gudang_petugas(ctx: Any) -> Optional[List[str]]:
    """Gudang pembatas untuk layanan yang menerima daftar PT dan daftar gudang terpisah: gudang tempat kerja akun yang
    bekerja per gudang; `None` = tanpa batas (termasuk peran per PT, yang pagarnya PT)."""
    return getattr(ctx, "warehouse_ids", None) if getattr(ctx, "lintas_pt_gudang", False) else None


async def pt_pembaca(ctx: Any, *dokumen: Tuple[str, Optional[Dict[str, Any]]]) -> List[str]:
    """PT yang isinya boleh dibaca akun ini pada tampilan yang merangkai beberapa dokumen, mis. rantai retur. `dokumen` =
    (koleksi, isi) akarnya: menyangkut gudang tempat kerja petugas → semua PT; selain itu → PT penugasannya."""
    ids = gudang_petugas(ctx)
    if ids is None:
        return list(ctx.allowed_entity_ids)
    from services.location_scope import WAREHOUSE_FIELDS
    for coll, doc in dokumen:
        if doc and ({doc.get(k) for k in WAREHOUSE_FIELDS.get(coll, ())} & set(ids) or await terkait_gudang(ctx, coll, doc)):
            return list(ctx.allowed_entity_ids)
    return list(ctx.pt_tugas)


# ─── Kabar (lonceng, dorongan HP, layar yang menyegarkan diri) ───────────────────────────────────────────────────────
#: Layar tujuan kabar yang isinya pekerjaan gudang: petugas gudang menerimanya untuk PT mana pun, sepanjang gudangnya.
LAYAR_KABAR = ("operations", "outbound", "inspections", "cs-rfid-gate", "logistics", "goods-receipts", "returns",
               "purchase-returns", "stock-opname", "transfers", "my-desk")


async def semua_pt(user: Optional[Dict[str, Any]]) -> List[str]:
    """PT yang kabar gudangnya perlu didengar akun ini: semua PT aktif bila bekerja per gudang, selain itu kosong."""
    if not user or not bekerja_per_gudang(user):
        return []
    from services.entity_context_service import all_active_entity_ids
    return list(await all_active_entity_ids())


async def klausa_kabar(user: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Saringan Mongo notifikasi PT lain untuk petugas gudang: layarnya layar gudang DAN gudangnya tempat kerjanya (atau
    ditujukan langsung ke orangnya). `None` = tidak ada tambahan."""
    pts = await semua_pt(user)
    if not pts:
        return None
    ids = await lingkup_gudang(user)
    q: Dict[str, Any] = {"entity_id": {"$in": pts}, "link": {"$in": list(LAYAR_KABAR)}}
    if ids is not None:
        q["$or"] = [{"warehouse_id": {"$in": ids}}, {"recipient_user": user.get("id")}]
    return q


async def kabar_gudang_lain(user: Dict[str, Any], query: Dict[str, Any]) -> List[str]:
    """Id notifikasi dalam `query` yang isinya pekerjaan gudang lain, untuk dikeluarkan dari lonceng, hitungan belum dibaca, dan
    dorongan HP. Saringannya sama dengan "Giliran saya" (`di_gudang_lain`): dinilai dari tempat barang dokumennya SEKARANG;
    dokumennya tidak dikaitkan dengan gudang → dari gudang yang tertulis di kabarnya. Kosong untuk akun yang tidak dibatasi
    lokasi dan untuk kabar yang gudangnya belum diketahui."""
    ids = await lingkup_gudang(user) if bekerja_per_gudang(user) else None
    if ids is None:
        return []
    from services.notification_doc_ref import dokumen_kabar
    calon = await db.notifications.find(
        {"$and": [query, {"link": {"$in": list(LAYAR_KABAR)}}, {"warehouse_id": {"$nin": ids}}]},
        {"_id": 0, "id": 1, "type": 1, "ref": 1, "action_id": 1, "doc_type": 1, "doc_id": 1, "warehouse_id": 1}).to_list(None)
    dok = {n["id"]: dokumen_kabar(n) for n in calon}
    per: Dict[str, Set[str]] = {}
    for koleksi, did in dok.values():
        per.setdefault(koleksi, set()).add(did)
    per.pop("", None)
    lain, sini = set(), set()
    for koleksi, dids in per.items():
        ini, luar = await _klausa_dua_sisi(koleksi, ids)
        if ini:
            sini |= {(koleksi, i) for i in await db[koleksi].distinct("id", {"$and": [{"id": {"$in": list(dids)}}, ini]})}
            lain |= {(koleksi, i) for i in await db[koleksi].distinct("id", {"$and": [{"id": {"$in": list(dids)}}, luar]})}
    return [n["id"] for n in calon if dok[n["id"]] not in sini and (dok[n["id"]] in lain or n.get("warehouse_id"))]


# ─── PT dari barangnya ──────────────────────────────────────────────────────────────────────────────────────────────
def pisah_per_pt(rows: Iterable[Dict[str, Any]], kolom: str = "owner_entity_id") -> Dict[str, List[Dict[str, Any]]]:
    """Kelompokkan roll/baris menurut PT pemiliknya (urutan kemunculan) — dokumen yang dicatat petugas satu kali dipecah
    per PT di belakang layar."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows or []:
        out.setdefault(str((r or {}).get(kolom) or ""), []).append(r)
    return out


def pt_tunggal(rows: Iterable[Dict[str, Any]], kolom: str = "owner_entity_id") -> str:
    """PT pemilik bila SEMUA baris milik satu PT; "" bila kosong atau campur (pemanggil memecah atau menolak)."""
    pts = [p for p in pisah_per_pt(rows, kolom)]
    return pts[0] if len(pts) == 1 else ""


def pt_isian(ctx: Any, pilihan: str = "", pesan: str = "Pilih dulu barang ini milik PT mana.") -> str:
    """PT untuk dokumen BARU yang belum punya barang/dokumen sumber (roll baru, tugas manual, kendaraan). Urutan: isian
    "Pemilik barang" → PT aktif (peran per PT) → satu-satunya PT penugasan akun gudang → PT yang tegas disebut
    permintaan. Tidak tertentu → 400, bukan diam-diam memakai PT rumah. Isian di luar jangkauan → 403."""
    p = (pilihan or "").strip()
    if p and p != "all":
        if p not in ctx.allowed_entity_ids:
            raise HTTPException(status_code=403, detail="Anda tidak ditugaskan di PT pemilik barang itu.")
        return p
    if not getattr(ctx, "lintas_pt_gudang", False):
        if ctx.view_all or not ctx.active_entity_id:
            raise HTTPException(status_code=400, detail=pesan)
        return ctx.active_entity_id
    tunggal = ctx.pt_tugas if len(ctx.pt_tugas) == 1 else ctx.allowed_entity_ids if len(ctx.allowed_entity_ids) == 1 else []
    if tunggal:
        return tunggal[0]
    if ctx.pt_diminta:
        return ctx.pt_diminta
    raise HTTPException(status_code=400, detail=pesan)


async def pt_dari_roll(ctx: Any, roll_ids: Iterable[str], *, aksi: str = "mengerjakan roll ini") -> Dict[str, List[str]]:
    """{PT pemilik: [id roll]} untuk roll yang dipilih petugas; tiap roll diperiksa PT & gudangnya. Roll yang tidak ada
    diabaikan (layanannya sendiri yang menolak dengan pesannya)."""
    ids = [str(r) for r in roll_ids or [] if r]
    rows = await db.inventory_rolls.find({"id": {"$in": ids}},
                                         {"_id": 0, "id": 1, "owner_entity_id": 1, "warehouse_id": 1}).to_list(None)
    for r in rows:
        if r.get("owner_entity_id") and r["owner_entity_id"] not in ctx.allowed_entity_ids:
            tolak("Roll ini milik badan usaha di luar akses Anda.")
        await wajib_di_gudang(ctx, r.get("warehouse_id"), aksi)
    urut = {rid: i for i, rid in enumerate(ids)}
    return {pt: sorted((r["id"] for r in rs), key=lambda x: urut[x]) for pt, rs in pisah_per_pt(rows).items() if pt}


# ─── Dokumen yang tidak mencatat gudangnya: kaitan fisik ────────────────────────────────────────────────────────────
async def _pesanan(ids: List[str]) -> Dict[str, Any]:
    w = {"warehouse_id": {"$in": ids}}
    so = set(await db.wms_tasks.distinct("order_id", {**w, "flow_type": "outbound"}))
    so |= set(await db.shipments.distinct("order_id", w))
    so |= set(await db.inventory_rolls.distinct("reserved_ref.id", {**w, "reserved_ref.id": {"$gt": ""}}))   # indeks parsial
    return {"id": {"$in": sorted(str(x) for x in so if x)}}


async def _pembelian(ids: List[str]) -> Dict[str, Any]:
    po = await db.wms_tasks.distinct("po_id", {"warehouse_id": {"$in": ids}, "flow_type": "inbound"})
    return {"$or": [{"warehouse_id": {"$in": ids}}, {"id": {"$in": [p for p in po if p]}}]}


async def _pengiriman(ids: List[str]) -> Dict[str, Any]:
    from services.location_scope import delivery_clause
    return await delivery_clause(ids) or {}


async def _inspeksi(ids: List[str]) -> Dict[str, Any]:
    tasks = await db.inspections.distinct("task_id")
    dalam = await db.wms_tasks.distinct("id", {"id": {"$in": [t for t in tasks if t]}, "warehouse_id": {"$in": ids}})
    rolls = await db.inventory_rolls.distinct("id", {"warehouse_id": {"$in": ids}, "status": {"$ne": "delivered"},
                                                     "id": {"$in": await db.inspections.distinct("lines.roll_id")}})
    return {"$or": [{"task_id": {"$in": dalam}}, {"lines.roll_id": {"$in": rolls}}]}


async def _lot(ids: List[str]) -> Dict[str, Any]:
    lots = await db.inventory_rolls.distinct("lot_id", {"warehouse_id": {"$in": ids}})
    return {"$or": [{"warehouse_id": {"$in": ids}}, {"id": {"$in": [x for x in lots if x]}}]}


async def _retur_jual(ids: List[str]) -> Dict[str, Any]:
    man = await db.return_manifests.distinct("rolls.return_id", {"destination_warehouse_id": {"$in": ids}})
    rolls = await db.inventory_rolls.distinct("return_id", {"warehouse_id": {"$in": ids}, "return_id": {"$gt": ""}})
    return {"id": {"$in": sorted({str(x) for x in [*man, *rolls] if x})}}


def _lewat_roll(*kolom: str) -> Callable[[List[str]], Awaitable[Dict[str, Any]]]:
    async def _bangun(ids: List[str]) -> Dict[str, Any]:
        coll, jalur = kolom[0], kolom[1:]
        ada: List[str] = []
        for j in jalur:
            ada += [x for x in await db[coll].distinct(j) if x]
        dalam = await db.inventory_rolls.distinct("id", {"id": {"$in": ada}, "warehouse_id": {"$in": ids}})
        return {"$or": [{j: {"$in": dalam}} for j in jalur]}
    return _bangun


async def _kiriman_retur(ids: List[str]) -> Dict[str, Any]:
    return {"$or": [{"destination_warehouse_id": {"$in": ids}}, {"origin.warehouse_id": {"$in": ids}}]}


def _kolom(*kolom: str) -> Callable[[List[str]], Awaitable[Dict[str, Any]]]:
    async def _bangun(ids: List[str]) -> Dict[str, Any]:
        return {"$or": [{k: {"$in": ids}} for k in kolom]}
    return _bangun


async def _armada(ids: List[str]) -> Dict[str, Any]:   # satu mobil mengangkut barang semua PT di gudangnya
    return {"id": {"$gt": ""}}


#: Koleksi tanpa kolom gudang (tidak ada di `location_scope.WAREHOUSE_FIELDS`) → pembangun klausa "ada kaitannya dengan
#: gudang-gudang ini". Koleksi di luar daftar ini: petugas berpagar lokasi hanya melihat PT penugasannya.
KLAUSA: Dict[str, Callable[[List[str]], Awaitable[Dict[str, Any]]]] = {
    "sales_orders": _pesanan, "purchase_orders": _pembelian, "logistics_deliveries": _pengiriman,
    "inspections": _inspeksi, "inventory_lots": _lot, "sales_returns": _retur_jual,
    "return_manifests": _kiriman_retur, "fleet_vehicles": _armada, "rfid_reads": _kolom("warehouse_id"),
    "roll_scans": _kolom("warehouse_id"), "material_reservations": _kolom("source_warehouse_id"),
    "bs_penghapusan": _lewat_roll("bs_penghapusan", "items.roll_id"),
    "repair_orders": _lewat_roll("repair_orders", "lines.roll_id"),
}


async def gudang_dokumen(collection: str, doc: Dict[str, Any]) -> List[str]:
    """Gudang tempat barang dokumen ini dikerjakan (kebalikan `KLAUSA`): kolom gudangnya sendiri, tugas gudangnya, atau
    rollnya. Kosong = belum diketahui."""
    did = str((doc or {}).get("id") or "")
    ada = {str((doc or {}).get("warehouse_id") or "")}
    if collection == "sales_orders":
        ada = set(await db.wms_tasks.distinct("warehouse_id", {"order_id": did, "flow_type": "outbound",
                                                               "status": {"$nin": ["dispatched", "done", "cancelled"]}}))
        ada = ada or set(await db.inventory_rolls.distinct("warehouse_id", {"reserved_ref.type": "sales_order",
                                                                            "reserved_ref.id": did}))
    elif collection == "purchase_orders" and not any(ada):
        ada = set(await db.wms_tasks.distinct("warehouse_id", {"po_id": did, "flow_type": "inbound"}))
    elif collection == "sales_returns":
        ada |= set(await db.return_manifests.distinct("destination_warehouse_id", {"rolls.return_id": did}))
        ada |= set(await db.inventory_rolls.distinct("warehouse_id", {"return_id": did}))
    return sorted(str(x) for x in ada if x)


#: Data induk yang dibaca petugas saat menerima/mengirim barang PT mana pun (nama mitra, cara baca surat jalannya).
MASTER_GUDANG = frozenset({"suppliers", "makloons", "supplier_dn_profiles"})


async def klausa_gudang(collection: str, ids: Optional[List[str]]) -> Optional[Dict[str, Any]]:
    """Klausa Mongo "dokumen ini berkaitan dengan gudang `ids`"; None bila tanpa batas gudang atau koleksinya tidak
    punya kaitan yang dikenal."""
    fn = KLAUSA.get(collection)
    if ids is None or fn is None:
        return None
    return await fn(list(ids))


async def terkait_gudang(ctx: Any, collection: str, doc: Dict[str, Any]) -> bool:
    """Dokumen (tanpa kolom gudang) milik PT mana pun ini menyangkut gudang tempat kerja akun?"""
    ids = await lingkup_gudang(ctx)
    if ids is None:
        return True
    klausa = await klausa_gudang(collection, ids)
    if not klausa or not (doc or {}).get("id"):
        return False
    return bool(await db[collection].find_one({"$and": [{"id": doc["id"]}, klausa]}, {"_id": 0, "id": 1}))


async def saring_pesanan(query: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
    """Pasangan daftar dari `pagari_baca_pesanan`: staf yang punya gudang tugas melihat pesanan yang barangnya di gudangnya, atau belum di mana pun."""
    return query if await lingkup_gudang(ctx) is None else await saring_kaitan("sales_orders", query, ctx, "entity_id")


async def _pesanan_di_gudang_lain(ctx: Any, order: Optional[Dict[str, Any]]) -> str:
    """Gudang tempat barang pesanan ini, bila seluruhnya di luar gudang tugas akunnya; "" = boleh dibaca. Barang yang sedang atau pernah dibawa ke
    gudangnya, dan returnya, terhitung miliknya. Yang belum ada di gudang mana pun mengikuti pagar PT."""
    ids, oid = await lingkup_gudang(ctx), (order or {}).get("id")
    if ids is None or not oid:
        return ""
    ada = set(await db.wms_tasks.distinct("warehouse_id", {"order_id": oid, "flow_type": "outbound"})) | set(await db.shipments.distinct("warehouse_id", {"order_id": oid}))
    ada |= set(await db.inventory_rolls.distinct("warehouse_id", {"reserved_ref.id": oid})) | set(await db.warehouse_transfers.distinct("dest_warehouse_id", {"sales_order_id": oid}))
    retur = await db.sales_returns.distinct("id", {"order_id": oid})
    if retur:
        ada |= set(await db.inventory_rolls.distinct("warehouse_id", {"return_id": {"$in": retur}}))
        ada |= set(await db.return_manifests.distinct("destination_warehouse_id", {"rolls.return_id": {"$in": retur}}))
    ada -= {None, ""}
    return "" if ada & set(ids) else next(iter(sorted(ada)), "")


async def boleh_baca_pesanan(ctx: Any, order: Optional[Dict[str, Any]]) -> bool:
    return not await _pesanan_di_gudang_lain(ctx, order)


async def pagari_baca_pesanan(ctx: Any, order: Optional[Dict[str, Any]]) -> None:
    """W5 (pemilik, 29 Des 2026: tugas gudang "dipisah, tidak menyatu") — staf yang punya gudang tugas tidak MEMBACA isi pesanan yang seluruh barangnya di
    gudang lain. Satu aturan untuk semua pintu baca satu pesanan: rincian, cetakan, jejak dan linimasa, obrolan beserta lampirannya, penerima tugas, dan
    pencarian nomor. Bukan di `pastikan_akses`: satu truk bisa memuat pesanan beberapa gudang, dan petugasnya tetap harus bisa mengerjakan bagiannya."""
    lain = await _pesanan_di_gudang_lain(ctx, order)
    if lain:
        await wajib_di_gudang(ctx, lain, "membuka pesanan yang barangnya di sana")


async def saring_kaitan(collection: str, query: Dict[str, Any], ctx: Any, kolom_pt: str) -> Dict[str, Any]:
    """Untuk daftar koleksi tanpa kolom gudang: yang menyangkut gudang yang dilihat, PT mana pun yang terjangkau, ditambah dokumen PT
    penugasan yang gudangnya belum diketahui. Gudang dipilih sendiri di bilah atas → hanya yang menyangkut gudang itu."""
    ids = gudang_dilihat(ctx)
    if ids is None or collection not in KLAUSA:
        return query
    lihat = getattr(ctx, "gudang_tampil", None) or {}
    ini, luar = await _klausa_dua_sisi(collection, ids)
    return _gabung(query, _menyangkut(ini, luar, lihat.get("mode") == "picked", {kolom_pt: {"$in": list(ctx.pt_tugas or [])}}))


def _gabung(query: Dict[str, Any], klausa: Dict[str, Any]) -> Dict[str, Any]:
    q = dict(query)
    q["$and"] = [*(q.get("$and") or []), klausa]
    return q


def _menyangkut(ini: Dict[str, Any], luar: Dict[str, Any], hanya: bool, sendiri: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """SATU aturan meja dan daftar: menyangkut gudang ini, atau (kecuali `hanya`) gudangnya belum diketahui. `sendiri` = syarat
    tambahan untuk yang belum diketahui (PT penugasan)."""
    if hanya:
        return ini
    belum: Dict[str, Any] = {"$nor": [luar]}
    return {"$or": [ini, {"$and": [sendiri, belum]} if sendiri else belum]}


# ─── Meja kerja (Meja Saya, Kotak Kerja, Meja Gudang) ───────────────────────────────────────────────────────────────
SEMUA_GUDANG = "semua"


class CakupanMeja(dict):
    """Cakupan meja kerja: pekerjaan gudang menurut gudang, pekerjaan lain menurut PT. Isinya sendiri = saringan PT untuk antrean yang
    bukan pekerjaan gudang (`dasar`; kosong = PT penugasannya); antrean gudang mengambil saringannya dari `saring_antrean`.

    `gudang` = gudang yang dilihat (kosong = tempat kerja akunnya; `SEMUA_GUDANG` = tanpa batas gudang). `hanya` = gudangnya dipilih
    sendiri di pemilih lokasi: dokumen yang gudangnya belum diketahui tidak ikut."""

    def __init__(self, ctx: Any, entity_id: Optional[str] = None, *, gudang: Any = None, hanya: bool = False,
                 dasar: Optional[Dict[str, Any]] = None):
        self.ctx, self.entity_id = ctx, entity_id if entity_id and entity_id != "all" else None
        self.gudang: Optional[List[str]] = (None if gudang == SEMUA_GUDANG else
                                            list(ctx.warehouse_ids or []) if gudang is None else list(gudang))
        self.hanya = hanya
        self.saringan: Dict[str, Dict[str, Any]] = {}   # per koleksi, sekali hitung untuk satu permintaan
        self.klausa: Dict[str, Tuple[Any, Any]] = {}
        super().__init__(dasar if dasar is not None else {"entity_id": {"$in": [e for e in ctx.pt_tugas if self.entity_id in (None, e)]}})

    def __repr__(self) -> str:   # kunci simpanan isi meja (`kotak_kerja_service`): gudang berganti = isi lain
        return f"CakupanMeja({dict(self)}, gudang={self.gudang if self.gudang is None else sorted(self.gudang)}, hanya={self.hanya}, pt={self.entity_id})"


async def cakupan_meja_gudang(ctx: Any, scope: Dict[str, Any], entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Cakupan Meja Gudang menurut pemilih lokasi di bilah atas (T-41: gudang adalah tempat, bukan milik satu PT). Satu lokasi atau
    gudang dipilih, atau lokasi kerja akunnya berlaku → pekerjaan di gudang itu untuk semua PT penugasannya, apa pun PT yang sedang dipilih.
    "Semua gudang" → `scope` apa adanya. Petugas berpagar lokasi hanya bisa mempersempit, dan saringan PT-nya tetap berlaku."""
    from services.location_scope import view_for
    view = await view_for(ctx)
    if view["ids"] is None or view["mode"] == "restricted":
        return scope
    return CakupanMeja(ctx, entity_id if view["restricted"] else None, gudang=view["ids"], hanya=view["mode"] == "picked")


async def cakupan_meja_campur(ctx: Any, scope: Dict[str, Any], entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Kotak Kerja dan Meja Saya memuat pekerjaan gudang dan pekerjaan PT sekaligus (T-41): antrean gudangnya menurut gudang di bilah
    atas untuk semua PT penugasannya, sama dengan Meja Gudang; antrean lain tetap `scope` (PT yang sedang dipilih)."""
    from services.location_scope import view_for
    view = await view_for(ctx)
    return CakupanMeja(ctx, entity_id, gudang=SEMUA_GUDANG if view["ids"] is None else view["ids"], hanya=view["mode"] == "picked",
                       dasar=scope)


async def _dua_klausa(scope: CakupanMeja, koleksi: str) -> Tuple[Any, Any]:
    """(menyangkut gudangnya, menyangkut gudang lain); (None, None) = koleksi yang tidak dikaitkan dengan gudang."""
    if koleksi not in scope.klausa:
        scope.klausa[koleksi] = await _klausa_dua_sisi(koleksi, scope.gudang)
    return scope.klausa[koleksi]


async def _klausa_dua_sisi(koleksi: str, ids: List[str]) -> Tuple[Any, Any]:
    """Isi `_dua_klausa` untuk gudang `ids`."""
    from services.location_scope import query_for
    if koleksi == "rfid_incidents":   # dokumennya milik bersama (tanpa pagar PT); di sini hanya dibaca gudangnya
        lain = await db.warehouses.distinct("id", {"id": {"$nin": ids}})
        return {"warehouse_id": {"$in": ids}}, {"warehouse_id": {"$in": lain}}
    lain = await db.warehouses.distinct("id", {"id": {"$nin": ids}})
    ini, luar = [await klausa_gudang(koleksi, w) or query_for(koleksi, w) for w in (ids, lain)]
    return ini, luar


async def di_gudang_lain(scope: Optional[Dict[str, Any]], koleksi: str, ids: Iterable[str]) -> Set[str]:
    """Dari `ids`: dokumen yang barangnya diketahui hanya ada di gudang lain. Kosong untuk akun yang tidak dibatasi lokasi."""
    if not isinstance(scope, CakupanMeja) or scope.gudang is None:
        return set()
    ini, luar = await _dua_klausa(scope, koleksi)
    if not ini:
        return set()
    return set(await db[koleksi].distinct("id", {"$and": [{"id": {"$in": list(ids)}}, luar, {"$nor": [ini]}]}))


async def saring_antrean(scope: Optional[Dict[str, Any]], koleksi: str) -> Dict[str, Any]:
    """Saringan satu antrean gudang di meja kerja. Yang dibatasi gudang (`CakupanMeja`): pekerjaan PT mana pun di
    gudangnya, tanpa pekerjaan gudang lain — sama dengan daftar kerjanya. Dokumen tanpa kolom gudang dinilai dari kaitan
    fisiknya; yang gudangnya belum diketahui tetap tampil untuk PT penugasannya, kecuali gudangnya dipilih sendiri
    (`hanya`). Selain itu: `scope` apa adanya."""
    if not isinstance(scope, CakupanMeja):
        return dict(scope or {})
    if koleksi in scope.saringan:
        return dict(scope.saringan[koleksi])
    from entity_scope import resolve_work_scope
    q = await resolve_work_scope(koleksi, {}, scope.ctx, scope.entity_id)
    if koleksi in KLAUSA and scope.gudang is not None:
        q = _gabung(q, _menyangkut(*await _dua_klausa(scope, koleksi), scope.hanya))
    scope.saringan[koleksi] = q
    return dict(q)


def tolak(pesan: str = "Data di luar lokasi tugas Anda") -> None:
    raise HTTPException(status_code=404, detail=pesan)


#: 403 saat akun tanpa lingkup gudang hendak memberikan sifat itu ke peran lain.
PESAN_BERI = ("Lingkup kerja “Per gudang, semua PT” hanya bisa diberikan oleh Admin, peran yang bekerja di semua PT, atau "
              "peran yang juga memilikinya.")


def assert_boleh_memberi(actor: Dict[str, Any], traits: Optional[Dict[str, Any]], *, base_role: str = "",
                         rid: Optional[str] = None) -> None:
    """Penjaga kenaikan hak: sifat lingkup kerja "gudang" membuka barang semua PT. Yang dinilai = sifat HASIL simpan, juga
    bila diwarisi dari peran dasar (`base_role`). `rid` = peran yang diubah (kosong = peran baru); peran yang memang sudah
    bekerja per gudang boleh diubah bagian lainnya."""
    import role_registry as reg
    t = traits or {}
    if t.get("lingkup_kerja") is not None:
        hasil = t["lingkup_kerja"]
    elif rid and reg.lingkup_kerja_of(rid) == GUDANG:
        return
    elif rid and not base_role and "lingkup_kerja" not in t:
        return
    else:
        hasil = reg.lingkup_kerja_of(base_role) if base_role else (reg.trait_defaults(rid)["lingkup_kerja"] if rid else "")
        if rid and base_role and "lingkup_kerja" not in t and "lingkup_kerja" in (reg.TRAIT_OVERRIDES.get(rid) or {}):
            return   # nilainya disimpan tersendiri: peran dasar baru tidak mengubahnya
    if hasil != GUDANG:
        return
    from services.access_guard import _is_admin
    if _is_admin(actor) or bekerja_per_gudang(actor) or (reg.ROLES.get(actor.get("role") or "") or {}).get("cross_entity"):
        return
    raise HTTPException(status_code=403, detail=PESAN_BERI)
