"""Recalculate model.xlsx and check for formula errors (model_spec.md, last paragraph).

Uses LibreOffice headless if installed (closest to Excel); otherwise the pure-Python
`formulas` engine. Either way returns a Values object to read cells by 'Sheet!A1'.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ERRORS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!")


class Values:
    def __init__(self, cells: dict[str, object], engine: str):
        self.cells = cells
        self.engine = engine

    def __getitem__(self, ref: str):
        sheet, addr = ref.replace("$", "").split("!")
        key = f"{sheet.strip(chr(39)).upper()}!{addr.upper()}"
        if key not in self.cells:
            raise KeyError(ref)
        return self.cells[key]

    def get(self, ref, default=None):
        try:
            return self[ref]
        except KeyError:
            return default

    def errors(self) -> list[tuple[str, str]]:
        return [(k, v) for k, v in self.cells.items() if isinstance(v, str) and v in ERRORS]


def _with_formulas(path: Path) -> Values:
    import formulas
    import numpy as np
    xl = formulas.ExcelModel().loads(str(path)).finish()
    sol = xl.calculate()
    cells = {}
    for k, v in sol.items():
        m = re.match(r"'\[(.+?)\](.+?)'!([A-Z]+\d+)(?::([A-Z]+\d+))?$", k)
        if not m or m.group(4):
            continue
        val = v.value[0][0] if hasattr(v, "value") else v
        if isinstance(val, np.generic):
            val = val.item()
        sval = str(val)
        if sval in ERRORS or sval.startswith("#"):
            val = sval if sval in ERRORS else sval
        cells[f"{m.group(2).upper()}!{m.group(3)}"] = val
    return Values(cells, "formulas")


def _with_libreoffice(path: Path) -> Values | None:
    soffice = shutil.which("soffice") or "/Applications/LibreOffice.app/Contents/MacOS/soffice"
    if not Path(soffice).exists():
        return None
    import openpyxl
    with tempfile.TemporaryDirectory() as td:
        subprocess.run([soffice, "--headless", "--convert-to", "xlsx", "--outdir", td, str(path)],
                       check=True, capture_output=True, timeout=180)
        wb = openpyxl.load_workbook(Path(td) / path.name, data_only=True)
        cells = {}
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    if c.value is not None:
                        cells[f"{ws.title.upper()}!{c.coordinate}"] = c.value
        return Values(cells, "libreoffice")


def recalc(path: str | Path) -> Values:
    path = Path(path)
    v = _with_libreoffice(path)
    return v if v is not None else _with_formulas(path)


def check(path: str | Path) -> dict:
    """Recalculate, list errors, evaluate the Cover checks. Writes model_check.json."""
    path = Path(path)
    v = recalc(path)
    mp = json.loads((path.parent / "model_map.json").read_text())
    checks = [{"label": c["label"], "ok": bool(v.get(c["cell"])),
               "shown": v.get(c["shown"]) if c["shown"] else None} for c in mp["checks"]]
    res = {"engine": v.engine, "errors": v.errors()[:50], "n_errors": len(v.errors()),
           "checks": checks, "all_checks_true": all(c["ok"] for c in checks)}
    (path.parent / "model_check.json").write_text(json.dumps(res, indent=1, default=str))
    return res


def outputs(path: str | Path, keys: list[str] | None = None) -> dict:
    """Recalculate and return the named outputs from model_map.json."""
    path = Path(path)
    v = recalc(path)
    mp = json.loads((path.parent / "model_map.json").read_text())
    return {k: v.get(ref) for k, ref in mp.items()
            if isinstance(ref, str) and "!" in ref and ":" not in ref and (keys is None or k in keys)}
