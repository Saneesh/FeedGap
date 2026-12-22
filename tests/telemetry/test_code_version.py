from importlib.metadata import version

from feedgap.telemetry.code_version import GitState, code_version


def test_clean_checkout_adds_the_short_commit() -> None:
    version = code_version(package_version="0.1.0", git_state=lambda: GitState("1a2b3c4", False))

    assert version == "0.1.0@1a2b3c4"


def test_uncommitted_changes_add_dirty() -> None:
    version = code_version(package_version="0.1.0", git_state=lambda: GitState("1a2b3c4", True))

    assert version == "0.1.0@1a2b3c4+dirty"


def test_without_git_the_package_version_alone() -> None:
    assert code_version(package_version="0.1.0", git_state=lambda: None) == "0.1.0"


def test_default_uses_the_installed_package_version() -> None:
    assert code_version(git_state=lambda: None) == version("feedgap")
