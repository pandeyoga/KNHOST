"""LN-091-T02 — kerugian turun grade barang retur.

Nilai = selisih harga daftar grade lama vs grade baru per satuan (faktor % per grade bisa diatur
di Pengaturan → returns.grade_price_factors), dibatasi nilai buku roll. Dicatat terpisah dari
kredit pelanggan/AR; invoice & nota kredit lama tidak disentuh.
"""
from typing import Any, Dict, Optional

from core_utils import new_id, now_iso
from db import db
from services import gl_service
from services import roll_cost_history as _cost_history
from services.adaptasi_service import penyesuaian_tanpa_jurnal
from services.return_policy_service import return_assumptions

COLL = "return_grade_impairments"


async def grade_factors(entity_id: str = "") -> Dict[str, float]:
    """KF-T2 — tabel `returns.grade_price_factors` apa adanya (bawaan registrinya sudah lengkap); tidak lagi digabung
    salinan kode, supaya grade yang dihapus pemilik dari tabel tidak hidup lagi dari angka kode. KF-T7 — salinan kode
    (`A` 100 … `BS` 10) dihapus; satu-satunya bawaan = registry."""
    a = await return_assumptions(entity_id)
    return {k: float(v) for k, v in (a.get("grade_price_factors") or {}).items()}


async def wajib_berpersen(lama: Any, baru: Any, entity_id: str = "") -> None:
    """PP-17 (PG-1062) — grade yang ditambah di Master Grade belum tentu ada di tabel harga per grade. Dulu dianggap 100%, jadi barang retur yang turun
    mutu tetap bernilai penuh. Diperiksa sebelum apa pun ditulis; `ValueError` menyebut tempat mengisinya."""
    lama, baru = str(lama or "A").strip().upper(), str(baru or "").strip().upper()
    if not baru or baru == lama:
        return
    ada = await grade_factors(entity_id)
    if kurang := [g for g in (lama, baru) if g not in ada]:
        raise ValueError(f"Grade {' dan '.join(kurang)} belum punya persen harga, jadi turun nilainya tidak bisa dihitung. Minta Admin mengisinya di "
                         "Pengaturan, Harga per grade, lalu ulangi.")


def compute(list_price: float, book_unit: float, f_old: float, f_new: float, qty: float) -> Dict[str, Any]:
    drop = max(float(f_old) - float(f_new), 0.0) / 100.0
    unit_diff = round(float(list_price or 0) * drop, 2)
    unit_loss = round(min(unit_diff, max(float(book_unit or 0), 0.0)), 2)
    return {"unit_price_diff": unit_diff, "unit_loss": unit_loss,
            "amount": round(unit_loss * float(qty or 0), 2), "capped_to_book": unit_loss < unit_diff}


