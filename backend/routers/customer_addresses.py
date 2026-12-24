"""PLG-T3 · G2-A — alamat pelanggan per alamat: tambah, ubah, utama kirim, utama tagih, arsip/pulihkan, hapus.

* Tepat satu alamat utama kirim (`is_primary`); paling banyak satu utama tagih (`is_billing`, tanpa tanda = utama kirim).
* Kota pelanggan (`customers.city` + wilayah) = DOMISILI dari pendaftaran, bukan alamat kirim: mengubah alamat di sini tidak
  mengubahnya (dulu ikut tertimpa, sehingga cek kembar memakai kota gudang). Hanya domisili yang masih kosong yang diisi.
* Alamat baru wajib punya jalan dan kota. Alamat yang diarsipkan (`archived_at`) tidak ditawarkan lagi, tetap tersimpan.

Semua rute: izin `customer.update` + `can_access_customer` + `assert_customer_usable`. Jejak `customer_address_changed`.
"""
from typing import Any, Awaitable, Callable, Dict

from fastapi import APIRouter, HTTPException, Request

from core_utils import now_iso, safe_doc
from db import db
from dependencies import audit, require_permission
from schemas import CustomerAddress
from schemas_crm import CustomerAddressPatch
from services.customer_identity import (_galat, alamat_aktif, assert_customer_usable, galat_alamat_kurang,
                                        kekurangan_alamat, phone_baku)
from services.customer_service import UBAH, can_access_customer
from services.text_normalize import nama_orang
from services.wilayah_service import LOCATION_KEYS, normalize_location

router = APIRouter(prefix="/api")


async def _muat(customer_id: str, request: Request) -> tuple[Dict[str, Any], Dict[str, Any]]:
    actor = await require_permission(request, "customer", "update")
    customer = safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0}))
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    if not await can_access_customer(actor, customer, untuk=UBAH):   # R-T10a — PT lama hanya baca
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
    for k in ("label", "address", "notes"):
        if k in out:
            out[k] = str(out[k] or "").strip()
    return out


def _wajib_lengkap(alamat: Dict[str, Any]) -> None:
    """Alamat yang disimpan harus bisa dikirimi: jalan dan kota (nama & telepon penerima boleh ikut PIC pelanggan)."""
    kurang = [k for k in kekurangan_alamat(alamat) if k in ("alamat jalan", "kota")]
    if kurang:
        raise galat_alamat_kurang(alamat, kurang, 400)


async def _isi_domisili_kosong(customer_id: str) -> None:
    """Data lama tanpa kota: domisili diisi dari alamat utama. Domisili yang sudah ada tidak disentuh."""
    from services.customer_identity import alamat_utama
    utama = alamat_utama(await db.customers.find_one({"id": customer_id}, {"_id": 0, "addresses": 1}) or {}) or {}
    if utama.get("city"):
        await db.customers.update_one({"id": customer_id, "city": {"$in": [None, ""]}},
                                      {"$set": {k: utama[k] for k in LOCATION_KEYS if k in utama}})


async def _hasil(customer_id: str) -> Dict[str, Any]:
    return safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0}))


def _satu_utama(alamat: list, address_id: str) -> list:
    """Salinan daftar alamat dengan tepat satu `is_primary` = `address_id`."""
    return [{**a, "is_primary": a.get("id") == address_id} for a in alamat]


def _satu_tagih(alamat: list, address_id: str) -> list:
    return [{**a, "is_billing": a.get("id") == address_id} for a in alamat]


def _cari(customer: Dict[str, Any], address_id: str, *, arsip_boleh: bool = False) -> Dict[str, Any]:
    alamat = next((a for a in customer.get("addresses") or [] if a.get("id") == address_id), None)
    if not alamat:
        raise HTTPException(status_code=404, detail="Alamat tidak ditemukan")
    if alamat.get("archived_at") and not arsip_boleh:
        raise _galat(409, "ALAMAT_DIARSIPKAN", "Alamat ini sudah diarsipkan. Pulihkan dulu.")
    return alamat


