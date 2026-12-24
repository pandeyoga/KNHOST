"""G1-E — SATU PINTU cakupan pemilik: siapa yang boleh membuka, mendaftar, dan mengubah dokumen ber-pemilik.

KENAPA BERKAS INI ADA
=====================
Keputusan pemilik E8.10: peran bercakupan "milik sendiri"/"tim" (bawaan Sales) hanya melihat toko dan pesanannya sendiri.
Aturan itu sudah berlaku di daftar & rincian pesanan, kartu pelanggan, dan retur, tetapi setiap pintu menulis pagarnya
sendiri-sendiri, jadi pintu yang lupa menulisnya terbuka. Sekarang field pemilik tiap koleksi ditulis SATU kali
(`entity_scope.OWNER_SCOPE`) dan dipakai lewat dua fungsi:

* `saring_daftar(koleksi, kueri, ctx, entity_id)` — daftar: PT (`resolve_list_scope`) + klausa pemilik (`$and`);
* `ambil_dokumen(request, koleksi, id, …)` — satu dokumen lewat id: ada, PT, pemilik.

Pintu yang memuat dokumennya sendiri memakai `pagari_dokumen(aktor, koleksi, dokumen)`; pintu yang hanya menerima id
pelanggan memakai `pagari_pelanggan`; daftar yang barisnya turunan pesanan memakai `saring_pesanan`.

Peran bercakupan "semua" (Admin, Manajer, Admin Sales, Finance, Gudang, …) tidak terkena sama sekali: fungsi di sini
langsung kembali tanpa kueri. Wewenang tidak pernah dibaca dari nama peran, hanya dari sifat `data_scope` (PR-T4).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException, Request

from db import db
from entity_scope import (
    EntityContext, OWNER_SCOPE, assert_active_entity_access, entity_ctx, pastikan_akses, resolve_list_scope,
)
from services import sales_ownership as so
from services.data_scope import hitung, in_clause, own_scoped, owner_ids

PESAN_DOKUMEN = ("Dokumen ini bukan milik Anda. Peran Anda hanya membuka dokumen toko dan pesanannya sendiri — minta "
                 "Admin Sales bila Anda perlu melihatnya.")
PESAN_PELANGGAN = "Customer ini bukan milik Anda"
PESAN_UANG_MUKA = ("Pengajuan dana ini milik orang lain. Peran Anda hanya membuka pengajuan yang Anda buat atau yang "
                   "uangnya Anda pegang.")
TIDAK_ADA = {"id": "__tanpa_pemilik__"}
_PROYEKSI_PESANAN = {"_id": 0, "id": 1, "number": 1, "created_by": 1, "sales_id": 1, "sales_team": 1, "customer_id": 1}


# ─── Membaca jejak pemilik di dokumen ────────────────────────────────────────────────────────────────────────────────
def _nilai(doc: Any, jalur: str) -> List[str]:
    """Semua nilai id di `jalur` bertitik (`allocations.order_id`), daftar maupun tunggal; kosong dibuang."""
    simpul: List[Any] = [doc]
    for bagian in jalur.split("."):
        lanjut: List[Any] = []
        for s in simpul:
            v = s.get(bagian) if isinstance(s, dict) else None
            lanjut.extend(v if isinstance(v, list) else [v])
        simpul = lanjut
    return [str(v) for v in simpul if v not in (None, "") and not isinstance(v, (dict, list))]


def rujukan_pesanan(koleksi: str, doc: Dict[str, Any]) -> List[str]:
    """Id pesanan yang dirujuk dokumen menurut registri."""
    aturan = OWNER_SCOPE.get(koleksi) or {}
    ids = [i for j in aturan.get("pesanan") or () for i in _nilai(doc, j)]
    if aturan.get("pesanan_bila"):
        jenis, nilai, fld = aturan["pesanan_bila"]
        if (doc or {}).get(jenis) == nilai:
            ids += _nilai(doc, fld)
    return list(dict.fromkeys(ids))


# ─── Satu dokumen ────────────────────────────────────────────────────────────────────────────────────────────────────
async def _pesanan_milik(aktor: Dict[str, Any], ids: Iterable[str]) -> bool:
    ids = [i for i in ids if i]
    if not ids:
        return False
    return any([so.owns(o, aktor) async for o in db.sales_orders.find({"id": {"$in": ids}}, _PROYEKSI_PESANAN)])


async def _toko_milik(aktor: Dict[str, Any], ids: Iterable[str], *, umum: bool) -> bool:
    """Salah satu toko `ids` dipegang pelaku / timnya. `umum` = pelanggan umum PT (dipakai semua sales) ikut dihitung."""
    ids = [i for i in ids if i]
    if not ids:
        return False
    return bool(await db.customers.find_one({"$and": [{"id": {"$in": ids}}, await _klausa_toko(aktor, umum=umum)]},
                                            {"_id": 0, "id": 1}))


async def _klausa_toko(aktor: Dict[str, Any], *, umum: bool) -> Dict[str, Any]:
    """Klausa toko milik pelaku. Sama dengan `customer_service.own_customer_clause`; pelanggan umum PT bisa dilepas
    (dokumen pelanggan umum yang merujuk pesanan mengikuti pemilik pesanannya, bukan "milik semua sales")."""
    v = in_clause(await owner_ids(aktor) or [TIDAK_ADA["id"]])
    ors: List[Dict[str, Any]] = [{"assigned_sales_id": v}, {"sales_team.sales_id": v}]
    if umum:
        ors.append({"shared_walk_in": True})
    return {"$or": ors}


async def pesanan_saya(aktor: Dict[str, Any]) -> List[str]:
    """Id pesanan milik pelaku ("Pesanan Saya"); sekali baca per blok `data_scope.sekali_hitung`."""
    return await hitung("pesanan", aktor, lambda: db.sales_orders.distinct("id", so.owner_clause(aktor)))


async def toko_saya(aktor: Dict[str, Any]) -> List[str]:
    """Id toko yang dipegang pelaku / timnya, TANPA pelanggan umum PT."""
    async def baca() -> List[str]:
        return await db.customers.distinct("id", await _klausa_toko(aktor, umum=False))
    return await hitung("toko", aktor, baca)


async def _toko_umum(aktor: Dict[str, Any]) -> List[str]:
    """Id pelanggan umum PT (dipakai semua sales) yang tidak dipegang pelaku."""
    milik_ = set(await toko_saya(aktor))
    umum = await hitung("toko_umum", aktor, lambda: db.customers.distinct("id", {"shared_walk_in": True}))
    return [i for i in umum if i not in milik_]


async def milik(aktor: Optional[Dict[str, Any]], koleksi: str, doc: Optional[Dict[str, Any]]) -> bool:
    """Dokumen `koleksi` ini boleh dilihat pelaku menurut cakupan pemiliknya? Koleksi tak terdaftar / peran bercakupan
    "semua" → selalu ya."""
    if not doc or koleksi not in OWNER_SCOPE or not own_scoped(aktor):
        return True
    aturan = OWNER_SCOPE[koleksi]
    khusus = _KHUSUS.get(aturan.get("aturan") or "")
    if khusus:
        return await khusus["milik"](aktor, doc)
    ids = set(await owner_ids(aktor) or [])
    if any(v in ids for f in aturan.get("pembuat") or () for v in _nilai(doc, f)):
        return True
    if aturan.get("pembuat_nama") and _nama_pembuat_lama(aturan["pembuat_nama"], doc, aktor):
        return True
    if (aktor or {}).get("name") and any(doc.get(f) == aktor["name"] for f in aturan.get("penerima_nama") or ()):
        return True
    pesanan = rujukan_pesanan(koleksi, doc)
    if await _pesanan_milik(aktor, pesanan):
        return True
    return await _toko_milik(aktor, [v for f in aturan.get("toko") or () for v in _nilai(doc, f)], umum=not pesanan)


def _nama_pembuat_lama(pasangan: Any, doc: Dict[str, Any], aktor: Dict[str, Any]) -> bool:
    nama, fld_id = pasangan
    return bool(doc.get(nama)) and not doc.get(fld_id) and doc.get(nama) == (aktor or {}).get("name")


async def pagari_dokumen(aktor: Optional[Dict[str, Any]], koleksi: str, doc: Optional[Dict[str, Any]],
                         *, ubah: bool = False) -> None:
    """403 bila dokumen bukan milik pelaku. `ubah=True` (tulis) atas pesanan memakai pagar ubah pesanan: penanggung
    jawab tagih boleh membuka, tetapi hanya pemilik yang mengubah."""
    if not doc or koleksi not in OWNER_SCOPE or not own_scoped(aktor):
        return
    if koleksi == "sales_orders":
        if ubah:
            so.assert_may_open(doc, aktor)
        else:
            await so.assert_may_open_tagih(doc, aktor)
        return
    if await milik(aktor, koleksi, doc):
        return
    if koleksi == "sales_returns":
        raise HTTPException(status_code=403, detail=f"Retur {doc.get('number') or ''} bukan atas pesanan Anda.")
    khusus = _KHUSUS.get(OWNER_SCOPE[koleksi].get("aturan") or "") or {}
    raise HTTPException(status_code=403, detail=khusus.get("pesan") or PESAN_DOKUMEN)


async def pagari(doc: Optional[Dict[str, Any]], koleksi: str, ctx: EntityContext, *, ubah: bool = False) -> None:
    """Dokumen yang sudah dimuat pintunya: PT penugasan (`assert_entity_access`, 404) lalu pemilik (403)."""
    await pastikan_akses(doc or {}, koleksi, ctx)   # G3-A — orang gudang: PT lain lewat barang di gudangnya
    await pagari_dokumen(ctx.user, koleksi, doc, ubah=ubah)


async def ambil_dokumen(request: Request, koleksi: str, doc_id: str, *, aktor: Optional[Dict[str, Any]] = None,
                        ubah: bool = False, pt_aktif: bool = False, tidak_ada: str = "Data tidak ditemukan",
                        proyeksi: Optional[Dict[str, int]] = None, kunci: str = "id") -> Dict[str, Any]:
    """SATU pengambil dokumen lewat id: ada (404) → PT penugasan / PT aktif (404) → pemilik (403). `aktor` kosong =
    pengguna permintaan. `proyeksi` wajib memuat field PT & field pemilik koleksinya (lewati bila ragu)."""
    doc = await db[koleksi].find_one({kunci: doc_id}, {"_id": 0, **(proyeksi or {})})
    if not doc:
        raise HTTPException(status_code=404, detail=tidak_ada)
    ctx = await entity_ctx(request)
    if pt_aktif and not ctx.lintas_pt_gudang:
        assert_active_entity_access(doc, koleksi, ctx)
    else:
        await pastikan_akses(doc, koleksi, ctx)
    await pagari_dokumen(aktor or ctx.user, koleksi, doc, ubah=ubah)
    return doc


#: Dokumen turunan pesanan yang tidak ber-pemilik sendiri di `OWNER_SCOPE`: di Jejak Dokumen & cetakan lama ia mengikuti
#: pemilik pesanannya (field id pesanan). Layar gudangnya sendiri tidak disaring lewat sini.
IKUT_PESANAN: Dict[str, str] = {"shipments": "order_id", "wms_tasks": "order_id"}
#: Sama, untuk dokumen turunan retur jual: (field jenis, nilai, field id retur). Dokumen berjenis lain tidak terkena.
IKUT_RETUR: Dict[str, tuple] = {"inspections": ("ref_doc_type", "sales_return", "ref_doc_id")}


async def _surat_jalan_tugas(aktor: Dict[str, Any], sj_id: Optional[str] = None) -> List[str]:
    """Id surat jalan di pengiriman yang ditugaskan ke pelaku (sopir): ia mengantar barangnya, jadi boleh membukanya
    walau pesanannya milik sales."""
    ids = in_clause(await owner_ids(aktor) or [TIDAK_ADA["id"]])
    q: Dict[str, Any] = {"driver_user_id": ids, **({"shipment_ids": sj_id} if sj_id else {})}
    return [str(i) for i in await db.logistics_deliveries.distinct("shipment_ids", q) if i]


async def milik_jejak(aktor: Optional[Dict[str, Any]], koleksi: str, doc: Optional[Dict[str, Any]]) -> bool:
    """`milik` + dokumen turunan pesanan & retur (`IKUT_PESANAN`, `IKUT_RETUR`) — untuk Jejak Dokumen, cari nomor, dan
    cetakan lama."""
    if not doc or not own_scoped(aktor):
        return True
    if koleksi in IKUT_RETUR:
        jenis, nilai, f = IKUT_RETUR[koleksi]
        if doc.get(jenis) != nilai or not doc.get(f):
            return True
        retur = await db.sales_returns.find_one({"id": doc[f]}, {"_id": 0, "id": 1, "order_id": 1, "created_by_id": 1})
        return not retur or await milik(aktor, "sales_returns", retur)
    if koleksi in IKUT_PESANAN:
        order_id = doc.get(IKUT_PESANAN[koleksi])
        if not order_id:
            return True
        o = await db.sales_orders.find_one({"id": order_id}, _PROYEKSI_PESANAN)
        if not o or await so.boleh_tagih(o, aktor):
            return True
        return koleksi == "shipments" and doc.get("id") in await _surat_jalan_tugas(aktor, doc.get("id") or "")
    return await milik(aktor, koleksi, doc)


async def pagari_jejak(aktor: Optional[Dict[str, Any]], koleksi: str, doc: Optional[Dict[str, Any]]) -> None:
    """403 bila dokumen jangkar jejak / sumber cetakan bukan milik pelaku."""
    if koleksi in IKUT_PESANAN or koleksi in IKUT_RETUR:
        if not await milik_jejak(aktor, koleksi, doc):
            raise HTTPException(status_code=403, detail=PESAN_DOKUMEN)
        return
    await pagari_dokumen(aktor, koleksi, doc)


# ─── Daftar ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def klausa_pemilik(aktor: Optional[Dict[str, Any]], koleksi: str) -> Optional[Dict[str, Any]]:
    """Klausa Mongo "dokumen `koleksi` milik pelaku"; `None` = tanpa saringan (cakupan "semua" / tak terdaftar)."""
    if koleksi not in OWNER_SCOPE or not own_scoped(aktor):
        return None
    aturan = OWNER_SCOPE[koleksi]
    khusus = _KHUSUS.get(aturan.get("aturan") or "")
    if khusus:
        return await khusus["klausa"](aktor)
    ids = await owner_ids(aktor) or [TIDAK_ADA["id"]]
    ors: List[Dict[str, Any]] = [{f: in_clause(ids)} for f in aturan.get("pembuat") or ()]
    if aturan.get("pembuat_nama") and (aktor or {}).get("name"):
        nama, fld_id = aturan["pembuat_nama"]
        ors.append({nama: aktor["name"], fld_id: {"$in": [None, ""]}})
    if (aktor or {}).get("name"):
        ors += [{f: aktor["name"]} for f in aturan.get("penerima_nama") or ()]
    bila = aturan.get("pesanan_bila")
    if aturan.get("pesanan") or bila:
        pesanan = await pesanan_saya(aktor)
        ors += [{f: {"$in": pesanan}} for f in aturan.get("pesanan") or ()]
        if bila:
            ors.append({bila[0]: bila[1], bila[2]: {"$in": pesanan}})
    if aturan.get("toko"):
        toko, umum = await toko_saya(aktor), await _toko_umum(aktor)
        ors += [{f: {"$in": toko}} for f in aturan["toko"]]
        if umum:   # pelanggan umum PT: hanya dokumen yang tidak merujuk pesanan (selain itu ikut pemilik pesanannya)
            # "Tidak ada satu pun id pesanan yang terisi". `$in: [null]` tidak dipakai: di MongoDB ia melewatkan
            # `allocations: []` (kwitansi yang belum dialokasikan) dan meloloskan larik yang sebagian saja kosong.
            merujuk = [{f: {"$gt": ""}} for f in aturan.get("pesanan") or ()] + ([{bila[0]: bila[1]}] if bila else [])
            ors += [{f: {"$in": umum}, **({"$nor": merujuk} if merujuk else {})} for f in aturan["toko"]]
    return {"$or": ors} if ors else dict(TIDAK_ADA)


async def saring(aktor: Optional[Dict[str, Any]], koleksi: str, kueri: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """`kueri` + klausa pemilik (digabung lewat `$and`, jadi `$or` pencarian yang sudah ada tidak tertimpa)."""
    klausa = await klausa_pemilik(aktor, koleksi)
    return so.merge(kueri or {}, klausa) if klausa else dict(kueri or {})


async def saring_jejak(aktor: Optional[Dict[str, Any]], koleksi: str, kueri: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """`saring` + dokumen turunan pesanan & retur — pasangan daftar dari `milik_jejak`."""
    if koleksi in IKUT_RETUR and own_scoped(aktor):
        jenis, nilai, f = IKUT_RETUR[koleksi]
        retur = await db.sales_returns.distinct("id", await klausa_pemilik(aktor, "sales_returns"))
        return so.merge(kueri or {}, {"$or": [{jenis: {"$ne": nilai}}, {f: {"$in": [*retur, None, ""]}}]})
    if koleksi in IKUT_PESANAN and own_scoped(aktor):
        f = IKUT_PESANAN[koleksi]
        ors: List[Dict[str, Any]] = [{f: {"$in": await pesanan_saya(aktor)}}, {f: {"$in": [None, ""]}}]
        tugas = await _surat_jalan_tugas(aktor) if koleksi == "shipments" else []
        if tugas:
            ors.append({"id": {"$in": tugas}})
        return so.merge(kueri or {}, {"$or": ors})
    return await saring(aktor, koleksi, kueri)


async def saring_daftar(koleksi: str, kueri: Optional[Dict[str, Any]], ctx: EntityContext,
                        entity_id: Optional[str] = None) -> Dict[str, Any]:
    """SATU penyaring daftar: PT & lokasi (`resolve_list_scope`) + pemilik (`OWNER_SCOPE`)."""
    return await saring(ctx.user, koleksi, resolve_list_scope(koleksi, kueri, ctx, entity_id))


def pagari_angka_pt(aktor: Optional[Dict[str, Any]], apa: str) -> None:
    """Bacaan yang isinya jumlah SATU PT utuh (tidak bisa disaring per pemilik): 403 untuk peran bercakupan terbatas."""
    if own_scoped(aktor):
        raise HTTPException(status_code=403, detail=(
            f"{apa} memuat angka semua toko di satu badan usaha. Peran Anda hanya melihat toko dan pesanannya sendiri."))


# ─── Pintu yang hanya menerima id pelanggan / turunan pesanan ────────────────────────────────────────────────────────
async def pagari_pelanggan(aktor: Optional[Dict[str, Any]], customer_id: Optional[str], *, ubah: bool = False,
                           pesan: str = PESAN_PELANGGAN) -> None:
    """403 bila pelaku bercakupan terbatas memakai id toko yang bukan urusannya. Baca: toko yang ia pegang, ia tagih, atau
    yang punya pesanannya — termasuk sebagai co-sales (`can_read_customer_orders`). `ubah=True` (mencatat atas nama toko): `can_access_customer`
    tujuan `UBAH`. Id kosong / toko tak ada = tanpa pagar (pemanggil yang menjawab 400/404)."""
    if not customer_id or not own_scoped(aktor):
        return
    from services.customer_service import UBAH, can_access_customer, can_read_customer_orders
    c = await db.customers.find_one({"id": customer_id}, {"_id": 0, "id": 1, "entity_id": 1, "assigned_sales_id": 1,
                                                          "sales_team": 1, "shared_walk_in": 1})
    if not c:
        return
    boleh = await can_access_customer(aktor, c, untuk=UBAH) if ubah else await can_read_customer_orders(aktor, c)
    if not boleh:
        raise HTTPException(status_code=403, detail=pesan)


async def saring_pesanan(aktor: Optional[Dict[str, Any]], customer_id: str,
                         kueri: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Kueri pesanan SATU toko + cakupan kartu pelanggan (`party_card_lists.lingkup_pesanan`: pesanan pelaku atau yang ia
    tagih). Cakupan "semua" → kueri apa adanya."""
    q = {"customer_id": customer_id, **(kueri or {})}
    if not own_scoped(aktor):
        return q
    from services.party_card_lists import lingkup_pesanan
    c = await db.customers.find_one({"id": customer_id}, {"_id": 0}) or {"id": customer_id}
    lingkup = await lingkup_pesanan(aktor, c)
    return so.merge(q, lingkup.clause) if lingkup is not None else q


