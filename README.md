# Painel de Rota · Projeto Rota (Atacado)

Painel diário de execução de rota — visitas planejadas × check-ins × pedidos — para supervisores, gerente e head do
Atacado. Mesmo padrão do Scorecard DN e do Dashboard Gerencial: **bases → ETL Python → Parquet → HTML offline**, um
arquivo por usuário, publicado nas pastas de `Painéis Comerciais`.

Estado em **09/10/2026**: **publicado** nas 9 pastas de `Painéis Comerciais/Gerencial` (1 head, 3 gerentes, 5 supervisores; publicação liberada
na D-50), com **outubro/2026 como mês corrente** (dados até 08/10, faturado até 09/10) e setembro/2026 como mês fechado. Desde 07/10: rota no formato
novo do Gui adaptado (D-60), **semanas do mês tiradas da coluna `Semana de atendimento` da rota** (D-61; sem ela, regra do Gui: segunda a domingo,
início do mês na S1), sell-in com o mês no nome do arquivo (D-60) e pesos da meta semanal confirmados: S1 30 · S2 30 · S3 20 · S4 20 (D-62). Desde
09/10: meta, LY e Δ vs LY nas tabelas por vendedor e por loja (D-58/D-59) e conferência dos filtros do sell-in sem o "Ano mês" da carteira (D-63).
Em 03/11/2026: outubro até 31/10 com a data declarada (`painel.mes_corrente_ate`, D-66), à espera da rota de nov/26. Em 05/11/2026: **rota de nov/26
entrou, novembro é o mês corrente e `mes_corrente_ate` voltou a `null`**; "fora da semana" separado em antecipadas e atrasadas (D-67, publicada).
Desde 21/10: o `--publicar` leva também a **versão full (painel do head, N1 — Ademir)** para `Painéis Comerciais/Gerencial/Dashboard - Full/Painel_Rota.html`,
para o Santarosa (D-65; `publicacao.copias_extras` no config).
Em 25/11/2026 (D-75, **não publicado**, à espera do ensaio): Volume fora dos cards do topo; card de Receita com atingimento e % só do faturado;
rótulos dos gráficos sem sobrepor a legenda; flag **Não positivada** (aba Lojas e lojas do dia); **gráfico e aba Equipe por hierarquia**
(consolidado → gerente → supervisor → vendedor, com "Ver detalhe" e a linha de pendentes / não positivadas do mês).
D-76 (25/11, **não publicado**): cada loja do roteiro numa situação só — visitada na semana · antecipada · atrasada · **sem atendimento** —
somando o roteiro; antecipadas de semanas por vir entram na barra de antecipadas, separadas no tooltip.
D-77 (25/11, **não publicado**): os cards Sem visita na semana, Antecipadas e Atrasadas saíram da aba Indicadores e foram para a aba Lojas do roteiro, com um card novo de Sem atendimento — fixos no mês até o dia, presencial, sem seguir os filtros da aba. Só visual; ver docs/10_DECISOES.md.
D-78 (26/11, **publicado em 26/11 22h39**, 32 arquivos, execução `20261126-223748-1d93ac`): a carteira entra pela **previsão de faturamento** ("Ano mês" do BI): no mês só a com previsão até ele; a de meses seguintes fica fora da conta, com selo (ex.: **Dez**) na aba Lojas, linha no card de Receita e colunas no Excel (`fontes.sellin.carteira_pela_previsao`). Aba Lojas com **filtro por semana** (S1..S4) e sem o botão "Rota vencida"; dia "aguardando dados" mostra os KPIs do último dia com dados; cabeçalho separa "Faturado (BI) até" e "Carteira (BI) de".
Pendências abertas em `docs/10_DECISOES.md` (P-17, P-19, P-20).

## Como rodar

```powershell
cd "C:\Users\dldsouza\OneDrive - Dori Alimentos S.A\Documentos\PAINÉIS - SCORECARDS\Painéis - Alavancas\ROTA"
python run_rota.py            # verificar -> ingerir -> modelar -> calcular -> painel (pasta local) -> gravar curated + qualidade   (~5 s)
python run_rota.py --forcar   # relê todas as bases ignorando o cache
python tests/test_leitores.py # 37 testes dos leitores (não precisa de pytest)
python tests/test_regras.py   # 33 testes das regras de visita, pedido, indicadores, sell-in e meses
python run_rota.py --ensaio       # ensaia a publicacao em pasta local (nao toca em Paineis Comerciais)
python run_rota.py --publicar     # publica (9 pastas + 22 de vendedores, D-70 + versao full do head em Dashboard - Full, D-65) — so com publicacao.liberada: true (D-28)
python tests/test_publicar.py     # 14 testes: trava, tudo ou nada, copia conferida (D-39), copia extra do head (D-65) e pasta do vendedor (D-70)
```

