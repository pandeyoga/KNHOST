"""G6-C T5 (AT-2; titik henti H4) — kunci Pemetaan Akun baru untuk siklus aset, TANPA bawaan.

Akun "aset dalam penyelesaian" dan "piutang pelepasan aset" tidak disebut keputusan pemilik → kunci didaftarkan kosong;
fitur yang memakainya (T6 baris tagihan ADP, T9 pelepasan secara piutang) menolak dengan pesan "belum ditetapkan di
Pemetaan Akun" sampai Finance memetakannya. Akun kontrol (mis. Piutang Usaha 1-1200) ditolak saat pemetaan disimpan
(P10: modul aset bukan pemilik buku pembantu piutang usaha).
"""
from types import SimpleNamespace

import pytest

from pembantu import pt_uji
from services import gl_mapping_registry as reg
from services import gl_mapping_service as glm

pytestmark = pytest.mark.anyio
AKTOR = {"id": "uji", "name": "uji G6-C T5"}
KUNCI = ("aset.dalam_penyelesaian", "aset.piutang_pelepasan")


def test_G6C_T5_U1_kunci_terdaftar_tanpa_bawaan():
    for k in KUNCI:
        e = reg.require(k)
        assert (e["default"], e["remap"], e["required"], e["tolak_kontrol"]) == ("", False, False, True), k
        assert e["allowed_types"] == ["asset"] and e["module"] == "aset"


async def test_G6C_T5_U2_belum_dipetakan_kosong_lalu_dipetakan(aplikasi):
    from services import gl_service as gl
    eid = await pt_uji("G6CT5")
    for k in KUNCI:
        assert (await glm.resolve(k, eid))["source"] not in ("entity", "global")
        assert await glm.account_for(k, eid) == ""
    await gl.create_account(SimpleNamespace(code="1-2950", name="Aset Dalam Penyelesaian", type="asset",
                                            parent_code="1-2000", is_postable=True, description="", currency="IDR"),
                            entity_id=eid)
    await glm.set_mapping("aset.dalam_penyelesaian", eid, "1-2950", "uji G6-C T5 ADP", AKTOR)
    assert await glm.account_for("aset.dalam_penyelesaian", eid) == "1-2950"


async def test_G6C_T5_U3_akun_kontrol_ditolak(aplikasi):
    eid = await pt_uji("G6CT5")
    with pytest.raises(ValueError):
        await glm.set_mapping("aset.piutang_pelepasan", eid, "1-1200", "uji G6-C T5 kontrol", AKTOR)
