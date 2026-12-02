# -*- coding: utf-8 -*-
"""Testes das regras de negócio (Fase 2): visita, pedido, status da loja e indicadores.

    python tests/test_regras.py

Cenário sintético pequeno, montado em memória no formato do staging. Cada teste
fixa uma regra de docs/07_CATALOGO_METRICAS.md; se a regra mudar no config, o
teste correspondente tem de mudar junto (é o registro do que foi combinado).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
for _f in (sys.stdout, sys.stderr):
    try:
        _f.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass

from rota import metricas, painel  # noqa: E402
from rota.extract import estrutura  # noqa: E402
from rota.transform import calendario, modelo, visitas  # noqa: E402
from rota.utils.config import CFG  # noqa: E402

# D-60: o projeto passou a usar a semana do Gui (`semana_do_gui`); estes cenarios foram escritos com as faixas fixas (S1 = 1 a 7...)
# e continuam valendo para elas. A semana do Gui tem teste proprio (test_semana_do_gui_...).
CFG["calendario"]["semana"] = "faixa_do_mes"

T = pd.Timestamp


def _ci(linhas):
    df = pd.DataFrame(linhas, columns=["LOGIN", "COD_CLIENTE", "DATA_HORA", "EVENTO"])
    df["DATA_HORA"] = pd.to_datetime(df["DATA_HORA"]); df["DATA"] = df["DATA_HORA"].dt.normalize()
    df["ANO_MES"] = df["DATA_HORA"].dt.strftime("%Y-%m"); df["NOME_USUARIO"] = "x"; df["NOME_CLIENTE"] = "LOJA " + df["COD_CLIENTE"]
    return df


def _cenario():
    """Outubro/2026. Vendedor 101 (login AAA): lojas 1..4 presenciais; vendedor 136 (sem login): loja 5 por TELEFONE.
    Rota: loja 1 e 2 em 05/10 (seg), loja 3 em 06/10, loja 4 em 09/10 (sex), loja 5 em 05/10."""
    rota = pd.DataFrame({"ANO_MES": "2026-10", "SUPERVISOR": ["Marco"] * 4 + ["Anderson"], "COD_VENDEDOR": pd.array(["101"] * 4 + ["136"], dtype="string"),
                         "EXECUTIVO": ["FULANO"] * 4 + ["HIBRIDO"], "COD_CLIENTE": ["1", "2", "3", "4", "5"], "CANAL": ["PRESENCIAL"] * 4 + ["TELEFONE"],
                         "DATA_ROTA": pd.to_datetime(["2026-10-05", "2026-10-05", "2026-10-06", "2026-10-09", "2026-10-05"]), "CIDADE": "ITU",
                         "NET_SALES_25": 1.0, "NET_SALES_26": 2.0, "FREQ_25": 4, "FREQ_26": 5, "VOLUME_25": 1.0, "VOLUME_26": 1.0, "ARQUIVO_ORIGEM": "r.xlsx"})
    ci = _ci([("AAA", "1", "2026-10-05 09:00", "CHECKIN"), ("AAA", "1", "2026-10-05 09:01", "CHECKIN"),      # 2 check-ins, 1 visita
              ("AAA", "1", "2026-10-05 09:31", "CHECKOUT"),                                                 # par com o ÚLTIMO check-in: 30 min
              ("AAA", "1", "2026-10-05 15:00", "CHECKIN"), ("AAA", "1", "2026-10-05 15:05", "CHECKOUT"),     # 2º par: 5 min (vale o maior)
              ("AAA", "2", "2026-10-07 10:00", "CHECKIN"),                                                  # loja 2 visitada FORA do dia (rota 05/10), sem check-out
              ("AAA", "3", "2026-10-06 11:00", "CHECKOUT"),                                                 # só check-out no dia da rota
              ("AAA", "9", "2026-10-06 12:00", "CHECKIN"), ("AAA", "9", "2026-10-06 12:10", "CHECKOUT")])    # cliente fora da rota
    ped = pd.DataFrame({"ANO_MES": "2026-10", "PEDIDO": ["p1", "p2", "p3", "p4", "p5", "p6"], "COD_CLIENTE": ["1", "1", "2", "4", "5", "8"],
                        "NOME_CLIENTE": "n", "DATA_EMISSAO": pd.to_datetime(["2026-10-05", "2026-10-06", "2026-10-05", "2026-10-12", "2026-10-06", "2026-10-05"]),
                        "SITUACAO": ["Aberto", "Bloqueado", "Cancelado", "Aberto", "Faturado", "Aberto"],
                        "VALOR_PEDIDO": [100.0, 50.0, 999.0, 70.0, 30.0, 10.0], "QTD_SOLICITADA": [10.0, 5.0, 99.0, 7.0, 3.0, 1.0]})
    hier = pd.DataFrame({"N1_COD": "20", "N1_ROTULO": "20 - ATACADO - HEAD", "N2_COD": ["21000", "23000"], "N2_ROTULO": ["21000 - G - A", "23000 - G - B"],
                         "N3_COD": ["2110", "2310"], "N3_ROTULO": ["2110 - S - MARCO", "2310 - S - ANDERSON"], "N4_COD": ["101", "136"],
                         "N4_ROTULO": ["101 - V - FULANO", "136 - V - HIBRIDO"], "N4_NOME": ["FULANO", "HIBRIDO"],
                         "LOGIN_MERCANET": pd.array(["AAA", pd.NA], dtype="string")})
    m = modelo.construir(rota, ci, ped, hier)
    modelo.integridade(m, ci, ped, rota)
    return m, metricas.loja_mes(m)


M, L = _cenario()
FV, FP = M["FATO_VISITA"], M["FATO_PEDIDO"]
loja = lambda c: L[L.COD_CLIENTE == c].iloc[0]          # noqa: E731


def test_varios_checkins_no_dia_sao_uma_visita():
    v = FV[(FV.COD_CLIENTE == "1")]
    assert len(v) == 1 and v.N_CHECKINS.iloc[0] == 3 and v.N_CHECKOUTS.iloc[0] == 2 and len(FV) == 4


def test_minutos_e_o_maior_par_com_o_ultimo_checkin_antes_do_checkout():
    assert FV[FV.COD_CLIENTE == "1"].MINUTOS_EM_LOJA.iloc[0] == 30.0          # 09:01->09:31, não 09:00->09:31 nem a soma (35)


def test_visita_sem_par_conta_mas_nao_tem_minutos():
    v2, v3 = FV[FV.COD_CLIENTE == "2"].iloc[0], FV[FV.COD_CLIENTE == "3"].iloc[0]
    assert v2.CONTA_COMO_VISITA and pd.isna(v2.MINUTOS_EM_LOJA)
    assert v3.N_CHECKINS == 0 and v3.CONTA_COMO_VISITA and loja("3").VISITA_NO_DIA      # só check-out conta (regra do protótipo, P-12)


def test_nome_da_loja_segue_a_precedencia_do_config():
    """D-38. O cadastro de nomes vence o Mercanet; a loja que não está nele fica com o nome do Mercanet; trocar a lista troca o nome."""
    from rota.utils.config import CFG
    rota, ci, ped = (M["FATO_ROTA_PLANEJADA"][["COD_CLIENTE", "DATA_ROTA"]], _ci([("AAA", "1", "2026-10-05 09:00", "CHECKIN")]),
                     pd.DataFrame({"COD_CLIENTE": ["2"], "NOME_CLIENTE": ["PEDIDO DOIS LTDA"], "DATA_EMISSAO": pd.to_datetime(["2026-10-05"])}))
    cad = pd.DataFrame({"COD_CLIENTE": ["1", "3"], "NOME_CLIENTE": ["CADASTRO UM", "CADASTRO TRES"]})
    antes = CFG["regras"]["nome_cliente"]["precedencia"]
    try:
        CFG["regras"]["nome_cliente"]["precedencia"] = ["clientes", "rota", "mercanet"]
        n = modelo._nomes(rota, ci, ped, cad).set_index("COD_CLIENTE")
        assert (n.NOME_CLIENTE["1"], n.NOME_ORIGEM["1"]) == ("CADASTRO UM", "clientes") and (n.NOME_CLIENTE["2"], n.NOME_ORIGEM["2"]) == ("PEDIDO DOIS LTDA", "mercanet")
        CFG["regras"]["nome_cliente"]["precedencia"] = ["mercanet", "clientes"]
        n = modelo._nomes(rota, ci, ped, cad).set_index("COD_CLIENTE")
        assert n.NOME_CLIENTE["1"] == "LOJA 1" and n.NOME_CLIENTE["3"] == "CADASTRO TRES"
        assert len(modelo._nomes(rota, ci, ped, None)) == 2                     # sem o cadastro, segue só com o Mercanet
    finally:
        CFG["regras"]["nome_cliente"]["precedencia"] = antes


def test_evento_em_domingo_nao_conta_como_visita_e_sabado_conta():
    """D-32, revista na D-80 (01/12/2026: config domingo, feriado; sábado CONTA). 10/10/2026 é sábado, 11/10 é domingo, 13/10 é terça
    (12/10 é feriado no config desde a D-60)."""
    v = visitas.gerar(_ci([("AAA", "1", "2026-10-10 09:00", "CHECKIN"), ("AAA", "1", "2026-10-10 09:30", "CHECKOUT"),
                           ("AAA", "2", "2026-10-11 09:00", "CHECKIN"), ("AAA", "3", "2026-10-13 09:00", "CHECKIN")]))
    assert len(v) == 3 and list(v.sort_values("DATA").CONTA_COMO_VISITA) == [True, False, True]       # a linha do domingo fica, só não conta
    assert list(v.sort_values("DATA").DIA_NAO_CONTA) == [False, True, False]


def test_feriado_nao_conta_e_a_lista_do_config_muda_a_regra():
    """D-32. A regra é a lista `regras.visita.dias_que_nao_contam`: esvaziar a lista devolve a contagem, sem mexer em código."""
    from rota.utils.config import CFG
    ev = _ci([("AAA", "1", "2026-10-12 09:00", "CHECKIN"), ("AAA", "2", "2026-10-13 09:00", "CHECKIN"), ("AAA", "3", "2026-10-10 09:00", "CHECKIN")])
    regra, feriados = CFG["regras"]["visita"]["dias_que_nao_contam"], CFG["calendario"]["feriados"]
    try:
        CFG["calendario"]["feriados"] = ["2026-10-12"]                       # segunda-feira, feriado
        CFG["regras"]["visita"]["dias_que_nao_contam"] = ["sabado", "domingo", "feriado"]
        assert list(visitas.gerar(ev).sort_values("DATA").CONTA_COMO_VISITA) == [False, False, True]      # sáb 10, feriado 12, ter 13
        CFG["regras"]["visita"]["dias_que_nao_contam"] = ["sabado", "domingo"]
        assert list(visitas.gerar(ev).sort_values("DATA").CONTA_COMO_VISITA) == [False, True, True]
        CFG["regras"]["visita"]["dias_que_nao_contam"] = []
        assert visitas.gerar(ev).CONTA_COMO_VISITA.all()
        CFG["regras"]["visita"]["dias_que_nao_contam"] = ["sabadu"]
        try:
            visitas.gerar(ev)
        except ValueError:
            pass
        else:
            raise AssertionError("valor invalido na lista passou sem erro")
    finally:
        CFG["regras"]["visita"]["dias_que_nao_contam"], CFG["calendario"]["feriados"] = regra, feriados


def test_visita_fora_do_dia_nao_e_visita_no_dia_mas_e_fora_do_roteiro():
    l2 = loja("2")
    assert not l2.VISITA_NO_DIA and l2.DIAS_FORA_DO_ROTEIRO == 1 and l2.DIAS_VISITADOS == 1


def test_pedido_vale_no_dia_da_rota_ou_no_dia_corrido_seguinte_e_soma_todos():
    l1 = loja("1")
    assert l1.PEDIDOS_JANELA == 1 and l1.VALOR_JANELA == 100.0 and l1.QTD_JANELA == 10.0 and l1.STATUS == 3    # o Bloqueado de 06/10 NÃO conta (D-33)


def test_cancelado_fica_fora_e_pedido_fora_da_janela_so_entra_no_mes():
    assert loja("2").PEDIDOS_MES == 0 and loja("2").STATUS == 0                                     # o único pedido da loja 2 é Cancelado
    l4 = loja("4")                                                                                    # rota sexta 09/10, pedido segunda 12/10: fora da janela de 1 dia CORRIDO (P-13)
    assert not l4.PEDIDO_NA_JANELA and l4.PEDIDOS_MES == 1 and l4.VALOR_MES == 70.0


def test_telefone_nao_entra_no_roteiro_de_visita_so_no_de_pedido():
    k = metricas.kpis(L, FV, FP, pd.to_datetime(["2026-10-05"]), criterio="janela").iloc[0]
    assert (k.ROTEIRO, k.VISITADAS_NO_DIA, k.COM_PEDIDO, k.SEM_CONTATO) == (2, 1, 1, 1)             # lojas 1 e 2
    assert (k.TEL_ROTEIRO, k.TEL_COM_PEDIDO, k.TEL_VALOR_PEDIDOS) == (1, 1, 30.0)                     # loja 5: pedido em 06/10, na janela


def test_kpis_da_semana_e_a_soma_das_partes():
    dias = pd.to_datetime(["2026-10-05", "2026-10-06", "2026-10-07"])
    tot = metricas.kpis(L, FV, FP, dias, criterio="janela").iloc[0]
    assert (tot.ROTEIRO, tot.VISITADAS_NO_DIA, tot.FORA_DO_ROTEIRO, tot.TOTAL_VISITADAS, tot.NAO_ATENDIDAS) == (3, 2, 1, 3, 1)
    por = metricas.kpis(L, FV, FP, dias, por="COD_VENDEDOR", criterio="janela")
    assert por.ROTEIRO.sum() == tot.ROTEIRO and por.TEL_ROTEIRO.sum() == tot.TEL_ROTEIRO and set(por.COD_VENDEDOR) == {"101", "136"}


def test_criterio_mes_pedido_e_visita_valem_em_qualquer_dia_ate_a_data():
    """D-25. Semana 05..09/10: lojas 1, 2, 3 e 4 no roteiro. Até 09/10 só a loja 1 tem pedido válido (05 e 06/10); a 4 pede em 12/10."""
    k9 = metricas.kpis(L, FV, FP, pd.date_range("2026-10-05", "2026-10-09"), criterio="mes").iloc[0]
    assert (k9.ROTEIRO, k9.COM_PEDIDO, k9.VALOR_PEDIDOS, k9.VISITADAS_ATE_A_DATA, k9.VISITA_E_PEDIDO, k9.SEM_CONTATO) == (4, 1, 100.0, 3, 1, 1)
    k12 = metricas.kpis(L, FV, FP, pd.date_range("2026-10-01", "2026-10-12"), criterio="mes").iloc[0]      # o pedido de 12/10 (fora da janela) agora conta
    assert (k12.COM_PEDIDO, k12.VALOR_PEDIDOS, k12.SEM_CONTATO, k12.TEL_COM_PEDIDO) == (2, 170.0, 0, 1)
    a = metricas.aderencia_mes(L, FV, "2026-10-12").iloc[0]
    assert a.VISITADAS_NO_MES == k12.VISITADAS_ATE_A_DATA == 3 and k12.PCT_ADERENCIA == 75.0


def test_aderencia_no_mes_conta_visita_em_qualquer_dia_sobre_o_roteiro_vencido():
    a5 = metricas.aderencia_mes(L, FV, "2026-10-05").iloc[0]                  # vencidas: lojas 1 e 2; só a 1 foi visitada até 05/10
    a7 = metricas.aderencia_mes(L, FV, "2026-10-07").iloc[0]                  # vencidas: 1, 2, 3; a 2 foi visitada em 07/10 (fora do dia) e CONTA (D-03)
    assert (a5.ROTEIRO_VENCIDO, a5.VISITADAS_NO_MES) == (2, 1) and (a7.ROTEIRO_VENCIDO, a7.VISITADAS_NO_MES, a7.PCT_ADERENCIA_MES) == (3, 3, 100.0)


def test_visita_vale_em_qualquer_dia_da_semana_planejada_ate_a_data():
    """D-54. Semanas de outubro: S1 = 01..07, S2 = 08..14. Loja 2 (rota 05/10) visitada em 07/10: mesma semana, DEPOIS do dia, conta
    a partir de 07/10. Extra: loja 4 (rota 09/10, S2) visitada em 08/10, ANTES do dia e na mesma semana: conta; loja 3 (rota 06/10, S1)
    visitada também em 13/10: segue na semana (06/10) e entra 1 vez em fora da semana no período que contém 13/10."""
    k6 = metricas.kpis(L, FV, FP, pd.date_range("2026-10-01", "2026-10-06")).iloc[0]
    k7 = metricas.kpis(L, FV, FP, pd.date_range("2026-10-01", "2026-10-07")).iloc[0]
    assert (k6.ROTEIRO, k6.VISITADAS_NA_SEMANA, k7.ROTEIRO, k7.VISITADAS_NA_SEMANA, k7.FORA_DA_SEMANA) == (3, 2, 3, 3, 0)   # o corte e o dia selecionado
    base = FV[FV.COD_CLIENTE == "3"].iloc[[0]]
    extra = pd.concat([base.assign(COD_CLIENTE="4", DATA=T("2026-10-08"), NO_DIA_DA_ROTA=False),
                       base.assign(DATA=T("2026-10-13"), NO_DIA_DA_ROTA=False)], ignore_index=True)
    fv2 = pd.concat([FV, extra], ignore_index=True)
    s2 = metricas.kpis(L, fv2, FP, pd.date_range("2026-10-08", "2026-10-14")).iloc[0]         # semana S2: roteiro = loja 4
    m14 = metricas.kpis(L, fv2, FP, pd.date_range("2026-10-01", "2026-10-14")).iloc[0]
    assert (s2.ROTEIRO, s2.VISITADAS_NA_SEMANA, s2.FORA_DA_SEMANA) == (1, 1, 1)                 # fora da semana = a loja 3 em 13/10
    assert (m14.ROTEIRO, m14.VISITADAS_NA_SEMANA, m14.FORA_DA_SEMANA, m14.SEM_CONTATO) == (4, 4, 1, 0)
    k8 = metricas.kpis(L, fv2, FP, pd.date_range("2026-10-01", "2026-10-08")).iloc[0]
    assert (k8.ROTEIRO, k8.VISITADAS_NA_SEMANA) == (3, 3)                                       # loja 4 ainda nao vencida em 08/10


def test_fora_da_semana_separa_antecipada_e_atrasada():
    """D-67, revista pela D-76. Semanas: S1 = 01..07, S2 = 08..14. Loja 4 (rota 09/10, S2) visitada em 02/10: ANTECIPADA. Antes de
    vencer, entra só no total (ANTECIPADAS_FUTURAS), fora do roteiro; vencida e sem visita na S2, é antecipada DO ROTEIRO, em qualquer
    período que tenha a rota dela. Loja 3 (rota 06/10, S1) visitada na S1 e também em 13/10: a visita na semana PREVALECE (não é atrasada)."""
    base = FV[FV.COD_CLIENTE == "3"].iloc[[0]]
    extra = pd.concat([base.assign(COD_CLIENTE="4", DATA=T("2026-10-02"), NO_DIA_DA_ROTA=False),
                       base.assign(DATA=T("2026-10-13"), NO_DIA_DA_ROTA=False)], ignore_index=True)
    fv2 = pd.concat([FV, extra], ignore_index=True)
    k7 = metricas.kpis(L, fv2, FP, pd.date_range("2026-10-01", "2026-10-07")).iloc[0]
    assert (k7.ROTEIRO, k7.FORA_DA_SEMANA, k7.FORA_ANTES_DA_SEMANA, k7.FORA_DEPOIS_DA_SEMANA) == (3, 1, 1, 0)   # loja 4 fora das 3 vencidas
    assert (k7.ANTECIPADAS_ROTEIRO, k7.ANTECIPADAS_FUTURAS, k7.SEM_ATENDIMENTO) == (0, 1, 0)
    m14 = metricas.kpis(L, fv2, FP, pd.date_range("2026-10-01", "2026-10-14")).iloc[0]
    assert (m14.FORA_DA_SEMANA, m14.FORA_ANTES_DA_SEMANA, m14.FORA_DEPOIS_DA_SEMANA, m14.ANTECIPADAS_ROTEIRO, m14.ANTECIPADAS_FUTURAS) == (2, 1, 0, 1, 0)
    s2 = metricas.kpis(L, fv2, FP, pd.date_range("2026-10-08", "2026-10-14")).iloc[0]          # roteiro da S2 = loja 4: o 1º check-in (02/10) decide
    assert (s2.ROTEIRO, s2.FORA_ANTES_DA_SEMANA, s2.FORA_DEPOIS_DA_SEMANA) == (1, 1, 0)
    por = metricas.kpis(L, fv2, FP, pd.date_range("2026-10-01", "2026-10-14"), por="COD_VENDEDOR")
    assert (por.FORA_ANTES_DA_SEMANA.sum(), por.FORA_DEPOIS_DA_SEMANA.sum()) == (1, 0)
    loja_dupla = pd.concat([fv2, base.assign(DATA=T("2026-10-01"), COD_CLIENTE="4", NO_DIA_DA_ROTA=False),
                            base.assign(COD_CLIENTE="4", DATA=T("2026-10-20"), NO_DIA_DA_ROTA=False)], ignore_index=True)
    md = metricas.kpis(L, loja_dupla, FP, pd.date_range("2026-10-01", "2026-10-31")).iloc[0]   # loja 4 antes E depois: vale o 1º check-in
    assert (md.FORA_DA_SEMANA, md.FORA_ANTES_DA_SEMANA, md.FORA_DEPOIS_DA_SEMANA) == (2, 1, 0)


def test_d76_cada_loja_do_roteiro_numa_situacao_so_e_as_partes_somam_o_roteiro():
    """D-76. Loja 2 (rota 05/10, S1) sem a visita de 07/10 e visitada só em 13/10: ATRASADA. Loja 4 (rota 09/10, S2) sem visita: SEM
    ATENDIMENTO. Na semana + antecipadas do roteiro + atrasadas + sem atendimento = roteiro, no total e por vendedor."""
    base = FV[FV.COD_CLIENTE == "2"]
    fv3 = pd.concat([FV[FV.COD_CLIENTE != "2"], base.iloc[[0]].assign(DATA=T("2026-10-13"), NO_DIA_DA_ROTA=False)], ignore_index=True)
    for dias in (pd.date_range("2026-10-01", "2026-10-14"), pd.date_range("2026-10-01", "2026-10-31"), pd.date_range("2026-10-08", "2026-10-14")):
        for por in (None, "COD_VENDEDOR"):
            k = metricas.kpis(L, fv3, FP, dias, por=por)
            assert (k.VISITADAS_NA_SEMANA + k.ANTECIPADAS_ROTEIRO + k.FORA_DEPOIS_DA_SEMANA + k.SEM_ATENDIMENTO == k.ROTEIRO).all()
            assert (k.FORA_ANTES_DA_SEMANA == k.ANTECIPADAS_ROTEIRO + k.ANTECIPADAS_FUTURAS).all()
    m = metricas.kpis(L, fv3, FP, pd.date_range("2026-10-01", "2026-10-14")).iloc[0]
    assert (m.ROTEIRO, m.FORA_DEPOIS_DA_SEMANA, m.SEM_ATENDIMENTO, m.ANTECIPADAS_ROTEIRO) == (4, 1, 1, 0)
    m7 = metricas.kpis(L, fv3, FP, pd.date_range("2026-10-01", "2026-10-07")).iloc[0]          # em 07/10 a loja 2 ainda não tinha visita
    assert (m7.ROTEIRO, m7.FORA_DEPOIS_DA_SEMANA, m7.SEM_ATENDIMENTO) == (3, 0, 1)


def test_cliente_fora_da_rota_fica_na_fato_marcado_e_nao_entra_em_indicador():
    v9 = FV[FV.COD_CLIENTE == "9"].iloc[0]
    assert not v9.NA_ROTA and "9" not in set(L.COD_CLIENTE) and M["FATO_PEDIDO"].query("COD_CLIENTE == '8'").NA_ROTA.iloc[0] == False   # noqa: E712
    assert set(M["DIM_CLIENTE"].COD_CLIENTE) >= {"8", "9"}


def test_jornada_usa_o_login_e_o_diario_fecha_com_os_kpis():
    j = metricas.jornada_dia(FV); d5 = j[j.DATA == T("2026-10-05")].iloc[0]
    assert d5.COD_VENDEDOR == "101" and d5.PRIMEIRA_ENTRADA == T("2026-10-05 09:00") and d5.ULTIMA_SAIDA == T("2026-10-05 15:05") and d5.TEMPO_MEDIO_LOJA_MIN == 30.0
    di = metricas.diario_vendedor(L, FV, FP)
    assert di.ROTEIRO.sum() == 4 and di.TEL_ROTEIRO.sum() == 1 and di.VISITADAS_NO_DIA.sum() == 2


M["DIM_VENDEDOR"]["N3_NOME"] = ["MARCO", "ANDERSON"]
V_SUP = {"NIVEL": "N3", "COD": "2110", "ROTULO": "2110 - S - MARCO", "NOME": "MARCO", "N3_CODS": ["2110"]}
V_TEL = {"NIVEL": "N3", "COD": "2310", "ROTULO": "2310 - S - ANDERSON", "NOME": "ANDERSON", "N3_CODS": ["2310"]}
V_HEAD = {"NIVEL": "N1", "COD": "20", "ROTULO": "20 - ATACADO - HEAD", "NOME": "HEAD", "N3_CODS": ["2110", "2310"]}
PP = painel.preparar(M, L, T("2026-10-07"))
DV = M["DIM_VENDEDOR"]


def test_painel_so_leva_a_visao_e_os_cards_fecham_com_a_lista():
    """Recorte físico (D-05): o painel do supervisor 2110 não contém a loja 5 (supervisor 2310) nem o vendedor 136."""
    J = painel.montar(PP, DV, V_SUP, "07/10/2026 08:00")
    painel.validar(J, PP, DV, V_SUP)                                          # levanta PainelInvalido se cards != lista ou se houver vazamento
    assert {l[0] for l in J["lojas"]} == {"1", "2", "3", "4"} and [x["cod"] for x in J["vend"]] == ["101"] and len(J["sups"]) == 1
    assert [d["lab"] for d in J["dias"]] == ["05/10", "06/10", "09/10"] and [d["futuro"] for d in J["dias"]] == [False, False, True]
    C = {c: i for i, c in enumerate(J["cols"])}
    mes_0610 = J["agg"]["mes"][1][0]          # mês do 06/10, vendedor 101: o dia mais recente vai até os dados, 07/10 (P-22)
    assert (mes_0610[C["ROTEIRO"]], mes_0610[C["VISITADAS_NA_SEMANA"]], mes_0610[C["COM_PEDIDO"]], mes_0610[C["VALOR_PEDIDOS"]]) == (3, 3, 1, 100.0)      # loja 2 visitada em 07/10; sem o Bloqueado (D-33)
    assert J["agg"]["mes"][0][0][C["VISITADAS_NA_SEMANA"]] == 1 and J["dias"][1]["df"] == 7                 # o 05/10 não muda
    assert {"VISITADAS_NA_SEMANA", "FORA_DA_SEMANA", "VISITA_E_PEDIDO", "SEM_CONTATO"} <= set(J["cols"])     # D-54: o detalhe dos cards depende delas
    assert {"FORA_ANTES_DA_SEMANA", "FORA_DEPOIS_DA_SEMANA"} <= set(J["cols"])                              # D-67: card, gráfico, tabelas e Excel
    assert "QTD_SOLICITADA" not in J["cols"] and J["horarios"][0][0] == ["09:00", "15:05"]     # D-35: o painel leva o valor; a quantidade saiu


def test_vazamento_e_detectado():
    J = painel.montar(PP, DV, V_HEAD, "x")                                    # dados do head apresentados como se fossem do supervisor
    try:
        painel.validar(J, PP, DV, V_SUP)
    except painel.PainelInvalido as e:
        assert "VAZAMENTO" in str(e)
    else:
        raise AssertionError("o painel com lojas de outra supervisao passou na validacao")


def test_paineis_dos_supervisores_somam_o_do_head():
    Js = {v["ROTULO"]: painel.montar(PP, DV, v, "x") for v in (V_SUP, V_TEL, V_HEAD)}
    tot = {r: painel.totais(j) for r, j in Js.items()}
    assert painel.conferir_niveis(tot, [V_SUP, V_TEL, V_HEAD]) == []
    assert tot[V_HEAD["ROTULO"]]["LOJAS"] == 5 and tot[V_TEL["ROTULO"]]["TEL_ROTEIRO"] == 1 and tot[V_SUP["ROTULO"]]["ROTEIRO"] == 3
    tot[V_SUP["ROTULO"]]["ROTEIRO"] += 1                                      # um supervisor "inflado" tem de ser acusado
    assert any("ROTEIRO" in e for e in painel.conferir_niveis(tot, [V_SUP, V_TEL, V_HEAD]))
    assert painel.conferir_niveis({V_HEAD["ROTULO"]: tot[V_HEAD["ROTULO"]]}, [V_SUP, V_TEL, V_HEAD])       # supervisor ausente: nao confere em silencio


def test_painel_leva_o_gerente_de_cada_supervisor():
    """D-75: o gráfico/tabela por hierarquia (Total -> gerente -> supervisor -> executivo) precisa do N2 de cada supervisor."""
    J = painel.montar(PP, DV, V_HEAD, "x")
    painel.validar(J, PP, DV, V_HEAD)
    assert [g["cod"] for g in J["gers"]] == ["21000", "23000"] and [g["nome"] for g in J["gers"]] == ["G - A", "G - B"]
    assert {s["cod"]: J["gers"][s["ger"]]["cod"] for s in J["sups"]} == {"2110": "21000", "2310": "23000"}
    assert painel.juntar([J])["meses"][0]["gers"] == J["gers"]                # o bloco do mês leva os gerentes ao HTML
    Js = painel.montar(PP, DV, V_SUP, "x")
    assert [g["cod"] for g in Js["gers"]] == ["21000"] and Js["sups"][0]["ger"] == 0
    errado = {**J, "sups": [{**s, "ger": 1 - s["ger"]} for s in J["sups"]]}  # supervisor pendurado no gerente errado tem de ser acusado
    try:
        painel.validar(errado, PP, DV, V_HEAD)
    except painel.PainelInvalido as e:
        assert "gerente" in str(e)
    else:
        raise AssertionError("supervisor com gerente errado passou na validacao")


def test_calendario_ciclo_vem_das_datas_da_rota():
    cal = calendario.gerar(M["FATO_ROTA_PLANEJADA"])
    assert len(cal) == 31 and cal.DIA_DE_ROTA.sum() == 3 and cal[cal.DATA == T("2026-10-09")].N_DIA_CICLO.iloc[0] == 3
    assert not cal[cal.DATA == T("2026-10-10")].DIA_UTIL.iloc[0]


def _com_cfg(secao: str, chave: str, valor, fn):
    antes = CFG[secao][chave]
    CFG[secao][chave] = valor
    try:
        return fn()
    finally:
        CFG[secao][chave] = antes


def test_semana_do_mes_ou_de_segunda_conforme_o_config():
    """D-44: faixa_do_mes = S1 dias 1-7, S2 8-14 ... (a S4 vai ate o fim do mes); segunda = regra original da D-02."""
    cal = _com_cfg("calendario", "semana", "faixa_do_mes", lambda: calendario.gerar(M["FATO_ROTA_PLANEJADA"]))
    d = cal.set_index("DATA")
    assert (d.loc[T("2026-10-07"), "SEMANA_NOME"], d.loc[T("2026-10-07"), "SEMANA_INICIO"]) == ("S1", T("2026-10-01"))
    assert (d.loc[T("2026-10-08"), "SEMANA_NOME"], d.loc[T("2026-10-31"), "SEMANA_NOME"], d.loc[T("2026-10-31"), "SEMANA_INICIO"]) == ("S2", "S4", T("2026-10-22"))
    cal = _com_cfg("calendario", "semana", "segunda", lambda: calendario.gerar(M["FATO_ROTA_PLANEJADA"]))
    d = cal.set_index("DATA")
    assert d.loc[T("2026-10-07"), "SEMANA_INICIO"] == T("2026-10-05") and pd.isna(d.loc[T("2026-10-07"), "SEMANA_NOME"])


def test_semana_do_gui_segunda_a_domingo_com_o_inicio_do_mes_na_s1():
    """D-60: semana do Gui = segunda a domingo; a semana incompleta do inicio do mes entra na S1 e o que passar da S4 fica na S4.
    Conferido contra a coluna 'Semana de atendimento' da rota de out/26 (3.119 linhas, 100% iguais)."""
    def fx(mes):
        return _com_cfg("calendario", "semana", "semana_do_gui", lambda: [(f["nome"], f["de"], f["ate"]) for f in calendario.faixas_mes(mes)])
    assert fx("2026-10") == [("S1", 1, 11), ("S2", 12, 18), ("S3", 19, 25), ("S4", 26, 31)]      # comeca na quinta
    assert fx("2026-09") == [("S1", 1, 13), ("S2", 14, 20), ("S3", 21, 27), ("S4", 28, 30)]      # comeca na terca
    assert fx("2027-02") == [("S1", 1, 7), ("S2", 8, 14), ("S3", 15, 21), ("S4", 22, 28)]        # comeca na segunda
    assert fx("2027-03") == [("S1", 1, 7), ("S2", 8, 14), ("S3", 15, 21), ("S4", 22, 31)]        # 5a semana entra na S4
    cal = _com_cfg("calendario", "semana", "semana_do_gui", lambda: calendario.gerar(M["FATO_ROTA_PLANEJADA"]))
    d = cal.set_index("DATA")
    assert (d.loc[T("2026-10-09"), "SEMANA_NOME"], d.loc[T("2026-10-09"), "SEMANA_INICIO"], d.loc[T("2026-10-09"), "SEMANA_FIM"]) == ("S1", T("2026-10-01"), T("2026-10-11"))
    assert (d.loc[T("2026-10-12"), "SEMANA_NOME"], d.loc[T("2026-10-31"), "SEMANA_INICIO"]) == ("S2", T("2026-10-26"))
    s = _com_cfg("calendario", "semana", "semana_do_gui",
                 lambda: calendario.semana_da_data(pd.Series([T("2026-10-02"), T("2026-10-13"), T("2026-09-29")])).tolist())
    assert s == ["S1", "S2", "S4"]


def test_semana_pelo_arquivo_da_rota_define_as_faixas_do_mes():
    """D-61: com semana_pelo_arquivo, as faixas saem da 'Semana de atendimento' da rota (set/26 da planilha: S1 1-6, S2 7-13, S3 14-20,
    S4 21-30); semana faltando ou fora de ordem aborta; sem a coluna, vale a regra do config."""
    def rota(pares):
        return pd.DataFrame({"ANO_MES": "2026-09", "COD_CLIENTE": [str(i) for i in range(len(pares))],
                             "DATA_ROTA": [T(d) for d, _ in pares], "SEMANA_ROTA": pd.array([s for _, s in pares], dtype="string")})
    ok = rota([("2026-09-02", "S1"), ("2026-09-04", "S1"), ("2026-09-08", "S2"), ("2026-09-11", "S2"), ("2026-09-14", "S3"),
               ("2026-09-21", "S4"), ("2026-09-30", "S4")])
    def com(fn):
        return _com_cfg("calendario", "semana", "semana_do_gui", lambda: _com_cfg("calendario", "semana_pelo_arquivo", True, fn))
    try:
        fx = com(lambda: calendario.definir_pela_rota(ok))
        assert [(f["nome"], f["de"], f["ate"]) for f in fx["2026-09"]] == [("S1", 1, 6), ("S2", 7, 13), ("S3", 14, 20), ("S4", 21, 30)]
        assert com(lambda: calendario.semana_da_data(pd.Series([T("2026-09-07"), T("2026-09-21")])).tolist()) == ["S2", "S4"]
        assert _aborta(lambda: com(lambda: calendario.definir_pela_rota(ok[ok["SEMANA_ROTA"] != "S3"])))           # semana faltando
        ruim = ok.copy(); ruim.loc[2, "DATA_ROTA"] = T("2026-09-03")                                                # S2 antes do fim da S1
        assert _aborta(lambda: com(lambda: calendario.definir_pela_rota(ruim)))
        assert com(lambda: calendario.definir_pela_rota(ok.assign(SEMANA_ROTA=pd.array([None] * len(ok), dtype="string")))) == {}
    finally:
        calendario._FAIXAS_ARQUIVO.clear()


def _aborta(fn) -> bool:
    try:
        fn()
    except SystemExit:
        return True
    return False


def test_pesos_do_sellin_mal_declarados_abortam():
    """D-44: os pesos vivem no config e sao conferidos — soma diferente de 100, semana sem peso ou faixa com buraco abortam."""
    calendario.conferir_config()                                               # o config do projeto passa
    assert _aborta(lambda: _com_cfg("metas_sellin", "pesos", {"S1": 30, "S2": 30, "S3": 20, "S4": 10}, calendario.conferir_config))
    assert _aborta(lambda: _com_cfg("metas_sellin", "pesos", {"S1": 50, "S2": 50}, calendario.conferir_config))
    buraco = [{"nome": "S1", "de": 1, "ate": 7}, {"nome": "S2", "de": 9, "ate": 14}, {"nome": "S3", "de": 15, "ate": 21}, {"nome": "S4", "de": 22, "ate": 31}]
    assert _aborta(lambda: _com_cfg("calendario", "semanas_do_mes", buraco, calendario.conferir_config))
    assert _com_cfg("metas_sellin", "pesos_por_mes", {"2026-10": {"S1": 40, "S2": 30, "S3": 20, "S4": 10}},
                    lambda: calendario.pesos("2026-10")) == {"S1": 40.0, "S2": 30.0, "S3": 20.0, "S4": 10.0}


def test_d79_mes_so_ate_a_s3():
    """D-79 (01/12/2026): dez/26 so ate a S3 (`calendario.semanas_por_mes`). A rota sem S4 nao aborta, a S3 vai ao fim do mes,
    os pesos do mes sao S1..S3; semana fora da ordem ou mes sem pesos proprios abortam; os outros meses seguem com S1..S4."""
    dez = pd.DataFrame({"ANO_MES": "2026-12", "COD_CLIENTE": ["1", "2", "3", "4"],
                        "DATA_ROTA": [T("2026-12-01"), T("2026-12-08"), T("2026-12-14"), T("2026-12-18")],
                        "SEMANA_ROTA": pd.array(["S1", "S2", "S3", "S3"], dtype="string")})
    def com(fn):
        return _com_cfg("calendario", "semana", "semana_do_gui", lambda: _com_cfg("calendario", "semana_pelo_arquivo", True, fn))
    try:
        fx = com(lambda: calendario.definir_pela_rota(dez))
        assert [(f["nome"], f["de"], f["ate"]) for f in fx["2026-12"]] == [("S1", 1, 6), ("S2", 7, 13), ("S3", 14, 31)]
        assert com(lambda: calendario.semana_da_data(pd.Series([T("2026-12-22"), T("2026-12-31")])).tolist()) == ["S3", "S3"]
    finally:
        calendario._FAIXAS_ARQUIVO.clear()
    sem_cfg = lambda: _com_cfg("calendario", "semanas_por_mes", {}, lambda: com(lambda: calendario.definir_pela_rota(dez)))
    assert _aborta(sem_cfg)                                                    # sem a excecao, a rota sem S4 aborta (como antes)
    calendario._FAIXAS_ARQUIVO.clear()
    assert [(f["nome"], f["de"], f["ate"]) for f in _com_cfg("calendario", "semana", "faixa_do_mes", lambda: calendario.faixas_mes("2026-12"))] == \
        [("S1", 1, 7), ("S2", 8, 14), ("S3", 15, 31)]
    assert calendario.pesos("2026-12") == {"S1": 40.0, "S2": 40.0, "S3": 20.0} and calendario.nomes_mes("2026-11") == ["S1", "S2", "S3", "S4"]
    assert _aborta(lambda: _com_cfg("calendario", "semanas_por_mes", {"2026-12": ["S1", "S3"]}, calendario.conferir_config))
    assert _aborta(lambda: _com_cfg("calendario", "semanas_por_mes", {"2027-01": ["S1", "S2", "S3"]}, calendario.conferir_config))
    assert _aborta(lambda: _com_cfg("metas_sellin", "pesos_por_mes", {"2026-12": {"S1": 30, "S2": 30, "S3": 20, "S4": 20}}, calendario.conferir_config))
    assert painel._pesos_do_dia(calendario.pesos("2026-12"), "S3") == (20.0, 100.0)


# sell-in sintetico: orcado das lojas 1..5 (a 99 esta fora da rota e nao entra), faturado com uma devolucao, carteira de hoje
SI = {"cliente": pd.DataFrame({"COD_CLIENTE": ["1", "2", "3", "4", "5", "99"], "ORCADO": [100.0, 100.0, 0.0, 200.0, 100.0, 1000.0],
                               "RECEITA_LY": [80.0, 0.0, None, 40.0, 10.0, 999.0]}),
      "faturado": pd.DataFrame({"COD_CLIENTE": ["1", "1", "4", "99"], "RECEITA": [50.0, -10.0, 30.0, 500.0],
                                "DATA_FATURAMENTO": pd.to_datetime(["2026-10-05", "2026-10-08", "2026-10-06", "2026-10-05"])}),
      "carteira": pd.DataFrame({"COD_CLIENTE": ["2", "5", "99"], "CARTEIRA": [40.0, 20.0, 700.0]})}


def test_sellin_so_lojas_da_rota_com_meta_pelos_pesos_das_semanas():
    """D-44, pesos S1 30 · S2 30 · S3 20 · S4 20: em 06/10 (S1) a meta do mes e 30% do orcado; em 09/10 (S2), 60% (semana em andamento
    conta inteira). A semana e a do mes (S2 = 08 a 14/10). Devolucao entra como o BI traz; loja fora da rota nao entra."""
    PS = _com_cfg("calendario", "semana", "faixa_do_mes", lambda: _com_cfg(
        "metas_sellin", "pesos", {"S1": 30, "S2": 30, "S3": 20, "S4": 20}, lambda: painel.preparar(M, L, T("2026-10-07"), SI)))
    C = {c: i for i, c in enumerate(painel.COLS)}
    m6, m9, s9 = (PS["agg"][e][i].loc["101"] for e, i in (("mes", 1), ("mes", 2), ("sem", 2)))
    assert (m6["LOJAS_SI"], m6["ORCADO_SI"], m6["META_SI"], m6["FATURADO_SI"], m6["CARTEIRA_SI"], m6["LOJAS_FATURADAS_SI"]) == (4, 400, 120, 80, 40, 2)
    assert (m9["META_SI"], m9["FATURADO_SI"]) == (240, 70) and (s9["META_SI"], s9["FATURADO_SI"], s9["CARTEIRA_SI"], s9["LOJAS_FATURADAS_SI"]) == (120, -10, 0, 0)
    assert PS["agg"]["mes"][1].loc["136"]["CARTEIRA_SI"] == 20 and "FATURADO_SI" in C
    # D-56: LY = mes inteiro do ano anterior, so lojas da rota (a 99 fica fora; LY vazio = 0), o mesmo em qualquer dia do mes
    assert (m6["LY_SI"], m9["LY_SI"], PS["agg"]["mes"][1].loc["136"]["LY_SI"]) == (120, 120, 10) and "LY_SI" in C
    # D-71: positivada = faturado > 0 OU carteira > 0 (carteira so no Mes); base LY = lojas com LY > 0; meta = base x 1,15
    t136 = PS["agg"]["mes"][1].loc["136"]
    assert (m6["POSITIVADAS_SI"], m6["LOJAS_LY_SI"], round(m6["META_POSITIVACAO_SI"], 2)) == (3, 2, 2.3)      # lojas 1 e 4 faturadas + 2 so carteira
    assert (m9["POSITIVADAS_SI"], s9["POSITIVADAS_SI"]) == (3, 0)                                          # na semana S2 so a devolucao da loja 1
    # com a carteira (foto do export) vai o faturado do mes INTEIRO ate o export, em qualquer dia: em 06/10 ja conta a devolucao de 08/10
    assert (m6["FATURADO_FOTO_SI"], m6["LOJAS_FATURADAS_FOTO_SI"], s9["FATURADO_FOTO_SI"]) == (70, 2, 0) and m6["FATURADO_SI"] == 80
    assert (t136["POSITIVADAS_SI"], t136["LOJAS_LY_SI"], round(t136["META_POSITIVACAO_SI"], 2)) == (1, 1, 1.15)
    assert _com_cfg("painel", "positivacao", {"crescimento_pct": 20}, lambda: metricas.sellin(L[L["ANO_MES"] == "2026-10"], SI, pd.date_range("2026-10-01", "2026-10-06"), 30, True)
                    ).set_index("COD_VENDEDOR").loc["101", "META_POSITIVACAO_SI"] == 2 * 1.2
    for c in ("POSITIVADAS_SI", "LOJAS_LY_SI", "META_POSITIVACAO_SI"):
        assert c in C
    # faixa de semanas (D-47 ajuste): em 06/10 (S1) nao ha faixa anterior; em 09/10 (S2) a faixa S1-S2 = S1 (ate 07/10) + S2 no que e somavel
    fx6, fx9 = PS["agg"]["fx"][1], PS["agg"]["fx"][2]
    assert fx6 == {} and list(fx9) == ["S1"]
    f = fx9["S1"].loc["101"]
    s1 = PS["agg"]["sem"][1].loc["101"]                                         # semana S1 ate 06/10 (ultimo dia de rota da S1)
    s2 = PS["agg"]["sem"][2].loc["101"]                                         # semana S2 ate 09/10
    assert f["ROTEIRO"] == s1["ROTEIRO"] + s2["ROTEIRO"] == 4 and f["FATURADO_SI"] == s1["FATURADO_SI"] + s2["FATURADO_SI"] == 70
    assert f["META_SI"] == 400 * 0.60 and f["META_SI"] == s1["META_SI"] + s2["META_SI"]
    Js = {v["ROTULO"]: painel.montar(PS, DV, v, "x") for v in (V_SUP, V_TEL, V_HEAD)}
    for v in (V_SUP, V_TEL, V_HEAD):
        painel.validar(Js[v["ROTULO"]], PS, DV, v)                            # faturado dos cards = faturado da lista de lojas
    tot = {r: painel.totais(j) for r, j in Js.items()}
    assert painel.conferir_niveis(tot, [V_SUP, V_TEL, V_HEAD]) == [] and tot[V_HEAD["ROTULO"]]["ORCADO_SI"] == 500 and tot[V_HEAD["ROTULO"]]["LY_SI"] == 130
    J = Js[V_HEAD["ROTULO"]]
    # D-59: meta do mes e LY por loja na lista de lojas (a 99, fora da rota, nao entra) e somando o mesmo que os cards
    por_loja = {l[0]: (l[9], l[10]) for l in J["lojas"]}
    assert por_loja["1"] == (100, 80) and por_loja["3"] == (0, 0) and "99" not in por_loja
    assert sum(l[9] for l in J["lojas"]) == 500 and sum(l[10] for l in J["lojas"]) == 130
    J["lojas"][0][9] += 50
    try:
        painel.validar(J, PS, DV, V_HEAD)
        raise AssertionError("meta da lista de lojas diferente da dos cards deveria abortar")
    except painel.PainelInvalido as e:
        assert "meta do mes" in str(e)
    J["lojas"][0][9] -= 50
    assert J["meta"]["sellin"]["pesos"]["S1"] == 30 and [(d["sem"], d["peso_acum"]) for d in J["dias"]] == [("S1", 30), ("S1", 30), ("S2", 60)]


def test_d52_orcado_vem_do_arquivo_de_metas_e_cobre_loja_que_o_export_nao_traz():
    """D-52: com a meta do arquivo compartilhado no mes, o orcado da loja sai dela (inclusive a loja que o export do BI nao traz);
    sem ela, vale o orcado do BI (regra da D-44)."""
    lojas = pd.DataFrame({"COD_CLIENTE": ["1", "2"], "COD_VENDEDOR": ["101", "101"]})
    si = {"cliente": pd.DataFrame({"COD_CLIENTE": ["1"], "ORCADO": [100.0]}),
          "faturado": pd.DataFrame({"COD_CLIENTE": pd.Series(dtype="string"), "RECEITA": pd.Series(dtype=float),
                                    "DATA_FATURAMENTO": pd.Series(dtype="datetime64[ns]")}),
          "carteira": pd.DataFrame({"COD_CLIENTE": pd.Series(dtype="string"), "CARTEIRA": pd.Series(dtype=float)})}
    bi = metricas.sellin(lojas, si, [], 100, False).set_index("COD_VENDEDOR").loc["101"]
    assert bi["ORCADO_SI"] == 100
    si["meta"] = pd.DataFrame({"COD_CLIENTE": ["1", "2", "3"], "ORCADO": [100.0, 50.0, 999.0]})     # 3 = fora da rota, nao entra
    arq = metricas.sellin(lojas, si, [], 100, False).set_index("COD_VENDEDOR").loc["101"]
    assert (arq["ORCADO_SI"], arq["META_SI"], arq["LOJAS_SI"]) == (150, 150, 2)


def test_d66_ultimo_dia_de_rota_leva_o_faturado_ate_o_fim_dos_dados():
    """D-66: última rota em 09/10 e dados até 31/10: mês e semana do último dia pegam o faturado depois dele; o escopo dia não."""
    fat = pd.concat([SI["faturado"], SI["faturado"].iloc[[0]].assign(DATA_FATURAMENTO=T("2026-10-31"), RECEITA=1000.0)], ignore_index=True)
    si = {"cliente": SI["cliente"], "carteira": SI["carteira"], "faturado": fat}
    prep = lambda ate: _com_cfg("calendario", "semana", "faixa_do_mes", lambda: painel.preparar(M, L, T(ate), si))   # noqa: E731
    P31, P09 = prep("2026-10-31"), prep("2026-10-09")
    cod = fat.loc[len(fat) - 1, "COD_CLIENTE"]
    v = L.loc[L.COD_CLIENTE == cod, "COD_VENDEDOR"].iloc[0]
    assert P31["agg"]["mes"][-1].loc[v]["FATURADO_SI"] - P09["agg"]["mes"][-1].loc[v]["FATURADO_SI"] == 1000
    assert P31["agg"]["dia"][-1].loc[v]["FATURADO_SI"] == P09["agg"]["dia"][-1].loc[v]["FATURADO_SI"]
    assert P31["agg"]["mes"][0].loc[v]["FATURADO_SI"] == P09["agg"]["mes"][0].loc[v]["FATURADO_SI"]    # dia de rota anterior nao muda
    J = painel.montar(P31, DV, V_HEAD, "x")
    assert (J["dias"][-1]["dm"], J["dias"][-1]["df"], J["dias"][0]["df"]) == (9, 31, J["dias"][0]["dm"])
    painel.validar(J, P31, DV, V_HEAD)


def test_p22_dia_de_rota_mais_recente_vai_ate_os_dados_sem_passar_da_semana():
    """D-71/P-22: rotas em 05, 06 e 09/10. Dados até 07/10: o dia 06 (o mais recente) leva o faturado de 07/10 no mês e na
    semana (S1 vai até 07). Dados até 08/10: o mês leva o de 08/10, a semana S1 não; o dia 09 segue futuro e o 05 não muda."""
    cod = SI["faturado"]["COD_CLIENTE"].iloc[0]
    v = L.loc[L.COD_CLIENTE == cod, "COD_VENDEDOR"].iloc[0]
    for ate in ("2026-10-07", "2026-10-08"):
        extra = SI["faturado"].iloc[[0]].assign(DATA_FATURAMENTO=T(ate), RECEITA=1000.0)
        si = {"cliente": SI["cliente"], "carteira": SI["carteira"], "faturado": pd.concat([SI["faturado"], extra], ignore_index=True)}
        sem_extra = {"cliente": SI["cliente"], "carteira": SI["carteira"], "faturado": SI["faturado"]}
        P1, P0 = (_com_cfg("calendario", "semana", "faixa_do_mes", lambda s=s: painel.preparar(M, L, T(ate), s)) for s in (si, sem_extra))
        dif = {e: P1["agg"][e][1].loc[v]["FATURADO_SI"] - P0["agg"][e][1].loc[v]["FATURADO_SI"] for e in ("dia", "sem", "mes")}
        assert dif == {"dia": 0, "sem": 1000 if ate == "2026-10-07" else 0, "mes": 1000}, (ate, dif)
        assert P1["agg"]["mes"][0].loc[v]["FATURADO_SI"] == P0["agg"]["mes"][0].loc[v]["FATURADO_SI"]   # 05/10 nao muda
        J = painel.montar(P1, DV, V_HEAD, "x")
        assert [(d["dm"], d["df"], d["futuro"]) for d in J["dias"]] == [(5, 5, False), (6, T(ate).day, False), (9, 9, True)]
        painel.validar(J, P1, DV, V_HEAD)


def test_d71_faturado_ate_o_export_dos_cards_bate_com_a_lista_de_lojas():
    """D-71: no dia mais recente a tela usa o faturado do mes ate o export (FATURADO_FOTO_SI) nos cards e na aba Lojas (lista inteira
    da loja). Dados ate 07/10 com faturado em 08/10: a foto leva o 08/10; uma loja com faturado a mais na lista e acusada."""
    P = _com_cfg("calendario", "semana", "faixa_do_mes", lambda: painel.preparar(M, L, T("2026-10-07"), SI))
    J = painel.montar(P, DV, V_HEAD, "x")
    painel.validar(J, P, DV, V_HEAD)
    C = {c: i for i, c in enumerate(J["cols"])}
    assert sum(v[C["FATURADO_FOTO_SI"]] for v in J["agg"]["mes"][1]) == 70          # 50 - 10 (08/10) + 30; a loja 99 nao e da rota
    assert sum(v[C["FATURADO_SI"]] for v in J["agg"]["mes"][1]) == 80              # ate o "dados ate" (07/10): sem a devolucao de 08/10
    next(l for l in J["lojas"] if l[8])[8].append([31, 500.0])
    try:
        painel.validar(J, P, DV, V_HEAD)
    except painel.PainelInvalido as e:
        assert "export" in str(e)
    else:
        raise AssertionError("faturado da lista de lojas diferente do card passou na validacao")


def test_d66_data_da_carteira_vem_do_export_nao_do_faturado():
    """D-66: o card da carteira mostra a foto do export (ultima Data Pedido); sem data na carteira, fica vazio e a tela usa a do faturado."""
    cart = SI["carteira"].assign(DATA_PEDIDO=T("2026-11-03"))
    com = {"cliente": SI["cliente"], "carteira": cart, "faturado": SI["faturado"]}
    prep = lambda si: _com_cfg("calendario", "semana", "faixa_do_mes", lambda: painel.preparar(M, L, T("2026-10-07"), si))   # noqa: E731
    assert prep(com)["sellin"]["carteira_ate"] == "03/11/2026"
    sem = {**com, "carteira": cart.assign(DATA_PEDIDO=pd.NaT).iloc[0:0]}
    assert prep(sem)["sellin"]["carteira_ate"] is None
    assert prep(com)["sellin"]["sem_carteira"] is False and prep({**sem, "_sem": ["carteira"]})["sellin"]["sem_carteira"] is True


def test_d78_carteira_pela_previsao_de_faturamento():
    """D-78: o "Ano mes" da carteira e a previsao de faturamento. No painel de outubro so entra a carteira com previsao ate outubro
    (receita, positivacao, lista de lojas); a de novembro fica fora da conta e vai para a loja como informacao (l[12]). A data da
    foto vem do nome do arquivo. Com a chave desligada, toda a carteira conta (como antes)."""
    from rota.extract import sellin
    cart = pd.DataFrame({"ANO_MES": ["2026-10", "2026-11", "2026-10", None], "PEDIDO": ["a", "b", "c", "d"], "COD_CLIENTE": ["2", "5", "99", "4"],
                         "CARTEIRA": [40.0, 20.0, 700.0, 5.0], "DATA_PEDIDO": T("2026-10-06"), "ARQUIVO_ORIGEM": "Carteira_20261007.xlsx"})
    novo = lambda: {"2026-10": {"cliente": SI["cliente"], "faturado": SI["faturado"], "carteira": cart.copy()}}   # noqa: E731
    si = novo()
    r = sellin.separar_carteira_por_previsao(si)["2026-10"]
    assert r["futura"] == 20.0 and r["meses_futuros"] == ["2026-11"] and r["pedidos_futuros"] == 1 and r["sem_previsao"] == 1
    assert sorted(si["2026-10"]["carteira"]["COD_CLIENTE"]) == ["2", "4", "99"]                 # sem previsao (vazio) fica no mes
    assert list(si["2026-10"]["carteira_futura"]["COD_CLIENTE"]) == ["5"] and si["2026-10"]["_carteira_foto"] == "07/10/2026"
    PS = _com_cfg("calendario", "semana", "faixa_do_mes", lambda: painel.preparar(M, L, T("2026-10-07"), si["2026-10"]))
    assert PS["cart"] == {"2": 40.0, "4": 5.0} and PS["cart_fut"] == {"5": [["2026-11", 20.0]]}
    assert PS["sellin"]["carteira_ate"] == "07/10/2026"
    C = {c: i for i, c in enumerate(painel.COLS)}
    J = painel.montar(PS, DV, V_HEAD, "x")
    painel.validar(J, PS, DV, V_HEAD)                                                            # carteira dos cards = lista de lojas
    assert sum(v[C["CARTEIRA_SI"]] for v in J["agg"]["mes"][-1]) == 45.0
    lj = {l[0]: l for l in J["lojas"]}
    assert lj["5"][11] == 0.0 and lj["5"][12] == [["2026-11", 20.0]] and lj["2"][12] == []
    pos = {k: PS["agg"]["mes"][-1].loc[k]["POSITIVADAS_SI"] for k in PS["agg"]["mes"][-1].index}
    si2 = novo()
    _com_cfg("fontes", "sellin", {**CFG["fontes"]["sellin"], "carteira_pela_previsao": False}, lambda: sellin.separar_carteira_por_previsao(si2))
    assert len(si2["2026-10"]["carteira"]) == 4 and len(si2["2026-10"]["carteira_futura"]) == 0
    PS2 = _com_cfg("calendario", "semana", "faixa_do_mes", lambda: painel.preparar(M, L, T("2026-10-07"), si2["2026-10"]))
    pos2 = {k: PS2["agg"]["mes"][-1].loc[k]["POSITIVADAS_SI"] for k in PS2["agg"]["mes"][-1].index}
    assert sum(pos2.values()) == sum(pos.values()) + 1                                           # loja 5 so tinha carteira de novembro


def test_d78_carteira_com_previsao_futura_nao_avisa_meses_diferentes():
    """D-78 (26/11): carteira com meses DEPOIS dos outros arquivos (previsão de faturamento) não avisa; outra diferença segue avisando.
    Com a chave desligada, volta a regra antiga (qualquer diferença avisa)."""
    from rota.extract import sellin
    ok = {"faturado": ["2026-11"], "carteira": ["2026-11", "2026-12"]}
    assert not sellin.meses_diferentes(ok)
    assert sellin.meses_diferentes({"faturado": ["2026-11"], "carteira": ["2026-10", "2026-11"]})     # mês anterior: segue avisando
    assert sellin.meses_diferentes({"faturado": ["2026-10", "2026-11"], "carteira": ["2026-11"]})     # carteira sem um mês: segue avisando
    assert sellin.meses_diferentes({"faturado": ["2026-11"], "cliente": ["2026-10"]})
    desl = {**CFG["fontes"]["sellin"], "carteira_pela_previsao": False}
    assert _com_cfg("fontes", "sellin", desl, lambda: sellin.meses_diferentes(ok))


def test_d66_data_declarada_do_mes_corrente():
    """D-66: `painel.mes_corrente_ate` estende o mes dos dados; data de outro mes ou anterior aos dados e ignorada."""
    from rota import pipeline
    for declarada, esperado in (("2026-10-31", "2026-10-31"), ("2026-11-30", "2026-10-30"), ("2026-10-15", "2026-10-30"), (None, "2026-10-30")):
        assert _com_cfg("painel", "mes_corrente_ate", declarada, lambda: pipeline._ate_declarado(T("2026-10-30"))) == T(esperado)


def test_sellin_sem_faturamento_no_mes_nao_quebra_o_painel():
    """Virada do mes (D-48): o export de faturado pode vir sem nenhuma linha no 1º dia. O painel sai, com o carimbo 'sem faturamento'."""
    vazio = {"cliente": SI["cliente"], "carteira": SI["carteira"],
             "faturado": SI["faturado"].iloc[0:0]}
    PS = _com_cfg("calendario", "semana", "faixa_do_mes", lambda: painel.preparar(M, L, T("2026-10-07"), vazio))
    assert PS["sellin"]["ate"] == "sem faturamento no mês" and PS["fat"] == {}
    assert PS["agg"]["mes"][1].loc["101"]["FATURADO_SI"] == 0 and PS["agg"]["mes"][1].loc["101"]["ORCADO_SI"] == 400
    J = painel.montar(PS, DV, V_HEAD, "x")
    painel.validar(J, PS, DV, V_HEAD)


# ------------------------------------------------------------------ D-45: mes fechado + mes corrente no mesmo painel
def _cenario_dois_meses():
    """Setembro (fechado) + outubro (corrente). Em setembro a posicao 999 (ANTIGO, encerrada, sem login) tinha a loja 7 e a rota a
    chamava 'ANTIGO DA EPOCA'; em outubro ela nao tem lojas. A loja 1 e do 101 nos dois meses."""
    rota_out = pd.DataFrame({"ANO_MES": "2026-10", "SUPERVISOR": ["Marco"] * 4 + ["Anderson"], "COD_VENDEDOR": pd.array(["101"] * 4 + ["136"], dtype="string"),
                             "EXECUTIVO": ["FULANO"] * 4 + ["HIBRIDO"], "COD_CLIENTE": ["1", "2", "3", "4", "5"], "CANAL": ["PRESENCIAL"] * 4 + ["TELEFONE"],
                             "DATA_ROTA": pd.to_datetime(["2026-10-05", "2026-10-05", "2026-10-06", "2026-10-09", "2026-10-05"])})
    rota_set = pd.DataFrame({"ANO_MES": "2026-09", "SUPERVISOR": ["Marco", "Marco", "Marco"], "COD_VENDEDOR": pd.array(["101", "101", "999"], dtype="string"),
                             "EXECUTIVO": ["FULANO", "FULANO", "ANTIGO DA EPOCA"], "COD_CLIENTE": ["1", "2", "7"], "CANAL": "PRESENCIAL",
                             "DATA_ROTA": pd.to_datetime(["2026-09-07", "2026-09-14", "2026-09-08"])})
    rota = pd.concat([rota_set, rota_out], ignore_index=True)
    for c, v in {"CIDADE": "ITU", "NET_SALES_25": 1.0, "NET_SALES_26": 2.0, "FREQ_25": 4, "FREQ_26": 5, "VOLUME_25": 1.0, "VOLUME_26": 1.0, "ARQUIVO_ORIGEM": "r.xlsx"}.items():
        rota[c] = v
    ci = _ci([("AAA", "1", "2026-09-09 09:00", "CHECKIN"), ("AAA", "1", "2026-09-09 09:30", "CHECKOUT"),      # 07/09 e feriado (nao conta, D-32)
              ("AAA", "1", "2026-10-05 09:00", "CHECKIN"), ("AAA", "1", "2026-10-05 09:31", "CHECKOUT")])
    ped = pd.DataFrame({"ANO_MES": ["2026-09", "2026-10"], "PEDIDO": ["s1", "o1"], "COD_CLIENTE": ["2", "1"], "NOME_CLIENTE": "n",
                        "DATA_EMISSAO": pd.to_datetime(["2026-09-14", "2026-10-05"]), "SITUACAO": "Aberto", "VALOR_PEDIDO": [40.0, 100.0], "QTD_SOLICITADA": [4.0, 10.0]})
    hier = pd.DataFrame({"N1_COD": "20", "N1_ROTULO": "20 - ATACADO - HEAD", "N2_COD": ["21000", "23000", "21000"], "N2_ROTULO": ["21000 - G - A", "23000 - G - B", "21000 - G - A"],
                         "N3_COD": ["2110", "2310", "2110"], "N3_ROTULO": ["2110 - S - MARCO", "2310 - S - ANDERSON", "2110 - S - MARCO"], "N3_NOME": ["MARCO", "ANDERSON", "MARCO"],
                         "N4_COD": ["101", "136", "999"], "N4_ROTULO": ["101 - V - FULANO", "136 - V - HIBRIDO", "999 - V - ANTIGO"], "N4_NOME": ["FULANO", "HIBRIDO", "ANTIGO"],
                         "LOGIN_MERCANET": pd.array(["AAA", pd.NA, pd.NA], dtype="string"), "ENCERRADA_EM": pd.to_datetime([None, None, "2026-09-30"])})
    hier["ATIVA"] = hier["ENCERRADA_EM"].isna()
    m = modelo.construir(rota, ci, ped, hier)
    return m, metricas.loja_mes(m), hier, rota, ci


def test_mes_fechado_e_corrente_no_mesmo_painel_com_nome_da_epoca():
    m2, L2, hier2, rota2, ci2 = _cenario_dois_meses()
    prob = estrutura.conferir(hier2, rota2, ci2, mes_corrente="2026-10")
    assert not any("999" in p for p in prob)                                            # 999 encerrada: sem login e sem loja em outubro nao e problema
    assert any("999" in p for p in estrutura.conferir(hier2.drop(columns="ATIVA"), rota2[rota2.ANO_MES == "2026-10"], ci2))   # sem a marca de encerrada, acusaria
    dv2 = m2["DIM_VENDEDOR"]
    P_set = painel.preparar(m2, L2, T("2026-09-30"))
    P_out = painel.preparar(m2, L2, T("2026-10-07"))
    Js = {}
    for v in (V_SUP, V_TEL, V_HEAD):
        js = painel.montar(P_set, dv2, v, "30/09/2026 18:00", fechado=True)
        jo = painel.montar(P_out, dv2, v, "07/10/2026 08:00")
        painel.validar(js, P_set, dv2, v)
        painel.validar(jo, P_out, dv2, v)
        Js[v["ROTULO"]] = (js, jo)
    js, jo = Js[V_SUP["ROTULO"]]
    assert [x["cod"] for x in js["vend"]] == ["999", "101"] and [x["nome"] for x in js["vend"]] == ["Antigo Da Epoca", "Fulano"]   # nome da epoca (rota), em ordem alfabetica
    assert [x["cod"] for x in jo["vend"]] == ["101"] and js["meta"]["fechado"] and not jo["meta"]["fechado"]
    assert js["meta"]["dados_ate"] == "2026-09-30" and [d["lab"] for d in js["dias"]] == ["07/09", "08/09", "14/09"]
    C = {c: i for i, c in enumerate(js["cols"])}
    i101 = [x["cod"] for x in js["vend"]].index("101")
    # setembro inteiro do 101: a loja 1 (rota 07/09, S1) so foi visitada em 09/09 (S2) -> fora da semana, nao conta (D-54)
    assert [js["agg"]["mes"][2][i101][C[k]] for k in ("ROTEIRO", "VISITADAS_NA_SEMANA", "FORA_DA_SEMANA", "COM_PEDIDO")] == [2, 0, 1, 1]
    for mes_i in (0, 1):
        tot = {r: painel.totais(j[mes_i]) for r, j in Js.items()}
        assert painel.conferir_niveis(tot, [V_SUP, V_TEL, V_HEAD]) == []
    J = painel.juntar([jo, js])
    assert J["corrente"] == 1 and [x["meta"]["ano_mes"] for x in J["meses"]] == ["2026-09", "2026-10"] and J["meta"]["visao"] == V_SUP["ROTULO"]
    assert "fechado" not in J["meta"] and J["meses"][0]["meta"]["fechado"] and J["meta"]["meses_fechados"] == CFG["painel"]["meses_fechados"]
    try:
        painel.juntar([js])                                                       # sem mes corrente
    except painel.PainelInvalido:
        pass
    else:
        raise AssertionError("juntar aceitou um painel sem mes corrente")


V_101 = {"NIVEL": "N4", "COD": "101", "ROTULO": "101 - V - FULANO", "NOME": "FULANO", "N3_CODS": ["2110"], "N4_CODS": ["101"]}
V_999 = {"NIVEL": "N4", "COD": "999", "ROTULO": "999 - V - ANTIGO", "NOME": "ANTIGO", "N3_CODS": ["2110"], "N4_CODS": ["999"]}
V_136 = {"NIVEL": "N4", "COD": "136", "ROTULO": "136 - V - HIBRIDO", "NOME": "HIBRIDO", "N3_CODS": ["2310"], "N4_CODS": ["136"]}


def test_d70_painel_do_vendedor_so_leva_as_lojas_dele_e_soma_o_supervisor():
    """D-70: visão N4. Em setembro o supervisor 2110 tinha o 101 (lojas 1 e 2) e a 999 (loja 7); em outubro só o 101."""
    m2, L2, _, _, _ = _cenario_dois_meses()
    dv2 = m2["DIM_VENDEDOR"]
    P_set, P_out = painel.preparar(m2, L2, T("2026-09-30")), painel.preparar(m2, L2, T("2026-10-07"))
    j101 = painel.montar(P_set, dv2, V_101, "x", fechado=True)
    painel.validar(j101, P_set, dv2, V_101)
    assert {l[0] for l in j101["lojas"]} == {"1", "2"} and [x["cod"] for x in j101["vend"]] == ["101"] and j101["meta"]["nivel"] == "N4"
    j999 = painel.montar(P_set, dv2, V_999, "x", fechado=True)
    painel.validar(j999, P_set, dv2, V_999)
    assert {l[0] for l in j999["lojas"]} == {"7"} and j999["vend"][0]["nome"] == "Antigo Da Epoca"          # nome da época (D-45)
    try:                                                                                 # painel do supervisor entregue como se fosse do vendedor
        painel.validar(painel.montar(P_set, dv2, V_SUP, "x", fechado=True), P_set, dv2, V_101)
    except painel.PainelInvalido as e:
        assert "VAZAMENTO" in str(e)
    else:
        raise AssertionError("o painel com lojas de outro vendedor passou na validacao")
    # vendedor sem loja no mês não tem bloco do mês (a 999 em outubro; o 136 em setembro)
    assert painel.tem_lojas(P_set, V_999) and not painel.tem_lojas(P_out, V_999) and not painel.tem_lojas(P_set, V_136)
    todas = [V_SUP, V_TEL, V_HEAD, V_101, V_999, V_136]
    for P, fechado in ((P_set, True), (P_out, False)):
        tot = {v["ROTULO"]: painel.totais(painel.montar(P, dv2, v, "x", fechado=fechado))
               for v in todas if v["NIVEL"] != "N4" or painel.tem_lojas(P, v)}
        assert painel.conferir_niveis(tot, todas) == []                                  # Σ vendedores = supervisor, Σ supervisores = head
    tot = {v["ROTULO"]: painel.totais(painel.montar(P_set, dv2, v, "x", fechado=True)) for v in (V_SUP, V_TEL, V_HEAD, V_101)}
    erros = painel.conferir_niveis(tot, todas)                                           # falta o painel da 999, que tinha loja em setembro
    assert any("soma dos vendedores" in e and "2110" in e for e in erros)
    assert painel.conferir_niveis(tot, [V_SUP, V_TEL, V_HEAD]) == []                     # sem N4 entre as visões, nada muda (os 9 de antes)



def test_p21_categorias_por_vendedor_somam_receita_kg_carteira_e_meta_sem_perder_categoria_vazia():
    L = pd.DataFrame({"COD_CLIENTE": ["1", "2", "3"], "COD_VENDEDOR": ["101", "101", "102"]})
    dt = pd.to_datetime
    si = {"faturado": pd.DataFrame({"COD_CLIENTE": ["1", "1", "2", "3", "9", "1"], "CATEGORIA": ["BALA", "BALA", None, "GOMAS", "BALA", "BALA"],
                                    "DATA_FATURAMENTO": dt(["2026-11-03", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-05", "2026-10-30"]),
                                    "RECEITA": [10.0, 5.0, 7.0, 20.0, 99.0, 50.0], "PESO": [1.0, 0.5, 0.7, 2.0, 9.9, 5.0]}),
          "carteira": pd.DataFrame({"COD_CLIENTE": ["1", "3"], "CATEGORIA": ["GOMAS", "GOMAS"], "CARTEIRA": [30.0, 6.0], "PESO_CARTEIRA": [2.0, 0.5]}),
          "meta": pd.DataFrame({"COD_CLIENTE": ["1", "2", "3"], "CATEGORIA": ["BALA", "BALA", "GOMAS"], "ORCADO": [100.0, 50.0, 80.0], "ORCADO_KG": [8.0, 4.0, 6.0]})}
    cat = painel._por_categoria(L, si, "2026-11")
    assert cat["nomes"] == ["BALA", "GOMAS", "Sem categoria"]                              # categoria vazia nao some (nem o valor dela)
    J = painel._cat_da_visao(cat, {"101": 0, "102": 1})
    assert sorted(J["fat"][0]) == [[0, 3, 15.0, 1.5], [2, 4, 7.0, 0.7]]                     # mesmo dia e categoria somados; outubro e loja 9 fora
    assert J["fat"][1] == [[1, 5, 20.0, 2.0]] and J["cart"][0] == [[1, 30.0, 2.0]] and J["cart"][1] == [[1, 6.0, 0.5]]
    assert J["orc"][0] == [[0, 150.0, 12.0]] and J["orc"][1] == [[1, 80.0, 6.0]]           # preco do budget BALA = 150 / 12 = 12,50
    assert painel._cat_da_visao(cat, {"102": 0})["fat"] == [[[1, 5, 20.0, 2.0]]]           # recorte da visao (D-05): so o vendedor dela
    assert painel._por_categoria(L, {**si, "faturado": si["faturado"].drop(columns="PESO")}, "2026-11") is None   # faturado sem kg: sem a visao por categoria

if __name__ == "__main__":
    testes =[(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    falhas = 0
    for nome, fn in testes:
        try:
            fn(); print(f"  ok    {nome}")
        except Exception as e:                                   # noqa: BLE001
            falhas += 1; print(f" FALHA  {nome}: {type(e).__name__}: {e}")
    print(f"\n{len(testes) - falhas}/{len(testes)} testes ok")
    sys.exit(1 if falhas else 0)
