"""Pembantu uji HTTP: QC barang retur lewat SPK Inspeksi, satu-satunya pintunya (`/sales-returns/{id}/inspect/start|complete` ditutup
PP-02). SPK-nya lahir sendiri saat retur disetujui.

    mulai(kirim, api, basis_data, retur_id, headers=h)             tugaskan, lalu isi hasil tiap baris → retur "Sedang diperiksa QC"
    selesai(kirim, api, basis_data, retur_id, headers=h)           tutup SPK dengan keputusan terima → retur "Diinspeksi"

`kirim` = `requests` atau sesi; `api` sudah memuat `/api`. Keduanya mengembalikan jawaban langkah terakhir, atau langkah yang ditolak.
"""
from typing import Any, Dict


def _spk(basis_data, retur_id: str) -> Dict[str, Any]:
    spk = basis_data.inspections.find_one({"kind": "return_customer", "ref_doc_id": retur_id}, {"_id": 0})
    assert spk, f"SPK QC retur {retur_id} belum ada"
    return spk


def mulai(kirim, api: str, basis_data, retur_id: str, *, headers=None, grade: str = "A", condition: str = "ok", hasil=None, timeout=90):
    """`hasil` = isian tambahan untuk tiap baris (mis. `{"actual_qty": 1}`)."""
    spk = _spk(basis_data, retur_id); url = f"{api}/inspections/{spk['id']}"
    if spk["status"] == "draft":
        petugas = basis_data.users.find_one({"email": "qc@kainnusantara.id"}) or basis_data.users.find_one({"email": "admin@kainnusantara.id"})
        admin = {**(headers or {})}
        r = kirim.post(f"{url}/assign", headers=admin, json={"assigned_to": petugas["id"], "bagian": "QC"}, timeout=timeout)
        if r.status_code == 403:   # pemeriksanya sendiri tidak boleh menugaskan: ambil SPK-nya
            r = kirim.post(f"{url}/ambil", headers=headers, json={}, timeout=timeout)
        if r.status_code != 200:
            return r
    for ln in spk["lines"]:
        r = kirim.post(f"{url}/lines/{ln['id']}/inspect", headers=headers, timeout=timeout,
                       json={"part": "qc", "defects": [], "grade": grade, "condition": condition, "remark": "uji QC retur", **(hasil or {})})
        if r.status_code != 200:
            return r
    return r


def selesai(kirim, api: str, basis_data, retur_id: str, *, headers=None, timeout=90):
    return kirim.post(f"{api}/inspections/{_spk(basis_data, retur_id)['id']}/finish", headers=headers, timeout=timeout,
                      json={"decision": "terima", "remark": "uji QC retur selesai"})
