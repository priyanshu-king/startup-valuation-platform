"""The account clean-up dry run lists one account's records and changes nothing."""

import hashlib
import json
import os
import subprocess
import sys

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import models  # noqa: F401  (registers every table)
from models.base import Base
from models.company import Company
from models.planning import PlanningScenario
from models.security import AuthSession, User

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts", "account_cleanup_dry_run.py")


def build(path: str) -> None:
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        qa, real = User(email="qa@example.com", password_hash="SECRET-HASH"), User(email="founder@example.com", password_hash="x")
        s.add_all([qa, real]); s.flush()
        common = dict(industry="SaaS", country="India", founded_year=2022, business_model="saas", stage="seed")
        qa_co = Company(owner_id=qa.id, name="QA Co", name_key="qa co", **common)
        real_co = Company(owner_id=real.id, name="Real Co", name_key="real co", **common)
        s.add_all([qa_co, real_co]); s.flush()
        s.add_all([
            PlanningScenario(owner_id=qa.id, company_id=qa_co.id, kind="runway", name="QA runway", inputs_json="{}", results_json="{}"),
            PlanningScenario(owner_id=qa.id, company_id=None, kind="runway", name="QA unlinked", inputs_json="{}", results_json="{}"),
            PlanningScenario(owner_id=real.id, company_id=real_co.id, kind="runway", name="Founder runway", inputs_json="{}", results_json="{}"),
            AuthSession(token_hash="SECRET-TOKEN", user_id=qa.id, csrf_token="SECRET-CSRF",
                        expires_at=__import__("datetime").datetime(2030, 1, 1)),
        ])
        s.commit()
    engine.dispose()


def digest(path: str) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def run(path: str, email: str, tmp_path) -> tuple[str, dict]:
    out_json = tmp_path / "report.json"
    result = subprocess.run([sys.executable, SCRIPT, "--email", email, "--database-url", f"sqlite:///{path}",
                             "--json", str(out_json)], capture_output=True, text=True, encoding="utf-8", check=True)
    return result.stdout, json.loads(out_json.read_text(encoding="utf-8"))


def test_lists_only_that_account_and_changes_nothing(tmp_path):
    db = str(tmp_path / "copy.db")
    build(db)
    before = digest(db)
    stdout, report = run(db, "QA@example.com", tmp_path)
    assert digest(db) == before                                   # byte-for-byte unchanged
    assert report["read_only"] and report["account"]["email"] == "qa@example.com"
    assert report["tables"]["companies"]["count"] == 1
    assert [r["name"] for r in report["tables"]["planning_scenarios"]["records"]] == ["QA runway", "QA unlinked"]
    assert report["tables"]["users"]["count"] == 1 and report["tables"]["auth_sessions"]["count"] == 1
    assert report["total_records"] == 5
    assert "Real Co" not in stdout and "Founder runway" not in stdout and "founder@example.com" not in stdout
    for secret in ("SECRET-HASH", "SECRET-TOKEN", "SECRET-CSRF"):
        assert secret not in stdout and secret not in json.dumps(report)
    assert report["safety"]["other_accounts"] == 1
    assert report["safety"]["other_accounts_rows_linked_to_these_startups"] == {}
    assert "DRY RUN — nothing has been deleted or changed." in stdout


def test_unknown_email_deletes_nothing(tmp_path):
    db = str(tmp_path / "copy.db")
    build(db)
    stdout, report = run(db, "nobody@example.com", tmp_path)
    assert "error" in report and report["total_records"] == 0 and "Nothing would be deleted" in stdout


def test_script_only_ever_sends_select_statements():
    """Every SQL string passed to text(...) starts with SELECT, and nothing is committed."""
    import ast
    tree = ast.parse(open(SCRIPT, encoding="utf-8").read())
    statements = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "text":
            arg = node.args[0]
            parts = [v.value for v in arg.values if isinstance(v, ast.Constant)] if isinstance(arg, ast.JoinedStr) else [arg.value]
            statements.append("".join(parts).strip())
    assert statements and all(sql.upper().startswith("SELECT") for sql in statements), statements
    calls = {getattr(n.func, "attr", None) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    assert "commit" not in calls and "rollback" in calls
