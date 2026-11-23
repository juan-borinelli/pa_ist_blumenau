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


def test_logado_ve_inicio_e_sair(monkeypatch):
    import login
    from repositorio import inicio

    monkeypatch.setattr(login, "cliente", lambda: object())
    monkeypatch.setattr(inicio, "contar", lambda sb, chave, nivel: 0)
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


def test_pagina_regulatorio_barra_o_coordenador():
    at = _pagina("pages/regulatorio.py", _auth({"amostra.ver", "lote.importar", "cadastro.catalogo", "lote.liberar"}))
    assert not at.title
    assert at.error[0].value == "Você não tem permissão para esta ação."


def _repo_regulatorio_falso(monkeypatch):
    """Dados fictícios em memória no lugar do Supabase (AppTest roda no mesmo processo)."""
    import login
    from pipeline.unidades import CatalogoUnidades, chave_unidade
    from repositorio import regulatorio as repo

    leg = {
        "id_legislacao": 1, "nome_legislacao": "CONAMA 430/2011", "numero_legislacao": "430", "descricao": None,
        "id_orgao": 1, "data_inicio_vigencia": "2011-05-16", "data_fim_vigencia": None, "ativo": True,
        "classe_legislacao": [{"id_classe": 5, "nome_classe": "Classe 2", "descricao": None, "ativo": True}],
    }  # fmt: skip
    crit = {
        "id_criterio": 9, "id_legislacao": 1, "id_classe": None, "id_ensaio": 10, "id_matriz": None, "id_origem": None,
        "id_unidade": 1, "tipo_limite": "maximo", "valor_min_permitido": None, "min_estrito": False,
        "valor_max_permitido": 5.0, "max_estrito": False, "valor_qualitativo": None, "texto_vmp": "até 5,0",
        "vigencia_inicio": "2011-05-16", "vigencia_fim": None, "ativo": True,
    }  # fmt: skip
    ensaios = [
        {"id_ensaio": 10, "codigo_ensaio": "239", "descricao": "Zinco", "analito": "zinco", "id_unidade": 1,
         "avalia_conformidade": True},
        {"id_ensaio": 11, "codigo_ensaio": "240", "descricao": "Zinco total", "analito": "zinco", "id_unidade": 1,
         "avalia_conformidade": True},
    ]  # fmt: skip
    monkeypatch.setattr(login, "cliente", lambda: None)
    monkeypatch.setattr(repo, "orgaos", lambda sb: [{"id_orgao": 1, "sigla": "CONAMA", "nome": None}])
    monkeypatch.setattr(repo, "legislacoes", lambda sb: [leg])
    monkeypatch.setattr(repo, "criterios", lambda sb: [crit])
    monkeypatch.setattr(repo, "ensaios", lambda sb: ensaios)
    monkeypatch.setattr(
        repo,
        "unidades",
        lambda sb: ([{"id_unidade": 1, "sigla": "mg/L"}], CatalogoUnidades(apelidos={chave_unidade("mg/L"): 1})),
    )
    monkeypatch.setattr(repo, "matrizes_e_origens", lambda sb: ([], []))
    monkeypatch.setattr(repo, "conversoes", lambda sb: [])


GERENTE = {"amostra.ver", "lote.importar", "lote.liberar", "cadastro.catalogo", "regulatorio.editar"}


def test_pagina_regulatorio_renderiza_e_interpreta_o_vmp(monkeypatch):
    _repo_regulatorio_falso(monkeypatch)
    at = _pagina("pages/regulatorio.py", _auth(GERENTE, nivel=3))
    assert not at.exception, at.exception
    assert at.title[0].value == "Legislações e critérios"
    novo_ensaio = next(s for s in at.selectbox if s.key == "novo_ensaio")
    novo_ensaio.select(11).run()
    assert not at.exception, at.exception
    next(t for t in at.text_input if t.key == "novo_vmp").input("até 2,0 mg/L").run()
    assert not at.exception, at.exception
    assert any("máximo v ≤ 2,0" in i.value for i in at.info)
    assert any("Limite conflitante" in w.value for w in at.warning)  # zinco 240 × zinco 239 (até 5,0)
    botao = next(b for b in at.button if b.label == "Cadastrar critério")
    assert botao.disabled  # exige confirmar o conflito


