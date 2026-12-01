# 11 · Guia operacional

Para quem roda o painel no dia a dia: Douglas; na ausência, Gui (D-10). Tudo é feito na pasta do projeto (`ROTA/`).
O que está marcado **A PREENCHER** depende de informação que só o Douglas tem e não foi inferido.

## Todo dia útil (≈ 10 minutos)

1. **Extrair do Mercanet**, sempre o mês corrente ACUMULADO (do dia 1 até hoje), nunca só o dia:
   - timeline de check-in/check-out → salvar como `bases/Mercanet/Mercanet_AAAA-MM.csv` (ex.: `Mercanet_2026-10.csv`), no lugar do arquivo do mesmo mês
   - ~~consulta de pedidos do canal Atacado (`bases/Pedidos/Pedidos_AAAA-MM.csv`)~~ **não precisa mais (D-71, 23/11/2026)**: o pedido vem do BI
   - **D-73 (layout novo, `fontes.sellin.layout: novo`):** 2 exports em `bases/SellIn/Novas bases/`: `Faturado_AAAAMM.xlsx` (por mês, com receita, kg e LY) e `Carteira_AAAAMMDD.xlsx` (foto do dia; vale a mais recente). Filtro: o mesmo nos dois (ver P-23 sobre o Tipo mercado). O layout antigo, abaixo, só vale com `layout: antigo`.
   - sell-in no BI (D-42), os 3 exports em sequência, com o mesmo filtro, salvos em `bases/SellIn/` com o MÊS NO FIM DO NOME (D-60):
     `Projeto Rota_AAAAMM.xlsx`, `Projeto Rota Carteira_AAAAMM.xlsx` e `Proejto Rota Faturado_AAAAMM.xlsx` (ex.: `Projeto Rota_202610.xlsx`).
     Arquivo sem o mês no nome é ignorado. A carteira só existe no mês vigente (sem eles o painel sai, com aviso)
     (D-44/D-71: são a fonte ÚNICA de pedido, faturado e carteira; sem nenhum export do BI o pipeline ABORTA)
   - **A PREENCHER:** caminho de menu de cada consulta e os filtros exatos (período, canal, usuários). Atenção à P-03: conferir
     se a consulta de check-ins tem filtro de usuário/equipe que deixa vendedores de fora.
2. **Substituir, nunca somar.** O arquivo novo entra no lugar do antigo, com o mesmo nome. Se quiser guardar o antigo, mova para
   `_versoes/` (subpasta não é lida). Dois arquivos com o mesmo mês na mesma pasta ABORTAM a execução (D-13).
3. **Fechar os arquivos no Excel** e rodar:

   ```
   python run_rota.py
   ```

4. **Ler o fim do log.** O esperado é `SUCESSO — N aviso(s)`. Conferir a linha `MES CORRENTE AAAA-MM ATE dd/mm/aaaa` (a data tem de ser
   a da extração) e a linha `31 paineis: zero vazamento…` (9 de head, gerentes e supervisores + 1 por vendedor com loja na rota do mês, D-70; o número
   acompanha a quantidade de vendedores da rota). Avisos **normais**, que não impedem publicar (D-48): `sell-in … RECEITA diferente
   … exports em momentos diferentes` (os 3 exports não saem no mesmo segundo), `vendedor(es) do BI fora do de-para ['145']` (P-17),
   `N cliente(s) da rota com outro N4 na base comum` (D-49; ficam com quem visita; 18 em 10/11) e `vendedor(es) com NOME diferente entre a rota e a
   base comum` (118, 119 e 136; código igual) e `vendedor 107 mantido sob o supervisor declarado 2120` (D-68; enquanto a Hierarquia
   tiver cliente da Iracema sob outro supervisor). A carteira sem o filtro "Ano mês" não gera mais aviso (D-63).
   Qualquer outro aviso: ler antes de publicar.
