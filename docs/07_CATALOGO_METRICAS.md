# 07 · Catálogo de métricas

Uma conta só: `rota.metricas.kpis(LOJA_MES, FATO_VISITA, dias, por)`. **Dia, semana e mês são apenas o conjunto de DIAS DE
ROTA que entra**: dia = [d]; semana = do 1º dia da semana do mês até d — desde 07/10/2026 as semanas do mês vêm da coluna `Semana de atendimento`
da rota (D-61: set/26 S1 1–6 · S2 7–13 · S3 14–20 · S4 21–30; out/26 S1 1–11 · S2 12–18 · S3 19–25 · S4 26–31); mês sem a coluna usa a regra do Gui
(segunda a domingo, início do mês na S1, D-60); antes era a faixa fixa S1 = 1 a 7 … S4 = 22 a 31 (D-44);
faixa = da S<a> até d (D-47); mês = do dia 1 até d. Toda métrica de roteiro olha a loja no **dia da rota dela**. Parâmetros em
`config.yaml → regras` e `calendario`. Testes: `tests/test_regras.py`.

| Métrica | Definição | Origem |
|---|---|---|
| **Roteiro** (lojas na rota) | lojas com controle de visita (canal ≠ TELEFONE) cuja DATA_ROTA está no período | rota |
| **Visitadas no dia da rota** | lojas do roteiro com visita na própria DATA_ROTA | check-ins |
| **Não atendidas** | Roteiro − Visitadas no dia da rota | — |
| **Fora do roteiro** | lojas (com controle de visita) visitadas, dentro do período, num dia que não é o da rota delas — cada loja conta 1 vez | check-ins |
| **Total de lojas visitadas** | Visitadas no dia da rota + Fora do roteiro | — |
| **% visita no dia** | Visitadas no dia da rota ÷ Roteiro | — |
| **Aderência no mês (D-03)** | das lojas com roteiro **já vencido** até a data, as que tiveram ≥ 1 visita no mês, em qualquer dia ÷ roteiro vencido | rota + check-ins |
| **Com pedido (D-25)** | lojas do roteiro com pedido válido **no mês, até o último dia do período** (critério `mes`). Critério `janela` (protótipo 2): pedido na DATA_ROTA ou até 1 dia corrido depois. **D-71:** pedido = pedido entrado no BI (linhas positivas do faturado + carteira, pela Data Pedido); decide o atendimento das lojas TELEFONE | sell-in (BI) |
| **Visita + pedido** · **Sem contato** | critério `mes`: visita em qualquer dia do mês até a data E pedido no mês · nem uma nem outro. Critério `janela`: no dia da rota | — |
| **% positivação** · **% aderência** | Com pedido ÷ Roteiro · Visitadas até a data (qualquer dia do mês) ÷ Roteiro — no escopo mês é a Aderência no mês (D-03) | — |
| ~~**Valor dos pedidos** (D-35)~~ | **D-71: fora do painel.** Era o valor bruto do Mercanet; hoje o VALOR_PEDIDOS da camada curada é a receita líquida do pedido no BI | sell-in (BI) |
| **Receita líquida** (KPI, D-71) | faturado + carteira das lojas da rota; no dia mais recente, faturado do mês inteiro até o export (`FATURADO_FOTO_SI`) + carteira (foto do mesmo export); nos outros dias, só o faturado até o dia. % e cor = ÷ orçado do mês (faixas 100/80; D-74 ajuste, antes a cor seguia o ritmo dos pesos, que fica só no tooltip); clique abre por categoria (receita × meta R$) | sell-in (BI) + metas |
| **Volume (kg)** (KPI, D-74) | kg do faturado (+ kg da carteira no dia mais recente) ÷ meta de kg do mês; % e cor = ÷ meta de kg do mês (faixas 100/80); ritmo só no tooltip; clique abre por categoria | sell-in (BI) + metas |
| **Preço por kg** (KPI, D-74) | receita ÷ kg das lojas da rota, no mesmo recorte da receita líquida (dia mais recente: faturado até o export + carteira; outros dias: faturado até a data); também só faturado e só carteira. Comparado ao budget = meta R$ ÷ meta kg do mês (`Metas_FY'27`); faixas `faixas_preco_kg` 100/97. Em cada nível (vendedor, supervisor, categoria) é a razão das somas, nunca média de preços | sell-in (BI) + metas |
| **Positivação da base ativa** (KPI, D-71) | lojas da rota com faturado > 0 OU carteira > 0 no mês (mês fechado ou dia anterior ao mais recente: só faturado) ÷ meta; meta = lojas da rota com `Receita Líquida LY` > 0 (mesmo mês do ano anterior, mês inteiro) × 1,15 (`painel.positivacao.crescimento_pct`); faixas 100/80 | sell-in (BI) |
| **Cumprimento do roteiro** (KPI, D-71) | Visitadas na semana planejada ÷ roteiro vencido (presencial), faixas 90/60 | rota + check-ins |
| *Cards do topo (D-74)* | ordem Receita · Volume · Preço por kg · Positivação · Cumprimento; no card só a meta e 1 linha curta; a regra completa no tooltip (passar o mouse) | — |
| *Cards do topo (D-75, 25/11)* | **Volume saiu do topo**: Receita · Preço por kg · Positivação · Cumprimento. Receita: realizado (faturado + carteira) · Atingimento % e Meta R$ · linha menor Faturado R$ (% só do faturado ÷ meta) | — |
| **Carteira que entra no mês** (D-78, 26/11) | só a carteira com **previsão de faturamento** ("Ano mês" do BI) no mês do painel ou antes (vencida e em aberto conta); vale para receita líquida, kg, preço/kg, positivação, não positivada, categorias, equipe e lista de lojas. A de meses seguintes fica fora da conta: linha "Prev. <mês> R$ … fora" no card de Receita, selo do mês na coluna Carteira da aba Lojas (valor no tooltip) e colunas no Excel. Pedido entrado (D-71) não muda |
| **Dia aguardando dados** (D-78) | os KPIs do topo e o detalhe por categoria usam o último dia com dados; a lista do dia mostra o planejado |
| **Não positivada** (flag, D-75) | loja da rota SEM faturado e SEM carteira no mês até a data: o contrário da positivada do card (mesmo recorte: dia mais recente = faturado até o export + carteira; outros dias e mês fechado = faturado até o dia). Todas as lojas, presenciais e telefone. Não positivadas + positivadas = lojas da rota (conferido na aba Lojas) | sell-in (BI) |
| **Pendentes de visita** (consolidado do gráfico, D-75) | roteiro vencido presencial − visitadas na semana planejada, no mês acumulado (a mesma conta do "sem visita na semana" do card Cumprimento) | rota + check-ins |
| **Quantidade solicitada** | Σ `Quantidade solicitada` dos mesmos pedidos — unidade não declarada; fica na camada curada, **fora do painel** (D-35) | pedidos |
| **Telefone: roteiro / com pedido / valor** | as mesmas contas para as lojas TELEFONE, que não têm controle de visita | rota + pedidos |
| **1ª entrada · Última saída** | menor check-in e maior check-out do dia, pelo LOGIN do vendedor | check-ins |
| **Tempo médio em loja** | média dos MINUTOS_EM_LOJA das visitas do dia que têm par | check-ins |
| **Status da loja** | 3 visita + pedido · 2 só visita · 1 só pedido · 0 sem contato (no dia da rota) | — |

