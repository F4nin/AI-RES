import json
from uuid import uuid4

import pytest

from ai_res.worker_contracts.models import WorkerRunEnvelopeModel
from ai_res.worker_contracts.qa_prompt import render_independent_qa_prompt

from .test_worker_contracts import envelope


def qa_input():
    reference = {"objectType": "RequirementVersion", "objectId": str(uuid4()), "versionId": str(uuid4()), "checksum": "a" * 64}
    body = envelope() | {"workerRole": "QUALITY_ASSURANCE", "runPurpose": "INDEPENDENT_QA", "parentWorkerRunId": str(uuid4()),
                         "reviewId": str(uuid4()), "inputRefs": [reference]}
    excerpt = {"evidenceRef": reference, "content": {"statement": "The service shall preserve evidence.", "rationale": None,
                                                     "acceptanceCriteria": ["Evidence remains traceable."]}}
    return WorkerRunEnvelopeModel.model_validate(body), excerpt


def test_qa_prompt_requires_actual_complete_structured_requirement_content():
    body, excerpt = qa_input()
    source = json.dumps(excerpt)
    _, prompt, refs = render_independent_qa_prompt(body, source_excerpts=(source,))
    rendered = json.loads(prompt)
    assert rendered["sourceExcerpts"] == [excerpt]
    assert rendered["inputRefs"] == refs == [excerpt["evidenceRef"]]
    assert "preserve evidence" in prompt
    with pytest.raises(ValueError):
        render_independent_qa_prompt(body)


@pytest.mark.parametrize("case", ["missing", "duplicate", "foreign", "checksum", "quote", "extra_content", "empty_statement",
                                  "arbitrary", "duplicate_key", "secret", "unicode_secret", "non_requirement"])
def test_qa_prompt_refuses_partial_substituted_unstructured_or_sensitive_content(case):
    body, excerpt = qa_input()
    if case == "foreign":
        excerpt["evidenceRef"]["versionId"] = str(uuid4())
    elif case == "checksum":
        excerpt["evidenceRef"]["checksum"] = "f" * 64
    elif case == "quote":
        excerpt["evidenceRef"]["quote"] = "Unauthorized quote"
    elif case == "extra_content":
        excerpt["content"]["authorResult"] = "Author result must remain blind."
    elif case == "empty_statement":
        excerpt["content"]["statement"] = " "
    elif case in {"secret", "unicode_secret"}:
        excerpt["content"]["statement"] = ("sk-" if case == "secret" else "ｓｋ-") + "a" * 32
    elif case == "non_requirement":
        excerpt["evidenceRef"]["objectType"] = "SourceVersion"
    source = json.dumps(excerpt)
    if case == "duplicate_key":
        source = source[:-1] + ', "content": {}}'
    if case == "arbitrary":
        source = "Unbound evidence text"
    excerpts = () if case == "missing" else (source, source) if case == "duplicate" else (source,)
    with pytest.raises(ValueError):
        render_independent_qa_prompt(body, source_excerpts=excerpts)
