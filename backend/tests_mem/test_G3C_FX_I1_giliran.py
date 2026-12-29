"""G3 tinjauan akhir I-1 (+ M-9) — baris "Giliran saya" Meja Saya tidak lagi menulis total SO di teks.

Bukti tinjauan (probe `test_probe_giliran.py`): `notify_turn` ASLI untuk SO → baris "Giliran saya" `subtitle = "Toko GL ·
Rp 7.773.119 · tahap: …"`, padahal header `X-KN-Nominal-Hidden: harga_jual` mengaku tersamar. Antrean ini antrean JUMLAH
(nilai = item), sehingga redaktor melewatinya seluruhnya — termasuk teksnya.

Kini: antrean jumlah/qty tetap tidak disentuh ANGKANYA, tetapi teks baris (judul/subjudul) disamarkan menurut kelompok
per `ref_type` (`nominal_registry.ANTREAN_TEKS_PER_REF`: SO/retur jual = harga jual, PO/retur beli = harga beli);
`ref_type` tak dikenal = gagal-tertutup. Header hanya menyebut kelompok yang benar-benar disamarkan.
"""
from __future__ import annotations

import re
import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
RP_ANGKA = re.compile(r"Rp\s?-?\d")


async def _peran_tanpa_harga(klien, kepala_admin, label: str) -> str:
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": label, "base_role": "sales_admin", "description": "uji I-1"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    role = (await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)).json()
    perms = {k: list(v) for k, v in role["permissions"].items()}
    perms["nominal"] = [a for a in perms.get("nominal", []) if a != "harga_jual"]
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"permissions": perms, "expected_version": role.get("version")})
    assert r.status_code == 200, r.text
    return rid


async def _giliran_so(db, u: dict, harga: bool = False) -> dict:
    from services import turn_notification_service as tns
    sid = f"so_fxi1_{uuid.uuid4().hex[:6]}"
    doc = {"id": sid, "number": f"SO-FXI1-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_name": "Toko GL",
           "status": "approved", "grand_total": 7773119.0, "created_by_id": u["id"], "sales_id": u["id"],
           "created_at": "2026-11-30T00:00:00+00:00", "updated_at": "2026-11-30T00:00:00+00:00"}
    await db.sales_orders.insert_one(dict(doc))
    dibuat = await tns.notify_turn("sales_orders", doc)   # pembangun notifikasi ASLI ("Konfirmasi pesanan", pemilik)
    assert dibuat >= 1
    n = await db.notifications.find_one({"recipient_user": u["id"], "action_id": f"sales_orders:{sid}"}, {"_id": 0})
    if not harga:
        # G3-A — kabar kini disamarkan per penerima sebelum disimpan. Yang diuji di sini penyamaran di LAYAR untuk kabar yang
        # tersimpan sebelum aturan itu, jadi isinya dikembalikan ke bentuk lama.
        assert n and "Rp ••••" in n["body"] and "7.773.119" not in n["body"], n
        n["body"] = n["body"].replace("Rp ••••", "Rp 7.773.119")
        await db.notifications.update_one({"id": n["id"]}, {"$set": {"body": n["body"]}})
    assert n and "7.773.119" in n["body"], "data uji: notifikasi giliran memang memuat total SO"
    return doc


async def _baris(klien, h, ref_id: str):
    r = await klien.get("/api/desks/me", headers=h)
    assert r.status_code == 200, r.text
    q = next(x for x in r.json()["queues"] if x["id"] == "giliran_saya")
    return r, q, [x for x in q["rows"] if x.get("ref_id") == ref_id]


