"""UC01 no app (AppTest do Streamlit, sem rede): login, navegação por permissão, expiração."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from streamlit.testing.v1 import AppTest

MAIN = str(Path(__file__).parent.parent / "main.py")


def _app(auth=None):
    at = AppTest.from_file(MAIN, default_timeout=10)
    if auth is not None:
        at.session_state["_auth"] = auth
    return at.run()


def _auth(permissoes, **kw):
    agora = datetime.now(UTC)
    base = {
        "id": "00000000-0000-0000-0000-000000000001",
        "nome": "Pessoa Teste",
        "cargo": "Técnico de laboratório",
        "nivel": 1,
        "permissoes": frozenset(permissoes),
        "login_em": agora,
        "ultimo_acesso": agora,
    }
    return base | kw


def test_sem_login_mostra_so_o_formulario():
    at = _app()
    assert not at.exception
    assert [t.label for t in at.text_input] == ["E-mail", "Senha"]
    assert not at.sidebar.button  # sem botão Sair


def test_logado_ve_inicio_e_sair():
    at = _app(_auth({"amostra.ver", "lote.importar"}))
    assert not at.exception
    assert at.title[0].value == "Olá, Pessoa Teste"
    assert [b.label for b in at.sidebar.button] == ["Sair"]


def test_sem_nenhuma_permissao_ve_aviso_e_nenhuma_pagina():
    at = _app(_auth(set()))
    assert not at.exception
    assert not at.title
    assert "não tem acesso" in at.warning[0].value


def test_sessao_inativa_volta_ao_login_com_aviso():
    velho = datetime.now(UTC) - timedelta(minutes=31)
    at = _app(_auth({"amostra.ver"}, login_em=velho, ultimo_acesso=velho))
    assert not at.exception
    assert "_auth" not in at.session_state
    assert "30 minutos" in at.info[0].value


# Logout: o AppTest não reexecuta o main.py com st.navigation depois do clique;
# testado no navegador (Playwright).


def _pagina(arquivo, auth):
    at = AppTest.from_file(str(Path(__file__).parent.parent / arquivo), default_timeout=10)
    at.session_state["_auth"] = auth
    return at.run()


def test_pagina_importar_mostra_o_envio_para_o_tecnico():
    at = _pagina("pages/importar.py", _auth({"amostra.ver", "lote.importar"}))
    assert not at.exception and not at.error
    assert at.title[0].value == "Importar resultados"


def test_pagina_importar_barra_quem_nao_tem_permissao():
    at = _pagina("pages/importar.py", _auth({"amostra.ver"}))
    assert not at.title
    assert at.error[0].value == "Você não tem permissão para esta ação."


def test_pagina_pendencias_barra_quem_nao_tem_permissao():
    at = _pagina("pages/pendencias.py", _auth({"amostra.ver"}))
    assert not at.title
    assert at.error[0].value == "Você não tem permissão para esta ação."


def test_pagina_catalogo_barra_o_tecnico():
    at = _pagina("pages/catalogo.py", _auth({"amostra.ver", "lote.importar"}))
    assert not at.title
    assert at.error[0].value == "Você não tem permissão para esta ação."


def test_pagina_clientes_barra_o_tecnico():
    at = _pagina("pages/clientes.py", _auth({"amostra.ver", "lote.importar"}))
    assert not at.title
    assert at.error[0].value == "Você não tem permissão para esta ação."
