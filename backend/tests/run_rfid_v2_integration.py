"""Local real-Mongo/ASGI integration suite. Uses a fresh isolated database per run.
Run with MONGO_URL pointing at a disposable local Mongo instance; no production data.
"""
import asyncio
import copy
import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4

assert os.environ.get('MONGO_URL', '').startswith('mongodb://127.0.0.1:'), 'Local Mongo only'
os.environ['DB_NAME'] = 'kn_rfid_v2_test_' + uuid4().hex
sys.path.insert(0, str(Path(__file__).parents[1]))
from fastapi import FastAPI, HTTPException
from httpx import AsyncClient, ASGITransport
from db import db, client
from routers.rfid_v2 import router
from services import rfid_v2_service as s
from services.rfid_ingest_service import hash_device_key

FIXTURES = json.loads((Path(__file__).parent / 'fixtures/u300_contract.json').read_text())
passed = []


def check(condition, label):
    assert condition, label
    passed.append(label)
    print('PASS', label)


async def seed(n=1, typ='shipment'):
    suffix = uuid4().hex
    device = {'id': 'dev-' + suffix, 'type': 'fixed_reader', 'warehouse_id': 'wh-' + suffix,
              'enabled': True, 'api_key_hash': hash_device_key(suffix)}
    await db.rfid_devices.insert_one(copy.deepcopy(device))
    cfg = copy.deepcopy(FIXTURES['DeviceConfig'])
    cfg.update(device_id=device['id'], warehouse_id=device['warehouse_id'], site_id='site', config_version='v1')
    cfg['logical_gates'][0].update(logical_gate_id='gate', warehouse_id=device['warehouse_id'], site_id='site')
    await s.publish_config(device, cfg, {'id': 'operator'})
    device['v2_config_version'] = 'v1'
    ids = ['r-' + suffix + '-' + str(i) for i in range(n)]
    epcs = ['E2' + suffix[:18].upper() + f'{i:04X}' for i in range(n)]
    source = {'source_type': typ, 'source_id': 'src-' + suffix}
    so = 'so-' + suffix
    await db.sales_orders.insert_one({'id': so, 'status': 'in_progress', 'number': so})
    if typ == 'shipment':
        await db.shipments.insert_one({'id': source['source_id'], 'order_id': so, 'warehouse_id': device['warehouse_id'],
            'status': 'dispatched', 'rolls': [{'roll_id': rid} for rid in ids]})
    elif typ == 'wh_transfer':
        await db.warehouse_transfers.insert_one({'id': source['source_id'], 'source_warehouse_id': device['warehouse_id'],
            'dest_warehouse_id': 'dest', 'status': 'dispatched', 'items': [{'rolls': [{'roll_id': rid} for rid in ids]}]})
    else:
        await db.putaway_orders.insert_one({'id': source['source_id'], 'from_warehouse_id': device['warehouse_id'],
            'to_warehouse_id': 'dest', 'status': 'in_transit', 'items': [{'roll_id': rid} for rid in ids]})
    for rid, epc in zip(ids, epcs):
        roll = {'id': rid, 'warehouse_id': device['warehouse_id'], 'status': 'in_transit_sales' if typ == 'shipment' else 'in_transit_transfer',
                'reserved_ref': {'type': 'sales_order' if typ == 'shipment' else typ, 'id': so if typ == 'shipment' else source['source_id']}}
        if typ == 'putaway':
            roll['active_movement'] = {'type': 'putaway', 'id': source['source_id']}
        await db.inventory_rolls.insert_one(roll)
        await db.rfid_tags.insert_one({'epc': epc, 'roll_id': rid, 'status': 'active'})
    await s.bind_manifest(device, 'gate', source, 'out', {'id': 'operator'})
    return device, cfg, epcs, suffix


def lab_profile(cfg):
    """Profil lab U300 terkomisi: cadangan RF tanpa photo-eye, 1 antena, tanpa lampu (Lampiran A review ERP 10 Des)."""
    c = copy.deepcopy(cfg)
    prm = c['hardware_profile']['parameters']
    prm.update(agent_profile='kn-u300-v1', commissioned=True, antenna_positions={'1': 'atas'},
               radio={'apply': True, 'region_code': 63, 'antenna_power_dbm': {'1': 15},
                      'gen2': {'query_session': 0, 'query_target': 0}},
               agent_tuning={'sensor_stuck_ms': 12000, 'builtin_service': {'ports': [9160, 9260], 'action': 'block'}})
    c['limits'] = {'max_events': 100, 'max_body_bytes': 512000, 'max_queue_bytes': 64000000}
    c['logical_gates'][0].update(antenna_ids=['1'], sensor_bindings={}, indicators={'enabled': False},
                                 passage_parameters={'rf_fallback_group_size': 1, 'rf_fallback_review': False})
    return c


