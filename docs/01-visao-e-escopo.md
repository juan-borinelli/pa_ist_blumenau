# Visão e escopo

## Contexto

O IST Blumenau analisa água e efluentes. Os resultados são lançados no UltraLIMS e, na etapa de conferência, um analista compara cada resultado com até 3 legislações e escreve o parecer. Hoje isso leva de 45 segundos a 3 minutos por relatório, é manual e não há ferramenta de tendência histórica (respostas do IST).

## Objetivo

Webapp em que funcionários do IST:

1. enviam a planilha de resultados exportada do UltraLIMS;
2. o sistema valida, trata os 16 formatos de valor e as inconsistências conhecidas;
3. compara cada resultado com as legislações e classes aplicáveis;
4. gera o parecer sugerido, os alertas de desvio histórico e as checagens de correlação;
5. o coordenador confere, o gerente técnico aprova, e o relatório de conformidade sai para download.

## Dentro do escopo (MVP)

Casos de uso UC01 a UC14 e automações A1 a A10 de `02-casos-de-uso.md`, para usuários internos do IST.

## Fora do escopo (por enquanto)

| Item | Situação |
| --- | --- |
| Proposta comercial, amostragem, recebimento, atribuição de ensaio | Ficam no UltraLIMS |
| Lançamento manual de resultado | Evolução |
| Tendência preditiva (regressão) | Evolução, depende de histórico |
| Limites compostos ("até X ou remoção de Y%") | Evolução; no MVP ficam "não avaliável" |
| Portal do cliente | Aguardando a professora |
| Relatório oficial em PDF assinado | Continua no UltraLIMS/PRL (ICP-Brasil) |
| Integração por API com o UltraLIMS | Evolução |

## Ambientes

| Ambiente | App | Banco | Dados |
| --- | --- | --- | --- |
| Desenvolvimento | local (`streamlit run`) | Supabase (projeto de desenvolvimento) | `seed_demo.sql`, fixtures anonimizadas |
| MVP e testes | Streamlit Community Cloud | Supabase | Só fictícios ou anonimizados |
| Produção (se houver) | Contêiner no Brasil | Supabase pago, São Paulo | Reais, com contrato de tratamento com o IST |

Detalhes de segurança, LGPD e deploy: `05-seguranca.md` e o documento de arquitetura de 20/11/2026.
