import json

import pytest

from app import revision_local


def test_borradores_conservan_sus_imagenes_tras_siguiente_render(tmp_path, monkeypatch):
    monkeypatch.setattr(revision_local.config, "MEDIA_DIR", tmp_path)
    imagen = tmp_path / "slide.png"
    imagen.write_bytes(b"primer-render")
    primera = revision_local.guardar_revision({"caption": "primera"}, [imagen], "noticia-1")
    imagen.write_bytes(b"segundo-render")
    segunda = revision_local.guardar_revision({"caption": "segunda"}, [imagen], "noticia-2")
    assert primera != segunda
    assert (primera / "slide_1.png").read_bytes() == b"primer-render"
    assert (segunda / "slide_1.png").read_bytes() == b"segundo-render"
    assert json.loads((primera / "manifest.json").read_text())["clave_historial"] == "noticia-1"


def test_copia_incompleta_no_se_marca_completa(tmp_path, monkeypatch):
    monkeypatch.setattr(revision_local.config, "MEDIA_DIR", tmp_path)
    with pytest.raises(FileNotFoundError):
        revision_local.guardar_revision({}, [tmp_path / "ausente.png"], "noticia")
    assert not list(tmp_path.rglob("manifest.json"))
