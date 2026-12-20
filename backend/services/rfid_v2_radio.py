"""RFID-D (paket D, rancangan 20 Des 2026 disetujui pemilik) — form "Pengaturan reader" U300 tanpa JSON.

Alur: profil terbit → isian form (`form_of`) → isian baru → profil versi baru (`derive`; nama versi dibuat server) →
pemeriksaan lengkap TANPA menyimpan (`core.check_config` = kontrak + cermin agent `Config.java`) + aturan radio pemilik
(`review`) + perbedaan per bidang lama → baru (`diff`) → terbit lewat `core.publish_config` (jalur terbit yang sama
dengan unggah JSON) → baca-balik agent dari telemetry (`readback`). Unggah JSON teknisi dan "pulihkan versi" memakai
pratinjau dan pemeriksaan yang sama (`build`).

Aturan radio pemilik (20 Des 2026, "Bebas sampai 30 dBm dengan peringatan"):
* daya per port 0–30 dBm; batas daya konduksi profil (`radio.max_conducted_dbm`) dihitung server dari daya tertinggi
  (`derived_cap`) — agent dan ERP sama-sama menolak daya > batas profil; di atas 30 ditolak (`core.OWNER_MAX_DBM`).
* di atas batas aman bawaan 16 dBm (antena 12 dBi: ±400 mW EIRP ≈ 26 dBm − 12 dBi + 2 dB kabel, KEPUTUSAN_GATE_RFID §2)
  → peringatan dengan perkiraan EIRP = dBm + gain antena − rugi kabel; alasan ≥ 10 huruf WAJIB; audit lama → baru.
* region hanya dari tabel kode SDK; selain 63 (terbukti uji meja) → peringatan + alasan wajib; kode lain ditolak.
* cek sambungan antena `warn` / layanan UHF bawaan `warn` → alasan wajib.
* review A–D (M-5/M-6): perubahan terhadap versi aktif — pindah ke "reader menyetel radio" (`radio.apply`), ubah nilai
  pada profil hanya-memeriksa, photo-eye dimatikan / input atau keadaan aktif diganti, batas daya yang sengaja < 16
  dinaikkan → alasan wajib. Profil 0.4 tidak pernah diam-diam menjadi `apply: true`.
Agent TIDAK diubah (telemetry `platform_health.radio_setup` sudah membawa baca-balik per butir). Logika keputusan gate
tidak disentuh.
"""
import copy
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db import db
from services import rfid_v2_core as core
from services.rfid_v2_common import collection, digest, fail, now

OWNER_MAX_DBM = core.OWNER_MAX_DBM              # 30 — plafon pemilik (daya port & batas daya konduksi)
SAFE_CAP_DBM = core.DEFAULT_MAX_CONDUCTED_DBM   # 16 — batas aman bawaan agent (antena 12 dBi)
EIRP_HINT_DBM = 26                              # ±400 mW EIRP — petunjuk regulasi (KEPUTUSAN_GATE_RFID §2)
DEFAULT_GAIN_DBI = 12                           # antena gate 12 dBi (asumsi batas bawaan 16 dBm)
DEFAULT_CABLE_LOSS_DB = 2                       # rugi kabel yang diasumsikan batas bawaan (K-RFID-05 terbuka)
GAIN_RANGE = (0, 20)
LOSS_RANGE = (0, 20)
REASON_MIN = 10
REASON_MAX = 500
PORTS = ('1', '2', '3', '4')                    # U300: 4 port antena
DEFAULT_POSITION = {'1': 'atas', '2': 'kiri', '3': 'kanan'}
GEN2_FORM = {'query_session': (0, 3), 'query_target': (0, 1), 'start_q': (0, 15)}   # S0–S3 · A/B · Q awal 0–15
GPIS = ('GPI1', 'GPI2', 'GPI3', 'GPI4')
OUTPUTS = (('green_output', 1, False), ('yellow_output', 2, True), ('red_output', 3, False), ('buzzer_output', 4, True))
PROVEN_REGION = 63
# Tabel kode region SDK DeviceAPI 20251103: kode yang DIPETAKAN `setFrequencyMode` (bytecode AAR — 1, 2, 4, 8, 22, 50,
# 51, 52, 128; kode lain, termasuk 63, diteruskan apa adanya ke firmware). Hanya 63 (0x3F) yang terbukti 920–923 MHz di
# uji meja unit; pita kode lain menurut Javadoc SDK, tidak dibuktikan di unit, dan BUKAN pita Indonesia.
REGIONS = (
    {'code': 63, 'label': 'Indonesia 920–923 MHz (terbukti uji meja)', 'proven': True},
    {'code': 1, 'label': 'Kode SDK 0x01 — China 840–845 MHz', 'proven': False},
    {'code': 2, 'label': 'Kode SDK 0x02 — China 920–925 MHz', 'proven': False},
    {'code': 4, 'label': 'Kode SDK 0x04 — Eropa 865–868 MHz', 'proven': False},
    {'code': 8, 'label': 'Kode SDK 0x08 — Amerika (FCC) 902–928 MHz', 'proven': False},
    {'code': 22, 'label': 'Kode SDK 0x16 — Korea', 'proven': False},
    {'code': 50, 'label': 'Kode SDK 0x32 — Jepang', 'proven': False},
    {'code': 51, 'label': 'Kode SDK 0x33 — Afrika Selatan', 'proven': False},
    {'code': 52, 'label': 'Kode SDK 0x34', 'proven': False},
    {'code': 128, 'label': 'Kode SDK 0x80', 'proven': False},
)
REGION_BY_CODE = {r['code']: r for r in REGIONS}
CHECK_LABEL = {'block': 'Blokir (bawaan)', 'warn': 'Peringatan saja'}
BUILTIN_LABEL = {'block': 'Blokir (bawaan)', 'block_after_init': 'Blokir sesudah init', 'warn': 'Peringatan saja'}
SOURCE_LABEL = {'form': 'Form pengaturan', 'config': 'Unggah JSON (teknisi)', 'restore': 'Pemulihan versi lama',
                'gate_parameters': 'Parameter lintasan gate', 'profil_lab': 'Skrip lab (profil-lab)'}
APPLY_LABEL = {True: 'ya (menyetel lalu baca-balik)', False: 'tidak (hanya memeriksa)'}


