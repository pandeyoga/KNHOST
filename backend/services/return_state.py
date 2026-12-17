"""R1 — State machine retur jual (Sales Return).

Alur (RETURNS_ANALYSIS.md §R1):
  draft → pending_approval → approved(manager) → inspecting → inspected
        → [refund_settled | credit_settled | nego_settled | rejected]

Empat OUTCOME saat settle: refund / store_credit / nego / reject.
Outcome & qty bisa **per item/roll** (partial); item yang di-`reject` dikecualikan
dari penyelesaian finansial (sisa bisa dikirim-ulang untuk penggantian).

Modul murni (tanpa I/O) — mudah diuji & dipakai guard di service/router.
"""
from typing import Dict, Set

# ── States ────────────────────────────────────────────────────────────────
DRAFT = "draft"
PENDING_APPROVAL = "pending_approval"
APPROVED = "approved"
INSPECTING = "inspecting"
INSPECTED = "inspected"
REFUND_SETTLED = "refund_settled"
CREDIT_SETTLED = "credit_settled"
NEGO_SETTLED = "nego_settled"
# UAT 23 Okt — penyelesaian PER ROLL dengan outcome campuran (mis. roll A cutloss, roll B pengembalian dana).
SETTLED_MIXED = "settled"
REJECTED = "rejected"
CANCELLED = "cancelled"

SALES_RETURN_STATES = [
    DRAFT, PENDING_APPROVAL, APPROVED, INSPECTING, INSPECTED,
    REFUND_SETTLED, CREDIT_SETTLED, NEGO_SETTLED, SETTLED_MIXED, REJECTED, CANCELLED,
]

SETTLED_STATES: Set[str] = {REFUND_SETTLED, CREDIT_SETTLED, NEGO_SETTLED, SETTLED_MIXED}
TERMINAL_STATES: Set[str] = SETTLED_STATES | {REJECTED, CANCELLED}

# ── Outcomes ─────────────────────────────────────────────────────────────
OUTCOME_REFUND = "refund"
OUTCOME_STORE_CREDIT = "store_credit"
OUTCOME_NEGO = "nego"
OUTCOME_REJECT = "reject"
VALID_OUTCOMES: Set[str] = {OUTCOME_REFUND, OUTCOME_STORE_CREDIT, OUTCOME_NEGO, OUTCOME_REJECT}
# Outcome yang menyelesaikan retur secara finansial (settle) — reject ditangani terpisah.
SETTLE_OUTCOMES: Set[str] = {OUTCOME_REFUND, OUTCOME_STORE_CREDIT, OUTCOME_NEGO}

OUTCOME_TO_STATE: Dict[str, str] = {
    OUTCOME_REFUND: REFUND_SETTLED,
    OUTCOME_STORE_CREDIT: CREDIT_SETTLED,
    OUTCOME_NEGO: NEGO_SETTLED,
    OUTCOME_REJECT: REJECTED,
}

OUTCOME_LABEL: Dict[str, str] = {
    OUTCOME_REFUND: "Refund",
    OUTCOME_STORE_CREDIT: "Store Credit (potong bon)",
    OUTCOME_NEGO: "Nego (diskon)",
    OUTCOME_REJECT: "Tolak",
}

# ── Transitions ──────────────────────────────────────────────────────────
TRANSITIONS: Dict[str, Set[str]] = {
    DRAFT:            {PENDING_APPROVAL, CANCELLED},
    PENDING_APPROVAL: {APPROVED, REJECTED, DRAFT, CANCELLED},
    APPROVED:         {INSPECTING, REJECTED, CANCELLED, NEGO_SETTLED},   # KLR-06 — diskon dari foto/video
    INSPECTING:       {INSPECTED, REJECTED},
    INSPECTED:        {REFUND_SETTLED, CREDIT_SETTLED, NEGO_SETTLED, SETTLED_MIXED, REJECTED},
    # R5.4 — reversal/koreksi: state settled boleh dibatalkan (→ cancelled) via reverse_settlement.
    REFUND_SETTLED:   {CANCELLED},
    CREDIT_SETTLED:   {CANCELLED},
    NEGO_SETTLED:     {CANCELLED},
    SETTLED_MIXED:    {CANCELLED},
    REJECTED:         set(),
    CANCELLED:        set(),
}

# RQC — tabel transisi alur `flow="qc2"` (spec retur QC dua tahap §5.2). Status = sisi PELANGGAN: Finance memproses uang
# langsung sesudah disetujui (tanpa `inspecting`/`inspected` — QC tercatat di `goods_stage` + SPK); pembalikan
# penyelesaian kembali ke `approved` (P14). Tabel lama `TRANSITIONS` di atas TIDAK berubah.
FLOW_QC2 = "qc2"
TRANSITIONS_QC2: Dict[str, Set[str]] = {
    DRAFT:            {PENDING_APPROVAL, CANCELLED},
    PENDING_APPROVAL: {APPROVED, REJECTED, DRAFT, CANCELLED},
    APPROVED:         {REFUND_SETTLED, CREDIT_SETTLED, NEGO_SETTLED, SETTLED_MIXED, REJECTED, CANCELLED},
    REFUND_SETTLED:   {APPROVED},
    CREDIT_SETTLED:   {APPROVED},
    NEGO_SETTLED:     {APPROVED},
    SETTLED_MIXED:    {APPROVED},
    REJECTED:         set(),
    CANCELLED:        set(),
}


def transitions_for(flow: str = "") -> Dict[str, Set[str]]:
    """Tabel transisi untuk penanda alur dokumen (`sales_returns.flow`); kosong = tabel lama."""
    return TRANSITIONS_QC2 if flow == FLOW_QC2 else TRANSITIONS


def can_transition(current: str, target: str, flow: str = "") -> bool:
    return target in transitions_for(flow).get(current, set())


def assert_transition(current: str, target: str, flow: str = "") -> None:
    """Raise ValueError bila transisi tidak diizinkan oleh state machine (tabel menurut `flow`)."""
    if not can_transition(current, target, flow):
        allowed = ", ".join(sorted(transitions_for(flow).get(current, set()))) or "(tidak ada)"
        raise ValueError(
            f"Transisi status tidak valid: '{current}' → '{target}'. "
            f"Dari '{current}' hanya boleh ke: {allowed}.")


def state_for_outcome(outcome: str) -> str:
    """Terminal state untuk sebuah outcome. Raise ValueError bila outcome invalid."""
    if outcome not in OUTCOME_TO_STATE:
        raise ValueError(
            f"Outcome tidak valid: '{outcome}'. Pilihan: {', '.join(sorted(VALID_OUTCOMES))}.")
    return OUTCOME_TO_STATE[outcome]


def is_terminal(status: str) -> bool:
    return status in TERMINAL_STATES
