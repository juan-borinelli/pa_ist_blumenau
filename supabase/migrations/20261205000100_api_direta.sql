-- =====================================================================
-- 0022 · Regras de fluxo que valem também para quem chama a API direto
-- (auditoria de segurança de 04/12/2026, com o repositório público).
-- A chave publishable é pública por definição: com ela e o próprio login,
-- qualquer funcionário chama PostgREST/RPC sem passar pela prévia do
-- Streamlit. Até aqui o banco confiava em valores que só a prévia filtrava.
--   1. bloqueio e nível da pendência vêm do tipo (catálogo no banco), e o
--      gravar_lote gera ele mesmo a pendência ensaio_desconhecido;
--   2. gravar_lote só grava resultados/pendências das amostras do payload;
--   3/4. resultado só muda com a amostra 'importada'; o status da amostra
--      acompanha o relatório; amostra liberada não muda de dados;
--   5. pendência não troca de lote, amostra, resultado, ensaio nem texto;
--   6. relatório só nasce 'em_conferencia', no lote liberado (liberar_lote);
--   7. registrar_evento exige usuário ativo, a permissão da ação e tamanho.
-- Testes: supabase/tests/10_fluxo_e_permissoes.sql, seção "API direta".
-- =====================================================================

-- ---------- 1. catálogo de pendências (espelha pipeline/modelos.py) ----------
create or replace function public.regra_pendencia(p_tipo text, out bloqueante boolean, out nivel_resolucao smallint)
language sql immutable
set search_path = public
as $$
  select v.b, v.n::smallint
  from (values
    ('amostra_sem_ponto',     true,  1), ('valor_nao_reconhecido', true,  1), ('sem_resultado',      false, 1),
    ('ensaio_desconhecido',   true,  2), ('coordenada_divergente', false, 2), ('unidade_divergente', true,  3),
    ('vmp_divergente',        true,  3), ('criterio_faltante',     true,  3), ('limite_conflitante', false, 3),
    ('amostra_ja_aprovada',   true,  3)
  ) as v(t, b, n)
  where v.t = p_tipo;
$$;
revoke execute on function public.regra_pendencia(text) from anon, public;
grant execute on function public.regra_pendencia(text) to authenticated;

create or replace function public.fn_pendencia_insere()
returns trigger language plpgsql
set search_path = public
as $$
declare
  v_regra record;
  v_status text;
begin
  select * into v_regra from regra_pendencia(new.tipo);
  if v_regra.bloqueante is null then
    raise exception 'Tipo de pendência inválido: %', new.tipo;
  end if;
  new.bloqueante := v_regra.bloqueante;
  new.nivel_resolucao := v_regra.nivel_resolucao;
  new.resolvida := false; new.resolvida_por := null; new.resolvida_em := null; new.resolucao := null;
  if new.id_amostra is not null then
    select status_amostra into v_status from amostra where id_amostra = new.id_amostra;
    if not (v_status = 'importada' or (new.tipo = 'amostra_ja_aprovada' and v_status = 'aprovada')) then
      raise exception 'Pendência só pode ser aberta em amostra ainda não liberada (status: %)', v_status;
    end if;
  end if;
  return new;
end $$;
revoke execute on function public.fn_pendencia_insere() from anon, public;
create trigger trg_pendencia_insere before insert on public.pendencia_importacao
for each row execute function public.fn_pendencia_insere();

-- ---------- 5. pendência: os vínculos e o texto não mudam ----------
create or replace function public.fn_pendencia_regras()
returns trigger language plpgsql
set search_path = public
as $$
begin
  if new.resolvida and not old.resolvida then
    if coalesce(nivel_usuario(), 0) < old.nivel_resolucao then
      raise exception 'Esta pendência exige cargo de nível %', old.nivel_resolucao using errcode = '42501';
    end if;
    new.resolvida_por := auth.uid(); new.resolvida_em := now();
  elsif not new.resolvida then
    new.resolvida_por := null; new.resolvida_em := null;
  else
    new.resolvida_por := old.resolvida_por; new.resolvida_em := old.resolvida_em;
  end if;
  if (new.id_lote, new.id_amostra, new.id_resultado, new.id_ensaio, new.mensagem)
     is distinct from (old.id_lote, old.id_amostra, old.id_resultado, old.id_ensaio, old.mensagem) then
    raise exception 'Pendência % não muda de lote, amostra, resultado, ensaio nem de texto', old.id_pendencia;
  end if;
  new.nivel_resolucao := old.nivel_resolucao; new.bloqueante := old.bloqueante; new.tipo := old.tipo;
  return new;
