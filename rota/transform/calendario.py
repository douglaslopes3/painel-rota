# -*- coding: utf-8 -*-
"""DIM_CALENDARIO: um dia por linha, para cada mês que tem rota planejada.

Dia útil = segunda a sexta fora de `calendario.feriados` (parâmetro declarado no
config). Dia de rota e número do dia no ciclo vêm das DATAS DA ROTA do mês — o
planejado nunca é deduzido do calendário.

Semana (D-44): `calendario.semana` = `semana_do_gui` (D-60: segunda a domingo; a
semana incompleta do início do mês entra na S1 e o que passar da última entra
nela), `faixa_do_mes` (faixas de dias de `semanas_do_mes`: S1 = dias 1 a 7 ...)
ou `segunda` (da segunda-feira até o dia, D-02). A mesma semana serve ao card "Semana" e à meta semanal do sell-in, cujos
pesos (`metas_sellin`) também são conferidos aqui.
"""
from __future__ import annotations

import pandas as pd

from ..utils.config import CFG
from ..utils.log import abortar

# D-61: faixas de semana de cada mês tiradas da coluna `Semana de atendimento` da rota (quando `calendario.semana_pelo_arquivo`)
_FAIXAS_ARQUIVO: dict[str, list[dict]] = {}

_DOW = ["seg", "ter", "qua", "qui", "sex", "sab", "dom"]


def gerar(rota: pd.DataFrame) -> pd.DataFrame:
    feriados = {pd.Timestamp(d) for d in (CFG.get("calendario", {}).get("feriados") or [])}
    partes = []
    for mes in sorted(rota["ANO_MES"].unique()):
        ini = pd.Timestamp(mes + "-01")
        d = pd.DataFrame({"DATA": pd.date_range(ini, ini + pd.offsets.MonthEnd(0), freq="D")})
        d["ANO_MES"] = mes
        d["DIA_SEMANA"] = d["DATA"].dt.dayofweek.map(lambda i: _DOW[i])
        d["DIA_UTIL"] = (d["DATA"].dt.dayofweek < 5) & ~d["DATA"].isin(feriados)
        if com_faixas():
            fx = faixas_mes(mes)
            faixa = d["DATA"].dt.day.map(lambda dia: next(f for f in fx if f["de"] <= dia <= f["ate"]))
            d["SEMANA_NOME"] = faixa.map(lambda f: str(f["nome"])).astype("string")
            d["SEMANA_INICIO"] = [ini.replace(day=f["de"]) for f in faixa]                    # 1º dia da faixa
            d["SEMANA_FIM"] = [min(ini.replace(day=min(f["ate"], ini.days_in_month)), d["DATA"].max()) for f in faixa]
        else:
            d["SEMANA_NOME"] = pd.Series(pd.NA, index=d.index, dtype="string")
            d["SEMANA_INICIO"] = d["DATA"] - pd.to_timedelta(d["DATA"].dt.dayofweek, unit="D")     # a segunda-feira da semana
            d["SEMANA_FIM"] = d["SEMANA_INICIO"] + pd.Timedelta(days=6)
        datas_rota = sorted(rota.loc[rota["ANO_MES"] == mes, "DATA_ROTA"].unique())
        d["DIA_DE_ROTA"] = d["DATA"].isin(datas_rota)
        ordem = {dt: i + 1 for i, dt in enumerate(datas_rota)}
        d["N_DIA_CICLO"] = d["DATA"].map(ordem).astype("Int64")             # 1..N nos dias de rota; vazio nos demais
        d["DIAS_NO_CICLO"] = len(datas_rota)
        partes.append(d)
    return pd.concat(partes, ignore_index=True)


def modo_semana() -> str:
    return (CFG.get("calendario", {}).get("semana") or "segunda").strip()


def faixas() -> list[dict]:
    return list(CFG.get("calendario", {}).get("semanas_do_mes") or [])


def nomes_mes(mes: str) -> list[str]:
    """D-79 (01/12/2026): nomes das semanas do mês `AAAA-MM`. `calendario.semanas_por_mes` declara um mês com MENOS semanas
    (dez/26 = S1, S2, S3: a rota só vai até a S3); sem a exceção, as de `semanas_do_mes`. A última semana do mês vai até o fim dele."""
    exc = (CFG.get("calendario", {}).get("semanas_por_mes") or {}).get(mes)
    return [str(n) for n in exc] if exc else [str(f["nome"]) for f in faixas()]


