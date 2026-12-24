"""Reproducibility and metric checks for P4."""
import json
import sys

import pytest

from scripts.research_dataset import DATASET, build_dataset
from scripts.research_evaluation import main, rank_metrics


def test_frozen_dataset_matches_generator_and_holds_out_entire_universities():
    frozen = json.loads(DATASET.read_bytes())
    assert build_dataset() == frozen
    groups = {split: {q["tenant"] for q in frozen["questions"] if q["split"] == split}
              for split in ("development", "held_out")}
    assert len(groups["development"]) == 1 and len(groups["held_out"]) == 3
    assert groups["development"].isdisjoint(groups["held_out"])
    documents = {doc["id"]: doc for doc in frozen["documents"]}
    for query in frozen["questions"]:
        for passage in query["relevance"]:
            doc = documents[passage.split("#")[0]]
            assert doc["tenant"] == query["tenant"] and doc["active"]


def test_retrieval_metrics_keep_unanswerable_questions_separate():
    assert rank_metrics(["unrelated"], {}) is None
    partial = rank_metrics(["unrelated", "a"], {"a": 1, "b": 1})
    assert partial["recall_at_5"] == 0.5
    assert partial["mrr_at_5"] == 0.5
    assert 0 < partial["ndcg_at_5"] < 0.5
    assert rank_metrics(["a", "b"], {"a": 1, "b": 1}) == {
        "recall_at_5": 1.0, "mrr_at_5": 1.0, "ndcg_at_5": 1.0,
    }


def test_live_runner_requires_explicit_approval(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["research_evaluation", "live"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert "Live mode requires explicit approval" in capsys.readouterr().err
