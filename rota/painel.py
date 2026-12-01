# -*- coding: utf-8 -*-
"""Dados de cada painel (uma visão da hierarquia), prontos para o template.

Regra de ouro: o navegador NÃO calcula indicador. Para cada dia de rota e cada
escopo (dia · semana até o dia · mês até o dia) os números saem de
`metricas.kpis`, por vendedor; o JavaScript só soma vendedores (por supervisor
e no total) e divide. A lista de lojas leva o mínimo para o status do dia:
quando foi visitada e quando pediu.

`preparar` faz a conta UMA vez, para todos os vendedores; `montar` só RECORTA
para a visão. Recorte físico (D-05): no arquivo de uma visão só existem lojas,
vendedores e supervisores dela — `validar` confere, e `conferir_niveis` prova que
os painéis dos supervisores somam o do gerente e os dos gerentes somam o do head.
"""
from __future__ import annotations

import pandas as pd

from . import metricas
from .transform import calendario
from .utils.config import CFG

# D-71: COM_PEDIDO, VISITA_E_PEDIDO, SEM_CONTATO e TEL_* agora contam o pedido do BI (faturado + carteira pela Data Pedido)
COLS = ["ROTEIRO", "VISITADAS_NA_SEMANA", "FORA_DA_SEMANA", "COM_PEDIDO", "VISITA_E_PEDIDO", "SEM_CONTATO",     # D-54: visita na semana planejada
        "FORA_ANTES_DA_SEMANA", "FORA_DEPOIS_DA_SEMANA",                                                             # D-67: antecipada x atrasada
        "ANTECIPADAS_ROTEIRO", "ANTECIPADAS_FUTURAS", "SEM_ATENDIMENTO",                                             # D-76: situação única
        "VALOR_PEDIDOS", "TEL_ROTEIRO", "TEL_COM_PEDIDO", "TEL_VALOR_PEDIDOS", "VISITAS_COM_PAR", "MINUTOS_SOMA",      # D-35: valor no painel; quantidade fora
        *metricas.SELLIN_COLS]                                                                                        # D-44: sell-in do BI, lojas da rota
_DECIMAIS = {"VALOR_PEDIDOS", "TEL_VALOR_PEDIDOS", "MINUTOS_SOMA", "ORCADO_SI", "META_SI", "FATURADO_SI", "CARTEIRA_SI", "LY_SI", "META_POSITIVACAO_SI", "FATURADO_FOTO_SI",
             "PESO_SI", "PESO_FOTO_SI", "PESO_CARTEIRA_SI", "ORCADO_KG_SI", "META_KG_SI"}                       # P-21: kg
_SOMAVEIS = [c for c in COLS if c not in _DECIMAIS]
_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


class PainelInvalido(Exception):
    """A visão não passou na validação: o arquivo dela não é gerado (as outras seguem)."""


def _hhmm(ts) -> str | None:
    return None if pd.isna(ts) else f"{ts:%H:%M}"


def _pesos_do_dia(pesos: dict | None, semana) -> tuple[float, float]:
    """(peso da semana do dia, soma dos pesos até ela, inclusive — a semana em andamento conta inteira, D-44)."""
    if not pesos or pd.isna(semana):
        return 0.0, 0.0
    nomes = [str(f["nome"]) for f in calendario.faixas() if str(f["nome"]) in pesos]     # D-79: mês com menos semanas
    return pesos[semana], sum(pesos[n] for n in nomes[:nomes.index(semana) + 1])


def _fim_do_periodo(d: pd.Timestamp, dias_rota: pd.DataFrame, ate: pd.Timestamp) -> pd.Timestamp:
    """D-66: semana e mês vão até o dia selecionado; o ÚLTIMO dia de rota leva o que vem depois dele até o fim dos dados
    (faturado de 31/10/2026, sábado, com a última rota em 30/10). D-71/P-22: o dia de rota MAIS RECENTE com dados (o último
    <= `ate`) também vai até `ate` (rota em 19/11 e dados até 22/11: o mês pega o faturado e os check-ins de 20 a 22/11).
    O escopo "dia" não muda; a semana para no fim da faixa do dia (`_fim_da_semana`)."""
    passados = dias_rota.loc[dias_rota["DATA"] <= ate, "DATA"]
    estende = d == dias_rota["DATA"].iloc[-1] or (len(passados) and d == passados.iloc[-1])
    return max(d, ate) if estende else d


def _fim_da_semana(d: pd.Timestamp, fim: pd.Timestamp, sem_fim: pd.Timestamp) -> pd.Timestamp:
    """P-22: a semana (e as faixas que terminam nela) não passa do fim da faixa do dia — dados até a segunda seguinte não entram
    na semana anterior. No último dia do mês a faixa vai ao fim do mês: a D-66 não muda."""
    return max(d, min(fim, sem_fim)) if not pd.isna(sem_fim) else fim


