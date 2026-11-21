-- =====================================================================
-- 0012 · Problema 3 e LGPD (decisão de 21/11/2026): a coordenada lançada
-- como resultado (ensaio de metadado, ex.: 8438) não fica no resultado.
-- O resultado é gravado como '(coordenada)'; a coordenada fica em
-- amostra.coordenada_coleta só até o vínculo, que a compara com o ponto e
-- apaga. Se divergir, o valor vai para a pendência (limpa 30 dias depois
-- de resolvida). Amostra nunca vinculada: limpa 30 dias depois do lote
-- cancelado/rejeitado.
-- =====================================================================

alter table public.amostra
  add column coordenada_coleta text check (length(coordenada_coleta) <= 60);
comment on column public.amostra.coordenada_coleta is
  'Temporária: coordenada da coleta até o vínculo comparar com o ponto (problema 3). Depois fica nula.';

-- Dados já importados: move a coordenada para a amostra e mascara o resultado
update public.amostra a
   set coordenada_coleta = r.resultado_original
  from public.resultado_ensaio r
  join public.ensaio e using (id_ensaio)
 where r.id_amostra = a.id_amostra and e.categoria = 'metadado_campo' and a.status_amostra = 'importada'
   and a.id_ponto_coleta is null
   and r.resultado_original ~ '^\s*-?\d{1,2}\.\d+\s*,\s*-?\d{1,3}\.\d+\s*$';
update public.resultado_ensaio r
   set resultado_original = '(coordenada)'
  from public.ensaio e, public.amostra a
 where e.id_ensaio = r.id_ensaio and a.id_amostra = r.id_amostra
   and e.categoria = 'metadado_campo' and a.status_amostra <> 'aprovada'
   and r.resultado_original ~ '^\s*-?\d{1,2}\.\d+\s*,\s*-?\d{1,3}\.\d+\s*$';

-- gravar_lote (0010) passa a gravar amostra.coordenada_coleta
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

  insert into pendencia_importacao (id_lote, id_amostra, id_resultado, id_ensaio, tipo, bloqueante, nivel_resolucao,
                                    mensagem, valor_original)
  select v_lote, a.id_amostra, r.id_resultado, e.id_ensaio, x->>'tipo', (x->>'bloqueante')::boolean,
         (x->>'nivel_resolucao')::smallint, left(x->>'mensagem', 500), x->>'valor_original'
  from jsonb_array_elements(p_lote->'pendencias') x
  left join amostra a on a.codigo_interno = x->>'codigo_amostra'
  left join ensaio e on e.codigo_ensaio = x->>'codigo_ensaio'
  left join resultado_ensaio r on r.id_amostra = a.id_amostra and r.id_ensaio = e.id_ensaio;

  return v_lote;
end $$;


create or replace function public.limpar_dados_temporarios()
returns void
language sql security definer
set search_path = public
as $$
  update pendencia_importacao set valor_original = null
   where resolvida and resolvida_em < now() - interval '30 days' and valor_original is not null;
  update amostra a set coordenada_coleta = null
    from lote_importacao l
   where l.id_lote = a.id_lote and a.coordenada_coleta is not null
     and l.status_lote in ('cancelado', 'rejeitado') and l.criado_em < now() - interval '30 days';
  delete from tentativa_login where quando < now() - interval '90 days';
$$;
revoke execute on function public.limpar_dados_temporarios() from anon, public, authenticated;
