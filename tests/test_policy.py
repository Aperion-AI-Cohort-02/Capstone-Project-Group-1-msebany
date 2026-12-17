from priorauth.policy.loader import clause_ids, load_policy
from priorauth.schemas import CriterionId


def test_every_criterion_has_clauses():
    covered = {c.criterion for c in load_policy()}
    assert covered == set(CriterionId)


def test_known_clauses_present_and_ids_unique():
    clauses = load_policy()
    ids = [c.clause_id for c in clauses]
    assert len(ids) == len(set(ids))
    assert {"C1.1", "C3.1", "C4.1", "C4.3", "C5.1", "C5.3", "C6.2", "C7.2"} <= clause_ids()


def test_clause_text_includes_continuation_lines():
    c51 = next(c for c in load_policy() if c.clause_id == "C5.1")
    assert "cauda equina" in c51.text
    assert "osteoporosis" in c51.text
    c31 = next(c for c in load_policy() if c.clause_id == "C3.1")
    assert "M48.062" in c31.text


def test_citation_format():
    c = next(c for c in load_policy() if c.clause_id == "C4.2")
    assert c.citation() == "CRHP-RAD-014 §C4.2"


def test_policy_path_falls_back_to_working_directory(tmp_path, monkeypatch):
    # Installed (non-editable) package, as in the API image: no repo data/ beside the code.
    from priorauth.policy.loader import POLICY_NAME, _policy_path

    monkeypatch.chdir(tmp_path)
    assert _policy_path(tmp_path / "missing.md") == tmp_path / POLICY_NAME


def test_policy_path_prefers_the_repo_copy(tmp_path):
    from priorauth.policy.loader import _policy_path

    repo_copy = tmp_path / "CRHP-RAD-014.md"
    repo_copy.write_text("- **C1.1** x\n", encoding="utf-8")
    assert _policy_path(repo_copy) == repo_copy
