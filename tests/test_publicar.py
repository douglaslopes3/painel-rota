# -*- coding: utf-8 -*-
"""Testes da etapa 6 · publicar (D-39): a trava da D-28, o tudo ou nada, a cópia conferida e a cópia extra do head (D-65).

    python tests/test_publicar.py

Tudo acontece em pasta temporária: o destino e a pasta de ensaio do config são trocados
em memória antes de cada teste. Nenhum teste toca em `Painéis Comerciais`.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
for _f in (sys.stdout, sys.stderr):
    try:
        _f.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass

from rota import publicar  # noqa: E402
from rota.utils import log as L  # noqa: E402
from rota.utils.config import CFG  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="rota_pub_"))
L.abrir()


def _cenario(nome: str, extras: list | None = None) -> dict:
    """Dois painéis 'gerados' (1 head N1 + 1 supervisor N3) em pasta temporária; destino real e ensaio apontados para dentro
    dela. `extras` = `publicacao.copias_extras` do cenário (padrão: nenhuma, para os testes da D-39 não mudarem)."""
    raiz = TMP / nome
    (raiz / "local").mkdir(parents=True)
    CFG["publicacao"].update({"destino": str(raiz / "real"), "pasta_ensaio": str(raiz / "ensaio"), "liberada": False,
                              "criar_pasta": True, "pular_se_identico": True, "copias_extras": extras or []})
    gerados = {}
    for rot, nivel in (("20 - ATACADO - HEAD UM", "N1"), ("2310 - Superv_PR/CO - FULANO", "N3")):
        arq = raiz / "local" / (publicar.pasta_usuario(rot) + ".html")
        arq.write_text("<html>" + rot + "</html>", encoding="utf-8")
        gerados[rot] = {"arquivo": str(arq), "nivel": nivel}
    return gerados


def _arquivos(pasta: Path) -> list[str]:
    return sorted(str(a.relative_to(pasta)).replace("\\", "/") for a in pasta.rglob("*") if a.is_file()) if pasta.exists() else []


def test_pasta_do_usuario_troca_caractere_invalido_por_hifen():
    assert publicar.pasta_usuario("22000 - Ger Reg_RJ/MG/ES - ERBINO BOTELHO") == "22000 - Ger Reg_RJ-MG-ES - ERBINO BOTELHO"


def test_plano_lista_e_nao_grava_nada():
    g = _cenario("plano")
    r = publicar.executar(g, [], "plano")
    assert [i["situacao"] for i in r["itens"]] == ["novo", "novo"] and not r["erros"]
    assert not (TMP / "plano" / "real").exists() and not (TMP / "plano" / "ensaio").exists()


def test_publicar_sem_liberacao_no_config_recusa_e_nao_copia():
    g = _cenario("trava")
    r = publicar.executar(g, [], "publicar")
    assert r["erros"] and not r["itens"] and not (TMP / "trava" / "real").exists()          # D-28: a flag sozinha não publica


def test_ensaio_copia_so_para_a_pasta_de_ensaio_e_repete_sem_mudanca():
    g = _cenario("ensaio")
    r = publicar.executar(g, [], "ensaio")
    assert [i["situacao"] for i in r["itens"]] == ["publicado", "publicado"] and not (TMP / "ensaio" / "real").exists()
    assert _arquivos(TMP / "ensaio" / "ensaio") == ["20 - ATACADO - HEAD UM/Painel_Rota.html", "2310 - Superv_PR-CO - FULANO/Painel_Rota.html"]
    assert [i["situacao"] for i in publicar.executar(g, [], "ensaio")["itens"]] == ["sem mudanca", "sem mudanca"]


def test_publicar_liberado_copia_confere_e_nao_apaga_o_que_ja_esta_na_pasta():
    g = _cenario("real")
    vizinho = TMP / "real" / "real" / "20 - ATACADO - HEAD UM" / "Dashboard_Gerencial.html"
    vizinho.parent.mkdir(parents=True)
    vizinho.write_text("gerencial", encoding="utf-8")
    CFG["publicacao"]["liberada"] = True
    r = publicar.executar(g, [], "publicar")
    assert not r["erros"] and [i["situacao"] for i in r["itens"]] == ["publicado", "publicado"]
    assert vizinho.read_text(encoding="utf-8") == "gerencial" and not list((TMP / "real" / "real").rglob("*.tmp"))
    Path(g["20 - ATACADO - HEAD UM"]["arquivo"]).write_text("<html>novo</html>", encoding="utf-8")      # base nova -> só esse é recopiado
    assert [i["situacao"] for i in publicar.executar(g, [], "publicar")["itens"]] == ["publicado", "sem mudanca"]


def test_falha_em_uma_visao_nao_publica_nenhuma():
    g = _cenario("tudo_ou_nada")
    CFG["publicacao"]["liberada"] = True
    r = publicar.executar(g, ["'2110 - X': VAZAMENTO"], "publicar")
    assert r["erros"] and not (TMP / "tudo_ou_nada" / "real").exists()


def test_pasta_inexistente_com_criar_pasta_desligado_e_erro_so_daquela_visao():
    g = _cenario("sem_pasta")
    CFG["publicacao"].update({"liberada": True, "criar_pasta": False})
    (TMP / "sem_pasta" / "real" / "20 - ATACADO - HEAD UM").mkdir(parents=True)
    r = publicar.executar(g, [], "publicar")
    assert [i["situacao"].split(":")[0] for i in r["itens"]] == ["publicado", "erro"] and len(r["erros"]) == 1


FULL = [{"nivel": "N1", "pasta": "Dashboard - Full"}]


def test_copia_extra_leva_o_head_para_a_pasta_full_sem_apagar_o_dashboard():
    g = _cenario("full", FULL)
    vizinho = TMP / "full" / "real" / "Dashboard - Full" / "Dashboard_Gerencial.html"
    vizinho.parent.mkdir(parents=True)
    vizinho.write_text("gerencial full", encoding="utf-8")
    CFG["publicacao"]["liberada"] = True
    r = publicar.executar(g, [], "publicar")
    assert not r["erros"] and [i["situacao"] for i in r["itens"]] == ["publicado", "publicado", "publicado"]
    assert _arquivos(TMP / "full" / "real") == ["20 - ATACADO - HEAD UM/Painel_Rota.html", "2310 - Superv_PR-CO - FULANO/Painel_Rota.html",
                                                "Dashboard - Full/Dashboard_Gerencial.html", "Dashboard - Full/Painel_Rota.html"]
    full = (TMP / "full" / "real" / "Dashboard - Full" / "Painel_Rota.html").read_text(encoding="utf-8")
    assert full == Path(g["20 - ATACADO - HEAD UM"]["arquivo"]).read_text(encoding="utf-8")          # é o painel do head, byte a byte
    assert vizinho.read_text(encoding="utf-8") == "gerencial full"
    assert [i["situacao"] for i in publicar.executar(g, [], "publicar")["itens"]] == ["sem mudanca"] * 3


def test_copia_extra_no_ensaio_vai_para_a_pasta_de_ensaio():
    g = _cenario("full_ensaio", FULL)
    r = publicar.executar(g, [], "ensaio")
    assert not r["erros"] and not (TMP / "full_ensaio" / "real").exists()
    assert "Dashboard - Full/Painel_Rota.html" in _arquivos(TMP / "full_ensaio" / "ensaio")


def test_copia_extra_sem_visao_do_nivel_e_erro_so_dela():
    g = _cenario("full_sem_n1", FULL)
    g = {r: v for r, v in g.items() if v["nivel"] != "N1"}
    CFG["publicacao"]["liberada"] = True
    r = publicar.executar(g, [], "publicar")
    assert [i["situacao"].split(":")[0] for i in r["itens"]] == ["publicado", "erro"] and len(r["erros"]) == 1
    assert not (TMP / "full_sem_n1" / "real" / "Dashboard - Full").exists()


def test_copia_extra_entra_no_tudo_ou_nada():
    g = _cenario("full_falha", FULL)
    CFG["publicacao"]["liberada"] = True
    r = publicar.executar(g, ["'2310 - X': VAZAMENTO"], "publicar")
    assert r["erros"] and not (TMP / "full_falha" / "real").exists()


def _com_vendedor(nome: str) -> dict:
    """Cenário + 1 painel de vendedor (N4), com o N4 na lista dos níveis que não criam pasta (D-70)."""
    g = _cenario(nome)
    CFG["publicacao"]["niveis_sem_criar_pasta"] = ["N4"]
    arq = TMP / nome / "local" / "101.html"
    arq.write_text("<html>101</html>", encoding="utf-8")
    g["101 - FULANO"] = {"arquivo": str(arq), "nivel": "N4"}
    return g


def test_d70_vendedor_sem_pasta_no_destino_e_erro_so_dele_e_a_pasta_nao_e_criada():
    g = _com_vendedor("n4_sem_pasta")
    CFG["publicacao"]["liberada"] = True
    assert [i["situacao"].split(":")[0] for i in publicar.executar(g, [], "plano")["itens"]] == ["erro", "novo", "novo"]     # o plano já acusa
    r = publicar.executar(g, [], "publicar")
    assert [i["situacao"].split(":")[0] for i in r["itens"]] == ["erro", "publicado", "publicado"] and len(r["erros"]) == 1
    assert not (TMP / "n4_sem_pasta" / "real" / "101 - FULANO").exists()


def test_d70_vendedor_com_pasta_no_destino_publica_e_o_ensaio_olha_o_destino_real():
    g = _com_vendedor("n4_com_pasta")
    r = publicar.executar(g, [], "ensaio")                                    # pasta ainda não existe no destino real: o ensaio acusa
    assert len(r["erros"]) == 1 and "101 - FULANO/Painel_Rota.html" not in _arquivos(TMP / "n4_com_pasta" / "ensaio")
    (TMP / "n4_com_pasta" / "real" / "101 - FULANO").mkdir(parents=True)
    r = publicar.executar(g, [], "ensaio")
    assert not r["erros"] and "101 - FULANO/Painel_Rota.html" in _arquivos(TMP / "n4_com_pasta" / "ensaio")
    CFG["publicacao"]["liberada"] = True
    r = publicar.executar(g, [], "publicar")
    assert not r["erros"] and "101 - FULANO/Painel_Rota.html" in _arquivos(TMP / "n4_com_pasta" / "real")


def test_d70_pasta_com_painel_fora_do_plano_vira_aviso_e_nao_e_apagada():
    g = _cenario("orfao")
    velho = TMP / "orfao" / "real" / "999 - SAIU DA ROTA" / "Painel_Rota.html"
    velho.parent.mkdir(parents=True)
    velho.write_text("antigo", encoding="utf-8")
    assert publicar._orfaos(publicar.plano(g, "publicar")) == ["999 - SAIU DA ROTA"]
    CFG["publicacao"]["liberada"] = True
    assert not publicar.executar(g, [], "publicar")["erros"] and velho.read_text(encoding="utf-8") == "antigo"


if __name__ == "__main__":
    original = dict(CFG["publicacao"])
    testes = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    falhas = 0
    for nome, fn in testes:
        try:
            fn()
            print(f"  ok    {nome}")
        except Exception as e:                                   # noqa: BLE001
            falhas += 1
            print(f" FALHA  {nome}: {type(e).__name__}: {e}")
        finally:
            CFG["publicacao"].clear(); CFG["publicacao"].update(original)
    print(f"\n{len(testes) - falhas}/{len(testes)} testes ok")
    sys.exit(1 if falhas else 0)