Qualquer falha termina com `PIPELINE ABORTADO`, exit code 1, dizendo o arquivo, a linha e o motivo.

## Bases (`bases/`, somente leitura)

| Pasta | Arquivo | O que é | Rotina |
|---|---|---|---|
| `Rota/` | `Rota_AAAA-MM.xlsx`, aba `Base de Clientes` | rota planejada do mês, 1 linha por cliente: `Supervisor`, `Executivo`, `Cód. vendedor` (chave com a hierarquia, D-17), `Cód. cliente`, `canal`, `Data Rota <Mês>`, `cidade` e, opcional, `Semana de atendimento` (D-60) | 1 arquivo por mês; desde out/26 a "Agenda" do Gui adaptada pelo Douglas (D-60) |
| `Mercanet/` | `Mercanet_AAAA-MM.csv` | timeline de check-in/check-out | extração acumulada do mês: **substituir** o arquivo do mês corrente todo dia |
| ~~`Pedidos/`~~ | ~~`Pedidos_AAAA-MM.csv`~~ | **aposentado na D-71 (23/11/2026)**: a pasta não é mais lida; o pedido vem do BI (`SellIn/`) | — |
| `Estrutura/` | `DePara_Estrutura_Rota.xlsx`, aba `Hierarquia` | desde a D-49 (02/10/2026) só N4 → login do Mercanet; a hierarquia N1–N4 e os nomes vêm de `../../bases compartilhadas/Hierarquia_AAAAMMDD.xlsx` (a mais recente, comum ao DN e ao Gerencial), rótulo `código - nome`; as visões saem de N1, N2 e N3 | mantido pelo Douglas / Atacado; as 22 posições com login desde 22/09 (121 = Marcelo Silva, D-43) |
| `SellIn/Novas bases/` | `Faturado_AAAAMM.xlsx`, `Carteira_AAAAMMDD.xlsx` (D-73, layout novo: kg e LY por pedido × categoria × material) | sell-in do BI em uso desde 24/11/2026 | — |
| `SellIn/` | `Projeto Rota_AAAAMM.xlsx`, `Projeto Rota Carteira_AAAAMM.xlsx`, `Proejto Rota Faturado_AAAAMM.xlsx` (D-60: mês no nome; sem ele o arquivo é ignorado) | sell-in do BI: cliente × mês (orçado, carteira, receita, LY), pedidos em carteira e faturado — complemento aos pedidos (D-42); alimenta o bloco de sell-in e a meta por semana (D-44, pesos em `metas_sellin`). Carteira só no mês vigente | extrair os 3 juntos todo dia e substituir os do mês |
| `../../bases compartilhadas/` | `Metas_*.xlsx` (hoje `Metas_FY'27.xlsx`) | meta em R$ e em kg por cliente × categoria × mês, a mesma do Gerencial (o kg dá o preço por kg do budget, D-74): é o ORÇADO de cada loja da rota (D-52); o orçado do BI fica só como conferência | mantido pelo Douglas; um mês em um arquivo só |
| `../../bases compartilhadas/` | `Estrutura de Clientes_AAAAMMDD.xlsx` (a mais recente), aba `Planilha1` | nome dos clientes (código + nome, o mesmo do Gerencial); vence o nome do Mercanet (D-38, D-51). O `Clientes_Rota.xlsx` foi aposentado em 02/10/2026 | base comum ao Gerencial; loja nova da rota sem nome nela: o log avisa |

Regras de operação:

- **O mês vem do conteúdo**, nunca do nome do arquivo. Dois arquivos da mesma fonte com o mesmo mês **abortam de
  propósito** (uma cópia de conflito do OneDrive dobraria o mês): substitua, nunca adicione. Versão antiga vai para uma
  subpasta (`_versoes/`), que não é lida.