def test_pagina_regulatorio_vmp_invalido_mostra_motivo(monkeypatch):
    _repo_regulatorio_falso(monkeypatch)
    at = _pagina("pages/regulatorio.py", _auth(GERENTE, nivel=3))
    next(s for s in at.selectbox if s.key == "novo_ensaio").select(11).run()
    next(t for t in at.text_input if t.key == "novo_vmp").input("N.A").run()
    assert not at.exception, at.exception
    assert any("não tem limite" in e.value for e in at.error)


def _repo_usuarios_falso(monkeypatch, auth_id):
    import login
    from repositorio import usuarios as repo

    pessoas = [
        {"id_usuario": auth_id, "nome": "Pessoa Teste", "matricula": None, "registro_profissional": None,
         "funcao": None, "id_cargo": 3, "ativo": True, "criado_em": "2026-11-21T10:00:00+00:00",
         "email": "eu@exemplo.invalid", "ultimo_login": "2026-11-21T12:00:00+00:00"},
    ]  # fmt: skip
    monkeypatch.setattr(login, "cliente", lambda: None)
    monkeypatch.setattr(repo, "usuarios", lambda sb: pessoas)
    monkeypatch.setattr(
        repo, "cargos", lambda sb: [{"id_cargo": i, "nome": f"Cargo {i}", "nivel": i} for i in (1, 2, 3)]
    )
    monkeypatch.setattr(
        repo,
        "contas_sem_cadastro",
        lambda sb: [{"id": "x", "email": "novo@exemplo.invalid", "criado_em": "2026-11-21T09:00:00+00:00",
                     "confirmado": False}],
    )  # fmt: skip


def test_pagina_usuarios_mostra_conta_aguardando_e_lista(monkeypatch):
    auth = _auth({"amostra.ver", "usuario.gerenciar"}, nivel=3)
    _repo_usuarios_falso(monkeypatch, auth["id"])
    at = _pagina("pages/usuarios.py", auth)
    assert not at.exception, at.exception
    assert any("Contas aguardando cadastro (1)" in s.value for s in at.subheader)
    assert any("novo@exemplo.invalid" in m.value for m in at.markdown)


def test_pagina_usuarios_barra_o_coordenador():
    at = _pagina("pages/usuarios.py", _auth({"amostra.ver", "lote.liberar", "cadastro.catalogo"}))
    assert not at.title
    assert at.error[0].value == "Você não tem permissão para esta ação."


