"""CloudTaskDelivery — Cloud Tasks request headers → value object."""
import pytest

from src.domain.cloud_task_delivery import CloudTaskDelivery


def test_from_headers_reads_name_and_counts():
    d = CloudTaskDelivery.from_headers({
        "X-CloudTasks-TaskName": "0038899772573220363",
        "X-CloudTasks-TaskRetryCount": "1",
        "X-CloudTasks-TaskExecutionCount": "0",
    })
    assert d == CloudTaskDelivery(task_name="0038899772573220363", retry_count=1, execution_count=0)


def test_no_task_name_is_not_a_cloud_task():
    """Scheduler jobs and manual curl carry no task name — nothing to dedup against."""
    assert CloudTaskDelivery.from_headers({}) is None
    assert CloudTaskDelivery.from_headers({"X-CloudTasks-TaskName": ""}) is None


@pytest.mark.parametrize("spelling", [
    {"X-CloudTasks-TaskName": "t-1", "X-CloudTasks-TaskRetryCount": "2", "X-CloudTasks-TaskExecutionCount": "3"},
    {"X-Cloudtasks-Taskname": "t-1", "X-Cloudtasks-Taskretrycount": "2", "X-Cloudtasks-Taskexecutioncount": "3"},
    {"x-cloudtasks-taskname": "t-1", "x-cloudtasks-taskretrycount": "2", "x-cloudtasks-taskexecutioncount": "3"},
], ids=["canonical", "title-cased", "lower-case"])
def test_header_names_are_case_insensitive(spelling):
    """Quart hands `dict(request.headers)` over title-cased; the retry count must survive it."""
    d = CloudTaskDelivery.from_headers(spelling)
    assert d == CloudTaskDelivery(task_name="t-1", retry_count=2, execution_count=3)


def test_missing_or_garbled_counts_become_none():
    d = CloudTaskDelivery.from_headers({"X-CloudTasks-TaskName": "t", "X-CloudTasks-TaskRetryCount": "x"})
    assert d.task_name == "t"
    assert d.retry_count is None
    assert d.execution_count is None