async def record(ret: Dict[str, Any], roll: Dict[str, Any], old_grade: str, new_grade: str,
                 actor: str, *, tanpa: Optional[bool] = None) -> Optional[Dict[str, Any]]:
    """Dipanggil saat release karantina dengan regrade. `roll` = dokumen SEBELUM nilai diubah. `tanpa` = keputusan mode
    adaptasi yang tersimpan di dokumen pemanggil (G1-I); kosong → diputuskan di sini."""
    prior = await db[COLL].find_one({"return_id": ret["id"], "roll_id": roll["id"]}, {"_id": 0})
    if prior:
        return await _tuntaskan(prior, roll) if prior.get("proses") else prior
    owner = roll.get("owner_entity_id") or ret.get("entity_id", "")
    factors = await grade_factors(owner)
    await wajib_berpersen(old_grade, new_grade, owner)
    f_old, f_new = factors[str(old_grade or "A").upper()], factors[str(new_grade).upper()]
    if f_new >= f_old:
        return None
    prod = await db.products.find_one({"id": roll.get("product_id")}, {"_id": 0, "price": 1}) or {}
    qty = float(roll.get("length_remaining", roll.get("length", 0)) or 0)
    book = float(roll.get("unit_cost") or roll.get("base_unit_cost") or 0)
    calc = compute(float(prod.get("price") or 0), book, f_old, f_new, qty)
    if calc["amount"] <= 0.01:
        return None
    sid = f"{ret['id']}:{roll['id']}"
    label = f"{roll.get('roll_no') or roll['id']} (retur {ret.get('number', '')}) {old_grade}→{new_grade}"
    # G1-I — PT mode adaptasi: nilai roll tetap turun, buku besar tidak disentuh
    if tanpa is None:
        tanpa = await penyesuaian_tanpa_jurnal(owner)
    new_unit = round(book - calc["unit_loss"], 2)
    base = float(roll.get("base_unit_cost") or book)
    # G7-T2 — angkanya disimpan dulu, baru jurnal, biaya roll, dan jumlah di returnya: mati di tengah diteruskan dari angka ini
    # (dulu biaya roll yang sudah turun dihitung turun sekali lagi).
    doc = {"id": new_id("rgi"), "return_id": ret["id"], "return_number": ret.get("number", ""),
           "roll_id": roll["id"], "roll_no": roll.get("roll_no", ""), "product_id": roll.get("product_id", ""),
           "entity_id": owner, "grade_before": old_grade, "grade_after": new_grade, "qty": round(qty, 2),
           "unit": roll.get("unit", ""), "list_price": float(prod.get("price") or 0),
           "factor_before": f_old, "factor_after": f_new, "book_unit_before": round(book, 2),
           "book_unit_after": new_unit, **calc, "je_id": "", "je_number": "", "created_by": actor, "created_at": now_iso(),
           **({"tanpa_jurnal": True} if tanpa else {}),
           "proses": {"sid": sid, "label": label, "base_sesudah": round(max(base - calc["unit_loss"], 0.0), 2)}}
    await db[COLL].insert_one(dict(doc))
    return await _tuntaskan(doc, roll)


async def _tuntaskan(doc: Dict[str, Any], roll: Dict[str, Any]) -> Dict[str, Any]:
    """Jurnal, biaya roll, dan jumlah di retur dari angka yang sudah tersimpan; tiap langkah tertulis sekali."""
    p = doc["proses"]
    h = await gl_service.post_durable(COLL, doc["id"], lambda: gl_service.post_return_grade_impairment(
        source_id=p["sid"], entity_id=doc["entity_id"], amount=doc["amount"], label=p["label"]),
        source_type="return_grade_impairment", source_id=p["sid"], raise_on_fail=True, tanpa_jurnal=bool(doc.get("tanpa_jurnal")))
    je = await gl_service.jurnal_hasil(h)
    await db.inventory_rolls.update_one({"id": doc["roll_id"], "grade_impairment_id": {"$ne": doc["id"]}}, {"$set": {
        "unit_cost": doc["book_unit_after"], "base_unit_cost": p["base_sesudah"], "grade_impairment_id": doc["id"],
        "grade_impairment_amount": doc["amount"], "updated_at": now_iso()}})
    await _cost_history.record({**roll, "unit_cost": doc["book_unit_before"]}, doc["book_unit_after"], "return_grade_impairment",
                               actor=doc["created_by"], ref_type="sales_return", ref_id=doc["return_id"],
                               ref_number=doc["return_number"], kunci=doc["id"])
    await db.sales_returns.update_one({"id": doc["return_id"], "grade_impairment_ids": {"$ne": doc["id"]}}, {
        "$inc": {"grade_impairment_total": doc["amount"]}, "$push": {"grade_impairment_ids": doc["id"]}, "$set": {"updated_at": now_iso()}})
    jurnal = {"je_id": (je or {}).get("id", ""), "je_number": (je or {}).get("number", "")}
    await db[COLL].update_one({"id": doc["id"]}, {"$set": jurnal, "$unset": {"proses": ""}})
    return {**{k: v for k, v in doc.items() if k != "proses"}, **jurnal}


#: G6-C — kerugian dibatasi nilai buku, jadi angkanya bisa sama dengan harga modal.
ANGKA_KERUGIAN = ("amount", "unit_loss", "capped_to_book")


async def list_for_return(return_id: str, biaya_terlihat: bool) -> Dict[str, Any]:
    items = await db[COLL].find({"return_id": return_id}, {"_id": 0}).sort("created_at", 1).to_list(None)
    if not biaya_terlihat:
        return {"items": [{k: v for k, v in i.items() if k not in ANGKA_KERUGIAN} for i in items], "cost_hidden": True}
    return {"items": items, "total": round(sum(i["amount"] for i in items), 2)}
