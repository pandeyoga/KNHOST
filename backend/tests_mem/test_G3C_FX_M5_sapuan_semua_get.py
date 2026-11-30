"""G3 tinjauan akhir M-5 — sapuan SEMUA rute GET `/api` (terdaftar di registri maupun tidak) untuk "Admin Sales tanpa harga".

T6 U6 hanya menilai jalur terdaftar, hanya angka di kunci bernama uang, dan mengeluarkan antrean jumlah/qty — tiga kelas
kebocoran tinjauan akhir (C-1 cetak lama, I-1 teks giliran, I-2 jalur terlewat) mustahil tertangkap. Sapuan ini (bentuk
probe tinjauan `test_probe_sapuan_semua_get.py`) memanggil setiap rute GET yang menjawab 200 dan mencari angka SO uji
MENTAH maupun BERFORMAT ("7.773.119", juga di teks "Rp …" dan di antrean jumlah), di JSON, HTML, dan teks.

Daftar boleh (`BOLEH`) wajib beralasan dan menyebut paket penyelesaiannya. Rute baru yang membocorkan angka SO uji
memerahkan uji ini (ratchet).
"""
from __future__ import annotations

import asyncio
import json
import re
import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
#: Angka SO uji yang tidak mungkin muncul kebetulan (total, DPP, harga satuan, PPN, bayar, retur) — mentah & berformat.
TOK = ("7773119", "7.773.119", "7,773,119", "7002809", "7.002.809", "111043", "111.043", "770310", "770.310",
       "3331117", "3.331.117")
#: Rute yang tidak disapu: berkas biner/unduhan/aliran (bukan bacaan layar), cetak registri (diuji G3-C T7/T12).
LEWATI = ("export", "download", "stream", ".xlsx", ".csv", "/sse", "backup", "/pdf/render", "/file", "attachment",
          "image", "/logo", "photo", ".pdf")
#: Kebocoran yang diketahui & DITUNDA (alasan + paket). Menambah butir = keputusan tertulis.
BOLEH = {
    "/api/notifications": "M-6 — lonceng notifikasi memuat teks Rupiah giliran; ditunda G9-A (keputusan M42 b).",
}
#: Isian parameter jalur → nilai uji; parameter lain = id SO uji.
QUERY = {"/api/documents/preview/{order_id}": "document_type=invoice",
         "/api/documents/trace/{doc_type}/{doc_id}/print": "format=html"}


async def _peran_tanpa_harga(klien, kepala_admin) -> str:
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "AS tanpa harga sapuan M5", "base_role": "sales_admin", "description": "uji M-5"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    role = (await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)).json()
    perms = {k: list(v) for k, v in role["permissions"].items()}
    perms["nominal"] = [a for a in perms.get("nominal", []) if a != "harga_jual"]
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"permissions": perms, "expected_version": role.get("version")})
    assert r.status_code == 200, r.text
    return rid


async def test_G3C_FX_M5_sapuan_semua_get_tanpa_angka_so(klien, db, kepala_admin, akun, sesi):
    import server
    from services import turn_notification_service as tns
    cust = await db.customers.find_one({"entity_id": KSC}, {"_id": 0}) or {}
    cid = cust.get("id") or "cus_fxm5"
    sid = f"so_fxm5_{uuid.uuid4().hex[:6]}"
    rid_ret = f"sr_fxm5_{uuid.uuid4().hex[:6]}"
    u = await akun(await _peran_tanpa_harga(klien, kepala_admin), entitas=(KSC,))
    so = {"id": sid, "number": f"SO-FXM5-{uuid.uuid4().hex[:4]}", "entity_id": KSC, "customer_id": cid,
          "customer_name": cust.get("name") or "Toko Sapuan", "customer_city": "Solo", "status": "approved",
          "order_type": "regular", "payment_status": "partial", "grand_total": 7773119.0, "total_amount": 7002809.0,
          "dpp": 7002809.0, "ppn_rate": 11, "ppn_amount": 770310.0, "paid_total": 3331117.0,
          "created_at": "2026-11-29T05:00:00+00:00", "updated_at": "2026-11-29T05:00:00+00:00",
          "sales_name": "Sales Uji", "created_by": "sales@kainnusantara.id", "created_by_id": u["id"], "sales_id": u["id"],
          "items": [{"product_id": "p_fxm5", "product_name": "Kain Sapuan", "sku": "M5-1", "quantity": 63,
                     "unit": "yard", "price": 111043.0, "line_total": 7002809.0, "subtotal": 7002809.0}],
          "payments": [{"amount": 3331117.0, "method": "transfer"}],
          "refs": [{"rel": "child", "doc_type": "sales_return", "doc_id": rid_ret}],
          "pending_approvals": [{"id": "pa_fxm5", "type": "nilai", "status": "pending", "amount": 7773119.0,
                                 "reason": "Nilai order Rp 7.773.119 memerlukan persetujuan.",
                                 "requested_at": "2026-11-29T05:00:00+00:00"}]}
    await db.sales_orders.insert_one(dict(so))
    await db.sales_returns.insert_one({"id": rid_ret, "number": "RJ-FXM5-1", "order_id": sid,
                                       "order_number": so["number"], "entity_id": KSC, "customer_id": cid,
                                       "customer_name": so["customer_name"], "status": "pending",
                                       "total_refund": 3331117.0, "total_amount": 3331117.0,
                                       "credit_note_amount": 3331117.0, "created_at": "2026-11-29T05:00:00+00:00",
                                       "created_by": "sales@kainnusantara.id",
                                       "items": [{"product_id": "p_fxm5", "quantity_returned": 30, "price": 111043.0}],
                                       "refs": [{"rel": "parent", "doc_type": "sales_order", "doc_id": sid}]})
    # giliran ASLI (pemilik pesanan = pengguna uji) → baris "Giliran saya" + lonceng (SO berstatus "approved": baris
    # giliran hanya tampil selama dokumennya masih di tahap itu)
    assert await tns.notify_turn("sales_orders", so) >= 1
    h = await sesi(u, entitas=KSC)

    bocor, diuji, seen = {}, 0, set()
    for rt in server.app.routes:
        path = getattr(rt, "path", "")
        if not path.startswith("/api/") or "GET" not in (getattr(rt, "methods", None) or set()):
            continue
        if any(x in path for x in LEWATI):
            continue
        url = re.sub(r"\{customer_id\}|\{cid\}|\{party_id\}", cid, path)
        url = re.sub(r"\{return_id\}", rid_ret, url)
        url = re.sub(r"\{doc_type\}", "sales_order", url)
        url = re.sub(r"\{[^}]+\}", sid, url)
        if path in QUERY:
            url = f"{url}?{QUERY[path]}"
        if url in seen:
            continue
        seen.add(url)
        try:
            resp = await asyncio.wait_for(klien.get(url, headers=h), timeout=15)
        except Exception:  # noqa: BLE001 — rute yang macet/galat bukan bocor nominal
            continue
        ctype = resp.headers.get("content-type", "")
        if resp.status_code != 200 or not any(t in ctype for t in ("json", "html", "text")):
            continue
        diuji += 1
        found = [t for t in TOK if t in resp.text]
        if found and path not in BOLEH:
            bocor[url] = found
    assert diuji >= 250, f"terlalu sedikit rute GET yang terbuka untuk peran uji ({diuji})"
    assert not bocor, json.dumps(bocor, ensure_ascii=False, indent=1)
