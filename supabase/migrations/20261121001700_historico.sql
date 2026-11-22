-- =====================================================================
-- 0017 · Etapa 9 · Histórico de ponto + analito (A7 alerta de desvio, UC08).
-- A versão de 0007 usava só resultado_ensaio.id_unidade, que fica vazio
-- quando a unidade vem do cadastro do ensaio (layout amostra_resultado):
-- o alerta misturaria µg/L com mg/L. Esta versão devolve a unidade efetiva
-- (resultado, senão ensaio) e o código da amostra. Nenhum código Python
-- usava a anterior.
-- =====================================================================

drop function if exists public.historico_ponto_analito(integer, text, timestamptz, integer, integer);

create function public.historico_ponto_analito(
  p_id_ponto integer, p_analito text, p_ate timestamptz, p_meses integer default 6, p_max integer default null)
returns table (id_resultado bigint, codigo_amostra text, data_hora_coleta timestamptz, operador text,
               valor numeric, id_unidade integer, unidade text)
language sql stable security invoker
set search_path = public
as $$
  select r.id_resultado, a.codigo_interno, a.data_hora_coleta, r.operador_resultado, r.valor_numerico,
         coalesce(r.id_unidade, e.id_unidade), u.sigla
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
    and a.status_amostra <> 'cancelada'
  order by a.data_hora_coleta desc
  limit p_max;
$$;
revoke execute on function public.historico_ponto_analito(integer, text, timestamptz, integer, integer) from anon, public;
grant execute on function public.historico_ponto_analito(integer, text, timestamptz, integer, integer) to authenticated;