Também ficam na LOJA_MES, por loja: `DIAS_VISITADOS`, `PRIMEIRA/ULTIMA_VISITA`, `DIAS_FORA_DO_ROTEIRO`, `PEDIDOS_MES`,
`VALOR_MES`, `QTD_MES` (pedidos válidos do mês, dentro ou fora da janela).

Fora do escopo desta fase (D-09 / GAPs): volume em kg, tempo de deslocamento, registro do contato telefônico, radar "Minha equipe",
"prioridades de ação". Receita líquida e meta entraram pelo sell-in do BI (D-44, abaixo).

## Visita na semana planejada (D-54, 05/10/2026) — vale no painel desde então

Substitui, NO PAINEL, "Visitadas no dia da rota", "Já visitadas no mês / Aderência no mês" e "Fora do roteiro" (as colunas antigas
seguem calculadas em `kpis`, para o log e a camada curada). Semana planejada da loja = a semana do calendário (`calendario.semana`,
desde 07/10/2026 a semana da própria rota, D-61; antes `faixa_do_mes`: S1 = 1 a 7 ... S4 = 22 a 31) que contém a DATA_ROTA dela.
Setembro/2026 fechado com as semanas da rota (D-61, pedidos reextraídos): na semana planejada 1.072 de 2.689 (39,9%), fora da semana 619.

