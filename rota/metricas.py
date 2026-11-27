# -*- coding: utf-8 -*-
"""Indicadores do Painel de Rota. Catálogo com a definição de cada um: docs/07_CATALOGO_METRICAS.md.

Tudo parte da LOJA_MES (1 linha = 1 loja na rota do mês), que já responde, para
o DIA DA ROTA de cada loja: foi visitada? teve pedido na janela? As visões de
dia, semana e mês são só escolhas de QUAIS dias de rota entram (`kpis`).

`kpis` é a única função que soma — o pipeline, os testes, a reconciliação com o
protótipo 2 e (na Fase 3) o painel chamam a mesma conta.
"""
from __future__ import annotations

import pandas as pd

from .utils.config import CFG

STATUS = {3: "visita + pedido", 2: "so visita", 1: "so pedido", 0: "sem contato"}


def loja_mes(m: dict[str, pd.DataFrame]) -> pd.DataFrame:
    fr, fv, fp = m["FATO_ROTA_PLANEJADA"], m["FATO_VISITA"], m["FATO_PEDIDO"]
    v = fv[fv["NA_ROTA"] & fv["CONTA_COMO_VISITA"]]
    ch = ["ANO_MES", "COD_CLIENTE"]

    no_dia = v[v["NO_DIA_DA_ROTA"]].groupby(ch).agg(MINUTOS_EM_LOJA=("MINUTOS_EM_LOJA", "max"), N_CHECKINS=("N_CHECKINS", "sum")).reset_index()
    no_dia["VISITA_NO_DIA"] = True
    no_mes = v.groupby(ch).agg(DIAS_VISITADOS=("DATA", "nunique"), PRIMEIRA_VISITA=("DATA", "min"), ULTIMA_VISITA=("DATA", "max")).reset_index()
    fora = v[~v["NO_DIA_DA_ROTA"]].groupby(ch).agg(DIAS_FORA_DO_ROTEIRO=("DATA", "nunique")).reset_index()

    p = fp[fp["NA_ROTA"] & fp["VALIDO"]]
    jan = p[p["NA_JANELA_DA_ROTA"]].groupby(ch).agg(PEDIDOS_JANELA=("PEDIDO", "size"), VALOR_JANELA=("VALOR", "sum"), QTD_JANELA=("QTD_SOLICITADA", "sum")).reset_index()
    mes = p.groupby(ch).agg(PEDIDOS_MES=("PEDIDO", "size"), VALOR_MES=("VALOR", "sum"), QTD_MES=("QTD_SOLICITADA", "sum")).reset_index()

    L = fr[["ANO_MES", "COD_CLIENTE", "COD_VENDEDOR", "EXECUTIVO", "SUPERVISOR", "N3_COD", "N2_COD", "N1_COD", "CANAL", "CONTROLA_VISITA",
            "DATA_ROTA", "CIDADE", "NET_SALES_26", "FREQ_26"]].copy()
    # D-54: a semana planejada da loja = a semana do calendário (`calendario.semana`) que contém a data da rota
    sem = m["DIM_CALENDARIO"][["DATA", "SEMANA_INICIO", "SEMANA_FIM"]].rename(columns={"DATA": "DATA_ROTA"})
    L = L.merge(sem, on="DATA_ROTA", how="left")
    for t in (no_dia, no_mes, fora, jan, mes):
        L = L.merge(t, on=ch, how="left")
    L["VISITA_NO_DIA"] = L["VISITA_NO_DIA"].fillna(False).astype(bool) & L["CONTROLA_VISITA"]
    for c in ("N_CHECKINS", "DIAS_VISITADOS", "DIAS_FORA_DO_ROTEIRO", "PEDIDOS_JANELA", "PEDIDOS_MES"):
        L[c] = L[c].fillna(0).astype(int)
    for c in ("VALOR_JANELA", "QTD_JANELA", "VALOR_MES", "QTD_MES"):
        L[c] = L[c].fillna(0.0)
    L["PEDIDO_NA_JANELA"] = L["PEDIDOS_JANELA"] > 0
    L["STATUS"] = (L["VISITA_NO_DIA"].astype(int) * 2 + L["PEDIDO_NA_JANELA"].astype(int)).astype(int)
    return L.merge(m["DIM_CLIENTE"][["COD_CLIENTE", "NOME_CLIENTE"]], on="COD_CLIENTE", how="left")


