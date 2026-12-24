"""G1-H (tinjauan 2) — "Dikirim sebagian" di saringan daftar, unduhan, dan cetakan pesanan khusus = lencana di layar.

Dulu hanya lencananya yang tahu: saringan "Siap (3)" menghitung pesanan yang lencananya "Dikirim sebagian", unduhan dan
cetakannya menulis "Siap"."""
import html as _html
import re

import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, uid

pytestmark = pytest.mark.anyio
SEBAGIAN = {"shipped_qty": 96.0, "total_qty": 109.36, "remaining_qty": 13.36, "unit": "yard"}


@pytest.fixture
async def pesanan(db):
    """Satu pelanggan baru dengan pesanan khusus di tiap keadaan; tiga di antaranya baru sebagian terkirim."""
    plg = uid("cust")
    isi = [("in_production", None), ("in_production", SEBAGIAN), ("ready", None), ("ready", SEBAGIAN), ("ready", SEBAGIAN),
           ("shipped", None), ("cancelled", SEBAGIAN), ("confirmed", None)]
    ods = [{"id": uid("od"), "number": f"SORD-{uid('x')[-5:]}", "entity_id": KSC, "status": st, "customer_id": plg, "customer_name": "Toko Sebagian",
            "title": "Uji", "items": [], "custom_item": {"description": "Kain", "quantity": 1, "unit": "yard"}, "total_amount": 1000.0,
            "status_history": [], "created_at": now_iso(), "origin": "redesign" if i == 0 else "special_order",
            **({"shipping_progress": sp} if sp else {})} for i, (st, sp) in enumerate(isi)]
    await db.special_orders.insert_many([dict(o) for o in ods])
    yield plg, ods
    await db.special_orders.delete_many({"customer_id": plg})


async def _daftar(klien, h, **q):
    r = await klien.get("/api/special-orders", headers=h, params=q)
    assert r.status_code == 200, r.text
    return r.json()


async def test_jumlah_di_saringan_sama_dengan_isi_daftar(klien, kepala_admin, pesanan):
    plg, ods = pesanan
    semua = await _daftar(klien, kepala_admin, customer_id=plg)
    jumlah = {k: v["count"] for k, v in semua["by_status"].items()}
    assert jumlah == {"in_production": 1, "ready": 1, "partially_shipped": 3, "shipped": 1, "cancelled": 1, "confirmed": 1}
    for kode, n in jumlah.items():
        d = await _daftar(klien, kepala_admin, customer_id=plg, status=kode)
        assert len(d["items"]) == n, kode
        assert {k: v["count"] for k, v in d["by_status"].items()} == jumlah   # angka pilihan lain tidak ikut tersaring
    sebagian = await _daftar(klien, kepala_admin, customer_id=plg, status="partially_shipped")
    assert {o["id"] for o in sebagian["items"]} == {o["id"] for o in ods[:6] if o.get("shipping_progress")}
    # Saringan label (Redesign) ikut dihitung: dulu angkanya tetap angka semua label.
    red = await _daftar(klien, kepala_admin, customer_id=plg, origin="redesign")
    assert {k: v["count"] for k, v in red["by_status"].items()} == {"in_production": 1} and len(red["items"]) == 1


async def _unduh(klien, h, nomor, *syarat):
    r = await klien.post("/api/export-center/preview", headers=h, json={
        "dataset": "special_orders", "columns": ["number", "status"],
        "filter": {"op": "and", "items": [{"field": "number", "cmp": "in", "value": nomor}, *syarat]}})
    assert r.status_code == 200, r.text
    return {x["number"]: x["status"] for x in r.json()["rows"]}


async def test_unduhan_menulis_dan_menyaring_dikirim_sebagian(klien, kepala_admin, pesanan):
    _, ods = pesanan
    nomor = [o["number"] for o in ods]
    isi = await _unduh(klien, kepala_admin, nomor)
    assert [isi[n] for n in nomor] == ["Dalam produksi", "Dikirim sebagian", "Siap", "Dikirim sebagian", "Dikirim sebagian", "Dikirim",
                                       "Dibatalkan", "Terkonfirmasi"]
    for nilai in ("Dikirim sebagian", "partially_shipped"):
        assert len(await _unduh(klien, kepala_admin, nomor, {"field": "status", "cmp": "eq", "value": nilai})) == 3
    assert list(await _unduh(klien, kepala_admin, nomor, {"field": "status", "cmp": "eq", "value": "Siap"})) == [nomor[2]]


async def test_cetakan_menulis_dikirim_sebagian_dan_sisanya(klien, kepala_admin, pesanan):
    _, ods = pesanan
    async def cetak(od):
        r = await klien.get(f"/api/pdf/render/special_order/{od['id']}", headers=kepala_admin, params={"format": "html"})
        assert r.status_code == 200, r.text
        return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", r.text)).replace("\u00a0", " "))
    teks = await cetak(ods[3])
    assert "Dikirim sebagian" in teks and "96 dari 109,36 yard" in teks and "13,36 yard" in teks
    siap = await cetak(ods[2])
    assert "Siap" in siap and "Dikirim sebagian" not in siap


async def test_label_layar_dan_server_sama():
    """Layar memakai peta labelnya sendiri; tulisan untuk keadaan yang sama tidak boleh berbeda dari unduhan/cetakan."""
    from pathlib import Path
    from services import special_order_status as sos
    teks = (Path(__file__).parents[2] / "frontend/src/features/sales/SpecialOrderShared.jsx").read_text(encoding="utf-8")
    for kode in ("draft", "pending_approval", "in_production", "ready", "partially_shipped", "shipped", "done", "cancelled"):
        m = re.search(rf"\b{kode}:\s*\{{ cls: \"[^\"]+\",\s*label: \"([^\"]+)\"", teks)
        assert m and m.group(1).lower() == sos.label({"status": kode}).lower(), kode
