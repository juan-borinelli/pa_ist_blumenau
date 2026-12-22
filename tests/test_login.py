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


def _erro(status, codigo):
    from supabase import AuthApiError

    return AuthApiError("erro", status, codigo)


def _cliente_falso(reserva=7, codigo_ok=True, pode_enviar=True, permissoes=("lote.importar",)):
    """Cliente Supabase falso. `reserva` é o que reservar_tentativa devolve (None = no limite)."""
    from unittest.mock import MagicMock

    sb = MagicMock()
    respostas = {
        "reservar_tentativa": reserva,
        "pode_enviar_codigo": pode_enviar,
        "minhas_permissoes": [{"codigo": p} for p in permissoes],
    }

    def rpc(nome, params=None):
        chamada = MagicMock()
        chamada.execute.return_value.data = respostas.get(nome)
        return chamada

    sb.rpc.side_effect = rpc
    sb.table.return_value.select.return_value.eq.return_value.execute.return_value.data = [
        {"nome": "Pessoa Teste", "cargo": {"nome": "Técnico de laboratório", "nivel": 1}}
    ]
    sb.auth.sign_in_with_password.return_value.user.id = "u-1"
    sb.auth.verify_otp.return_value.user.id = "u-1"
    sb.auth.get_user.return_value.user.email = "a@ist.invalid"
    if not codigo_ok:
        sb.auth.verify_otp.side_effect = _erro(403, "otp_expired")
    return sb


def _rpcs(sb):
    return [c.args[0] for c in sb.rpc.call_args_list]


def _params(sb, nome):
    return [c.args[1] for c in sb.rpc.call_args_list if c.args[0] == nome]


@pytest.fixture
def sessao(monkeypatch):
    """st.session_state falso (dict) e login falso com o cliente devolvido pela fixture."""
    import login

    estado: dict = {}
    monkeypatch.setattr(login.st, "session_state", estado)

    def usar(sb):
        monkeypatch.setattr(login, "cliente", lambda: sb)
        estado["_sb"] = sb
        return estado

    return usar


# ---------------- login (achado 4 da auditoria de 21/12/2026: reserva atômica) ----------------
def test_login_no_limite_nao_chama_o_supabase(sessao):
    import login

    sb = _cliente_falso(reserva=None)
    sessao(sb)
    assert login.entrar("a@ist.invalid", "qualquer-123") == login.MSG_LOGIN_INVALIDO
    assert _params(sb, "reservar_tentativa") == [{"p_tipo": "senha", "p_email": "a@ist.invalid"}]
    sb.auth.sign_in_with_password.assert_not_called()


def test_login_reserva_antes_de_conferir_a_senha(sessao):
    import login

    sb = _cliente_falso()
    sb.auth.sign_in_with_password.side_effect = _erro(400, "invalid_credentials")
    sessao(sb)
    assert login.entrar("a@ist.invalid", "errada-12345") == login.MSG_LOGIN_INVALIDO
    assert _rpcs(sb) == ["reservar_tentativa"]  # a reserva já é a falha; nada de liberar


def test_login_com_429_devolve_a_reserva(sessao):
    import login

    sb = _cliente_falso(reserva=42)
    sb.auth.sign_in_with_password.side_effect = _erro(429, "over_request_rate_limit")
    sessao(sb)
    assert login.entrar("vitima@ist.invalid", "senha-correta-123") == login.MSG_SERVICO_OCUPADO
    assert _params(sb, "liberar_tentativa") == [{"p_id": 42}]


def test_login_com_erro_de_rede_devolve_a_reserva(sessao):
    import login

    sb = _cliente_falso(reserva=42)
    sb.auth.sign_in_with_password.side_effect = ConnectionError("rede")
    sessao(sb)
    with pytest.raises(ConnectionError):
        login.entrar("a@ist.invalid", "senha-correta-123")
    assert _params(sb, "liberar_tentativa") == [{"p_id": 42}]


def test_login_ok_registra_sucesso_e_abre_sessao(sessao):
    import login

    sb = _cliente_falso()
    estado = sessao(sb)
    assert login.entrar("a@ist.invalid", "senha-correta-123") is None
    assert "registrar_login_sucesso" in _rpcs(sb)
    assert estado["_auth"]["id"] == "u-1"


# ---------------- esqueci minha senha (achado 1) ----------------
def test_redefinir_senha_usa_o_contador_do_codigo(sessao):
    import login

    sb = _cliente_falso(reserva=None)
    sessao(sb)
    assert login.redefinir_senha("a@b.c", "123456", "nova-senha-123", "nova-senha-123") == login.MSG_CODIGO_INVALIDO
    assert _params(sb, "reservar_tentativa") == [{"p_tipo": "codigo", "p_email": "a@b.c"}]
    sb.auth.verify_otp.assert_not_called()


