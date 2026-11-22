"""UC09 · cliente, ponto e o problema 3 (coordenada da coleta × ponto) no vínculo."""

from decimal import Decimal

import pytest

from pipeline.cadastros import Cliente, ColetaComCoordenada, Ponto, cnpj_valido, pendencias_de_coordenada
from pipeline.coordenadas import Coordenada

D = Decimal


@pytest.mark.parametrize(
    ("cnpj", "valido"),
    [
        ("11222333000181", True),
        ("11.222.333/0001-81", True),
        ("44555666000181", True),
        ("11222333000180", False),  # dígito verificador errado
        ("44555666000199", False),
        ("00000000000000", False),  # todos iguais
        ("1122233300018", False),  # 13 dígitos
        ("", False),
        (None, False),
    ],
)
def test_cnpj(cnpj, valido):
    assert cnpj_valido(cnpj) is valido


def test_cliente_valido_normaliza_para_o_banco():
    c = Cliente(" Indústria X Ltda ", " X ", "11.222.333/0001-81", " contato@x.invalid ", "")
    assert c.erros() == []
    assert c.para_banco() == {
        "razao_social": "Indústria X Ltda",
        "nome_reduzido": "X",
        "cnpj": "11222333000181",
        "email": "contato@x.invalid",
        "telefone": None,
    }


@pytest.mark.parametrize(
    ("kw", "erro"),
    [
        ({"razao_social": "X"}, "Razão social"),
        ({"cnpj": "11222333000180"}, "CNPJ inválido"),
        ({"email": "sem-arroba"}, "E-mail inválido"),
    ],
)
def test_cliente_com_erro(kw, erro):
    base = dict(razao_social="Cliente Ltda", nome_reduzido=None, cnpj=None, email=None, telefone=None)
    assert any(erro in e for e in Cliente(**(base | kw)).erros())


def ponto(**kw):
    base = dict(
        id_cliente=1,
        nome_ponto="Saída da ETE",
        codigo_ponto="ETE-01",
        cidade="Blumenau",
        uf="sc",
        latitude="-26,900000",
        longitude="-49.07",
        id_origem_padrao=None,
    )
    return Ponto(**(base | kw))


def test_ponto_valido_aceita_virgula_e_ponto():
    p = ponto()
    assert p.erros() == []
    dados = p.para_banco()
    assert (dados["uf"], dados["latitude"], dados["longitude"]) == ("SC", "-26.900000", "-49.07")


def test_ponto_sem_coordenadas_e_valido():
    assert ponto(latitude="", longitude=" ").erros() == []
    assert ponto(latitude=None, longitude=None).para_banco()["latitude"] is None


@pytest.mark.parametrize(
    ("kw", "erro"),
    [
        ({"nome_ponto": " "}, "nome do ponto"),
        ({"uf": "XX"}, "UF inválida"),
        ({"latitude": "abc"}, "devem ser números"),
        ({"longitude": ""}, "juntas"),
        ({"latitude": "-91"}, "Latitude fora"),
        ({"longitude": "181"}, "Longitude fora"),
        ({"latitude": "-26.1234567"}, "6 casas"),
    ],
)
def test_ponto_com_erro(kw, erro):
    assert any(erro in e for e in ponto(**kw).erros())


def coleta(texto):
    return ColetaComCoordenada(1, 2, "70001", texto)


PONTO = Coordenada(D("-26.900000"), D("-49.070000"))


def test_coordenada_dentro_da_tolerancia_nao_gera_pendencia():
    assert pendencias_de_coordenada([coleta("-26.900500,-49.070000")], PONTO, 100, "ETE") == []  # ~56 m


def test_coordenada_divergente_gera_pendencia_nivel_2_nao_bloqueante():
    [p] = pendencias_de_coordenada([coleta("-26.910000,-49.070000")], PONTO, 100, "Saída da ETE")  # ~1,1 km
    assert (p["tipo"], p["bloqueante"], p["nivel_resolucao"], p["id_amostra"]) == ("coordenada_divergente", False, 2, 2)
    assert p["mensagem"] == "Amostra 70001: coleta a 1112 m do ponto Saída da ETE (tolerância 100 m)"
    assert p["valor_original"] == "-26.910000,-49.070000"


def test_ponto_sem_coordenada_sugere_preencher():
    [p] = pendencias_de_coordenada([coleta("-26.9,-49.07")], None, 100, "Saída da ETE")
    assert "não tem coordenadas" in p["mensagem"]


def test_fora_de_santa_catarina_e_texto_que_nao_e_coordenada():
    [p] = pendencias_de_coordenada([coleta("-23.55,-46.63"), coleta("S")], PONTO, 100, "ETE")
    assert p["mensagem"].endswith("fora de Santa Catarina")


def test_usuario_valido_normaliza():
    from pipeline.cadastros import Usuario

    u = Usuario(" Maria Teste ", 2, " 123 ", "", " Analista ")
    assert u.erros() == []
    assert u.para_banco() == {
        "nome": "Maria Teste",
        "id_cargo": 2,
        "matricula": "123",
        "registro_profissional": None,
        "funcao": "Analista",
    }


@pytest.mark.parametrize(
    ("kw", "erro"),
    [
        ({"nome": "M"}, "Nome"),
        ({"id_cargo": 4}, "Cargo inválido"),
        ({"matricula": "x" * 31}, "Matrícula"),
        ({"funcao": "x" * 81}, "Função"),
    ],
)
def test_usuario_com_erro(kw, erro):
    from pipeline.cadastros import Usuario

    assert any(erro in e for e in Usuario(**({"nome": "Maria", "id_cargo": 1} | kw)).erros())