def kpis(L: pd.DataFrame, fv: pd.DataFrame, fp: pd.DataFrame, dias, por: str | None = None, criterio: str | None = None) -> pd.DataFrame:
    """Indicadores das lojas cuja DATA DE ROTA cai em `dias` (um dia, a semana até o dia, o mês até o dia).
    `por` = coluna de agrupamento (COD_VENDEDOR, N3_COD…); None devolve uma linha só, com o total.

    D-54 · VISITADAS_NA_SEMANA = lojas com visita em qualquer dia da SEMANA PLANEJADA (a semana da data da rota), até o último
    dia do período; FORA_DA_SEMANA = lojas visitadas no período num dia fora da semana planejada delas (cada loja conta 1 vez).
    D-67 · FORA_ANTES_DA_SEMANA (antecipada) e FORA_DEPOIS_DA_SEMANA (atrasada) = as duas partes do fora da semana.
    D-76 · situação ÚNICA de cada loja do roteiro (presencial), que soma o ROTEIRO: visita na semana planejada até o fim do período
    -> VISITADAS_NA_SEMANA (prevalece); senão o 1º check-in do mês até o fim do período decide: antes do início da semana planejada
    -> ANTECIPADAS_ROTEIRO, depois do fim -> FORA_DEPOIS_DA_SEMANA (atrasada); nenhum check-in -> SEM_ATENDIMENTO.
    ANTECIPADAS_FUTURAS = lojas com rota DEPOIS do período visitadas no período antes da semana planejada delas (não são roteiro);
    FORA_ANTES_DA_SEMANA = ANTECIPADAS_ROTEIRO + ANTECIPADAS_FUTURAS (o total que o painel mostra). FORA_DA_SEMANA segue como na D-54.

    `criterio` (padrão: `regras.pedido.criterio`, D-25) decide o que é "com pedido" e "contato":
      mes    -> a loja tem pedido válido NO MÊS até o último dia do período; "visitada" (visita + pedido, sem contato) = visita
                na semana planejada até essa data (D-54). VISITADAS_ATE_A_DATA segue = qualquer dia do mês (aderência D-03, só log);
      janela -> regra do protótipo 2: pedido no dia da rota ou até N dias corridos depois; "visitada" = no dia da rota."""
    criterio = criterio or CFG["regras"]["pedido"]["criterio"]
    dias = pd.DatetimeIndex(pd.to_datetime(list(dias)))
    ate = dias.max()
    L = L.assign(_G="TOTAL") if por is None else L.rename(columns={por: "_G"})
    P = L[L["DATA_ROTA"].isin(dias)].copy()
    # D-54: visitas de lojas da rota com a semana planejada da loja ao lado
    vs = fv[fv["NA_ROTA"] & fv["CONTA_COMO_VISITA"]][["ANO_MES", "COD_CLIENTE", "DATA"]].merge(
        L[["ANO_MES", "COD_CLIENTE", "SEMANA_INICIO", "SEMANA_FIM", "_G", "CONTROLA_VISITA"]], on=["ANO_MES", "COD_CLIENTE"])
    vs["_NA_SEMANA"] = (vs["DATA"] >= vs["SEMANA_INICIO"]) & (vs["DATA"] <= vs["SEMANA_FIM"])
    na_sem = vs[vs["_NA_SEMANA"] & (vs["DATA"] <= ate)][["ANO_MES", "COD_CLIENTE"]].drop_duplicates().assign(_VSEM=True)
    P = P.merge(na_sem, on=["ANO_MES", "COD_CLIENTE"], how="left")
    P["_VSEM"] = P["_VSEM"].fillna(False).astype(bool) & P["CONTROLA_VISITA"]

    if criterio == "mes":
        ped = fp[fp["NA_ROTA"] & fp["VALIDO"] & (fp["DATA_EMISSAO"] <= ate) & (fp["ANO_MES"] == ate.strftime("%Y-%m"))]
        ped = ped.groupby(["ANO_MES", "COD_CLIENTE"]).agg(_VAL=("VALOR", "sum"), _QTD=("QTD_SOLICITADA", "sum")).reset_index()
        P = P.merge(ped, on=["ANO_MES", "COD_CLIENTE"], how="left")
        P["_PED"] = P["_VAL"].notna()
        P["_VIS"] = (P["PRIMEIRA_VISITA"] <= ate) & P["CONTROLA_VISITA"]
    elif criterio == "janela":
        P["_PED"], P["_VAL"], P["_QTD"], P["_VIS"] = P["PEDIDO_NA_JANELA"], P["VALOR_JANELA"], P["QTD_JANELA"], P["VISITA_NO_DIA"]
    else:
        raise ValueError(f"regras.pedido.criterio invalido: {criterio!r} (use 'mes' ou 'janela')")
    P[["_VAL", "_QTD"]] = P[["_VAL", "_QTD"]].fillna(0.0)
    contato = P["_VSEM"] if criterio == "mes" else P["_VIS"]
    P["_VP"], P["_NADA"] = contato & P["_PED"], ~contato & ~P["_PED"]
    pres, tel = P[P["CONTROLA_VISITA"]], P[~P["CONTROLA_VISITA"]]

    k = pres.groupby("_G").agg(ROTEIRO=("COD_CLIENTE", "size"), VISITADAS_NO_DIA=("VISITA_NO_DIA", "sum"), VISITADAS_ATE_A_DATA=("_VIS", "sum"),
                               VISITADAS_NA_SEMANA=("_VSEM", "sum"),
                               COM_PEDIDO=("_PED", "sum"), VISITA_E_PEDIDO=("_VP", "sum"), SEM_CONTATO=("_NADA", "sum"),
                               VALOR_PEDIDOS=("_VAL", "sum"), QTD_SOLICITADA=("_QTD", "sum"))
    kt = tel.groupby("_G").agg(TEL_ROTEIRO=("COD_CLIENTE", "size"), TEL_COM_PEDIDO=("_PED", "sum"),
                               TEL_VALOR_PEDIDOS=("_VAL", "sum"), TEL_QTD_SOLICITADA=("_QTD", "sum"))
    # fora do roteiro: loja (com controle de visita) visitada, dentro do período, num dia que NÃO é o da rota dela — conta 1 vez
    v = fv[fv["NA_ROTA"] & fv["CONTA_COMO_VISITA"] & ~fv["NO_DIA_DA_ROTA"] & fv["DATA"].isin(dias)]
    donos = L[L["CONTROLA_VISITA"]][["ANO_MES", "COD_CLIENTE", "_G"]]
    kf = v[["ANO_MES", "COD_CLIENTE"]].drop_duplicates().merge(donos, on=["ANO_MES", "COD_CLIENTE"]).groupby("_G").size().rename("FORA_DO_ROTEIRO")
    # D-54 · fora da semana: loja (com controle de visita) visitada, dentro do período, num dia fora da semana planejada dela
    fs = vs[~vs["_NA_SEMANA"] & vs["CONTROLA_VISITA"] & vs["DATA"].isin(dias)]
    ks = fs[["ANO_MES", "COD_CLIENTE", "_G"]].drop_duplicates().groupby("_G").size().rename("FORA_DA_SEMANA")
    # D-76 (revê a D-67) · cada loja do roteiro numa situação só. Visita na semana prevalece; sem ela, o 1º check-in do mês até o fim
    # do período decide entre antecipada e atrasada; sem check-in nenhum = sem atendimento. Soma: ROTEIRO = VISITADAS_NA_SEMANA +
    # ANTECIPADAS_ROTEIRO + FORA_DEPOIS_DA_SEMANA + SEM_ATENDIMENTO (conferido no pipeline e no painel)
    prim = vs[vs["DATA"] <= ate].groupby(["ANO_MES", "COD_CLIENTE"])["DATA"].min().rename("_PRIM").reset_index()
    R = pres.merge(prim, on=["ANO_MES", "COD_CLIENTE"], how="left")
    R["_ANT"] = ~R["_VSEM"] & R["_PRIM"].notna() & (R["_PRIM"] < R["SEMANA_INICIO"])
    R["_ATR"] = ~R["_VSEM"] & R["_PRIM"].notna() & (R["_PRIM"] > R["SEMANA_FIM"])
    R["_SAT"] = R["_PRIM"].isna()
    kr = R.groupby("_G").agg(ANTECIPADAS_ROTEIRO=("_ANT", "sum"), FORA_DEPOIS_DA_SEMANA=("_ATR", "sum"), SEM_ATENDIMENTO=("_SAT", "sum"))
    # antecipadas de semanas que ainda não venceram: loja com rota DEPOIS do período (no mês do período), visitada no período antes
    # da semana planejada dela. Conta no total de antecipadas, mas não é roteiro (some sozinha quando o mês fecha)
    fut = vs[vs["CONTROLA_VISITA"] & vs["DATA"].isin(dias) & (vs["DATA"] < vs["SEMANA_INICIO"]) & (vs["ANO_MES"] == ate.strftime("%Y-%m"))]
    fut = fut.merge(L[["ANO_MES", "COD_CLIENTE", "DATA_ROTA"]], on=["ANO_MES", "COD_CLIENTE"])
    kfu = fut[fut["DATA_ROTA"] > ate][["ANO_MES", "COD_CLIENTE", "_G"]].drop_duplicates().groupby("_G").size().rename("ANTECIPADAS_FUTURAS")

    out = pd.concat([k, kt, kf, ks, kr, kfu], axis=1).fillna(0)
    for c in out.columns:
        if "VALOR" not in c and "QTD" not in c:
            out[c] = out[c].astype(int)
    out["FORA_ANTES_DA_SEMANA"] = out["ANTECIPADAS_ROTEIRO"] + out["ANTECIPADAS_FUTURAS"]     # D-76: o total de antecipadas do painel
    out["NAO_ATENDIDAS"] = out["ROTEIRO"] - out["VISITADAS_NO_DIA"]
    out["TOTAL_VISITADAS"] = out["VISITADAS_NO_DIA"] + out["FORA_DO_ROTEIRO"]
    out["PCT_VISITA_NO_DIA"] = (100 * out["VISITADAS_NO_DIA"] / out["ROTEIRO"]).where(out["ROTEIRO"] > 0)
    out["PCT_VISITA_NA_SEMANA"] = (100 * out["VISITADAS_NA_SEMANA"] / out["ROTEIRO"]).where(out["ROTEIRO"] > 0)
    out["PCT_ADERENCIA"] = (100 * out["VISITADAS_ATE_A_DATA"] / out["ROTEIRO"]).where(out["ROTEIRO"] > 0)
    out["PCT_POSITIVACAO"] = (100 * out["COM_PEDIDO"] / out["ROTEIRO"]).where(out["ROTEIRO"] > 0)
    return out.rename_axis(por or "GRUPO").reset_index()