def preparar(m: dict[str, pd.DataFrame], lojas: pd.DataFrame, ate: pd.Timestamp, si: dict | None = None) -> dict:
    """Tudo o que não depende da visão: dias de rota do mês, indicadores por vendedor × dia × escopo, jornada e, por loja,
    as visitas, os pedidos e o faturado (sell-in) do mês."""
    fv, fp, cal = m["FATO_VISITA"], m["FATO_PEDIDO"], m["DIM_CALENDARIO"]
    mes = ate.strftime("%Y-%m")
    L = lojas[lojas["ANO_MES"] == mes]
    fv, fp = fv[fv["ANO_MES"] == mes], fp[fp["ANO_MES"] == mes]
    c_mes = cal[cal["ANO_MES"] == mes]
    dias_rota = c_mes[c_mes["DIA_DE_ROTA"]].reset_index(drop=True)
    ini_mes = c_mes["DATA"].min()

    pesos = calendario.pesos(mes) if si is not None else None
    semanas = calendario.nomes_mes(mes) if calendario.com_faixas() else []          # D-79: dez/26 = S1..S3
    # D-60: o 1º dia de cada semana vem das faixas DO MÊS (na semana do Gui elas mudam de um mês para o outro)
    ini_semana = {f["nome"]: ini_mes.replace(day=f["de"]) for f in calendario.faixas_mes(mes)} if calendario.com_faixas() else {}
    agg = {"dia": [], "sem": [], "mes": [], "fx": []}

    def calcular(dias, meta_pct, cart):
        k = (metricas.kpis(L, fv, fp, dias, por="COD_VENDEDOR").merge(metricas.jornada(fv, dias), on="COD_VENDEDOR", how="outer")
             .merge(metricas.sellin(L, si, dias, meta_pct, cart), on="COD_VENDEDOR", how="outer"))
        return k.set_index("COD_VENDEDOR")[COLS].fillna(0)

    for d, ini_sem, sem, sem_fim in zip(dias_rota["DATA"], dias_rota["SEMANA_INICIO"], dias_rota["SEMANA_NOME"], dias_rota["SEMANA_FIM"]):
        p_sem, p_acum = _pesos_do_dia(pesos, sem)
        fim = _fim_do_periodo(d, dias_rota, ate)
        fim_sem = _fim_da_semana(d, fim, sem_fim)
        escopos = {"dia": ([d], 0.0, False), "sem": (pd.date_range(max(ini_sem, ini_mes), fim_sem), p_sem, False),
                   "mes": (pd.date_range(ini_mes, fim), p_acum, True)}                   # carteira = a de hoje: só no mês
        for e, (dias, meta_pct, cart) in escopos.items():
            agg[e].append(calcular(dias, meta_pct, cart))
        # faixas de semanas contíguas terminando na semana do dia (D-47 ajuste): S1–S2, S2–S3... A que começa na própria semana é o
        # escopo "sem"; a que começa na S1 e termina na última semana é o "mes" (fica repetida de propósito: leitura uniforme na tela)
        fx = {}
        if not pd.isna(sem) and sem in semanas:
            k_sem = semanas.index(sem)
            for a in range(k_sem):
                dias = pd.date_range(ini_semana[semanas[a]], fim_sem)
                meta = sum(pesos[n] for n in semanas[a:k_sem + 1]) if pesos else 0.0
                fx[semanas[a]] = calcular(dias, meta, False)
        agg["fx"].append(fx)

    vis = {c: [[int(r.DATA.day), None if pd.isna(r.MINUTOS_EM_LOJA) else round(float(r.MINUTOS_EM_LOJA), 1), int(r.N_CHECKINS)] for r in g.sort_values("DATA").itertuples()]
           for c, g in fv[fv["NA_ROTA"] & fv["CONTA_COMO_VISITA"]].groupby("COD_CLIENTE")}
    ped = fp[fp["NA_ROTA"] & fp["VALIDO"]].groupby(["COD_CLIENTE", "DATA_EMISSAO"]).agg(V=("VALOR", "sum"), N=("PEDIDO", "size")).reset_index()
    ped = {c: [[int(r.DATA_EMISSAO.day), round(float(r.V), 2), int(r.N)] for r in g.itertuples()] for c, g in ped.groupby("COD_CLIENTE")}
    fat, si_meta, orc, ly, carteira, cat, cart_fut = {}, None, {}, {}, {}, None, {}
    if si is not None:
        # D-59: meta do mes (orcado) e LY (mes inteiro) por loja, com a MESMA origem do metricas.sellin (D-52, D-56), so lojas da rota
        na_rota = set(L["COD_CLIENTE"])
        o = si["meta"] if "meta" in si else si["cliente"]
        o = o[o["COD_CLIENTE"].isin(na_rota)].groupby("COD_CLIENTE")["ORCADO"].sum()
        orc = {c: round(float(v), 2) for c, v in o.items() if pd.notna(v) and v}
        if "RECEITA_LY" in si["cliente"]:
            y = si["cliente"][si["cliente"]["COD_CLIENTE"].isin(na_rota)].groupby("COD_CLIENTE")["RECEITA_LY"].sum()
            ly = {c: round(float(v), 2) for c, v in y.items() if pd.notna(v) and v}
        # D-71: carteira da loja (a foto do export, só no mês vigente) para a aba Lojas do roteiro
        c = si["carteira"][si["carteira"]["COD_CLIENTE"].isin(na_rota)].groupby("COD_CLIENTE")["CARTEIRA"].sum()
        carteira = {k: round(float(v), 2) for k, v in c.items() if pd.notna(v) and v}
        # D-78: carteira com previsão de faturamento em meses seguintes (fora da conta): por loja, [[AAAA-MM, valor], ...] — só informação
        cf = si.get("carteira_futura")
        if cf is not None and len(cf):
            cf = cf[cf["COD_CLIENTE"].isin(na_rota)].groupby(["COD_CLIENTE", "ANO_MES"])["CARTEIRA"].sum().reset_index()
            for r in cf.itertuples(index=False):
                if pd.notna(r.CARTEIRA) and r.CARTEIRA:
                    cart_fut.setdefault(r.COD_CLIENTE, []).append([str(r.ANO_MES), round(float(r.CARTEIRA), 2)])
        f = si["faturado"]
        f = f[(f["DATA_FATURAMENTO"].dt.strftime("%Y-%m") == mes) & f["COD_CLIENTE"].isin(set(L["COD_CLIENTE"]))]
        f = f.groupby(["COD_CLIENTE", "DATA_FATURAMENTO"])["RECEITA"].sum().reset_index()
        fat = {c: [[int(r.DATA_FATURAMENTO.day), round(float(r.RECEITA), 2)] for r in g.itertuples()] for c, g in f.groupby("COD_CLIENTE")}
        ult = si["faturado"]["DATA_FATURAMENTO"].max()          # NaT quando o export do mês ainda não tem faturamento (1º dia do mês)
        cart = si["carteira"]["DATA_PEDIDO"].max() if "DATA_PEDIDO" in si["carteira"] else pd.NaT     # D-66: a carteira é a foto do export, não tem mês
        si_meta = {"ate": "sem faturamento no mês" if pd.isna(ult) else f"{ult:%d/%m/%Y}", "pesos": pesos,
                   "carteira_ate": si.get("_carteira_foto") or (None if pd.isna(cart) else f"{cart:%d/%m/%Y}"), "sem_carteira": "carteira" in si.get("_sem", []),   # mês sem foto: "—" na tela
                   "semanas": calendario.nomes_mes(mes) if pesos else [],
                   "faixas": CFG["painel"]["faixas_meta_sellin"], "crescimento_positivacao": float(CFG["painel"]["positivacao"]["crescimento_pct"]),
                   "faixas_preco": CFG["painel"]["faixas_preco_kg"], "kg": "PESO" in si["faturado"]}
        cat = _por_categoria(L, si, mes)
    return {"cat": cat, "ate": ate, "mes": mes, "L": L, "dias_rota": dias_rota, "agg": agg, "jornada_dia": metricas.jornada_dia(fv), "vis": vis, "ped": ped,
            "fat": fat, "orc": orc, "ly": ly, "cart": carteira, "cart_fut": cart_fut, "sellin": si_meta, "pesos": pesos, "logins": set(fv["LOGIN"].dropna()),
            "nomes_rota": L.drop_duplicates("COD_VENDEDOR").set_index("COD_VENDEDOR")["EXECUTIVO"].to_dict(),
            "checkins_ate": fv["DATA"].max() if len(fv) else pd.NaT, "pedidos_ate": fp["DATA_EMISSAO"].max() if len(fp) else pd.NaT}


