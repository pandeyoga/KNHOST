"""PLG-T3 — alamat pelanggan per alamat: tambah, ubah, jadikan utama, hapus. Tepat satu alamat utama.

Tingkat atas pelanggan (`city` + `LOCATION_KEYS`) adalah TURUNAN alamat utama (`_salin_lokasi_utama`). Semua rute:
izin `customer.update` + `can_access_customer` + `assert_customer_usable`. Jejak `customer_address_changed`.
"""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from core_utils import now_iso, safe_doc
from db import db
from dependencies import audit, require_permission
from schemas import CustomerAddress
from schemas_crm import CustomerAddressPatch
from services.customer_identity import _galat, assert_customer_usable, phone_baku
from services.customer_service import can_access_customer
from services.text_normalize import nama_orang
from services.wilayah_service import LOCATION_KEYS, normalize_location

router = APIRouter(prefix="/api")


async def _muat(customer_id: str, request: Request) -> tuple[Dict[str, Any], Dict[str, Any]]:
    actor = await require_permission(request, "customer", "update")
    customer = safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0}))
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    if not await can_access_customer(actor, customer):
        raise HTTPException(status_code=403, detail="Customer ini bukan milik Anda")
    await assert_customer_usable(customer)
    return actor, customer


def _rapikan(alamat: Dict[str, Any]) -> Dict[str, Any]:
    """Nama penerima, HP (62…), dan lokasi dinormalisasi; dikembalikan salinan baru."""
    out = dict(alamat)
    if "recipient_name" in out:
        out["recipient_name"] = nama_orang(out.get("recipient_name") or "")
    if out.get("phone"):
        try:
            out["phone"] = phone_baku(out["phone"])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
    out.update(normalize_location(out))
    return out


async def _salin_lokasi_utama(customer_id: str) -> None:
    """Salin `city` + `LOCATION_KEYS` dari alamat utama ke tingkat atas pelanggan (turunan, bukan sumber)."""
    from services.customer_identity import alamat_utama
    customer = await db.customers.find_one({"id": customer_id}, {"_id": 0, "addresses": 1})
    utama = alamat_utama(customer or {})
    if not utama:
        return
    salinan = {k: utama[k] for k in ("city", *LOCATION_KEYS) if k in utama}
    if salinan:
        await db.customers.update_one({"id": customer_id}, {"$set": {**salinan, "updated_at": now_iso()}})


async def _hasil(customer_id: str) -> Dict[str, Any]:
    return safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0}))


def _satu_utama(alamat: list, address_id: str) -> list:
    """Salinan daftar alamat dengan tepat satu `is_primary` = `address_id`."""
    return [{**a, "is_primary": a.get("id") == address_id} for a in alamat]


@router.post("/customers/{customer_id}/addresses")
async def add_customer_address(customer_id: str, payload: CustomerAddress, request: Request) -> Dict[str, Any]:
    actor, customer = await _muat(customer_id, request)
    alamat = _rapikan(payload.model_dump())
    pertama = not (customer.get("addresses") or [])
    alamat["is_primary"] = bool(alamat.get("is_primary")) or pertama   # alamat pertama selalu utama
    daftar = [*(customer.get("addresses") or []), alamat]
    if alamat["is_primary"]:
        daftar = _satu_utama(daftar, alamat["id"])
    await db.customers.update_one({"id": customer_id}, {"$set": {"addresses": daftar, "updated_at": now_iso()}})
    if alamat["is_primary"]:
        await _salin_lokasi_utama(customer_id)
    await audit(actor["name"], "customer_address_changed", "customer", customer_id,
                {"aksi": "tambah", "alamat": alamat})
    return await _hasil(customer_id)


@router.patch("/customers/{customer_id}/addresses/{address_id}")
async def update_customer_address(customer_id: str, address_id: str, payload: CustomerAddressPatch,
                                  request: Request) -> Dict[str, Any]:
    actor, customer = await _muat(customer_id, request)
    lama = next((a for a in customer.get("addresses") or [] if a.get("id") == address_id), None)
    if not lama:
        raise HTTPException(status_code=404, detail="Alamat tidak ditemukan")
    perubahan = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    baru = _rapikan({**lama, **perubahan})
    await db.customers.update_one({"id": customer_id, "addresses.id": address_id},
                                  {"$set": {"addresses.$": baru, "updated_at": now_iso()}})
    if baru.get("is_primary"):
        await _salin_lokasi_utama(customer_id)
    await audit(actor["name"], "customer_address_changed", "customer", customer_id,
                {"aksi": "ubah", "alamat": baru}, before={"alamat": lama})
    return await _hasil(customer_id)


@router.post("/customers/{customer_id}/addresses/{address_id}/primary")
async def set_primary_address(customer_id: str, address_id: str, request: Request) -> Dict[str, Any]:
    actor, customer = await _muat(customer_id, request)
    if not any(a.get("id") == address_id for a in customer.get("addresses") or []):
        raise HTTPException(status_code=404, detail="Alamat tidak ditemukan")
    await db.customers.update_one(
        {"id": customer_id},
        {"$set": {"addresses": _satu_utama(customer["addresses"], address_id), "updated_at": now_iso()}})
    await _salin_lokasi_utama(customer_id)
    await audit(actor["name"], "customer_address_changed", "customer", customer_id,
                {"aksi": "jadikan_utama", "address_id": address_id})
    return await _hasil(customer_id)


@router.delete("/customers/{customer_id}/addresses/{address_id}")
async def delete_customer_address(customer_id: str, address_id: str, request: Request) -> Dict[str, Any]:
    actor, customer = await _muat(customer_id, request)
    alamat = next((a for a in customer.get("addresses") or [] if a.get("id") == address_id), None)
    if not alamat:
        raise HTTPException(status_code=404, detail="Alamat tidak ditemukan")
    if await db.sales_orders.find_one({"shipping_address_id": address_id}, {"_id": 0, "id": 1}):
        raise _galat(409, "ALAMAT_DIPAKAI", "Alamat ini dipakai pesanan, jadi tidak bisa dihapus.")
    if alamat.get("is_primary"):
        raise _galat(409, "ALAMAT_UTAMA", "Jadikan alamat lain sebagai alamat utama dulu.")
    await db.customers.update_one({"id": customer_id},
                                  {"$pull": {"addresses": {"id": address_id}}, "$set": {"updated_at": now_iso()}})
    await audit(actor["name"], "customer_address_changed", "customer", customer_id,
                {"aksi": "hapus", "address_id": address_id}, before={"alamat": alamat})
    return await _hasil(customer_id)
