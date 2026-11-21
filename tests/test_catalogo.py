"""UC10 · revisão de ensaio e analito normalizado."""

import pytest

from pipeline.catalogo import RevisaoEnsaio, normalizar_analito


@pytest.mark.parametrize(
    ("texto", "chave"),
    [
        ("Chumbo Total ", "chumbo total"),
        ("Pendimentalina", "pendimentalina"),
        ("Paration-Metil", "paration-metil"),
        ("Óleos  e Graxas", "oleos e graxas"),
        ("", None),
        ("   ", None),
        (None, None),
        ("x" * 200, "x" * 120),
    ],
)
def test_normalizar_analito(texto, chave):
    assert normalizar_analito(texto) == chave


def revisao(**kw):
    base = dict(
        descricao="pH",
        descricao_resumida=None,
        analito="pH",
        categoria="analitico",
        avalia_conformidade=True,
        id_unidade=1,
        id_celula=None,
        concluir=True,
    )
    return RevisaoEnsaio(**(base | kw))


def test_revisao_valida_e_corpo_da_rpc():
    r = revisao(descricao=" pH ", analito=" pH ", descricao_resumida="  ")
    assert r.erros() == []
    assert r.para_rpc() == {
        "descricao": "pH",
        "descricao_resumida": None,
        "analito": "ph",
        "categoria": "analitico",
        "avalia_conformidade": True,
        "id_unidade": 1,
        "id_celula": None,
        "situacao_cadastro": "ativo",
    }


@pytest.mark.parametrize(
    ("kw", "erro"),
    [
        ({"descricao": "  "}, "Informe a descrição"),
        ({"categoria": "outra"}, "Categoria inválida"),
        ({"categoria": "metadado_campo"}, "Só ensaio analítico"),
        ({"id_unidade": None}, "precisa de unidade"),
        ({"analito": " "}, "precisa de analito"),
        ({"descricao_resumida": "x" * 61}, "mais de 60"),
    ],
)
def test_revisao_com_erro(kw, erro):
    assert any(erro in e for e in revisao(**kw).erros())


def test_nao_avaliado_dispensa_unidade_e_analito_e_pode_ficar_pendente():
    r = revisao(categoria="metadado_campo", avalia_conformidade=False, id_unidade=None, analito=None, concluir=False)
    assert r.erros() == []
    assert r.para_rpc()["situacao_cadastro"] == "pendente_revisao"
