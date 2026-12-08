"""Hub sinyal "data seketika" (DS) — dalam proses.

Hub hanya melihat proses tempat ia hidup. Produksi menjalankan SATU proses uvicorn, jadi
semua publish dan semua pelanggan bertemu di hub yang sama. Bila kelak dijalankan dengan
beberapa worker, hub ini tidak cukup: sinyal harus lewat Redis atau koleksi Mongo
ber-batas (capped) — itu proyek terpisah, bukan bagian dari modul ini.

Alur: `publish()` (sinkron) menaruh sinyal ke wadah gabung; dalam 250 ms sinyal dengan
kunci sama (topik, PT, exact, user_ids, kind) digabung jadi satu event. `flush()` memberi
nomor `seq`, menyimpan event ke penyangga cincin, lalu membagikannya ke antrean tiap
pelanggan yang berhak. Isi event hanya nama topik dan id; data bisnis tidak lewat sini.
"""
import asyncio
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Deque, Dict, Iterable, List, Optional, Set, Tuple
from uuid import uuid4

HEARTBEAT_S = 20      # detak SSE
COALESCE_S = 0.25     # jendela gabung sinyal
QUEUE_MAX = 100       # antrean per koneksi
RING_MAX = 500        # penyangga cincin sinyal terakhir
IDS_MAX = 50          # lebih dari ini `ids` dikosongkan ("banyak")
REAUTH_S = 60         # hitung ulang cakupan pelanggan
RATE_WINDOW_S = 60    # jendela hitung sinyal per menit

_WIB = timezone(timedelta(hours=7))


@dataclass
class Subscriber:
    sid: str
    user_id: str
    entities: Set[str]
    kind: str
    topics: Optional[Set[str]]
    queue: asyncio.Queue
    closed_reason: Optional[str] = None


class _Pending:
    """Sinyal yang menunggu digabung."""

    __slots__ = ("topics", "entity_ids", "exact", "user_ids", "kind", "ids", "banyak", "actor",
                 "origin", "scope", "scope_semua", "timer")

    def __init__(self, topics, entity_ids, exact, user_ids, kind):
        self.topics = topics
        self.entity_ids = entity_ids
        self.exact = exact
        self.user_ids = user_ids
        self.kind = kind
        self.ids: List[str] = []
        self.banyak = False
        self.actor = None
        self.origin: Optional[str] = None
        self.scope: Set[str] = set()
        self.scope_semua = False
        self.timer = None


