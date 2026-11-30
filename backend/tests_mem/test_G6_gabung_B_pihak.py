"""Gabung G6-B (MK-2) × G6-D (kartu pihak bagian 4, E8): jenis jurnal makloon baru G6-B terklasifikasi di pemeta pihak.

- `subcon_invoice_variance` (selisih faktur jasa, menyentuh 2-1100) → pihak = mitra di tagihan jasa (`source_id` = tagihan).
- `makloon_susut_abnormal`, `subcon_tutup_kiriman` → hanya 1-1300/1-1350/beban/HPP → `tanpa`.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
MITRA = "mkl_g6gb"


def _je(st: str, sid: str, **lain) -> dict:
    return {"id": f"je_g6gb_{uuid.uuid4().hex[:8]}", "number": "JE-UJI", "source_type": st, "source_id": sid,
            "entity_id": KSC, "lines": [], "ref": lain.pop("ref", {}), **lain}


async def test_G6_gabung_B_U1_kelas_jenis_baru():
    from services import gl_service as gl
    from services import party_resolver as pr
    assert pr.kelas("subcon_invoice_variance") == "pemasok"
    assert pr.kelas("makloon_susut_abnormal") == pr.kelas("subcon_tutup_kiriman") == "tanpa"
    for st in ("subcon_invoice_variance", "makloon_susut_abnormal", "subcon_tutup_kiriman"):
        assert st in gl.JOURNAL_SOURCE_LABEL, st


async def test_G6_gabung_B_U2_selisih_faktur_berpihak_mitra(db):
    from services import party_resolver as pr
    vb = f"vb_g6gb_{uuid.uuid4().hex[:8]}"
    await db.vendor_bills.insert_one({"id": vb, "bill_number": "VB-G6GB-1", "supplier_id": MITRA, "entity_id": KSC})
    je = _je("subcon_invoice_variance", vb, ref={"mko_id": "mko_x", "vendor_bill_id": vb})
    assert await pr.supplier_of_journal(je) == MITRA
    src = await pr.sumber_pemasok(je, {})
    assert (src["supplier_id"], src["doc_number"]) == (MITRA, "VB-G6GB-1")