5. **Ensaiar e publicar.** O passo 3 só gera os painéis na pasta local: **nada chega ao time sem os dois comandos abaixo**.

   ```
   python run_rota.py --ensaio
   python run_rota.py --publicar
   ```

   O ensaio copia para uma pasta local (conferir `ENSAIO: 32 copiado(s) … 0 erro(s)`); o `--publicar` copia para `Painéis Comerciais`
   (conferir `PUBLICAR: 32 copiado(s) … 0 erro(s)`; copiado + sem mudança = 32): as 9 pastas de head, gerentes e supervisores, as 22 dos
   vendedores (D-70) + a versão full do head em `Dashboard - Full` (D-65; linha
   `… 20 - ADEMIR -> Dashboard - Full`). Painel que não mudou aparece como `sem mudanca` e não é recopiado.

## Os três modos da publicação

| Comando | O que faz | Toca em `Painéis Comerciais`? |
|---|---|---|
| `python run_rota.py` | gera os 31 painéis (9 + 22 vendedores) em pasta local e LISTA o plano de publicação | não |
| `python run_rota.py --ensaio` | além disso, copia para `%LOCALAPPDATA%\Dori\ROTA\ensaio_publicacao\Gerencial` | não |
| `python run_rota.py --publicar` | copia para `Painéis Comerciais\Gerencial\<usuário>\Painel_Rota.html` e o painel do head (N1) também para `Painéis Comerciais\Gerencial\Dashboard - Full\Painel_Rota.html` (D-65) | **sim**, e só se `publicacao.liberada: true` |

**A trava (D-28):** `publicacao.liberada` em `config/config.yaml`. Com `false`, `--publicar` recusa e não copia nada. Está **`true`
desde 02/10/2026** (D-50, liberada pelo Douglas depois da validação com o time); voltar para `false` só se for preciso congelar a publicação.

Regras da cópia: tudo ou nada (se um painel falhar na geração, nenhum é publicado); o arquivo vai para um `.tmp` e troca de nome
no fim; o md5 é conferido depois; nada é apagado na pasta do usuário (os painéis do Gerencial e do DN moram lá).

**Cópia extra — versão full (D-65):** `publicacao.copias_extras` no config (hoje `nivel: N1`, `pasta: "Dashboard - Full"`) copia o painel
do head também para `Gerencial\Dashboard - Full\Painel_Rota.html`, ao lado do `Dashboard_Gerencial.html` e do `Cadastro_Turbinado.html`
(que não são tocados), para o Santarosa acessar. Mesmas regras acima. Se não houver exatamente 1 visão N1 gerada, só essa cópia dá erro
(`copia extra exige 1 visao N1`) e as 9 pastas seguem. Para desligar: `copias_extras: []`.

## Virada do mês (≈ 1 hora) — D-45: o mês fechado continua no painel

0. **Último dia útil do mês:** fazer a extração do dia normalmente. É ela que o mês fechado mostra até a reextração do dia 5; sem ela, o
   mês fechado sai parcial nos primeiros dias do mês seguinte.
1. Rota do mês novo → `bases/Rota/Rota_AAAA-MM.xlsx` (ex.: `Rota_2026-10.xlsx`), aba `Base de Clientes`. Desde out/26 o Gui manda a
   "Agenda" (D-60): adaptar para as colunas `Supervisor`, `Executivo`, `Cód. vendedor`, `Cód. cliente`, `canal`, `Semana de atendimento`
   (opcional), `Data Rota <Mês>` e `cidade` — uma linha por loja (duplicadas saem; fica a data mais cedo). **Sem a rota
   do mês novo o pipeline aborta inteiro assim que houver check-in ou pedido do mês novo, e nem o mês fechado sai** (P-18): pedir a rota ao Gui
   antes do dia 1. A do mês anterior FICA na pasta (é ela que dá o mês fechado); `_versoes/` é só para versão substituída de um mesmo mês.
2. Extração de check-ins do mês novo com o mês no nome (`Mercanet_2026-10.csv`; pedidos do Mercanet aposentados na D-71); as do mês anterior
   ficam ao lado, com o nome delas. Dois arquivos do MESMO mês na mesma pasta abortam (D-13).
   **Filtro de data do Mercanet (01/12/2026): a data final tem de ser o dia SEGUINTE ao último que se quer** (para trazer 30/11, filtrar
   até 01/12). Na extração de fechamento, ir até o dia 1º do mês seguinte; senão o último dia do mês fica sem check-in.
