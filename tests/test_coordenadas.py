from decimal import Decimal

from pipeline.coordenadas import comparar_com_ponto, distancia_m, extrair_coordenada


def test_extrai_formato_do_ultralims():
    c = extrair_coordenada("-26.994307,-48.771248")
    assert (c.latitude, c.longitude) == (Decimal("-26.994307"), Decimal("-48.771248"))
    assert c.em_santa_catarina


def test_recusa_invalidos():
    assert extrair_coordenada("S") is None
    assert extrair_coordenada("-95.0,-48.0") is None
    assert extrair_coordenada(None) is None


def test_distancia_e_tolerancia():
    a = extrair_coordenada("-26.994307,-48.771248")
    b = extrair_coordenada("-26.923998,-48.666799")  # outro poço do exemplo
    assert 12_000 < distancia_m(a, b) < 13_500
    assert comparar_com_ponto(a, a, 100) == "ok"
    assert comparar_com_ponto(a, b, 100) == "divergente"
    assert comparar_com_ponto(a, None, 100) == "sem_coordenada_no_ponto"