- **Nome do arquivo = `<Fonte>_AAAA-MM` (D-48)**, para o mês corrente e para os fechados. O nome não muda o resultado; é para a
  operação saber, na pasta, qual arquivo é de qual mês.
- **Mês fechado (D-45):** as bases do mês anterior FICAM em `bases/` com o mês no nome (`Rota_…`, `Mercanet_2026-09.csv`,
  `Pedidos_2026-09.csv`, `SellIn/Projeto Rota_202609.xlsx` …, D-60), reextraídas uma vez no dia 5 do mês seguinte. O painel de cada usuário traz o mês
  corrente e os últimos 12 meses fechados, com seletor de mês; `_versoes/` é só para versão substituída.
- ~~A soma de `Pedidos` tem de bater com o rodapé do próprio arquivo~~ (D-71: `Pedidos` aposentado).

## Estrutura

```
bases/                 origem (somente leitura)
config/config.yaml     caminhos, colunas de cada base, logins ignorados, tolerâncias — nenhuma regra mora no código
rota/                  extract/ (leitores) · transform/ (calendario, visitas, modelo) · load/parquet · metricas · painel · render · qualidade · manifesto · pipeline
data/rota/             staging/ (Parquet por arquivo) · curated/ (modelo + manifesto) · quality/ (relatório + CSVs) · logs/   (não versionado)
docs/                  Fase 0, inventário, dicionário, modelo, catálogo de métricas, decisões, guia operacional
tests/                 testes dos leitores, das regras e da publicação, com dados sintéticos
template/template.html interface do painel, editada à mão (marcador de dados único; sem recurso externo)
template/assets/       visual Dori | Ferrara (dori-base.css, fontes Poppins, logo), copiado da skill paineis-html-dori e embutido pelo render (D-57)
run_rota.py · requirements.txt
```

## O painel

Um por visão da hierarquia (`painel.niveis_gerados`), com o mês corrente e os meses fechados dentro (seletor de mês, D-45), em
`%LOCALAPPDATA%\Dori\ROTA\painel\Painel_Rota_<nível>_<rótulo>.html` (fora do OneDrive), autocontido, só com os dados da própria visão
(recorte físico, conferido a cada execução), abre por duplo clique no Chrome ou Edge. Estrutura (D-47): cabeçalho (visão, dia do ciclo,
dados até) · aviso de vendedores sem check-in · seletores de mês e de dia de rota, filtro por supervisor · **3 abas**: *Roteiro do dia*
(faixa de semanas, uma linha de cards por período Dia/Semana/Mês, 2 gráficos por hierarquia — consolidado → gerente → supervisor → vendedor, D-75 —, lojas do roteiro do dia), *Equipe no mês*
(tabela pela mesma hierarquia, D-75) e *Lojas do roteiro* (todas as lojas do mês com situação e filtros); botões **PDF** e **Excel** exportam a aba ou o
detalhe (pop-up) aberto, com os filtros da tela (D-55). Visual Dori | Ferrara (D-57): cabeçalho branco com as bolinhas e o logo,
Poppins, cores oficiais e rodapé com o lema. Depois de editar o template, basta
rodar o pipeline de novo.

## Documentação

| Documento | Conteúdo |
|---|---|
| `docs/Fase0_Diagnostico_Roadmap.html` | diagnóstico completo, arquitetura, riscos e roadmap (abrir por duplo clique) |
| `docs/01_INVENTARIO_FONTES.md` | o que cada base tem, medido |
| `docs/05_DICIONARIO_DADOS.md` | colunas do staging, tipos e o que fica de fora |
| `docs/06_MODELO.md` | fatos, dimensões, grão, quem é o dono da visita e do pedido, validações |
| `docs/07_CATALOGO_METRICAS.md` | definição de cada indicador, reconciliação com o protótipo 2, números de setembro |
| `docs/10_DECISOES.md` | decisões D-nn e pendências P-nn, com data |

## Regras que o projeto segue

Nada é inventado: todo número vem das bases; o que não tem origem é GAP declarado. Nada é descartado para o número
fechar: o que sai na leitura (linha repetida, login de teste, rodapé) é contado no log e no resumo da execução. Regras e
parâmetros vivem no `config.yaml` e no de-para, nunca no código. Arquivos originais não são alterados.
