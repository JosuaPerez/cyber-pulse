"""Aísla los tests de la configuración local (.env) del desarrollador."""

import pytest

from app import config


@pytest.fixture(autouse=True)
def sin_respaldos_de_env(monkeypatch):
    # load_dotenv() lee el .env real; los tests que necesitan respaldo lo definen explícitamente.
    monkeypatch.setattr(config, "GEMINI_FALLBACK_MODELS", ())


@pytest.fixture(autouse=True)
def sin_ganchos_de_la_cola_real(monkeypatch):
    # validar_respuesta consulta la cola en SQLite; los tests no deben leer la base local.
    from app import analizador
    monkeypatch.setattr(analizador, "_aperturas_recientes", lambda: [])