def aderencia_mes(L: pd.DataFrame, fv: pd.DataFrame, ate, por: str | None = None) -> pd.DataFrame:
    """D-03 · Aderência no mês: das lojas com roteiro JÁ VENCIDO até `ate`, quantas
    receberam ao menos uma visita no mês (em qualquer dia, até `ate`)."""
    ate = pd.Timestamp(ate)
    mes = ate.strftime("%Y-%m")
    L = L.assign(_G="TOTAL") if por is None else L.rename(columns={por: "_G"})
    venc = L[(L["ANO_MES"] == mes) & L["CONTROLA_VISITA"] & (L["DATA_ROTA"] <= ate)]
    vis = fv[(fv["ANO_MES"] == mes) & fv["NA_ROTA"] & fv["CONTA_COMO_VISITA"] & (fv["DATA"] <= ate)]["COD_CLIENTE"].unique()
    venc = venc.assign(_V=venc["COD_CLIENTE"].isin(vis))
    out = venc.groupby("_G").agg(ROTEIRO_VENCIDO=("COD_CLIENTE", "size"), VISITADAS_NO_MES=("_V", "sum")).astype(int)
    out["PCT_ADERENCIA_MES"] = (100 * out["VISITADAS_NO_MES"] / out["ROTEIRO_VENCIDO"]).where(out["ROTEIRO_VENCIDO"] > 0)
    return out.rename_axis(por or "GRUPO").reset_index()


