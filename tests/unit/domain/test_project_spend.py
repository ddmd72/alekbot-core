"""domain.project_spend: the tag scope (an inner execution keeps the outer project's tag), the summary's window math
(the rolling 7 days, `since`, the empty case) and the dollar format."""
import asyncio
from datetime import date

import pytest

from src.domain.project_spend import (
    DaySpend,
    ProjectBillingTag,
    ProjectSpendKind,
    current_project_tag,
    format_usd,
    project_billing_scope,
    summarize_project_spend,
)

K = ProjectSpendKind
TODAY = date(2026, 12, 10)
SHED = ProjectBillingTag(user_id="u1", slug="garden-shed", kind=K.TURN)
FOLD = ProjectBillingTag(user_id="u1", slug="garden-shed", kind=K.FOLD)
OTHER = ProjectBillingTag(user_id="u1", slug="herb-bed", kind=K.KEEPALIVE)


def day(total: float, **kinds: float) -> DaySpend:
    return DaySpend(total=total, by_kind={K(k): v for k, v in kinds.items()})


class TestTheTagScope:
    def test_no_tag_outside_any_scope(self):
        assert current_project_tag() is None

    def test_a_tag_is_current_inside_its_scope_and_reset_after(self):
        with project_billing_scope(SHED) as tag:
            assert tag == SHED and current_project_tag() == SHED
        assert current_project_tag() is None

    def test_an_inner_scope_keeps_the_outer_tag_and_leaves_it_current_after(self):
        with project_billing_scope(SHED):
            with project_billing_scope(OTHER) as inner:
                assert inner == SHED and current_project_tag() == SHED
            assert current_project_tag() == SHED

    def test_an_inner_scope_without_a_tag_keeps_the_outer_one(self):
        with project_billing_scope(SHED):
            with project_billing_scope(None) as inner:
                assert inner == SHED
        assert current_project_tag() is None

    def test_a_none_scope_sets_nothing(self):
        with project_billing_scope(None) as tag:
            assert tag is None and current_project_tag() is None

    async def test_a_gathered_task_inherits_the_tag_and_cannot_change_it(self):
        async def child() -> ProjectBillingTag:
            with project_billing_scope(FOLD):
                return current_project_tag()

        with project_billing_scope(SHED):
            seen = await asyncio.gather(child(), child())
        assert seen == [SHED, SHED]

    async def test_sibling_tasks_without_an_outer_tag_keep_their_own(self):
        async def child(tag: ProjectBillingTag) -> ProjectBillingTag:
            with project_billing_scope(tag):
                await asyncio.sleep(0)
                return current_project_tag()

        assert await asyncio.gather(child(SHED), child(OTHER)) == [SHED, OTHER]


class TestTheSummary:
    def test_nothing_stored_is_empty(self):
        spend = summarize_project_spend({}, TODAY)
        assert spend.empty and spend.since is None
        assert spend.all_time.total == 0 and spend.last_week.total == 0
        assert dict(spend.all_time.by_kind) == {K.TURN: 0.0, K.FOLD: 0.0, K.KEEPALIVE: 0.0, K.PLAN_CHECK: 0.0,
                                                K.TALK_READ: 0.0}

    def test_since_is_the_first_stored_day(self):
        spend = summarize_project_spend({date(2026, 12, 9): day(1.0, turn=1.0),
                                         date(2026, 12, 4): day(2.0, fold=2.0)}, TODAY)
        assert spend.since == date(2026, 12, 4) and not spend.empty

    @pytest.mark.parametrize("stored, in_week", [
        (date(2026, 12, 10), True),    # today
        (date(2026, 12, 4), True),     # the sixth day before today: the window's first day
        (date(2026, 12, 3), False),    # the seventh day before: out
        (date(2026, 12, 11), False),   # a day after today (a clock ahead): in the total only
    ])
    def test_the_week_is_today_and_the_six_days_before(self, stored, in_week):
        spend = summarize_project_spend({stored: day(3.0, turn=3.0)}, TODAY)
        assert spend.all_time.total == 3.0
        assert spend.last_week.total == (3.0 if in_week else 0.0)
        assert spend.last_week.by_kind[K.TURN] == (3.0 if in_week else 0.0)

    def test_the_window_crosses_a_month_end(self):
        spend = summarize_project_spend({date(2026, 11, 26): day(1.0, turn=1.0),
                                         date(2026, 11, 25): day(2.0, turn=2.0)}, date(2026, 12, 2))
        assert spend.last_week.total == 1.0 and spend.all_time.total == 3.0

    def test_totals_and_kinds_add_up_across_days(self):
        spend = summarize_project_spend({
            date(2026, 12, 10): day(4.0, turn=3.0, keepalive=1.0),
            date(2026, 12, 8): day(2.0, fold=2.0),
            date(2026, 11, 20): day(10.0, turn=10.0),
        }, TODAY)
        assert spend.all_time.total == 16.0
        assert dict(spend.all_time.by_kind) == {K.TURN: 13.0, K.FOLD: 2.0, K.KEEPALIVE: 1.0, K.PLAN_CHECK: 0.0,
                                                K.TALK_READ: 0.0}
        assert spend.last_week.total == 6.0
        assert dict(spend.last_week.by_kind) == {K.TURN: 3.0, K.FOLD: 2.0, K.KEEPALIVE: 1.0, K.PLAN_CHECK: 0.0,
                                                 K.TALK_READ: 0.0}

    def test_a_day_total_counts_even_where_its_kinds_do_not_cover_it(self):
        spend = summarize_project_spend({TODAY: day(5.0, turn=3.0)}, TODAY)
        assert spend.all_time.total == 5.0 and spend.all_time.by_kind[K.TURN] == 3.0


@pytest.mark.parametrize("amount, shown", [
    (0.0, "$0.00"),
    (0.001, "<$0.01"),
    (0.0049, "<$0.01"),
    (0.005, "$0.01"),
    (2.0, "$2.00"),
    (10.5, "$10.50"),
])
def test_format_usd(amount, shown):
    assert format_usd(amount) == shown


def test_a_plan_check_is_a_kind_of_its_own_and_its_stored_name_stays():
    spend = summarize_project_spend({TODAY: day(3.0, turn=2.0, plan_check=1.0)}, TODAY)
    assert K.PLAN_CHECK.value == "plan_check" and spend.all_time.by_kind[K.PLAN_CHECK] == 1.0
    assert summarize_project_spend({TODAY: day(2.0, turn=2.0)}, TODAY).all_time.by_kind[K.PLAN_CHECK] == 0.0
