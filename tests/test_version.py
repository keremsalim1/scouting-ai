"""One version number: the package's own."""

from importlib.metadata import version

import football_ai
from football_ai.api.app import create_app


def test_package_and_api_report_the_released_version() -> None:
    assert football_ai.__version__ == version("football-ai")
    assert create_app().version == football_ai.__version__
