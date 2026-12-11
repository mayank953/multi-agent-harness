"""The eval harness itself: judge, grader, golden set."""
from harness_demo import evals


def test_judge_returns_a_validated_verdict():
    judge = evals.make_judge()
    good = evals.judge(judge, "24 days", "You get 24 days of leave.")
    bad = evals.judge(judge, "24 days", "You get 30 days.")
    assert isinstance(good, evals.Verdict) and good.passed and not bad.passed


def test_golden_set_passes_on_every_stage():
    for stage in ("v1", "v2", "v4"):
        results = evals.run(stage, trials=2)
        assert all(r["all_passed"] for r in results), (stage, results)