class LiveBus:
    def __init__(self) -> None:
        self._subs: Dict[str, Subscriber] = {}
        self._pending: Dict[tuple, _Pending] = {}
        # (event, user_ids, generic_scope) — event persis seperti yang dikirim ke pelanggan
        self._ring: Deque[Tuple[dict, Tuple[str, ...], Optional[Set[str]]]] = deque(maxlen=RING_MAX)
        self._seq = 0
        self._overflow = 0
        self._rules = {"1": 0, "2": 0, "3": 0, "4": 0}
        self._flush_times: Deque[float] = deque()
        self._loop: Optional[asyncio.AbstractEventLoop] = None  # loop terakhir yang terlihat

    # ---- pelanggan -------------------------------------------------------------------
    def subscribe(self, user_id: str, entities: Iterable[str], kind: str = "web",
                  topics: Optional[Iterable[str]] = None) -> Subscriber:
        sub = Subscriber(sid=uuid4().hex, user_id=user_id, entities=set(entities), kind=kind,
                         topics=set(topics) if topics else None, queue=asyncio.Queue(maxsize=QUEUE_MAX))
        self._subs[sub.sid] = sub
        self._catat_loop()
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self._subs.pop(sub.sid, None)

    def set_scope(self, sub: Subscriber, entities: Iterable[str]) -> None:
        sub.entities = set(entities)

    # ---- penerbitan ------------------------------------------------------------------
    def _catat_loop(self) -> Optional[asyncio.AbstractEventLoop]:
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            return self._loop
        return None

    def publish(self, topics, *, entity_ids=(), exact=True, generic_scope=None, ids=(), actor=None,
                origin="", kind="", user_ids=(), rule=0) -> None:
        """Sinkron. Dari thread tanpa loop, kerja dialihkan ke loop yang pernah terlihat
        (call_soon_threadsafe) supaya wadah gabung hanya disentuh satu thread."""
        if self._catat_loop() is None and self._loop is not None and not self._loop.is_closed():
            try:
                self._loop.call_soon_threadsafe(
                    lambda: self._publish(topics, entity_ids, exact, generic_scope, ids, actor,
                                          origin, kind, user_ids, rule))
                return
            except RuntimeError:  # loop sudah tutup
                pass
        self._publish(topics, entity_ids, exact, generic_scope, ids, actor, origin, kind, user_ids, rule)

    def _publish(self, topics, entity_ids, exact, generic_scope, ids, actor, origin, kind, user_ids, rule) -> None:
        if rule in (1, 2, 3, 4):
            self._rules[str(rule)] += 1
        ent = tuple(sorted(set(entity_ids))) if exact else ()
        key = (tuple(sorted(set(topics))), ent, bool(exact), tuple(sorted(set(user_ids))), kind)
        p = self._pending.get(key)
        if p is None:
            p = _Pending(key[0], ent, bool(exact), key[3], kind)
            self._pending[key] = p
        if p.timer is None:  # coba lagi tiap publish bila sebelumnya tak ada loop
            loop = self._catat_loop()
            if loop is not None:
                p.timer = loop.call_later(COALESCE_S, self._flush_key, key)
        if exact:
            for i in ids:
                if i not in p.ids:
                    p.ids.append(i)
            if len(p.ids) > IDS_MAX:
                p.banyak = True
            if actor is not None:
                p.actor = actor
            if p.origin is None:
                p.origin = origin or ""
            elif p.origin != (origin or ""):
                p.origin = ""
        else:
            if generic_scope is None:
                p.scope_semua = True
            else:
                p.scope.update(generic_scope)

    def _flush_key(self, key) -> None:
        p = self._pending.pop(key, None)
        if p is None:
            return
        if p.timer is not None:
            p.timer.cancel()
        self._seq += 1
        exact = p.exact
        event = {
            "seq": self._seq,
            "topics": list(p.topics),
            "entity_ids": list(p.entity_ids) if exact else [],
            "exact": exact,
            "ids": [] if (p.banyak or not exact) else list(p.ids),
            "actor": p.actor if exact else None,
            "origin": (p.origin or "") if exact else "",
            "kind": p.kind,
            "at": datetime.now(_WIB).isoformat(),
        }
        scope = None if (exact or p.scope_semua) else set(p.scope)
        self._ring.append((event, p.user_ids, scope))
        now = time.monotonic()
        self._flush_times.append(now)
        self._pangkas(now)
        for sub in list(self._subs.values()):
            if sub.closed_reason is None and self._wants(sub, event, p.user_ids, scope):
                try:
                    sub.queue.put_nowait(event)
                except asyncio.QueueFull:
                    sub.closed_reason = "restart"
                    self._overflow += 1
                    self._subs.pop(sub.sid, None)
                    self._bangunkan(sub)

    def _pangkas(self, now: float) -> None:
        batas = now - RATE_WINDOW_S
        while self._flush_times and self._flush_times[0] < batas:
            self._flush_times.popleft()

    @staticmethod
    def _bangunkan(sub: Subscriber) -> None:
        """Kosongkan antrean lalu beri penanda `None` supaya pembaca yang menunggu bangun."""
        while True:
            try:
                sub.queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        sub.queue.put_nowait(None)

    async def flush(self) -> None:
        for key in list(self._pending):
            self._flush_key(key)

    @staticmethod
    def _wants(sub: Subscriber, event: dict, user_ids, scope) -> bool:
        if user_ids and sub.user_id not in user_ids:
            return False
        if sub.topics and not (sub.topics & set(event["topics"])):
            return False
        if event["exact"]:
            return bool(set(event["entity_ids"]) & sub.entities)
        return scope is None or bool(scope & sub.entities)

    # ---- pemulihan & penutupan -------------------------------------------------------
    @property
    def last_seq(self) -> int:
        return self._seq

    def since(self, seq: int, sub: Optional[Subscriber] = None) -> Optional[List[dict]]:
        """Event dengan seq > `seq`, terlama dulu; None bila ada yang sudah terbuang/tak dikenal.
        Dengan `sub`, hanya event yang berhak diterima pelanggan itu (aturan sama dengan pengiriman)."""
        if seq > self._seq:
            return None  # nomor dari proses sebelumnya (backend restart)
        if seq == self._seq:
            return []
        if not self._ring or seq < self._ring[0][0]["seq"] - 1:
            return None
        return [ev for ev, u, sc in self._ring
                if ev["seq"] > seq and (sub is None or self._wants(sub, ev, u, sc))]

    async def close_all(self, reason: str) -> None:
        subs = list(self._subs.values())
        self._subs.clear()
        for sub in subs:
            sub.closed_reason = reason
            self._bangunkan(sub)  # penanda akhir `None` membangunkan pembaca antrean

    def stats(self) -> dict:
        self._pangkas(time.monotonic())
        by_kind: Dict[str, int] = {}
        for s in self._subs.values():
            by_kind[s.kind] = by_kind.get(s.kind, 0) + 1
        return {
            "connections": len(self._subs),
            "by_kind": by_kind,
            "signals_per_min": len(self._flush_times),
            "overflow": self._overflow,
            "rules": dict(self._rules),
        }


bus = LiveBus()