def test_pagina_conferencia_renderiza_vereditos(monkeypatch):
    import login
    from repositorio import clientes as repo_cad
    from repositorio import conferencia as repo
    from tests.test_repositorio_conferencia import dados_falsos

    dados = dados_falsos()
    dados["relatorio"]["parecer_sugerido"] = "Os resultados atendem, exceto para o parâmetro Zinco (CONAMA 430/2011)."
    dados["relatorio"]["parecer_conclusivo"] = "desfavoravel"
    dados["avaliacoes"] = [
        {"id_resultado": 100, "id_legislacao": 1, "status": "nao_atende", "motivo": None, "id_criterio": 5,
         "criterio_regulatorio": {"texto_vmp": "até 5,0"}},
    ]  # fmt: skip
    lista = [{"id_relatorio": 1, "parecer_conclusivo": "desfavoravel", "criado_em": "2026-11-22T10:00:00+00:00",
              "amostra": dados["relatorio"]["amostra"]}]  # fmt: skip
    monkeypatch.setattr(login, "cliente", lambda: None)
    monkeypatch.setattr(repo, "relatorios_em_conferencia", lambda sb: lista)
    monkeypatch.setattr(repo, "relatorios_conferidos", lambda sb: [])
    monkeypatch.setattr(repo, "dados_do_relatorio", lambda sb, i: dados)
    monkeypatch.setattr(repo_cad, "legislacoes", lambda sb: [
        {"id_legislacao": 1, "nome_legislacao": "CONAMA 430/2011", "ativo": True, "classe_legislacao": []}
    ])  # fmt: skip
    from pipeline.correlacao import Regra
    from repositorio import historico as repo_hist

    monkeypatch.setattr(repo_hist, "regras_correlacao", lambda sb: [Regra("Zinco", "Zinco total", "teste")])
    dados["alertas"] = [
        {"id_alerta": 3, "id_resultado": 100, "regra": "média + 1.2 × dp", "n_historico": 4, "media": 2.0,
         "desvio_padrao": 0.5, "limite_alerta": 2.6, "valor": 6.1, "status_alerta": "aberto", "observacao": None,
         "ciente_em": None},
    ]  # fmt: skip
    at = _pagina("pages/conferencia.py", _auth({"amostra.ver", "relatorio.conferir"}, nivel=2))
    assert not at.exception, at.exception
    tabela = at.dataframe[0].value
    assert list(tabela.columns) == [
        "Ensaio",
        "Resultado",
        "Unidade",
        "VMP · CONAMA 430/2011",
        "Situação · CONAMA 430/2011",
    ]
    assert tabela.iloc[0]["Situação · CONAMA 430/2011"] == "NÃO ATENDE"
    assert tabela.iloc[1]["Situação · CONAMA 430/2011"] == "—"  # coordenada não é avaliada
    assert any("exceto para o parâmetro Zinco" in m.value for m in at.markdown)
    assert any("6,1 acima do limite de alerta 2,6" in w.value for w in at.warning)
    assert [b.label for b in at.button if b.label == "Registrar ciência"] == ["Registrar ciência"]


def test_pagina_liberar_barra_o_tecnico():
    at = _pagina("pages/liberar.py", _auth({"amostra.ver", "lote.importar"}))
    assert at.error[0].value == "Você não tem permissão para esta ação."


def test_pagina_conferencia_vazia_mostra_os_encaminhados(monkeypatch):
    import login
    from repositorio import conferencia as repo

    conferido = {
        "id_relatorio": 2, "parecer_conclusivo": "favoravel", "conferido_em": "2026-11-22T01:21:00+00:00",
        "usuario": {"nome": "Pessoa Teste"},
        "amostra": {"codigo_interno": "70002", "ponto_coleta": {"nome_ponto": "Saída da ETE",
                    "cliente": {"nome_reduzido": "Têxtil Exemplo"}}},
    }  # fmt: skip
    monkeypatch.setattr(login, "cliente", lambda: None)
    monkeypatch.setattr(repo, "relatorios_em_conferencia", lambda sb: [])
    monkeypatch.setattr(repo, "relatorios_conferidos", lambda sb: [conferido])
    at = _pagina("pages/conferencia.py", _auth({"amostra.ver", "relatorio.conferir"}, nivel=2))
    assert not at.exception, at.exception
    assert at.expander[0].label == "Encaminhados para aprovação (1)"
    assert any("Amostra 70002 · Têxtil Exemplo · Saída da ETE · parecer favorável" in m.value for m in at.markdown)
    assert any("21/11/2026 22:21" in m.value for m in at.markdown)  # horário de São Paulo


def test_pagina_aprovacao_renderiza(monkeypatch):
    import login
    from repositorio import aprovacao as repo
    from repositorio import conferencia as repo_conf
    from tests.test_repositorio_conferencia import dados_falsos

    dados = dados_falsos()
    dados["relatorio"] |= {
        "parecer_sugerido": "Os resultados atendem.", "parecer_conclusivo": "favoravel", "parecer_final": None,
        "diagnostico": None, "recomendacao": None, "sugestao": None, "observacao_devolucao": None,
        "conferido_por": "outra-pessoa", "conferido_em": None,
    }  # fmt: skip
    conferido = {"id_relatorio": 1, "parecer_conclusivo": "favoravel", "usuario": {"nome": "Coord"},
                 "amostra": dados["relatorio"]["amostra"]}  # fmt: skip
    historico = [{"quando": "2026-11-22T01:21:00+00:00", "usuario": "Coord", "campo": "status_relatorio",
                  "valor_anterior": "em_conferencia", "valor_novo": "conferido", "id_usuario": "c"}]  # fmt: skip
    monkeypatch.setattr(login, "cliente", lambda: None)
    monkeypatch.setattr(repo_conf, "relatorios_conferidos", lambda sb: [conferido])
    monkeypatch.setattr(repo_conf, "dados_do_relatorio", lambda sb, i: dados)
    monkeypatch.setattr(repo, "historico", lambda sb, i: historico)
    monkeypatch.setattr(repo, "aprovados_recentes", lambda sb: [])
    at = _pagina("pages/aprovacao.py", _auth({"amostra.ver", "relatorio.aprovar", "parecer.alterar"}, nivel=3))
    assert not at.exception, at.exception
    assert at.text_area[0].value == "Os resultados atendem."
    assert [b.label for b in at.button] == ["Aprovar", "Devolver para a conferência"]