async def test_G3C_FX_I1_U1_giliran_so_teks_tersamar(klien, db, kepala_admin, akun, sesi):
    u = await akun(await _peran_tanpa_harga(klien, kepala_admin, "AS tanpa harga I1 U1"), entitas=(KSC,))
    so = await _giliran_so(db, u)
    r, q, rows = await _baris(klien, await sesi(u, entitas=KSC), so["id"])
    assert len(rows) == 1, q["rows"]
    row = rows[0]
    assert not RP_ANGKA.search(row["subtitle"]) and "Rp ••••" in row["subtitle"], row["subtitle"]
    assert "Toko GL" in row["subtitle"] and "tahap:" in row["subtitle"]          # pihak & tahap tetap terbaca
    assert row["number"] == so["number"] and so["number"] in row["title"]
    assert "7773119" not in r.text and "7.773.119" not in r.text
    assert q["value_kind"] == "count" and isinstance(q["count"], int) and "value_masked" not in q   # angka = jumlah
    assert "harga_jual" in (r.headers.get("x-kn-nominal-hidden") or "").split(",")


async def test_G3C_FX_I1_U2_pemegang_harga_utuh(klien, db, kepala_admin, akun, sesi):
    u = await akun("sales_admin", entitas=(KSC,))
    so = await _giliran_so(db, u, harga=True)
    _r, _q, rows = await _baris(klien, await sesi(u, entitas=KSC), so["id"])
    assert len(rows) == 1 and "Rp 7.773.119" in rows[0]["subtitle"]


async def test_G3C_FX_I1_U3_kelompok_per_jenis_dan_gagal_tertutup(klien, db, kepala_admin, akun, sesi):
    """PO (harga beli, kelompok `rencana`) tetap terbaca; jenis tak dikenal disamarkan (gagal-tertutup)."""
    u = await akun(await _peran_tanpa_harga(klien, kepala_admin, "AS tanpa harga I1 U3"), entitas=(KSC,))
    base = {"recipient_user": u["id"], "type": "turn", "read": False, "severity": "info", "link": "",
            "entity_id": KSC, "created_at": "2026-11-30T00:00:00+00:00", "action_type": "turn"}
    po, liar = f"po_fxi1_{uuid.uuid4().hex[:6]}", f"zz_fxi1_{uuid.uuid4().hex[:6]}"
    await db.notifications.insert_many([
        {**base, "id": f"ntf_{po}", "title": "Giliran Anda — PO: PO-FX-1", "body": "Pemasok A · Rp 5.123.457 · tahap: x",
         "ref": f"turn:purchase_orders:{po}:pending", "action_id": f"purchase_orders:{po}"},
        {**base, "id": f"ntf_{liar}", "title": "Giliran Anda — Liar: ZZ-1", "body": "Pihak · Rp 4.321.987 · tahap: y",
         "ref": f"turn:zz_docs:{liar}:baru", "action_id": f"zz_docs:{liar}"}])
    h = await sesi(u, entitas=KSC)
    _r, _q, rows_po = await _baris(klien, h, po)
    assert rows_po and "Rp 5.123.457" in rows_po[0]["subtitle"]                  # harga beli = rencana (G9-A)
    _r, _q, rows_liar = await _baris(klien, h, liar)
    assert rows_liar and "4.321.987" not in rows_liar[0]["subtitle"] and "Rp ••••" in rows_liar[0]["subtitle"]


def test_G3C_FX_I1_U4_registri_teks_per_ref_konsisten():
    import nominal_registry as nr
    for (meja, qid), peta in nr.ANTREAN_TEKS_PER_REF.items():
        assert (meja, qid) in nr.ANTREAN, (meja, qid)
        for kel in peta.values():
            assert set(kel) <= set(nr.KELOMPOK), (meja, qid, kel)
    from services import turn_notification_service as tns
    peta = nr.ANTREAN_TEKS_PER_REF[("me", "giliran_saya")]
    for coll in tns.TURN_MAP:                                   # setiap koleksi giliran terklasifikasi (ref_type = tunggal)
        assert coll.rstrip("s") in peta, coll
    # giliran tidak boleh ikut SUMBER pemberian awal (pintunya SELALU → semua peran akan "melihat" harga jual)
    assert nr.ANTREAN[("me", "giliran_saya")] is None
