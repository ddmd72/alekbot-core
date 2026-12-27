"""A reading of a coaching sitting is a kind of project spend of its own, shown when there is any."""
from datetime import date

from src.domain.project_management_texts import render_project_spend
from src.domain.project_spend import DaySpend, ProjectSpendKind, summarize_project_spend

TODAY = date(2030, 5, 2)


def _text(by_kind):
    return render_project_spend(summarize_project_spend(
        {TODAY: DaySpend(total=sum(by_kind.values()), by_kind=by_kind)}, TODAY))


def test_readings_are_named_with_their_amount_only_when_there_were_any():
    assert ProjectSpendKind.TALK_READ.value == "talk_read"
    with_one = _text({ProjectSpendKind.TURN: 2.0, ProjectSpendKind.TALK_READ: 0.75})
    assert "finished coaching sitting's talk, $0.75 in all" in with_one
    assert "readings" not in _text({ProjectSpendKind.TURN: 2.0})