| Métrica | Definição | Origem |
|---|---|---|
| **Visitadas na semana planejada** | lojas do roteiro (data da rota no período, até o dia selecionado) com visita válida em qualquer dia da semana da rota delas, antes ou depois do dia da rota, até o dia selecionado | rota + check-ins |
| **% na semana** | Visitadas na semana planejada ÷ Roteiro | — |
| **Sem visita na semana** | Roteiro − Visitadas na semana planejada | — |
| **Lojas com visita fora da semana** (só log e camada curada desde a D-67) | lojas (com controle de visita) visitadas, dentro do período, num dia fora da semana planejada delas — cada loja conta 1 vez (mesma lógica do antigo "fora do roteiro"). Inclui loja que TAMBÉM teve visita na semana; por isso difere da situação "Fora da semana" da aba Lojas (só fora) | check-ins |
| **Antecipadas** · **Atrasadas** · **Sem atendimento** (D-76, revê a D-67; card, gráfico, tabelas, pop-up e Excel) | situação ÚNICA de cada loja presencial do roteiro do período: visita na semana planejada até a data prevalece (= Visitadas na semana); sem ela, o **1º check-in** do mês até a data decide — antes do início da semana planejada = **antecipada** (`ANTECIPADAS_ROTEIRO`), depois do fim = **atrasada** (`FORA_DEPOIS_DA_SEMANA`); nenhum check-in = **sem atendimento** (`SEM_ATENDIMENTO`). Roteiro = na semana + antecipadas do roteiro + atrasadas + sem atendimento. **Antecipadas de semanas por vir** (`ANTECIPADAS_FUTURAS`) = lojas com rota depois do período, visitadas no período antes da semana delas: não são roteiro, mas entram no total de antecipadas (`FORA_ANTES_DA_SEMANA` = do roteiro + por vir) e aparecem separadas no tooltip; zeram com o mês fechado | check-ins |
| **Visita + pedido** · **Sem contato** | critério `mes`: visita na semana planejada E pedido no mês até a data · nem uma nem outro | — |
| **Situação da loja** (aba Lojas, pop-up; D-76) | rota vencida: **atendida na semana** (visita na semana planejada até o dia) · **antecipada** / **atrasada** (sem visita na semana; o 1º check-in do mês foi antes / depois dela; não conta como visita) · **sem atendimento** (nenhuma visita no mês); **por vir** = rota depois do dia, com a etiqueta **Antecipada** quando já foi visitada antes da semana dela (Excel: "Por vir - Antecipada"). Telefone: o mesmo, pelo pedido | — |

Setembro/2026 até 29/09 (visão do head, 2.530 lojas presenciais com rota vencida): no dia da rota 779 (30,8%) · **na semana planejada
1.009 (39,9%)** · qualquer dia do mês 1.418 (56,0%). Fora da semana 654 lojas (fora do roteiro era 988). Na aba Lojas: 1.027 atendidas
na semana (com telefone), 454 só fora da semana, 1.319 sem atendimento.

## Regras revistas em 18/09/2026 (D-31 a D-36)

Visita: qualquer check-in ou check-out do dia conta, sem duração mínima (D-31, D-34), **exceto em sábado, domingo e feriado** (D-32 — lista
`regras.visita.dias_que_nao_contam`). Check-in em cliente que não está na rota do mês não entra em indicador (D-36).
Pedido válido: situação diferente de **Cancelado e Bloqueado** (D-33). Efeito na visão do head, mês até 16/09/2026:

| Indicador | Antes | Depois |
|---|---:|---:|
| Fora do roteiro | 482 | 479 |
| Visitadas até a data · Aderência no mês | 501 · 36,6% | 500 · 36,5% |
| Com pedido · % positivação | 238 · 17,4% | 228 · 16,7% |
| Visita + pedido · Sem contato | 94 · 723 | 88 · 728 |
| Valor dos pedidos (presencial · telefone) | fora do painel | R$ 1.578.081 · R$ 62.062 |

As tabelas abaixo são o retrato do aceite da Fase 2, com as regras do protótipo 2 (Bloqueado, fim de semana e feriado contando). Com as
regras atuais, `ferramentas/reconciliar_prototipo2.py` passa a apontar diferenças — deliberadas, por D-32 e D-33.

## Sell-in (D-44, 22/09/2026) — só lojas da rota, fonte BI (`fontes.sellin`)