async def saring_baris_pesanan(aktor: Optional[Dict[str, Any]], customer_id: str, baris: List[Dict[str, Any]],
                               kunci: str = "order_id") -> List[Dict[str, Any]]:
    """Baris per pesanan satu toko (`baris[kunci]` = id pesanan) yang pesanannya terlihat pelaku (`saring_pesanan`)."""
    if not baris or not own_scoped(aktor):
        return baris
    boleh = set(await db.sales_orders.distinct("id", await saring_pesanan(aktor, customer_id)))
    return [b for b in baris if b.get(kunci) in boleh]


async def tagihan_dipegang_lain(aktor: Optional[Dict[str, Any]], customer_id: str, semua: List[Dict[str, Any]],
                                terlihat: List[Dict[str, Any]]) -> int:
    """Berapa tagihan toko pelaku yang tidak tampil karena masih dipegang sales sebelumnya — jumlahnya saja, tanpa nomor
    dan nilai. 0 untuk cakupan "semua", toko yang bukan miliknya, dan pelanggan umum PT."""
    selisih = len(semua) - len(terlihat)
    if selisih <= 0 or not own_scoped(aktor) or not await _toko_milik(aktor, [customer_id], umum=False):
        return 0
    return selisih


async def pesanan_di_luar_cakupan(aktor: Optional[Dict[str, Any]], order_ids: Iterable[str]) -> Optional[Dict[str, Any]]:
    """Pesanan pertama dari `order_ids` yang bukan milik pelaku dan bukan yang ia tagih; `None` = semuanya boleh."""
    ids = [i for i in dict.fromkeys(order_ids or []) if i]
    if not ids or not own_scoped(aktor):
        return None
    async for o in db.sales_orders.find({"id": {"$in": ids}}, _PROYEKSI_PESANAN):
        if not await so.boleh_tagih(o, aktor):
            return o
    return None