async def _baca(customer_id: str) -> Dict[str, Any]:
    customer = safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0}))
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    return customer


async def _ubah_daftar(customer_id: str, fn: Callable[[Dict[str, Any]], Awaitable[tuple]]) -> Any:
    """Tulis daftar alamat dengan compare-and-swap pada `addresses_rev` (invarian tepat satu utama tahan tulis bersamaan).

    Tiap putaran: baca pelanggan SEGAR → `fn(customer)` (boleh raise 404/409 menurut keadaan segar itu) mengembalikan
    `(daftar_baru, hasil)` → tulis hanya bila `addresses_rev` masih sama; bila tulisan lain menyela, ulang dari bacaan baru.
    Dipilih CAS (bukan arrayFilters) supaya jalan juga di database tiruan (mongomock tak mendukung `$[]`/arrayFilters)."""
    for _ in range(_PERCOBAAN):
        customer = await _baca(customer_id)
        daftar, hasil = await fn(customer)
        rev = int(customer.get("addresses_rev") or 0)
        kunci = {"addresses_rev": rev} if rev else {"$or": [{"addresses_rev": {"$exists": False}}, {"addresses_rev": 0}]}
        res = await db.customers.update_one(
            {"id": customer_id, **kunci},
            {"$set": {"addresses": daftar, "addresses_rev": rev + 1, "updated_at": now_iso()}})
        if res.matched_count:
            return hasil
    raise _galat(409, "ALAMAT_SIBUK", "Alamat pelanggan sedang diubah pengguna lain. Muat ulang lalu coba lagi.")


_PERCOBAAN = 8


@router.post("/customers/{customer_id}/addresses")
async def add_customer_address(customer_id: str, payload: CustomerAddress, request: Request) -> Dict[str, Any]:
    actor, _ = await _muat(customer_id, request)
    alamat = _rapikan(payload.model_dump())
    _wajib_lengkap(alamat)

    async def _tambah(customer):
        pertama = not alamat_aktif(customer)
        baru = {**alamat, "is_primary": bool(alamat.get("is_primary")) or pertama}   # alamat pertama selalu utama
        daftar = [*(customer.get("addresses") or []), baru]
        if baru["is_primary"]:
            daftar = _satu_utama(daftar, baru["id"])
        return (_satu_tagih(daftar, baru["id"]) if baru["is_billing"] else daftar), baru

    baru = await _ubah_daftar(customer_id, _tambah)
    await _isi_domisili_kosong(customer_id)
    await audit(actor["name"], "customer_address_changed", "customer", customer_id,
                {"aksi": "tambah", "alamat": baru})
    return await _hasil(customer_id)


@router.patch("/customers/{customer_id}/addresses/{address_id}")
async def update_customer_address(customer_id: str, address_id: str, payload: CustomerAddressPatch,
                                  request: Request) -> Dict[str, Any]:
    actor, _ = await _muat(customer_id, request)
    perubahan = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}

    async def _ubah(customer):
        daftar = customer.get("addresses") or []
        lama = _cari(customer, address_id)
        # `is_primary` selalu dari bacaan segar — PATCH tidak pernah mengubahnya.
        baru = {**_rapikan({**lama, **perubahan}), "is_primary": bool(lama.get("is_primary"))}
        if {"address", "city"} & set(perubahan):   # entri lama yang hanya berisi kota tetap bisa diberi nama/penerima
            _wajib_lengkap(baru)
        return [baru if a.get("id") == address_id else a for a in daftar], (lama, baru)

    lama, baru = await _ubah_daftar(customer_id, _ubah)
    await _isi_domisili_kosong(customer_id)
    await audit(actor["name"], "customer_address_changed", "customer", customer_id,
                {"aksi": "ubah", "alamat": baru}, before={"alamat": lama})
    return await _hasil(customer_id)


