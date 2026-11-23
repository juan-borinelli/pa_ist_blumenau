-- =====================================================================
-- 0019 · Histórico de ponto + analito só com amostras que passaram da
-- liberação. `importada` sai: o vínculo amostra → ponto ainda não teve a
-- segunda conferência (UC05) e um ponto errado contaminaria o histórico
-- de outro. A nova coluna `aprovada` separa o que entra na estatística
-- (A7 e faixa/tendência do UC08: só aprovadas) do que só aparece no
-- gráfico (em conferência e conferidas). Pergunta 14 para o IST.
-- =====================================================================

drop function if exists public.historico_ponto_analito(integer, text, timestamptz, integer, integer);

create function public.historico_ponto_analito(
  p_id_ponto integer, p_analito text, p_ate timestamptz, p_meses integer default 6, p_max integer default null)
returns table (id_resultado bigint, codigo_amostra text, data_hora_coleta timestamptz, operador text,
               valor numeric, id_unidade integer, unidade text, aprovada boolean)
language sql stable security invoker
set search_path = public
as $$
  select r.id_resultado, a.codigo_interno, a.data_hora_coleta, r.operador_resultado, r.valor_numerico,
         coalesce(r.id_unidade, e.id_unidade), u.sigla, a.status_amostra = 'aprovada'
  from resultado_ensaio r
  join amostra a on a.id_amostra = r.id_amostra
  join ensaio e on e.id_ensaio = r.id_ensaio
  left join unidade_medida u on u.id_unidade = coalesce(r.id_unidade, e.id_unidade)
  where a.id_ponto_coleta = p_id_ponto
    and e.analito = p_analito
    and r.status_resultado = 'valido'
    and r.valor_numerico is not null
    and a.data_hora_coleta < p_ate
    and a.data_hora_coleta >= p_ate - make_interval(months => p_meses)
    and a.status_amostra in ('em_conferencia', 'conferida', 'aprovada')
  order by a.data_hora_coleta desc
  limit p_max;
$$;
revoke execute on function public.historico_ponto_analito(integer, text, timestamptz, integer, integer) from anon, public;
grant execute on function public.historico_ponto_analito(integer, text, timestamptz, integer, integer) to authenticated;
