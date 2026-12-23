"""Inti protokol gate U300 V2: kontrak 2.1, profil commissioning berversi, gate, lintasan, binding manual, protokol.

Pengamatan TIDAK pernah mengubah stok atau akuntansi. Dokumen lintasan (`rfid_v2_passages`) = batas atomik
(OPEN → CLOSING → FINAL); bukti (event/ringkasan/tepi sinar) disimpan di koleksi sendiri (AUD-MW-07).
"""
import copy
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from jsonschema import Draft7Validator, FormatChecker
from pymongo.errors import DuplicateKeyError

from db import db
from services.rfid_v2_common import collection, digest, fail, now, parse_ts
from services import rfid_live
from services import rfid_v2_params as params_mod

PROTOCOLS = ('legacy', 'v2')
KINDS = ('event', 'summary', 'edge')
KIND_COLLECTION = {'event': 'rfid_v2_events', 'summary': 'rfid_v2_summaries', 'edge': 'rfid_v2_edges'}
# Kapasitas bukti per lintasan (lebih → ACK quarantined CAPTURE_OVERFLOW ke koleksi luapan, AUD-MW-01c).
CAPACITY = {'event': 10000, 'summary': 10000, 'edge': 500}
MAX_PASSAGE_BYTES = 32_000_000


def _json_schema(value):
    if isinstance(value, list):
        return [_json_schema(v) for v in value]
    if not isinstance(value, dict):
        return value
    out = {k: _json_schema(v) for k, v in value.items() if k != 'nullable'}
    if value.get('nullable'):
        return {'anyOf': [out, {'type': 'null'}]}
    return out


CONTRACT = _json_schema(json.loads((Path(__file__).parents[1] / 'contracts/rfid_v2.json').read_text(encoding='utf-8-sig')))
CONTRACT_VERSION = json.loads((Path(__file__).parents[1] / 'contracts/rfid_v2.json').read_text(encoding='utf-8-sig'))['info']['version']


def validate(name: str, payload: Any) -> None:
    schema = {'$ref': '#/components/schemas/' + name, 'components': CONTRACT['components']}
    error = next(Draft7Validator(schema, format_checker=FormatChecker()).iter_errors(payload), None)
    if error:
        fail(400, 'INVALID_' + name.upper(), f"{'.'.join(map(str, error.path))}: {error.message}")


# PREP-H — index koleksi BISNIS yang dibaca jalur gate per lintasan (sebelumnya hampir semua koleksi tanpa index `id`:
# lookup roll/dokumen per close = COLLSCAN). Non-unik (perilaku tulis tidak berubah); nama deterministik; non-fatal.
GATE_PATH_INDEXES = (
    ('inventory_rolls', [('id', 1)]),
    ('rfid_tags', [('id', 1)]),
    ('rfid_tags', [('roll_id', 1), ('status', 1)]),
    ('putaway_orders', [('id', 1)]),
    ('warehouse_transfers', [('id', 1)]),
    ('shipments', [('id', 1)]),
    ('shipments', [('order_id', 1), ('created_at', -1)]),
    ('sales_orders', [('id', 1)]),
    ('makloon_orders', [('id', 1)]),
    ('makloon_orders', [('steps.issue_ref', 1)]),
    ('repair_orders', [('id', 1)]),
    ('rfid_devices', [('id', 1)]),
    ('warehouses', [('id', 1)]),
    ('rfid_reads', [('read_type', 1), ('timestamp', 1)]),   # retensi bacaan gate lama
)


def _index_name(keys) -> str:
    return 'kn_gate_' + '__'.join(f"{f}_{d}" for f, d in keys)[:100]


async def _safe_index(coll, keys, **kw) -> bool:
    try:
        await coll.create_index(keys, **kw)
        return True
    except Exception as exc:  # noqa: BLE001 — index setara sudah ada dengan nama lain / data lama: jangan gagalkan startup
        logging.getLogger(__name__).warning('[rfid_v2] index %s %s dilewati: %s', coll.name, keys, exc)
        return False


