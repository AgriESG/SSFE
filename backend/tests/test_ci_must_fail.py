"""Temporary: proves CI fails a pull request when a test fails. Reverted next."""


def test_ci_fails_on_a_failing_test():
    assert 1 + 1 == 3