async def agent_profile_cases():
    """I1 — profil `kn-u300-v1` diperiksa setara Config.java agent saat terbit (400 INVALID_AGENT_PROFILE + field);
    profil yang bukan kn-u300-v1 tidak terdampak."""
    dev, cfg, _, _ = await seed()
    n = [0]

    async def publish(mutate):
        n[0] += 1
        c = lab_profile(cfg)
        c['config_version'] = f'i1-{n[0]}'
        mutate(c)
        return await s.publish_config(dev, c, {'id': 'operator'})

    async def rejected(mutate, field, label):
        try:
            await publish(mutate)
        except HTTPException as exc:
            d = exc.detail
            check(exc.status_code == 400 and d['code'] == 'INVALID_AGENT_PROFILE' and not d['retryable']
                  and d['details']['field'] == field and field in d['message'], 'I1 ' + label)
        else:
            raise AssertionError('I1 ' + label + ': accepted')

    prm = lambda c: c['hardware_profile']['parameters']   # noqa: E731
    gate0 = lambda c: c['logical_gates'][0]   # noqa: E731
    hp = 'hardware_profile.parameters'
    ok = await publish(lambda c: None)
    check(ok['config_version'] == f'i1-{n[0]}', 'I1 commissioned lab profile (RF-only, 1 antenna) accepted')
    check((await publish(lambda c: (gate0(c).update(antenna_ids=['1', '2'], sensor_bindings={
        'a': 'GPI1', 'b': 'GPI2', 'active_state': 1, 'mode': 'through_beam'}, indicators={
        'enabled': True, 'active_high': True, 'green_output': 1, 'yellow_output': 2, 'red_output': 3, 'buzzer_output': 4}),
        prm(c)['antenna_positions'].update({'2': 'kiri'}), prm(c)['radio']['antenna_power_dbm'].update({'2': 16}))))
          ['config_version'] == f'i1-{n[0]}', 'I1 two antennas + photo-eye pair + indicators accepted')
    await rejected(lambda c: prm(c).update(commissioned=False), f'{hp}.commissioned', 'commissioned=false rejected')
    await rejected(lambda c: prm(c).pop('commissioned'), f'{hp}.commissioned', 'missing commissioned rejected')
    await rejected(lambda c: prm(c)['radio'].update(region_code=-1), f'{hp}.radio.region_code', 'region < 0 rejected')
    await rejected(lambda c: prm(c)['radio'].pop('region_code'), f'{hp}.radio.region_code', 'missing region rejected')
    await rejected(lambda c: prm(c)['radio']['antenna_power_dbm'].update({'1': 34}), f'{hp}.radio.antenna_power_dbm.1',
                   'power 34 dBm rejected')
    await rejected(lambda c: prm(c)['radio']['antenna_power_dbm'].update({'1': -1}), f'{hp}.radio.antenna_power_dbm.1',
                   'power -1 (uncommissioned) rejected')
    await rejected(lambda c: (gate0(c).update(antenna_ids=['1', '2']), prm(c)['antenna_positions'].update({'2': 'kiri'})),
                   f'{hp}.radio.antenna_power_dbm.2', 'power missing for one antenna rejected')
    await rejected(lambda c: gate0(c).update(antenna_ids=['1', '2']), f'{hp}.antenna_positions',
                   'missing antenna position rejected')
    await rejected(lambda c: prm(c)['antenna_positions'].update({'4': 'kanan'}), f'{hp}.antenna_positions.4',
                   'position for unused port rejected')
    await rejected(lambda c: prm(c)['antenna_positions'].update({'1': 'bawah'}), f'{hp}.antenna_positions.1',
                   'unknown position rejected')
    await rejected(lambda c: gate0(c).update(antenna_ids=['17']), 'logical_gates[0].antenna_ids',
                   'antenna id outside 1..16 rejected')
    await rejected(lambda c: gate0(c).update(sensor_bindings={'a': 'GPI1'}), 'logical_gates[0].sensor_bindings',
                   'half photo-eye pair (A only) rejected')
    await rejected(lambda c: gate0(c).update(sensor_bindings={'a': 'GPI1', 'b': 'GPI1'}), 'logical_gates[0].sensor_bindings',
                   'photo-eye A = B rejected')
    await rejected(lambda c: gate0(c).update(sensor_bindings={'a': 'GPI1', 'b': 'GPI5'}), 'logical_gates[0].sensor_bindings.b',
                   'photo-eye pin outside GPI1..4 rejected')
    await rejected(lambda c: c['limits'].update(max_body_bytes=1024), 'limits.max_body_bytes', 'max_body_bytes 1024 rejected')
    await rejected(lambda c: c['limits'].update(max_body_bytes=1_000_001), 'limits.max_body_bytes',
                   'max_body_bytes > 1000000 rejected')
    await rejected(lambda c: gate0(c).update(indicators={'enabled': True, 'active_high': True, 'green_output': 1,
                                                         'red_output': 1}),
                   'logical_gates[0].indicators.green_output', 'indicator outputs must differ')
    await rejected(lambda c: prm(c)['agent_tuning'].update(ring_buffer_ms=3500), f'{hp}.agent_tuning.ring_buffer_ms',
                   'ring_buffer_ms < pre_buffer_ms + 1000 rejected')
    await rejected(lambda c: prm(c)['radio'].update(gen2={'session': 0}), f'{hp}.radio.gen2.session',
                   'unknown Gen2 key rejected')
    await rejected(lambda c: gate0(c).update(enabled=False), 'logical_gates[0].enabled', 'disabled gate rejected')
    await rejected(lambda c: prm(c)['agent_tuning']['builtin_service'].update(action='abaikan'),
                   f'{hp}.agent_tuning.builtin_service.action', 'unknown builtin_service action rejected')
    # review T3 M3 — aturan Config.java yang belum tercakup di atas (lintasan, tuning, sensor, indikator, batas transport)
    pp = lambda c: gate0(c).setdefault('passage_parameters', {})   # noqa: E731
    tun = lambda c: prm(c)['agent_tuning']   # noqa: E731
    sb = lambda c, **kv: gate0(c).update(sensor_bindings=kv)   # noqa: E731
    fg, fpp, ft, fi = 'logical_gates[0].sensor_bindings', 'logical_gates[0].passage_parameters', f'{hp}.agent_tuning',         'logical_gates[0].indicators'
    fr, flt = f'{hp}.radio', {'bank': 1, 'ptr': 32, 'len': 96, 'data': 'E280'}
    for label, mutate, field in (
        ('max_queue_bytes 1000', lambda c: c['limits'].update(max_queue_bytes=1000), 'limits.max_queue_bytes'),
        ('idle close 400 ms', lambda c: c['policies'].update(passage_idle_close_milliseconds=400),
         'policies.passage_idle_close_milliseconds'),
        ('entry_timeout = max_passage', lambda c: pp(c).update(entry_timeout_ms=30000), fpp),
        ('tail ≥ max_passage', lambda c: pp(c).update(max_passage_ms=5000, entry_timeout_ms=1000, tail_ms=6000), fpp),
        ('> 400 bucket', lambda c: pp(c).update(bucket_ms=50, max_passage_ms=120000), f'{fpp}.bucket_ms'),
        ('min_block < gpi_poll', lambda c: pp(c).update(min_block_ms=10), f'{fpp}.min_block_ms'),
        ('sensor_stuck < entry_timeout', lambda c: tun(c).update(sensor_stuck_ms=9000), f'{ft}.sensor_stuck_ms'),
        ('tuning gpi_poll 200', lambda c: tun(c).update(gpi_poll_ms=200), f'{ft}.gpi_poll_ms'),
        ('tuning yellow_hold 100', lambda c: tun(c).update(yellow_hold_ms=100), f'{ft}.yellow_hold_ms'),
        ('builtin_service.action null', lambda c: tun(c)['builtin_service'].update(action=None),
         f'{ft}.builtin_service.action'),
        ('builtin_service.ports non-numeric', lambda c: tun(c)['builtin_service'].update(ports=['x']),
         f'{ft}.builtin_service.ports'),
        ('Gen2 q 300', lambda c: prm(c)['radio'].update(gen2={'q': 300}), f'{hp}.radio.gen2.q'),
        ('antenna_ids empty', lambda c: gate0(c).update(antenna_ids=[]), 'logical_gates[0].antenna_ids'),
        ('no radio and no expected_*', lambda c: prm(c).pop('radio'), f'{hp}.expected_region_code'),
        ('photo-eye pins null', lambda c: sb(c, a=None, b=None), f'{fg}.a'),
        ('photo-eye pin 0', lambda c: sb(c, a=0), f'{fg}.a'),
        ('photo-eye mode null', lambda c: sb(c, a='GPI1', b='GPI2', mode=None), f'{fg}.mode'),
        ('photo-eye mode reflective', lambda c: sb(c, a='GPI1', b='GPI2', mode='reflective'), f'{fg}.mode'),
        ('photo-eye active_state 2', lambda c: sb(c, a='GPI1', b='GPI2', active_state=2), f'{fg}.active_state'),
        ('bidirectional without sensors', lambda c: gate0(c).update(direction='bidirectional'), fg),
        ('bidirectional debounce 5', lambda c: (gate0(c).update(direction='bidirectional'),
                                                sb(c, a='GPI1', b='GPI2', debounce_ms=5)), f'{fg}.debounce_ms'),
        ('bidirectional window > max_passage', lambda c: (gate0(c).update(direction='bidirectional'),
                                                          sb(c, a='GPI1', b='GPI2', sequence_window_ms=40000)),
         f'{fg}.sequence_window_ms'),
        ('indicators active-low', lambda c: gate0(c).update(indicators={'enabled': True, 'active_high': False,
                                                                        'green_output': 1, 'red_output': 2}),
         f'{fi}.active_high'),
        ('indicator red output 5', lambda c: gate0(c).update(indicators={'enabled': True, 'active_high': True,
                                                                         'green_output': 1, 'red_output': 5}),
         f'{fi}.red_output'),
        # sinkron agent Tugas 2 (review T2 I-1): batas daya konduksi, cek sambungan antena
        ('power 17 dBm above default cap 16', lambda c: prm(c)['radio']['antenna_power_dbm'].update({'1': 17}),
         f'{hp}.radio.antenna_power_dbm.1'),
        ('power 33 dBm without cap', lambda c: prm(c)['radio']['antenna_power_dbm'].update({'1': 33}),
         f'{hp}.radio.antenna_power_dbm.1'),
        ('power above profile cap 14', lambda c: prm(c)['radio'].update(max_conducted_dbm=14),
         f'{hp}.radio.antenna_power_dbm.1'),
        ('power above cap on second antenna', lambda c: (gate0(c).update(antenna_ids=['1', '2']),
                                                         prm(c)['antenna_positions'].update({'2': 'kiri'}),
                                                         prm(c)['radio']['antenna_power_dbm'].update({'2': 20})),
         f'{hp}.radio.antenna_power_dbm.2'),
        ('cap null = default 16', lambda c: prm(c)['radio'].update(max_conducted_dbm=None,
                                                                   antenna_power_dbm={'1': 17}),
         f'{hp}.radio.antenna_power_dbm.1'),
        ('cap 34', lambda c: prm(c)['radio'].update(max_conducted_dbm=34), f'{hp}.radio.max_conducted_dbm'),
        # RFID-D — plafon pemilik 30 dBm (ERP lebih ketat dari agent 0–33)
        ('cap 31 above owner max 30', lambda c: prm(c)['radio'].update(max_conducted_dbm=31),
         f'{hp}.radio.max_conducted_dbm'),
        ('power 33 dBm with cap 33 (above owner max 30)',
         lambda c: prm(c)['radio'].update(max_conducted_dbm=33, antenna_power_dbm={'1': 33}),
         f'{hp}.radio.max_conducted_dbm'),
        ('cap -1', lambda c: prm(c)['radio'].update(max_conducted_dbm=-1), f'{hp}.radio.max_conducted_dbm'),
        ('cap 16.5', lambda c: prm(c)['radio'].update(max_conducted_dbm=16.5), f'{hp}.radio.max_conducted_dbm'),
        ('cap as text', lambda c: prm(c)['radio'].update(max_conducted_dbm='16'), f'{hp}.radio.max_conducted_dbm'),
        ('legacy expected_* power above default cap', lambda c: (prm(c).pop('radio'), prm(c).update(
            expected_region_code=63, expected_antenna_power_dbm={'1': 20})), f'{hp}.expected_antenna_power_dbm.1'),
        ('antenna_connect_check ignore', lambda c: tun(c).update(antenna_connect_check='ignore'),
         f'{ft}.antenna_connect_check'),
        ('antenna_connect_check BLOCK (case)', lambda c: tun(c).update(antenna_connect_check='BLOCK'),
         f'{ft}.antenna_connect_check'),
        ('antenna_connect_check number', lambda c: tun(c).update(antenna_connect_check=1), f'{ft}.antenna_connect_check'),
        ('builtin_service.ports boolean', lambda c: tun(c)['builtin_service'].update(ports=[True]),
         f'{ft}.builtin_service.ports'),
        ('builtin_service.ports null element', lambda c: tun(c)['builtin_service'].update(ports=[None]),
         f'{ft}.builtin_service.ports'),
        ('builtin_service.ports non-ASCII digits',
         lambda c: tun(c)['builtin_service'].update(ports=['\u0669\u0661\u0666\u0660']),
         f'{ft}.builtin_service.ports'),
        # review akhir M-11 \u2014 aturan waktu-jalan RadioSetup.apply (dulu lolos terbit, agent fault saat start)
        ('filter without apply', lambda c: prm(c)['radio'].update(apply=False, filter=dict(flt)), f'{fr}.filter'),
        ('filter with apply missing', lambda c: (prm(c)['radio'].pop('apply'), prm(c)['radio'].update(filter=dict(flt))),
         f'{fr}.filter'),
        ('filter empty object', lambda c: prm(c)['radio'].update(filter={}), f'{fr}.filter.bank'),
        ('filter without data', lambda c: prm(c)['radio'].update(filter={'bank': 1, 'ptr': 32, 'len': 96}),
         f'{fr}.filter.data'),
        ('filter len as text', lambda c: prm(c)['radio'].update(filter={**flt, 'len': '96'}), f'{fr}.filter.len'),
        ('filter data as number', lambda c: prm(c)['radio'].update(filter={**flt, 'data': 1234}), f'{fr}.filter.data'),
        ('tag_focus text "false"', lambda c: prm(c)['radio'].update(tag_focus='false'), f'{fr}.tag_focus'),
        ('tag_focus 0', lambda c: prm(c)['radio'].update(tag_focus=0), f'{fr}.tag_focus'),
        ('fast_id text "true"', lambda c: prm(c)['radio'].update(fast_id='true'), f'{fr}.fast_id'),
        ('rf_link text', lambda c: prm(c)['radio'].update(rf_link='2'), f'{fr}.rf_link'),
        ('rf_link fraction', lambda c: prm(c)['radio'].update(rf_link=1.5), f'{fr}.rf_link'),
    ):
        await rejected(mutate, field, label + ' rejected')
    for label, mutate in (
        ('power 0 and 16 dBm (default cap)', lambda c: (gate0(c).update(antenna_ids=['1', '2']),
                                                        prm(c)['antenna_positions'].update({'2': 'kiri'}),
                                                        prm(c)['radio']['antenna_power_dbm'].update({'1': 0, '2': 16}))),
        ('power 30 dBm with cap 30 (owner max)',
         lambda c: prm(c)['radio'].update(max_conducted_dbm=30, antenna_power_dbm={'1': 30})),
        ('power 14 dBm with cap 14', lambda c: prm(c)['radio'].update(max_conducted_dbm=14, antenna_power_dbm={'1': 14})),
        ('cap null = default 16 (16 dBm)', lambda c: prm(c)['radio'].update(max_conducted_dbm=None,
                                                                            antenna_power_dbm={'1': 16})),
        ('antenna_connect_check block', lambda c: tun(c).update(antenna_connect_check='block')),
        ('antenna_connect_check warn', lambda c: tun(c).update(antenna_connect_check='warn')),
        ('antenna_connect_check null = block', lambda c: tun(c).update(antenna_connect_check=None)),
        ('builtin_service.action block_after_init', lambda c: tun(c)['builtin_service'].update(action='block_after_init')),
        ('builtin_service.ports numeric text/fraction (agent getInt)',
         lambda c: tun(c)['builtin_service'].update(ports=['9160', 9260.0])),
        ('max_body_bytes 2048', lambda c: c['limits'].update(max_body_bytes=2048)),
        ('max_body_bytes 1000000', lambda c: c['limits'].update(max_body_bytes=1_000_000)),
        ('bidirectional with A+B', lambda c: (gate0(c).update(direction='bidirectional'), sb(c, a='GPI1', b='GPI2'))),
        ('indicators without yellow/buzzer', lambda c: gate0(c).update(indicators={'enabled': True, 'active_high': True,
                                                                                   'green_output': 1, 'red_output': 2})),
        ('empty-string pins = RF-only', lambda c: sb(c, a='', b='')),
        ('unknown tuning key ignored', lambda c: tun(c).update(kunci_baru_agent=1)),
        ('builtin_service.ports not a list (agent default)', lambda c: tun(c)['builtin_service'].update(ports='9160')),
        # review akhir M-11 / I-2 (opsi profil-lab)
        ('tag_focus/fast_id null = not touched (profil-lab default)',
         lambda c: prm(c)['radio'].update(tag_focus=None, fast_id=None, rf_link=None, filter=None)),
        ('tag_focus true + fast_id false', lambda c: prm(c)['radio'].update(tag_focus=True, fast_id=False)),
        ('filter with apply true + bank/ptr/len/data', lambda c: prm(c)['radio'].update(filter=dict(flt))),
        ('filter not an object (agent optJSONObject ignores it)', lambda c: prm(c)['radio'].update(filter='abaikan')),
        ('rf_link integer', lambda c: prm(c)['radio'].update(rf_link=2)),
        ('builtin_service.action warn', lambda c: tun(c)['builtin_service'].update(action='warn')),
        ('rssi_default_strong_dbm -120 (profil-lab --rssi-kuat)', lambda c: pp(c).update(rssi_default_strong_dbm=-120)),
        ('rssi_default_strong_dbm 0 (profil-lab --rssi-kuat)', lambda c: pp(c).update(rssi_default_strong_dbm=0)),
    ):
        check((await publish(mutate))['config_version'] == f'i1-{n[0]}', 'I1 ' + label + ' accepted')
    # profil 0.4 tanpa `radio`: agent memakai expected_* (verifikasi saja)
    check((await publish(lambda c: (prm(c).pop('radio'), prm(c).update(expected_region_code=63,
                                                                         expected_antenna_power_dbm={'1': 15}))))
          ['config_version'] == f'i1-{n[0]}', 'I1 legacy expected_region_code/expected_antenna_power_dbm accepted')
    # profil yang bukan kn-u300-v1 tidak terdampak (tanpa komisioning/radio/posisi)
    bare = lambda c: (prm(c).clear(), prm(c).update(commissioned=False))   # noqa: E731
    check((await publish(bare))['config_version'] == f'i1-{n[0]}', 'I1 profile without agent_profile unaffected')
    check((await publish(lambda c: (bare(c), prm(c).update(agent_profile='lain-v9'))))['config_version'] == f'i1-{n[0]}',
          'I1 other agent_profile unaffected')
    # jalur parameter lintasan berversi (POST …/gate-parameters) ikut diperiksa: pre_buffer 9500 > ring_buffer 10000 − 1000
    dev['v2_config_version'] = 'i1-1'
    try:
        await s.publish_gate_parameters(dev, 'gate', 'i1-gp', {'pre_buffer_ms': 9500}, {'id': 'operator'})
    except HTTPException as exc:
        check(exc.detail['code'] == 'INVALID_AGENT_PROFILE' and exc.detail['details']['field'] == f'{hp}.agent_tuning.ring_buffer_ms',
              'I1 gate-parameters version also validated')
    else:
        raise AssertionError('I1 gate-parameters accepted')