def jornada(fv: pd.DataFrame, dias) -> pd.DataFrame:
    """Jornada somável de um período, por vendedor (pelo LOGIN): nº de visitas com par e soma dos minutos."""
    v = fv[fv["CONTA_COMO_VISITA"] & fv["COD_VENDEDOR_LOGIN"].notna() & fv["DATA"].isin(pd.to_datetime(list(dias)))]
    return v.groupby("COD_VENDEDOR_LOGIN").agg(VISITAS_COM_PAR=("MINUTOS_EM_LOJA", "count"), MINUTOS_SOMA=("MINUTOS_EM_LOJA", "sum")).reset_index().rename(
        columns={"COD_VENDEDOR_LOGIN": "COD_VENDEDOR"})


def jornada_dia(fv: pd.DataFrame) -> pd.DataFrame:
    """Horários do dia por vendedor (pelo LOGIN de quem fez o check-in): 1ª entrada,
    última saída e tempo médio em loja das visitas com par."""
    v = fv[fv["CONTA_COMO_VISITA"] & fv["COD_VENDEDOR_LOGIN"].notna()]
    return v.groupby(["DATA", "COD_VENDEDOR_LOGIN"]).agg(
        VISITAS=("COD_CLIENTE", "nunique"), PRIMEIRA_ENTRADA=("PRIMEIRO_CHECKIN", "min"), ULTIMA_SAIDA=("ULTIMO_CHECKOUT", "max"),
        VISITAS_COM_PAR=("MINUTOS_EM_LOJA", "count"), TEMPO_MEDIO_LOJA_MIN=("MINUTOS_EM_LOJA", "mean")).reset_index().rename(columns={"COD_VENDEDOR_LOGIN": "COD_VENDEDOR"})