def test_pagina_aprovacao_barra_o_coordenador():
    at = _pagina("pages/aprovacao.py", _auth({"amostra.ver", "relatorio.conferir", "lote.liberar"}, nivel=2))
    assert at.error[0].value == "Você não tem permissão para esta ação."


def test_pagina_exportar_lista_e_gera(monkeypatch):
    import login
    from repositorio import exportacao as repo

    aprovado = {
        "id_relatorio": 7, "parecer_conclusivo": "favoravel", "aprovado_em": "2026-11-22T01:00:00+00:00",
        "amostra": {"codigo_interno": "70002", "codigo_externo": None, "data_hora_coleta": "2026-03-05T12:00:00+00:00",
                    "ponto_coleta": {"nome_ponto": "Saída da ETE", "cliente": {"nome_reduzido": "Têxtil"}}},
    }  # fmt: skip
    pedidos = []
    monkeypatch.setattr(login, "cliente", lambda: None)
    monkeypatch.setattr(repo, "aprovados", lambda sb, i, f: [aprovado])
    monkeypatch.setattr(repo, "exportar", lambda sb, ids: pedidos.append(ids) or b"PK")
    at = _pagina("pages/exportar.py", _auth({"amostra.ver", "relatorio.exportar"}, nivel=2))
    assert not at.exception, at.exception
    assert at.dataframe[0].value.iloc[0]["Amostra"] == "70002"
    at.button[0].click().run()
    assert not at.exception, at.exception
    assert pedidos == [[7]]  # sem seleção, exporta os do período
    assert any("registrada na auditoria" in s.value for s in at.success)


def test_pagina_exportar_barra_o_tecnico():
    at = _pagina("pages/exportar.py", _auth({"amostra.ver", "lote.importar"}))
    assert at.error[0].value == "Você não tem permissão para esta ação."


def test_pagina_consulta_para_o_tecnico(monkeypatch):
    import login
    from repositorio import clientes as repo_cad
    from repositorio import consulta as repo
    from tests.test_repositorio_conferencia import dados_falsos

    amostra = {"id_amostra": 7, "codigo_interno": "70002", "codigo_externo": None, "status_amostra": "aprovada",
               "data_hora_coleta": "2026-03-05T12:00:00+00:00", "id_lote": 3,
               "ponto_coleta": {"nome_ponto": "Saída da ETE", "cliente": {"nome_reduzido": "Têxtil"}}}  # fmt: skip
    dados = dados_falsos()
    dados["relatorio"] |= {"status_relatorio": "aprovado", "parecer_final": "Os resultados atendem.",
                           "parecer_conclusivo": "favoravel"}  # fmt: skip
    dados["alertas"] = []
    monkeypatch.setattr(login, "cliente", lambda: None)
    monkeypatch.setattr(repo_cad, "clientes", lambda sb: [])
    monkeypatch.setattr(repo_cad, "pontos", lambda sb: [])
    monkeypatch.setattr(repo, "buscar", lambda sb, **kw: [amostra])
    monkeypatch.setattr(repo, "detalhe", lambda sb, i: dados)
    at = _pagina("pages/consulta.py", _auth({"amostra.ver", "lote.importar"}))
    assert not at.exception, at.exception
    assert at.dataframe[0].value.iloc[0]["Situação"] == "aprovada"


