"""Pembantu uji HTTP: koreksi pesanan lewat pintunya, "Ubah pesanan" (`POST /sales-orders/{id}/changes`).

Isiannya bentuk ringkas per barang yang dulu dikirim ke `/amendments` (ditutup PP-02):
`{doc_id, reason_code, changes: [{product_id, field, to}], order_discount_percent, note}`.
"""
from typing import Any, Dict


def isi_perubahan(lama: Dict[str, Any]) -> Dict[str, Any]:
    baris: Dict[str, Dict[str, Any]] = {}
    diskon = lama.get("order_discount_percent")
    for c in lama.get("changes") or []:
        if c.get("field") == "order_discount_percent":
            diskon = c.get("to")
        else:
            baris.setdefault(c.get("product_id") or "", {"product_id": c.get("product_id") or ""})[c.get("field")] = c.get("to")
    return {"lines": list(baris.values()), **({"order_discount_percent": diskon} if diskon is not None else {}),
            **{k: lama[k] for k in ("reason_code", "note") if lama.get(k)}}


def koreksi(post, base: str, json: Dict[str, Any], *, aksi: str = "changes", **kw):
    """`post` = `requests.post` atau `sesi.post`; `base` sudah memuat `/api`. `aksi="change-preview"` = dampaknya saja, tanpa menulis."""
    return post(f"{base}/sales-orders/{json.get('doc_id')}/{aksi}", json=isi_perubahan(json), **kw)