def batch(cfg, epcs, mode='live', pid=None):
    pid = pid or uuid4().hex
    b = {'schema_version': 2, 'batch_id': uuid4().hex, 'mode': mode, 'config_version': 'v1',
         'context': {'kind': 'gate', 'logical_gate_id': 'gate', 'local_passage_id': pid}, 'events': []}
    for epc in epcs:
        b['events'].append({'event_id': uuid4().hex, 'raw_epc': epc, 'epc': epc, 'captured_at': s.now(),
                            'time_quality': 'synced', 'antenna': '1', 'rssi_dbm': -45})
    c = {'logical_gate_id': 'gate', 'config_version': 'v1', 'mode': mode, 'closing_captured_at': s.now(),
         'boundary_reason': 'idle_timeout', 'last_event_id': b['events'][-1]['event_id'], 'observed_event_count': len(epcs),
         'capture_complete': True, 'direction': 'out', 'direction_evidence': {'source': 'fixed_profile',
         'profile_binding_id': cfg['hardware_profile_id'], 'sensor_sequence': []}}
    return b, c


async def run():
    await db.command('ping')
    await s.ensure_indexes()
    app = FastAPI()
    app.include_router(router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://local.test') as http:
        dev, cfg, epcs, token = await seed(2)
        headers = {'X-Device-Key': token}
        response = await http.get('/api/rfid/v2/device/config', headers=headers)
        check(response.status_code == 200, 'real device-key config route')
        s.validate('DeviceConfig', response.json())
        check((await http.get('/api/rfid/v2/device/gate-state', headers=headers, params={'logical_gate_id': 'other-gate'})).status_code == 403, 'device cannot read unbound gate')
        changed_cfg = copy.deepcopy(cfg); changed_cfg['policies']['retry_initial_seconds'] += 1
        try: await s.publish_config(dev, changed_cfg, {'id': 'operator'})
        except Exception as exc: check(exc.status_code == 409, 'published config immutable')
        else: raise AssertionError('config mutated')
        check((await http.post('/api/rfid/v2/events', headers={**headers, 'Content-Type': 'application/json'}, content='{"bad": NaN}')).status_code == 400, 'nonfinite JSON rejected')
        check((await http.get('/api/rfid/v2/device/config')).status_code == 401, 'missing device key denied')
        check((await http.get('/api/rfid/v2/device/config', headers={'X-Device-Key': 'wrong'})).status_code == 401, 'wrong key denied')
        b, c = batch(cfg, epcs)
        path = '/api/rfid/v2/passages/' + b['context']['local_passage_id']
        response = await http.post('/api/rfid/v2/events', headers=headers, json=b)
        check(response.status_code == 200 and all(a['durable'] for a in response.json()['event_acks']), 'journaled per-event ACK')
        s.validate('EventsResponse', response.json())
        r = await http.post('/api/rfid/v2/events', headers=headers, json=b)
        check(all(a['status'] == 'duplicate' for a in r.json()['event_acks']), 'retry is durable duplicate')
        ch = {**headers, 'Idempotency-Key': 'close1'}
        response = await http.post(path + '/close', headers=ch, json=c)
        check(response.status_code == 200, 'close route returns decision')
        decision = response.json()
        check(decision['verdict'] == 'GREEN' and decision['counts']['matched'] == 2, 'full manifest GREEN')
        roll = await db.inventory_rolls.find_one({'warehouse_id': dev['warehouse_id']})
        check(roll['status'] == 'in_transit_sales' and not roll.get('gate_exit'), 'gate protocol does not mutate stock or legacy roll record')
        from services.gate_evaluator import evaluate
        check((await evaluate('out', dev['warehouse_id'], roll))['result'] == 'red', 'legacy evaluator respects V2 crossing')
        s.validate('GateDecision', decision)
        r = await http.post(path + '/close', headers=ch, json=c)
        check(r.json() == decision, 'same close preserves decision and expiry')
        conflict = copy.deepcopy(c); conflict['capture_complete'] = False
        check((await http.post(path + '/close', headers=ch, json=conflict)).status_code == 409, 'changed close rejected')
        changed = copy.deepcopy(b); changed['events'][0]['rssi_dbm'] = -66
        check((await http.post('/api/rfid/v2/events', headers=headers, json=changed)).status_code == 409, 'changed event payload rejected')
        other = copy.deepcopy(b); other['context']['local_passage_id'] = 'another'
        check((await http.post('/api/rfid/v2/events', headers=headers, json=other)).status_code == 409, 'event replay into other passage rejected')
        r = await http.get('/api/rfid/v2/device/gate-state', headers=headers, params={'logical_gate_id': 'gate', 'local_passage_id': b['context']['local_passage_id']})
        s.validate('GateState', r.json())
        check(r.json()['decision'] == decision, 'gate state returns stored passage decision')
        check((await http.post(path + '/acknowledge', headers=headers, json={'device_id': dev['id'], 'note': 'device cannot ack'})).status_code == 401, 'device key cannot acknowledge')
        recent, recent_close = batch(cfg, epcs)   # dibaca lagi di gate yang sama segera sesudahnya (bawaan muatan)
        await s.events(dev, recent)
        again = await s.close(dev, recent['context']['local_passage_id'], recent_close, 'recent')
        check(again['verdict'] == 'REVIEW' and 'PREVIOUS_PASSAGE_RECENT' in again['reason_codes'] and not again['latched'],
              'recent re-read on the same gate is yellow without latch (K-RFID-09)')
        await db.rfid_v2_crossings.update_many({'device_id': dev['id']}, {'$set': {'at': '2026-01-01T00:00:00Z'}})
        second, second_close = batch(cfg, epcs)   # klaim lama (di luar jendela) → replay sungguhan
        await s.events(dev, second)
        replay = await s.close(dev, second['context']['local_passage_id'], second_close, 'second')
        check(replay['verdict'] == 'RED' and replay['reason_code'] in ('REPLAY_CROSSING', 'REPLAY_EXIT'), 'second passage cannot reuse crossing')
        await s.acknowledge(dev, second['context']['local_passage_id'], 'checked by operator', {'id': 'operator'})
        check(not (await s.gate_state(dev, 'gate'))['latched'], 'operator acknowledge clears latch')
        check((await s.close(dev, second['context']['local_passage_id'], second_close, 'second'))['verdict'] == 'RED', 'acknowledge never changes verdict')
        await db.rfid_devices.update_one({'id': dev['id']}, {'$set': {'enabled': False}})
        check((await http.get('/api/rfid/v2/device/config', headers=headers)).status_code == 403, 'disabled reader denied')

    for scenario in ('missing', 'unknown', 'incomplete', 'backfill', 'wrong-direction', 'changed-manifest', 'pending', 'max-duration'):
        dev, cfg, epcs, _ = await seed(2)
        b, c = batch(cfg, epcs[:1] if scenario == 'missing' else epcs, mode='backfill' if scenario == 'backfill' else 'live')
        if scenario == 'unknown':
            b['events'][0].update(raw_epc='E2' + 'F' * 22, epc='E2' + 'F' * 22)
        if scenario == 'incomplete': c['capture_complete'] = False
        if scenario == 'wrong-direction': c['direction'] = 'in'
        if scenario == 'max-duration': c['boundary_reason'] = 'max_duration'
        await s.events(dev, b)
        if scenario == 'changed-manifest':
            await db.shipments.update_one({'warehouse_id': dev['warehouse_id']}, {'$set': {'rolls': [{'roll_id': 'changed'}]}})
        if scenario == 'pending':
            c['observed_event_count'] += 1
            try: await s.close(dev, b['context']['local_passage_id'], c, 'k')
            except Exception as exc: check(exc.status_code == 503, 'pending evidence is retryable'); continue
            raise AssertionError('pending accepted')
        d = await s.close(dev, b['context']['local_passage_id'], c, 'k')
        if scenario == 'missing':
            # PREP-D1 K-RFID-10 sesi dokumen bertahap: trip parsial hijau, sisa roll = pending (dinilai saat dokumen
            # ditutup). Agent 0.4 (DecisionPolicy.validGreen mensyaratkan pending = 0) tetap TIDAK menyalakan hijau.
            check(d['verdict'] == 'GREEN' and d['counts']['pending'] == 1 and not d['latched'],
                  'missing: partial trip green with pending remainder (no alarm)')
            continue
        check(d['verdict'] != 'GREEN' and not d['allow_live_signal'], scenario + ' cannot grant clearance')
    for typ in ('wh_transfer', 'putaway'):
        dev, cfg, epcs, _ = await seed(1, typ)
        b, c = batch(cfg, epcs)
        await s.events(dev, b)
        d = await s.close(dev, b['context']['local_passage_id'], c, 'k')
        check(d['verdict'] == 'GREEN', typ + ' real document evaluator')
    for scenario in ('linked-so', 'cancelled-linked-so', 'nonmember', 'inbound-transfer'):
        dev, cfg, epcs, _ = await seed(1, 'wh_transfer')
        tr = await db.warehouse_transfers.find_one({'source_warehouse_id': dev['warehouse_id']})
        roll = await db.inventory_rolls.find_one({'warehouse_id': dev['warehouse_id']})
        if scenario in ('linked-so', 'cancelled-linked-so'):
            so_id = 'commit-' + uuid4().hex
            await db.sales_orders.insert_one({'id': so_id, 'status': 'cancelled' if scenario == 'cancelled-linked-so' else 'in_progress'})
            await db.inventory_rolls.update_one({'id': roll['id']}, {'$set': {'reserved_ref': {'type': 'sales_order', 'id': so_id},
                'transfer_ref': {'type': 'wh_transfer', 'id': tr['id'], 'so_id': so_id}}})
        if scenario == 'nonmember':
            await db.warehouse_transfers.update_one({'id': tr['id']}, {'$set': {'items': [{'rolls': [{'roll_id': 'other'}]}]}})
            from services.gate_evaluator import evaluate
            check((await evaluate('out', dev['warehouse_id'], roll))['result'] == 'red', 'legacy transfer checks actual roll membership')
        if scenario == 'inbound-transfer':
            await db.warehouse_transfers.update_one({'id': tr['id']}, {'$set': {'source_warehouse_id': 'origin', 'dest_warehouse_id': dev['warehouse_id']}})
            cfg['config_version'] = 'v2'; cfg['logical_gates'][0]['direction'] = 'in'
            await s.publish_config(dev, cfg, {'id': 'operator'}); dev['v2_config_version'] = 'v2'
            await s.bind_manifest(dev, 'gate', {'source_type': 'wh_transfer', 'source_id': tr['id']}, 'in', {'id': 'operator'})
        b, c = batch(cfg, epcs)
        if scenario == 'inbound-transfer':
            b['config_version'] = c['config_version'] = 'v2'; c['direction'] = 'in'
        await s.events(dev, b)
        d = await s.close(dev, b['context']['local_passage_id'], c, 'k')
        check((d['verdict'] == 'GREEN') == (scenario in ('linked-so', 'inbound-transfer')), scenario + ' correct clearance')
    dev, cfg, epcs, _ = await seed()
    b, c = batch(cfg, epcs)
    responses = await asyncio.gather(*[s.events(dev, b) for _ in range(8)])
    check(sum(r['event_acks'][0]['status'] == 'accepted' for r in responses) == 1, '8 concurrent uploads persist once')
    results = await asyncio.gather(*[s.close(dev, b['context']['local_passage_id'], c, 'k') for _ in range(8)])
    check(len({d['decision_id'] for d in results}) == 1, '8 concurrent closes return one durable decision')
    for scenario in ('old-config', 'expired-close', 'unsynced', 'late-binding', 'bad-antenna', 'invalid-epc'):
        dev, cfg, epcs, _ = await seed()
        b, c = batch(cfg, epcs)
        if scenario == 'expired-close': c['closing_captured_at'] = (datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat()
        if scenario == 'unsynced': b['events'][0]['time_quality'] = 'unsynced'
        if scenario == 'late-binding': b['events'][0]['captured_at'] = (datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat()
        if scenario == 'bad-antenna': b['events'][0]['antenna'] = '8'
        if scenario == 'invalid-epc': b['events'][0].update(raw_epc='INVALID', epc=None)
        ack = await s.events(dev, b)
        if scenario in ('bad-antenna', 'invalid-epc'):
            check(ack['event_acks'][0]['status'] == 'quarantined' and ack['event_acks'][0]['durable'], scenario + ' retained as quarantine')
        if scenario == 'old-config':
            revised = copy.deepcopy(cfg); revised['config_version'] = 'v2'
            await s.publish_config(dev, revised, {'id': 'operator'})
        d = await s.close(dev, b['context']['local_passage_id'], c, 'k')
        check(not d['allow_live_signal'] and d['verdict'] != 'GREEN', scenario + ' fails closed')
        late = copy.deepcopy(b); late['events'][0]['event_id'] = uuid4().hex
        try: await s.events(dev, late)
        except Exception as exc: check(exc.status_code == 409, scenario + ' closed passage rejects late new event')
        else: raise AssertionError('late event accepted')
    await agent_profile_cases()
    print(json.dumps({'passed': len(passed), 'database': os.environ['DB_NAME'], 'cases': passed}, indent=2))
    client.close()


if __name__ == '__main__':
    asyncio.run(run())
