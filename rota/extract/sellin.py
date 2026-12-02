# -*- coding: utf-8 -*-
"""Leitor dos exports de sell-in do BI (`fontes.sellin.pasta`, D-42 · P-16 · D-73).

Dois exports por pedido × categoria × material, com kg e LY, extraídos com o mesmo filtro do BI:

- `Faturado_AAAAMM`   1 linha = pedido × data de faturamento × categoria × material: receita, kg e, em linhas
                      PRÓPRIAS datadas no ano anterior, o LY (faturamento parcial = várias linhas);
- `Carteira_AAAAMMDD` 1 linha = pedido em aberto × categoria × material; a data do nome é a da foto (vale a mais recente).

O `cliente` (1 linha por cliente: receita, kg, LY, carteira) é MONTADO a partir deles; o orçado vem só do arquivo de
metas (D-52) e o vendedor do BI não vem no export.

D-71 (23/11/2026): o sell-in SUBSTITUI os pedidos do Mercanet (`Pedidos_*.csv`
aposentado): `pedidos_entrados` monta o pedido do painel a partir do faturado e da
carteira, pela `Data Pedido`. O número do pedido do BI (`0111…`) não é o do
Mercanet (`1160/5846`).

D-82 (01/12/2026): o layout antigo (3 arquivos: Projeto Rota, Faturado e Carteira com o mês no nome) saiu do código.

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
from ..utils.texto import digitos, texto
from . import cache
from .comum import mapear_colunas

_RE_ANO_MES = re.compile(r"^\d{4}/\d{2}$")


def _arquivos() -> dict:
    """Declaração dos arquivos: {tipo: {padrao, colunas, valores, chave, ...}}."""
    return CFG["fontes"]["sellin"]["arquivos"]


def pasta() -> Path:
    return caminho(CFG["fontes"]["sellin"]["pasta"])


def _tipo(nome: str):
    """D-73: (tipo, match) pelo padrão do nome; (None, None) se não casar."""
    for k, a in _arquivos().items():
        m = re.match(a["padrao"], nome, re.IGNORECASE)
        if m:
            return k, m
    return None, None


def por_mes() -> tuple[dict[str, dict[str, Path]], list[str]]:
    """Arquivos da pasta agrupados por mês: {`AAAA-MM`: {tipo: caminho}}, e os IGNORADOS (fora do padrão). D-73: `Faturado_AAAAMM`
    = o mês do nome; `Carteira_AAAAMMDD` = foto do dia: vale a MAIS RECENTE, no mês dela (as anteriores saem como ignoradas).
    Temporários do Excel (`~$`) ficam fora."""
    p = pasta()
    if not p.exists():
        return {}, []
    out: dict[str, dict[str, Path]] = {}
    ignorados: list[str] = []
    carteiras: list[tuple[str, Path]] = []
    for a in sorted(p.iterdir()):
        if not a.is_file() or a.name.startswith("~$"):
            continue
        tipo, m = _tipo(a.name)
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
    if tipo is None:
        tipo = _tipo(arq.name)[0]
    if tipo is None:
        abortar(f"{arq.name}: arquivo de sell-in nao declarado em fontes.sellin.arquivos.")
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
    for c in ("CATEGORIA", "MATERIAL"):
        if c in df:
            df[c] = texto(df[c])

    obrig = [c for c in ("COD_CLIENTE", "PEDIDO", "DATA_PEDIDO", "DATA_FATURAMENTO") if c in df]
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
    """Sell-in por mês: {`AAAA-MM`: {cliente, carteira, faturado, faturado_ly}}: o mês vem do nome (`Faturado_AAAAMM`) e tem de
    ser o do conteúdo. `faturado` é exigido em todo mês; `carteira` só existe no mês da foto — sem ela, vazia (o detalhe `_sem`
    marca o mês). None = nenhum arquivo e fonte não obrigatória."""
    cfg = CFG["fontes"]["sellin"]
    meses, ignorados = por_mes()
    if ignorados:
        log(f"sell-in: {len(ignorados)} arquivo(s) fora do padrao IGNORADO(S): {ignorados}", "aviso")
    if not meses:
        msg = f"sell-in: nenhum arquivo Faturado_AAAAMM / Carteira_AAAAMMDD em {pasta()} — sell-in fora desta execucao."
        if cfg.get("obrigatorio"):
            abortar(msg)
        log(msg, "aviso")
        return None
    out: dict[str, dict[str, pd.DataFrame]] = {}
    for mes, arqs in meses.items():
        decl = _arquivos()
        exigidos = [k for k, a in decl.items() if not a.get("so_mes_vigente")]
        faltam = [decl[k].get("arquivo") or decl[k].get("padrao") for k in exigidos if k not in arqs]
        if faltam:
            abortar(f"sell-in {mes}: falta(m) {faltam} com o sufixo _{mes.replace('-', '')} (cada mes precisa de {exigidos}).")
        dados, _ = _carregar_pasta(mes, arqs, forcar)
        for k in ("faturado",):                                         # a carteira pode trazer pedido de mes anterior: nao entra na conferencia
            ms = sorted(dados[k]["ANO_MES"].dropna().unique()) if k in dados else []
            if ms and ms != [mes]:
                abortar(f"sell-in: '{arqs[k].name}' tem dados do(s) mes(es) {ms}; o mes do nome (_{mes.replace('-', '')}) tem de ser o mes do conteudo.")
        for k in _arquivos():
            if k not in dados:
                dados[k] = _vazio(k)
                log(f"sell-in {mes}: sem arquivo de {k} — {k} vazio neste mes (D-60: so o mes vigente tem carteira)")
        dados["_sem"] = [k for k in _arquivos() if k not in arqs]
        out[mes] = _montar(mes, dados, arqs)
    return out


def _montar(mes: str, dados: dict, arqs: dict[str, Path]) -> dict:
    """D-73: separa o LY (linhas próprias do faturado, datadas no ano anterior) e MONTA o `cliente` (1 linha por cliente: receita,
    kg, LY, kg LY, carteira, kg da carteira), sem orçado (vem das metas) e sem vendedor (o export não traz)."""
    f = dados["faturado"]
    tem_atual = f["RECEITA"].notna() | f["PESO"].notna()
    tem_ly = f["RECEITA_LY"].notna() | f["PESO_LY"].notna()
    duplas = f[tem_atual & tem_ly]
    if len(duplas):
        abortar(f"{arqs['faturado'].name}: {len(duplas)} linha(s) com receita do mes E LY na mesma linha — o export traz o LY em "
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
    cli["NOME_CLIENTE"] = pd.Series(pd.NA, index=cli.index, dtype="string")   # o export não traz o nome (vem do cadastro, D-51)
    cli["ARQUIVO_ORIGEM"] = arqs["faturado"].name
    dados.update({"faturado": fat.reset_index(drop=True), "faturado_ly": ly.reset_index(drop=True), "carteira": cart, "cliente": cli})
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


def cruzar(si: dict[str, pd.DataFrame], rota: pd.DataFrame) -> dict:
    """Clientes do sell-in contra a rota — só MEDE. Devolve contagens e as listas que a qualidade grava: clientes do BI fora da
    rota e lojas da rota fora do BI."""
    cli = si["cliente"]
    R = set(rota["COD_CLIENTE"])
    fora = cli[~cli["COD_CLIENTE"].isin(R)]
    sem_bi = rota[~rota["COD_CLIENTE"].isin(set(cli["COD_CLIENTE"]))]
    cols = ["COD_CLIENTE", "CARTEIRA", "RECEITA"]
    return {"clientes_bi": len(cli), "lojas_rota": len(R), "lojas_rota_no_bi": len(R & set(cli["COD_CLIENTE"])),
            "clientes_bi_fora_da_rota": len(fora), "receita_fora_da_rota": round(float(fora["RECEITA"].sum()), 2),
            "_fora_da_rota": fora[cols], "_rota_sem_bi": sem_bi[["COD_CLIENTE", "COD_VENDEDOR", "EXECUTIVO", "CANAL"]]}
