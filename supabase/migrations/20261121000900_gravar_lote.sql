-- =====================================================================
-- 0009 · UC02 · Gravação atômica do lote importado (etapa 8 da pipeline)
-- e memória de vínculo (UC03). Decisão de 21/11/2026 (docs/06-decisoes.md).
--
-- O app monta a prévia em memória (pipeline/importacao.py) e, depois que o
-- técnico confirma, envia tudo num único jsonb. A função grava lote,
-- ensaios desconhecidos, amostras, resultados e pendências numa transação:
-- ou entra tudo, ou nada. SECURITY INVOKER: RLS e triggers valem para quem
-- chama (lote_inserir exige id_usuario = auth.uid(); ensaio_inserir só
-- deixa o técnico criar ensaio pendente_revisao sem avaliar conformidade).
-- =====================================================================

create or replace function public.gravar_lote(p_lote jsonb)
returns integer
language plpgsql security invoker
set search_path = public
as $$
declare
  v_lote integer;
  v_conflitos text;
begin
  perform exigir('lote.importar');

  -- Reimportação só de amostra ainda 'importada' cujo lote não está aguardando liberação (rejeitado, cancelado,
  -- ou liberado com a amostra incompleta: reimportar é como ela recebe os resultados que faltavam).
  -- Amostra aprovada não vem em p_lote->'amostras' (vira pendência amostra_ja_aprovada).
  -- A prévia já recusa os outros casos; isto protege contra duas importações simultâneas.
  select string_agg(a.codigo_interno, ', ' order by a.codigo_interno) into v_conflitos
  from jsonb_array_elements(p_lote->'amostras') x
  join amostra a on a.codigo_interno = x->>'codigo_interno'
  join lote_importacao l on l.id_lote = a.id_lote
  where a.status_amostra <> 'importada' or l.status_lote = 'aguardando_liberacao';
  if v_conflitos is not null then
    raise exception 'Amostras já importadas em outro lote em andamento: %', left(v_conflitos, 300);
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

  insert into amostra (codigo_interno, codigo_externo, descricao_ponto_origem, data_hora_coleta, data_conclusao, id_lote)
  select x->>'codigo_interno', x->>'codigo_externo', x->>'descricao_ponto',
         (x->>'data_coleta')::timestamptz, (x->>'data_conclusao')::timestamptz, v_lote
  from jsonb_array_elements(p_lote->'amostras') x
  on conflict (codigo_interno) do update
    set codigo_externo = excluded.codigo_externo,
        descricao_ponto_origem = excluded.descricao_ponto_origem,
        data_hora_coleta = excluded.data_hora_coleta,
        data_conclusao = excluded.data_conclusao,
        id_lote = excluded.id_lote;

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

  insert into pendencia_importacao (id_lote, id_amostra, id_resultado, tipo, bloqueante, nivel_resolucao, mensagem,
                                    valor_original)
  select v_lote, a.id_amostra, r.id_resultado, x->>'tipo', (x->>'bloqueante')::boolean,
         (x->>'nivel_resolucao')::smallint, left(x->>'mensagem', 500), x->>'valor_original'
  from jsonb_array_elements(p_lote->'pendencias') x
  left join amostra a on a.codigo_interno = x->>'codigo_amostra'
  left join ensaio e on e.codigo_ensaio = x->>'codigo_ensaio'
  left join resultado_ensaio r on r.id_amostra = a.id_amostra and r.id_ensaio = e.id_ensaio;

  return v_lote;
end $$;
revoke execute on function public.gravar_lote(jsonb) from anon, public;
grant execute on function public.gravar_lote(jsonb) to authenticated;

-- UC03 · Cada vínculo confirmado alimenta ponto_alias (usos + 1), melhorando a próxima sugestão.
-- Os textos chegam já normalizados pela pipeline (pipeline/vinculo.py: minúsculas, sem acento).
create or replace function public.registrar_alias_ponto(p_textos text[], p_id_ponto integer)
returns void
language plpgsql security invoker
set search_path = public
as $$
begin
  perform exigir('lote.importar');
  insert into ponto_alias (texto_normalizado, id_ponto_coleta)
  select distinct t, p_id_ponto from unnest(p_textos) t where coalesce(t, '') <> ''
  on conflict (texto_normalizado) do update
    set id_ponto_coleta = excluded.id_ponto_coleta, usos = ponto_alias.usos + 1, atualizado_em = now();
end $$;
revoke execute on function public.registrar_alias_ponto(text[], integer) from anon, public;
grant execute on function public.registrar_alias_ponto(text[], integer) to authenticated;