def diario_vendedor(L: pd.DataFrame, fv: pd.DataFrame, fp: pd.DataFrame) -> pd.DataFrame:
    """1 linha = dia de rota × vendedor: os KPIs do dia + a jornada. É a tabela que
    alimenta tabela e gráfico do painel na visão 'dia'."""
    partes = []
    for d in sorted(L["DATA_ROTA"].unique()):
        k = kpis(L, fv, fp, [d], por="COD_VENDEDOR")
        k.insert(0, "DATA", d)
        partes.append(k)
    out = pd.concat(partes, ignore_index=True)
    return out.merge(jornada_dia(fv), on=["DATA", "COD_VENDEDOR"], how="left")


SELLIN_COLS = ["LOJAS_SI", "ORCADO_SI", "META_SI", "FATURADO_SI", "CARTEIRA_SI", "LOJAS_FATURADAS_SI", "LY_SI",
               "POSITIVADAS_SI", "LOJAS_LY_SI", "META_POSITIVACAO_SI",                                   # D-71: positivação da base ativa
               "FATURADO_FOTO_SI", "LOJAS_FATURADAS_FOTO_SI",                                            # D-71: faturado da foto da carteira
               "PESO_SI", "PESO_FOTO_SI", "PESO_CARTEIRA_SI", "ORCADO_KG_SI", "META_KG_SI"]              # P-21: volume (kg) e meta de kg