def test_pagina_historico_desenha_e_mostra_tendencia(monkeypatch):
    import login
    from pipeline.historico import ParametrosDesvio
    from repositorio import clientes as repo_cad
    from repositorio import historico as repo

    linhas = [
        {"id_resultado": i, "codigo_amostra": f"7000{i}", "data_hora_coleta": f"2026-0{i + 1}-10T12:00:00+00:00",
         "operador": "=", "valor": 10 + i, "id_unidade": 1, "unidade": "mg/L", "aprovada": i < 4}
        for i in range(6)
    ][::-1]  # fmt: skip
    monkeypatch.setattr(login, "cliente", lambda: None)
    monkeypatch.setattr(
        repo_cad, "pontos", lambda sb: [{"id_ponto_coleta": 4, "id_cliente": 1, "nome_ponto": "ETE", "ativo": True}]
    )
    monkeypatch.setattr(
        repo_cad, "clientes", lambda sb: [{"id_cliente": 1, "nome_reduzido": "Têxtil", "razao_social": "T"}]
    )
    monkeypatch.setattr(repo, "analitos", lambda sb: ["zinco"])
    monkeypatch.setattr(repo, "parametros", lambda sb: ParametrosDesvio())
    monkeypatch.setattr(repo, "historico", lambda sb, *a: linhas)
    monkeypatch.setattr(repo, "limites_do_analito", lambda sb, p, a: [
        {"legislacao": "CONAMA 430/2011", "texto_vmp": "até 20", "valor_max_permitido": 20, "valor_min_permitido": None}
    ])  # fmt: skip
    at = _pagina("pages/historico.py", _auth({"amostra.ver", "historico.analisar"}, nivel=2))
    assert not at.exception, at.exception
    tabela = at.dataframe[0].value
    assert len(tabela) == 6
    assert list(tabela["Situação"]) == ["ainda não aprovada"] * 2 + ["aprovada"] * 4  # do mais novo ao mais velho
    assert any("últimos 4 resultados aprovados" in c.value for c in at.caption)  # as 2 pendentes ficam fora
    assert any("5 ou mais medições aprovadas" in c.value for c in at.caption)


def test_pagina_historico_barra_o_tecnico():
    at = _pagina("pages/historico.py", _auth({"amostra.ver", "lote.importar"}))
    assert at.error[0].value == "Você não tem permissão para esta ação."


def test_pagina_auditoria_lista_e_mostra_antes_e_depois(monkeypatch):
    import login
    from repositorio import auditoria as repo

    linhas = [
        {"id_auditoria": 2, "quando": "2026-11-21T13:00:00+00:00", "id_usuario": None, "acao": "LIMPEZA",
         "entidade": "sistema", "id_entidade": None, "antes": None, "depois": None,
         "detalhe": '{"pendencias": 0}'},
        {"id_auditoria": 1, "quando": "2026-11-21T12:00:00+00:00", "id_usuario": "u1", "acao": "UPDATE",
         "entidade": "relatorio", "id_entidade": "9", "antes": {"status_relatorio": "em_conferencia"},
         "depois": {"status_relatorio": "conferido"}, "detalhe": None},
    ]  # fmt: skip
    monkeypatch.setattr(login, "cliente", lambda: None)
    monkeypatch.setattr(repo, "usuarios", lambda sb: {"u1": "Coordenador Teste"})
    monkeypatch.setattr(repo, "buscar", lambda sb, f: (linhas, True))
    at = _pagina("pages/auditoria.py", _auth({"amostra.ver", "auditoria.ver"}, nivel=3))
    assert not at.exception, at.exception
    tabela = at.dataframe[0].value
    assert list(tabela["Usuário"]) == ["sistema", "Coordenador Teste"]
    assert list(tabela["Resumo"]) == ['{"pendencias": 0}', "status_relatorio"]
    assert "500" in at.warning[0].value


def test_pagina_auditoria_barra_o_coordenador():
    at = _pagina("pages/auditoria.py", _auth({"amostra.ver", "relatorio.conferir"}, nivel=2))
    assert at.error[0].value == "Você não tem permissão para esta ação."
