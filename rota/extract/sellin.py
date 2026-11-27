# -*- coding: utf-8 -*-
"""Leitor dos exports de sell-in do BI (`bases/SellIn/`, D-42 · P-16).

Três arquivos de nome fixo, extraídos juntos, com o mesmo filtro do BI (mês, Tipo
mercado e a lista de vendedores N4):

- `cliente`  1 linha = 1 cliente no mês: orçado, carteira, receita, LY e a hierarquia N1–N4 do BI;
- `carteira` 1 linha = 1 pedido em aberto;
- `faturado` 1 linha = 1 pedido × data de faturamento (faturamento parcial = várias linhas).

D-71 (23/11/2026): o sell-in SUBSTITUI os pedidos do Mercanet (`Pedidos_*.csv`
aposentado): `pedidos_entrados` monta o pedido do painel a partir do faturado e da
carteira, pela `Data Pedido`. O número do pedido do BI (`0111…`) não é o do
Mercanet (`1160/5846`).

D-73 (24/11/2026): layout NOVO (`fontes.sellin.layout: novo`, pasta `Novas bases`): dois exports por pedido ×
categoria × material, com kg e LY — `Faturado_AAAAMM` (receita, kg e, em linhas próprias datadas no ano anterior, o
LY) e `Carteira_AAAAMMDD` (foto do dia do export). O `cliente` (1 linha por cliente: receita, LY, carteira, kg) passa
a ser MONTADO a partir deles; o orçado vem só do arquivo de metas (D-52) e o vendedor do BI não vem mais. O resto do
pipeline recebe o mesmo formato do layout antigo, que continua disponível trocando a chave.

O rodapé do export ("Total", linha em branco, "Filtros aplicados…") sai dos
dados: o Total vira o GABARITO e a soma das linhas tem de bater com ele, senão o
arquivo está truncado — e o pipeline aborta. Linha que não é dado nem rodapé
também aborta: nunca se ingere pela metade.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from ..utils.config import CFG, caminho
from ..utils.log import abortar, contar, log
from ..utils.texto import chave_texto, digitos, texto
from . import cache
from .comum import mapear_colunas

_RE_ANO_MES = re.compile(r"^\d{4}/\d{2}$")
_RE_COD_N4 = re.compile(r"\((\d+)\)\s*$")


def novo() -> bool:
    """D-73: layout novo (2 exports com kg e LY) ou o antigo (3 arquivos)."""
    return str(CFG["fontes"]["sellin"].get("layout") or "antigo").strip().lower() == "novo"


def _arquivos() -> dict:
    """Declaração dos arquivos do layout ativo: {tipo: {colunas, valores, chave, ...}}."""
    cfg = CFG["fontes"]["sellin"]
    return cfg["novo"]["arquivos"] if novo() else cfg["arquivos"]


def pasta() -> Path:
    cfg = CFG["fontes"]["sellin"]
    return caminho(cfg["novo"]["pasta"] if novo() else cfg["pasta"])


def _tipo_do_nome(base: str) -> str | None:
    """Tipo (cliente, carteira, faturado) cujo arquivo declarado, sem a extensão, é `base` (sem acento/caixa/espaço duplo)."""
    cfg = CFG["fontes"]["sellin"]
    return next((k for k, a in cfg["arquivos"].items() if chave_texto(Path(a["arquivo"]).stem) == chave_texto(base)), None)


def _tipo_novo(nome: str):
    """D-73: (tipo, match) pelo padrão do nome no layout novo; (None, None) se não casar."""
    for k, a in CFG["fontes"]["sellin"]["novo"]["arquivos"].items():
        m = re.match(a["padrao"], nome, re.IGNORECASE)
        if m:
            return k, m
    return None, None


def _por_mes_novo() -> tuple[dict[str, dict[str, Path]], list[str]]:
    """D-73: `Faturado_AAAAMM` = o mês do nome; `Carteira_AAAAMMDD` = foto do dia: vale a MAIS RECENTE, no mês dela (as anteriores
    ficam na pasta e saem como ignoradas — nada é apagado)."""
    p = pasta()
    if not p.exists():
        return {}, []
    out: dict[str, dict[str, Path]] = {}
    ignorados: list[str] = []
    carteiras: list[tuple[str, Path]] = []
    for a in sorted(p.iterdir()):
        if not a.is_file() or a.name.startswith("~$"):
            continue
        tipo, m = _tipo_novo(a.name)
        if tipo == "faturado":
            mes = f"{m.group('mes')[:4]}-{m.group('mes')[4:]}"
            out.setdefault(mes, {})["faturado"] = a
        elif tipo == "carteira":
            carteiras.append((m.group("data"), a))
        else:
            ignorados.append(a.name)
    if carteiras:
        data, a = max(carteiras)
        out.setdefault(f"{data[:4]}-{data[4:6]}", {})["carteira"] = a
        ignorados += [f"{x.name} (foto anterior a {data[6:]}/{data[4:6]}/{data[:4]})" for _, x in carteiras if x != a]
    return dict(sorted(out.items())), ignorados


def por_mes() -> tuple[dict[str, dict[str, Path]], list[str]]:
    """D-60: arquivos `<arquivo>_AAAAMM.xlsx` da pasta do sell-in, agrupados por mês: {`AAAA-MM`: {tipo: caminho}}.
    Devolve também os arquivos IGNORADOS (sem o mês no nome ou de base desconhecida). Temporários do Excel (`~$`) ficam fora."""
    if novo():
        return _por_mes_novo()
    cfg = CFG["fontes"]["sellin"]
    p = pasta()
    if not p.exists():
        return {}, []
    rx = re.compile(cfg["padrao_mes"], re.IGNORECASE)
    out: dict[str, dict[str, Path]] = {}
    ignorados: list[str] = []
    for a in sorted(p.iterdir()):
        if not a.is_file() or a.name.startswith("~$"):
            continue
        m = rx.match(a.name)
        tipo = _tipo_do_nome(m.group("base")) if m else None
        if not m or tipo is None:
            ignorados.append(a.name)
            continue
        mes = f"{m.group('mes')[:4]}-{m.group('mes')[4:]}"
        if tipo in out.setdefault(mes, {}):
            abortar(f"sell-in: dois arquivos de {tipo} para {mes}: '{out[mes][tipo].name}' e '{a.name}'.")
        out[mes][tipo] = a
    return dict(sorted(out.items())), ignorados


def todos_arquivos() -> list[Path]:
    """Todos os arquivos de sell-in que entram na execução — para o manifesto."""
    return [a for arqs in por_mes()[0].values() for a in arqs.values()]


def _vazio(tipo: str) -> pd.DataFrame:
    """Detalhe ausente (D-60: carteira fora do mês vigente) = tabela vazia com as colunas do staging."""
    cols = list(_arquivos()[tipo]["colunas"].values()) + ["ARQUIVO_ORIGEM"]
    df = pd.DataFrame({c: pd.Series(dtype="string") for c in cols})
    for c in _arquivos()[tipo]["valores"]:
        df[c] = df[c].astype(float)
    for c in ("DATA_PEDIDO", "DATA_FATURAMENTO"):
        if c in df:
            df[c] = pd.to_datetime(df[c])
    return df


def ler_arquivo(arq: Path, tipo: str | None = None) -> tuple[pd.DataFrame, dict]:
    cfg = CFG["fontes"]["sellin"]
    if tipo is None and novo():
        tipo = _tipo_novo(arq.name)[0]
    elif tipo is None:
        m = re.match(cfg.get("padrao_mes") or r"^(?P<base>.+)\.xlsx$", arq.name, re.IGNORECASE)
        tipo = _tipo_do_nome(m.group("base") if m else arq.stem)
    if tipo is None:
        abortar(f"{arq.name}: arquivo de sell-in nao declarado em fontes.sellin ({'novo.arquivos' if novo() else 'arquivos'}).")
    dcl = _arquivos()[tipo]
    tol = float(CFG["validacao"]["tolerancia_reconciliacao"])
    try:
        bruto = pd.read_excel(arq, sheet_name=0, engine="calamine", dtype=object)
    except Exception as e:                                   # noqa: BLE001 — arquivo corrompido/aberto: mensagem clara e aborta
        abortar(f"{arq.name}: nao foi possivel ler a planilha ({e}).")
    df = mapear_colunas(bruto, dcl["colunas"], arq)
    lidas = len(df)

    # separa dado x rodape pela 1a coluna (Ano mes): "2026/09" = dado; "Total" = gabarito; vazio = linha em branco; "Filtros..." = filtro
    am = df["ANO_MES"].astype("string").str.strip()
    e_dado = am.str.match(_RE_ANO_MES).fillna(False)
    e_total = am.eq(cfg["rotulo_total"]).fillna(False)
    e_filtro = am.str.startswith(cfg["prefixo_filtros"]).fillna(False)
    e_branco = df.drop(columns="ANO_MES").isna().all(axis=1) & am.isna()
    estranhas = df[~(e_dado | e_total | e_filtro | e_branco)]
    if len(estranhas):
        abortar(f"{arq.name}: {len(estranhas)} linha(s) que nao sao dado nem rodape (linhas da planilha: "
                f"{[int(i) + 2 for i in estranhas.index[:5]]}; 'Ano mes' = {am[estranhas.index[:3]].tolist()}).")
    if int(e_total.sum()) > 1:
        abortar(f"{arq.name}: {int(e_total.sum())} linhas '{cfg['rotulo_total']}'; esperava no maximo 1.")
    filtros = " | ".join(am[e_filtro].str.replace(r"\s*\n\s*", " / ", regex=True).tolist())
    total = df[e_total]
    df = df[e_dado].copy()

    valores = dcl["valores"]
    for c in valores:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    gabarito = {c: float(pd.to_numeric(total[c], errors="coerce").fillna(0).iloc[0]) for c in valores} if len(total) else {}
    for c, esperado in gabarito.items():
        soma = float(df[c].sum())
        if abs(soma - esperado) > tol:
            abortar(f"{arq.name}: {c} nao reconcilia com a linha '{cfg['rotulo_total']}': soma das linhas {soma:,.2f} x total {esperado:,.2f} "
                    f"(diferenca {soma - esperado:,.2f}). Arquivo truncado?")
    if not gabarito:
        log(f"{arq.name}: sem linha '{cfg['rotulo_total']}' — arquivo aceito SEM reconciliacao com a fonte", "aviso")

    df["ANO_MES"] = df["ANO_MES"].astype("string").str.replace("/", "-", regex=False)
    df["COD_CLIENTE"] = digitos(df["COD_CLIENTE"])
    if "PEDIDO" in df:
        df["PEDIDO"] = texto(df["PEDIDO"])
    for c in ("DATA_PEDIDO", "DATA_FATURAMENTO"):
        if c in df:
            df[c] = pd.to_datetime(df[c], errors="coerce")
    for c in ("NOME_CLIENTE", "BANDEIRA", "CIDADE", "N1_BI", "N2_BI", "N3_BI", "N4_BI", "CATEGORIA", "MATERIAL"):
        if c in df:
            df[c] = texto(df[c])
    if "N4_BI" in df:
        df["COD_VENDEDOR"] = df["N4_BI"].str.extract(_RE_COD_N4, expand=False).astype("string")

    obrig = [c for c in ("COD_CLIENTE", "PEDIDO", "DATA_PEDIDO", "DATA_FATURAMENTO", "COD_VENDEDOR") if c in df]
    ruins = df[df[obrig].isna().any(axis=1)]
    if len(ruins):
        abortar(f"{arq.name}: {len(ruins)} linha(s) sem {obrig} preenchido(s) (linhas da planilha: {[int(i) + 2 for i in ruins.index[:5]]}).")
    rep = df[df.duplicated(dcl["chave"], keep=False)]
    if len(rep):
        abortar(f"{arq.name}: {len(rep)} linha(s) com a chave {dcl['chave']} repetida — o grao declarado e 1 linha por {dcl['chave']} "
                f"(ex.: {rep[dcl['chave']].head(3).astype(str).values.tolist()}).")

    df["ARQUIVO_ORIGEM"] = arq.name
    extra = {"tipo": tipo, "lidas": lidas, "rodape": int(lidas - len(df)), "linhas": len(df), "meses": sorted(df["ANO_MES"].unique()),
             "gabarito": gabarito, "somas": {c: round(float(df[c].sum()), 2) for c in valores}, "filtros": filtros}
    return df.reset_index(drop=True), extra


def filtros_diferentes(filtros: dict[str, str]) -> bool:
    """Os 'Filtros aplicados' dos exports de um mês divergem? D-63: o arquivo `so_mes_vigente` (carteira = pedidos em aberto HOJE,
    de qualquer mês) vem sem o filtro 'Ano mês' por natureza — essa linha sai da comparação só dele; o resto (tipo de mercado,
    vendedores) continua tendo de ser igual."""
    arqs = _arquivos()

    def sem_ano_mes(f: str) -> str:
        return " / ".join(p for p in f.split(" / ") if not re.match(r"ano m.s\b", p.strip(), re.IGNORECASE))

    vigente = {t: f for t, f in filtros.items() if arqs.get(t, {}).get("so_mes_vigente")}
    outros = {t: f for t, f in filtros.items() if t not in vigente}
    if len(set(outros.values())) > 1:                                  # entre os arquivos do mes, o filtro inteiro tem de ser igual
        return True
    base = {sem_ano_mes(f) for f in outros.values()}
    return any(base and sem_ano_mes(f) not in base for f in vigente.values()) or len({sem_ano_mes(f) for f in vigente.values()}) > 1


def meses_diferentes(meses: dict[str, list[str]]) -> bool:
    """Os arquivos do mês cobrem meses diferentes? D-78 (26/11/2026, Douglas): com `carteira_pela_previsao`, o "Ano mês" da carteira
    é a previsão de faturamento, então a carteira com meses DEPOIS do último dos outros arquivos é o esperado e não avisa mais.
    Qualquer outra diferença (inclusive a carteira sem um mês que os outros têm) segue avisando."""
    m = {t: list(v) for t, v in meses.items()}
    outros = [x for t, v in m.items() if t != "carteira" for x in v]
    if "carteira" in m and outros and CFG["fontes"]["sellin"].get("carteira_pela_previsao", False):
        m["carteira"] = [x for x in m["carteira"] if x <= max(outros)]
    return len({tuple(v) for v in m.values()}) > 1


def _carregar_pasta(rotulo: str, arqs: dict[str, Path], forcar: bool) -> tuple[dict[str, pd.DataFrame], list[str]]:
    out, meses, filtros = {}, {}, {}
    for tipo, a in arqs.items():
        df, x = cache.ler(a, ler_arquivo, forcar)
        contar(f"{rotulo}/{a.name}" if rotulo else a.name, x["lidas"], x["rodape"], rodape=x["rodape"], meses=x["meses"],
               reconciliado=bool(x["gabarito"]), somas=x["somas"])
        if x["gabarito"]:
            log(f"{rotulo + '/' if rotulo else ''}{a.name}: reconciliado com a linha Total em {list(x['gabarito'])}", "ok")
        out[tipo], meses[tipo], filtros[tipo] = df, x["meses"], x["filtros"]
    if meses_diferentes(meses):
        log(f"sell-in {rotulo or 'corrente'}: os arquivos nao cobrem os mesmos meses {meses} — foram extraidos com filtros diferentes?", "aviso")
    if filtros_diferentes(filtros):
        log(f"sell-in {rotulo or 'corrente'}: os arquivos tem 'Filtros aplicados' DIFERENTES — conferir a extracao no BI", "aviso")
    return out, sorted(set(m for ms in meses.values() for m in ms))


def carregar(forcar: bool = False) -> dict[str, dict[str, pd.DataFrame]] | None:
    """Sell-in por mês: {`AAAA-MM`: {cliente, carteira, faturado}} (D-60): o mês vem do fim do nome (`_AAAAMM`) e tem de ser o
    do conteúdo. `cliente` e `faturado` são exigidos em todo mês; `carteira` só existe no mês vigente — sem ela, vazia (o detalhe
    `_sem_carteira` marca o mês). None = nenhum arquivo e fonte não obrigatória."""
    cfg = CFG["fontes"]["sellin"]
    meses, ignorados = por_mes()
    if ignorados:
        log(f"sell-in: {len(ignorados)} arquivo(s) fora do padrao do layout {'novo' if novo() else 'antigo'} IGNORADO(S): {ignorados}", "aviso")
    if not meses:
        msg = f"sell-in: nenhum arquivo do layout {'novo' if novo() else 'antigo'} em {pasta()} — sell-in fora desta execucao."
        if cfg.get("obrigatorio"):
            abortar(msg)
        log(msg, "aviso")
        return None
    out: dict[str, dict[str, pd.DataFrame]] = {}
    if novo():
        log(f"sell-in: layout NOVO (D-73) em {cfg['novo']['pasta']} — os arquivos do layout antigo seguem em {cfg['pasta']}, sem uso", "ok")
    for mes, arqs in meses.items():
        decl = _arquivos()
        exigidos = [k for k, a in decl.items() if not a.get("so_mes_vigente")]
        faltam = [decl[k].get("arquivo") or decl[k].get("padrao") for k in exigidos if k not in arqs]
        if faltam:
            abortar(f"sell-in {mes}: falta(m) {faltam} com o sufixo _{mes.replace('-', '')} (cada mes precisa de {exigidos}).")
        dados, _ = _carregar_pasta(mes, arqs, forcar)
        for k in ("faturado",) if novo() else ("cliente", "faturado"):                      # a carteira pode trazer pedido de mes anterior: nao entra na conferencia
            ms = sorted(dados[k]["ANO_MES"].dropna().unique()) if k in dados else []
            if ms and ms != [mes]:
                abortar(f"sell-in: '{arqs[k].name}' tem dados do(s) mes(es) {ms}; o mes do nome (_{mes.replace('-', '')}) tem de ser o mes do conteudo.")
        for k in _arquivos():
            if k not in dados:
                dados[k] = _vazio(k)
                log(f"sell-in {mes}: sem arquivo de {k} — {k} vazio neste mes (D-60: so o mes vigente tem carteira)")
        dados["_sem"] = [k for k in _arquivos() if k not in arqs]
        if novo():
            dados = _montar_novo(mes, dados, arqs)
        out[mes] = dados
    return out


def _montar_novo(mes: str, dados: dict, arqs: dict[str, Path]) -> dict:
    """D-73: separa o LY (linhas próprias do faturado, datadas no ano anterior) e MONTA o `cliente` (1 linha por cliente: receita,
    kg, LY, kg LY, carteira, kg da carteira) — o mesmo formato do layout antigo, sem orçado (vem das metas) e sem vendedor do BI."""
    f = dados["faturado"]
    tem_atual = f["RECEITA"].notna() | f["PESO"].notna()
    tem_ly = f["RECEITA_LY"].notna() | f["PESO_LY"].notna()
    duplas = f[tem_atual & tem_ly]
    if len(duplas):
        abortar(f"{arqs['faturado'].name}: {len(duplas)} linha(s) com receita do mes E LY na mesma linha — o layout novo traz o LY em "
                "linhas proprias (D-73).")
    ano = int(mes[:4])
    ly = f[tem_ly].copy()
    fat = f[~tem_ly].copy()
    fora = ly[ly["DATA_FATURAMENTO"].dt.year != ano - 1]
    if len(fora):
        log(f"sell-in {mes}: {len(fora)} linha(s) de LY com data fora de {ano - 1} "
            f"(ex.: {fora['DATA_FATURAMENTO'].dt.strftime('%d/%m/%Y').head(3).tolist()})", "aviso")
    fora = fat[fat["DATA_FATURAMENTO"].dt.strftime("%Y-%m") != mes]
    if len(fora):
        abortar(f"{arqs['faturado'].name}: {len(fora)} linha(s) de faturado do mes com Data Faturamento fora de {mes} "
                f"(ex.: {fora['DATA_FATURAMENTO'].dt.strftime('%d/%m/%Y').head(3).tolist()}).")
    for c in ("RECEITA", "PESO"):
        fat[c] = fat[c].fillna(0.0)
    for c in ("RECEITA_LY", "PESO_LY"):
        ly[c] = ly[c].fillna(0.0)
    cart = dados["carteira"].copy()
    for c in ("CARTEIRA", "PESO_CARTEIRA"):
        cart[c] = cart[c].fillna(0.0)
    partes = [fat.groupby("COD_CLIENTE")[["RECEITA", "PESO"]].sum(), ly.groupby("COD_CLIENTE")[["RECEITA_LY", "PESO_LY"]].sum(),
              cart.groupby("COD_CLIENTE")[["CARTEIRA", "PESO_CARTEIRA"]].sum()]
    cli = pd.concat(partes, axis=1).fillna(0.0).round(2)          # centavos: venda e devolução que se anulam dão 0, não 3e-14 (> 0)
    cli.index.name = "COD_CLIENTE"
    cli = cli.reset_index()
    cli["COD_CLIENTE"] = cli["COD_CLIENTE"].astype("string")
    cli.insert(0, "ANO_MES", mes)
    cli["ORCADO"] = float("nan")                                          # D-52/D-73: o orçado vem só do arquivo de metas
    for c in ("NOME_CLIENTE", "N4_BI", "COD_VENDEDOR"):
        cli[c] = pd.Series(pd.NA, index=cli.index, dtype="string")
    cli["ARQUIVO_ORIGEM"] = arqs["faturado"].name
    dados.update({"faturado": fat.reset_index(drop=True), "faturado_ly": ly.reset_index(drop=True), "carteira": cart,
                  "cliente": cli, "_layout": "novo"})
    log(f"sell-in {mes}: faturado {len(fat):,} linhas R$ {fat['RECEITA'].sum():,.2f} / {fat['PESO'].sum():,.1f} kg | LY {len(ly):,} linhas "
        f"R$ {ly['RECEITA_LY'].sum():,.2f} / {ly['PESO_LY'].sum():,.1f} kg | carteira R$ {cart['CARTEIRA'].sum():,.2f} / "
        f"{cart['PESO_CARTEIRA'].sum():,.1f} kg | {len(cli):,} clientes", "ok")
    return dados


def separar_carteira_por_previsao(si: dict[str, dict[str, pd.DataFrame]] | None) -> dict[str, dict]:
    """D-78 (26/11/2026, Douglas): o "Ano mês" da carteira é a previsão de faturamento. Em cada mês, `carteira` fica só com a
    previsão no mês ou antes (vencida e em aberto conta); a de meses seguintes vai para `carteira_futura` (fora da conta, só
    informação). `_carteira_foto` = data da foto (do nome `Carteira_AAAAMMDD`). Chamar DEPOIS de `pedidos_entrados` e da
    conferência com a linha Total (que valem para a carteira inteira). Devolve, por mês, o que ficou e o que saiu."""
    out: dict[str, dict] = {}
    for mes, d in (si or {}).items():
        c = d.get("carteira")
        if c is None:
            continue
        if "ARQUIVO_ORIGEM" in c and len(c):
            m = re.search(r"(\d{8})", str(c["ARQUIVO_ORIGEM"].dropna().iloc[0])) if c["ARQUIVO_ORIGEM"].notna().any() else None
            if m:
                d["_carteira_foto"] = f"{m.group(1)[6:]}/{m.group(1)[4:6]}/{m.group(1)[:4]}"
        if not CFG["fontes"]["sellin"].get("carteira_pela_previsao", False) or "ANO_MES" not in c:
            d["carteira_futura"] = c.iloc[0:0].copy()
            continue
        am = c["ANO_MES"].astype("string")
        fut = am.notna() & (am > mes)                                     # sem previsão (vazio) fica no mês: não se descarta nada
        d["carteira_futura"] = c[fut].reset_index(drop=True)
        d["carteira"] = c[~fut].reset_index(drop=True)
        out[mes] = {"mes": float(d["carteira"]["CARTEIRA"].sum()), "futura": float(d["carteira_futura"]["CARTEIRA"].sum()),
                    "meses_futuros": sorted(d["carteira_futura"]["ANO_MES"].dropna().unique().tolist()),
                    "pedidos_futuros": int(d["carteira_futura"]["PEDIDO"].nunique()) if "PEDIDO" in c else 0,
                    "sem_previsao": int(am.isna().sum())}
    return out


PEDIDOS_COLS = ["ANO_MES", "PEDIDO", "COD_CLIENTE", "NOME_CLIENTE", "DATA_EMISSAO", "SITUACAO", "VALOR_PEDIDO", "QTD_SOLICITADA", "ARQUIVO_ORIGEM"]


def pedidos_entrados(si: dict[str, dict[str, pd.DataFrame]] | None) -> tuple[pd.DataFrame, dict]:
    """D-71 (23/11/2026): o PEDIDO do painel passa a vir do BI (o `Pedidos_*.csv` do Mercanet foi aposentado). Pedido entrado =
    linhas POSITIVAS do faturado (de todos os meses: pedido do fim de um mês faturado no seguinte está no arquivo do seguinte) mais a
    carteira do mês vigente, agrupadas por número do pedido e datadas pela `Data Pedido`. Devolução (linha negativa) não é pedido
    entrado (decisão de 05/10/2026; segue no faturado). Faturamento parcial = a parte faturada + o saldo em carteira, um pedido só.
    Sai no formato do staging de pedidos que o modelo já usa (`VALOR_PEDIDO` = receita líquida; `QTD_SOLICITADA` = 0, o BI não
    traz). Só entram meses que têm export do BI: pedido de mês anterior ao 1º export fica de fora (contado no `extra`)."""
    vazio = pd.DataFrame({c: pd.Series(dtype="string") for c in PEDIDOS_COLS}).astype(
        {"DATA_EMISSAO": "datetime64[ns]", "VALOR_PEDIDO": float, "QTD_SOLICITADA": float})
    if not si:
        return vazio, {"pedidos": 0}
    fat = pd.concat([d["faturado"] for d in si.values()], ignore_index=True)
    cart = pd.concat([d["carteira"] for d in si.values()], ignore_index=True)
    devol = fat[fat["RECEITA"] < 0]
    partes = [fat.loc[fat["RECEITA"] > 0, ["PEDIDO", "COD_CLIENTE", "DATA_PEDIDO", "RECEITA", "ARQUIVO_ORIGEM"]].rename(columns={"RECEITA": "V"}).assign(_F=True),
              cart.loc[cart["CARTEIRA"] > 0, ["PEDIDO", "COD_CLIENTE", "DATA_PEDIDO", "CARTEIRA", "ARQUIVO_ORIGEM"]].rename(columns={"CARTEIRA": "V"}).assign(_F=False)]
    x = pd.concat([p for p in partes if len(p)], ignore_index=True) if any(len(p) for p in partes) else None
    if x is None:
        return vazio, {"pedidos": 0, "devolucoes": len(devol)}
    g = x.groupby(["PEDIDO", "COD_CLIENTE"], as_index=False).agg(DATA_EMISSAO=("DATA_PEDIDO", "min"), VALOR_PEDIDO=("V", "sum"),
                                                                   _NF=("_F", "sum"), _N=("_F", "size"), ARQUIVO_ORIGEM=("ARQUIVO_ORIGEM", "first"))
    g["SITUACAO"] = "Fatur. Parcial"                                  # parte faturada + saldo em carteira
    g.loc[g["_NF"] == g["_N"], "SITUACAO"] = "Faturado"
    g.loc[g["_NF"] == 0, "SITUACAO"] = "Carteira"
    g["ANO_MES"] = g["DATA_EMISSAO"].dt.strftime("%Y-%m")
    antes = g[~g["ANO_MES"].isin(set(si))]
    g = g[g["ANO_MES"].isin(set(si))]
    nomes = pd.concat([d["cliente"][["COD_CLIENTE", "NOME_CLIENTE"]] for _, d in sorted(si.items())]).dropna().drop_duplicates("COD_CLIENTE", keep="last")
    g = g.merge(nomes, on="COD_CLIENTE", how="left").assign(QTD_SOLICITADA=0.0)
    extra = {"pedidos": len(g), "valor": round(float(g["VALOR_PEDIDO"].sum()), 2), "parciais": int((g["SITUACAO"] == "Fatur. Parcial").sum()),
             "so_carteira": int((g["SITUACAO"] == "Carteira").sum()), "devolucoes": len(devol), "antes_do_1o_export": len(antes),
             "data_max": g["DATA_EMISSAO"].max()}
    return g[PEDIDOS_COLS].sort_values(["DATA_EMISSAO", "PEDIDO"]).reset_index(drop=True), extra


def conferir(si: dict[str, pd.DataFrame]) -> tuple[list[str], pd.DataFrame]:
    """Soma por cliente de cada detalhe (carteira, faturado) contra a coluna do arquivo `cliente`. Devolve os avisos e a lista
    de clientes com diferença (para a qualidade). Diferença não aborta: exports tirados em momentos diferentes divergem."""
    if si.get("_layout") == "novo":                                   # D-73: o cliente é montado dos detalhes: nada a conferir
        return [], pd.DataFrame(columns=["COD_CLIENTE", "CLIENTE", "DETALHE", "CONFERENCIA"])
    tol = float(CFG["validacao"]["tolerancia_reconciliacao"])
    cli = si["cliente"].set_index("COD_CLIENTE")
    avisos, difs = [], []
    for c in CFG["fontes"]["sellin"]["conferir"]:
        if c["detalhe"] in si.get("_sem", []):                    # D-60: detalhe ausente no mês (carteira fora do mês vigente) não se confere
            continue
        det = si[c["detalhe"]].groupby("COD_CLIENTE")[c["coluna"]].sum()
        base = cli[c["contra"]].fillna(0)
        fora = sorted(set(det.index) - set(base.index))
        if fora:
            avisos.append(f"{len(fora)} cliente(s) no arquivo {c['detalhe']} que nao estao no arquivo cliente (ex.: {fora[:5]})")
        j = pd.concat([base, det], axis=1, keys=["CLIENTE", "DETALHE"]).fillna(0)
        d = j[(j["DETALHE"] - j["CLIENTE"]).abs() > tol]
        if len(d):
            avisos.append(f"{c['detalhe']} x cliente: {len(d)} cliente(s) com {c['contra']} diferente (soma da diferenca "
                          f"{(d['DETALHE'] - d['CLIENTE']).sum():,.2f}) — exports em momentos diferentes?")
            difs.append(d.reset_index().rename(columns={"index": "COD_CLIENTE"}).assign(CONFERENCIA=f"{c['detalhe']}.{c['coluna']} x cliente.{c['contra']}"))
    lista = pd.concat(difs, ignore_index=True) if difs else pd.DataFrame(columns=["COD_CLIENTE", "CLIENTE", "DETALHE", "CONFERENCIA"])
    return avisos, lista


def cruzar(si: dict[str, pd.DataFrame], rota: pd.DataFrame, hier: pd.DataFrame | None) -> dict:
    """Chaves do sell-in contra a rota e a hierarquia — só MEDE (nada entra em indicador nesta etapa). Devolve contagens e as
    listas que a qualidade grava: clientes do BI fora da rota, lojas da rota fora do BI, vendedor do BI diferente do da rota."""
    cli = si["cliente"]
    R = set(rota["COD_CLIENTE"])
    fora = cli[~cli["COD_CLIENTE"].isin(R)]
    sem_bi = rota[~rota["COD_CLIENTE"].isin(set(cli["COD_CLIENTE"]))]
    j = rota[["COD_CLIENTE", "COD_VENDEDOR"]].merge(cli[["COD_CLIENTE", "COD_VENDEDOR", "N4_BI"]], on="COD_CLIENTE", suffixes=("_ROTA", "_BI"))
    div = j[j["COD_VENDEDOR_ROTA"].astype("string") != j["COD_VENDEDOR_BI"]]
    if cli["COD_VENDEDOR"].isna().all():                                # D-73: o layout novo não traz o vendedor do BI
        div = div.iloc[0:0]
    vend_fora = sorted(set(cli["COD_VENDEDOR"].dropna()) - set(hier["N4_COD"].astype(str))) if hier is not None else []
    cols = ["COD_CLIENTE", "NOME_CLIENTE", "N4_BI", "ORCADO", "CARTEIRA", "RECEITA"]
    return {"clientes_bi": len(cli), "lojas_rota": len(R), "lojas_rota_no_bi": len(R & set(cli["COD_CLIENTE"])),
            "clientes_bi_fora_da_rota": len(fora), "receita_fora_da_rota": round(float(fora["RECEITA"].sum()), 2),
            "vendedor_diferente": len(div), "vendedores_bi_fora_do_depara": vend_fora,
            "_fora_da_rota": fora[cols], "_rota_sem_bi": sem_bi[["COD_CLIENTE", "COD_VENDEDOR", "EXECUTIVO", "CANAL"]],
            "_vendedor_diferente": div}