def _por_categoria(L: pd.DataFrame, si: dict, mes: str) -> dict | None:
    """P-21 (24/11/2026): por vendedor da rota × categoria, o faturado do mês POR DIA (receita e kg), a carteira (foto) e a meta do
    mês (R$ e kg). A tela soma os dias até o corte e divide (preço = R$ ÷ kg em cada nível). None = layout sem categoria/kg."""
    if "CATEGORIA" not in si["faturado"] or "PESO" not in si["faturado"]:
        return None
    donos = L[["COD_CLIENTE", "COD_VENDEDOR"]].drop_duplicates("COD_CLIENTE")
    sem = lambda d: d.assign(CATEGORIA=d["CATEGORIA"].fillna("Sem categoria"))          # groupby largaria a categoria vazia (e o valor)
    f = sem(si["faturado"])
    f = f[f["DATA_FATURAMENTO"].dt.strftime("%Y-%m") == mes].merge(donos, on="COD_CLIENTE")
    f = f.assign(DIA=f["DATA_FATURAMENTO"].dt.day).groupby(["COD_VENDEDOR", "CATEGORIA", "DIA"], as_index=False)[["RECEITA", "PESO"]].sum()
    c = si["carteira"]
    c = (sem(c).merge(donos, on="COD_CLIENTE").groupby(["COD_VENDEDOR", "CATEGORIA"], as_index=False)[["CARTEIRA", "PESO_CARTEIRA"]].sum()
         if {"PESO_CARTEIRA", "CATEGORIA"} <= set(c) and len(c) else pd.DataFrame(columns=["COD_VENDEDOR", "CATEGORIA", "CARTEIRA", "PESO_CARTEIRA"]))
    o = si.get("meta")
    o = (sem(o).merge(donos, on="COD_CLIENTE").groupby(["COD_VENDEDOR", "CATEGORIA"], as_index=False)[["ORCADO", "ORCADO_KG"]].sum()
         if o is not None and "ORCADO_KG" in o else pd.DataFrame(columns=["COD_VENDEDOR", "CATEGORIA", "ORCADO", "ORCADO_KG"]))
    nomes = sorted(set(f["CATEGORIA"].dropna()) | set(c["CATEGORIA"].dropna()) | set(o["CATEGORIA"].dropna()))
    return {"nomes": nomes, "fat": f, "cart": c, "orc": o}