def com_faixas() -> bool:
    """Semanas com nome (S1..S4) e meta semanal: `faixa_do_mes` e `semana_do_gui`."""
    return modo_semana() in ("faixa_do_mes", "semana_do_gui")


def faixas_mes(mes: str) -> list[dict]:
    """Faixas de dias {nome, de, ate} das semanas do mês `AAAA-MM`, recortadas ao tamanho do mês.
    `faixa_do_mes`: as de `semanas_do_mes`. `semana_do_gui` (D-60): semanas de segunda a domingo; a semana incompleta do
    início do mês junta com a seguinte na 1ª e o que passar da última semana declarada entra nela."""
    if mes in _FAIXAS_ARQUIVO:                                  # D-61: a semana que veio na rota do mês vale
        return [dict(f) for f in _FAIXAS_ARQUIVO[mes]]
    ini = pd.Timestamp(mes + "-01")
    ndias = ini.days_in_month
    nomes = nomes_mes(mes)                                      # D-79: mês com menos semanas (dez/26 até a S3)
    if modo_semana() == "faixa_do_mes":
        out = [{"nome": str(f["nome"]), "de": int(f["de"]), "ate": min(int(f["ate"]), ndias)} for f in faixas()
               if int(f["de"]) <= ndias and str(f["nome"]) in nomes]
        out[-1]["ate"] = ndias                                  # a última semana do mês vai até o fim dele
        return out
    off = ini.dayofweek                                         # 0 = segunda
    out: list[dict] = []
    for dia in range(1, ndias + 1):
        k = (dia - 1 + off) // 7 + 1 - (1 if off > 0 else 0)    # mesma conta da fórmula da planilha do Gui
        nome = nomes[min(len(nomes), max(1, k)) - 1]
        if out and out[-1]["nome"] == nome:
            out[-1]["ate"] = dia
        else:
            out.append({"nome": nome, "de": dia, "ate": dia})
    return out


def definir_pela_rota(rota: pd.DataFrame) -> dict[str, list[dict]]:
    """D-61 (07/10/2026): com `calendario.semana_pelo_arquivo: true`, o mês cuja rota traz a `Semana de atendimento` (SEMANA_ROTA)
    tem as faixas de semana tiradas DELA, e não da regra de `calendario.semana`. Cada semana vai da segunda-feira da sua 1ª data de
    rota (nunca antes do dia seguinte à última data da semana anterior) até a véspera da semana seguinte; a 1ª começa no dia 1 e a
    última termina no fim do mês. Abortam: semana fora de `semanas_do_mes`, semana faltando, loja sem semana num mês que tem a
    coluna e semanas fora de ordem (data de uma semana antes ou igual a uma data da anterior). Devolve {mês: faixas}."""
    _FAIXAS_ARQUIVO.clear()
    if not (CFG.get("calendario", {}).get("semana_pelo_arquivo") and com_faixas() and "SEMANA_ROTA" in rota):
        return {}
    for mes, g in rota.groupby("ANO_MES"):
        if g["SEMANA_ROTA"].isna().all():
            continue
        nomes = nomes_mes(mes)                                  # D-79: dez/26 = S1..S3
        if g["SEMANA_ROTA"].isna().any():
            abortar(f"rota {mes}: {int(g['SEMANA_ROTA'].isna().sum())} loja(s) sem 'Semana de atendimento' (ex.: {g.loc[g['SEMANA_ROTA'].isna(), 'COD_CLIENTE'].head(5).tolist()}).")
        fora = sorted(set(g["SEMANA_ROTA"]) - set(nomes))
        falta = [n for n in nomes if n not in set(g["SEMANA_ROTA"])]
        if fora or falta:
            abortar(f"rota {mes}: 'Semana de atendimento' com semana(s) fora de {nomes}: {fora} / faltando: {falta}.")
        ini = pd.Timestamp(mes + "-01")
        out: list[dict] = []
        ultimo = 0                                              # último dia com rota da semana anterior
        for n in nomes:
            d = g.loc[g["SEMANA_ROTA"] == n, "DATA_ROTA"]
            primeiro, fim = d.min(), d.max()
            if primeiro.day <= ultimo:
                abortar(f"rota {mes}: a {n} tem data de rota ({primeiro:%d/%m}) antes ou no mesmo dia da ultima data da semana anterior "
                        f"(dia {ultimo}) — semanas fora de ordem na 'Semana de atendimento'.")
            de = 1 if not out else max(ultimo + 1, primeiro.day - primeiro.dayofweek)
            if out:
                out[-1]["ate"] = de - 1
            out.append({"nome": n, "de": de, "ate": ini.days_in_month})
            ultimo = fim.day
        _FAIXAS_ARQUIVO[mes] = out
    return {m: [dict(f) for f in fx] for m, fx in _FAIXAS_ARQUIVO.items()}