@router.post("/customers/{customer_id}/addresses/{address_id}/primary")
async def set_primary_address(customer_id: str, address_id: str, request: Request) -> Dict[str, Any]:
    actor, _ = await _muat(customer_id, request)

    async def _utama(customer):
        _cari(customer, address_id)
        return _satu_utama(customer["addresses"], address_id), None

    await _ubah_daftar(customer_id, _utama)
    await audit(actor["name"], "customer_address_changed", "customer", customer_id,
                {"aksi": "jadikan_utama", "address_id": address_id})
    return await _hasil(customer_id)


@router.post("/customers/{customer_id}/addresses/{address_id}/billing")
async def set_billing_address(customer_id: str, address_id: str, request: Request) -> Dict[str, Any]:
    """Alamat ini dipakai untuk faktur. Tanpa pilihan, faktur memakai alamat kirim utama."""
    actor, _ = await _muat(customer_id, request)

    async def _tagih(customer):
        _cari(customer, address_id)
        return _satu_tagih(customer["addresses"], address_id), None

    await _ubah_daftar(customer_id, _tagih)
    await audit(actor["name"], "customer_address_changed", "customer", customer_id,
                {"aksi": "jadikan_alamat_tagih", "address_id": address_id})
    return await _hasil(customer_id)


async def _arsip(customer_id: str, address_id: str, request: Request, *, arsipkan: bool) -> Dict[str, Any]:
    actor, _ = await _muat(customer_id, request)

    async def _setel(customer):
        alamat = _cari(customer, address_id, arsip_boleh=True)
        if arsipkan and alamat.get("is_primary"):
            raise _galat(409, "ALAMAT_UTAMA", "Jadikan alamat lain sebagai alamat utama dulu.")
        if arsipkan and alamat.get("is_billing"):
            raise _galat(409, "ALAMAT_TAGIH", "Alamat ini dipakai untuk faktur. Pilih alamat tagih lain dulu.")
        baru = {**alamat, "archived_at": (alamat.get("archived_at") or now_iso()) if arsipkan else ""}
        daftar = [baru if a.get("id") == address_id else a for a in customer["addresses"]]
        # Pelanggan yang tidak punya alamat dipakai lagi: yang dipulihkan jadi utama (tetap tepat satu utama).
        return (daftar if arsipkan or alamat_aktif(customer) else _satu_utama(daftar, address_id)), alamat

    alamat = await _ubah_daftar(customer_id, _setel)
    await audit(actor["name"], "customer_address_changed", "customer", customer_id,
                {"aksi": "arsipkan" if arsipkan else "pulihkan", "address_id": address_id}, before={"alamat": alamat})
    return await _hasil(customer_id)


@router.post("/customers/{customer_id}/addresses/{address_id}/archive")
async def archive_customer_address(customer_id: str, address_id: str, request: Request) -> Dict[str, Any]:
    return await _arsip(customer_id, address_id, request, arsipkan=True)


@router.post("/customers/{customer_id}/addresses/{address_id}/restore")
async def restore_customer_address(customer_id: str, address_id: str, request: Request) -> Dict[str, Any]:
    return await _arsip(customer_id, address_id, request, arsipkan=False)


@router.delete("/customers/{customer_id}/addresses/{address_id}")
async def delete_customer_address(customer_id: str, address_id: str, request: Request) -> Dict[str, Any]:
    actor, _ = await _muat(customer_id, request)

    async def _hapus(customer):
        daftar = customer.get("addresses") or []
        alamat = _cari(customer, address_id, arsip_boleh=True)
        if await db.sales_orders.find_one({"shipping_address_id": address_id}, {"_id": 0, "id": 1}):
            raise _galat(409, "ALAMAT_DIPAKAI", "Alamat ini dipakai pesanan, jadi tidak bisa dihapus.")
        if alamat.get("is_primary"):
            raise _galat(409, "ALAMAT_UTAMA", "Jadikan alamat lain sebagai alamat utama dulu.")
        return [a for a in daftar if a.get("id") != address_id], alamat

    alamat = await _ubah_daftar(customer_id, _hapus)
    await audit(actor["name"], "customer_address_changed", "customer", customer_id,
                {"aksi": "hapus", "address_id": address_id}, before={"alamat": alamat})
    return await _hasil(customer_id)
