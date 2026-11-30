-- =====================================================================
-- 0020 · UC12 · Importação de legislação a partir do PDF "Ensaios da
-- Legislação" do UltraLIMS (decisão de 29/11/2026, docs/06-decisoes.md).
--
-- O app lê o PDF e monta a prévia (pipeline/legislacao_pdf.py); depois que
-- o Gerente confirma, envia tudo num único jsonb. A função grava, numa
-- transação: a legislação (se nova), as classes que faltam, os ensaios que
-- o catálogo não tem (pendente_revisao, sem avaliar conformidade: o UC10
-- revisa) e os critérios. Limite que mudou vira nova versão: o critério
-- atual termina na véspera (só a vigência muda, como em 0013).
-- SECURITY INVOKER: RLS e triggers valem para quem chama.
--
-- p jsonb:
--   legislacao: {id_legislacao} ou {nome_legislacao, id_orgao, data_inicio_vigencia}
--   classes:    ["ESPECIFICAÇÃO", ...]             (criadas se não existirem)
--   ensaios:    [{codigo_ensaio, descricao, id_unidade}]
--   criterios:  [{codigo_ensaio, classe, id_matriz, id_origem, id_unidade, tipo_limite, valor_min_permitido,
--                 min_estrito, valor_max_permitido, max_estrito, valor_qualitativo, texto_vmp,
--                 vigencia_inicio, vigencia_fim, id_criterio_anterior}]
-- =====================================================================

create or replace function public.importar_legislacao_pdf(p jsonb)
returns jsonb
language plpgsql security invoker
set search_path = public
as $$
declare
  v_leg integer := (p->'legislacao'->>'id_legislacao')::integer;
  v_nome text := nullif(trim(p->'legislacao'->>'nome_legislacao'), '');
  v_ensaios integer;
  v_classes integer;
  v_versoes integer := 0;
  v_criterios integer := 0;
  c jsonb;
  v_inicio date;
  v_anterior criterio_regulatorio%rowtype;
begin
  perform exigir('regulatorio.editar');

  if v_leg is null then
    if v_nome is null then
      raise exception 'Informe o nome da legislação';
    end if;
    if exists (select 1 from legislacao where nome_legislacao = v_nome) then
      raise exception 'Já existe a legislação %: escolha-a na lista em vez de criar outra', v_nome;
    end if;
    insert into legislacao (nome_legislacao, id_orgao, data_inicio_vigencia)
    values (v_nome, (p->'legislacao'->>'id_orgao')::integer, (p->'legislacao'->>'data_inicio_vigencia')::date)
    returning id_legislacao into v_leg;
  elsif not exists (select 1 from legislacao where id_legislacao = v_leg) then
    raise exception 'Legislação % não encontrada', v_leg;
  end if;

  insert into classe_legislacao (id_legislacao, nome_classe)
  select v_leg, trim(x) from jsonb_array_elements_text(coalesce(p->'classes', '[]')) x
  on conflict (id_legislacao, nome_classe) do nothing;
  get diagnostics v_classes = row_count;

  insert into ensaio (codigo_ensaio, descricao, id_unidade, situacao_cadastro, avalia_conformidade)
  select x->>'codigo_ensaio', coalesce(nullif(x->>'descricao', ''), 'Ensaio ' || (x->>'codigo_ensaio')),
         (x->>'id_unidade')::integer, 'pendente_revisao', false
  from jsonb_array_elements(coalesce(p->'ensaios', '[]')) x
  on conflict (codigo_ensaio) do nothing;
  get diagnostics v_ensaios = row_count;

  for c in select * from jsonb_array_elements(coalesce(p->'criterios', '[]')) loop
    v_inicio := (c->>'vigencia_inicio')::date;
    if c->>'id_criterio_anterior' is not null then
      select * into v_anterior from criterio_regulatorio
       where id_criterio = (c->>'id_criterio_anterior')::integer and id_legislacao = v_leg;
      if not found or v_inicio <= v_anterior.vigencia_inicio then
        raise exception 'Critério anterior do ensaio % mudou desde a prévia: envie o PDF de novo', c->>'codigo_ensaio';
      end if;
      update criterio_regulatorio set vigencia_fim = v_inicio - 1 where id_criterio = v_anterior.id_criterio;
      v_versoes := v_versoes + 1;
    end if;

    insert into criterio_regulatorio (
      id_legislacao, id_classe, id_ensaio, id_matriz, id_origem, id_unidade, tipo_limite,
      valor_min_permitido, min_estrito, valor_max_permitido, max_estrito, valor_qualitativo,
      texto_vmp, vigencia_inicio, vigencia_fim)
    select v_leg, cl.id_classe, e.id_ensaio, (c->>'id_matriz')::integer, (c->>'id_origem')::integer,
           (c->>'id_unidade')::integer, c->>'tipo_limite',
           (c->>'valor_min_permitido')::numeric, coalesce((c->>'min_estrito')::boolean, false),
           (c->>'valor_max_permitido')::numeric, coalesce((c->>'max_estrito')::boolean, false),
           c->>'valor_qualitativo', c->>'texto_vmp', v_inicio, (c->>'vigencia_fim')::date
    from ensaio e
    left join classe_legislacao cl on cl.id_legislacao = v_leg and cl.nome_classe = trim(c->>'classe')
    where e.codigo_ensaio = c->>'codigo_ensaio'
      and (c->>'classe' is null or cl.id_classe is not null);
    if not found then
      raise exception 'Ensaio % ou classe % não encontrados', c->>'codigo_ensaio', coalesce(c->>'classe', '-');
    end if;
    v_criterios := v_criterios + 1;
  end loop;

  return jsonb_build_object('id_legislacao', v_leg, 'criterios', v_criterios, 'versoes', v_versoes,
                            'ensaios_criados', v_ensaios, 'classes_criadas', v_classes);
end $$;
revoke execute on function public.importar_legislacao_pdf(jsonb) from anon, public;
grant execute on function public.importar_legislacao_pdf(jsonb) to authenticated;