def _cat_da_visao(cat: dict | None, i_vend: dict) -> dict | None:
    """P-21: a parte por categoria SÓ dos vendedores da visão (recorte físico, D-05). Listas por vendedor, na ordem de `vend`:
    fat = [[categoria, dia, receita, kg]]; cart e orc = [[categoria, receita, kg]] (categoria = índice em `nomes`)."""
    if cat is None:
        return None
    ic = {n: i for i, n in enumerate(cat["nomes"])}
    out = {"nomes": cat["nomes"], "fat": [[] for _ in i_vend], "cart": [[] for _ in i_vend], "orc": [[] for _ in i_vend]}
    for r in cat["fat"].itertuples(index=False):
        if r.COD_VENDEDOR in i_vend:
            out["fat"][i_vend[r.COD_VENDEDOR]].append([ic[r.CATEGORIA], int(r.DIA), round(float(r.RECEITA), 2), round(float(r.PESO), 3)])
    for k, (a, b) in (("cart", ("CARTEIRA", "PESO_CARTEIRA")), ("orc", ("ORCADO", "ORCADO_KG"))):
        for r in cat[k].to_dict("records"):
            if r["COD_VENDEDOR"] in i_vend and (r[a] or r[b]):
                out[k][i_vend[r["COD_VENDEDOR"]]].append([ic[r["CATEGORIA"]], round(float(r[a]), 2), round(float(r[b]), 3)])
    return out


def _lojas_da_visao(L: pd.DataFrame, visao: dict) -> pd.DataFrame:
    """Recorte físico (D-05): as lojas dos supervisores da visão; na visão de vendedor (N4, D-70), só as dele."""
    L = L[L["N3_COD"].isin(set(visao["N3_CODS"]))]
    n4 = set(visao.get("N4_CODS") or [])
    return L[L["COD_VENDEDOR"].isin(n4)] if n4 else L


def tem_lojas(P: dict, visao: dict) -> bool:
    """D-70: a visão tem loja na rota deste mês? Vendedor sem loja no mês não tem bloco desse mês no painel dele."""
    return len(_lojas_da_visao(P["L"], visao)) > 0


def _gerentes(vend: pd.DataFrame) -> pd.DataFrame:
    """D-75: os gerentes (N2) dos vendedores da visão, em ordem de nome. Nome = N2_NOME da hierarquia; sem ele, o rótulo sem o código."""
    g = vend.drop_duplicates("N2_COD").copy()
    if "N2_NOME" not in g.columns:
        g["N2_NOME"] = pd.NA
    rot = g["N2_ROTULO"].astype("string").str.split(" - ", n=1).str[-1] if "N2_ROTULO" in g.columns else g["N2_COD"]
    g["N2_NOME"] = g["N2_NOME"].fillna(rot).fillna(g["N2_COD"]).astype(str)
    return g.sort_values(["N2_NOME", "N2_COD"])[["N2_COD", "N2_NOME"]].reset_index(drop=True)


