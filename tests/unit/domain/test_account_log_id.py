from src.domain.account_log_id import short_account_id


def test_two_accounts_get_different_short_ids():
    a = short_account_id("account-11111111-aaaa-4aaa-8aaa-000000000001")
    b = short_account_id("account-22222222-bbbb-4bbb-8bbb-000000000002")
    assert (a, b) == ("11111111", "22222222")


def test_an_id_without_the_prefix_is_cut_as_it_is():
    assert short_account_id("33333333-cccc-4ccc-8ccc-000000000003") == "33333333"
