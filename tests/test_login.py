"""UC01 · regras puras de sessão e navegação (sem Supabase e sem servidor Streamlit)."""

from datetime import UTC, datetime, timedelta

import pytest

from login import motivo_expiracao, permissoes_da_resposta
from main import Pagina, paginas_permitidas

T0 = datetime(2026, 11, 21, 8, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("login_em", "ultimo", "agora", "motivo"),
    [
        (T0, T0, T0 + timedelta(minutes=30), None),  # exatamente 30 min: ainda vale
        (T0, T0, T0 + timedelta(minutes=30, seconds=1), "inatividade"),
        (T0, T0 + timedelta(hours=9, minutes=50), T0 + timedelta(hours=10), None),
        (T0, T0 + timedelta(hours=9, minutes=59), T0 + timedelta(hours=10, seconds=1), "duracao"),
        (T0, T0, T0 + timedelta(hours=11), "duracao"),  # duração vence a inatividade
    ],
)
def test_motivo_expiracao(login_em, ultimo, agora, motivo):
    assert motivo_expiracao(login_em, ultimo, agora) == motivo


@pytest.mark.parametrize(
    ("dados", "esperado"),
    [
        (["amostra.ver", "lote.importar"], {"amostra.ver", "lote.importar"}),
        ([{"minhas_permissoes": "amostra.ver"}], {"amostra.ver"}),
        ([], set()),
        (None, set()),
        ([None, 3], set()),
    ],
)
def test_permissoes_da_resposta(dados, esperado):
    assert permissoes_da_resposta(dados) == esperado


PAGS = [
    Pagina("a.py", "A", "", "amostra.ver", "Geral"),
    Pagina("b.py", "B", "", "lote.liberar", "Conferência"),
    Pagina("c.py", "C", "", "usuario.gerenciar", "Administração"),
]


def test_tecnico_ve_so_o_nivel_1():
    grupos = paginas_permitidas(frozenset({"amostra.ver", "lote.importar"}), PAGS)
    assert {s: [p.arquivo for p in ps] for s, ps in grupos.items()} == {"Geral": ["a.py"]}


def test_sem_permissao_nao_ve_nada():
    assert paginas_permitidas(frozenset(), PAGS) == {}


def test_gerente_ve_tudo_por_secao():
    grupos = paginas_permitidas(frozenset({"amostra.ver", "lote.liberar", "usuario.gerenciar"}), PAGS)
    assert list(grupos) == ["Geral", "Conferência", "Administração"]


@pytest.mark.parametrize(
    ("atual", "nova", "confirmacao", "erro"),
    [
        ("velha-senha-1", "curta", "curta", "pelo menos 10"),
        ("mesma-senha-123", "mesma-senha-123", "mesma-senha-123", "diferente da atual"),
        ("velha-senha-1", "nova-senha-123", "nova-senha-124", "confirmação"),
    ],
)
def test_erros_nova_senha(atual, nova, confirmacao, erro):
    from login import erros_nova_senha

    assert any(erro in e for e in erros_nova_senha(atual, nova, confirmacao))


def test_nova_senha_valida():
    from login import erros_nova_senha

    assert erros_nova_senha("velha-senha-1", "nova-senha-123", "nova-senha-123") == []