async def ensure_indexes() -> None:
    passages = collection('rfid_v2_passages')
    await passages.create_index([('device_id', 1), ('created_at', -1), ('_id', -1)])
    await passages.create_index([('device_id', 1), ('gate_id', 1), ('acknowledged', 1), ('decision.latched', 1)])
    # PREP-H — antrean pekerja transaksi gate (pending/error/basi per perangkat, urut waktu) & retensi bukti
    await passages.create_index([('gate_txn_state', 1), ('device_id', 1), ('created_at', 1)], name='kn_gate_txn_queue')
    await passages.create_index([('created_at', 1), ('_id', 1)], name='kn_passage_created')
    await collection('rfid_v2_bindings').create_index('device_id')
    for name in list(KIND_COLLECTION.values()) + ['rfid_v2_overflow']:
        await collection(name).create_index([('passage', 1), ('received_at', 1)])
    await collection('rfid_v2_event_ids').create_index('passage')   # PREP-H — arsip/hapus per lintasan
    await collection('rfid_v2_crossings').create_index([('source_type', 1), ('source_id', 1), ('direction', 1)])
    await collection('rfid_v2_crossings').create_index('passage')
    await collection('rfid_v2_crossings').create_index([('roll_id', 1), ('direction', 1), ('at', -1)])   # cek bawaan muatan
    # PREP-H — sesi terbuka per gudang/arah urut terbaru (panel U300 `device_sessions`); menggantikan
    # (warehouse_id, status) yang menjadi awalan index baru ini.
    sessions_coll = collection('rfid_v2_doc_sessions')
    if await _safe_index(sessions_coll, [('warehouse_id', 1), ('status', 1), ('direction', 1), ('updated_at', -1)],
                         name='kn_doc_session_open'):
        try:
            if 'warehouse_id_1_status_1' in await sessions_coll.index_information():
                await sessions_coll.drop_index('warehouse_id_1_status_1')
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).warning('[rfid_v2] drop index lama doc_sessions dilewati: %s', exc)
    await collection('rfid_v2_health').create_index([('device_id', 1), ('active', 1)])
    # RFID-D — riwayat versi profil per perangkat (layar "Pengaturan reader", terbaru dulu)
    await _safe_index(collection('rfid_v2_configs'), [('device_id', 1), ('at', -1)], name='kn_v2_config_history')
    # PREP-D2 — antrean periksa, buku transaksi gate, koreksi klaim
    await collection('rfid_v2_reviews').create_index([('status', 1), ('warehouse_id', 1), ('created_at', -1)])
    await collection('rfid_v2_reviews').create_index([('device_id', 1), ('created_at', -1)])
    await collection('rfid_v2_gate_txn').create_index('passage')
    await collection('rfid_v2_claim_corrections').create_index([('source_type', 1), ('source_id', 1), ('direction', 1)])
    # PREP-H — log job retensi = data sekali pakai → TTL (field tanggal BSON `expire_at`)
    await _safe_index(collection('rfid_v2_retention_runs'), [('expire_at', 1)], name='kn_ttl_retention_runs',
                      expireAfterSeconds=0)
    for name, keys in GATE_PATH_INDEXES:
        if keys == [('id', 1)]:
            # FIX-5 — kunci `id` memakai index bersama `uq_id` (unik parsial, `indexes.ensure_id_index`); dulu
            # `kn_gate_id_1` non-unik penuh. Tanpa cabang ini index lama lahir lagi tiap start (kunci kembar).
            from indexes import ensure_id_index
            await ensure_id_index(name)
            continue
        await _safe_index(db[name], keys, name=_index_name(keys), background=True)


# PREP-H — profil V2 berversi TIDAK bisa diubah (IMMUTABLE_CONFIG) → baris profil boleh di-memo singkat per proses
# (hemat 1 query per batch events / close / gate-state). Hanya hit positif; umur 60 dtk sebagai pengaman bila baris
# dihapus manual lalu diterbitkan ulang. Status perangkat (enabled/gudang) tetap dibaca segar setiap permintaan.
_CONFIG_TTL_S = 60
_CONFIG_MAX = 512
_config_memo: Dict[str, Any] = {}


async def _config_row(key: str) -> Optional[Dict[str, Any]]:
    hit = _config_memo.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    row = await collection('rfid_v2_configs').find_one({'_id': key}, {'config': 1})
    if row:
        if len(_config_memo) >= _CONFIG_MAX:
            _config_memo.clear()
        _config_memo[key] = (time.monotonic() + _CONFIG_TTL_S, row)
    return row


async def config(device: Dict[str, Any], version: Optional[str] = None) -> Dict[str, Any]:
    version = version or device.get('v2_config_version')
    row = await _config_row(digest([device['id'], version]))
    if not row:
        fail(409, 'CONFIG_REQUIRED', 'Profil V2 belum diterbitkan atau versi tidak dikenal.', retryable=True,
             details={'poll_after_seconds': 60})
    cfg = copy.deepcopy(row['config'])
    if cfg['warehouse_id'] != device.get('warehouse_id'):
        fail(409, 'DEVICE_MOVED', 'Gudang device berubah; selesaikan antrean sebelum pindah identitas.')
    cfg['enabled'] = device.get('enabled') is not False
    cfg['server_time'] = now()
    return cfg


def gate(cfg: Dict[str, Any], gate_id: str) -> Dict[str, Any]:
    for g in cfg['logical_gates']:
        if g['logical_gate_id'] == gate_id and g['enabled']:
            return g
    fail(403, 'GATE_NOT_BOUND', 'Gate tidak terikat pada perangkat ini.')


def gate_params(g: Dict[str, Any]) -> Dict[str, Any]:
    return params_mod.effective(g)


