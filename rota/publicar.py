# -*- coding: utf-8 -*-
"""Etapa 6 · publicar: leva o HTML de cada visão para a pasta do usuário (D-05).

    <publicacao.destino>/<rótulo da hierarquia>/<painel.arquivo>
    ex.: Painéis Comerciais/Gerencial/2110 - Superv_SPC 1 - MARCO MASSON/Painel_Rota.html

Cópias extras (D-65, `publicacao.copias_extras`): a visão de um nível (hoje o N1, a versão "full" do Ademir) vai TAMBÉM para
uma pasta fixa, relativa ao destino — `Painéis Comerciais/Gerencial/Dashboard - Full/Painel_Rota.html`, para o Santarosa.
É o mesmo HTML, com as mesmas regras abaixo.

Três modos, do mais inofensivo ao real:

    plano    (padrão)      só LISTA o que seria copiado e para onde. Não grava nada.
    ensaio   (--ensaio)    copia de verdade, mas para `publicacao.pasta_ensaio` (pasta local): exercita
                           a cópia, a conferência de md5 e o "sem mudança" sem tocar no destino real.
    publicar (--publicar)  copia para o destino real. Exige DUAS chaves: a flag na linha de comando E
                           `publicacao.liberada: true` no config — que só o Douglas vira, depois da
                           validação com o time (D-28). Uma sem a outra não publica.

Regras da cópia (as do DN): tudo ou nada — se alguma visão falhou na geração, NENHUMA é publicada
(os painéis de um nível somam o de cima; publicar metade deixaria os níveis inconsistentes); conteúdo
idêntico ao já publicado não é recopiado (o OneDrive não ressincroniza); a cópia vai para um `.tmp` e
troca de nome no fim; o md5 do destino é conferido depois. Nada é apagado na pasta do usuário: os
painéis do Gerencial e do DN moram lá.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
from pathlib import Path

from .utils import log as L
from .utils.config import CFG, caminho

MODOS = ("plano", "ensaio", "publicar")


def pasta_usuario(rotulo: str) -> str:
    """Pasta = rótulo completo, com os caracteres inválidos de pasta trocados por '-' ('Superv_PR/CO' -> 'Superv_PR-CO').
    É a mesma regra do DN, que criou as pastas de `Painéis Comerciais/Gerencial`."""
    return re.sub(r'[<>:"/\\|?*]', "-", str(rotulo)).strip(" .")[:100]


def _md5(arq: Path) -> str:
    h = hashlib.md5()
    with open(arq, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def base(modo: str) -> Path:
    pub = CFG["publicacao"]
    return caminho(os.path.expandvars(str(pub["pasta_ensaio" if modo == "ensaio" else "destino"]))).resolve()


def _item(rotulo: str, origem: Path, destino: Path) -> dict:
    md5 = _md5(origem)
    igual = destino.exists() and destino.stat().st_size == origem.stat().st_size and _md5(destino) == md5
    return {"rotulo": rotulo, "origem": str(origem), "destino": str(destino), "md5": md5, "pasta_existe": destino.parent.exists(),
            "situacao": "sem mudanca" if igual else ("substitui" if destino.exists() else "novo")}


def _extras(gerados: dict, raiz: Path, nome: str) -> list[dict]:
    """D-65: uma linha por `publicacao.copias_extras` ({nivel, pasta}). A visão do nível tem de ser ÚNICA entre as geradas;
    zero ou mais de uma vira item com erro (só esta cópia falha, as pastas dos usuários seguem)."""
    out = []
    for cx in CFG["publicacao"].get("copias_extras") or []:
        nivel, pasta = str(cx["nivel"]), str(cx["pasta"])
        cand = sorted(r for r, g in gerados.items() if g.get("nivel") == nivel)
        destino = raiz / pasta / nome
        if len(cand) != 1:
            motivo = "nenhuma visao gerada" if not cand else f"{len(cand)} visoes ({', '.join(cand)})"
            out.append({"rotulo": f"{nivel} -> {pasta}", "origem": "", "destino": str(destino), "md5": "", "extra": True,
                        "pasta_existe": destino.parent.exists(), "situacao": f"erro: copia extra exige 1 visao {nivel}; ha {motivo}"})
            continue
        out.append({**_item(f"{cand[0]} -> {pasta}", Path(gerados[cand[0]]["arquivo"]), destino), "extra": True})
    return out


def plano(gerados: dict, modo: str) -> list[dict]:
    """`gerados`: rótulo da visão -> {"arquivo": caminho do HTML local, "nivel": N1|N2|N3, …}. Uma linha por visão (pasta do
    usuário) e uma por cópia extra (D-65), sem gravar nada."""
    raiz, nome = base(modo), CFG["painel"]["arquivo"]
    # D-70: nível que NÃO cria pasta (hoje o N4). A pasta do vendedor tem de existir no destino REAL (é lá que está o
    # compartilhamento); sem ela, erro só daquele painel, em qualquer modo — o plano e o ensaio já acusam.
    sem_criar, real = set(CFG["publicacao"].get("niveis_sem_criar_pasta") or []), base("publicar")
    out = []
    for rotulo, g in sorted(gerados.items()):
        it = _item(rotulo, Path(g["arquivo"]), raiz / pasta_usuario(rotulo) / nome)
        if g.get("nivel") in sem_criar and not (real / pasta_usuario(rotulo)).is_dir():
            it["situacao"] = f"erro: pasta do usuario inexistente no destino ({real / pasta_usuario(rotulo)}); o nivel {g['nivel']} nao cria pasta (D-70)"
        out.append(it)
    return out + _extras(gerados, raiz, nome)


def _orfaos(itens: list[dict]) -> list[str]:
    """D-70: pastas do destino REAL que têm o arquivo do painel e não estão no plano desta execução (vendedor que saiu da rota,
    rótulo que mudou). Nada é apagado (D-39): só aviso, para o painel parado não passar despercebido."""
    real, nome = base("publicar"), CFG["painel"]["arquivo"]
    if not real.is_dir():
        return []
    previstas = {Path(i["destino"]).parent.name for i in itens}
    return sorted(d.name for d in real.iterdir() if d.is_dir() and d.name not in previstas and (d / nome).is_file())


def _copiar(item: dict) -> str:
    origem, destino = Path(item["origem"]), Path(item["destino"])
    if not destino.parent.exists():
        if not CFG["publicacao"].get("criar_pasta", True):
            return f"erro: pasta inexistente ({destino.parent})"
        destino.parent.mkdir(parents=True, exist_ok=True)
        L.log(f"{item['rotulo']}: pasta criada em {destino.parent}", "aviso")
    if item["situacao"] == "sem mudanca" and CFG["publicacao"].get("pular_se_identico", True):
        return "sem mudanca"
    tmp = destino.with_name(destino.name + ".tmp")
    try:
        shutil.copyfile(origem, tmp)
        os.replace(tmp, destino)
    except OSError as e:
        return f"erro: {e}"
    return "publicado" if _md5(destino) == item["md5"] else "erro: md5 divergente apos a copia"


def executar(gerados: dict, falhas: list[str], modo: str = "plano") -> dict:
    """Devolve {"modo", "destino", "itens", "erros"}. Em `plano` nada é gravado."""
    if modo not in MODOS:
        raise ValueError(f"modo de publicacao invalido: {modo!r} (use {MODOS})")
    L.etapa_inicio(f"6 · PUBLICAR ({modo})")
    res = {"modo": modo, "destino": str(base(modo)), "itens": [], "erros": []}

    def fim(situacao: str) -> dict:
        L.etapa_fim(situacao, modo=modo, itens=len(res["itens"]), erros=len(res["erros"]))
        return res

    if not gerados:
        L.log("nenhum painel gerado nesta execucao: nada a publicar", "aviso")
        return fim("pulada")
    if modo == "publicar" and not CFG["publicacao"].get("liberada", False):
        res["erros"].append("publicacao NAO liberada no config (publicacao.liberada: false — D-28)")
        L.log("--publicar pedido, mas `publicacao.liberada` esta false no config (D-28: so depois da validacao com o time). "
              "NADA foi publicado. Para ensaiar a copia sem tocar no destino real, use --ensaio.", "erro")
        return fim("bloqueada")
    if falhas and modo != "plano":
        res["erros"].append(f"{len(falhas)} falha(s) na geracao dos paineis: nenhuma visao publicada (tudo ou nada)")
        L.log(f"{len(falhas)} falha(s) na geracao dos paineis — NENHUMA visao foi publicada (tudo ou nada).", "erro")
        return fim("bloqueada")

    res["itens"] = plano(gerados, modo)
    for it in res["itens"]:
        if it["situacao"].startswith("erro"):                       # cópia extra sem visão única (D-65) ou N4 sem pasta (D-70): nada a copiar
            res["erros"].append(f"{it['rotulo']}: {it['situacao']}")
        elif modo != "plano":
            it["situacao"] = _copiar(it)
            if it["situacao"].startswith("erro"):
                res["erros"].append(f"{it['rotulo']}: {it['situacao']}")
        nivel = "erro" if it["situacao"].startswith("erro") else ("aviso" if not it["pasta_existe"] else "ok")
        L.log(f"{it['situacao']:<12} {it['rotulo']:<46} -> {it['destino']}" + ("" if it["pasta_existe"] else "   (a pasta NAO existia)"), nivel)
    orfaos = _orfaos(res["itens"])
    if orfaos:
        L.log(f"{len(orfaos)} pasta(s) do destino com {CFG['painel']['arquivo']} sem visao nesta execucao (painel PARADO, nada foi apagado): {orfaos}", "aviso")
    if modo == "plano":
        L.log(f"PLANO de publicacao: {len(res['itens'])} arquivo(s) listados, NADA copiado. Use --ensaio para testar a copia em pasta local; "
              "--publicar so funciona com `publicacao.liberada: true` (D-28).")
    else:
        n = sum(i["situacao"] == "publicado" for i in res["itens"])
        L.log(f"{modo.upper()}: {n} copiado(s), {sum(i['situacao'] == 'sem mudanca' for i in res['itens'])} sem mudanca, {len(res['erros'])} erro(s) "
              f"em {res['destino']}", "ok" if not res["erros"] else "erro")
    return fim("ok" if not res["erros"] else "com erros")
