"""The schema is a gate; these tests check that it actually closes.

Each rejection test asserts the pydantic error *code*, not just that something
raised — otherwise a typo in the test payload would pass for the wrong reason.
"""

import pytest
from pydantic import ValidationError

from samt.models import Claim, ContainsEvidence, FileExistsEvidence, Verdict


def _codes(exc_info) -> set[str]:
    return {error["type"] for error in exc_info.value.errors()}


# Every claim addresses one criterion. Most tests here are about the rest of it.
CRITERION = {"phase": 1, "criterion": 1}


# --- the two evidence types parse -------------------------------------------


def test_file_exists_evidence_parses():
    claim = Claim.model_validate(
        {
            **CRITERION, "statement": "models.py exists",
            "evidence": [{"type": "file_exists", "path": "src/samt/models.py"}],
        }
    )
    assert isinstance(claim.evidence[0], FileExistsEvidence)
    assert claim.evidence[0].path == "src/samt/models.py"


def test_contains_evidence_parses():
    claim = Claim.model_validate(
        {
            **CRITERION, "statement": "Claim is defined",
            "evidence": [
                {
                    "type": "contains",
                    "path": "src/samt/models.py",
                    "text": "class Claim",
                }
            ],
        }
    )
    assert isinstance(claim.evidence[0], ContainsEvidence)
    assert claim.evidence[0].text == "class Claim"


def test_a_claim_may_carry_several_pieces_of_evidence():
    claim = Claim.model_validate(
        {
            **CRITERION, "statement": "models.py defines Claim",
            "evidence": [
                {"type": "file_exists", "path": "src/samt/models.py"},
                {"type": "contains", "path": "src/samt/models.py", "text": "class Claim"},
            ],
        }
    )
    assert len(claim.evidence) == 2


# --- no claim without evidence ----------------------------------------------


def test_claim_without_evidence_field_is_rejected():
    with pytest.raises(ValidationError) as exc_info:
        Claim(**CRITERION, statement="the loader works")
    assert "missing" in _codes(exc_info)


def test_claim_with_empty_evidence_list_is_rejected():
    with pytest.raises(ValidationError) as exc_info:
        Claim(**CRITERION, statement="the loader works", evidence=[])
    assert "too_short" in _codes(exc_info)


def test_claim_with_null_evidence_is_rejected():
    with pytest.raises(ValidationError):
        Claim.model_validate({**CRITERION, "statement": "the loader works", "evidence": None})


def test_claim_with_empty_statement_is_rejected():
    with pytest.raises(ValidationError) as exc_info:
        Claim(**CRITERION, statement="", evidence=[{"type": "file_exists", "path": "x.py"}])
    assert "string_too_short" in _codes(exc_info)


# --- the evidence list is a closed list -------------------------------------


def test_unknown_evidence_type_is_rejected():
    # test_passes is phase 2 — it must not slip in before the table declares it.
    with pytest.raises(ValidationError) as exc_info:
        Claim.model_validate(
            {
                **CRITERION, "statement": "the tests pass",
                "evidence": [{"type": "test_passes", "command": "pytest"}],
            }
        )
    assert "union_tag_invalid" in _codes(exc_info)


def test_evidence_without_a_type_is_rejected():
    with pytest.raises(ValidationError) as exc_info:
        Claim.model_validate(
            {**CRITERION, "statement": "x", "evidence": [{"path": "src/samt/models.py"}]}
        )
    assert "union_tag_not_found" in _codes(exc_info)


def test_free_text_evidence_is_rejected():
    # The failure mode Samt exists to stop: prose standing in for a check.
    with pytest.raises(ValidationError):
        Claim.model_validate(
            {**CRITERION, "statement": "it works", "evidence": ["I looked and it was fine"]}
        )


def test_evidence_missing_its_required_fields_is_rejected():
    with pytest.raises(ValidationError) as exc_info:
        Claim.model_validate(
            {
                **CRITERION, "statement": "it works",
                "evidence": [{"type": "contains", "note": "trust me"}],
            }
        )
    codes = _codes(exc_info)
    assert "missing" in codes  # path and text
    assert "extra_forbidden" in codes  # note


def test_extra_field_on_evidence_is_rejected():
    with pytest.raises(ValidationError) as exc_info:
        Claim.model_validate(
            {
                **CRITERION, "statement": "it works",
                "evidence": [
                    {"type": "file_exists", "path": "x.py", "confidence": "high"}
                ],
            }
        )
    assert "extra_forbidden" in _codes(exc_info)


def test_extra_field_on_claim_is_rejected():
    with pytest.raises(ValidationError) as exc_info:
        Claim.model_validate(
            {
                **CRITERION, "statement": "it works",
                "evidence": [{"type": "file_exists", "path": "x.py"}],
                "verdict": "VERIFIED",  # the model does not get to decide this
            }
        )
    assert "extra_forbidden" in _codes(exc_info)


def test_empty_evidence_path_is_rejected():
    with pytest.raises(ValidationError) as exc_info:
        Claim.model_validate(
            {**CRITERION, "statement": "it works", "evidence": [{"type": "file_exists", "path": ""}]}
        )
    assert "string_too_short" in _codes(exc_info)


# --- verdicts ---------------------------------------------------------------


def test_verdict_has_exactly_three_members():
    # Set equality, so merging CONTRADICTED into UNVERIFIED breaks the build.
    assert {v.value for v in Verdict} == {"VERIFIED", "UNVERIFIED", "CONTRADICTED"}


def test_verdict_serializes_as_its_name():
    assert Verdict.CONTRADICTED == "CONTRADICTED"


# --- a proposed claim is not edited after the fact ---------------------------


def test_claim_is_frozen():
    claim = Claim.model_validate(
        {**CRITERION, "statement": "x", "evidence": [{"type": "file_exists", "path": "x.py"}]}
    )
    with pytest.raises(ValidationError) as exc_info:
        claim.statement = "y"
    assert "frozen_instance" in _codes(exc_info)


# --- a claim addresses one criterion ----------------------------------------

EVIDENCE = [{"type": "file_exists", "path": "x.py"}]


def test_claim_without_a_phase_is_rejected():
    with pytest.raises(ValidationError) as exc_info:
        Claim(statement="x", evidence=EVIDENCE, criterion=1)
    assert "missing" in _codes(exc_info)


def test_phase_and_criterion_count_from_one():
    with pytest.raises(ValidationError) as exc_info:
        Claim(statement="x", evidence=EVIDENCE, phase=0, criterion=0)
    assert "greater_than_equal" in _codes(exc_info)


def test_phase_must_be_a_number():
    with pytest.raises(ValidationError) as exc_info:
        Claim(statement="x", evidence=EVIDENCE, phase="one", criterion=1)
    assert "int_parsing" in _codes(exc_info)