# I1 (review sisi ERP 10 Des 2026) — profil `kn-u300-v1` diperiksa SETARA `Config.java` agent U300 (mode perangkat,
# bukan simulasi) saat terbit. Dulu profil yang pasti ditolak agent (belum dikomisikan, region/daya kosong, peta antena
# bolong, sensor separuh, batas transport tidak aman) diterima 200 → reader terkunci `contract_block` sampai PIN di
# lokasi. Cermin aturan agent di `middleware/u300-agent/app/src/main/java/id/kubusteknologi/kn/u300/Config.java`
# (konstruktor; sinkron dengan agent Tugas 2 kesiapan U300: batas daya konduksi `radio.max_conducted_dbm`,
# `agent_tuning.antenna_connect_check`, `builtin_service.action` block_after_init): aturan agent berubah = ubah di sini
# juga. Selisih yang disengaja: ERP lebih ketat soal tipe (`commissioned` wajib boolean true, daya/region wajib bilangan
# bulat — agent menerima teks "true"/pecahan), kunci tuning yang tidak dikenal dibiarkan (agent mengabaikannya). Teks yang
# dibaca agent lewat `optString` (pin sensor, `mode`,
# `builtin_service.action`) bila diisi null/angka ditolak: org.json Android mengubah JSON null menjadi teks "null".
# Aturan waktu-jalan `core/RadioSetup.java` (`radio.tag_focus`/`fast_id`/`rf_link`/`filter`, review akhir M-11) juga
# dicerminkan. Profil tanpa `agent_profile: kn-u300-v1` tidak diperiksa di sini.
AGENT_PROFILE = 'kn-u300-v1'
_POSITIONS = ('atas', 'kiri', 'kanan', 'lainnya')
_ANTENNA_ID = re.compile(r'[1-9]|1[0-6]')
_GPI = re.compile(r'GPI[1-4]')
_GEN2_KEYS = ('query_session', 'query_target', 'q', 'start_q', 'min_q', 'max_q', 'query_sel', 'query_dr', 'query_m',
              'query_trext', 'link_frequency', 'select_target', 'select_action', 'select_truncate')   # RadioSetup
_MAX_BUCKETS = 400   # Aggregator.MAX_BUCKETS
_BUILTIN_ACTIONS = ('block', 'block_after_init', 'warn')   # Config.BUILTIN_ACTIONS (block_after_init = RE-05)
_ANTENNA_CHECK = ('block', 'warn')                         # AntennaGuard.mode: kosong/null = block
# Config.DEFAULT_MAX_CONDUCTED_DBM (RL-02): ±400 mW EIRP ≈ 26 dBm dikurangi antena 12 dBi + rugi kabel → ±15–16 dBm konduksi
# (KEPUTUSAN_GATE_RFID §2). Profil tanpa `radio.max_conducted_dbm` = batas ini; daya port di atasnya ditolak agent.
DEFAULT_MAX_CONDUCTED_DBM = 16
# RFID-D — aturan radio pemilik 20 Des 2026 ("Bebas sampai 30 dBm dengan peringatan"): daya port dan batas daya konduksi
# profil paling tinggi 30 dBm di ERP (agent sendiri menerima s.d. 33; selisih disengaja, ERP lebih ketat). Di atas batas
# aman bawaan (16) = peringatan + alasan wajib, ditegakkan di jalur API (`rfid_v2_radio.review`/`require_reason`).
OWNER_MAX_DBM = 30
# `JSONArray.getInt` org.json Android (JSON.toInteger): angka apa pun, atau teks yang lolos `Double.parseDouble`
# (digit ASCII saja; spasi = karakter ≤ U+0020 yang dibuang `String.trim`).
_JAVA_DOUBLE = re.compile(r'[\x00-\x20]*[+-]?(NaN|Infinity|([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?[fFdD]?)[\x00-\x20]*')
_TUNING = {   # kunci agent_tuning: (bawaan, min, maks) — Config.java baris 106–122
    'gpi_poll_ms': (20, 5, 100), 'min_clear_ms': (200, 1, 2000), 'between_timeout_ms': (5000, 500, 60000),
    'sensor_stuck_ms': (45000, 5000, 600000), 'sensor_recovery_sequences': (2, 1, 20), 'b_before_a_limit': (1, 1, 20),
    'ring_buffer_ms': (10000, 1000, 60000), 'read_queue_capacity': (20000, 1000, 200000),
    'background_min_reads': (3, 1, 1000), 'background_min_span_ms': (2000, 0, 600000),
    'background_jump_db': (10, 1, 60), 'background_warmup_ms': (5000, 0, 600000), 'checkpoint_ms': (1000, 200, 10000),
    'upload_budget_ms': (3000, 200, 30000), 'antenna_index_base': (1, 0, 1), 'buzzer_ms': (3000, 0, 60000),
}


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _agent_bad(field: str, message: str) -> None:
    fail(400, 'INVALID_AGENT_PROFILE', f'Profil U300 ({AGENT_PROFILE}) ditolak — {field}: {message}.',
         details={'field': field})


