"""Aísla los tests de la configuración local (.env) del desarrollador."""

import pytest

from app import config


@pytest.fixture(autouse=True)
def sin_respaldos_de_env(monkeypatch):
    # load_dotenv() lee el .env real; los tests que necesitan respaldo lo definen explícitamente.
    monkeypatch.setattr(config, "GEMINI_FALLBACK_MODELS", ())