3. **Layout novo (D-73, em uso):** `bases/SellIn/Novas bases/Faturado_AAAAMM.xlsx` (um por mês, **inclusive o mês novo desde o dia 1**: traz o LY;
   sem ele o pipeline aborta) e `Carteira_AAAAMMDD.xlsx` (data da foto). Layout antigo, só se `fontes.sellin.layout: antigo`: sell-in do mês novo em `bases/SellIn/` com o mês no nome (`Projeto Rota_AAAAMM.xlsx`, `Projeto Rota Carteira_AAAAMM.xlsx`,
   `Proejto Rota Faturado_AAAAMM.xlsx`, D-60). Os do mês anterior ficam ao lado; a carteira do mês anterior pode sair da pasta.
4. **Dia 5 do mês seguinte:** reextrair o mês fechado UMA vez — check-ins e pedidos do mês inteiro (substituindo os arquivos do mês
   fechado) e os exports `Projeto Rota_AAAAMM.xlsx` e `Proejto Rota Faturado_AAAAMM.xlsx` com o filtro "Ano mês" do mês fechado (D-60).
   Depois disso o mês fechado não é mais tocado.
5. Lojas novas da rota → o nome vem da `Estrutura de Clientes_AAAAMMDD.xlsx` mais recente em `PAINÉIS - SCORECARDS/bases compartilhadas/` (D-51). Se faltar alguma, o log avisa quantas: atualizar a Estrutura (export do BI).
6. Feriados do mês → `calendario.feriados` no config (feriado não conta como visita, D-32).
   Mês com menos semanas de rota (ex.: dez/26 só até a S3, D-79) → `calendario.semanas_por_mes` + pesos do mês em `metas_sellin.pesos_por_mes`.
7. Vendedor que saiu → data na coluna `ENCERRADA EM` do de-para (a posição fica lá, para os meses fechados). Vendedor novo → linha nova
   no de-para e no filtro N4 dos exports do BI.

**Mês acabou e a rota do mês novo não chegou (D-66):** deixar as bases do mês novo em `_versoes/` (check-ins, pedidos e o `Projeto Rota_AAAAMM.xlsx` do mês novo), salvar a carteira mais recente com o sufixo do mês que acabou (ela não tem mês: é a foto do dia; a antiga vai para
`bases/SellIn/_versoes/`) e declarar `painel.mes_corrente_ate: "AAAA-MM-último dia"` no config. Avisos esperados nesse período: `painel.mes_corrente_ate: mes corrente vai ate …`, `os 3 arquivos nao cobrem os mesmos meses` e `carteira x cliente … CARTEIRA diferente` (o export de cliente do mês que acabou vem com a coluna de carteira vazia). Quando a rota chegar: voltar ou
reextrair as bases do mês novo, ter também o `Proejto Rota Faturado_AAAAMM.xlsx` (cada mês exige cliente e faturado) e pôr `null` em `mes_corrente_ate`.

No painel, o seletor "Mês" mostra o mês em andamento e os últimos 12 meses fechados (`painel.meses_fechados`).

## Quando algo muda

