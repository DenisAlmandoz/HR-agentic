import json

import pytest
from agents.evaluation.dataset_loader import REGISTERED_TOOL_NAMES, DatasetLoader
from agents.question_router_agent import ROUTES


def test_golden_dataset_loads_and_validates() -> None:
    dataset = DatasetLoader().load()

    assert dataset.dataset_name == "HR Assistant Golden Dataset"
    assert len(dataset.test_cases) >= 15
    assert len({case.id for case in dataset.test_cases}) == len(dataset.test_cases)


def test_expected_routes_and_tools_match_runtime_registry() -> None:
    dataset = DatasetLoader().load()

    for case in dataset.test_cases:
        assert case.expected_route is None or case.expected_route in ROUTES
        assert set(case.expected_tools) <= REGISTERED_TOOL_NAMES
        assert set(case.expected_tool_arguments) <= set(case.expected_tools)
        assert set(case.forbidden_tools) <= REGISTERED_TOOL_NAMES


def test_filtering_by_case_category_and_tag() -> None:
    loader = DatasetLoader()
    dataset = loader.load()

    assert [case.id for case in loader.filter_cases(dataset, case_id="HR-003")] == ["HR-003"]
    policy_rag = {case.id for case in loader.filter_cases(dataset, category="policy_rag")}
    assert {"HR-003", "HR-014", "HR-015"} <= policy_rag
    assert "HR-004" in {case.id for case in loader.filter_cases(dataset, tag="regression")}
    with pytest.raises(ValueError, match="Unknown golden case"):
        loader.filter_cases(dataset, case_id="HR-999")


def test_duplicate_ids_are_rejected(tmp_path) -> None:
    path = tmp_path / "duplicate.json"
    payload = json.loads(DatasetLoader().path.read_text(encoding="utf-8"))
    payload["test_cases"][1]["id"] = payload["test_cases"][0]["id"]
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="Duplicate golden case id"):
        DatasetLoader(path).load()
