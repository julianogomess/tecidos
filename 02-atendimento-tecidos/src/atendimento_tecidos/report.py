"""Gera reports/test-report.json: roda o pytest, junta docstrings e cenários e2e.

Uso: uv run python -m atendimento_tecidos.report [argumentos do pytest...]
"""

from __future__ import annotations

import ast
import datetime as dt
import json
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from atendimento_tecidos.utils.dates import to_js_iso

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = PROJECT_ROOT / "reports"
REPORT_PATH = REPORTS_DIR / "test-report.json"
JUNIT_PATH = REPORTS_DIR / "junit.xml"
E2E_PATH = REPORTS_DIR / "e2e-scenarios.json"

AREA_BY_MODULE = {
    "test_data_services": "Dados da loja",
    "test_identify_intent": "Identificação de intenção",
    "test_action_nodes": "Nós de ação",
    "test_message_generator": "Gerador de resposta",
    "test_server": "Servidor e grafo",
    "test_factory": "Servidor e grafo",
    "test_demo": "Servidor e grafo",
    "test_router_e2e": "Modelo real (e2e)",
    "test_dates": "Utilitários",
}
AREA_ORDER = [
    "Dados da loja",
    "Identificação de intenção",
    "Nós de ação",
    "Gerador de resposta",
    "Servidor e grafo",
    "Modelo real (e2e)",
    "Utilitários",
    "Outros",
]


def area_for(classname: str) -> str:
    return AREA_BY_MODULE.get(classname.rsplit(".", 1)[-1], "Outros")


def _first_line(text: str | None, limit: int = 300) -> str:
    line = (text or "").strip().split("\n", 1)[0].strip()
    return line[:limit]


def parse_junit(xml_text: str) -> list[dict]:
    """Converte o XML do junit em [{classname, name, area, status, durationSeconds, message?}]."""
    tests = []
    for case in ET.fromstring(xml_text).iter("testcase"):
        classname = case.get("classname", "")
        entry = {
            "classname": classname,
            "name": case.get("name", ""),
            "area": area_for(classname),
            "status": "passed",
            "durationSeconds": round(float(case.get("time", 0) or 0), 3),
        }
        problem = case.find("failure")
        if problem is None:
            problem = case.find("error")
        skipped = case.find("skipped")
        if problem is not None:
            entry["status"] = "failed"
            entry["message"] = _first_line(problem.get("message") or problem.text)
        elif skipped is not None:
            entry["status"] = "skipped"
            if skipped.get("message"):
                entry["message"] = _first_line(skipped.get("message"))
        tests.append(entry)
    return tests


def collect_docstrings(tests_dir: Path) -> dict[str, str]:
    """Mapeia 'tests.modulo::funcao' -> primeira linha da docstring (via ast, sem importar)."""
    docs: dict[str, str] = {}
    for path in sorted(tests_dir.glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                doc = ast.get_docstring(node)
                if doc:
                    docs[f"{tests_dir.name}.{path.stem}::{node.name}"] = doc.strip().split("\n", 1)[0]
    return docs


def build_report(
    tests: list[dict],
    docstrings: dict[str, str],
    scenarios: list[dict],
    duration: float,
    generated_at: str,
) -> dict:
    groups = []
    for area in AREA_ORDER:
        items = []
        for t in tests:
            if t["area"] != area:
                continue
            base = t["name"].split("[", 1)[0]
            item = {
                "name": t["name"],
                "description": docstrings.get(f"{t['classname']}::{base}", ""),
                "status": t["status"],
                "durationSeconds": t["durationSeconds"],
            }
            if t.get("message"):
                item["message"] = t["message"]
            items.append(item)
        if items:
            groups.append({"area": area, "tests": items})
    count = lambda status: sum(1 for t in tests if t["status"] == status)  # noqa: E731
    return {
        "generatedAt": generated_at,
        "totals": {
            "total": len(tests),
            "passed": count("passed"),
            "failed": count("failed"),
            "skipped": count("skipped"),
            "durationSeconds": round(duration, 3),
        },
        "groups": groups,
        "scenarios": scenarios,
    }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    REPORTS_DIR.mkdir(exist_ok=True)
    started = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "--junitxml", str(JUNIT_PATH), "-p", "no:cacheprovider", *args],
        cwd=PROJECT_ROOT,
    )
    duration = time.time() - started
    if not JUNIT_PATH.exists():
        print("Relatório não gerado: o pytest não produziu junit.xml.")
        return proc.returncode or 1
    tests = parse_junit(JUNIT_PATH.read_text(encoding="utf-8"))
    scenarios: list[dict] = []
    if E2E_PATH.exists() and E2E_PATH.stat().st_mtime >= started - 1:
        scenarios = json.loads(E2E_PATH.read_text(encoding="utf-8"))
    report = build_report(
        tests,
        collect_docstrings(PROJECT_ROOT / "tests"),
        scenarios,
        duration,
        to_js_iso(dt.datetime.now(dt.timezone.utc)),
    )
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    t = report["totals"]
    print(
        f"Relatório: {t['passed']} aprovados, {t['failed']} falhas, {t['skipped']} pulados "
        f"de {t['total']} em {t['durationSeconds']}s -> {REPORT_PATH}"
    )
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
