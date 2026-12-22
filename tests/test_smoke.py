import importlib.metadata

import alrm


def test_given_installed_alrm_when_reading_package_metadata_then_version_matches() -> None:
    assert importlib.metadata.version("alrm") == alrm.__version__
