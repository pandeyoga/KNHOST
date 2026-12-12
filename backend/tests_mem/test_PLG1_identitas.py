"""PLG-T1 — aturan identitas & status pelanggan (modul murni `services/customer_identity.py`)."""
import pytest
from fastapi import HTTPException

from services.customer_identity import (
    alamat_utama,
    assert_customer_usable,
    email_baku,
    kontak_penerima,
    kunci_nama,
    npwp_digits,
    periksa_nama_toko,
    phone_baku,
)
from services.text_normalize import nama_usaha


def test_PLG1_U1_kunci_nama():
    assert kunci_nama("TOKO  Michi!") == "michi"
    assert kunci_nama("PT. Abadi Jaya") == "abadi jaya"
    assert kunci_nama("Ibu Christine") == "christine"


def test_PLG1_U2_nama_toko_ditolak():
    for name, pic in [("", "Christine"), ("A", "Christine"), ("Toko", "Christine"),
                      ("Christine", "christine"), ("Ibu Christine", "Christine")]:
        with pytest.raises(HTTPException) as e:
            periksa_nama_toko(name, pic)
        assert e.value.status_code == 400
        assert e.value.detail["code"] in ("NAMA_TOKO_KOSONG", "NAMA_SAMA_PIC")


def test_PLG1_U3_nama_toko_sah():
    assert periksa_nama_toko("toko michi", "Christine") == nama_usaha("toko michi")


def test_PLG1_U4_kunci_turunan():
    assert npwp_digits("01.234.567.8-901.000") == "012345678901000"
    assert phone_baku("0812-3456-789") == "628123456789" and phone_baku("") == ""
    assert email_baku(" Ani@Toko.ID ") == "ani@toko.id"


def test_PLG1_U5_alamat_utama_dan_kontak():
    c = {"pic_name": "", "phone": "", "addresses": [{"id": "a1"}, {"id": "a2", "is_primary": True}],
         "contacts": [{"name": "X", "phone": "62811"}, {"name": "Y", "phone": "62822", "is_primary": True}]}
    assert alamat_utama(c)["id"] == "a2" and alamat_utama({"addresses": []}) is None
    assert kontak_penerima(c) == {"name": "Y", "phone": "62822"}
    assert kontak_penerima({**c, "pic_name": "Ani", "phone": "62833"}) == {"name": "Ani", "phone": "62833"}


@pytest.mark.anyio
async def test_PLG1_U6_status(db):
    await db.customers.insert_one({"id": "c_tujuan", "name": "Toko Michi", "code": "CUS-0001", "status": "active"})
    with pytest.raises(HTTPException) as e:
        await assert_customer_usable({"id": "c_lama", "status": "merged", "merged_into": "c_tujuan"})
    assert e.value.status_code == 409
    assert e.value.detail["code"] == "PELANGGAN_DIGABUNG"
    assert "Toko Michi" in e.value.detail["message"] and "CUS-0001" in e.value.detail["message"]

    with pytest.raises(HTTPException) as e:
        await assert_customer_usable({"id": "c2", "name": "Toko Nonaktif", "status": "inactive"})
    assert e.value.status_code == 409
    assert e.value.detail["code"] == "PELANGGAN_NONAKTIF"
    assert "Toko Nonaktif" in e.value.detail["message"]

    await assert_customer_usable({"id": "c3", "name": "A", "status": "active"})
    await assert_customer_usable({"id": "c4", "name": "B", "status": "blocked"})
