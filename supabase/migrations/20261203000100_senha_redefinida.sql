-- =====================================================================
-- UC01 · "Esqueci minha senha" por código de 6 dígitos enviado por e-mail.
-- O Supabase Auth envia e confere o código (verify_otp type recovery);
-- aqui ficam só a auditoria e o fim do bloqueio por força bruta.
-- =====================================================================

-- Eventos de senha na trilha de auditoria (UC14)
create or replace function public.registrar_evento(p_acao text, p_entidade text, p_id text default null, p_detalhe text default null)
returns void
language plpgsql security definer
set search_path = public
as $$
begin
  if auth.uid() is null then
    raise exception 'Evento exige usuário autenticado';
  end if;
  if p_acao not in ('LOGIN', 'LOGOUT', 'EXPORT', 'ACESSO_NEGADO', 'IMPORT_PREVIA', 'SENHA_ALTERADA') then
    raise exception 'Ação de evento inválida: %', p_acao;
  end if;
  insert into auditoria (id_usuario, acao, entidade, id_entidade, detalhe)
  values (auth.uid(), p_acao, p_entidade, p_id, left(p_detalhe, 500));
end $$;

-- Senha redefinida pelo código: o código prova a posse do e-mail, então conta como
-- sucesso (encerra o bloqueio de 15 min) e grava SENHA_REDEFINIDA. Só o próprio
-- usuário autenticado (sessão aberta pelo verify_otp) chama.
create or replace function public.registrar_senha_redefinida()
returns void
language plpgsql security definer
set search_path = public
as $$
declare v_email text;
begin
  select email into v_email from auth.users where id = auth.uid();
  if v_email is null then raise exception 'Usuário não autenticado'; end if;
  insert into tentativa_login (email_hash, sucesso) values (hash_email(v_email), true);
  insert into auditoria (id_usuario, acao, entidade) values (auth.uid(), 'SENHA_REDEFINIDA', 'usuario');
end $$;

revoke execute on function public.registrar_senha_redefinida() from anon, public;
grant execute on function public.registrar_senha_redefinida() to authenticated;