def montar(P: dict, dv: pd.DataFrame, visao: dict, atualizado_em: str, fechado: bool = False) -> dict:
    """Um MÊS de uma visão. `atualizado_em` = data/hora do arquivo de base mais recente (não o relógio): mesma base -> mesmo HTML.
    D-45: os vendedores do mês são as posições da visão COM LOJAS na rota do mês; no mês fechado o nome é o `Executivo` da rota
    daquele mês (o nome da época), no corrente é o do de-para; "usa o app" = login com check-in NO MÊS."""
    ate, n3 = P["ate"], set(visao["N3_CODS"])
    L = _lojas_da_visao(P["L"], visao)
    vend = dv[dv["N3_COD"].isin(n3) & dv["N4_COD"].isin(set(L["COD_VENDEDOR"]))].copy()
    if fechado:
        vend["N4_NOME"] = vend["N4_COD"].map(P["nomes_rota"]).fillna(vend["N4_NOME"])
    vend["USA_APP"] = vend["LOGIN_MERCANET"].isin(P["logins"])
    vend = vend.sort_values(["N3_NOME", "N4_NOME", "N4_COD"]).reset_index(drop=True)
    sups = vend.drop_duplicates("N3_COD")[["N3_COD", "N3_NOME"]].reset_index(drop=True)
    i_sup = {c: i for i, c in enumerate(sups["N3_COD"])}
    # D-75: gerente (N2) de cada supervisor, para o gráfico/tabela por hierarquia (Total -> gerente -> supervisor -> executivo)
    gers = _gerentes(vend)
    i_ger = {c: i for i, c in enumerate(gers["N2_COD"])}
    ger_do_sup = vend.drop_duplicates("N3_COD").set_index("N3_COD")["N2_COD"]
    i_vend = {c: i for i, c in enumerate(vend["N4_COD"])}
    i_dia = {d: i for i, d in enumerate(P["dias_rota"]["DATA"])}

    def tabela(k: pd.DataFrame) -> list[list]:
        k = k.reindex(list(i_vend)).fillna(0)
        return [[round(float(r[c]), 2) if c in _DECIMAIS else int(r[c]) for c in COLS] for r in k.to_dict("records")]

    agg = {e: [tabela(k) for k in P["agg"][e]] for e in ("dia", "sem", "mes")}
    agg["fx"] = [{a: tabela(k) for a, k in fx.items()} for fx in P["agg"]["fx"]]
    horarios = []
    for d in P["dias_rota"]["DATA"]:
        h = [[None, None] for _ in vend.index]
        jd = P["jornada_dia"]
        for r in jd[jd["DATA"] == d].itertuples(index=False):
            if r.COD_VENDEDOR in i_vend:
                h[i_vend[r.COD_VENDEDOR]] = [_hhmm(r.PRIMEIRA_ENTRADA), _hhmm(r.ULTIMA_SAIDA)]
        horarios.append(h)
    lj = [[r.COD_CLIENTE, None if pd.isna(r.NOME_CLIENTE) else r.NOME_CLIENTE.title(), ("" if pd.isna(r.CIDADE) else r.CIDADE).title(), i_vend[r.COD_VENDEDOR],
           i_dia[r.DATA_ROTA], int(bool(r.CONTROLA_VISITA)), P["vis"].get(r.COD_CLIENTE, []), P["ped"].get(r.COD_CLIENTE, []), P["fat"].get(r.COD_CLIENTE, []),
           P.get("orc", {}).get(r.COD_CLIENTE, 0.0), P.get("ly", {}).get(r.COD_CLIENTE, 0.0), P.get("cart", {}).get(r.COD_CLIENTE, 0.0),
           P.get("cart_fut", {}).get(r.COD_CLIENTE, [])]
          for r in L.sort_values(["DATA_ROTA", "COD_VENDEDOR", "NOME_CLIENTE"]).itertuples(index=False)]

    ci, pe = P["checkins_ate"], P["pedidos_ate"]
    return {
        "meta": {"visao": visao["ROTULO"], "nome": visao["NOME"].title(), "nivel": visao["NIVEL"], "mes": f"{_MESES[ate.month - 1]}/{ate.year}",
                 "ano_mes": P["mes"], "fechado": bool(fechado), "periodo_inicial": CFG["painel"].get("periodo_inicial") or "dia",
                 "meses_fechados": int(CFG["painel"].get("meses_fechados") or 0),
                 "semanas": calendario.nomes_mes(P["mes"]) if calendario.com_faixas() else [],
                 "dados_ate": f"{ate:%Y-%m-%d}", "checkins_ate": None if pd.isna(ci) else f"{ci:%d/%m/%Y}", "pedidos_ate": None if pd.isna(pe) else f"{pe:%d/%m/%Y}",
                 "atualizado_em": atualizado_em, "criterio_pedido": CFG["regras"]["pedido"]["criterio"],
                 "faixas": CFG["painel"]["faixas"],
                 "situacoes_excluidas": list(CFG["regras"]["pedido"]["situacoes_excluidas"]), "sellin": P["sellin"],
                 "dias_que_nao_contam": [{"sabado": "sábado", "terca": "terça"}.get(x, x) for x in (CFG["regras"]["visita"].get("dias_que_nao_contam") or [])]},
        "dias": [{"d": f"{r.DATA:%Y-%m-%d}", "dm": int(r.DATA.day), "df": int(_fim_do_periodo(r.DATA, P["dias_rota"], ate).day),  # df = corte do mês (D-66)
                  "lab": f"{r.DATA:%d/%m}", "dow": r.DIA_SEMANA, "n": int(r.N_DIA_CICLO),
                  "futuro": bool(r.DATA > ate), "sem": None if pd.isna(r.SEMANA_NOME) else str(r.SEMANA_NOME),
                  "sem_ini": f"{max(r.SEMANA_INICIO, r.DATA.replace(day=1)):%d/%m}", "sem_fim": f"{r.SEMANA_FIM:%d/%m}",
                  # D-54: semana planejada das lojas com rota neste dia, em dia do mes (de si a sf), recortada ao mes
                  "si": int(max(r.SEMANA_INICIO, r.DATA.replace(day=1)).day),
                  "sf": int(min(r.SEMANA_FIM, r.DATA + pd.offsets.MonthEnd(0)).day),
                  "peso_sem": _pesos_do_dia(P["pesos"], r.SEMANA_NOME)[0], "peso_acum": _pesos_do_dia(P["pesos"], r.SEMANA_NOME)[1]}
                 for r in P["dias_rota"].itertuples(index=False)],
        "gers": [{"cod": r.N2_COD, "nome": r.N2_NOME.title()} for r in gers.itertuples(index=False)],
        "sups": [{"cod": r.N3_COD, "nome": r.N3_NOME.title(), "ger": i_ger[ger_do_sup[r.N3_COD]]} for r in sups.itertuples(index=False)],
        "vend": [{"cod": r.N4_COD, "nome": r.N4_NOME.title(), "sup": i_sup[r.N3_COD], "app": bool(r.USA_APP), "cart": int(r.CLIENTES)} for r in vend.itertuples(index=False)],
        "cols": COLS, "agg": agg, "horarios": horarios, "cat": _cat_da_visao(P.get("cat"), i_vend),
        "lojas_cols": ["cod", "nome", "cidade", "vend", "dia", "pres", "vis[dia_do_mes, min, n_checkins]", "ped[dia_do_mes, valor, n_pedidos]",
                       "fat[dia_do_mes, receita_liquida]", "orcado_mes", "ly_mes_inteiro", "carteira_hoje",
                       "carteira_futura[AAAA-MM, valor] (D-78: previsao de faturamento depois do mes, fora da conta)"], "lojas": lj,
    }