| Indicador | Cálculo | Onde |
|---|---|---|
| Faturado | Σ `RECEITA` do arquivo faturado, por data de faturamento no período (devoluções negativas entram) | mês, semana, tabela, loja |
| % do orçado | faturado do mês ÷ Σ `ORCADO` das lojas da rota do vendedor | mês (sem cor) |
| Meta | orçado × peso da semana (`metas_sellin.pesos`: S1 30 · S2 30 · S3 20 · S4 20, confirmados na D-62); até a data = orçado × Σ pesos até a semana do dia, semana em andamento inteira | mês, semana |
| % da meta | faturado ÷ meta; cores por `painel.faixas_meta_sellin` (100 / 80) | mês, semana, tabela, gráfico |
| Carteira | Σ `CARTEIRA` dos pedidos em aberto na data do export (só no dia mais recente do painel) | mês |
| % do orçado com carteira | (faturado + carteira) ÷ orçado | mês, tabela |
| Lojas faturadas | lojas com faturado líquido > 0 no mês ÷ lojas da rota | mês |
| LY (D-56) | Σ `RECEITA_LY` (export de cliente do BI) das lojas da rota = mês INTEIRO do ano anterior · % do LY = faturado até a data ÷ LY | mês, tabela, pop-up |

A loja é do vendedor da ROTA (não do N4 do BI — iguais em 100% em set/26). Semana = semana do mês (`calendario.semanas_do_mes`); `LY` entra só no período Mês, como mês inteiro (D-56).
Conferências: faturado dos cards = Σ faturado da lista de lojas; lojas do sell-in = lojas da visão; supervisores somam gerente e head.

## Reconciliação com o protótipo 2 (aceite da Fase 2)

`reconciliar_prototipo2.py` (D-48: só valia com as bases de 16/09; excluído na limpeza de 03/10/2026) refez a conta do JavaScript do
protótipo sobre os dados embutidos nele e comparou com `kpis`, vendedor a vendedor, no mês até 16/09/2026:

| Indicador | Protótipo | Modelo | |
|---|---:|---:|---|
| Roteiro | 1.368 | 1.368 | igual nos 22 vendedores |
| Visitadas no dia da rota | 292 | 292 | igual |
| Com pedido · Visita + pedido · Sem contato | 42 · 16 · 1.050 | 42 · 16 · 1.050 | igual |
| Telefone: roteiro · com pedido | 142 · 2 | 142 · 2 | igual |
| Fora do roteiro | 483 | 482 | −1 em HYGOR DOREA: o protótipo contou o check-in do usuário `TESTERTM` (01/09, cliente 1012816), que o pipeline ignora |
| Valor dos pedidos | R$ 263.643,87 | R$ 287.214,71 | o protótipo soma só o **1º** pedido da janela de cada loja; o modelo soma todos |

Minutos em loja e número de registros por visita: iguais ao protótipo em 100% dos 947 cliente-dias comparáveis.

## O que os números de setembro já mostram (até 16/09)

| | Roteiro vencido | Visitadas no dia da rota | Fora do roteiro | **Aderência no mês** | Com pedido (janela) |
|---|---:|---:|---:|---:|---:|
| Marco Masson | 444 | 111 (25,0%) | 214 | 197 (**44,4%**) | 16 |
| Robson Dias | 214 | 25 (11,7%) | 71 | 58 (**27,1%**) | 6 |
| Hudson Lage | 351 | 75 (21,4%) | 76 | 121 (**34,5%**) | 16 |
| Adriana Miranda | 316 | 81 (25,6%) | 121 | 125 (**39,6%**) | 4 |
| Anderson Okada | 43 (+142 por telefone) | 0 | 0 | 0 (0,0%) — sem check-in | 0 (telefone: 2) |
| **Total** | **1.368** | **292 (21,3%)** | **482** | **501 (36,6%)** | **42** |

Por que a D-25 trocou a janela pelo mês (era a P-13): dos 548 pedidos válidos de clientes da rota, só **46** caem na janela "dia da rota
+ 1 dia" — **502 ficam fora**. Das 1.368 lojas com roteiro vencido, 42 têm pedido na janela, mas **238 têm pedido no
mês**. Com a visita acontecendo fora do dia planejado em 2 de cada 3 casos, "com pedido no dia da rota" mede pouco; a
alternativa (pedido no mês, como a aderência) já está calculada na LOJA_MES.
