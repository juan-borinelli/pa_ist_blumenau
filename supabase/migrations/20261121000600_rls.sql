-- =====================================================================
-- 0006 · Row Level Security e privilégios
-- Regra geral: anon não lê nada; usuário autenticado e ativo lê o que
-- seu nível permite; escrita sempre por permissão (tem_permissao).
-- Regras finas de fluxo ficam nos triggers da migration 0005.
-- =====================================================================

-- Ninguém anônimo acessa tabela alguma (só as funções de login, abaixo)
revoke all on all tables in schema public from anon;
revoke all on all sequences in schema public from anon;
revoke execute on all functions in schema public from anon, public;
alter default privileges in schema public revoke all on tables from anon;
alter default privileges in schema public revoke execute on functions from anon, public;

-- Tabelas que o usuário nunca escreve direto (só triggers/funções security definer)
revoke insert, update, delete, truncate on public.auditoria, public.relatorio_historico from authenticated;
revoke all on public.tentativa_login from authenticated;

-- Funções que o app chama
grant execute on function public.login_bloqueado(text), public.registrar_falha_login(text) to anon, authenticated;
grant execute on function public.registrar_login_sucesso(), public.registrar_evento(text, text, text, text),
                          public.minhas_permissoes(), public.tem_permissao(text), public.nivel_usuario(),
                          public.config(text), public.hash_email(text), public.exigir(text) to authenticated;

-- RLS ligado (e forçado) em todas as tabelas do schema public
do $$
declare t record;
begin
  for t in select tablename from pg_tables where schemaname = 'public' loop
    execute format('alter table public.%I enable row level security', t.tablename);
    execute format('alter table public.%I force row level security', t.tablename);
  end loop;
end $$;

-- ---------- leitura: qualquer usuário interno ativo ----------
do $$
declare t text;
begin
  foreach t in array array[
    'cargo', 'permissao', 'configuracao', 'usuario',
    'cliente', 'ponto_coleta', 'matriz', 'origem_amostra', 'unidade_medida', 'unidade_alias',
    'celula_realizacao', 'ensaio', 'orgao_emissor', 'legislacao', 'classe_legislacao',
    'criterio_regulatorio', 'conversao_unidade', 'ponto_legislacao_padrao', 'regra_correlacao',
    'lote_importacao', 'pendencia_importacao', 'amostra', 'resultado_ensaio', 'relatorio',
    'relatorio_legislacao', 'avaliacao_conformidade', 'alerta_desvio', 'relatorio_historico'] loop
    execute format(
      'create policy %I on public.%I for select to authenticated using ((select public.tem_permissao(%L)))',
      t || '_ler', t, 'amostra.ver');
  end loop;
end $$;

create policy auditoria_ler on public.auditoria for select to authenticated
  using ((select public.tem_permissao('auditoria.ver')));

-- ---------- escrita por permissão: (tabela, permissão, permite delete) ----------
do $$
declare
  r record;
begin
  for r in select * from (values
      ('usuario',                 'usuario.gerenciar',      false),
      ('configuracao',            'usuario.gerenciar',      false),
      ('cliente',                 'cadastro.cliente_ponto', false),
      ('ponto_coleta',            'cadastro.cliente_ponto', false),
      ('ponto_legislacao_padrao', 'cadastro.cliente_ponto', true),
      ('matriz',                  'cadastro.catalogo',      false),
      ('origem_amostra',          'cadastro.catalogo',      false),
      ('unidade_medida',          'cadastro.catalogo',      false),
      ('unidade_alias',           'cadastro.catalogo',      true),
      ('celula_realizacao',       'cadastro.catalogo',      false),
      ('orgao_emissor',           'regulatorio.editar',     false),
      ('legislacao',              'regulatorio.editar',     false),
      ('classe_legislacao',       'regulatorio.editar',     false),
      ('criterio_regulatorio',    'regulatorio.editar',     true),
      ('conversao_unidade',       'regulatorio.editar',     true),
      ('regra_correlacao',        'regulatorio.editar',     false),
      ('amostra',                 'lote.importar',          false),
      ('resultado_ensaio',        'lote.importar',          false),
      ('pendencia_importacao',    'lote.importar',          false),
      ('relatorio',               'relatorio.conferir',     false),
      ('relatorio_legislacao',    'relatorio.conferir',     true),
      ('avaliacao_conformidade',  'relatorio.conferir',     true),
      ('alerta_desvio',           'relatorio.conferir',     false)
    ) as v(tabela, permissao, apaga)
  loop
    execute format('create policy %I on public.%I for insert to authenticated with check ((select public.tem_permissao(%L)))',
                   r.tabela || '_inserir', r.tabela, r.permissao);
    execute format('create policy %I on public.%I for update to authenticated using ((select public.tem_permissao(%L))) with check ((select public.tem_permissao(%L)))',
                   r.tabela || '_alterar', r.tabela, r.permissao, r.permissao);
    if r.apaga then
      execute format('create policy %I on public.%I for delete to authenticated using ((select public.tem_permissao(%L)))',
                     r.tabela || '_apagar', r.tabela, r.permissao);
    end if;
  end loop;
end $$;

-- Ensaio: o coordenador mantém o catálogo; o técnico só cria ensaio desconhecido
-- como 'pendente_revisao', sem avaliar conformidade, durante a importação.
create policy ensaio_inserir on public.ensaio for insert to authenticated
  with check (
    (select public.tem_permissao('cadastro.catalogo'))
    or ((select public.tem_permissao('lote.importar'))
        and situacao_cadastro = 'pendente_revisao' and not avalia_conformidade)
  );
create policy ensaio_alterar on public.ensaio for update to authenticated
  using ((select public.tem_permissao('cadastro.catalogo')))
  with check ((select public.tem_permissao('cadastro.catalogo')));

-- Lote: quem importa grava o próprio lote; transições validadas em fn_lote_regras
create policy lote_inserir on public.lote_importacao for insert to authenticated
  with check ((select public.tem_permissao('lote.importar')) and id_usuario = (select auth.uid()));
create policy lote_alterar on public.lote_importacao for update to authenticated
  using ((select public.tem_permissao('lote.importar')))
  with check ((select public.tem_permissao('lote.importar')));
