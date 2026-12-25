"""P1-G — "pagar dilewati di SEMUA jalur" (AST), dipakai `verify_doc_fence.py` dan `verify_scope_guard.py`.

Pagar yang hanya dipanggil di dalam satu cabang (`if status == "ready": periksa(…)`) terlihat seperti pagar di pencarian teks,
padahal cabang lainnya terbuka. Yang dinilai badan fungsi rutenya; pembantu yang memuat pagar dianggap pagar (memang itu tugasnya).
"""
from __future__ import annotations

import ast
from typing import Callable, List

Kena = Callable[[ast.AST], bool]


def ada(n: ast.AST, kena: Kena) -> bool:
    return any(kena(x) for x in ast.walk(n))


def _dokumennya_ada(t: ast.AST) -> bool:
    """`if doc:` / `if doc is not None:` / gabungannya: cabang sebaliknya tidak punya dokumen untuk dipagari."""
    if isinstance(t, ast.BoolOp) and isinstance(t.op, ast.And):
        return all(_dokumennya_ada(x) for x in t.values)
    return isinstance(t, ast.Name) or (isinstance(t, ast.Compare) and isinstance(t.left, ast.Name) and len(t.ops) == 1
                                       and isinstance(t.ops[0], ast.IsNot) and isinstance(t.comparators[0], ast.Constant))


def selalu(isi: List[ast.stmt], kena: Kena) -> bool:
    """Benar bila tiap jalur yang selesai tanpa galat melewati simpul yang `kena`."""
    for s in isi:
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(s, ast.If):
            if ada(s.test, kena) or (_dokumennya_ada(s.test) and selalu(s.body, kena)):
                return True
            if s.orelse and all(selalu(c, kena) or isinstance(c[-1], ast.Raise) for c in (s.body, s.orelse)):
                return True
        elif isinstance(s, (ast.For, ast.AsyncFor)):   # diperiksa per baris: tanpa baris tidak ada yang ditulis
            if ada(s.iter, kena) or selalu(s.body, kena):
                return True
        elif isinstance(s, ast.While):
            if ada(s.test, kena):
                return True
        elif isinstance(s, ast.Try):
            if selalu(s.body, kena) or selalu(s.finalbody, kena):
                return True
        elif isinstance(s, (ast.With, ast.AsyncWith)):
            if any(ada(i.context_expr, kena) for i in s.items) or selalu(s.body, kena):
                return True
        elif ada(s, kena):
            return True
    return False
