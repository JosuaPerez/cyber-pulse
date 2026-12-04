from app.generador import CARPETA_EJECUCIONES, preparar_carpeta_ejecucion


def test_cada_ejecucion_tiene_carpeta_propia(tmp_path):
    a = preparar_carpeta_ejecucion("noticia/1", base=tmp_path, conservar=5)
    b = preparar_carpeta_ejecucion("noticia/1", base=tmp_path, conservar=5)
    assert a != b and a.is_dir() and b.is_dir()
    assert a.parent == tmp_path / CARPETA_EJECUCIONES
    assert "/" not in a.name


def test_conserva_solo_las_mas_recientes(tmp_path):
    raiz = tmp_path / CARPETA_EJECUCIONES
    for nombre in ("20260101T000000000000Z-a", "20260102T000000000000Z-b",
                   "20260103T000000000000Z-c"):
        (raiz / nombre).mkdir(parents=True)
    nueva = preparar_carpeta_ejecucion("x", base=tmp_path, conservar=2)
    restantes = sorted(p.name for p in raiz.iterdir())
    assert restantes == ["20260103T000000000000Z-c", nueva.name]
