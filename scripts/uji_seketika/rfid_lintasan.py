"""DS-T19 — lintasan gate U300 V2 lewat jalur READER sungguhan (X-Device-Key), untuk uji "data seketika" RFID.

Hanya pustaka standar (jalan di image uji kn-uji-pw:1 maupun kontainer backend). Pembangun envelope = modul murni
`backend/services/rfid_v2_envelope.py` (sama dengan `scripts/rfid_v2_simulate.py` mode `device`). Perangkat & kuncinya
dibuat `rfid_data_uji.py siapkan` (berkas data JSON). Keluaran satu baris JSON; `t_close_ms` = jam epoch (ms) saat jawaban
close diterima — jam yang sama dengan peramban uji bila dijalankan di kontainer yang sama.

    python3 rfid_lintasan.py --data <json> --api http://kn-dev-backend-1:8001/api telemetri
    python3 rfid_lintasan.py --data <json> --api ... lintasan --skenario empty
    python3 rfid_lintasan.py --data <json> --api ... lintasan --skenario reversed_with_rolls --extra-epc E2FF…
"""
import argparse
import importlib.util
import json
import secrets
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

ENVELOPE = Path(__file__).resolve().parents[2] / "backend/services/rfid_v2_envelope.py"


def muat_envelope():
    spec = importlib.util.spec_from_file_location("rfid_v2_envelope", ENVELOPE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ENV = muat_envelope()


def panggil(method, url, body=None, headers=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.status, json.loads(res.read() or b"null")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"null")
        except ValueError:
            return exc.code, None


def ms() -> int:
    return int(time.time() * 1000)


def epc_asing() -> str:
    """EPC sintetis tak dikenal (bukan tag mana pun) — penanda awal E2FF."""
    return "E2FF" + secrets.token_hex(10).upper()


def telemetri(api: str, dev: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    body = {"event_id": uuid.uuid4().hex, "captured_at": now, "config_version": dev["versi"], "app_build": "uji-ds-t19",
            "sdk_version": "20251103", "radio_state": "ready", "printer_state": "not_applicable",
            "erp_transport": "online", "pending_event_count": 0, "pending_bytes": 0, "oldest_pending_at": None,
            "free_storage_bytes": 1000000000, "uptime_seconds": 60, "time_quality": "synced", "last_error": None}
    st, res = panggil("POST", f"{api}/rfid/v2/device/telemetry", body, {"X-Device-Key": dev["key"]})
    return {"status": st, "body": res if st != 200 else None, "t_ms": ms()}


def lintasan(api: str, dev: dict, skenario: str, doc_epcs=(), extra_epcs=(), passage_id=None) -> dict:
    """Kirim batch event lalu close. Mengembalikan id lintasan lokal, verdict, dan jam (ms epoch) tiap tahap."""
    built = ENV.build_passage(scenario=skenario, gate_id=dev["gate"], config_version=dev["versi"],
                              hardware_profile_id=dev["hw"], direction=dev["arah"], antennas=dev["antena"],
                              doc_epcs=list(doc_epcs), extra_strong=list(extra_epcs), passage_id=passage_id)
    kunci = {"X-Device-Key": dev["key"]}
    out = {"local_passage_id": built["passage_id"], "skenario": skenario, "expected": built["expected"],
           "t_mulai_ms": ms(), "batch": []}
    for body in built["batches"]:
        st, res = panggil("POST", f"{api}/rfid/v2/events", body, kunci)
        out["batch"].append(st)
        if st != 200:
            out.update(galat=f"events {st}: {json.dumps(res)[:300]}")
            return out
    out["t_events_ms"] = ms()
    st, dec = panggil("POST", f"{api}/rfid/v2/passages/{built['passage_id']}/close", built["close"],
                      {**kunci, "Idempotency-Key": "close-" + built["passage_id"]})
    out["t_close_ms"] = ms()
    out["status_close"] = st
    if st != 200:
        out["galat"] = f"close {st}: {json.dumps(dec)[:300]}"
        return out
    out.update(verdict=dec.get("verdict"), decision_id=dec.get("decision_id"),
               reason_codes=dec.get("reason_codes"), sources=[s.get("source_id") for s in dec.get("sources") or []])
    return out


def main() -> int:
    p = argparse.ArgumentParser(description="Lintasan gate V2 lewat jalur reader (uji DS-T19)")
    p.add_argument("--data", required=True, help="berkas data dari rfid_data_uji.py siapkan")
    p.add_argument("--api", default="http://kn-dev-backend-1:8001/api")
    sub = p.add_subparsers(dest="aksi", required=True)
    sub.add_parser("telemetri")
    lin = sub.add_parser("lintasan")
    lin.add_argument("--skenario", required=True, choices=sorted(ENV.SCENARIOS))
    lin.add_argument("--doc-epc", action="append", default=[])
    lin.add_argument("--extra-epc", action="append", default=[])
    lin.add_argument("--epc-asing", action="store_true", help="tambah satu EPC sintetis tak dikenal (kuat)")
    a = p.parse_args()
    dev = json.loads(Path(a.data).read_text(encoding="utf-8"))["device"]
    if a.aksi == "telemetri":
        res = telemetri(a.api, dev)
    else:
        extra = list(a.extra_epc) + ([epc_asing()] if a.epc_asing else [])
        res = lintasan(a.api, dev, a.skenario, a.doc_epc, extra)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if not res.get("galat") and res.get("status", 200) == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
