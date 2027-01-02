"""The CLI, routes and validation helpers must still catch the same exception."""
import pytest

import jobwatcher
from jobwatcher import config, destinations, settings


def test_shared_validation_error():
    assert config.ConfigError is jobwatcher.ConfigError is settings.ConfigError
    with pytest.raises(config.ConfigError):
        destinations.ntfy_topic("invalid/topic")