def _na_semana(l: list, dias: list[dict], ate_dm: int) -> bool:
    """D-54 · a loja `l` (linha de J["lojas"]) tem visita na semana planejada (dias si..sf do seu dia de rota) até o dia `ate_dm`."""
    d = dias[l[4]]
    return any(d["si"] <= v[0] <= min(d["sf"], ate_dm) for v in l[6])


def _situacao(J: dict, i: int) -> dict[str, int]:
    """D-76 · pela lista de lojas, no mês até o dia `i` (corte df): lojas presenciais do roteiro sem visita na semana, pelo 1º
    check-in (antes da semana = antecipada, depois = atrasada, nenhum = sem atendimento), e as de rota depois do dia já visitadas
    antes da semana planejada delas (antecipadas de semanas por vir)."""
    dias, df = J["dias"], J["dias"][i]["df"]
    n = {"ANTECIPADAS_ROTEIRO": 0, "FORA_DEPOIS_DA_SEMANA": 0, "SEM_ATENDIMENTO": 0, "ANTECIPADAS_FUTURAS": 0}
    for l in J["lojas"]:
        if not l[5]:
            continue
        r, vis = dias[l[4]], [v[0] for v in l[6] if v[0] <= df]
        if l[4] > i:
            n["ANTECIPADAS_FUTURAS"] += any(v < r["si"] for v in vis)
        elif not _na_semana(l, dias, df):
            n["SEM_ATENDIMENTO" if not vis else ("ANTECIPADAS_ROTEIRO" if min(vis) < r["si"] else "FORA_DEPOIS_DA_SEMANA")] += 1
    return n


