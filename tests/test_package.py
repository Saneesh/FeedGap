from importlib.metadata import version

import feedgap


def test_package_exposes_installed_version() -> None:
    assert feedgap.__version__ == version("feedgap")
