"""BSK-T6 (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.6, §8, §14; keputusan pemilik 2, 5,
6; keputusan perancang R7, R8, R9) — Pesanan BS.

Pesanan BS = pesanan penjualan biasa ber-`quality_class: "bs"` di pesanan dan di setiap baris (R7: seluruh barisnya BS).
Tanpa field = pesanan reguler (semua pesanan lama). Semua pemeriksaan dipanggil `routers/sales_orders.create_order`
SEBELUM nomor diambil dan sebelum reservasi, jadi penolakan tidak memakai nomor dan tidak meninggalkan tulisan:

  `periksa_pesanan`          pintu pemasangan: `quality_class` selain "" / "bs" → 400; lalu salah satu di bawah.
  `periksa_pesanan_bs`       pelanggan `accept_bs` (409 `PELANGGAN_BELUM_TERIMA_BS`); baris BS kiloan wajib karung
                             terpilih (400 `KARUNG_WAJIB_DIPILIH`) — karung PT ini, tersedia (409 `BARANG_BERUBAH`), dijual
                             utuh (422 `KARUNG_DIJUAL_UTUH`), jumlah baris = Σ berat karung (422 `JUMLAH_KARUNG_BEDA`);
                             roll pilihan lain wajib grade BS (409 `GRADE_DITOLAK`, teks
                             `sales_p04_service.grade_block_reason`) dan tersedia (409 `BARANG_BERUBAH`); tanpa sample.
  `periksa_ganti_roll`       Ganti Roll: karung utuh; baris kiloan hanya boleh berganti karung dengan Σ berat sama.
  `baris_bs`                 baris yang memegang roll BS: Pesanan BS, `quality_class`/`grade` BS, atau pengganti retur
                             ber-`required_grade "BS"` (dipakai `sales_p04_service` dan dua pemeriksa di bawah).
  `periksa_pesanan_reguler`  produk BS kiloan → 409 `BS_HANYA_PESANAN_BS`; roll BS pilihan checkout → 409
                             `GRADE_DITOLAK` "BS dijual lewat Pesanan BS" (R8, walau pelanggan `accept_bs`).
  `periksa_harga`            harga baris ≤ 0 pada Pesanan BS → 409 `HARGA_BS_KOSONG` (sesudah harga dihitung).
  `tolak_potong_karung`      karung tidak pernah dipotong (R9): pilihan dengan `take_qty` sebagian → 422.
  `saring_alokasi`           kolam alokasi otomatis (`roll_service`): roll grade BS hanya untuk Pesanan BS, Pesanan BS hanya
                             roll BS, karung tidak pernah otomatis. Roll yang sudah dipegang pesanan lama tidak disentuh
                             (aturan baru hanya pada alokasi baru).
  `periksa_roll_pilihan`     roll pilihan Admin Sales saat mengisi kekurangan (`backorder_service`): aturan Ganti Roll.
  `harga_bs`                 harga jual efektif per produk untuk layar Jual BS (`customer_price_service.resolve_many`).

BSK-T8 (spec §11; keputusan pemilik 2) — Pesanan BS tidak menambah komisi, omzet, dan uang masuk sales (pengaturan
`insentif.hitung_penjualan_bs`, bawaan mati, per PT pesanan). Fakta insentif TIDAK diubah (INV-KM-1 tetap cocok dengan
buku); pengecualian hanya di mesin komisi dan pengumpul Capaian:
  `hitung_penjualan_bs`   pengaturan satu PT.
  `saring_pesanan_bs`     id pesanan → yang Pesanan BS (satu kueri per 1.000 id).
  `buang_pesanan_bs`      daftar pesanan utuh → tanpa Pesanan BS PT yang pengaturannya mati (mesin komisi).
  `buang_baris_piutang`   baris piutang per pesanan (`order_id`, `entity_id`) → tanpa Pesanan BS PT yang pengaturannya mati.
  `buang_baris_bs`        baris fakta (`so_id`) satu PT → tanpa baris Pesanan BS bila pengaturan PT itu mati (Capaian).

BSK-T7 (spec §8, §10; keputusan pemilik 2; R10) — pendapatan Pesanan BS ke akun terpisah lewat pemetaan
`penjualan.pendapatan_bs` (bawaan 4-1100), tanpa kode akun tertanam:
  `baris_pendapatan`           baris kredit pendapatan `gl_service.post_shipment_revenue` / `post_sales_order`.
  `kode_pendapatan_pesanan`    akun pendapatan satu pesanan — dasar sisa surat jalan penutup
                               (`gl_service.order_revenue_recognized`).
  `kode_pendapatan_penjualan`  semua akun pendapatan penjualan barang satu PT (reguler ∪ BS) — pembaca F10: INV-KM-1
                               insentif, pencocokan profitabilitas, faktur pajak per surat jalan.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Set

from fastapi import HTTPException

from db import db

MUTU_BS = "bs"
GRADE_BS = "BS"
BENTUK_KARUNG = "karung"   # = `bs_karung.BENTUK_KARUNG`
#: Teks spec §14 (persis). `GRADE_DITOLAK` memakai teks `sales_p04_service.grade_block_reason` (keputusan pengendali).
PESAN = {
    "PELANGGAN_BELUM_TERIMA_BS": ("Pelanggan {nama} belum ditandai menerima BS. Tandai di aturan grade pelanggan "
                                  "(Admin Sales) dulu."),
    "BS_HANYA_PESANAN_BS": "{produk} adalah BS kiloan — jual lewat Pesanan BS.",
    "KARUNG_WAJIB_DIPILIH": "Pilih karungnya — BS kiloan dijual per karung.",
    "KARUNG_DIJUAL_UTUH": "Karung {nomor} dijual utuh ({berat} kg) — tidak bisa diambil sebagian.",
    "HARGA_BS_KOSONG": "Harga {produk} belum diisi di Daftar Harga {pt}.",
    "BARANG_BERUBAH": "{nomor} sudah berubah (dijual, dipindah, atau diproses) — muat ulang.",
    "MUTU_PESANAN_TIDAK_DIKENAL": "Jenis pesanan tidak dikenal — kosongkan untuk pesanan biasa atau isi \"bs\" untuk "
                                  "Pesanan BS.",
    "SAMPLE_PESANAN_BS": "Pesanan BS tidak bisa berisi sample — buat Pesanan Sample terpisah.",
    # Perbaikan review T6 (keputusan pengendali): satu kode `JUMLAH_KARUNG_BEDA`, dua teks (buat pesanan / Ganti Roll).
    "JUMLAH_KARUNG_BEDA": "Jumlah {produk} harus sama dengan total berat karung terpilih ({berat} kg).",
    "JUMLAH_KARUNG_BEDA_GANTI": ("Total berat karung pengganti ({baru} kg) harus sama dengan baris ({lama} kg) — buat "
                                 "Pesanan BS baru untuk karung lain."),
}
#: Toleransi jumlah baris kiloan vs Σ berat karung (kg).
TOLERANSI_KG = 0.005


def _galat(status: int, kode: str, teks: str = "", **isi: Any) -> HTTPException:
    """`teks` = kunci `PESAN` bila berbeda dari `kode` (satu kode, beberapa teks)."""
    return HTTPException(status_code=status, detail={"code": kode, "message": PESAN[teks or kode].format(**isi)})


def _grade_ditolak(nomor: str, alasan: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": "GRADE_DITOLAK", "message": f"Roll {nomor}: {alasan}."})


def _berat(nilai: Any) -> str:
    """Berat kg gaya Indonesia tanpa nol buntut: 25.5 → "25,5", 30.0 → "30"."""
    teks = f"{round(float(nilai or 0), 2):.2f}".rstrip("0").rstrip(".")
    return teks.replace(".", ",")


def pesanan_bs(order: Dict[str, Any]) -> bool:
    """Pesanan BS = `quality_class == "bs"` di dokumen pesanan; tanpa field = pesanan reguler."""
    return (order or {}).get("quality_class") == MUTU_BS


# ── BSK-T7 — pendapatan Pesanan BS (akun lewat pemetaan) ─────────────────────────────────────────────────────────────
KUNCI_PENDAPATAN = "penjualan.pendapatan"
KUNCI_PENDAPATAN_BS = "penjualan.pendapatan_bs"


async def baris_pendapatan(order: Dict[str, Any], amount: float, desc: str) -> Dict[str, Any]:
    """Baris kredit pendapatan jurnal penjualan. Pesanan BS → kebutuhan `penjualan.pendapatan_bs` (akun dari Pemetaan
    Akun PT saat jurnal dibuat, `gl_mapping_service.remap_lines`; jurnal membawa `mapping_key`). Pesanan lain → baris
    lama `ACC_PENDAPATAN` persis (dialihkan pemetaan `penjualan.pendapatan` seperti dulu)."""
    if pesanan_bs(order):
        return {"account_key": KUNCI_PENDAPATAN_BS, "account_code": "", "debit": 0.0, "credit": amount,
                "description": desc}
    from services.gl_service import ACC_PENDAPATAN
    return {"account_code": ACC_PENDAPATAN, "debit": 0.0, "credit": amount, "description": desc}


async def kode_pendapatan_pesanan(order: Optional[Dict[str, Any]], order_id: str = "") -> List[str]:
    """Akun pendapatan yang dikredit jurnal penjualan pesanan ini (dasar sisa surat jalan penutup). Pesanan BS → semua
    kode `penjualan.pendapatan_bs` PT pesanan (bawaan, pemetaan kini, riwayat pemetaan — pemetaan yang berubah di antara
    dua surat jalan tetap terbaca, `known_codes`); pesanan lain → `[ACC_PENDAPATAN]` (perilaku lama). `order` None →
    dibaca dari pesanan tersimpan `order_id`."""
    if order is None and order_id:
        order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "quality_class": 1, "entity_id": 1})
    if pesanan_bs(order or {}):
        from services.gl_mapping_service import known_codes
        return await known_codes(KUNCI_PENDAPATAN_BS, (order or {}).get("entity_id") or None)
    from services.gl_service import ACC_PENDAPATAN
    return [ACC_PENDAPATAN]


async def kode_pendapatan_penjualan(entity_id: Optional[str]) -> Set[str]:
    """Semua akun pendapatan penjualan barang PT `entity_id` = `known_codes(penjualan.pendapatan)` ∪
    `known_codes(penjualan.pendapatan_bs)` (bawaan + pemetaan + riwayat; tanpa PT = semua lapisan)."""
    from services.gl_mapping_service import known_codes
    return (set(await known_codes(KUNCI_PENDAPATAN, entity_id))
            | set(await known_codes(KUNCI_PENDAPATAN_BS, entity_id)))


def baris_bs(order: Dict[str, Any], item: Dict[str, Any]) -> bool:
    """Baris yang boleh (dan hanya boleh) memegang roll BS: Pesanan BS, baris ber-`quality_class "bs"`, baris lama
    ber-`grade "BS"`, atau baris pengganti retur ber-`required_grade "BS"` (penjualan BS lama yang diretur — alur yang
    sedang berjalan tidak boleh terkunci, spec §3)."""
    item = item or {}
    return (pesanan_bs(order) or item.get("quality_class") == MUTU_BS or item.get("grade") == GRADE_BS
            or (item.get("required_grade") or "").strip() == GRADE_BS)


async def _baris_tersimpan(order_id: str, product_id: str) -> bool:
    """`baris_bs` untuk baris `product_id` pesanan tersimpan `order_id` (False bila pesanan belum ada)."""
    o = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "quality_class": 1, "items": 1}) if order_id else None
    if not o:
        return False
    return baris_bs(o, next((i for i in o.get("items") or [] if i.get("product_id") == product_id), {}))


def _baris_roll(item: Any) -> List[Any]:
    """Pilihan roll baris yang benar-benar dipakai `create_order` (mode "Beli per Roll")."""
    if (getattr(item, "purchase_mode", "qty") or "qty") != "roll":
        return []
    return list(getattr(item, "roll_lines", None) or [])


async def peta_roll(roll_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    ids = list(dict.fromkeys(r for r in roll_ids if r))
    if not ids:
        return {}
    return {r["id"]: r for r in await db.inventory_rolls.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "owner_entity_id": 1, "status": 1,
                               "grade": 1, "bentuk": 1, "length_remaining": 1}).to_list(len(ids) + 1)}


async def nama_pt(entity_id: str) -> str:
    e = await db.business_entities.find_one({"id": entity_id}, {"_id": 0, "short_name": 1, "name": 1,
                                                                 "legal_name": 1}) or {}
    return e.get("short_name") or e.get("name") or e.get("legal_name") or entity_id


def _nama_produk(prod: Dict[str, Any], cadangan: str) -> str:
    return (prod or {}).get("name") or (prod or {}).get("sku") or cadangan


def tolak_potong_karung(lines: List[Dict[str, Any]], rolls: Dict[str, Dict[str, Any]]) -> None:
    """Karung dijual utuh (R9): `take_qty` 0 (= utuh) atau sama dengan sisa karung; selain itu 422
    `KARUNG_DIJUAL_UTUH`. Roll biasa tidak diperiksa di sini."""
    for ln in lines or []:
        r = rolls.get(ln.get("roll_id") or "") or {}
        if r.get("bentuk") != BENTUK_KARUNG:
            continue
        ambil = round(float(ln.get("take_qty") or 0), 2)
        sisa = round(float(r.get("length_remaining") or 0), 2)
        if ambil > 0 and abs(ambil - sisa) > 0.01:
            raise _galat(422, "KARUNG_DIJUAL_UTUH", nomor=r.get("roll_no") or r.get("id"), berat=_berat(sisa))


def _jumlah_sama_berat(item: Any, prod: Dict[str, Any], karung: List[Dict[str, Any]],
                       faktor: Dict[str, float]) -> None:
    """Baris BS kiloan: jumlah yang disimpan pesanan (`base_quantity` = `to_base(quantity, unit)`, sama dengan
    `create_order`) wajib = Σ berat karung terpilih (± `TOLERANSI_KG`) — karung dijual utuh, tanpa kekurangan
    (backorder) dan tanpa tagihan yang lebih kecil dari barang yang dipesan. Selain itu 422 `JUMLAH_KARUNG_BEDA`."""
    from services.uom_service import to_base
    berat = round(sum(float(r.get("length_remaining") or 0) for r in karung), 2)
    jumlah = to_base(prod, float(getattr(item, "quantity", 0) or 0), getattr(item, "unit", "") or "", faktor)
    if abs(float(jumlah) - berat) > TOLERANSI_KG:
        raise _galat(422, "JUMLAH_KARUNG_BEDA", produk=_nama_produk(prod, item.product_id), berat=_berat(berat))


async def periksa_ganti_roll(item: Dict[str, Any], new_lines: List[Dict[str, Any]],
                             kept_rolls: List[Dict[str, Any]]) -> None:
    """Ganti Roll (`reallocate_line_rolls`), sebelum reservasi: karung dijual utuh (422 `KARUNG_DIJUAL_UTUH`); baris BS
    kiloan — Σ berat karung sesudah ganti (yang dipertahankan + baru) wajib = jumlah baris (± `TOLERANSI_KG`), selain
    itu 422 `JUMLAH_KARUNG_BEDA` (karung lain = Pesanan BS baru; tanpa kekurangan yang tidak pernah terisi)."""
    rolls = await peta_roll(ln.get("roll_id") for ln in new_lines or [])
    tolak_potong_karung(new_lines, rolls)
    prod = await db.products.find_one({"id": (item or {}).get("product_id")}, {"_id": 0, "bs_kiloan": 1}) or {}
    if not prod.get("bs_kiloan"):
        return
    ids = dict.fromkeys(ln.get("roll_id") for ln in new_lines or [])
    baru = round(sum(float(r.get("length_remaining") or 0) for r in kept_rolls or [])
                 + sum(float((rolls.get(i) or {}).get("length_remaining") or 0) for i in ids), 2)
    lama = round(float(item.get("base_quantity") or item.get("quantity") or 0), 2)
    if abs(baru - lama) > TOLERANSI_KG:
        raise _galat(422, "JUMLAH_KARUNG_BEDA", "JUMLAH_KARUNG_BEDA_GANTI", baru=_berat(baru), lama=_berat(lama))


async def periksa_pesanan(payload: Any, customer: Dict[str, Any], entity_id: str,
                          products: Dict[str, Dict[str, Any]]) -> bool:
    """Pintu pemasangan `create_order` → apakah pesanan ini Pesanan BS (sesudah lolos pemeriksaannya)."""
    mutu = getattr(payload, "quality_class", "") or ""
    if mutu not in ("", MUTU_BS):
        raise _galat(400, "MUTU_PESANAN_TIDAK_DIKENAL")
    if mutu == MUTU_BS:
        await periksa_pesanan_bs(payload, customer, entity_id, products)
        return True
    await periksa_pesanan_reguler(payload, products)
    return False


async def periksa_pesanan_bs(payload: Any, customer: Dict[str, Any], entity_id: str,
                             products: Dict[str, Dict[str, Any]]) -> None:
    """PERIKSA Pesanan BS, urut: pelanggan terima BS → karung (wajib, PT ini, tersedia, utuh) → grade roll pilihan →
    roll pilihan tersedia → tanpa sample. Tidak menulis apa pun."""
    from services import sales_p04_service as p04
    rule = await p04.get_rule(customer.get("id") or "")
    if not (rule or {}).get("accept_bs"):
        raise _galat(409, "PELANGGAN_BELUM_TERIMA_BS", nama=customer.get("name") or customer.get("id") or "")
    items = list(getattr(payload, "items", None) or [])
    rolls = await peta_roll(ln.roll_id for it in items for ln in _baris_roll(it))
    kiloan = [it for it in items if (products.get(it.product_id) or {}).get("bs_kiloan")]
    lain = [it for it in items if not (products.get(it.product_id) or {}).get("bs_kiloan")]
    faktor = None
    for it in kiloan:   # 2 — karung terpilih, milik PT ini, tersedia, dijual utuh; jumlah baris = Σ berat karung
        lines = _baris_roll(it)
        if not lines:
            raise _galat(400, "KARUNG_WAJIB_DIPILIH")
        for ln in lines:
            r = rolls.get(ln.roll_id)
            if (not r or r.get("owner_entity_id") != entity_id or r.get("bentuk") != BENTUK_KARUNG
                    or r.get("status") != "available"):
                raise _galat(409, "BARANG_BERUBAH", nomor=(r or {}).get("roll_no") or ln.roll_id)
        tolak_potong_karung([ln.model_dump() for ln in lines], rolls)
        if faktor is None:
            from services.uom_service import load_fixed_factors
            faktor = await load_fixed_factors()
        _jumlah_sama_berat(it, products.get(it.product_id) or {}, [rolls[i] for i in dict.fromkeys(
            ln.roll_id for ln in lines)], faktor)
    for it in lain:     # 3 — roll pilihan non-karung wajib grade BS
        for ln in _baris_roll(it):
            r = rolls.get(ln.roll_id)
            alasan = p04.grade_block_reason(rule, (r or {}).get("grade") or "", line_is_bs=True) if r else ""
            if alasan:
                raise _grade_ditolak(r.get("roll_no") or r["id"], alasan)
    for it in lain:     # 4 — roll pilihan yang sudah tidak tersedia
        for ln in _baris_roll(it):
            r = rolls.get(ln.roll_id)
            if r and r.get("status") != "available":
                raise _galat(409, "BARANG_BERUBAH", nomor=r.get("roll_no") or r["id"])
    if any(getattr(it, "is_sample", False) for it in items):   # 5
        raise _galat(400, "SAMPLE_PESANAN_BS")


async def periksa_pesanan_reguler(payload: Any, products: Dict[str, Dict[str, Any]]) -> None:
    """PERIKSA pesanan reguler: BS kiloan hanya lewat Pesanan BS; roll BS tidak dipilih ke pesanan reguler (R8).
    Baris pengganti retur ber-`required_grade "BS"` (penjualan BS lama) tetap boleh memilih roll BS."""
    from services import sales_p04_service as p04
    items = list(getattr(payload, "items", None) or [])
    for it in items:
        prod = products.get(it.product_id) or {}
        if prod.get("bs_kiloan"):
            raise _galat(409, "BS_HANYA_PESANAN_BS", produk=_nama_produk(prod, it.product_id))
    pilih = [it for it in items if (getattr(it, "required_grade", "") or "").strip() != GRADE_BS]
    rolls = await peta_roll(ln.roll_id for it in pilih for ln in _baris_roll(it))
    for it in pilih:
        for ln in _baris_roll(it):
            r = rolls.get(ln.roll_id) or {}
            if (r.get("grade") or "") == GRADE_BS:
                raise _grade_ditolak(r.get("roll_no") or r["id"], p04.grade_block_reason(None, GRADE_BS))


def periksa_harga(raw_items: List[Dict[str, Any]], products: Dict[str, Dict[str, Any]], entity_name: str) -> None:
    """Pesanan BS: harga baris dari Daftar Harga PT wajib > 0 (409 `HARGA_BS_KOSONG`)."""
    for it in raw_items or []:
        if round(float(it.get("price") or 0), 2) <= 0:
            pid = it.get("product_id") or ""
            raise _galat(409, "HARGA_BS_KOSONG", pt=entity_name,
                         produk=_nama_produk(products.get(pid) or {}, it.get("product_name") or pid))


async def di_bawah_kode(rolls: List[Dict[str, Any]]) -> set:
    """PP-17 (PG-719) — id roll yang mutunya di bawah grade kode barangnya: kode grade itu belum ada, jadi rollnya masih di kode lama. Tidak dibagikan
    sendiri ke pesanan (tokonya memesan dan membayar mutu di kodenya); sales yang tahu mutunya tetap bisa memilih rollnya."""
    import domain_registry as dr
    produk = {p["id"]: p async for p in db.products.find({"id": {"$in": sorted({r["product_id"] for r in rolls if r.get("product_id")})}},
                                                         {"_id": 0, "id": 1, "grade": 1})} if rolls else {}
    out = set()
    for r in rolls:
        kode, mutu = dr.grade_rank((produk.get(r.get("product_id")) or {}).get("grade")), dr.grade_rank(r.get("grade"))
        if kode is not None and mutu is not None and mutu > kode:
            out.add(r["id"])
    return out


async def saring_alokasi(rolls: List[Dict[str, Any]], required_grade: str = "", order_id: str = "",
                         product_id: str = "", baris: Optional[bool] = None) -> List[Dict[str, Any]]:
    """Kolam alokasi otomatis (spec §8, F6): baris BS (`required_grade == "BS"` dari pemanggil, atau baris `product_id`
    pesanan tersimpan yang `baris_bs` — isi backorder, ubah qty Admin Sales, termasuk pengganti retur ber-grade BS) hanya
    roll grade BS; baris lain tanpa roll grade BS. Karung tidak pernah dialokasikan otomatis (wajib dipilih, dijual utuh —
    alokasi otomatis bisa memotong). `required_grade` lain (pengganti retur) tetap disaring pemanggil sesudah ini.
    `baris` = hasil `baris_bs` bila pesanannya sudah di tangan pemanggil."""
    bs = required_grade == GRADE_BS
    if not required_grade and order_id:
        bs = await _baris_tersimpan(order_id, product_id or next((r.get("product_id") for r in rolls), "")) if baris is None else baris
    rolls = [r for r in rolls if ((r.get("grade") or "") == GRADE_BS) == bs and r.get("bentuk") != BENTUK_KARUNG]
    if bs or required_grade:
        return rolls
    turun = await di_bawah_kode(rolls)
    return [r for r in rolls if r["id"] not in turun] if turun else rolls


async def periksa_roll_pilihan(order_id: str, product_id: str, lines: List[Dict[str, Any]],
                               rolls: Dict[str, Dict[str, Any]]) -> None:
    """Roll pilihan Admin Sales untuk mengisi kekurangan baris `product_id` (`backorder_service`): aturan yang sama dengan
    Ganti Roll — roll BS hanya ke baris BS (`baris_bs`: Pesanan BS, pengganti retur ber-grade BS), baris BS hanya roll BS
    (409 `GRADE_DITOLAK`), karung dijual utuh (422)."""
    from services import sales_p04_service as p04
    bs = await _baris_tersimpan(order_id, product_id)
    for ln in lines or []:
        r = rolls.get(ln.get("roll_id") or "") or {}
        grade = r.get("grade") or ""
        if r and (grade == GRADE_BS) != bs:
            raise _grade_ditolak(r.get("roll_no") or r["id"], p04.grade_block_reason(None, grade, line_is_bs=bs))
    tolak_potong_karung(lines, rolls)


async def harga_bs(entity_id: str, customer_id: str, product_ids: List[str], baris: Optional[List[Any]] = None) -> Dict[str, Any]:
    """Harga jual efektif (harga khusus → pelanggan → harga PT → harga umum) per produk, per satuan jualnya (kg untuk kiloan,
    yard/meter untuk roll BS). `baris` = [(barang, jumlah, satuan)] yang akan dipesan, dihitung sama dengan pesanannya; tanpa itu harga khusus
    yang punya jumlah minimum tidak dijanjikan. `kosong` = harga ≤ 0 (pesanan akan ditolak `HARGA_BS_KOSONG`)."""
    from services import customer_price_service, versi_warna
    ids = list(dict.fromkeys(p for p in (product_ids or []) if p))
    prods = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": ids}}, {**versi_warna.KOLOM_KUNCI, "name": 1, "base_unit": 1, "price": 1, "bs_kiloan": 1, "uom_conversions": 1, "gramasi": 1,
                               "lebar": 1, "color": 1}).to_list(len(ids) + 1)} if ids else {}
    punya = {p: (p, q, u) for p, q, u in baris or [] if p in prods}
    efektif = await customer_price_service.harga_baris(entity_id, customer_id, [punya.get(p) or (p, 0.0, "") for p in prods], prods) if prods else {}
    harga: Dict[str, Dict[str, Any]] = {}
    for pid, p in prods.items():
        h = efektif.get(pid) or {}
        nilai = round(float(h.get("harga_satuan") or 0), 2)
        harga[pid] = {"product_id": pid, "nama": p.get("name", ""), "sku": p.get("sku", ""),
                      "satuan": (punya.get(pid) or ("", 0, ""))[2] or p.get("base_unit") or "", "bs_kiloan": bool(p.get("bs_kiloan")), "harga": nilai,
                      "sumber": h.get("source") or "global", "kosong": nilai <= 0}
    return {"entity_id": entity_id, "customer_id": customer_id, "harga": harga}


# ── BSK-T8 — insentif ────────────────────────────────────────────────────────────────────────────────────────────────
KUNCI_INSENTIF_BS = "insentif.hitung_penjualan_bs"
_KELOMPOK_ID = 1000


async def hitung_penjualan_bs(entity_id: str) -> bool:
    """`insentif.hitung_penjualan_bs` PT `entity_id` (global → PT): Pesanan BS ikut komisi, omzet, dan uang masuk sales."""
    from services.config_resolver import value_of
    return bool(await value_of(KUNCI_INSENTIF_BS, {"entity_id": entity_id or ""}))


async def saring_pesanan_bs(so_ids: Iterable[str]) -> Set[str]:
    """Himpunan id pesanan yang Pesanan BS (`quality_class: "bs"`) di antara `so_ids`; satu kueri per 1.000 id."""
    ids = sorted({i for i in so_ids if i})
    out: Set[str] = set()
    for a in range(0, len(ids), _KELOMPOK_ID):
        out |= {d["id"] async for d in db.sales_orders.find(
            {"id": {"$in": ids[a:a + _KELOMPOK_ID]}, "quality_class": MUTU_BS}, {"_id": 0, "id": 1})}
    return out


async def buang_pesanan_bs(orders: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Pesanan tanpa Pesanan BS dari PT yang pengaturannya mati (dibaca per PT pesanan, tidak bocor antar PT)."""
    ada = {o.get("entity_id") or "" for o in orders if pesanan_bs(o)}
    if not ada:
        return orders
    ikut = {ent: await hitung_penjualan_bs(ent) for ent in ada}
    return [o for o in orders if not pesanan_bs(o) or ikut[o.get("entity_id") or ""]]


async def buang_baris_bs(entity_id: str, *kumpulan: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Baris fakta (berkunci `so_id`) satu PT tanpa baris Pesanan BS, kecuali pengaturan PT itu hidup."""
    if await hitung_penjualan_bs(entity_id):
        return list(kumpulan)
    bs = await saring_pesanan_bs(r.get("so_id") for rows in kumpulan for r in rows)
    if not bs:
        return list(kumpulan)
    return [[r for r in rows if r.get("so_id") not in bs] for rows in kumpulan]


async def buang_baris_piutang(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris `piutang_per_pesanan` (berkunci `order_id`, `entity_id`) tanpa Pesanan BS dari PT yang pengaturannya mati."""
    bs = await saring_pesanan_bs(r.get("order_id") for r in rows)
    if not bs:
        return rows
    ikut: Dict[str, bool] = {}
    keluar = []
    for r in rows:
        if r.get("order_id") in bs:
            ent = r.get("entity_id") or ""
            if ent not in ikut:
                ikut[ent] = await hitung_penjualan_bs(ent)
            if not ikut[ent]:
                continue
        keluar.append(r)
    return keluar