def sellin(L: pd.DataFrame, si: dict | None, dias, meta_pct: float, com_carteira: bool, por: str = "COD_VENDEDOR") -> pd.DataFrame:
    """D-44 · Sell-in do BI, SÓ das lojas da rota (a loja é do vendedor da rota), num período (`dias`):
    orçado do mês, meta do período (= orçado × `meta_pct`/100), faturado no período (data de faturamento, com as devoluções
    como o BI traz), carteira em aberto HOJE (só quando `com_carteira`) e lojas com faturado líquido > 0 no período.
    D-56: LY_SI = `Receita Líquida LY` do export de cliente do BI = o MÊS INTEIRO do ano anterior (não há LY por dia); o painel
    só o mostra no período Mês."""
    donos = L[["COD_CLIENTE", por]].drop_duplicates("COD_CLIENTE")
    base = donos.groupby(por).size().rename("LOJAS_SI").to_frame()
    if si is None:
        return base.assign(**{c: 0.0 for c in SELLIN_COLS[1:]}).rename_axis(por).reset_index()
    dias = pd.to_datetime(list(dias))
    # D-52: o orçado vem do arquivo de metas compartilhado ("meta", posto pelo pipeline) quando o mês está nele; senão, do BI
    orc = si["meta"] if "meta" in si else si["cliente"]
    cli = orc[["COD_CLIENTE", "ORCADO"] + (["ORCADO_KG"] if "ORCADO_KG" in orc else [])].merge(donos, on="COD_CLIENTE")   # a loja é do vendedor da ROTA
    tem_kg = "PESO" in si["faturado"]                                                           # P-21: kg só no layout novo (D-73)
    fat = si["faturado"].loc[si["faturado"]["DATA_FATURAMENTO"].isin(dias), ["COD_CLIENTE", "RECEITA"] + (["PESO"] if tem_kg else [])].merge(donos, on="COD_CLIENTE")
    por_loja = fat.groupby([por, "COD_CLIENTE"])["RECEITA"].sum()
    out = base.join(cli.groupby(por)["ORCADO"].sum().rename("ORCADO_SI"))
    out["META_SI"] = out["ORCADO_SI"] * float(meta_pct) / 100
    # P-21 · volume: meta de kg do mês (arquivo de metas) e a do período pelo mesmo ritmo dos pesos da meta em R$
    out = out.join(cli.groupby(por)["ORCADO_KG"].sum().rename("ORCADO_KG_SI") if "ORCADO_KG" in cli else pd.Series(dtype=float, name="ORCADO_KG_SI"))
    out["META_KG_SI"] = out["ORCADO_KG_SI"].fillna(0.0) * float(meta_pct) / 100
    out = out.join(fat.groupby(por)["PESO"].sum().rename("PESO_SI") if tem_kg else pd.Series(dtype=float, name="PESO_SI"))
    out = out.join(fat.groupby(por)["RECEITA"].sum().rename("FATURADO_SI"))
    out = out.join(si["carteira"][["COD_CLIENTE", "CARTEIRA"]].merge(donos, on="COD_CLIENTE").groupby(por)["CARTEIRA"].sum().rename("CARTEIRA_SI") if com_carteira
                   else pd.Series(dtype=float, name="CARTEIRA_SI"))
    out = out.join((por_loja > 0).groupby(level=0).sum().rename("LOJAS_FATURADAS_SI"))
    # D-71 · com a carteira (só no Mês): a carteira é a FOTO do export, então o faturado que vai com ela é o do mês INTEIRO até o
    # export (FATURADO_FOTO_SI), não só até o dia de rota — senão o pedido faturado entre o último dia de rota e o export some
    # das duas. Positivada = faturado > 0 OU carteira > 0 nessa foto; sem a carteira, faturado > 0 no período.
    pos = set(por_loja[por_loja > 0].index.get_level_values("COD_CLIENTE"))
    if com_carteira:
        foto = si["faturado"][["COD_CLIENTE", "RECEITA"]].merge(donos, on="COD_CLIENTE")
        foto_loja = foto.groupby("COD_CLIENTE")["RECEITA"].sum()
        out = out.join(foto.groupby(por)["RECEITA"].sum().rename("FATURADO_FOTO_SI"))
        if tem_kg:                                                                             # P-21: kg da mesma foto e da carteira
            out = out.join(si["faturado"][["COD_CLIENTE", "PESO"]].merge(donos, on="COD_CLIENTE").groupby(por)["PESO"].sum().rename("PESO_FOTO_SI"))
        if "PESO_CARTEIRA" in si["carteira"]:
            out = out.join(si["carteira"][["COD_CLIENTE", "PESO_CARTEIRA"]].merge(donos, on="COD_CLIENTE").groupby(por)["PESO_CARTEIRA"].sum().rename("PESO_CARTEIRA_SI"))
        fat_foto = set(foto_loja[foto_loja > 0].index)
        out = out.join(donos[donos["COD_CLIENTE"].isin(fat_foto)].groupby(por).size().rename("LOJAS_FATURADAS_FOTO_SI"))
        c = si["carteira"].groupby("COD_CLIENTE")["CARTEIRA"].sum()
        pos = fat_foto | set(c[c > 0].index)
    else:
        out["FATURADO_FOTO_SI"], out["LOJAS_FATURADAS_FOTO_SI"] = 0.0, 0
    for c in ("PESO_FOTO_SI", "PESO_CARTEIRA_SI"):
        if c not in out:
            out[c] = 0.0
    out = out.join(donos[donos["COD_CLIENTE"].isin(pos)].groupby(por).size().rename("POSITIVADAS_SI"))
    if "RECEITA_LY" in si["cliente"]:
        ly = si["cliente"][["COD_CLIENTE", "RECEITA_LY"]].merge(donos, on="COD_CLIENTE")
        out = out.join(ly.groupby(por)["RECEITA_LY"].sum().rename("LY_SI"))
        # D-71 · base do ano anterior = lojas da rota com faturado (LY, mês inteiro) > 0; meta = × (1 + crescimento)
        ly_loja = ly.groupby([por, "COD_CLIENTE"])["RECEITA_LY"].sum()
        out = out.join((ly_loja > 0).groupby(level=0).sum().rename("LOJAS_LY_SI"))
    else:
        out["LY_SI"], out["LOJAS_LY_SI"] = 0.0, 0
    out = out.fillna(0.0)
    out["META_POSITIVACAO_SI"] = out["LOJAS_LY_SI"] * (1 + float(CFG["painel"]["positivacao"]["crescimento_pct"]) / 100)
    return out[SELLIN_COLS].rename_axis(por).reset_index()