async def pagari_uang_toko(aktor: Optional[Dict[str, Any]], customer_id: str, alokasi: Any = None) -> None:
    """Mencatat uang atas nama toko (kwitansi, titipan, pakai saldo kredit). Beralokasi → tiap pesanan tujuannya wajib
    pesanan pelaku atau yang ia tagih (pesanan lama tetap milik pembuatnya walau tokonya sudah pindah sales); tanpa
    alokasi bernilai (urut tertua / titipan) → tokonya wajib ia pegang. Hanya peran bercakupan terbatas."""
    if not own_scoped(aktor):
        return
    ids = [str(a.get("order_id") or "") for a in alokasi or []
           if isinstance(a, dict) and a.get("order_id") and round(float(a.get("amount") or 0), 2) > 0]
    if not ids:
        await pagari_pelanggan(aktor, customer_id, ubah=True)
        return
    asing = await pesanan_di_luar_cakupan(aktor, ids)
    if asing:
        so.assert_may_open(asing, aktor)


# ─── Aturan khusus ───────────────────────────────────────────────────────────────────────────────────────────────────
async def _milik_pesanan(aktor: Dict[str, Any], doc: Dict[str, Any]) -> bool:
    return await so.boleh_tagih(doc, aktor)


async def _klausa_pesanan(aktor: Dict[str, Any]) -> Dict[str, Any]:
    return so.owner_clause(aktor)