def semana_da_data(datas: pd.Series) -> pd.Series:
    """Nome da semana (S1..S4) de cada data, pela regra de `calendario.semana`. Vazio no modo `segunda`."""
    if not com_faixas():
        return pd.Series(pd.NA, index=datas.index, dtype="string")
    cache: dict[str, list[dict]] = {}
    def um(dt):
        if pd.isna(dt):
            return pd.NA
        fx = cache.setdefault(dt.strftime("%Y-%m"), faixas_mes(dt.strftime("%Y-%m")))
        return next(f["nome"] for f in fx if f["de"] <= dt.day <= f["ate"])
    return datas.map(um).astype("string")


def pesos(mes: str) -> dict[str, float] | None:
    """Pesos (%) das semanas para o mês `AAAA-MM`: exceção do mês ou a lista geral. None = sem meta semanal (modo `segunda`)."""
    if not com_faixas():
        return None
    m = CFG.get("metas_sellin") or {}
    p = (m.get("pesos_por_mes") or {}).get(mes) or m.get("pesos")
    return {str(k): float(v) for k, v in p.items()} if p else None


def conferir_config() -> None:
    """Semana e pesos mal declarados ABORTAM: faixa com buraco ou sobreposição, peso que não soma 100, semana sem peso."""
    modo = modo_semana()
    if modo not in ("semana_do_gui", "faixa_do_mes", "segunda"):
        abortar(f"calendario.semana invalido: {modo!r} (use semana_do_gui, faixa_do_mes ou segunda).")
    if modo == "segunda":
        return
    fx = faixas()
    esperado = 1
    for f in fx:
        if int(f["de"]) != esperado or int(f["ate"]) < int(f["de"]):
            abortar(f"calendario.semanas_do_mes: a faixa {f} deveria comecar no dia {esperado} (faixas continuas, sem buraco nem sobreposicao).")
        esperado = int(f["ate"]) + 1
    if not fx or esperado <= 31:
        abortar("calendario.semanas_do_mes: a ultima faixa tem de ir ate o dia 31 (cobrir qualquer mes).")
    nomes = [str(f["nome"]) for f in fx]
    m = CFG.get("metas_sellin") or {}
    # D-79: mês com menos semanas = as primeiras de `semanas_do_mes`, na ordem (S1, S2, S3), e com pesos próprios em `pesos_por_mes`
    por_mes = CFG.get("calendario", {}).get("semanas_por_mes") or {}
    for mes, ns in por_mes.items():
        ns = [str(n) for n in (ns or [])]
        if not ns or ns != nomes[:len(ns)]:
            abortar(f"calendario.semanas_por_mes.{mes}: {ns} tem de ser as primeiras semanas de calendario.semanas_do_mes, na ordem ({nomes}).")
        if len(ns) < len(nomes) and mes not in (m.get("pesos_por_mes") or {}):
            abortar(f"calendario.semanas_por_mes.{mes}: o mes tem so {ns}; declare os pesos dele em metas_sellin.pesos_por_mes.{mes}.")
    for rot, mes, p in [("metas_sellin.pesos", None, m.get("pesos"))] + [(f"metas_sellin.pesos_por_mes.{k}", k, v) for k, v in (m.get("pesos_por_mes") or {}).items()]:
        esperadas = nomes_mes(mes) if mes else nomes
        if not p:
            abortar(f"{rot}: pesos ausentes.")
        if sorted(map(str, p)) != sorted(esperadas):
            abortar(f"{rot}: semanas {sorted(map(str, p))} diferentes das semanas do mes {esperadas} (calendario.semanas_do_mes / semanas_por_mes).")
        if abs(sum(float(v) for v in p.values()) - 100) > 1e-6:
            abortar(f"{rot}: os pesos somam {sum(float(v) for v in p.values()):g}%, tem de ser 100%.")
