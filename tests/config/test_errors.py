from feedgap.config.errors import ConfigError


def test_config_error_lists_each_problem_on_its_own_line() -> None:
    error = ConfigError("first problem", "second problem")

    assert error.problems == ("first problem", "second problem")
    assert str(error) == "first problem\nsecond problem"
