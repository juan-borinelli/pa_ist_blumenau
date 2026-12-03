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


# ---------------------------------------------------------------------------
# Esqueci minha senha
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(("texto", "esperado"), [("123456", "123456"), (" 123 456 ", "123456"), ("123-456", "123456")])
def test_normalizar_codigo(texto, esperado):
    from login import normalizar_codigo

    assert normalizar_codigo(texto) == esperado


@pytest.mark.parametrize(
    ("codigo", "nova", "confirmacao", "erro"),
    [
        ("12345", "nova-senha-123", "nova-senha-123", "código de 6 dígitos"),
        ("12a456", "nova-senha-123", "nova-senha-123", "código de 6 dígitos"),
        ("", "nova-senha-123", "nova-senha-123", "código de 6 dígitos"),
        ("123456", "curta", "curta", "pelo menos 10"),
        ("123456", "nova-senha-123", "nova-senha-124", "confirmação"),
    ],
)
def test_erros_redefinicao(codigo, nova, confirmacao, erro):
    from login import erros_redefinicao

    assert any(erro in e for e in erros_redefinicao(codigo, nova, confirmacao))


def test_redefinicao_valida():
    from login import erros_redefinicao

    assert erros_redefinicao("123 456", "nova-senha-123", "nova-senha-123") == []


def _cliente_falso(bloqueado=False, codigo_ok=True):
    from unittest.mock import MagicMock

    from supabase import AuthApiError

    sb = MagicMock()
    sb.rpc.return_value.execute.return_value.data = bloqueado
    if not codigo_ok:
        sb.auth.verify_otp.side_effect = AuthApiError("Token has expired or is invalid", 403, "otp_expired")
    return sb


def _rpcs(sb):
    return [c.args[0] for c in sb.rpc.call_args_list]


def test_redefinir_senha_bloqueado_nao_confere_codigo(monkeypatch):
    import login

    sb = _cliente_falso(bloqueado=True)
    monkeypatch.setattr(login, "cliente", lambda: sb)
    assert login.redefinir_senha("a@b.c", "123456", "nova-senha-123", "nova-senha-123") == login.MSG_CODIGO_INVALIDO
    sb.auth.verify_otp.assert_not_called()


def test_redefinir_senha_codigo_errado_conta_tentativa(monkeypatch):
    import login

    sb = _cliente_falso(codigo_ok=False)
    monkeypatch.setattr(login, "cliente", lambda: sb)
    assert login.redefinir_senha("a@b.c", "123456", "nova-senha-123", "nova-senha-123") == login.MSG_CODIGO_INVALIDO
    assert "registrar_falha_login" in _rpcs(sb)
    sb.auth.update_user.assert_not_called()


def test_redefinir_senha_ok_grava_audita_e_sai(monkeypatch):
    import login

    sb = _cliente_falso()
    monkeypatch.setattr(login, "cliente", lambda: sb)
    assert login.redefinir_senha("a@b.c", "123 456", "nova-senha-123", "nova-senha-123") is None
    sb.auth.verify_otp.assert_called_once_with({"email": "a@b.c", "token": "123456", "type": "recovery"})
    sb.auth.update_user.assert_called_once_with({"password": "nova-senha-123"})
    assert "registrar_senha_redefinida" in _rpcs(sb)
    sb.auth.sign_out.assert_called_once()


def test_redefinir_senha_recusada_tambem_sai(monkeypatch):
    from supabase import AuthApiError

    import login

    sb = _cliente_falso()
    sb.auth.update_user.side_effect = AuthApiError("same", 422, "same_password")
    monkeypatch.setattr(login, "cliente", lambda: sb)
    assert "diferente da anterior" in login.redefinir_senha("a@b.c", "123456", "nova-senha-123", "nova-senha-123")
    assert "registrar_senha_redefinida" not in _rpcs(sb)
    sb.auth.sign_out.assert_called_once()