def validar(J: dict, P: dict, dv: pd.DataFrame, visao: dict) -> None:
    """O painel fecha consigo mesmo e com a LOJA_MES, e NADA de fora da visão está no arquivo. Falha -> PainelInvalido."""
    C = {c: i for i, c in enumerate(J["cols"])}
    n3, rot = set(visao["N3_CODS"]), visao["ROTULO"]
    Lv = _lojas_da_visao(P["L"], visao)
    esperado = set(Lv["COD_CLIENTE"])
    no_arquivo = {l[0] for l in J["lojas"]}
    if no_arquivo != esperado:
        raise PainelInvalido(f"'{rot}': VAZAMENTO ou falta de lojas — {len(no_arquivo - esperado)} de fora da visao, {len(esperado - no_arquivo)} faltando.")
    esperados = set(dv[dv["N3_COD"].isin(n3)]["N4_COD"]) & set(Lv["COD_VENDEDOR"])
    if {v["cod"] for v in J["vend"]} != esperados or not {s["cod"] for s in J["sups"]} <= n3:
        raise PainelInvalido(f"'{rot}': vendedores ou supervisores do arquivo diferentes dos da visao.")
    # D-75: cada supervisor do arquivo pertence a UM gerente (N2) da hierarquia, e o gerente do arquivo é o da hierarquia
    dvv = dv[dv["N4_COD"].isin({v["cod"] for v in J["vend"]})]
    for s in J.get("sups", []):
        n2 = set(dvv[dvv["N3_COD"] == s["cod"]]["N2_COD"])
        if len(n2) != 1 or J["gers"][s["ger"]]["cod"] not in n2:
            raise PainelInvalido(f"'{rot}': supervisor {s['cod']} sem gerente (N2) unico na hierarquia: {sorted(map(str, n2))}.")
    if visao["NIVEL"] == "N2" and {g["cod"] for g in J["gers"]} != {visao["COD"]}:
        raise PainelInvalido(f"'{rot}': painel de gerente com outro(s) gerente(s) no arquivo.")
    if any(len(t) != len(J["vend"]) for e in ("dia", "sem", "mes") for t in J["agg"][e]) or any(len(h) != len(J["vend"]) for h in J["horarios"]) \
            or any(len(t) != len(J["vend"]) for fx in J["agg"]["fx"] for t in fx.values()):
        raise PainelInvalido(f"'{rot}': tabelas de indicadores com numero de linhas diferente do numero de vendedores.")
    for i, d in enumerate(J["dias"]):
        do_dia = [l for l in J["lojas"] if l[4] == i]
        pres = [l for l in do_dia if l[5]]
        conta = {"ROTEIRO": len(pres), "TEL_ROTEIRO": len(do_dia) - len(pres), "VISITADAS_NA_SEMANA": sum(_na_semana(l, J["dias"], d["dm"]) for l in pres)}
        if J["meta"]["criterio_pedido"] == "mes":
            conta["COM_PEDIDO"] = sum(any(p[0] <= d["dm"] for p in l[7]) for l in pres)
        for c, n in conta.items():
            soma = sum(v[C[c]] for v in J["agg"]["dia"][i])
            if soma != n:
                raise PainelInvalido(f"'{rot}', {d['lab']}: {c} dos cards ({soma}) diferente da lista de lojas ({n}).")
        # D-54: no mes ate o dia, visitadas na semana planejada = lojas presenciais vencidas com visita na propria semana ate o dia
        n = sum(_na_semana(l, J["dias"], d["df"]) for l in J["lojas"] if l[5] and l[4] <= i)
        soma = sum(v[C["VISITADAS_NA_SEMANA"]] for v in J["agg"]["mes"][i])
        if soma != n:
            raise PainelInvalido(f"'{rot}', {d['lab']}: VISITADAS_NA_SEMANA do mes nos cards ({soma}) diferente da lista de lojas ({n}).")
        # D-76: a situação de cada loja (aba Lojas) = os cards do mês: antecipadas (roteiro e semanas por vir), atrasadas, sem atendimento
        for c, n in _situacao(J, i).items():
            soma = sum(v[C[c]] for v in J["agg"]["mes"][i])
            if soma != n:
                raise PainelInvalido(f"'{rot}', {d['lab']}: {c} do mes nos cards ({soma}) diferente da lista de lojas ({n}).")
        if J["meta"]["sellin"]:                                                   # D-44: faturado do mes nos cards = soma do faturado das lojas
            cards = sum(v[C["FATURADO_SI"]] for v in J["agg"]["mes"][i])
            lista = sum(f[1] for l in J["lojas"] for f in l[8] if f[0] <= d["df"])
            if abs(cards - lista) > 0.01 * len(J["lojas"]) + 0.05:              # a lista leva centavos arredondados por loja x dia
                raise PainelInvalido(f"'{rot}', {d['lab']}: faturado do mes nos cards ({cards:,.2f}) diferente da lista de lojas ({lista:,.2f}).")
    if sum(v[C["LOJAS_SI"]] for v in J["agg"]["mes"][0]) != len(J["lojas"]):
        raise PainelInvalido(f"'{rot}': lojas do sell-in diferentes das lojas da visao.")
    if J["meta"]["sellin"]:                                                       # D-59: meta e LY da lista de lojas = os dos cards
        for c, k, nome in (("ORCADO_SI", 9, "meta do mes"), ("LY_SI", 10, "LY")):
            cards, lista = sum(v[C[c]] for v in J["agg"]["mes"][0]), sum(l[k] for l in J["lojas"])
            if abs(cards - lista) > 0.01 * len(J["lojas"]) + 0.05:
                raise PainelInvalido(f"'{rot}': {nome} nos cards ({cards:,.2f}) diferente da lista de lojas ({lista:,.2f}).")
        cards, lista = sum(v[C["CARTEIRA_SI"]] for v in J["agg"]["mes"][-1]), sum(l[11] for l in J["lojas"])   # D-71: carteira da aba Lojas = card
        if abs(cards - lista) > 0.01 * len(J["lojas"]) + 0.05:
            raise PainelInvalido(f"'{rot}': carteira nos cards ({cards:,.2f}) diferente da lista de lojas ({lista:,.2f}).")
        passados = [i for i, d in enumerate(J["dias"]) if not d["futuro"]]       # D-71: no dia mais recente, o faturado do mes vem do export
        if passados:
            cards = sum(v[C["FATURADO_FOTO_SI"]] for v in J["agg"]["mes"][passados[-1]])
            lista = sum(f[1] for l in J["lojas"] for f in l[8])
            if abs(cards - lista) > 0.01 * len(J["lojas"]) + 0.05:
                raise PainelInvalido(f"'{rot}': faturado ate o export nos cards ({cards:,.2f}) diferente da lista de lojas ({lista:,.2f}).")
    if J.get("cat") and passados:                                                 # P-21: categorias somam os cards (R$ e kg)
        m_ult, m_fim, m0, cat = J["agg"]["mes"][passados[-1]], J["agg"]["mes"][-1], J["agg"]["mes"][0], J["cat"]
        confs = (("faturado", sum(x[2] for v in cat["fat"] for x in v), sum(v[C["FATURADO_FOTO_SI"]] for v in m_ult)),
                 ("kg faturado", sum(x[3] for v in cat["fat"] for x in v), sum(v[C["PESO_FOTO_SI"]] for v in m_ult)),
                 ("carteira", sum(x[1] for v in cat["cart"] for x in v), sum(v[C["CARTEIRA_SI"]] for v in m_fim)),
                 ("kg carteira", sum(x[2] for v in cat["cart"] for x in v), sum(v[C["PESO_CARTEIRA_SI"]] for v in m_fim)),
                 ("meta R$", sum(x[1] for v in cat["orc"] for x in v), sum(v[C["ORCADO_SI"]] for v in m0)),
                 ("meta kg", sum(x[2] for v in cat["orc"] for x in v), sum(v[C["ORCADO_KG_SI"]] for v in m0)))
        n = sum(len(v) for k in ("fat", "cart", "orc") for v in cat[k]) + len(J["vend"])
        for nome, por_cat, cards in confs:
            if abs(por_cat - cards) > 0.01 * n + 0.05:
                raise PainelInvalido(f"'{rot}': {nome} por categoria ({por_cat:,.2f}) diferente dos cards ({cards:,.2f}).")


