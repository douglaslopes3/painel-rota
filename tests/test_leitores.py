# -*- coding: utf-8 -*-
"""Testes dos leitores (Fase 1). Rodam sem pytest:

    python tests/test_leitores.py

Usam arquivos SINTÉTICOS numa pasta temporária — nunca as bases reais, que mudam
todo dia. Cada teste prova uma proteção do leitor: o que entra, o que sai
contado e o que ABORTA (SystemExit) em vez de ingerir pela metade.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
for _f in (sys.stdout, sys.stderr):
    try:
        _f.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass

from rota.extract import checkins, clientes, comum, estrutura, metas, rota_mensal, sellin  # noqa: E402
from rota.utils import texto as T  # noqa: E402
from rota.utils.config import CFG, RAIZ  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="rota_testes_"))
# D-73: os testes do sell-in foram escritos para os 3 arquivos (layout antigo); o layout novo tem testes proprios (_novo)
CFG["fontes"]["sellin"]["layout"] = "antigo"


def aborta(fn, *a) -> bool:
    try:
        fn(*a)
    except SystemExit:
        return True
    return False


# ------------------------------------------------------------------ texto
def test_numero_ptbr_ponto_e_sempre_milhar():
    s = pd.Series(["2952,5365", "17.734.952,08", "208.960", "14", ""])
    assert T.numero_ptbr(s).tolist()[:4] == [2952.5365, 17734952.08, 208960.0, 14.0]
    assert pd.isna(T.numero_ptbr(s).iloc[4])


def test_digitos_casa_os_tres_formatos():
    assert T.digitos(pd.Series(["0001010846", "1010846.0", 1010846])).tolist() == ["1010846"] * 3


def test_chave_texto_ignora_acento_caixa_e_espaco():
    assert T.chave_texto(" Cód.  cliente ") == "COD. CLIENTE"


# ------------------------------------------------------------------ check-ins
CAB_CI = "USUÁRIO;NOME USUÁRIO;DATA EVENTO;CÓDIGO CLIENTE;NOME CLIENTE;ENDEREÇO CLIENTE;CIDADE CLIENTE;ESTADO;EVENTO TIME LINE;DESCRIÇÃO TIMELINE;LATITUDE;LONGITUDE"


def _csv(nome: str, linhas: list[str]) -> Path:
    a = TMP / nome
    a.write_text("\n".join(linhas) + "\n", encoding="cp1252")
    return a


def test_checkins_tira_repetida_e_login_de_teste_contando():
    l1 = "ABC;Fulano;03/09/2026 10:00:00;1000001;LOJA A;RUA X;SAO PAULO;SP;CHECKIN;Checkin;-24;-47"
    l2 = "ABC;Fulano;03/09/2026 10:20:00;1000001;LOJA A;RUA X;SAO PAULO;SP;CHECKOUT;Checkout;-24;-47"
    l3 = "TESTERTM;Teste RTM;03/09/2026 11:00:00;1000002;LOJA B;RUA Y;SAO PAULO;SP;CHECKIN;Checkin;-24;-47"
    df, x = checkins.ler_arquivo(_csv("ci_ok.csv", [CAB_CI, l1, l1, l2, l3]))
    assert (x["lidas"], x["repetidas"], x["logins_ignorados"], len(df)) == (4, 1, 1, 2)
    assert x["meses"] == ["2026-09"] and df["EVENTO"].tolist() == ["CHECKIN", "CHECKOUT"]
    assert "LATITUDE" not in df.columns and "ENDERECO" not in " ".join(df.columns)   # minimização


def test_checkins_data_invalida_aborta():
    ruim = "ABC;Fulano;2026-09-03 10:00;1000001;LOJA A;RUA X;SAO PAULO;SP;CHECKIN;Checkin;-24;-47"
    assert aborta(checkins.ler_arquivo, _csv("ci_data.csv", [CAB_CI, ruim]))


def test_checkins_aceita_data_sem_segundos_e_mistura():
    """D-42: a extração de 22/09/2026 veio sem segundos; os dois formatos convivem no mesmo arquivo."""
    l1 = "ABC;Fulano;15/09/2026 13:00;1000001;LOJA A;RUA X;SAO PAULO;SP;CHECKIN;Checkin;-24;-47"
    l2 = "ABC;Fulano;15/09/2026 13:20:30;1000001;LOJA A;RUA X;SAO PAULO;SP;CHECKOUT;Checkout;-24;-47"
    df, _ = checkins.ler_arquivo(_csv("ci_min.csv", [CAB_CI, l1, l2]))
    assert df["DATA_HORA"].tolist() == [pd.Timestamp("2026-09-15 13:00"), pd.Timestamp("2026-09-15 13:20:30")]


def test_checkins_coluna_ausente_aborta():
    assert aborta(checkins.ler_arquivo, _csv("ci_col.csv", ["USUÁRIO;DATA EVENTO", "ABC;03/09/2026 10:00:00"]))


def test_checkins_evento_desconhecido_aborta():
    ruim = "ABC;Fulano;03/09/2026 10:00:00;1000001;LOJA A;RUA X;SAO PAULO;SP;PAUSA;x;-24;-47"
    assert aborta(checkins.ler_arquivo, _csv("ci_ev.csv", [CAB_CI, ruim]))


# ------------------------------------------------------------------ pedidos (D-71: do BI, o Pedidos_*.csv do Mercanet foi aposentado)
def test_pedidos_entrados_do_bi_faturado_mais_carteira_pela_data_pedido():
    """D-71: pedido entrado = linhas positivas do faturado (de TODOS os meses) + carteira, por número do pedido, datado pela Data
    Pedido. Devolução sai; parcial vira um pedido só (faturado + saldo); pedido de antes do 1º export fica de fora."""
    T = pd.to_datetime
    fat10 = pd.DataFrame({"PEDIDO": ["A", "B", "D", "X"], "COD_CLIENTE": ["1", "2", "1", "3"], "DATA_PEDIDO": T(["2026-10-05", "2026-10-30", "2026-10-07", "2026-09-28"]),
                          "RECEITA": [100.0, -40.0, 30.0, 10.0], "ARQUIVO_ORIGEM": "f10"})
    fat11 = pd.DataFrame({"PEDIDO": ["C"], "COD_CLIENTE": ["2"], "DATA_PEDIDO": T(["2026-10-30"]), "RECEITA": [60.0], "ARQUIVO_ORIGEM": "f11"})
    cart11 = pd.DataFrame({"PEDIDO": ["C", "E"], "COD_CLIENTE": ["2", "4"], "DATA_PEDIDO": T(["2026-10-30", "2026-11-03"]), "CARTEIRA": [40.0, 25.0], "ARQUIVO_ORIGEM": "c11"})
    vaz = pd.DataFrame({"PEDIDO": [], "COD_CLIENTE": [], "DATA_PEDIDO": T([]), "CARTEIRA": [], "ARQUIVO_ORIGEM": []})
    cli = pd.DataFrame({"COD_CLIENTE": ["1", "2", "4"], "NOME_CLIENTE": ["UM", "DOIS", "QUATRO"]})
    si = {"2026-10": {"faturado": fat10, "carteira": vaz, "cliente": cli}, "2026-11": {"faturado": fat11, "carteira": cart11, "cliente": cli}}
    df, x = sellin.pedidos_entrados(si)
    r = df.set_index("PEDIDO")
    assert set(r.index) == {"A", "C", "D", "E"}                                        # B = devolucao; X = pedido de setembro, antes do 1o export
    assert (r.loc["C", "ANO_MES"], r.loc["C", "VALOR_PEDIDO"], r.loc["C", "SITUACAO"]) == ("2026-10", 100.0, "Fatur. Parcial")   # faturado em nov + saldo
    assert (r.loc["E", "SITUACAO"], r.loc["A", "SITUACAO"], r.loc["A", "NOME_CLIENTE"]) == ("Carteira", "Faturado", "UM")
    assert x["devolucoes"] == 1 and x["antes_do_1o_export"] == 1 and x["parciais"] == 1 and list(df.columns) == sellin.PEDIDOS_COLS
    assert sellin.pedidos_entrados(None)[0].empty


# ------------------------------------------------------------------ rota
def _rota(nome: str, datas: list[str], clientes: list[int], col_data: str = "Datas Rota Outubro") -> Path:
    n = len(clientes)
    df = pd.DataFrame({"Supervisor": ["Marco"] * n, "Executivo": ["FULANO SILVA"] * n, "Cód. cliente": clientes,
                       "canal": ["PRESENCIAL"] * n, col_data: pd.to_datetime(datas), "cidade": ["ITU"] * n,
                       "Net Sales 25": [1.0] * n, "Frequência anual 2025": [4] * n, "Net Sales 26": [2.0] * n,
                       "Frequência anual 2026": [5] * n, "Volume 25": [3.0] * n, "Volume 26": [4.0] * n})
    a = TMP / nome
    df.to_excel(a, sheet_name="Base de Clientes", index=False)
    return a


def test_rota_mes_vem_do_conteudo_e_nao_do_nome_da_coluna():
    df, x = rota_mensal.ler_arquivo(_rota("Rota_a.xlsx", ["2026-10-01", "2026-10-02"], [1000001, 1000002]))
    assert x["mes"] == "2026-10" and x["coluna_data"] == "Datas Rota Outubro"
    assert df["COD_CLIENTE"].tolist() == ["1000001", "1000002"] and df["SUPERVISOR"].iloc[0] == "Marco"


def test_rota_com_dois_meses_aborta():
    assert aborta(rota_mensal.ler_arquivo, _rota("Rota_b.xlsx", ["2026-10-01", "2026-11-02"], [1000001, 1000002]))


def test_rota_cliente_repetido_aborta():
    assert aborta(rota_mensal.ler_arquivo, _rota("Rota_c.xlsx", ["2026-10-01", "2026-10-02"], [1000001, 1000001]))


def test_rota_sem_coluna_de_data_aborta():
    assert aborta(rota_mensal.ler_arquivo, _rota("Rota_d.xlsx", ["2026-10-01"], [1000001], col_data="Quando"))


# ------------------------------------------------------------------ comum / estrutura
def test_mesmo_mes_em_dois_arquivos_aborta():
    assert aborta(comum.conferir_meses, "checkins", {"a.csv": ["2026-09"], "b.csv": ["2026-09", "2026-10"]})
    comum.conferir_meses("checkins", {"a.csv": ["2026-09"], "b.csv": ["2026-10"]})    # meses distintos: passa


CAB_H = ["(N1)\nCÓDIGO HEAD", "CRIAR NO BI\n(N1)\nHEAD", "(N1)\nNOME HEAD", "(N2)\nCÓDIGO GERENTE", "(N2)\nGERENTE", "(N2)\nNOME GERENTE",
         "(N3)\nCÓDIGO SUP./EXEC.", "(N3)\nSUP./EXEC.", "(N3)\nNOME SUP./EXEC.", "(N4)\nCÓDIGO VEND./RCA", "(N4)\nVEND./RCA",
         "(N4)\nNOME VEND./RCA", "PROJETO", "LOGIN MERCATNET", "NOME MERCANET"]


def _hier(nome: str, n4: list[tuple]) -> Path:
    """n4 = (cod N2, gerente, cod N3, supervisor, cod N4, nome N4, login)."""
    linhas = [[20, "ATACADO", "HEAD UM", g, "Ger", gn, s, "Superv", sn, c, "Vend", n, "Projeto Rota", lg, None] for g, gn, s, sn, c, n, lg in n4]
    a = TMP / nome
    pd.DataFrame(linhas, columns=CAB_H).to_excel(a, sheet_name="Hierarquia", index=False)
    return a


H_OK = [(21000, "GER A", 2110, "MARCO MASSON", 101, "FULANO SILVA", "FSILVA"), (21000, "GER A", 2110, "MARCO MASSON", 103, "BELTRANO SOUZA", None),
        (21000, "GER A", 2120, "ROBSON DIAS", 118, "[VAGO]", None), (22000, "GER B", 2220, "ADRIANA MIRANDA", 127, "CICRANO LIMA", "CLIMA")]


def _base(n4: list[tuple], extra: list[tuple] = ()) -> pd.DataFrame:
    """Base comum (D-49) com 1 cliente por posicao: cliente = 1000000 + cod N4. `extra` = (cliente, cod N2, cod N3, cod N4, nome N4)."""
    linhas = [(str(1000000 + c), "20", "HEAD UM", str(g), gn, str(s), sn, str(c), n) for g, gn, s, sn, c, n, _ in n4]
    nome2 = {str(t[0]): t[1] for t in n4}
    nome3 = {str(t[2]): t[3] for t in n4}
    linhas += [(str(cl), "20", "HEAD UM", str(g), nome2.get(str(g), "GER X"), str(s), nome3.get(str(s), "SUP X"), str(c), n)
               for cl, g, s, c, n in extra]
    df = pd.DataFrame(linhas, columns=["COD_CLIENTE", "N1_COD", "N1_NOME", "N2_COD", "N2_NOME", "N3_COD", "N3_NOME", "N4_COD", "N4_NOME"])
    return df.astype("string")


def _rota_de(n4: list[tuple], extra: list[tuple] = ()) -> pd.DataFrame:
    """Rota com 1 cliente por posicao (mesmo cliente da base) + `extra` = (cliente, vendedor da rota)."""
    cl = [str(1000000 + t[4]) for t in n4] + [str(x) for x, _ in extra]
    vend = [str(t[4]) for t in n4] + [str(v) for _, v in extra]
    return pd.DataFrame({"COD_CLIENTE": cl, "COD_VENDEDOR": pd.array(vend, dtype="string")})


def _montar(nome: str, n4: list[tuple], base_extra=(), rota_extra=()):
    dep, _ = estrutura.ler_arquivo(_hier(nome, n4))
    return estrutura.montar(dep, _base(n4, base_extra), _rota_de(n4, rota_extra))


def test_depara_minimo_so_codigo_n4_e_login():
    """24/11/2026 (Douglas): o de-para precisa so do codigo N4 e do login; NOME MERCANET e ENCERRADA EM sao opcionais."""
    a = TMP / "h_min.xlsx"
    pd.DataFrame({"(N4) CÓDIGO VEND./RCA": [101, 127], "LOGIN MERCANET": ["FSILVA", None]}).to_excel(a, sheet_name="Hierarquia", index=False)
    dep, x = estrutura.ler_arquivo(a)
    assert (x["posicoes"], x["com_login"], x["encerradas"]) == (2, 1, 0)
    assert dep["NOME_MERCANET"].isna().all() and list(dep["LOGIN_MERCANET"].fillna("-")) == ["FSILVA", "-"]
    sem_login = TMP / "h_sem_login.xlsx"
    pd.DataFrame({"(N4) CÓDIGO VEND./RCA": [101], "NOME MERCANET": ["Fulano"]}).to_excel(sem_login, sheet_name="Hierarquia", index=False)
    assert aborta(estrutura.ler_arquivo, sem_login)                               # o login continua obrigatorio


def test_hierarquia_cabecalho_com_quebra_e_visoes_derivadas():
    """D-49: o de-para so traz N4 -> login (cabecalho com quebra); a cadeia e os nomes vem da base comum."""
    dep, x = estrutura.ler_arquivo(_hier("h_ok.xlsx", H_OK))
    assert (x["posicoes"], x["com_login"]) == (4, 2) and list(dep.columns[:3]) == ["N4_COD", "LOGIN_MERCANET", "NOME_MERCANET"]
    df, exc, x = _montar("h_ok.xlsx", H_OK)
    assert (x["posicoes"], x["n1"], x["n2"], x["n3"], x["com_login"], len(exc)) == (4, 1, 2, 3, 2, 0)
    assert df["N3_ROTULO"].iloc[0] == "2110 - MARCO MASSON" and df["LOGIN_MERCANET"].iloc[0] == "FSILVA"
    v = estrutura.visoes(df)
    assert v["NIVEL"].value_counts().to_dict() == {"N4": 4, "N3": 3, "N2": 2, "N1": 1}
    n4 = v[(v.NIVEL == "N4") & (v.COD == "103")].iloc[0]                                        # D-70: o vendedor vê só ele, sob o supervisor dele
    assert (n4["N3_CODS"], n4["N4_CODS"], n4["ROTULO"]) == (["2110"], ["103"], "103 - BELTRANO SOUZA") and not v[v.NIVEL == "N3"]["N4_CODS"].map(len).any()
    assert v[(v.NIVEL == "N2") & (v.COD == "21000")]["N3_CODS"].iloc[0] == ["2110", "2120"]      # o gerente vê as duas supervisões


def test_hierarquia_codigo_n4_repetido_aborta():
    assert aborta(estrutura.ler_arquivo, _hier("h_dup.xlsx", H_OK + [(22000, "GER B", 2220, "ADRIANA MIRANDA", 127, "OUTRO", None)]))


def test_montar_vendedor_com_duas_cadeias_aborta_e_cliente_com_outro_n4_vira_excecao():
    """D-49 (opcao B): a cadeia sai dos clientes da rota com o MESMO N4 na base; duas cadeias abortam. Cliente da rota que na
    base esta com outro N4 fica com quem visita e vai para a lista de excecao."""
    dep, _ = estrutura.ler_arquivo(_hier("h_dois.xlsx", H_OK))
    base = _base(H_OK, [(2000001, 22000, 2220, 101, "FULANO SILVA")])          # o 101 tambem aparece sob 2220
    rota = _rota_de(H_OK, [(2000001, "101")])
    assert aborta(estrutura.montar, dep, base, rota)
    base = _base(H_OK, [(2000002, 22000, 2220, 127, "CICRANO LIMA")])          # cliente do 101 na rota, do 127 na base
    df, exc, x = estrutura.montar(dep, base, _rota_de(H_OK, [(2000002, "101")]))
    assert x["excecoes"] == 1 and exc.iloc[0][["COD_CLIENTE", "N4_ROTA", "N4_BASE"]].tolist() == ["2000002", "101", "127"]
    assert df.set_index("N4_COD").loc["101", "N3_COD"] == "2110"                 # a cadeia do 101 segue a dos clientes casados


def test_nome_limpo_tira_codigo_e_sublinhado_so_quando_o_codigo_bate():
    cod = pd.Series(["1110", "122", "5000", "30", "9"], dtype="string")
    nome = pd.Series(["_MURILO CUNHA (1110)", "MARCOS PICIULA (122)", "(5000 ) SUP. SPC (KA/VJ)", "KAN_VAGO", "_X (8)"], dtype="string")
    assert estrutura._nome_limpo(cod, nome).tolist() == ["MURILO CUNHA", "MARCOS PICIULA", "(5000 ) SUP. SPC (KA/VJ)", "KAN_VAGO", "_X (8)"]


def test_nome_diferente_entre_rota_e_base_e_so_aviso():
    """D-49 (R1): mesmo codigo e nome diferente nao e problema do de-para; vira aviso."""
    df, _, _ = _montar("h_nome.xlsx", H_OK)
    rota = pd.DataFrame({"EXECUTIVO": ["FULANO S.", "BELTRANO SOUZA", "[VAGO]", "CICRANO LIMA"], "SUPERVISOR": ["Marco", "Marco", "Robson", "Adriana"],
                         "COD_VENDEDOR": pd.array(["101", "103", "118", "127"], dtype="string")})
    prob = estrutura.conferir(df, rota, pd.DataFrame({"LOGIN": ["FSILVA", "CLIMA"]}))
    assert not any("NOME diferente" in p for p in prob)
    av = estrutura.avisos_nome(df, rota)
    assert len(av) == 1 and "FULANO S." in av[0]


def test_conferir_por_nome_aponta_vago_repetido_faltantes_e_logins():
    n4 = H_OK + [(21000, "GER A", 2120, "ROBSON DIAS", 121, "[VAGO]", None)]
    df, _, _ = _montar("h_vago.xlsx", n4)
    rota = pd.DataFrame({"EXECUTIVO": ["FULANO SILVA", "[VAGO]", "NOVATO"], "SUPERVISOR": ["Marco", "Robson", "Adriana"],
                         "COD_VENDEDOR": pd.array([pd.NA] * 3, dtype="string")})
    prob = " | ".join(estrutura.conferir(df, rota, pd.DataFrame({"LOGIN": ["FSILVA", "XYZ"]})))
    assert "NOME nao e unico" in prob and "[VAGO]" in prob                   # 2 posições [VAGO]: ambíguo por nome
    assert "NOVATO" in prob and "XYZ" in prob and "sem LOGIN MERCANET" in prob


def test_conferir_por_codigo_resolve_o_vago_e_acusa_supervisor_trocado():
    n4 = H_OK + [(21000, "GER A", 2120, "ROBSON DIAS", 121, "[VAGO]", None)]
    df, _, _ = _montar("h_cod.xlsx", n4)
    rota = pd.DataFrame({"EXECUTIVO": ["FULANO SILVA", "BELTRANO SOUZA", "[VAGO]", "[VAGO]", "CICRANO LIMA"],
                         "SUPERVISOR": ["Marco", "Marco", "Robson", "Robson", "Marco"],
                         "COD_VENDEDOR": pd.array(["101", "103", "118", "121", "127"], dtype="string")})
    prob = estrutura.conferir(df, rota, pd.DataFrame({"LOGIN": ["FSILVA", "CLIMA"]}))
    assert not any("nao e unico" in p or "sem posicao" in p for p in prob)   # por código, dois [VAGO] não são problema
    assert any("supervisor da rota nao bate" in p and "CICRANO LIMA" in p for p in prob)


def test_hierarquia_coluna_encerrada_em_e_opcional_e_marca_a_posicao():
    """D-45: sem a coluna, toda posicao e ativa; com data, a posicao e encerrada (sem exigir login nem loja no mes corrente)."""
    df, _, x = _montar("h_semcol.xlsx", H_OK)
    assert x["encerradas"] == 0 and df["ATIVA"].all()
    a = TMP / "h_enc.xlsx"
    linhas = [[20, "ATACADO", "HEAD UM", g, "Ger", gn, s, "Superv", sn, c, "Vend", n, "Projeto Rota", lg, None, enc]
              for (g, gn, s, sn, c, n, lg), enc in zip(H_OK, [None, "2026-09-30", None, None])]
    pd.DataFrame(linhas, columns=CAB_H + ["ENCERRADA EM"]).to_excel(a, sheet_name="Hierarquia", index=False)
    dep, _ = estrutura.ler_arquivo(a)
    df, _, x = estrutura.montar(dep, _base(H_OK), _rota_de(H_OK))
    assert x["encerradas"] == 1 and df.set_index("N4_COD")["ATIVA"].to_dict() == {"101": True, "103": False, "118": True, "127": True}
    rota = pd.DataFrame({"ANO_MES": ["2026-09", "2026-10", "2026-10", "2026-10"], "EXECUTIVO": ["BELTRANO SOUZA", "FULANO SILVA", "[VAGO]", "CICRANO LIMA"],
                         "SUPERVISOR": ["Marco", "Marco", "Robson", "Adriana"], "COD_VENDEDOR": pd.array(["103", "101", "118", "127"], dtype="string")})
    prob = " | ".join(estrutura.conferir(df, rota, pd.DataFrame({"LOGIN": ["FSILVA"]}), mes_corrente="2026-10"))
    assert "103" not in prob                                                   # encerrada: sem login e sem loja em outubro, tudo bem
    assert "118" in prob and "sem LOGIN" in prob                               # ativa sem login continua sendo problema


def test_rota_com_codigo_do_vendedor():
    a = _rota("Rota_e.xlsx", ["2026-10-01", "2026-10-02"], [1000001, 1000002])
    d = pd.read_excel(a, sheet_name="Base de Clientes"); d.insert(2, "Cód. vendedor", [101, 101])
    d.to_excel(a, sheet_name="Base de Clientes", index=False)
    df, x = rota_mensal.ler_arquivo(a)
    assert x["com_codigo_vendedor"] and df["COD_VENDEDOR"].tolist() == ["101", "101"]
    d.loc[1, "Cód. vendedor"] = None; d.to_excel(a, sheet_name="Base de Clientes", index=False)
    assert aborta(rota_mensal.ler_arquivo, a)                                # coluna presente tem de vir completa


# ------------------------------------------------------------------ sell-in do BI (D-42)
_FILTRO = "Filtros aplicados:\nAno mês é 2026/09"
_CAB_SI_CART = ["Ano mês", "Número pedido", "Data Pedido", "Cód. cliente", "Receita Líquida Carteira Total"]
_CAB_SI_CLI = ["Ano mês", "Cód. cliente", "Cliente", "Bandeira cliente", "Cidade", "Nome Head Vendas (N1)", "Nome Gerente Vendas (N2)",
               "Nome Executivo Vendas (N3)", "Nome Vendedor Novo (N4)", "Receita Líquida Orçamento", "Receita Líquida Carteira Total",
               "Receita Líquida", "Receita Líquida LY"]


def _xlsx(nome: str, cab: list[str], linhas: list[list]) -> Path:
    a = TMP / nome
    pd.DataFrame(linhas, columns=cab).to_excel(a, index=False)
    return a


def _cart(nome: str, linhas: list[list], total: float | None) -> Path:
    rod = ([["Total", None, None, None, total]] if total is not None else []) + [[None] * 5, [_FILTRO, None, None, None, None]]
    return _xlsx(nome, _CAB_SI_CART, linhas + rod)


def test_sellin_rodape_vira_gabarito_e_sai_dos_dados():
    L = [["2026/09", "0111000001", pd.Timestamp("2026-09-10"), "0001004628", 100.5], ["2026/09", "0111000002", pd.Timestamp("2026-08-20"), "0001004629", -20.0]]
    df, x = sellin.ler_arquivo(_cart("si_ok.xlsx", L, 80.5), "carteira")
    assert (len(df), x["rodape"], x["gabarito"]["CARTEIRA"]) == (2, 3, 80.5)
    assert df["COD_CLIENTE"].tolist() == ["1004628", "1004629"] and df["ANO_MES"].tolist() == ["2026-09"] * 2
    assert x["filtros"].startswith("Filtros aplicados")


def test_sellin_truncado_linha_estranha_e_pedido_repetido_abortam():
    L = [["2026/09", "0111000001", pd.Timestamp("2026-09-10"), "0001004628", 100.5]]
    assert aborta(sellin.ler_arquivo, _cart("si_trunc.xlsx", L, 999.0), "carteira")
    assert aborta(sellin.ler_arquivo, _cart("si_estr.xlsx", L + [["Subtotal", None, None, None, 1.0]], 100.5), "carteira")
    assert aborta(sellin.ler_arquivo, _cart("si_dup.xlsx", L + L, 201.0), "carteira")


def test_sellin_codigo_do_vendedor_sai_do_n4_e_conferencia_aponta_diferenca():
    cli = [["2026/09", "0001004628", "LOJA A", "A", "BH", "ADEMIR", "G (22000)", "S (2220)", "RODRIGO MATOS (128)", 10.0, 100.5, 50.0, None],
           ["2026/09", "0001004629", "LOJA B", "B", "BH", "ADEMIR", "G (22000)", "S (2220)", "PATRICIA ALVES (135)", 10.0, None, None, None]]
    rod = [["Total", None, None, None, None, None, None, None, None, 20.0, 100.5, 50.0, None]]
    c, _ = sellin.ler_arquivo(_xlsx("si_cli.xlsx", _CAB_SI_CLI, cli + rod), "cliente")
    assert c["COD_VENDEDOR"].tolist() == ["128", "135"]
    cart, _ = sellin.ler_arquivo(_cart("si_c2.xlsx", [["2026/09", "0111000001", pd.Timestamp("2026-09-10"), "0001004628", 100.5]], 100.5), "carteira")
    fat = pd.DataFrame({"COD_CLIENTE": ["1004628", "1004629"], "RECEITA": [50.0, 7.0]})
    avisos, lista = sellin.conferir({"cliente": c, "carteira": cart, "faturado": fat})
    assert len(avisos) == 1 and lista["COD_CLIENTE"].tolist() == ["1004629"]      # carteira fecha; faturado do 1004629 nao esta no cliente


def _pasta_sellin(pasta: Path, mes: str, sufixo: str | None = None, carteira: bool = True) -> None:
    """Os exports de um mes numa pasta, com os nomes do config + `_AAAAMM` (D-60). `sufixo` = mes do nome, quando difere."""
    pasta.mkdir(parents=True, exist_ok=True)
    suf = "_" + (sufixo or mes).replace("-", "")
    nomes = {k: Path(a["arquivo"]).stem + suf + ".xlsx" for k, a in CFG["fontes"]["sellin"]["arquivos"].items()}
    am = mes.replace("-", "/")
    cli = [[am, "0001004628", "LOJA A", "A", "BH", "H", "G (22000)", "S (2220)", "RODRIGO MATOS (128)", 10.0, 5.0, 50.0, None]]
    pd.DataFrame(cli + [["Total"] + [None] * 8 + [10.0, 5.0, 50.0, None]], columns=_CAB_SI_CLI).to_excel(pasta / nomes["cliente"], index=False)
    if carteira:
        pd.DataFrame([[am, "0111000001", pd.Timestamp(mes + "-10"), "0001004628", 5.0], ["Total", None, None, None, 5.0]], columns=_CAB_SI_CART).to_excel(pasta / nomes["carteira"], index=False)
    fat = pd.DataFrame([[am, "0111000002", pd.Timestamp(mes + "-03"), pd.Timestamp(mes + "-05"), "0001004628", 50.0], ["Total", None, None, None, None, 50.0]],
                       columns=["Ano mês", "Numero Pedido", "Data Pedido", "Data Faturamento", "Cód. cliente", "Receita Líquida"])
    fat.to_excel(pasta / nomes["faturado"], index=False)


def test_sellin_mes_no_nome_carteira_so_no_vigente_e_sem_mes_ignorado():
    """D-60: tudo na mesma pasta, `<arquivo>_AAAAMM.xlsx`; o mes do nome tem de ser o do conteudo; carteira so no mes vigente
    (mes sem ela = carteira vazia); arquivo sem o mes no nome e ignorado."""
    base = TMP / "sellin_ok"
    _pasta_sellin(base, "2026-10"); _pasta_sellin(base, "2026-09", carteira=False)
    pd.DataFrame({"x": [1]}).to_excel(base / "Projeto Rota.xlsx", index=False)              # sem mes: ignorado (nem e lido)
    antes = CFG["fontes"]["sellin"]["pasta"]
    CFG["fontes"]["sellin"]["pasta"] = str(base)
    try:
        si = sellin.carregar(forcar=True)
        assert sorted(si) == ["2026-09", "2026-10"] and si["2026-09"]["faturado"]["RECEITA"].sum() == 50.0
        assert si["2026-09"]["carteira"].empty and si["2026-09"]["_sem"] == ["carteira"] and si["2026-10"]["carteira"]["CARTEIRA"].sum() == 5.0
        assert len(sellin.todos_arquivos()) == 5 and sellin.por_mes()[1] == ["Projeto Rota.xlsx"]
        assert sellin.conferir(si["2026-09"])[0] == []                          # carteira ausente nao vira diferenca
        _pasta_sellin(base, "2026-07", sufixo="2026-08")                         # mes do nome diferente do conteudo aborta
        assert aborta(sellin.carregar, True)
    finally:
        CFG["fontes"]["sellin"]["pasta"] = antes


_CAB_FAT_NOVO = ["Ano mês", "Numero Pedido", "Data Pedido", "Data Faturamento", "Cód. cliente", "Desc. categoria", "Cód. material",
                 "Receita Líquida", "Peso Líquido", "Preço Médio", "Receita Líquida LY", "Peso Líquido LY", "Preço Médio LY"]
_CAB_CART_NOVO = ["Ano mês", "Numero Pedido", "Data Pedido", "Cód. cliente", "Desc. categoria", "Cód. material",
                  "Receita Líquida Carteira Total", "Peso Carteira Total", "Preço Médio Carteira Total"]


def _fat_novo(pasta: Path, nome: str, linhas: list[list]) -> None:
    v = lambda i: sum(l[i] or 0 for l in linhas)                                                     # noqa: E731
    tot = ["Total"] + [None] * 6 + [v(7), v(8), None, v(10), v(11), None]
    pd.DataFrame(linhas + [tot, [None] * 13, ["Filtros aplicados"] + [None] * 12], columns=_CAB_FAT_NOVO).to_excel(pasta / nome, index=False, sheet_name="Export")


def _cart_novo(pasta: Path, nome: str, linhas: list[list]) -> None:
    tot = ["Total"] + [None] * 5 + [sum(l[6] for l in linhas), sum(l[7] for l in linhas), None]
    pd.DataFrame(linhas + [tot], columns=_CAB_CART_NOVO).to_excel(pasta / nome, index=False, sheet_name="Export")


def test_sellin_layout_novo_ly_em_linhas_proprias_e_carteira_pela_foto_mais_recente():
    """D-73: `Faturado_AAAAMM` traz receita, kg e, em linhas proprias datadas no ano anterior, o LY; `Carteira_AAAAMMDD` = foto do
    dia (vale a mais recente; a anterior fica na pasta, ignorada). O `cliente` e montado dos detalhes, sem orcado e sem vendedor do BI."""
    base = TMP / "sellin_novo"
    base.mkdir()
    T_ = pd.Timestamp
    _fat_novo(base, "Faturado_202610.xlsx", [
        ["2026/10", "0111000001", T_("2026-10-02"), T_("2026-10-05"), "0001004628", "BALA", "9000001", 100.0, 10.0, 10.0, None, None, None],
        ["2026/10", "0111000001", T_("2026-10-02"), T_("2026-10-05"), "0001004628", "GOMAS", "9000002", 60.0, 4.0, 15.0, None, None, None],
        ["2026/10", "0060000009", T_("2025-10-07"), T_("2025-10-07"), "0001004628", "BALA", "9000001", None, None, None, 80.0, 8.0, 10.0],
        ["2026/10", "0060000010", T_("2025-10-08"), T_("2025-10-08"), "0001009999", "BALA", "9000001", None, None, None, 30.0, 3.0, 10.0]])
    _fat_novo(base, "Faturado_202609.xlsx", [
        ["2026/09", "0111000000", T_("2026-09-02"), T_("2026-09-03"), "0001004628", "BALA", "9000001", 50.0, 5.0, 10.0, None, None, None]])
    _cart_novo(base, "Carteira_20261015.xlsx", [["2026/10", "0111000005", T_("2026-10-14"), "0001004628", "BALA", "9000001", 999.0, 99.0, 10.1]])
    _cart_novo(base, "Carteira_20261020.xlsx", [["2026/10", "0111000007", T_("2026-10-19"), "0001004628", "BALA", "9000001", 40.0, 4.0, 10.0],
                                                ["2026/11", "0111000008", T_("2026-10-20"), "0001005555", "GOMAS", "9000002", 20.0, 1.0, 20.0]])
    salvo = (CFG["fontes"]["sellin"]["layout"], CFG["fontes"]["sellin"]["novo"]["pasta"])
    CFG["fontes"]["sellin"]["layout"], CFG["fontes"]["sellin"]["novo"]["pasta"] = "novo", str(base)
    try:
        meses, ign = sellin.por_mes()
        assert sorted(meses) == ["2026-09", "2026-10"] and meses["2026-10"]["carteira"].name == "Carteira_20261020.xlsx"
        assert len(ign) == 1 and ign[0].startswith("Carteira_20261015.xlsx")
        si = sellin.carregar(forcar=True)
        o = si["2026-10"]
        assert o["faturado"]["RECEITA"].sum() == 160.0 and o["faturado"]["PESO"].sum() == 14.0 and len(o["faturado"]) == 2   # sem as linhas de LY
        assert o["faturado_ly"]["RECEITA_LY"].sum() == 110.0 and set(o["faturado"]["CATEGORIA"]) == {"BALA", "GOMAS"}
        c = o["cliente"].set_index("COD_CLIENTE")
        assert (c.loc["1004628", "RECEITA"], c.loc["1004628", "RECEITA_LY"], c.loc["1004628", "CARTEIRA"], c.loc["1004628", "PESO_CARTEIRA"]) == (160.0, 80.0, 40.0, 4.0)
        assert c.loc["1009999", "RECEITA_LY"] == 30.0 and c.loc["1009999", "RECEITA"] == 0.0           # cliente so com LY entra
        assert c["ORCADO"].isna().all() and c["COD_VENDEDOR"].isna().all() and c.loc["1005555", "CARTEIRA"] == 20.0
        assert si["2026-09"]["_sem"] == ["carteira"] and si["2026-09"]["carteira"].empty and sellin.conferir(o)[0] == []
        df, x = sellin.pedidos_entrados(si)                                      # pedido entrado sai do faturado do mes + carteira
        assert set(df["PEDIDO"]) == {"0111000000", "0111000001", "0111000007", "0111000008"} and x["pedidos"] == 4
        _fat_novo(base, "Faturado_202608.xlsx", [                                 # receita e LY na mesma linha: aborta
            ["2026/08", "0111000003", T_("2026-08-02"), T_("2026-08-03"), "0001004628", "BALA", "9000001", 50.0, 5.0, 10.0, 40.0, 4.0, 10.0]])
        assert aborta(sellin.carregar, True)
    finally:
        CFG["fontes"]["sellin"]["layout"], CFG["fontes"]["sellin"]["novo"]["pasta"] = salvo


def test_sellin_filtros_carteira_sem_ano_mes_nao_e_diferenca():
    """D-63: a carteira (so_mes_vigente) vem sem o filtro 'Ano mês' por natureza; so essa linha sai da comparacao."""
    tm, vend = "Filtros aplicados: / Tipo mercado não é B2B", "Nome Vendedor Novo (N4) é RODRIGO MATOS (128)"
    com_mes = f"{tm} / Ano mês é 2026/10 / {vend}"
    assert not sellin.filtros_diferentes({"cliente": com_mes, "faturado": com_mes, "carteira": f"{tm} / {vend}"})
    assert sellin.filtros_diferentes({"cliente": com_mes, "faturado": com_mes, "carteira": f"{tm} / Nome Vendedor Novo (N4) é OUTRO (999)"})
    assert sellin.filtros_diferentes({"cliente": com_mes, "faturado": f"{tm} / {vend}"})        # sem 'Ano mês' fora da carteira avisa


# ------------------------------------------------------------------ cadastro de nomes (D-38)
def _cli(nome: str, linhas: list[tuple]) -> Path:
    a = TMP / nome
    pd.DataFrame(linhas, columns=["Cód. cliente", "Cliente"]).to_excel(a, index=False, sheet_name=CFG["fontes"]["clientes"]["aba"])
    return a


def test_d64_rodape_do_export_sai_e_outra_linha_sem_codigo_continua_abortando():
    """D-64 (14/10/2026): o export do BI termina com "Total" e "Filtros aplicados: ..." na coluna do código e o nome
    vazio. Essas duas saem (contadas); o "Filtros aplicados" não pode virar código de cliente pelos números da frase."""
    df, x = clientes.ler_arquivo(_cli("c_rodape.xlsx", [(1, "LOJA A"), ("Total", None), (None, None),
                                                         ("Filtros aplicados:\nCód. Head Vendas (N1) é 10, 20", None)]))
    assert df["COD_CLIENTE"].tolist() == ["1"] and x["rodape_export"] == 2
    assert aborta(clientes.ler_arquivo, _cli("c_total_com_nome.xlsx", [(1, "LOJA A"), ("Total", "LOJA B")]))


def test_clientes_le_codigo_e_nome_e_tolera_linha_repetida_igual():
    df, x = clientes.ler_arquivo(_cli("c_ok.xlsx", [(1010846.0, " loja  um "), ("0001010847", "LOJA DOIS"), (1010847, "LOJA DOIS")]))
    assert df[["COD_CLIENTE", "NOME_CLIENTE"]].values.tolist() == [["1010846", "LOJA UM"], ["1010847", "LOJA DOIS"]]
    assert (x["clientes"], x["repetidas_iguais"], x["maior_nome"]) == (2, 1, 9)


def test_clientes_mesmo_codigo_com_dois_nomes_ou_sem_codigo_aborta():
    assert aborta(clientes.ler_arquivo, _cli("c_dup.xlsx", [(1, "LOJA A"), (1, "LOJA B")]))
    assert aborta(clientes.ler_arquivo, _cli("c_sem.xlsx", [(None, "LOJA A"), (2, "LOJA B")]))


def test_d51_cadastro_e_a_estrutura_de_clientes_mais_recente_e_nome_fora_do_padrao_aborta():
    """D-51: vale a Estrutura de Clientes_AAAAMMDD.xlsx de data mais recente; arquivo do padrão sem data válida aborta."""
    pasta = TMP / "estrutura_clientes"
    pasta.mkdir(exist_ok=True)
    cfg = CFG["fontes"]["clientes"]
    antes = cfg["pasta"]
    try:
        cfg["pasta"] = str(pasta)
        assert clientes.arquivo() is None
        for n in ("Estrutura de Clientes_20260901.xlsx", "Estrutura de Clientes_20261001.xlsx"):
            _cli(f"{pasta.name}/{n}", [(1, "LOJA")])
        assert clientes.arquivo().name == "Estrutura de Clientes_20261001.xlsx"
        _cli(f"{pasta.name}/Estrutura de Clientes_20261001 (1).xlsx", [(1, "LOJA")])
        assert aborta(clientes.arquivo)
    finally:
        cfg["pasta"] = antes


# ------------------------------------------------------------------ metas (D-52)
def _metas(nome: str, linhas: list[tuple]) -> Path:
    a = TMP / nome
    pd.DataFrame(linhas, columns=["CÓDIGO CLIENTE", "CATEGORIA", "Período", "Tipo Meta", "Valor"]).to_excel(a, index=False, sheet_name="Metas FY27")
    return a


def test_d52_p21_metas_em_reais_e_kg_por_cliente_categoria_e_mes():
    """P-21: 1 linha por mes × cliente × categoria com a meta em R$ (ORCADO) e em kg (ORCADO_KG); a soma por cliente = a da D-52."""
    set26, out26 = pd.Timestamp("2026-09-01"), pd.Timestamp("2026-10-01")
    df, x = metas.ler_arquivo(_metas("m_ok.xlsx", [
        (1001, "GOMAS", set26, "VALOR (R$)", 100.0), (1001, "BALA", set26, "VALOR (R$)", -10.0),
        (1001, "GOMAS", set26, "VOLUME (KG)", 5.0), (1002, "GOMAS", out26, "VALOR (R$)", 7.5)]))
    assert df[["ANO_MES", "COD_CLIENTE", "CATEGORIA", "ORCADO", "ORCADO_KG"]].values.tolist() == [
        ["2026-09", "1001", "BALA", -10.0, 0.0], ["2026-09", "1001", "GOMAS", 100.0, 5.0], ["2026-10", "1002", "GOMAS", 7.5, 0.0]]
    assert df.groupby(["ANO_MES", "COD_CLIENTE"])["ORCADO"].sum().tolist() == [90.0, 7.5]
    assert x["gabarito"] == {"2026-09": 90.0, "2026-10": 7.5} and x["gabarito_kg"] == {"2026-09": 5.0}
    assert metas.ano_mes_periodo(pd.Series(["2026-11", "46266", None], dtype=object)).tolist()[:2] == ["2026-11", "2026-09"]


def test_d52_metas_tipo_desconhecido_chave_repetida_e_periodo_vazio_abortam():
    p = pd.Timestamp("2026-09-01")
    assert aborta(metas.ler_arquivo, _metas("m_tipo.xlsx", [(1, "GOMAS", p, "CAIXAS", 1.0)]))
    assert aborta(metas.ler_arquivo, _metas("m_dup.xlsx", [(1, "GOMAS", p, "VALOR (R$)", 1.0), (1, "GOMAS", p, "VALOR (R$)", 2.0)]))
    assert aborta(metas.ler_arquivo, _metas("m_per.xlsx", [(1, "GOMAS", None, "VALOR (R$)", 1.0)]))


def test_d52_conferencia_bi_x_arquivo_so_avisa():
    meta = pd.DataFrame({"COD_CLIENTE": ["1", "2"], "ORCADO": [100.0, 50.0]})
    bi = pd.DataFrame({"COD_CLIENTE": ["1", "2"], "ORCADO": [100.0, 40.0]})
    av, dif = metas.conferir_bi(meta, bi)
    assert len(av) == 1 and dif["COD_CLIENTE"].tolist() == ["2"]
    assert metas.conferir_bi(meta, bi.assign(ORCADO=[100.0, 50.0]))[0] == []


if __name__ == "__main__":
    testes = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    falhas = 0
    for nome, fn in testes:
        try:
            fn()
            print(f"  ok    {nome}")
        except Exception as e:                                   # noqa: BLE001
            falhas += 1
            print(f" FALHA  {nome}: {type(e).__name__}: {e}")
    print(f"\n{len(testes) - falhas}/{len(testes)} testes ok")
    sys.exit(1 if falhas else 0)