def _agent_range(obj: Dict[str, Any], key: str, default: int, lo: int, hi: int, prefix: str) -> int:
    """`Config.range`: kunci kosong/null = bawaan; selain itu wajib bilangan bulat lo..hi."""
    value = obj.get(key)
    if value is None:
        return default
    if not _whole(value) or not lo <= value <= hi:
        _agent_bad(f'{prefix}.{key}', f'wajib bilangan bulat {lo}–{hi}')
    return value


def _agent_int_like(value: Any) -> bool:
    """Nilai yang diterima `JSONArray.getInt` di Android (angka, atau teks angka); boolean/null/teks lain ditolak."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    return isinstance(value, str) and bool(_JAVA_DOUBLE.fullmatch(value))


def _agent_true(value: Any) -> bool:
    """`optBoolean` org.json: true atau teks "true" (huruf bebas)."""
    return value is True or (isinstance(value, str) and value.lower() == 'true')


def validate_agent_profile(cfg: Dict[str, Any]) -> None:
    """400 `INVALID_AGENT_PROFILE` (pesan menyebut field) bila agent U300 pasti menolak profil ini."""
    prm = cfg['hardware_profile']['parameters']
    if prm.get('agent_profile') != AGENT_PROFILE:
        return
    hp, g, gp = 'hardware_profile.parameters', cfg['logical_gates'][0], 'logical_gates[0]'
    if prm.get('commissioned') is not True:
        _agent_bad(f'{hp}.commissioned', 'wajib true — terbitkan hanya sesudah region, daya per port, dan peta antena '
                   'dibuktikan di unit; profil belum dikomisikan ditolak agent dan reader terkunci sampai PIN di lokasi')
    if g.get('enabled') is not True:
        _agent_bad(f'{gp}.enabled', 'gate wajib aktif (true); agent tidak menjalankan gate nonaktif')
    ants = list(dict.fromkeys(g['antenna_ids']))
    if not ants:
        _agent_bad(f'{gp}.antenna_ids', 'wajib berisi minimal satu port antena')
    for ant in ants:
        if not _ANTENNA_ID.fullmatch(ant):
            _agent_bad(f'{gp}.antenna_ids', f"ID antena '{ant}' wajib 1–16 (port ANT1–ANT16)")
    # peta port → posisi (K-RFID-05)
    pos = prm.get('antenna_positions') if isinstance(prm.get('antenna_positions'), dict) else {}
    for port, place in pos.items():
        if port not in ants:
            _agent_bad(f'{hp}.antenna_positions.{port}', f'port {port} tidak dipakai gate (antenna_ids {ants})')
        if place not in _POSITIONS:
            _agent_bad(f'{hp}.antenna_positions.{port}', 'posisi wajib atas/kiri/kanan/lainnya')
    missing = [ant for ant in ants if ant not in pos]
    if missing:
        _agent_bad(f'{hp}.antenna_positions', 'posisi wajib diisi untuk setiap antena gate (belum ada untuk port '
                   + ', '.join(missing) + ')')
    # setelan radio (AUD-MW-04); profil 0.4 tanpa `radio` memakai expected_* (tanpa batas sendiri → batas bawaan)
    if isinstance(prm.get('radio'), dict):
        radio, f_region, f_power = prm['radio'], f'{hp}.radio.region_code', f'{hp}.radio.antenna_power_dbm'
    else:
        radio = {'region_code': prm.get('expected_region_code'), 'antenna_power_dbm': prm.get('expected_antenna_power_dbm')}
        f_region, f_power = f'{hp}.expected_region_code', f'{hp}.expected_antenna_power_dbm'
    # batas daya konduksi (RL-02, agent Tugas 2): kosong/null = bawaan; selain itu bilangan bulat 0–30 (agent 0–33;
    # RFID-D: plafon pemilik 30 dBm)
    cap = _agent_range(radio, 'max_conducted_dbm', DEFAULT_MAX_CONDUCTED_DBM, 0, OWNER_MAX_DBM, f'{hp}.radio')
    cap_source = ('radio.max_conducted_dbm' if radio.get('max_conducted_dbm') is not None
                  else 'bawaan agent, radio.max_conducted_dbm tidak diisi')
    region = radio.get('region_code')
    if not _whole(region) or region < 0:
        _agent_bad(f_region, 'wajib bilangan bulat ≥ 0 (kandidat 63 = Indonesia 920–923 MHz, wajib dikonfirmasi di unit)')
    power = radio.get('antenna_power_dbm')
    if not isinstance(power, dict):
        _agent_bad(f_power, 'daya per port wajib diisi ({"port": dBm})')
    for ant in ants:
        if not _whole(power.get(ant)) or not 0 <= power[ant] <= OWNER_MAX_DBM:
            _agent_bad(f'{f_power}.{ant}', f'daya wajib bilangan bulat 0–{OWNER_MAX_DBM} dBm untuk setiap antena gate '
                       f'(batas pemilik {OWNER_MAX_DBM} dBm)')
        if power[ant] > cap:
            _agent_bad(f'{f_power}.{ant}', f'{power[ant]} dBm di atas batas daya konduksi {cap} dBm ({cap_source}; '
                       '±400 mW EIRP ≈ 26 dBm dikurangi gain antena) — turunkan daya, atau isi radio.max_conducted_dbm '
                       'sesuai gain antena terukur')
    gen2 = radio.get('gen2')
    if isinstance(gen2, dict):
        for key in gen2:
            if key not in _GEN2_KEYS:
                _agent_bad(f'{hp}.radio.gen2.{key}', 'kunci Gen2 tidak dikenal agent')
            _agent_range(gen2, key, 0, 0, 255, f'{hp}.radio.gen2')
    # review akhir M-11 — sisa aturan waktu-jalan `RadioSetup.apply` (agent gagal start = fault `halted`, bukan
    # contract_block): kunci null/tidak ada = tidak disentuh agent; selain itu tipe wajib tepat (ERP lebih ketat soal
    # tipe: agent `getBoolean`/`getInt` juga menerima teks "true"/angka).
    for key in ('tag_focus', 'fast_id'):
        if radio.get(key) is not None and not isinstance(radio[key], bool):
            _agent_bad(f'{hp}.radio.{key}', 'wajib true/false, atau null/hapus kuncinya (= tidak disentuh agent; '
                       'isi hanya bila uji meja butir 4 membuktikan baca-balik 0/1)')
    if radio.get('rf_link') is not None and not _whole(radio['rf_link']):
        _agent_bad(f'{hp}.radio.rf_link', 'wajib bilangan bulat, atau null (= tidak disentuh agent)')
    filt = radio.get('filter')
    if isinstance(filt, dict):   # bukan objek (null, teks) → `optJSONObject` null → agent tidak menyentuh filter
        if not _agent_true(radio.get('apply')):
            _agent_bad(f'{hp}.radio.filter', 'filter hanya bisa diterapkan dengan radio.apply true (AAR tidak punya '
                       'getFilter, verifikasi saja tidak mungkin) — agent gagal start "filter tanpa apply"')
        for key in ('bank', 'ptr', 'len'):
            if not _whole(filt.get(key)):
                _agent_bad(f'{hp}.radio.filter.{key}', 'wajib bilangan bulat (filter wajib bank, ptr, len, data)')
        if not isinstance(filt.get('data'), str):
            _agent_bad(f'{hp}.radio.filter.data', 'wajib teks hex (filter wajib bank, ptr, len, data)')
    # batas transport
    limits, policies = cfg['limits'], cfg['policies']
    if not 2048 <= limits['max_body_bytes'] <= 1_000_000:
        _agent_bad('limits.max_body_bytes', 'wajib 2048–1000000 byte')
    if limits['max_queue_bytes'] < 4096:
        _agent_bad('limits.max_queue_bytes', 'wajib ≥ 4096 byte')
    if policies['passage_idle_close_milliseconds'] < 500:
        _agent_bad('policies.passage_idle_close_milliseconds', 'wajib ≥ 500 ms')
    # parameter lintasan: rentang sudah diperiksa `params_mod.validate`; di sini hubungan antarparameter
    pp, fp = g.get('passage_parameters') or {}, f'{gp}.passage_parameters'
    pre = _agent_range(pp, 'pre_buffer_ms', 3000, 0, 10000, fp)
    tail = _agent_range(pp, 'tail_ms', 1500, 0, 10000, fp)
    min_block = _agent_range(pp, 'min_block_ms', 50, 1, 1000, fp)
    entry = _agent_range(pp, 'entry_timeout_ms', 10000, 1000, 60000, fp)
    legacy_max = prm.get('max_passage_milliseconds')
    max_ms = _agent_range(pp, 'max_passage_ms', legacy_max if _whole(legacy_max) else 30000, 5000, 120000, fp)
    bucket = _agent_range(pp, 'bucket_ms', 250, 50, 2000, fp)
    if entry >= max_ms or tail >= max_ms:
        _agent_bad(fp, 'entry_timeout_ms dan tail_ms wajib < max_passage_ms')
    if (max_ms + pre + tail) // bucket > _MAX_BUCKETS:
        _agent_bad(f'{fp}.bucket_ms', f'terlalu kecil untuk max_passage_ms (maks {_MAX_BUCKETS} bucket per ringkasan)')
    # tuning agent (hardware_profile.parameters.agent_tuning)
    tuning = prm.get('agent_tuning') if isinstance(prm.get('agent_tuning'), dict) else {}
    ft = f'{hp}.agent_tuning'
    tune = {key: _agent_range(tuning, key, *spec, ft) for key, spec in _TUNING.items()}
    _agent_range(tuning, 'yellow_hold_ms', policies['gate_decision_validity_seconds'] * 1000, 500, 60000, ft)
    if tune['ring_buffer_ms'] < pre + 1000:
        _agent_bad(f'{ft}.ring_buffer_ms', 'wajib ≥ pre_buffer_ms + 1000')
    if min_block < tune['gpi_poll_ms']:
        _agent_bad(f'{fp}.min_block_ms', 'wajib ≥ agent_tuning.gpi_poll_ms (debounce tidak boleh lebih rapat dari polling GPI)')
    if tune['sensor_stuck_ms'] < entry:
        _agent_bad(f'{ft}.sensor_stuck_ms', 'wajib ≥ entry_timeout_ms')
    builtin = tuning.get('builtin_service')
    if isinstance(builtin, dict):   # bukan objek → agent memakai bawaan (port 9160/9260, block)
        if 'action' in builtin and builtin['action'] not in _BUILTIN_ACTIONS:
            _agent_bad(f'{ft}.builtin_service.action', 'wajib ' + '/'.join(_BUILTIN_ACTIONS))
        ports = builtin.get('ports')
        if isinstance(ports, list) and not all(_agent_int_like(port) for port in ports):
            _agent_bad(f'{ft}.builtin_service.ports', 'wajib daftar nomor port (angka)')
    check = tuning.get('antenna_connect_check')
    if check is not None and check not in _ANTENNA_CHECK:   # AntennaGuard.mode: hanya teks persis block/warn
        _agent_bad(f'{ft}.antenna_connect_check', 'wajib block atau warn (kosong = block)')
    # sensor photo-eye (K-RFID-01): A mulut masuk, B mulut keluar — dua-duanya atau tidak sama sekali
    sb, fs = g.get('sensor_bindings') or {}, f'{gp}.sensor_bindings'
    for key in ('a', 'b'):
        if key in sb and not isinstance(sb[key], str):
            _agent_bad(f'{fs}.{key}', 'input sensor wajib teks GPI1–GPI4, atau hapus kuncinya (tanpa photo-eye)')
    pin_a, pin_b = sb.get('a', ''), sb.get('b', '')
    for key, pin in (('a', pin_a), ('b', pin_b)):
        if pin and not _GPI.fullmatch(pin):
            _agent_bad(f'{fs}.{key}', 'input sensor wajib GPI1–GPI4')
    active = sb.get('active_state')
    if active is not None and (not _whole(active) or active not in (0, 1)):
        _agent_bad(f'{fs}.active_state', 'wajib 0 atau 1')
    if pin_a and pin_a == pin_b:
        _agent_bad(fs, 'sensor A dan B wajib input berbeda')
    if g['direction'] == 'bidirectional':
        if not pin_a or not pin_b:
            _agent_bad(fs, 'gate dua arah wajib sensor A dan B')
        _agent_range(sb, 'debounce_ms', 100, 10, 2000, fs)
        _agent_range(sb, 'sequence_window_ms', 5000, 100, max_ms, fs)
    elif pin_a or pin_b:
        if not pin_a or not pin_b:
            _agent_bad(fs, 'gate satu arah ber-photo-eye wajib sensor A (mulut masuk) DAN B (mulut keluar) — isi keduanya, '
                       'atau kosongkan keduanya untuk mode cadangan RF tanpa photo-eye')
        if sb.get('mode', 'through_beam') != 'through_beam':
            _agent_bad(f'{fs}.mode', 'mode sensor yang didukung hanya through_beam')
    # indikator 4 GPO (AUD-MW-14)
    ind, fi = g.get('indicators') or {}, f'{gp}.indicators'
    if _agent_true(ind.get('enabled')):
        if ind.get('active_high') is not True:
            _agent_bad(f'{fi}.active_high', 'wajib true (keluaran 1–4 active-high)')
        used = set()
        for key, optional in (('red_output', False), ('green_output', False), ('yellow_output', True),
                              ('buzzer_output', True)):
            out = 0 if ind.get(key) is None else ind.get(key)
            if optional and out == 0 and _whole(out):
                continue
            if not _whole(out) or not 1 <= out <= 4 or out in used:
                _agent_bad(f'{fi}.{key}', 'keluaran wajib 1–4 dan berbeda satu sama lain (kuning/buzzer 0 = tidak dipasang)')
            used.add(out)


def radio_safety_summary(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """P3 (audit kesiapan U300 18 Des) — ringkasan setelan pengaman radio profil untuk baris `audit_logs` saat profil
    diterbitkan lewat `PUT …/ops/devices/{id}/config`. Hanya MEMBACA profil (validasi tidak berubah; tidak melempar).

    Kunci mengikuti ringkasan telemetry agent (`Config.summary`): nilai mentah profil (`None` = kunci tidak diisi) dan
    nilai yang dipakai agent bila kosong (`max_conducted_dbm` bawaan 16, `antenna_connect_check`/`builtin_action`
    bawaan block)."""
    cfg = cfg if isinstance(cfg, dict) else {}
    hp = cfg.get('hardware_profile') if isinstance(cfg.get('hardware_profile'), dict) else {}
    prm = hp.get('parameters') if isinstance(hp.get('parameters'), dict) else {}
    radio = prm.get('radio') if isinstance(prm.get('radio'), dict) else None
    if radio is None:   # profil 0.4: expected_* (agent hanya memverifikasi, tanpa batas sendiri → batas bawaan)
        region, power, cap = prm.get('expected_region_code'), prm.get('expected_antenna_power_dbm'), None
    else:
        region, power, cap = radio.get('region_code'), radio.get('antenna_power_dbm'), radio.get('max_conducted_dbm')
    tuning = prm.get('agent_tuning') if isinstance(prm.get('agent_tuning'), dict) else {}
    builtin = tuning.get('builtin_service') if isinstance(tuning.get('builtin_service'), dict) else {}
    gates = cfg.get('logical_gates') if isinstance(cfg.get('logical_gates'), list) else []
    first = gates[0] if gates and isinstance(gates[0], dict) else {}
    ants = first.get('antenna_ids') if isinstance(first.get('antenna_ids'), list) else []
    return {
        'config_version': cfg.get('config_version'),
        'agent_profile': prm.get('agent_profile'),
        'commissioned': prm.get('commissioned'),
        'radio_apply': bool(radio and radio.get('apply')),
        'region_code': region,
        'max_conducted_dbm': cap,
        'max_conducted_dbm_effective': cap if cap is not None else DEFAULT_MAX_CONDUCTED_DBM,
        'max_conducted_source': 'profil' if cap is not None else 'bawaan',
        'antenna_ids': list(ants),
        'antenna_power_dbm': copy.deepcopy(power) if isinstance(power, dict) else None,
        'antenna_connect_check': tuning.get('antenna_connect_check'),
        'antenna_connect_check_effective': tuning.get('antenna_connect_check') or 'block',
        'builtin_action': builtin.get('action'),
        'builtin_action_effective': builtin.get('action') or 'block',
    }


_ANY_VERSION = object()


def check_config(device: Dict[str, Any], cfg: Dict[str, Any]) -> None:
    """Semua pemeriksaan terbit profil TANPA menyimpan (dipakai `publish_config` dan pratinjau form RFID-D)."""
    if not isinstance(cfg, dict):
        fail(400, 'INVALID_DEVICECONFIG', 'Profil wajib objek JSON.')
    validate('DeviceConfig', cfg)
    if cfg['device_id'] != device['id'] or cfg['warehouse_id'] != device.get('warehouse_id') or cfg['device_type'] != 'fixed_reader':
        fail(400, 'IDENTITY_MISMATCH', 'Identitas profil harus mengikuti fixed reader dan gudangnya.')
    if device.get('type') not in ('gate', 'fixed_reader'):
        fail(400, 'WRONG_DEVICE_TYPE', 'Profil ini hanya untuk reader/gate.')
    if len(cfg['logical_gates']) != 1:
        fail(400, 'SINGLE_GATE_REQUIRED', 'Agent U300 saat ini menjalankan satu logical gate.')
    g = cfg['logical_gates'][0]
    if g['warehouse_id'] != cfg['warehouse_id'] or g['site_id'] != cfg['site_id']:
        fail(400, 'GATE_SCOPE', 'Lokasi dan gudang gate harus sesuai perangkat.')
    problem = params_mod.validate(g.get('passage_parameters') or {})
    if problem:
        fail(400, 'INVALID_GATE_PARAMETERS', problem)
    if not 1 <= cfg['policies']['gate_decision_validity_seconds'] <= 60:
        fail(400, 'INVALID_VALIDITY', 'Masa berlaku keputusan wajib 1 sampai 60 detik.')
    validate_agent_profile(cfg)        # I1 — profil yang pasti ditolak agent U300 tidak boleh terbit


async def publish_config(device: Dict[str, Any], cfg: Dict[str, Any], actor: Dict[str, Any],
                         meta: Optional[Dict[str, Any]] = None, expect_version: Any = _ANY_VERSION) -> Dict[str, Any]:
    """Terbitkan profil berversi (immutable). RFID-D: `meta` = catatan riwayat versi di baris `rfid_v2_configs` (nama
    pelaku, alasan, sumber form/json/pulihkan — tidak ikut dikirim ke agent); `expect_version` = versi aktif yang dilihat
    pengubah (versi aktif sudah berganti → 409 `CONFIG_CHANGED`, baris yang baru disisipkan dibuang)."""
    check_config(device, cfg)
    saved = copy.deepcopy(cfg)          # server tidak mengarang profil hardware yang belum dikomisikan
    saved.pop('server_time', None)
    key = digest([device['id'], cfg['config_version']])
    inserted = False
    try:
        await collection('rfid_v2_configs').insert_one({**(meta or {}), '_id': key, 'config': saved,
                                                        'actor_id': actor['id'], 'at': now(), 'device_id': device['id']})
        inserted = True
    except DuplicateKeyError:
        old = await collection('rfid_v2_configs').find_one({'_id': key})
        if old['config'] != saved:
            fail(409, 'IMMUTABLE_CONFIG', 'Versi yang sama tidak boleh diubah; terbitkan versi baru.')
    # AUD-MW-09 — profil V2 terbit = perangkat ber-protokol v2 → jalur lama /api/rfid/ingest ditutup.
    query: Dict[str, Any] = {'id': device['id']}
    if expect_version is not _ANY_VERSION:
        query['v2_config_version'] = expect_version   # None = belum pernah berprofil (kunci kosong/null)
    res = await collection('rfid_devices').update_one(query, {'$set': {
        'v2_config_version': cfg['config_version'], 'protocol': 'v2', 'protocol_at': now()}})
    if expect_version is not _ANY_VERSION and res.matched_count == 0:
        if inserted:
            await collection('rfid_v2_configs').delete_one({'_id': key})
        fail(409, 'CONFIG_CHANGED', 'Profil reader baru saja diubah orang lain — muat ulang lalu ulangi perubahan.')
    return {'request_id': str(uuid4()), 'server_time': now(), 'config_version': cfg['config_version']}


async def set_protocol(device: Dict[str, Any], protocol: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    if protocol not in PROTOCOLS:
        fail(400, 'INVALID_PROTOCOL', 'Protokol hanya legacy atau v2.')
    if protocol == 'v2' and not device.get('v2_config_version'):
        fail(409, 'CONFIG_REQUIRED', 'Terbitkan profil V2 dulu sebelum perangkat dipindah ke protokol v2.')
    await collection('rfid_devices').update_one({'id': device['id']}, {'$set': {
        'protocol': protocol, 'protocol_at': now(), 'protocol_by': actor.get('id')}})
    return {'device_id': device['id'], 'protocol': protocol}


def binding_sources(binding: Dict[str, Any]) -> List[Dict[str, Any]]:
    # Snapshot 0.4 tetap terbaca tanpa menulis ulang riwayat.
    return binding.get('sources') or [{'source_ref': binding['source_ref'], 'roll_ids': binding.get('roll_ids', [])}]


def binding_active(binding: Optional[Dict[str, Any]], params: Dict[str, Any]) -> bool:
    """Binding manual berlaku sampai dilepas atau kedaluwarsa (`manual_binding_ttl_s`, AUD-MW-15)."""
    if not binding or binding.get('released_at'):
        return False
    bound = parse_ts(binding.get('bound_at'))
    if not bound:
        return False
    return datetime.now(timezone.utc) - bound <= timedelta(seconds=int(params.get('manual_binding_ttl_s') or 0))


async def passage(device: Dict[str, Any], cfg: Dict[str, Any], gate_id: str, passage_id: str, mode: str,
                  simulated: bool = False) -> Dict[str, Any]:
    g = gate(cfg, gate_id)
    pid = digest([device['id'], passage_id])
    binding = await collection('rfid_v2_bindings').find_one({'_id': digest([device['id'], gate_id])})
    if not binding_active(binding, gate_params(g)):
        binding = None
    seed = {'device_id': device['id'], 'local_passage_id': passage_id, 'gate_id': gate_id,
            'warehouse_id': cfg['warehouse_id'], 'config_version': cfg['config_version'], 'mode': mode,
            'state': 'OPEN', 'event_count': 0, 'summary_count': 0, 'edge_count': 0, 'bytes': 0,
            'overflow': {k: 0 for k in KINDS}, 'binding': binding, 'created_at': now(), 'decision': None,
            'acknowledged': False, 'simulated': bool(simulated)}
    try:
        res = await collection('rfid_v2_passages').update_one({'_id': pid}, {'$setOnInsert': seed}, upsert=True)
        if res.upserted_id is not None:   # DS-T16 — lintasan BARU dibuat (bukan batch pengisi): sinyal umum sekali
            rfid_live.umum(rfid_live.LINTASAN_DIBUKA)
    except DuplicateKeyError:
        pass
    p = await collection('rfid_v2_passages').find_one({'_id': pid}, {'events': 0})
    if (p['gate_id'], p['config_version'], p['mode']) != (gate_id, cfg['config_version'], mode):
        fail(409, 'PASSAGE_CONTEXT_CHANGED', 'ID passage sudah digunakan dengan konteks berbeda.')
    return p


async def load_evidence(pid: str) -> Dict[str, List[Dict[str, Any]]]:
    out = {}
    for kind, name in KIND_COLLECTION.items():
        out[kind] = await collection(name).find({'passage': pid}, {'_id': 0}).sort('received_at', 1).to_list(CAPACITY[kind])
    out['overflow'] = await collection('rfid_v2_overflow').find({'passage': pid}, {'_id': 0}).sort('received_at', 1).to_list(5000)
    return out