end $$;

-- ---------- 3/4. resultado só muda enquanto a amostra está 'importada' ----------
create or replace function public.fn_resultado_editavel()
returns trigger language plpgsql
set search_path = public
as $$
declare v_status text;
begin
  if tg_op <> 'INSERT' then
    select status_amostra into v_status from amostra where id_amostra = old.id_amostra;
    if v_status is distinct from 'importada' then
      raise exception 'Amostra % está %: resultados só mudam antes da liberação', old.id_amostra, v_status;
    end if;
  end if;
  if tg_op <> 'DELETE' then
    select status_amostra into v_status from amostra where id_amostra = new.id_amostra;
    if v_status is distinct from 'importada' then
      raise exception 'Amostra % está %: resultados só mudam antes da liberação', new.id_amostra, v_status;
    end if;
  end if;
  return coalesce(new, old);
end $$;
revoke execute on function public.fn_resultado_editavel() from anon, public;
drop trigger trg_resultado_congelado on public.resultado_ensaio;
create trigger trg_resultado_editavel before insert or update or delete on public.resultado_ensaio
for each row execute function public.fn_resultado_editavel();

-- ---------- 4. amostra: nasce importada, status acompanha o relatório ----------
create or replace function public.fn_amostra_fluxo()
returns trigger language plpgsql
set search_path = public
as $$
declare v_relatorio text; v_esperado text;
begin
  if tg_op = 'INSERT' then
    if new.status_amostra is distinct from 'importada' then
      raise exception 'Amostra nova entra como importada';
    end if;
    return new;
  end if;

  if new.status_amostra is distinct from old.status_amostra then
    if new.status_amostra = 'cancelada' then
      perform exigir('relatorio.aprovar');
    else
      select status_relatorio, case status_relatorio when 'em_conferencia' then 'em_conferencia'
                                                     when 'conferido' then 'conferida'
                                                     when 'aprovado' then 'aprovada' end
        into v_relatorio, v_esperado
      from relatorio where id_amostra = old.id_amostra and status_relatorio <> 'cancelado';
      if new.status_amostra is distinct from v_esperado then
        raise exception 'O status da amostra % acompanha o relatório (relatório: %)', old.codigo_interno,
          coalesce(v_relatorio, 'nenhum');
      end if;
    end if;
  end if;

  -- depois da liberação só o status muda (pelo relatório) e a coordenada temporária é apagada
  if old.status_amostra <> 'importada'
     and ((to_jsonb(new) - 'status_amostra' - 'coordenada_coleta') is distinct from
          (to_jsonb(old) - 'status_amostra' - 'coordenada_coleta')
          or (new.coordenada_coleta is not null and new.coordenada_coleta is distinct from old.coordenada_coleta)) then
    raise exception 'Amostra % já liberada: dados só mudam antes da liberação', old.codigo_interno;
  end if;
  return new;
end $$;
revoke execute on function public.fn_amostra_fluxo() from anon, public;
create trigger trg_amostra_fluxo before insert or update on public.amostra
for each row execute function public.fn_amostra_fluxo();

-- ---------- 6. relatório só nasce em conferência, pelo liberar_lote ----------
create or replace function public.fn_relatorio_insere()
returns trigger language plpgsql
set search_path = public
as $$
begin
  perform exigir('lote.liberar');
  if new.status_relatorio is distinct from 'em_conferencia' then
    raise exception 'Relatório novo entra em conferência';
  end if;
  if not exists (select 1 from amostra a join lote_importacao l on l.id_lote = a.id_lote
                 where a.id_amostra = new.id_amostra and a.status_amostra = 'importada'
                   and a.id_ponto_coleta is not null and l.status_lote = 'liberado') then
    raise exception 'Relatório só é criado ao liberar o lote da amostra';
  end if;
  if exists (select 1 from resultado_ensaio where id_amostra = new.id_amostra
               and status_resultado in ('sem_resultado', 'nao_reconhecido')) then
    raise exception 'Amostra com ensaio sem resultado não gera relatório';
  end if;
  new.conferido_por := null; new.conferido_em := null;
  new.aprovado_por := null; new.aprovado_em := null;
  new.parecer_final := null; new.criado_em := now();
  return new;