def test_redefinir_senha_codigo_errado_fica_como_falha(sessao):
    import login

    sb = _cliente_falso(codigo_ok=False)
    sessao(sb)
    assert login.redefinir_senha("a@b.c", "123456", "nova-senha-123", "nova-senha-123") == login.MSG_CODIGO_INVALIDO
    assert "liberar_tentativa" not in _rpcs(sb)
    sb.auth.update_user.assert_not_called()


def test_codigo_com_429_devolve_a_reserva(sessao):
    import login

    sb = _cliente_falso(reserva=9)
    sb.auth.verify_otp.side_effect = _erro(429, "over_request_rate_limit")
    sessao(sb)
    assert login.redefinir_senha("a@b.c", "123456", "nova-senha-123", "nova-senha-123") == login.MSG_SERVICO_OCUPADO
    assert _params(sb, "liberar_tentativa") == [{"p_id": 9}]


def test_redefinir_senha_ok_grava_e_entra_direto(sessao):
    import login

    sb = _cliente_falso()
    estado = sessao(sb)
    assert login.redefinir_senha("a@b.c", "123 456", "nova-senha-123", "nova-senha-123") is None
    sb.auth.verify_otp.assert_called_once_with({"email": "a@b.c", "token": "123456", "type": "recovery"})
    sb.auth.update_user.assert_called_once_with({"password": "nova-senha-123"})
    rpcs = _rpcs(sb)
    assert rpcs.index("registrar_senha_redefinida") < rpcs.index("registrar_login_sucesso")
    assert estado["_auth"]["id"] == "u-1"
    sb.auth.sign_out.assert_called_once_with({"scope": "others"})  # derruba só as outras sessões


def test_redefinir_senha_conta_sem_acesso_sai(sessao):
    import login

    sb = _cliente_falso(permissoes=())
    estado = sessao(sb)
    assert login.redefinir_senha("a@b.c", "123456", "nova-senha-123", "nova-senha-123") == login.MSG_SEM_ACESSO
    assert "_auth" not in estado
    assert "registrar_login_sucesso" not in _rpcs(sb)
    sb.auth.sign_out.assert_called_with()


def test_redefinir_senha_recusada_tambem_sai(sessao):
    import login

    sb = _cliente_falso()
    sb.auth.update_user.side_effect = _erro(422, "same_password")
    estado = sessao(sb)
    assert "diferente da anterior" in login.redefinir_senha("a@b.c", "123456", "nova-senha-123", "nova-senha-123")
    assert "registrar_senha_redefinida" not in _rpcs(sb)
    assert "_auth" not in estado
    sb.auth.sign_out.assert_called_once_with()


# ---------------- troca de senha logado (achado 5) ----------------
def _logado(estado):
    estado["_auth"] = {"id": "u-1"}


def test_troca_de_senha_usa_o_contador_do_usuario(sessao):
    import login

    sb = _cliente_falso()
    _logado(sessao(sb))
    assert login.alterar_senha("atual-12345", "nova-senha-123", "nova-senha-123") is None
    assert _params(sb, "reservar_tentativa") == [{"p_tipo": "troca"}]
    assert "concluir_troca_senha" in _rpcs(sb)


def test_troca_de_senha_no_limite_nao_confere(sessao):
    import login

    sb = _cliente_falso(reserva=None)
    _logado(sessao(sb))
    assert login.alterar_senha("atual-12345", "nova-senha-123", "nova-senha-123") == login.MSG_TROCA_BLOQUEADA
    sb.auth.sign_in_with_password.assert_not_called()


def test_troca_de_senha_atual_errada(sessao):
    import login

    sb = _cliente_falso()
    sb.auth.sign_in_with_password.side_effect = _erro(400, "invalid_credentials")
    _logado(sessao(sb))
    assert "Senha atual incorreta" in login.alterar_senha("errada-12345", "nova-senha-123", "nova-senha-123")
    assert "concluir_troca_senha" not in _rpcs(sb)
    sb.auth.update_user.assert_not_called()


# ---------------- auditoria de segurança de 04/12/2026 (itens 8 e 9) ----------------
@pytest.mark.parametrize(("status", "servico"), [(400, False), (403, False), (422, False), (429, True), (500, True)])
def test_erro_de_servico(status, servico):
    import login

    assert login.erro_de_servico(_erro(status, "x")) is servico


def test_pedido_de_codigo_barrado_pelo_limite_nao_chama_o_supabase(sessao):
    import login

    sb = _cliente_falso(pode_enviar=False)
    sessao(sb)
    assert login.enviar_codigo(" a@ist.invalid ") == login.MSG_LIMITE_CODIGO
    assert _params(sb, "pode_enviar_codigo") == [{"p_email": "a@ist.invalid"}]
    sb.auth.reset_password_for_email.assert_not_called()


def test_pedido_de_codigo_429_do_supabase_fica_neutro(sessao):
    import login

    sb = _cliente_falso()
    sb.auth.reset_password_for_email.side_effect = _erro(429, "over_email_send_rate_limit")
    sessao(sb)
    assert login.enviar_codigo("a@ist.invalid") is None  # não revela se a conta existe