_META_COMUM = ("visao", "nome", "nivel", "criterio_pedido", "faixas", "situacoes_excluidas", "dias_que_nao_contam",
               "periodo_inicial", "meses_fechados", "semanas")


def juntar(partes: list[dict]) -> dict:
    """D-45: os meses de uma visão num JSON só. `meses` em ordem cronológica; `corrente` = índice do mês em andamento (o último).
    O que é comum à visão fica em `meta`; o que muda por mês (datas, dias, vendedores, indicadores, lojas) fica no bloco do mês."""
    partes = sorted(partes, key=lambda j: j["meta"]["ano_mes"])
    fechados = [j for j in partes if j["meta"]["fechado"]]
    if len(partes) - len(fechados) != 1 or partes[-1]["meta"]["fechado"]:
        raise PainelInvalido("juntar: esperava exatamente um mes corrente, o mais recente.")
    ult = partes[-1]
    return {"meta": {k: ult["meta"][k] for k in _META_COMUM}, "cols": ult["cols"], "lojas_cols": ult["lojas_cols"], "corrente": len(partes) - 1,
            "meses": [{"meta": {k: v for k, v in j["meta"].items() if k not in _META_COMUM}, "dias": j["dias"], "gers": j["gers"], "sups": j["sups"], "vend": j["vend"],
                       "agg": j["agg"], "horarios": j["horarios"], "lojas": j["lojas"], "cat": j.get("cat")} for j in partes]}


def totais(J: dict) -> dict[str, int]:
    """Totais do mês no último dia com dados — o que `conferir_niveis` compara entre os painéis."""
    C = {c: i for i, c in enumerate(J["cols"])}
    passados = [i for i, d in enumerate(J["dias"]) if not d["futuro"]]
    ult = passados[-1] if passados else 0
    return ({c: sum(v[C[c]] for v in J["agg"]["mes"][ult]) for c in _SOMAVEIS}
            | {c: round(sum(v[C[c]] for v in J["agg"]["mes"][ult]), 2) for c in _DECIMAIS if c.endswith("_SI")}
            | {"LOJAS": len(J["lojas"]), "VENDEDORES": len(J["vend"])})


def conferir_niveis(gerados: dict[str, dict], visoes: list[dict]) -> list[str]:
    """Os painéis de um nível somam o nível de cima: Σ supervisores = gerente, Σ gerentes = head. Devolve as diferenças.
    D-70: com visões de vendedor (N4) na lista, Σ vendedores = supervisor. Vendedor sem loja no mês não tem total (soma zero);
    vendedor COM loja cujo painel falhou faz a soma não fechar, e a diferença aparece aqui."""
    erros = []
    por_cod = {(v["NIVEL"], v["COD"]): v for v in visoes}
    n3_tot = {v["COD"]: gerados[v["ROTULO"]] for v in visoes if v["NIVEL"] == "N3" and v["ROTULO"] in gerados}
    n4 = [v for v in visoes if v["NIVEL"] == "N4"]
    for (nivel, cod), v in por_cod.items():
        if nivel == "N4" or v["ROTULO"] not in gerados:
            continue
        if nivel == "N3":
            if n4:
                filhos = [gerados[x["ROTULO"]] for x in n4 if list(x["N3_CODS"]) == [cod] and x["ROTULO"] in gerados]
                for c, total in gerados[v["ROTULO"]].items():
                    soma = sum(f[c] for f in filhos)
                    if abs(soma - total) > 0.05:
                        erros.append(f"{v['ROTULO']}: {c} = {total}, mas a soma dos vendedores da {soma}")
            continue
        faltam = [c for c in v["N3_CODS"] if c not in n3_tot]
        if faltam:
            erros.append(f"{v['ROTULO']}: nao da para conferir — painel(is) de supervisor ausente(s): {faltam}")
            continue
        for c, total in gerados[v["ROTULO"]].items():
            soma = sum(n3_tot[s][c] for s in v["N3_CODS"])
            if abs(soma - total) > 0.05:
                erros.append(f"{v['ROTULO']}: {c} = {total}, mas a soma dos supervisores da {soma}")
    return erros