end $$;
revoke execute on function public.fn_relatorio_insere() from anon, public;
create trigger trg_relatorio_insere before insert on public.relatorio
for each row execute function public.fn_relatorio_insere();

-- ---------- 1/2. gravar_lote (0012) com guarda de payload ----------
create or replace function public.gravar_lote(p_lote jsonb)
returns integer
language plpgsql security invoker
set search_path = public
as $$
declare
  v_lote integer;
  v_conflitos text;
  v_fora text;
begin
  perform exigir('lote.importar');

  -- Reimportação só de amostra ainda 'importada' cujo lote não está aguardando liberação (rejeitado, cancelado,
  -- ou liberado com a amostra incompleta: reimportar é como ela recebe os resultados que faltavam).
  -- Amostra aprovada não vem em p_lote->'amostras' (vira pendência amostra_ja_aprovada).
  select string_agg(a.codigo_interno, ', ' order by a.codigo_interno) into v_conflitos
  from jsonb_array_elements(p_lote->'amostras') x
  join amostra a on a.codigo_interno = x->>'codigo_interno'
  join lote_importacao l on l.id_lote = a.id_lote
  where a.status_amostra <> 'importada' or l.status_lote = 'aguardando_liberacao';
  if v_conflitos is not null then
    raise exception 'Amostras já importadas em outro lote em andamento: %', left(v_conflitos, 300);
  end if;

  -- Resultados e pendências só das amostras que passaram pela guarda acima
  -- (exceção: amostra_ja_aprovada aponta a amostra aprovada; fn_pendencia_insere confere o status).
  select string_agg(distinct x->>'codigo_amostra', ', ') into v_fora
  from (select x from jsonb_array_elements(coalesce(p_lote->'resultados', '[]')) x
        union all
        select x from jsonb_array_elements(coalesce(p_lote->'pendencias', '[]')) x
        where x->>'codigo_amostra' is not null and x->>'tipo' <> 'amostra_ja_aprovada') as t(x)
  where not exists (select 1 from jsonb_array_elements(p_lote->'amostras') y
                    where y->>'codigo_interno' = t.x->>'codigo_amostra');
  if v_fora is not null then
    raise exception 'Resultados ou pendências de amostras fora do lote: %', left(v_fora, 300);
  end if;

  insert into lote_importacao (nome_arquivo, hash_sha256, layout, versao_pipeline, qtd_amostras, qtd_resultados)
  values (p_lote->>'nome_arquivo', p_lote->>'hash_sha256', p_lote->>'layout', p_lote->>'versao_pipeline',
          jsonb_array_length(p_lote->'amostras'), jsonb_array_length(p_lote->'resultados'))
  returning id_lote into v_lote;

  insert into ensaio (codigo_ensaio, descricao, situacao_cadastro, avalia_conformidade)
  select x->>'codigo_ensaio', coalesce(nullif(x->>'descricao', ''), 'Ensaio ' || (x->>'codigo_ensaio')),
         'pendente_revisao', false
  from jsonb_array_elements(p_lote->'ensaios_novos') x
  on conflict (codigo_ensaio) do nothing;

  insert into amostra (codigo_interno, codigo_externo, descricao_ponto_origem, data_hora_coleta, data_conclusao, id_lote,
                       coordenada_coleta)
  select x->>'codigo_interno', x->>'codigo_externo', x->>'descricao_ponto',
         (x->>'data_coleta')::timestamptz, (x->>'data_conclusao')::timestamptz, v_lote, x->>'coordenada_coleta'
  from jsonb_array_elements(p_lote->'amostras') x
  on conflict (codigo_interno) do update
    set codigo_externo = excluded.codigo_externo,
        descricao_ponto_origem = excluded.descricao_ponto_origem,
        data_hora_coleta = excluded.data_hora_coleta,
        data_conclusao = excluded.data_conclusao,
        id_lote = excluded.id_lote,
        coordenada_coleta = excluded.coordenada_coleta;

  insert into resultado_ensaio (
    id_amostra, id_ensaio, id_lote, resultado_original, operador_resultado, valor_numerico, valor_texto,
    id_unidade, limite_quantificacao, data_inicio_ensaio, data_conclusao_ensaio, status_resultado)
  select a.id_amostra, e.id_ensaio, v_lote, x->>'resultado_original', x->>'operador',
         (x->>'valor_numerico')::numeric, x->>'valor_texto',
         coalesce((x->>'id_unidade')::integer, e.id_unidade), (x->>'lq')::numeric,
         (x->>'data_inicio_ensaio')::timestamptz, (x->>'data_conclusao_ensaio')::timestamptz, x->>'status'
  from jsonb_array_elements(p_lote->'resultados') x
  join amostra a on a.codigo_interno = x->>'codigo_amostra'
  join ensaio e on e.codigo_ensaio = x->>'codigo_ensaio'
  on conflict (id_amostra, id_ensaio) do update
    set id_lote = excluded.id_lote,
        resultado_original = excluded.resultado_original,
        operador_resultado = excluded.operador_resultado,
        valor_numerico = excluded.valor_numerico,
        valor_texto = excluded.valor_texto,
        id_unidade = excluded.id_unidade,
        limite_quantificacao = excluded.limite_quantificacao,
        data_inicio_ensaio = excluded.data_inicio_ensaio,
        data_conclusao_ensaio = excluded.data_conclusao_ensaio,
        status_resultado = excluded.status_resultado;

  -- bloqueante e nivel_resolucao vêm do tipo (fn_pendencia_insere); ensaio_desconhecido é gerado abaixo
  insert into pendencia_importacao (id_lote, id_amostra, id_resultado, id_ensaio, tipo, bloqueante, nivel_resolucao,
                                    mensagem, valor_original)
  select v_lote, a.id_amostra, r.id_resultado, e.id_ensaio, x->>'tipo', true, 1,
         left(x->>'mensagem', 500), x->>'valor_original'
  from jsonb_array_elements(p_lote->'pendencias') x
  left join amostra a on a.codigo_interno = x->>'codigo_amostra'
  left join ensaio e on e.codigo_ensaio = x->>'codigo_ensaio'
  left join resultado_ensaio r on r.id_amostra = a.id_amostra and r.id_ensaio = e.id_ensaio
  where x->>'tipo' is distinct from 'ensaio_desconhecido';

  -- Todo ensaio novo ainda pendente de revisão abre a pendência de nível 2 (UC10), venha ela ou não no payload
  insert into pendencia_importacao (id_lote, id_ensaio, tipo, bloqueante, nivel_resolucao, mensagem)
  select distinct on (e.id_ensaio) v_lote, e.id_ensaio, 'ensaio_desconhecido', true, 2,
         left('Ensaio ' || e.codigo_ensaio || coalesce(' (' || nullif(x->>'descricao', '') || ')', '')
              || ' não está cadastrado', 500)
  from jsonb_array_elements(coalesce(p_lote->'ensaios_novos', '[]')) x
  join ensaio e on e.codigo_ensaio = x->>'codigo_ensaio'
  where e.situacao_cadastro = 'pendente_revisao'
  order by e.id_ensaio;

  return v_lote;
end $$;

-- ---------- 7. registrar_evento ----------
create or replace function public.registrar_evento(p_acao text, p_entidade text, p_id text default null, p_detalhe text default null)
returns void
language plpgsql security definer
set search_path = public
as $$
begin
  if auth.uid() is null or nivel_usuario() is null then
    raise exception 'Evento exige usuário ativo' using errcode = '42501';
  end if;
  if p_acao not in ('LOGIN', 'LOGOUT', 'EXPORT', 'ACESSO_NEGADO', 'IMPORT_PREVIA', 'SENHA_ALTERADA') then
    raise exception 'Ação de evento inválida: %', p_acao;
  end if;
  if p_acao = 'EXPORT' then
    perform exigir('relatorio.exportar');
  elsif p_acao = 'IMPORT_PREVIA' then
    perform exigir('lote.importar');
  end if;
  if length(p_entidade) > 60 or length(p_id) > 100 then
    raise exception 'Entidade ou id do evento grande demais';
  end if;
  insert into auditoria (id_usuario, acao, entidade, id_entidade, detalhe)
  values (auth.uid(), p_acao, p_entidade, p_id, left(p_detalhe, 500));
end $$;
