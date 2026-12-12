"""PLG-T12 — PETA RUJUKAN PELANGGAN untuk gabung (`customer_merge_service`) + alias id pelanggan yang sudah digabung.

Dasar: audit `docs/audit/skema-pelanggan-2026-12-11/B_rujukan_pelanggan_sales.md` §1.1–1.2 (54 koleksi berujukan
pelanggan; dulu gabung hanya memindah `customer_id` tingkat atas). Rujukan sumber → target dipindah dalam tiga lapis:

1. SAPUAN `customer_id` tingkat atas di semua koleksi (dinamis, `list_collection_names`) kecuali `SKIP_SAPUAN`. Dokumen
   yang dipindah diberi `merged_from_customer_id` = pelanggan ASAL dokumen; pada gabung berantai A→B→C nilai A tidak
   ditimpa (audit B §1.2).
2. `CUSTOMER_REFS` — rujukan bernama lain atau bersarang `(koleksi, jalur, jenis)`:
   * `scalar`       — `jalur` = id (boleh bertitik, mis. `purpose.customer_id`) → `$set`;
   * `array_scalar` — `jalur` = larik id → `$addToSet` target lalu `$pull` sumber (target tidak ganda);
   * `array_field`  — `jalur` = `<larik>.<field>` (objek di dalam larik) → `$set <larik>.$.<field>` diulang sampai tidak
     ada elemen sumber (operator posisi per elemen; `arrayFilters` tidak dipakai supaya jalan juga di database tiruan).
3. `KUNCI_DOBEL` — rujukan yang tidak boleh dobel untuk target (satu per pelanggan × kunci): dokumen sumber dipindah
   hanya bila target BELUM punya dokumen berkunci sama; bila sudah, milik TARGET yang dipakai dan milik sumber tetap di
   sumber (pratinjau menyebutnya di `bentrok`). Profil kredit (unik per pelanggan × PT), aturan rank pelanggan (satu per
   pelanggan, tanpa indeks unik — `get_rule` = `find_one`), aturan khusus pelanggan di `config_values` (per kunci).

Sengaja TIDAK ditulis ulang: `TIDAK_DITULIS_ULANG` (dengan alasannya). Baris jurnal `lines[].party_id` dibaca lewat
`alias_pelanggan` (rekening koran `party_resolver.sumber_pelanggan`, cek harian `subledger_check_service._proses`, posisi
bersih `party_statement_service.posisi_pelanggan`).

`hitung(src, tgt)` dan `pindahkan(src, tgt)` memakai saringan yang sama, jadi angka pratinjau = angka yang dipindah. Tiap
langkah idempoten: gabung yang gagal di tengah lalu diulang meneruskan sisanya.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db

SCALAR, ARRAY_SCALAR, ARRAY_FIELD = "scalar", "array_scalar", "array_field"

#: Rujukan selain `customer_id` tingkat atas yang ikut dipindah (audit B §1.1, kolom "Merge = Tidak").
CUSTOMER_REFS: List[Tuple[str, str, str]] = [
    ("sales_orders", "payments.customer_id", ARRAY_FIELD),               # data lama
    ("design_requests", "exclusive_customer_id", SCALAR),
    ("design_gallery", "owner_customer_id", SCALAR),
    ("design_gallery", "ownership_allow_customer_ids", ARRAY_SCALAR),
    ("products", "exclusive_customer_id", SCALAR),
    ("products", "exclusive_allow_customer_ids", ARRAY_SCALAR),
    ("color_library", "exclusive_customer_id", SCALAR),
    ("color_library", "use_requests.target_customer_id", ARRAY_FIELD),
    ("md_samples", "exclusive_customer_id", SCALAR),
    ("md_specs", "exclusive_customer_id", SCALAR),
    ("purchase_orders", "exclusive_customer_id", SCALAR),
    ("makloon_orders", "purpose.customer_id", SCALAR),
    ("makloon_shipments", "purpose.customer_id", SCALAR),
    ("inventory_rolls", "earmarked_for.id", SCALAR),
    ("inventory_rolls", "returned_from_customer_ids", ARRAY_SCALAR),     # "jangan kirim ulang ke pelanggan asal"
    ("logistics_deliveries", "orders.customer_id", ARRAY_FIELD),
    ("bank_statement_lines", "holding_allocated.customer_id", ARRAY_FIELD),
    ("bank_statement_lines", "pay_code_hits.customer_id", ARRAY_FIELD),
    ("ai_action_proposals", "payload.reminders.customer_id", ARRAY_FIELD),
    ("config_values", "scope_id", SCALAR),                               # lapisan aturan khusus pelanggan (KF-T5)
]

#: Saringan tambahan per rujukan.
SARINGAN: Dict[Tuple[str, str], Dict[str, Any]] = {("config_values", "scope_id"): {"scope_type": "customer"}}

#: Rujukan yang tidak boleh dobel untuk target → field kunci (None = satu dokumen per pelanggan).
KUNCI_DOBEL: Dict[Tuple[str, str], Optional[str]] = {
    ("customer_credit_profiles", "customer_id"): "entity_id",   # indeks unik pelanggan × PT
    ("customer_grade_rules", "customer_id"): None,              # satu per pelanggan (tanpa indeks unik)
    ("config_values", "scope_id"): "key",                       # satu nilai efektif per kunci per pelanggan
}

#: Sengaja tidak ditulis ulang (jalur → alasan). Ditampilkan apa adanya oleh pratinjau.
TIDAK_DITULIS_ULANG: Dict[str, str] = {
    "journal_entries.lines.party_id": "jurnal terposting tidak diubah; id sumber dibaca sebagai target lewat "
                                      "alias_pelanggan (rekening koran, cek buku pembantu, posisi bersih)",
    "design_gallery.ownership_history.customer_id": "riwayat kepemilikan desain = catatan sejarah apa adanya",
    "subledger_checks.buku.per_pihak.party_id": "hasil cek harian tersimpan = potret hari itu",
    "audit_logs.entity_id": "jejak audit tidak pernah diubah",
    "customer_owner_history.customer_id": "riwayat pemilik toko sumber tetap milik sumber (baris terbukanya ditutup); "
                                          "target tidak mewarisi riwayat sumber",
    "customer_balances.customer_id": "turunan: baris sumber dihapus, saldo target dihitung ulang semua PT",
}

#: Koleksi yang tidak ikut sapuan `customer_id` tingkat atas.
SKIP_SAPUAN = frozenset({"customers", "audit_logs", "data_hygiene_log", "sessions", "customer_owner_history",
                         "customer_balances", "subledger_checks"}
                        | {k for (k, jalur) in KUNCI_DOBEL if jalur == "customer_id"})
BATAS_ELEMEN = 500   # putaran `array_field` per dokumen (elemen sumber per larik) — batas teknis, bukan aturan bisnis
RANTAI_MAKS = 20     # batas rantai `merged_into` (penjaga data melingkar)
_KELOMPOK = 1000


def _kunci_ref(coll: str, jalur: str) -> str:
    return coll if jalur == "customer_id" else f"{coll}.{jalur}"


async def _koleksi() -> List[str]:
    return [c for c in await db.list_collection_names() if c not in SKIP_SAPUAN and not c.startswith("system.")]


# ─── Hitung (pratinjau) ──────────────────────────────────────────────────────────────────────────────────────────────
async def _boleh_pindah(coll: str, jalur: str, src: str, tgt: str) -> Tuple[Optional[Dict[str, Any]], List[Any]]:
    """(saringan dokumen sumber yang BOLEH dipindah — None = tidak ada, kunci yang bentrok karena target sudah punya)."""
    saring = {jalur: src, **SARINGAN.get((coll, jalur), {})}
    if (coll, jalur) not in KUNCI_DOBEL:
        return saring, []
    kunci = KUNCI_DOBEL[(coll, jalur)]
    punya_tgt = {**SARINGAN.get((coll, jalur), {}), jalur: tgt}
    if kunci is None:   # satu per pelanggan: target sudah punya → milik target dipakai
        if await db[coll].find_one(saring, {"_id": 1}) and await db[coll].find_one(punya_tgt, {"_id": 1}):
            return None, [None]
        return saring, []
    bentrok = sorted(set(await db[coll].distinct(kunci, saring)) & set(await db[coll].distinct(kunci, punya_tgt)),
                     key=str)
    return ({**saring, kunci: {"$nin": bentrok}} if bentrok else saring), bentrok


async def _pesan_bentrok(coll: str, kunci: Any) -> str:
    if coll == "customer_credit_profiles":
        from services.party_card import _nama_pt
        pt = (await _nama_pt([kunci])).get(kunci, kunci)
        return f"Profil kredit di {pt}: profil target dipakai; profil sumber tetap di pelanggan sumber."
    if coll == "customer_grade_rules":
        return "Aturan rank pelanggan: milik target dipakai; milik sumber tetap di pelanggan sumber."
    return f"Aturan khusus {kunci}: milik target dipakai; milik sumber tetap di pelanggan sumber."


async def hitung(src: str, tgt: str) -> Tuple[Dict[str, int], List[Dict[str, Any]]]:
    """Pratinjau → (`{kunci rujukan: jumlah dokumen yang akan dipindah}`, `bentrok`). Kunci = nama koleksi (sapuan
    `customer_id`) atau `koleksi.jalur` (`CUSTOMER_REFS`)."""
    out: Dict[str, int] = {}
    bentrok: List[Dict[str, Any]] = []
    pasang = [(c, "customer_id", SCALAR) for c in await _koleksi()] + \
             [(c, "customer_id", SCALAR) for (c, j) in KUNCI_DOBEL if j == "customer_id"] + CUSTOMER_REFS
    for coll, jalur, _jenis in pasang:
        saring, kunci_bentrok = await _boleh_pindah(coll, jalur, src, tgt)
        n = await db[coll].count_documents(saring) if saring is not None else 0
        if n:
            out[_kunci_ref(coll, jalur)] = n
        for k in kunci_bentrok:
            bentrok.append({"koleksi": coll, "kunci": k, "pesan": await _pesan_bentrok(coll, k)})
    return out, bentrok


# ─── Pindahkan ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def _sapu(coll: str, src: str, tgt: str, saring: Optional[Dict[str, Any]] = None) -> int:
    """`customer_id` tingkat atas satu koleksi → target. `merged_from_customer_id` hanya diisi bila masih kosong."""
    q = saring or {"customer_id": src}
    a = await db[coll].update_many({**q, "merged_from_customer_id": {"$in": [None, ""]}},
                                   {"$set": {"customer_id": tgt, "merged_from_customer_id": src}})
    b = await db[coll].update_many(q, {"$set": {"customer_id": tgt}})
    return a.modified_count + b.modified_count


async def _pindah_ref(coll: str, jalur: str, jenis: str, saring: Dict[str, Any], src: str, tgt: str) -> int:
    if jenis == SCALAR:
        return (await db[coll].update_many(saring, {"$set": {jalur: tgt}})).modified_count
    if jenis == ARRAY_SCALAR:
        await db[coll].update_many(saring, {"$addToSet": {jalur: tgt}})
        return (await db[coll].update_many(saring, {"$pull": {jalur: src}})).modified_count
    larik, field = jalur.rsplit(".", 1)
    n = 0
    for putaran in range(BATAS_ELEMEN):
        res = await db[coll].update_many(saring, {"$set": {f"{larik}.$.{field}": tgt}})
        if putaran == 0:
            n = res.modified_count
        if not res.modified_count:
            return n
    if await db[coll].count_documents(saring):
        raise RuntimeError(f"Rujukan {coll}.{jalur} belum habis sesudah {BATAS_ELEMEN} putaran.")
    return n


async def pindahkan(src: str, tgt: str) -> Dict[str, int]:
    """Pindahkan semua rujukan sumber → target (urutan & saringan sama dengan `hitung`). Idempoten."""
    moved: Dict[str, int] = {}
    for coll in await _koleksi():
        n = await _sapu(coll, src, tgt)
        if n:
            moved[coll] = n
    for (coll, jalur) in KUNCI_DOBEL:
        if jalur != "customer_id":
            continue
        saring, _ = await _boleh_pindah(coll, jalur, src, tgt)
        n = await _sapu(coll, src, tgt, saring) if saring is not None else 0
        if n:
            moved[coll] = n
    for coll, jalur, jenis in CUSTOMER_REFS:
        saring, _ = await _boleh_pindah(coll, jalur, src, tgt)
        n = await _pindah_ref(coll, jalur, jenis, saring, src, tgt) if saring is not None else 0
        if n:
            moved[_kunci_ref(coll, jalur)] = n
    return moved


# ─── Alias id pelanggan yang sudah digabung ───────────────────────────────────────────────────────────────────────
async def rantai_gabung(customer_id: str) -> List[str]:
    """`[id, merged_into, merged_into berikutnya, …]` sampai pelanggan yang belum digabung (tujuan akhir = elemen
    terakhir). Dipakai pemulihan titipan tertunda: kredit yang sudah mendarat di mata rantai mana pun = sudah tercatat."""
    out = [customer_id] if customer_id else []
    while out and len(out) <= RANTAI_MAKS:
        c = await db.customers.find_one({"id": out[-1], "status": "merged"}, {"_id": 0, "merged_into": 1})
        nxt = (c or {}).get("merged_into") or ""
        if not nxt or nxt in out:
            break
        out.append(nxt)
    return out



async def alias_pelanggan(ids: Iterable[str]) -> Dict[str, str]:
    """`{id sumber gabung: tujuan akhir}` mengikuti rantai `merged_into` (A→B→C: A dan B → C). Id yang bukan sumber
    gabung tidak dimuat (pemanggil: `peta.get(id, id)`). Rantai melingkar / terlalu panjang berhenti di id terakhir yang
    terbaca."""
    langsung: Dict[str, str] = {}
    diminta = sorted({str(i) for i in ids if i})
    perlu = list(diminta)
    for _ in range(RANTAI_MAKS):
        perlu = [i for i in perlu if i not in langsung]
        if not perlu:
            break
        baru: List[str] = []
        for i in range(0, len(perlu), _KELOMPOK):
            async for c in db.customers.find({"id": {"$in": perlu[i:i + _KELOMPOK]}, "status": "merged",
                                              "merged_into": {"$nin": [None, ""]}},
                                             {"_id": 0, "id": 1, "merged_into": 1}):
                langsung[c["id"]] = c["merged_into"]
                baru.append(c["merged_into"])
        perlu = baru
    out: Dict[str, str] = {}
    for i in diminta:
        j, dilihat = i, {i}
        while j in langsung and langsung[j] not in dilihat and len(dilihat) <= RANTAI_MAKS:
            j = langsung[j]
            dilihat.add(j)
        if j != i:
            out[i] = j
    return out