def _d(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _num(value: Any, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return value


def _port_key(port: str) -> int:
    return int(port) if str(port).isdigit() else 99


def region_label(code: Any) -> str:
    info = REGION_BY_CODE.get(code)
    if info:
        return f"{info['label']} · kode {code}"
    return '—' if code is None else f'Kode {code} (tidak ada di tabel SDK)'


def eirp(dbm: Any, gain: float, loss: float) -> Optional[float]:
    """Perkiraan EIRP (dBm) = daya konduksi + gain antena − rugi kabel (satu desimal)."""
    if not core._whole(dbm):
        return None
    return round(dbm + gain - loss, 1)


def derived_cap(old_cap: int, dbms: List[int]) -> int:
    """Batas daya konduksi versi baru: daya tertinggi port aktif, tetapi tidak di bawah batas lama yang ≤ batas aman.
    Batas yang pernah dinaikkan di atas 16 TIDAK diwariskan (turun lagi bila daya diturunkan); batas lama yang sengaja
    lebih rendah dari 16 dipertahankan selama daya tidak melampauinya."""
    return max(min(old_cap, SAFE_CAP_DBM), max(dbms or [0]))


def limits() -> Dict[str, Any]:
    """Batas & daftar pilihan untuk layar (satu sumber dengan server)."""
    return {'owner_max_dbm': OWNER_MAX_DBM, 'safe_cap_dbm': SAFE_CAP_DBM, 'eirp_hint_dbm': EIRP_HINT_DBM,
            'default_gain_dbi': DEFAULT_GAIN_DBI, 'default_cable_loss_db': DEFAULT_CABLE_LOSS_DB,
            'gain_range': list(GAIN_RANGE), 'loss_range': list(LOSS_RANGE), 'reason_min': REASON_MIN,
            'regions': [dict(r) for r in REGIONS], 'proven_region': PROVEN_REGION, 'positions': list(core._POSITIONS),
            'gpis': list(GPIS), 'gen2': {k: list(v) for k, v in GEN2_FORM.items()}, 'ports': list(PORTS)}


# ---------------------------------------------------------------- profil → isian form

def form_of(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Isian form dari profil (defensif: profil ganjil tidak melempar). Nilai = yang dipakai agent bila kunci kosong."""
    cfg = _d(cfg)
    prm = _d(_d(cfg.get('hardware_profile')).get('parameters'))
    gates = cfg.get('logical_gates') if isinstance(cfg.get('logical_gates'), list) else []
    g = _d(gates[0]) if gates else {}
    ants = [a for a in (g.get('antenna_ids') or []) if isinstance(a, str)] if isinstance(g.get('antenna_ids'), list) else []
    radio = prm.get('radio') if isinstance(prm.get('radio'), dict) else None
    if radio is None:   # profil 0.4: expected_* (verifikasi saja, batas bawaan)
        region, power, cap_raw, gen2 = prm.get('expected_region_code'), _d(prm.get('expected_antenna_power_dbm')), None, {}
    else:
        region, power, cap_raw = radio.get('region_code'), _d(radio.get('antenna_power_dbm')), radio.get('max_conducted_dbm')
        gen2 = _d(radio.get('gen2'))
    pos = _d(prm.get('antenna_positions'))
    keys = sorted(set(PORTS) | set(ants) | {k for k in power if isinstance(k, str)}, key=_port_key)
    ports = [{'port': p, 'enabled': p in ants, 'dbm': power.get(p) if core._whole(power.get(p)) else None,
              'position': pos.get(p) if pos.get(p) in core._POSITIONS else DEFAULT_POSITION.get(p, 'lainnya')}
             for p in keys]
    tuning = _d(prm.get('agent_tuning'))
    builtin = _d(tuning.get('builtin_service'))
    est = _d(prm.get('rf_estimate'))
    sb, ind = _d(g.get('sensor_bindings')), _d(g.get('indicators'))
    active = sb.get('active_state')
    indicators = {'enabled': core._agent_true(ind.get('enabled'))}
    for key, default, optional in OUTPUTS:
        value = ind.get(key, default)
        indicators[key] = value if core._whole(value) else (0 if optional else default)
    check = tuning.get('antenna_connect_check') or 'block'
    action = builtin.get('action') or 'block'
    return {
        'supported': prm.get('agent_profile') == core.AGENT_PROFILE,
        'config_version': cfg.get('config_version'),
        'logical_gate_id': g.get('logical_gate_id'),
        'direction': g.get('direction'),
        'commissioned': prm.get('commissioned') is True,
        'radio_apply': bool(radio and core._agent_true(radio.get('apply'))),
        'legacy_04': radio is None,   # profil 0.4 (expected_*): agent hanya memeriksa, tidak menyetel
        'region_code': region if core._whole(region) else None,
        'ports': ports,
        'max_conducted_dbm': cap_raw if core._whole(cap_raw) else SAFE_CAP_DBM,
        'max_conducted_source': 'profil' if cap_raw is not None else 'bawaan',
        'antenna_gain_dbi': _num(est.get('antenna_gain_dbi'), DEFAULT_GAIN_DBI),
        'cable_loss_db': _num(est.get('cable_loss_db'), DEFAULT_CABLE_LOSS_DB),
        'antenna_connect_check': check if check in core._ANTENNA_CHECK else 'block',
        'builtin_action': action if action in core._BUILTIN_ACTIONS else 'block',
        'gen2': {k: gen2.get(k) if core._whole(gen2.get(k)) else None for k in GEN2_FORM},
        'gen2_other': {k: v for k, v in gen2.items() if k not in GEN2_FORM},
        'photo_eye': {'enabled': bool(sb.get('a') or sb.get('b')), 'a': sb.get('a') or 'GPI1', 'b': sb.get('b') or 'GPI2',
                      'active_state': active if core._whole(active) and active in (0, 1) else 1},
        'indicators': indicators,
    }


# ---------------------------------------------------------------- isian dari layar (ketat)

def _bad(field: str, message: str) -> None:
    fail(400, 'INVALID_RADIO_FORM', message, details={'field': field})


def _int_in(value: Any, lo: int, hi: int) -> bool:
    return core._whole(value) and lo <= value <= hi


def _number(value: Any, lo: float, hi: float, field: str, label: str, unit: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or not lo <= value <= hi:
        _bad(field, f'{label} wajib angka {lo}–{hi} {unit}.')
    return round(float(value), 1)


def parse_form(raw: Any) -> Dict[str, Any]:
    """Isian form dari layar → bentuk baku; galat 400 `INVALID_RADIO_FORM` menyebut bidang (bahasa sehari-hari)."""
    if not isinstance(raw, dict):
        _bad('form', 'Isian pengaturan reader wajib diisi.')
    rows = raw.get('ports')
    if not isinstance(rows, list) or not rows or len(rows) > 16:
        _bad('ports', 'Daftar port antena wajib diisi.')
    ports, seen = [], set()
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            _bad(f'ports.{i}', 'Baris port antena tidak valid.')
        port = row.get('port')
        if not isinstance(port, str) or not core._ANTENNA_ID.fullmatch(port) or port in seen:
            _bad(f'ports.{i}.port', 'Nomor port antena wajib 1–16 dan tidak kembar.')
        seen.add(port)
        enabled = row.get('enabled')
        if not isinstance(enabled, bool):
            _bad(f'ports.{port}.enabled', f'Port {port}: pilih aktif atau tidak.')
        dbm, position = row.get('dbm'), row.get('position')
        if enabled and not _int_in(dbm, 0, OWNER_MAX_DBM):
            _bad(f'ports.{port}.dbm', f'Port {port}: daya wajib bilangan bulat 0–{OWNER_MAX_DBM} dBm '
                 f'(di atas {OWNER_MAX_DBM} dBm tidak diizinkan).')
        if enabled and position not in core._POSITIONS:
            _bad(f'ports.{port}.position', f'Port {port}: pilih posisi antena (atas/kiri/kanan/lainnya).')
        ports.append({'port': port, 'enabled': enabled, 'dbm': dbm if enabled else None,
                      'position': position if enabled else None})
    if not any(p['enabled'] for p in ports):
        _bad('ports', 'Minimal satu port antena aktif.')
    ports.sort(key=lambda p: _port_key(p['port']))
    region = raw.get('region_code')
    if not core._whole(region):
        _bad('region_code', 'Pilih region dari daftar.')
    gain = _number(raw.get('antenna_gain_dbi'), *GAIN_RANGE, 'antenna_gain_dbi', 'Gain antena', 'dBi')
    loss = _number(raw.get('cable_loss_db'), *LOSS_RANGE, 'cable_loss_db', 'Rugi kabel', 'dB')
    check, action = raw.get('antenna_connect_check'), raw.get('builtin_action')
    if check not in core._ANTENNA_CHECK:
        _bad('antenna_connect_check', 'Cek sambungan antena wajib "blokir" atau "peringatan saja".')
    if action not in core._BUILTIN_ACTIONS:
        _bad('builtin_action', 'Layanan UHF bawaan wajib "blokir", "blokir sesudah init", atau "peringatan saja".')
    gen2_in = raw.get('gen2') if raw.get('gen2') is not None else {}
    if not isinstance(gen2_in, dict) or any(k not in GEN2_FORM for k in gen2_in):
        _bad('gen2', 'Isian Gen2 hanya session, target, dan Q awal.')
    gen2 = {}
    for key, (lo, hi) in GEN2_FORM.items():
        value = gen2_in.get(key)
        if value is not None and not _int_in(value, lo, hi):
            _bad(f'gen2.{key}', f'Gen2 {key}: bilangan bulat {lo}–{hi}, atau kosong (= bawaan alat, tidak disentuh).')
        gen2[key] = value
    pe = raw.get('photo_eye')
    if not isinstance(pe, dict) or not isinstance(pe.get('enabled'), bool):
        _bad('photo_eye', 'Pilih pakai photo-eye atau tidak.')
    photo = {'enabled': pe['enabled'], 'a': None, 'b': None, 'active_state': None}
    if pe['enabled']:
        if pe.get('a') not in GPIS or pe.get('b') not in GPIS or pe['a'] == pe['b']:
            _bad('photo_eye', 'Photo-eye: sensor A dan B wajib input berbeda GPI1–GPI4.')
        if not _int_in(pe.get('active_state'), 0, 1):
            _bad('photo_eye.active_state', 'Photo-eye: aktif saat 0 atau 1.')
        photo.update(a=pe['a'], b=pe['b'], active_state=pe['active_state'])
    ind_in = raw.get('indicators')
    if not isinstance(ind_in, dict) or not isinstance(ind_in.get('enabled'), bool):
        _bad('indicators', 'Pilih pasang indikator atau tidak.')
    indicators = {'enabled': ind_in['enabled']}
    if ind_in['enabled']:
        used = set()
        for key, _default, optional in OUTPUTS:
            value = ind_in.get(key)
            if optional and value == 0 and core._whole(value):
                indicators[key] = 0
                continue
            if not _int_in(value, 1, 4) or value in used:
                _bad(f'indicators.{key}', 'Indikator: keluaran 1–4 dan berbeda satu sama lain (kuning/buzzer 0 = tidak dipasang).')
            used.add(value)
            indicators[key] = value
    if not isinstance(raw.get('radio_apply'), bool):
        _bad('radio_apply', 'Pilih apakah reader menyetel radio ke alat (ya) atau hanya memeriksa (tidak).')
    if not isinstance(raw.get('commissioned'), bool):
        _bad('commissioned', 'Centang bila region, daya per port, dan peta antena sudah dibuktikan di unit.')
    return {'ports': ports, 'region_code': region, 'antenna_gain_dbi': gain, 'cable_loss_db': loss,
            'antenna_connect_check': check, 'builtin_action': action, 'gen2': gen2, 'photo_eye': photo,
            'indicators': indicators, 'commissioned': raw['commissioned'], 'radio_apply': raw['radio_apply']}


# ---------------------------------------------------------------- isian → profil versi baru

def derive(cfg: Dict[str, Any], form: Dict[str, Any], version: str) -> Dict[str, Any]:
    """Profil versi baru = profil aktif + isian form (perubahan minimal; kunci lain tidak disentuh)."""
    new = copy.deepcopy(cfg)
    new.pop('server_time', None)
    new['config_version'] = version
    prm = new['hardware_profile']['parameters']
    g = new['logical_gates'][0]
    active = [p for p in form['ports'] if p['enabled']]
    old_cap = form_of(cfg)['max_conducted_dbm']
    g['antenna_ids'] = [p['port'] for p in active]
    prm['antenna_positions'] = {p['port']: p['position'] for p in active}
    radio = prm.get('radio')
    if not isinstance(radio, dict):   # profil 0.4 (expected_*) → bentuk 0.5; `apply` = PILIHAN form (bawaan tidak)
        radio = {'apply': form['radio_apply']}   # eksplisit: false = tetap hanya memeriksa (perilaku 0.4)
        prm.pop('expected_region_code', None)
        prm.pop('expected_antenna_power_dbm', None)
        prm['radio'] = radio
    # M-5 (review A–D) — "Reader menyetel radio" hanya berubah bila dipilih di form (tampil di perbedaan utama +
    # peringatan APPLY_ON); profil 0.4 tidak lagi diam-diam menjadi `apply: true`.
    if 'apply' in radio or form['radio_apply'] != core._agent_true(radio.get('apply')):
        radio['apply'] = form['radio_apply']
    radio['region_code'] = form['region_code']
    radio['antenna_power_dbm'] = {p['port']: p['dbm'] for p in active}
    radio['max_conducted_dbm'] = derived_cap(old_cap, [p['dbm'] for p in active])
    had_gen2 = isinstance(radio.get('gen2'), dict)
    gen2 = dict(radio['gen2']) if had_gen2 else {}
    for key in GEN2_FORM:
        if form['gen2'].get(key) is None:
            gen2.pop(key, None)   # kosong = bawaan alat, tidak disentuh agent
        else:
            gen2[key] = form['gen2'][key]
    if gen2 or had_gen2:
        radio['gen2'] = gen2
    tuning = dict(prm['agent_tuning']) if isinstance(prm.get('agent_tuning'), dict) else {}
    if form['antenna_connect_check'] != 'block' or 'antenna_connect_check' in tuning:
        tuning['antenna_connect_check'] = form['antenna_connect_check']
    builtin = tuning.get('builtin_service') if isinstance(tuning.get('builtin_service'), dict) else None
    if form['builtin_action'] != 'block' or (builtin is not None and 'action' in builtin):
        tuning['builtin_service'] = {**(builtin or {}), 'action': form['builtin_action']}
    if tuning:
        prm['agent_tuning'] = tuning
    sb = dict(g['sensor_bindings']) if isinstance(g.get('sensor_bindings'), dict) else {}
    pe = form['photo_eye']
    if pe['enabled']:
        sb.update(a=pe['a'], b=pe['b'], active_state=pe['active_state'])
        sb.setdefault('mode', 'through_beam')
    else:   # tanpa photo-eye = mode cadangan RF (review wajib bila rf_fallback_review)
        sb.pop('a', None)
        sb.pop('b', None)
    g['sensor_bindings'] = sb
    ind = dict(g['indicators']) if isinstance(g.get('indicators'), dict) else {}
    ind['enabled'] = form['indicators']['enabled']
    if ind['enabled']:
        ind['active_high'] = True
        for key, _default, _optional in OUTPUTS:
            ind[key] = form['indicators'][key]
    g['indicators'] = ind
    prm['commissioned'] = form['commissioned']
    prm['rf_estimate'] = {'antenna_gain_dbi': form['antenna_gain_dbi'], 'cable_loss_db': form['cable_loss_db']}
    return new


# ---------------------------------------------------------------- aturan radio pemilik

def _item(code: str, field: str, message: str, **extra) -> Dict[str, Any]:
    return {'code': code, 'field': field, 'message': message, **extra}


def _compare(f: Dict[str, Any], fo: Dict[str, Any]) -> List[Dict[str, Any]]:
    """M-5/M-6 (review A–D) — peringatan dari PERUBAHAN terhadap versi aktif (alasan wajib)."""
    out: List[Dict[str, Any]] = []
    if f['radio_apply'] and not fo['radio_apply']:
        out.append(_item('APPLY_ON', 'radio_apply', 'Reader kini MENYETEL region, daya per port, dan Gen2 ke alat saat mulai '
                         '(sebelumnya hanya memeriksa) — pastikan nilainya sudah dibuktikan di unit ini.'))
    if not f['radio_apply']:
        old_ports = {p['port']: p for p in fo['ports'] if p['enabled']}
        changed = f['region_code'] != fo['region_code'] or f['gen2'] != fo['gen2'] or any(
            p['port'] not in old_ports or old_ports[p['port']]['dbm'] != p['dbm'] for p in f['ports'] if p['enabled'])
        if changed:
            out.append(_item('VERIFY_ONLY_CHANGED', 'radio_apply', 'Reader hanya MEMERIKSA (tidak menyetel): region/daya/'
                             'Gen2 baru wajib sudah terpasang di alat (mis. lewat aplikasi vendor) — bila tidak, reader '
                             'berhenti (fail-closed) saat profil diambil. Pilih "Reader menyetel radio: ya" bila ERP yang '
                             'harus menyetelnya.'))
    pa, pb = fo['photo_eye'], f['photo_eye']
    if pa['enabled'] and not pb['enabled']:
        out.append(_item('PHOTO_EYE_OFF', 'photo_eye', 'Photo-eye dimatikan: gate memakai mode cadangan RF (lintasan dibuka '
                         'dari bacaan, bukan sinar) — cara gate memutuskan lintasan berubah.'))
    elif pa['enabled'] and pb['enabled'] and (pa['a'], pa['b'], pa['active_state']) != (pb['a'], pb['b'], pb['active_state']):
        out.append(_item('SENSOR_CHANGED', 'photo_eye', f"Photo-eye diubah: A {pa['a']} → {pb['a']}, B {pa['b']} → {pb['b']}, "
                         f"aktif saat {pa['active_state']} → {pb['active_state']} — salah kabel/polaritas membuat lintasan "
                         'tidak terbaca atau arah terbalik.'))
    old_cap, new_cap = fo['max_conducted_dbm'], f['max_conducted_dbm']
    if old_cap < SAFE_CAP_DBM and new_cap > old_cap:
        out.append(_item('CAP_RAISED', 'max_conducted_dbm', f'Batas daya konduksi naik dari {old_cap} ke {new_cap} dBm — '
                         f'batas lama sengaja di bawah {SAFE_CAP_DBM} dBm (mis. antena ber-gain lebih tinggi).'))
    return out


def review(cfg: Dict[str, Any], old: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Aturan radio pemilik atas profil (tanpa melempar): `errors` = ditolak, `warnings` = boleh dengan alasan wajib.
    `old` = versi aktif (bila ada): perubahan berisiko terhadapnya ikut diperingatkan (M-5/M-6)."""
    f = form_of(cfg)
    gain, loss = f['antenna_gain_dbi'], f['cable_loss_db']
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    if not f['supported']:
        # Bukan profil agent U300 (`kn-u300-v1`): agent menolak profil ini di mode perangkat (Config.java — tidak pernah
        # memancar), dan cermin `validate_agent_profile` juga tidak berlaku → tidak ada setelan radio untuk dinilai.
        return {'errors': [], 'warnings': [], 'needs_reason': False, 'ports': [], 'max_conducted_dbm': None,
                'eirp_max_dbm': None, 'antenna_gain_dbi': gain, 'cable_loss_db': loss, 'eirp_hint_dbm': EIRP_HINT_DBM,
                'safe_cap_dbm': SAFE_CAP_DBM, 'owner_max_dbm': OWNER_MAX_DBM, 'supported': False}
    region = f['region_code']
    info = REGION_BY_CODE.get(region)
    if info is None:
        errors.append(_item('REGION_UNKNOWN', 'region_code', f'Kode region {region} tidak ada di tabel kode SDK reader — '
                            'pilih dari daftar (63 = Indonesia 920–923 MHz).'))
    elif not info['proven']:
        warnings.append(_item('REGION_NOT_PROVEN', 'region_code', f"Region {info['label']} (kode {region}) BELUM terbukti "
                              'untuk Indonesia — reader bisa memancar di luar pita 920–923 MHz. Hanya kode 63 yang '
                              'terbukti di uji meja.'))
    cap = f['max_conducted_dbm']
    if cap > OWNER_MAX_DBM:
        errors.append(_item('CAP_ABOVE_OWNER_MAX', 'max_conducted_dbm', f'Batas daya konduksi {cap} dBm di atas batas '
                            f'pemilik {OWNER_MAX_DBM} dBm — tidak diizinkan.'))
    elif cap > SAFE_CAP_DBM:
        warnings.append(_item('CAP_ABOVE_SAFE', 'max_conducted_dbm', f'Batas daya konduksi {cap} dBm di atas batas aman '
                              f'bawaan {SAFE_CAP_DBM} dBm (antena {DEFAULT_GAIN_DBI} dBi).'))
    ports = []
    for p in f['ports']:
        if not p['enabled'] or p['dbm'] is None:
            continue
        dbm, est = p['dbm'], eirp(p['dbm'], gain, loss)
        ports.append({'port': p['port'], 'dbm': dbm, 'eirp_dbm': est, 'above_safe': dbm > SAFE_CAP_DBM,
                      'above_hint': est > EIRP_HINT_DBM})
        calc = f'{dbm} dBm + {gain:g} dBi − {loss:g} dB ≈ {est:g} dBm EIRP'
        if dbm > OWNER_MAX_DBM:
            errors.append(_item('POWER_ABOVE_OWNER_MAX', f'ports.{p["port"]}.dbm', f'Port {p["port"]}: {dbm} dBm di atas '
                                f'batas pemilik {OWNER_MAX_DBM} dBm — tidak diizinkan.'))
        elif dbm > SAFE_CAP_DBM:
            hint = (f'MELEBIHI petunjuk regulasi ±{EIRP_HINT_DBM} dBm (≈ 400 mW)' if est > EIRP_HINT_DBM
                    else f'masih ≤ petunjuk regulasi ±{EIRP_HINT_DBM} dBm')
            warnings.append(_item('POWER_ABOVE_SAFE', f'ports.{p["port"]}.dbm', f'Port {p["port"]}: {dbm} dBm di atas batas '
                                  f'aman bawaan {SAFE_CAP_DBM} dBm — perkiraan {calc}, {hint}.', eirp_dbm=est))
        elif est > EIRP_HINT_DBM:
            warnings.append(_item('EIRP_ABOVE_HINT', f'ports.{p["port"]}.dbm', f'Port {p["port"]}: perkiraan {calc} '
                                  f'melebihi petunjuk regulasi ±{EIRP_HINT_DBM} dBm (≈ 400 mW) — periksa gain antena dan '
                                  'rugi kabel terukur.', eirp_dbm=est))
    if f['antenna_connect_check'] == 'warn':
        warnings.append(_item('ANTENNA_CHECK_WARN', 'antenna_connect_check', 'Cek sambungan antena = peringatan saja: '
                              'reader TETAP memancar walau antena di port aktif tidak terdeteksi tersambung. Pastikan '
                              'antena/terminator 50 Ω terpasang di setiap port aktif.'))
    if f['builtin_action'] == 'warn':
        warnings.append(_item('BUILTIN_WARN', 'builtin_action', 'Layanan UHF bawaan = peringatan saja: pembacaan tetap '
                              'dimulai walau layanan bawaan masih memegang modul radio (dua pengendali bisa berebut).'))
    if old:
        fo = form_of(old)
        if fo['supported']:
            warnings.extend(_compare(f, fo))
    eirps = [p['eirp_dbm'] for p in ports if p['eirp_dbm'] is not None]
    return {'errors': errors, 'warnings': warnings, 'needs_reason': bool(warnings), 'ports': ports,
            'max_conducted_dbm': cap, 'eirp_max_dbm': max(eirps) if eirps else None, 'antenna_gain_dbi': gain,
            'cable_loss_db': loss, 'eirp_hint_dbm': EIRP_HINT_DBM, 'safe_cap_dbm': SAFE_CAP_DBM,
            'owner_max_dbm': OWNER_MAX_DBM, 'supported': True}


def require_reason(rev: Dict[str, Any], reason: Any, always: bool = False) -> str:
    """Tegakkan aturan pemilik: pelanggaran → 400; ada peringatan (atau `always`, mis. pemulihan) → alasan ≥ 10 huruf."""
    if rev['errors']:
        first = rev['errors'][0]
        fail(400, first['code'], first['message'], details={'errors': rev['errors'], 'field': first['field']})
    text = reason.strip() if isinstance(reason, str) else ''
    if (always or rev['needs_reason']) and len(text) < REASON_MIN:
        why = ('Pemulihan versi lama' if always and not rev['needs_reason']
               else 'Setelan radio ini di luar batas aman bawaan')
        fail(400, 'REASON_REQUIRED', f'{why} — tulis alasan minimal {REASON_MIN} huruf (tercatat di jejak audit).',
             details={'warnings': rev['warnings'], 'reason_min': REASON_MIN})
    return text[:REASON_MAX]


# ---------------------------------------------------------------- perbedaan lama → baru

_MISSING = object()
_COVERED = (   # jalur profil yang sudah tampil sebagai bidang form (selebihnya = "perubahan teknis lain")
    'config_version', 'server_time', 'enabled',
    'hardware_profile.parameters.radio.region_code', 'hardware_profile.parameters.expected_region_code',
    'hardware_profile.parameters.radio.antenna_power_dbm', 'hardware_profile.parameters.expected_antenna_power_dbm',
    'hardware_profile.parameters.radio.max_conducted_dbm', 'hardware_profile.parameters.antenna_positions',
    'hardware_profile.parameters.radio.apply',
    'hardware_profile.parameters.agent_tuning.antenna_connect_check',
    'hardware_profile.parameters.agent_tuning.builtin_service.action',
    'hardware_profile.parameters.commissioned', 'hardware_profile.parameters.rf_estimate',
    'logical_gates.0.antenna_ids', 'logical_gates.0.sensor_bindings.a', 'logical_gates.0.sensor_bindings.b',
    'logical_gates.0.sensor_bindings.active_state', 'logical_gates.0.sensor_bindings.mode',
    'logical_gates.0.indicators',
) + tuple(f'hardware_profile.parameters.radio.gen2.{k}' for k in GEN2_FORM)


def _covered(path: str) -> bool:
    return any(path == c or path.startswith(c + '.') for c in _COVERED)


def _short(value: Any) -> str:
    if value is _MISSING:
        return '—'
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return text if len(text) <= 120 else text[:117] + '…'


def _walk(a: Any, b: Any, path: str, out: List[Dict[str, Any]]) -> None:
    if len(out) >= 200:
        return
    a_dict, b_dict = isinstance(a, dict), isinstance(b, dict)
    if (a_dict or b_dict) and (a_dict or a is _MISSING) and (b_dict or b is _MISSING):
        da, dbb = (a if a_dict else {}), (b if b_dict else {})
        for key in sorted(set(da) | set(dbb), key=str):
            _walk(da.get(key, _MISSING), dbb.get(key, _MISSING), f'{path}.{key}' if path else str(key), out)
        return
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and path == 'logical_gates':
        for i, (x, y) in enumerate(zip(a, b)):
            _walk(x, y, f'{path}.{i}', out)
        return
    if a != b and not _covered(path):
        out.append({'path': path, 'old': _short(a), 'new': _short(b)})


def _yes(value: Any) -> str:
    return 'ya' if value else 'tidak'


def _gen2_text(key: str, value: Any) -> str:
    if value is None:
        return 'bawaan alat (tidak disentuh)'
    if key == 'query_session':
        return f'S{value}'
    if key == 'query_target':
        return {0: 'A', 1: 'B'}.get(value, str(value))
    return str(value)


GEN2_LABEL = {'query_session': 'Gen2 session', 'query_target': 'Gen2 target', 'start_q': 'Gen2 Q awal'}
OUTPUT_LABEL = {'green_output': 'Lampu hijau (keluaran)', 'yellow_output': 'Lampu kuning (keluaran)',
                'red_output': 'Lampu merah (keluaran)', 'buzzer_output': 'Buzzer (keluaran)'}


def _output_text(value: Any) -> str:
    if value is None:
        return '—'
    return 'tidak dipasang' if value == 0 else str(value)


def diff(old: Optional[Dict[str, Any]], new: Dict[str, Any]) -> Dict[str, Any]:
    """Perbedaan per bidang form (label sehari-hari, nilai tampil lama → baru) + jalur teknis lain (unggah JSON)."""
    a, b = (form_of(old) if old else None), form_of(new)
    fields: List[Dict[str, Any]] = []

    def add(key: str, label: str, x: Any, y: Any, fmt=lambda v: '—' if v is None else str(v)) -> None:
        if a is None or x != y:
            fields.append({'key': key, 'label': label, 'old': '—' if a is None else fmt(x), 'new': fmt(y),
                           'old_value': None if a is None else x, 'new_value': y})

    oa = a or {}
    add('region_code', 'Region', oa.get('region_code'), b['region_code'], region_label)
    add('radio_apply', 'Reader menyetel radio ke alat', oa.get('radio_apply'), b['radio_apply'],
        lambda v: APPLY_LABEL.get(bool(v), str(v)))
    ports_a = {p['port']: p for p in oa.get('ports', [])}
    for p in b['ports'] + [q for k, q in ports_a.items() if k not in {x['port'] for x in b['ports']}]:
        port = p['port']
        pa = ports_a.get(port) or {'enabled': False, 'dbm': None, 'position': None}
        pb = next((x for x in b['ports'] if x['port'] == port), {'enabled': False})
        if a is None and not pb['enabled']:
            continue
        add(f'ports.{port}.enabled', f'Port {port} aktif', pa['enabled'], pb['enabled'], _yes)
        if pb['enabled']:
            add(f'ports.{port}.dbm', f'Port {port} daya (dBm)', pa['dbm'] if pa['enabled'] else None, pb['dbm'])
            add(f'ports.{port}.position', f'Port {port} posisi', pa['position'] if pa['enabled'] else None, pb['position'])
    add('max_conducted_dbm', 'Batas daya konduksi (dBm)', oa.get('max_conducted_dbm'), b['max_conducted_dbm'])
    add('antenna_gain_dbi', 'Gain antena (dBi)', oa.get('antenna_gain_dbi'), b['antenna_gain_dbi'], lambda v: f'{v:g}')
    add('cable_loss_db', 'Rugi kabel (dB)', oa.get('cable_loss_db'), b['cable_loss_db'], lambda v: f'{v:g}')
    add('antenna_connect_check', 'Cek sambungan antena', oa.get('antenna_connect_check'), b['antenna_connect_check'],
        lambda v: CHECK_LABEL.get(v, str(v)))
    add('builtin_action', 'Layanan UHF bawaan', oa.get('builtin_action'), b['builtin_action'],
        lambda v: BUILTIN_LABEL.get(v, str(v)))
    for key in GEN2_FORM:
        add(f'gen2.{key}', GEN2_LABEL[key], (oa.get('gen2') or {}).get(key), b['gen2'][key],
            lambda v, k=key: _gen2_text(k, v))
    pea, peb = oa.get('photo_eye') or {}, b['photo_eye']
    add('photo_eye.enabled', 'Photo-eye', pea.get('enabled'), peb['enabled'],
        lambda v: 'dipakai' if v else 'tidak (cadangan RF)')
    if peb['enabled']:
        on = bool(pea.get('enabled'))
        add('photo_eye.a', 'Photo-eye sensor A (mulut masuk)', pea.get('a') if on else None, peb['a'])
        add('photo_eye.b', 'Photo-eye sensor B (mulut keluar)', pea.get('b') if on else None, peb['b'])
        add('photo_eye.active_state', 'Photo-eye aktif saat', pea.get('active_state') if on else None, peb['active_state'])
    ia, ib = oa.get('indicators') or {}, b['indicators']
    add('indicators.enabled', 'Indikator lampu & buzzer', ia.get('enabled'), ib['enabled'],
        lambda v: 'dipasang' if v else 'tidak dipasang')
    if ib['enabled']:
        on = bool(ia.get('enabled'))
        for key, _default, _optional in OUTPUTS:
            add(f'indicators.{key}', OUTPUT_LABEL[key], ia.get(key) if on else None, ib[key], _output_text)
    add('commissioned', 'Sudah dibuktikan di unit (komisi)', oa.get('commissioned'), b['commissioned'], _yes)
    technical: List[Dict[str, Any]] = []
    if old:   # profil pertama: semua bidang form sudah tampil "— → nilai"; isi teknis lengkap tidak diulang
        _walk(old, new, '', technical)
    return {'fields': fields, 'technical': technical}


# ---------------------------------------------------------------- pratinjau / terbit / pulihkan

async def version_prefix(device: Dict[str, Any]) -> str:
    code = re.sub(r'[^A-Za-z0-9]+', '-', str(device.get('code') or device['id'])).strip('-')[:60] or 'u300'
    n = await collection('rfid_v2_configs').count_documents({'device_id': device['id']}) + 1
    return f'{code}-r{n}'


async def next_version(device: Dict[str, Any], wanted: Any = None) -> str:
    """Nama versi dibuat server (`<kode>-r<n>-<UTC yyyymmddHHMMSS>`) — admin tidak menaikkan versi sendiri (409).
    M-8 (review A–D): `wanted` = nama dari pratinjau; dipakai bila masih berawalan `<kode>-r<n berikutnya>` + stempel
    14 digit (nama yang dilihat = nama yang terbit), selain itu 409 `VERSION_NAME_STALE` (buka pratinjau lagi)."""
    prefix = await version_prefix(device)
    if wanted is None:
        return f"{prefix}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    if not isinstance(wanted, str) or not re.fullmatch(re.escape(prefix) + r'-\d{14}', wanted):
        fail(409, 'VERSION_NAME_STALE', 'Nama versi dari pratinjau sudah tidak berlaku (ada versi lain terbit) — buka '
             'pratinjau lagi.', details={'expected_prefix': prefix})
    return wanted


async def stored_config(device: Dict[str, Any], version: Optional[str]) -> Optional[Dict[str, Any]]:
    if not version:
        return None
    row = await collection('rfid_v2_configs').find_one({'_id': digest([device['id'], version])}, {'config': 1})
    return copy.deepcopy(row['config']) if row else None


async def build(device: Dict[str, Any], body: Any) -> Dict[str, Any]:
    """Profil versi baru dari SATU sumber — `form` (isian layar), `config` (unggah JSON teknisi), atau `restore` (versi
    lama) — lalu semua pemeriksaan terbit + aturan radio + perbedaan, TANPA menyimpan. `base_version` wajib = versi aktif
    yang dilihat pengubah (berbeda → 409 `CONFIG_CHANGED`)."""
    if not isinstance(body, dict):
        fail(400, 'INVALID_BODY', 'Kirim isian form, profil JSON, atau versi yang dipulihkan.')
    modes = [k for k in ('form', 'config', 'restore') if body.get(k) is not None]
    if len(modes) != 1:
        fail(400, 'INVALID_BODY', 'Pilih satu: isian form, profil JSON, atau versi yang dipulihkan.')
    mode = modes[0]
    active = device.get('v2_config_version') or None
    if (body.get('base_version') or None) != active:
        fail(409, 'CONFIG_CHANGED', f"Profil reader sudah berubah sejak layar dibuka (versi aktif {active or 'belum ada'}) "
             '— muat ulang lalu ulangi perubahan.', details={'active_version': active})
    current = await stored_config(device, active)
    restored_from = None
    if mode == 'form':
        if current is None:
            fail(409, 'CONFIG_REQUIRED', 'Profil awal reader belum ada — teknisi mengunggah profil commissioning (JSON) dulu.')
        if not form_of(current)['supported']:
            fail(400, 'FORM_UNSUPPORTED', 'Profil ini bukan profil agent U300 — ubah lewat unggah JSON (teknisi).')
        form = parse_form(body['form'])
        new = derive(current, form, 'pending')
    elif mode == 'config':
        if not isinstance(body['config'], dict):
            fail(400, 'INVALID_DEVICECONFIG', 'Berkas profil wajib objek JSON.')
        new = copy.deepcopy(body['config'])
    else:
        wanted = body['restore']
        if not isinstance(wanted, str) or not wanted.strip():
            fail(400, 'INVALID_BODY', 'Pilih versi yang dipulihkan.')
        if wanted == active:
            fail(400, 'VERSION_ACTIVE', 'Versi ini sedang aktif — tidak perlu dipulihkan.')
        row = await collection('rfid_v2_configs').find_one({'_id': digest([device['id'], wanted]),
                                                            'device_id': device['id']}, {'config': 1})
        if not row:
            fail(404, 'VERSION_NOT_FOUND', f'Versi {wanted} tidak ditemukan untuk reader ini.')
        new, restored_from = copy.deepcopy(row['config']), wanted
    new['config_version'] = await next_version(device, body.get('config_version'))
    new['server_time'] = now()   # wajib kontrak; dibuang lagi saat disimpan (`publish_config`)
    if current is not None and new.get('site_id') != current.get('site_id'):
        fail(400, 'IDENTITY_CHANGED', 'Situs profil berbeda dari versi aktif — agent U300 akan terkunci karena identitas '
             'berubah. Pakai identitas versi aktif.', details={'field': 'site_id'})
    core.check_config(device, new)
    return {'mode': mode, 'config': new, 'current': current, 'version': new['config_version'], 'base_version': active,
            'restored_from': restored_from, 'review': review(new, current), 'changes': diff(current, new)}


def preview_payload(built: Dict[str, Any]) -> Dict[str, Any]:
    rev = built['review']
    return {'mode': built['mode'], 'config_version': built['version'], 'base_version': built['base_version'],
            'restored_from': built['restored_from'], 'changes': built['changes'], 'review': rev,
            'needs_reason': rev['needs_reason'] or built['mode'] == 'restore', 'reason_min': REASON_MIN,
            'form': form_of(built['config'])}


async def publish(device: Dict[str, Any], built: Dict[str, Any], actor: Dict[str, Any], reason: str) -> Dict[str, Any]:
    meta = {'actor_name': actor.get('name'), 'reason': reason or None, 'source': built['mode'],
            'restored_from': built['restored_from'], 'based_on': built['base_version']}
    return await core.publish_config(device, built['config'], actor, meta=meta, expect_version=built['base_version'])


def audit_after(built: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Isi jejak audit terbit: ringkasan pengaman radio versi baru + perubahan per bidang lama → baru + peringatan."""
    rev = built['review']
    return {**core.radio_safety_summary(built['config']),
            'mode': built['mode'], 'restored_from': built['restored_from'], 'based_on': built['base_version'],
            'changes': [{'label': c['label'], 'old': c['old'], 'new': c['new']} for c in built['changes']['fields']],
            'technical_changes': built['changes']['technical'][:50],
            'warnings': [w['code'] for w in rev['warnings']], 'warning_messages': [w['message'] for w in rev['warnings']],
            'eirp': rev['ports'], 'antenna_gain_dbi': rev['antenna_gain_dbi'], 'cable_loss_db': rev['cable_loss_db'],
            'actor_id': actor.get('id'), 'actor_name': actor.get('name')}


# ---------------------------------------------------------------- baca-balik agent

def _step_map(setup: Any) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for step in setup if isinstance(setup, list) else []:
        if isinstance(step, dict) and isinstance(step.get('item'), str):
            out[step['item']] = step
    return out


def readback(cfg: Optional[Dict[str, Any]], device: Dict[str, Any]) -> Dict[str, Any]:
    """Nilai diterbitkan vs laporan agent terakhir (`platform_health.radio_setup`: diminta/sebelum/sesudah/ok per butir).

    `state`: no_profile · no_report (belum ada telemetry) · pending (agent masih memakai versi lain = menunggu alat
    mengambil profil) · no_readback (versi sama, laporan setelan kosong) · ok · mismatch."""
    tele = _d(device.get('v2_telemetry'))
    ph = _d(tele.get('platform_health'))
    published, agent = device.get('v2_config_version'), tele.get('config_version')
    summary = _d(ph.get('config'))
    out: Dict[str, Any] = {
        'published_version': published, 'agent_version': agent, 'reported_at': device.get('v2_telemetry_at'),
        'radio_state': tele.get('radio_state'), 'simulation': ph.get('mode') == 'simulation',
        'capture_halted': bool(ph.get('capture_halted')), 'radio_warning': ph.get('radio_warning'),
        'last_error': _d(tele.get('last_error')).get('message'), 'region': None, 'ports': [], 'antenna_connect': None,
        'gen2': None, 'power_cap': None, 'agent_summary': summary or None, 'mismatches': [], 'state': 'no_profile'}
    if not cfg:
        return out
    if not tele:
        out['state'] = 'no_report'
        return out
    steps = _step_map(ph.get('radio_setup'))
    same = agent == published
    form = form_of(cfg)
    connect = steps.get('antenna_connect')
    connected = _d(connect.get('connected')) if connect else {}
    mism: List[Dict[str, str]] = []
    for p in form['ports']:
        if not p['enabled']:
            continue
        st = steps.get('power:' + p['port'])
        row = {'port': p['port'], 'position': p['position'], 'requested': p['dbm'],
               'wanted': st.get('wanted') if st else None, 'before': st.get('before') if st else None,
               'installed': st.get('after') if st else None, 'ok': st.get('ok') if st else None,
               'connected': connected.get(p['port']), 'match': None}
        if same and steps:
            row['match'] = bool(st) and st.get('ok') is True and st.get('after') == p['dbm']
            if not st:
                mism.append({'item': f"power:{p['port']}", 'message': f"Port {p['port']}: daya tidak dilaporkan alat."})
            elif not row['match']:
                mism.append({'item': f"power:{p['port']}", 'message': f"Port {p['port']}: diminta {p['dbm']} dBm, terpasang "
                             f"{st.get('after') if st.get('after') is not None else '—'} dBm."})
        out['ports'].append(row)
    st = steps.get('region')
    out['region'] = {'requested': form['region_code'], 'requested_label': region_label(form['region_code']),
                     'installed': st.get('after') if st else None, 'before': st.get('before') if st else None,
                     'ok': st.get('ok') if st else None,
                     'installed_label': region_label(st.get('after')) if st and st.get('after') is not None else None,
                     'match': None}
    if same and steps and form['region_code'] is not None:
        out['region']['match'] = bool(st) and st.get('ok') is True and st.get('after') == form['region_code']
        if not out['region']['match']:
            mism.append({'item': 'region', 'message': f"Region: diminta {form['region_code']}, terpasang "
                         f"{st.get('after') if st and st.get('after') is not None else '—'}."})
    if connect:
        out['antenna_connect'] = {'ok': connect.get('ok'), 'blocks': connect.get('blocks'), 'mode': connect.get('mode'),
                                  'missing': connect.get('missing') or [], 'note': connect.get('note')}
        if same and connect.get('ok') is False:
            mism.append({'item': 'antenna_connect', 'message': 'Antena tidak terdeteksi tersambung di port '
                         + (', '.join(map(str, connect.get('missing') or [])) or '?') + '.'})
    gen2 = steps.get('gen2')
    if gen2:
        out['gen2'] = {'ok': gen2.get('ok'), 'wanted': gen2.get('wanted'), 'installed': gen2.get('after')}
        if same and gen2.get('ok') is False:
            mism.append({'item': 'gen2', 'message': 'Setelan Gen2 tidak cocok dengan baca-balik alat.'})
    cap = steps.get('power_cap')
    if cap:
        out['power_cap'] = cap.get('wanted')
    for name, step in steps.items():
        if name not in ('region', 'gen2', 'antenna_connect', 'power_cap') and not name.startswith('power:') \
                and same and step.get('ok') is False:
            mism.append({'item': name, 'message': f"{name}: {step.get('note') or 'gagal diterapkan alat'}."})
    out['mismatches'] = mism
    if not same:
        out['state'] = 'pending'
    elif not steps:
        out['state'] = 'no_readback'
    else:
        out['state'] = 'mismatch' if mism else 'ok'
    return out


def status(device: Dict[str, Any], cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Blok `radio` di ringkasan panel U300: nilai diterbitkan (isian form), aturan radio, baca-balik agent, batas."""
    return {'form': form_of(cfg) if cfg else None, 'review': review(cfg) if cfg else None,
            'readback': readback(cfg, device), 'limits': limits()}


# ---------------------------------------------------------------- riwayat versi

def summary_of(cfg: Dict[str, Any]) -> Dict[str, Any]:
    f = form_of(cfg)
    return {'region_code': f['region_code'], 'region_label': region_label(f['region_code']),
            'ports': [{'port': p['port'], 'dbm': p['dbm'], 'position': p['position']} for p in f['ports'] if p['enabled']],
            'max_conducted_dbm': f['max_conducted_dbm'], 'antenna_connect_check': f['antenna_connect_check'],
            'builtin_action': f['builtin_action'], 'commissioned': f['commissioned'],
            'photo_eye': f['photo_eye']['enabled'], 'indicators': f['indicators']['enabled'],
            'supported': f['supported']}


async def versions(device: Dict[str, Any], skip: int = 0, limit: int = 20) -> Dict[str, Any]:
    """Riwayat versi profil terbaru dulu (berhalaman, dengan jumlah total): siapa/kapan/alasan/sumber + ringkasan radio +
    perubahan terhadap versi sebelumnya."""
    q = {'device_id': device['id']}
    coll = collection('rfid_v2_configs')
    total = await coll.count_documents(q)
    rows = await coll.find(q, {'config': 1, 'at': 1, 'actor_id': 1, 'actor_name': 1, 'reason': 1, 'source': 1,
                               'restored_from': 1}).sort([('at', -1), ('_id', -1)]).skip(skip).limit(limit + 1) \
        .to_list(limit + 1)
    missing = sorted({r.get('actor_id') for r in rows if r.get('actor_id') and not r.get('actor_name')})
    names = {}
    if missing:
        for u in await db.users.find({'id': {'$in': missing}}, {'_id': 0, 'id': 1, 'name': 1}).to_list(len(missing)):
            names[u['id']] = u.get('name')
    agent = _d(device.get('v2_telemetry')).get('config_version')
    out = []
    for i, row in enumerate(rows[:limit]):
        cfg = row.get('config') or {}
        older = rows[i + 1].get('config') if i + 1 < len(rows) else None
        version = cfg.get('config_version')
        out.append({'config_version': version, 'at': row.get('at'), 'actor_id': row.get('actor_id'),
                    'actor_name': row.get('actor_name') or names.get(row.get('actor_id')) or row.get('actor_id'),
                    'reason': row.get('reason'), 'source': row.get('source'),
                    'source_label': SOURCE_LABEL.get(row.get('source'), 'Unggah profil / skrip'),
                    'restored_from': row.get('restored_from'), 'active': version == device.get('v2_config_version'),
                    'used_by_agent': version == agent, 'summary': summary_of(cfg),
                    'changes': diff(older, cfg)['fields'] if older is not None else None})
    return {'versions': out, 'total': total, 'skip': skip, 'limit': limit}