async def _milik_pelanggan(aktor: Dict[str, Any], doc: Dict[str, Any]) -> bool:
    from services.customer_service import can_read_customer_orders
    return await can_read_customer_orders(aktor, doc)


async def _klausa_pelanggan(aktor: Dict[str, Any]) -> Dict[str, Any]:
    from services.customer_service import own_customer_clause
    return own_customer_clause(aktor)


async def _karyawan(ids: List[str]) -> List[str]:
    """Id karyawan HR yang tertaut akun `ids` (pemegang uang muka boleh berupa karyawan)."""
    return [str(i) for i in await db.hr_employees.distinct("id", {"user_id": in_clause(ids)}) if i]


async def _klausa_uang_muka(aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pengajuan dana yang ia BUAT atau uangnya ia PEGANG (akun sendiri, atau karyawan yang tertaut akunnya)."""
    ids = await owner_ids(aktor) or [TIDAK_ADA["id"]]
    v = in_clause(ids)
    ors: List[Dict[str, Any]] = [{"created_by_id": v}, {"pemegang.jenis": "pengguna", "pemegang.id": v},
                                 {"pemegang.user_id": v}]
    karyawan = await _karyawan(ids)
    if karyawan:
        ors.append({"pemegang.jenis": "karyawan", "pemegang.id": {"$in": karyawan}})
    if (aktor or {}).get("name"):   # data lama tanpa id pembuat
        ors.append({"created_by_id": {"$in": [None, ""]}, "created_by": aktor["name"]})
    return {"$or": ors}


async def _milik_uang_muka(aktor: Dict[str, Any], doc: Dict[str, Any]) -> bool:
    ids = await owner_ids(aktor) or []
    p = doc.get("pemegang") or {}
    if (doc.get("created_by_id") or "") in ids or (p.get("user_id") or "") in ids:
        return True
    if p.get("jenis") == "pengguna" and (p.get("id") or "") in ids:
        return True
    if p.get("jenis") == "karyawan" and (p.get("id") or "") in await _karyawan(ids):
        return True
    return _nama_pembuat_lama(("created_by", "created_by_id"), doc, aktor)


async def _klausa_pertanggungjawaban(aktor: Dict[str, Any]) -> Dict[str, Any]:
    pd = await db.cash_advances.distinct("id", await _klausa_uang_muka(aktor))
    ors: List[Dict[str, Any]] = [{"created_by_id": in_clause(await owner_ids(aktor) or [TIDAK_ADA["id"]])},
                                 {"cash_advance_id": {"$in": pd}}]
    if (aktor or {}).get("name"):
        ors.append({"created_by_id": {"$in": [None, ""]}, "created_by": aktor["name"]})
    return {"$or": ors}


async def _milik_pertanggungjawaban(aktor: Dict[str, Any], doc: Dict[str, Any]) -> bool:
    if (doc.get("created_by_id") or "") in (await owner_ids(aktor) or []) or \
            _nama_pembuat_lama(("created_by", "created_by_id"), doc, aktor):
        return True
    pd = await db.cash_advances.find_one({"id": doc.get("cash_advance_id") or "__tidak_ada__"}, {"_id": 0})
    return bool(pd) and await _milik_uang_muka(aktor, pd)


_KHUSUS: Dict[str, Dict[str, Any]] = {
    "pesanan": {"milik": _milik_pesanan, "klausa": _klausa_pesanan},
    "pelanggan": {"milik": _milik_pelanggan, "klausa": _klausa_pelanggan, "pesan": PESAN_PELANGGAN},
    "uang_muka": {"milik": _milik_uang_muka, "klausa": _klausa_uang_muka, "pesan": PESAN_UANG_MUKA},
    "pertanggungjawaban": {"milik": _milik_pertanggungjawaban, "klausa": _klausa_pertanggungjawaban,
                           "pesan": PESAN_UANG_MUKA},
}