| Mudou | O que fazer |
|---|---|
| Login do vendedor | editar `bases/Estrutura/DePara_Estrutura_Rota.xlsx` (1 linha por posição N4). Problema no de-para ABORTA (D-39) |
| Vendedor, supervisor, gerente (hierarquia) | vem da `Hierarquia_AAAAMMDD.xlsx` mais recente em `../../bases compartilhadas/` (D-49), comum ao DN e ao Gerencial: soltar o arquivo novo lá e rodar |
| A Hierarquia põe clientes de um vendedor sob dois supervisores (cadeia ambígua, ABORTA) | decidir com quem ele fica e declarar em `fontes.hierarquia.supervisor_do_vendedor` (`"<vendedor>": "<N3>"`, D-68); tirar a linha quando a base voltar a ter uma cadeia só |
| Vendedor novo na rota: `erro: pasta do usuario inexistente no destino` (D-70) | o script não cria pasta de vendedor. Criar `Painéis Comerciais\Gerencial\<código - nome>` (o rótulo que aparece no erro), compartilhar com ele e rodar de novo; os outros painéis são publicados mesmo com esse erro |
| Aviso `pasta(s) do destino com Painel_Rota.html sem visao nesta execucao` (D-70) | vendedor ou supervisor saiu da rota e o painel antigo ficou parado na pasta. O script não apaga: decidir se o arquivo sai da pasta |
| Voltar aos 9 painéis (sem os dos vendedores) | tirar `N4` de `painel.niveis_gerados` no config |
| Uma posição ficou vaga | nome `[VAGO]` no de-para e na rota, e o código N4 em `fontes.estrutura.posicoes_sem_login_aceitas` (a 121 foi preenchida em 22/09, D-43) |
| **Os pesos das semanas do sell-in** (S1 30 · S2 30 · S3 20 · S4 20, a confirmar com o time) | editar `metas_sellin.pesos` no config (somam 100), rodar `python run_rota.py`; o rodapé do painel mostra os pesos em uso. Mês com pesos próprios: `metas_sellin.pesos_por_mes`. Faixas das semanas: `calendario.semanas_do_mes` |
| Voltar a semana para "segunda até o dia" (D-02) | `calendario.semana: segunda` — o sell-in fica sem meta semanal |
| Quantos meses fechados ficam no painel | `painel.meses_fechados` (12). O período em que a tabela abre: `painel.periodo_inicial` (mes) |
| Uma regra de negócio | editar a lista no config (`regras.*`), rodar os testes, registrar a decisão em `docs/10_DECISOES.md` |
| Vendedor novo no Projeto Rota | incluir o nome dele no filtro `Nome Vendedor Novo (N4)` dos 3 exports do BI, além do de-para |
| Carteira de meses seguintes (D-78) | o "Ano mês" da carteira é a previsão de faturamento: no mês só entra a com previsão até ele; a de depois aparece com selo (ex.: **Dez**) e fica fora da receita. O log mostra os dois valores (linha `carteira com previsao de faturamento ate ...`). Para voltar a somar tudo: `fontes.sellin.carteira_pela_previsao: false` |
| "Dados até" é de ontem mesmo rodando hoje | normal: check-ins e faturado do BI vão até o último dia completo; só a carteira é a foto do dia (o cabeçalho mostra as duas datas, D-78). Dia de rota de hoje aparece "aguardando dados", com os KPIs do último dia com dados |
| Nome de loja errado | corrigir na origem (cadastro do BI) e baixar nova `Estrutura de Clientes_AAAAMMDD.xlsx` (D-51) |

Testes (rodar depois de qualquer mudança de regra ou de código):

```
python tests/test_leitores.py
python tests/test_regras.py
python tests/test_publicar.py
```

## Quando dá erro

| Mensagem | Causa provável | Saída |
|---|---|---|
| `PermissionError … .xlsx` ou `.csv` | arquivo aberto no Excel ou OneDrive sincronizando | fechar o arquivo, esperar a sincronização, rodar de novo |
| `o mes AAAA-MM aparece em DOIS arquivos` | extração antiga esquecida na pasta ou cópia de conflito do OneDrive | mover a versão antiga para `_versoes/` |
| `coluna(s) obrigatoria(s) ausente(s)` | o layout da extração mudou | conferir a consulta no Mercanet; os nomes aceitos estão em `fontes.*.colunas` |
| `nao reconcilia` (pedidos) | arquivo truncado ou locale diferente | extrair de novo |
| `de-para de estrutura com N problema(s)` | hierarquia não fecha com a rota ou com os check-ins | corrigir o de-para; os problemas vêm listados acima da mensagem |
| `VAZAMENTO` ou `soma entre niveis` | erro de recorte — não publicar | guardar o log e avisar |
| `publicacao.liberada esta false` | a trava da D-28 está fechada | é o esperado até a validação com o time |

Logs e resumo de cada execução: `data/rota/logs/`. Relatório de qualidade e listas de exceção: `data/rota/quality/`.

## Máquina do suplente (Gui) — A PREENCHER após o teste (T11)

- Python instalado e `pip install -r requirements.txt` feito na pasta do projeto.
- A pasta `Painéis - Alavancas\ROTA` sincronizada pelo OneDrive, com `bases/` e `config/`.
- Acesso de escrita a `Painéis Comerciais\Gerencial`.
- Uma execução completa de `python run_rota.py --ensaio` feita por ele, com `SUCESSO` no fim.
