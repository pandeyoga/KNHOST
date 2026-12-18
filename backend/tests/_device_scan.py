"""PRN-ERP I2 — pembantu uji: verifikasi CETAK hanya dicocokkan oleh bacaan PERANGKAT (`proof_epcs`); EPC yang
ditempel di layar (`/verify-sessions/{id}/scan`, sumber manual) hanya catatan. Uji yang butuh label "terverifikasi"
menyetor EPC lewat kanal perangkat sungguhan: fixed reader uji sementara (key ber-hash di DB) → `POST /rfid/ingest`
dengan `session_id` (jalur middleware gate/fixed reader lama; handheld C5 memakai `/api/handheld`).
"""
import hashlib
import uuid

import requests


def device_scan(api_root: str, db, session_id: str, epcs, warehouse_id: str = ""):
    """`api_root` berakhiran `/api`; `db` = database pymongo (sinkron). → respons `requests` dari /rfid/ingest."""
    sess = db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0, "warehouse_id": 1}) or {}
    tag = uuid.uuid4().hex[:10]
    key, did = f"dk_TEST_DEVSCAN_{tag}", f"rdev_TEST_DEVSCAN_{tag}"
    db.rfid_devices.insert_one({"id": did, "code": f"DEVSCAN-{tag}", "name": f"Reader uji {tag}", "type": "fixed_reader",
                                "warehouse_id": warehouse_id or sess.get("warehouse_id") or "", "enabled": True,
                                "status": "offline", "test_device": True,
                                "api_key_hash": hashlib.sha256(key.encode()).hexdigest()})
    try:
        return requests.post(f"{api_root.rstrip('/')}/rfid/ingest", headers={"X-Device-Key": key},
                             json={"session_id": session_id, "epcs": list(epcs)}, timeout=90)
    finally:
        db.rfid_devices.delete_one({"id": did})
