"""Konfigurasi connector (JSON). Device key TIDAK ditulis di berkas konfigurasi bila bisa: pakai variabel lingkungan
(`device_key_env`) atau berkas kunci terlindung ACL (`device_key_file`). `device_key` langsung hanya untuk uji.

Galat konfigurasi SATU printer (key kosong, host/port/mode salah) tidak menghentikan printer lain: printer itu
dilewati dan galatnya dicatat di `printer_errors` (K13). Hanya galat tingkat connector (berkas tidak terbaca,
`erp_url` salah, tidak ada satu pun printer yang valid) yang fatal.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import urllib.parse
from dataclasses import dataclass, field
from typing import List, Optional

_NAME = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
STATUS_MODES = ("hs", "none")
# http:// hanya untuk lab: mesin sendiri atau IP LAN privat (RFC1918). Produksi wajib https:// (K12).
_LAB_NETS = [ipaddress.ip_network(n) for n in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                                               "::1/128")]


@dataclass
class PrinterConfig:
    name: str
    host: str
    port: int = 9100
    device_key: str = field(default="", repr=False)
    connect_timeout_s: float = 3.0
    io_timeout_s: float = 5.0
    # "hs" = tanya ~HS/~HQES (format Zebra) sebelum & selama cetak; "none" = tanpa pertanyaan status: kirim label,
    # tunggu `settle_s`, chip hanya terkonfirmasi bila balasan ^HV cocok (K-F). Bawaan "hs".
    status_mode: str = "hs"
    settle_s: float = 4.0
    # P10: printer tidak siap lebih lama dari ini dan belum ada label job itu yang dimulai → klaim dilepas
    not_ready_release_s: float = 300.0
    # I3: mode none — label RFID berturut tanpa balasan APA PUN dari printer sebelum pengiriman dihentikan
    none_max_silent: int = 2
    # 0.2.2 (B1) — jeda baca balasan per iterasi saat menunggu hasil label (mode hs) dan baca penutup sesudah selesai.
    # Syarat selesai tidak berubah (pernah sibuk lalu siap DAN ^HV cocok); ini hanya seberapa cepat selesai terlihat.
    # Perilaku lama: 0.4 / 0.3.
    outcome_poll_s: float = 0.12
    outcome_tail_s: float = 0.1
    # 0.2.2 (B5) — label sebelumnya di job yang sama selesai dengan printer terlihat siap ≤ sekian dtk lalu → cek status
    # di awal langkah dilewati (cek ~HS sebelum kirim di print_item TETAP). 0 = selalu cek (perilaku lama).
    ready_reuse_s: float = 5.0
    # 0.2.2 — telemetri "printer siap" yang terlihat saat menunggu label tidak dikirim di jalur kritis (ditunda ke
    # telemetri berikut: saat label berikutnya mulai dicetak, atau saat job selesai/antrean kosong). Status tidak siap
    # (jeda, kertas habis, dst.) tetap dikirim segera. false = kirim segera (perilaku lama).
    telemetry_defer_ready: bool = True

    def masked_key(self) -> str:
        return ("…" + self.device_key[-4:]) if self.device_key else "(kosong)"


@dataclass
class ConnectorConfig:
    erp_url: str
    data_dir: str
    printers: List[PrinterConfig]
    verify_tls: bool = True
    http_timeout_s: float = 15.0
    log_level: str = "INFO"
    poll_interval_s: Optional[float] = None    # None = ikut kebijakan ERP
    telemetry_interval_s: Optional[float] = None
    # 0.2.2 (B3) — satu koneksi HTTP(S) tahan-lama ke ERP. false = koneksi baru tiap panggilan (perilaku lama). Bila
    # proksi sistem berlaku untuk alamat ERP, jalur lama (urllib) dipakai otomatis.
    http_keepalive: bool = True
    # 0.2.2 (B4) — `start` ERP untuk sekian label sekaligus dalam satu job label baru (`kind` rfid_tag); job cetak
    # ulang / ganti tag yang dikenali tetap per label. 1 = per label (perilaku lama). Bawaan 3 (keputusan tinjauan P3).
    start_batch: int = 3
    # 0.2.2 (B2) — hasil label dikirim DI ANTARA label bila tertunda ≥ N label atau hasil tertua sudah menunggu ≥ T dtk
    # (selalu: job selesai/berhenti, printer tidak siap, antrean kosong, connector berhenti). TIDAK PERNAH di dalam
    # penantian hasil label. N=1 = tiap label (perilaku lama); T=0 = tanpa aturan waktu.
    report_every_labels: int = 10
    report_every_s: float = 3.0
    # 0.2.2 (tinjauan P1) — batas waktu total lapor hasil di antara label (label berikutnya tertahan paling lama
    # sekian dtk bila ERP lambat; hasil tetap di ledger dan dikirim lain kali). Lapor saat job selesai/antrean kosong/
    # berhenti memakai http_timeout_s.
    report_timeout_s: float = 2.0
    printer_errors: List[str] = field(default_factory=list)   # printer yang dilewati (K13)


class ConfigError(ValueError):
    pass


def _read_key(p: dict, base_dir: str) -> str:
    if p.get("device_key_env"):
        v = os.environ.get(p["device_key_env"], "")
        if not v.strip():
            raise ConfigError(f"variabel lingkungan {p['device_key_env']} kosong")
        return v.strip()
    if p.get("device_key_file"):
        path = p["device_key_file"]
        if not os.path.isabs(path):
            path = os.path.join(base_dir, path)
        try:
            with open(path, encoding="utf-8") as fh:
                v = fh.read().strip()
        except OSError as e:
            raise ConfigError(f"berkas kunci tidak terbaca ({e})")
        if not v:
            raise ConfigError(f"berkas kunci {path} kosong")
        return v
    if p.get("device_key"):
        return str(p["device_key"]).strip()
    raise ConfigError("device_key_env / device_key_file wajib diisi")


def check_erp_url(url: str) -> str:
    """K12 — `http://` ke domain produksi dialihkan Caddy (308) dan semua POST gagal. Tolak kecuali lab."""
    url = str(url or "").strip().rstrip("/")
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ConfigError("erp_url wajib (mis. https://erp.contoh.id/api)")
    if parts.scheme == "http":
        host = parts.hostname.lower()
        lab = host == "localhost"
        if not lab:
            try:
                ip = ipaddress.ip_address(host)
                lab = any(ip in n for n in _LAB_NETS)
            except ValueError:
                lab = False
        if not lab:
            raise ConfigError(f"erp_url {url} memakai http:// — hanya boleh untuk lab (localhost, 127.0.0.1, IP LAN "
                              "10.x / 172.16–31.x / 192.168.x). ERP produksi wajib https://")
    if not url.endswith("/api"):
        url = url + "/api"
    return url


def _num(p: dict, key: str, default: float, lo: float, hi: float) -> float:
    raw = p.get(key)
    if raw is None or raw == "":
        return default
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise ConfigError(f"{key} harus angka")
    if not lo <= v <= hi:
        raise ConfigError(f"{key} di luar rentang {lo:g}–{hi:g}")
    return v


def _bool(p: dict, key: str, default: bool) -> bool:
    raw = p.get(key)
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        return raw
    if str(raw).strip().lower() in ("1", "true", "ya", "yes", "on"):
        return True
    if str(raw).strip().lower() in ("0", "false", "tidak", "no", "off"):
        return False
    raise ConfigError(f"{key} harus true/false")


def _printer(p: dict, name: str, base_dir: str, need_key: bool = True) -> PrinterConfig:
    if not p.get("host"):
        raise ConfigError("host (IP printer) wajib")
    try:
        port = int(p.get("port") or 9100)
    except (TypeError, ValueError):
        raise ConfigError("port tidak valid")
    if not 1 <= port <= 65535:
        raise ConfigError("port tidak valid")
    mode = str(p.get("status_mode") or "hs").strip().lower()
    if mode not in STATUS_MODES:
        raise ConfigError(f"status_mode {mode!r} tidak dikenal (pilih: hs / none)")
    try:
        key = _read_key(p, base_dir)
    except ConfigError:
        if need_key:
            raise
        key = ""                      # `ledger`/`probe` tidak memakai key
    return PrinterConfig(name=name, host=str(p["host"]), port=port, device_key=key,
                         connect_timeout_s=_num(p, "connect_timeout_s", 3.0, 0.2, 60),
                         io_timeout_s=_num(p, "io_timeout_s", 5.0, 0.2, 120),
                         status_mode=mode, settle_s=_num(p, "settle_s", 4.0, 0.5, 60),
                         not_ready_release_s=_num(p, "not_ready_release_s", 300.0, 30, 86400),
                         none_max_silent=int(_num(p, "none_max_silent", 2, 1, 50)),
                         outcome_poll_s=_num(p, "outcome_poll_s", 0.12, 0.02, 2.0),
                         outcome_tail_s=_num(p, "outcome_tail_s", 0.1, 0.0, 2.0),
                         ready_reuse_s=_num(p, "ready_reuse_s", 5.0, 0.0, 60.0),
                         telemetry_defer_ready=_bool(p, "telemetry_defer_ready", True))


def load(path: str, need_keys: bool = True) -> ConnectorConfig:
    try:
        with open(path, encoding="utf-8-sig") as fh:
            raw = json.load(fh)
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"Konfigurasi tidak terbaca: {e}")
    if not isinstance(raw, dict):
        raise ConfigError("Konfigurasi harus objek JSON")
    return from_dict(raw, os.path.dirname(os.path.abspath(path)), need_keys=need_keys)


def data_dir_of(raw: dict, base_dir: str) -> str:
    return str(raw.get("data_dir") or os.path.join(base_dir, "data"))


def from_dict(raw: dict, base_dir: str = ".", need_keys: bool = True) -> ConnectorConfig:
    url = check_erp_url(raw.get("erp_url") or "")
    printers: List[PrinterConfig] = []
    errors: List[str] = []
    names = set()
    entries = raw.get("printers") or []
    if not isinstance(entries, list) or not entries:
        raise ConfigError("Minimal satu printer di 'printers'")
    for n, p in enumerate(entries, 1):
        if not isinstance(p, dict):
            errors.append(f"printer #{n}: harus objek JSON")
            continue
        name = str(p.get("name") or "")
        if not _NAME.match(name):
            errors.append(f"printer #{n}: nama tidak valid {name!r} (huruf/angka . _ -, maks 40)")
            continue
        if name.lower() in names:   # dua printer satu folder ledger = berbahaya → yang kedua dilewati
            errors.append(f"printer {name}: nama ganda — printer kedua dilewati")
            continue
        names.add(name.lower())
        try:
            printers.append(_printer(p, name, base_dir, need_keys))
        except ConfigError as e:
            errors.append(f"printer {name}: {e}")
    if not printers:
        raise ConfigError("Tidak ada printer yang valid: " + "; ".join(errors))
    return ConnectorConfig(erp_url=url, data_dir=data_dir_of(raw, base_dir), printers=printers,
                           verify_tls=bool(raw.get("verify_tls", True)),
                           http_timeout_s=float(raw.get("http_timeout_s") or 15.0),
                           log_level=str(raw.get("log_level") or "INFO").upper(),
                           poll_interval_s=raw.get("poll_interval_s"),
                           telemetry_interval_s=raw.get("telemetry_interval_s"),
                           http_keepalive=_bool(raw, "http_keepalive", True),
                           start_batch=int(_num(raw, "start_batch", 3, 1, 200)),
                           report_every_labels=int(_num(raw, "report_every_labels", 10, 1, 200)),
                           report_every_s=_num(raw, "report_every_s", 3.0, 0.0, 3600.0),
                           report_timeout_s=_num(raw, "report_timeout_s", 2.0, 0.2, 60.0),
                           printer_errors=errors)
