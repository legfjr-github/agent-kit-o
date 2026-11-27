#!/usr/bin/env python3
"""Manutenção do cofre: mantém pequenos os arquivos lidos em toda sessão.

    python cofre.py tamanho                 # quanto custa ler 00, 01 e 02
    python cofre.py manter [--aplicar]      # rotaciona o log, enxuga os passos e o índice
    python cofre.py rotacionar [--aplicar]  # dias antigos do 01_LOG_DIARIO vão para log/AAAA-MM.md
    python cofre.py passos [--aplicar]      # 02_PROXIMOS_PASSOS: concluídos saem, detalhe vai para a nota do projeto
    python cofre.py indice [--aplicar]      # 00_INDICE: entradas longas viram uma linha curta
    python cofre.py revisar                 # links quebrados, notas fora do índice, linhas longas

Sem --aplicar só mostra o que faria. Nada é apagado: o log antigo vai para log/, os itens
concluídos para log/passos_concluidos.md, o detalhe dos passos para a nota do projeto, e o
texto anterior continua no git. Opções: --cofre <pasta> (padrão VAULT_PATH ou
~/Documents/agent-kit/vault), --dias N (dias mantidos no log, padrão 7).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

LOG_DIAS = 7
PASSO_MAX = 220
INDICE_MAX = 200
LIMITES_KB = {"00_INDICE.md": 20, "01_LOG_DIARIO.md": 60, "02_PROXIMOS_PASSOS.md": 24}

RE_DATA = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
RE_LINK = re.compile(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")
CABECALHO_DIA = "## 📅"
CABECALHO_ARQUIVO = "## 🗄️ Arquivo do log"
DETALHE_PASSOS = "## Próximos passos (detalhe)"


# ---------------------------------------------------------------- utilidades

def cofre_padrao() -> Path:
    if os.environ.get("VAULT_PATH"):
        return Path(os.environ["VAULT_PATH"])
    do_kit = Path(__file__).resolve().parents[1] / "vault"
    return do_kit if (do_kit / "00_INDICE.md").exists() else Path.home() / "Documents" / "agent-kit" / "vault"


def ler(p: Path) -> str:
    return p.read_text(encoding="utf-8") if p.exists() else ""


def gravar(p: Path, texto: str) -> None:
    """Grava por arquivo temporário e troca, para outro processo nunca ler o arquivo pela metade."""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(texto, encoding="utf-8", newline="\n")
    os.replace(tmp, p)


def data_de(texto: str) -> date | None:
    m = RE_DATA.search(texto)
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def nota_existe(cofre: Path, link: str) -> Path | None:
    alvo = cofre / (link.strip() + ".md")
    if alvo.exists():
        return alvo
    # o Obsidian também resolve só pelo nome do arquivo
    nome = Path(link.strip()).name + ".md"
    achados = [p for p in cofre.rglob(nome) if ".obsidian" not in p.parts]
    return achados[0] if len(achados) == 1 else None


def encurtar(texto: str, limite: int) -> str:
    if len(texto) <= limite:
        return texto
    corte = texto[: limite - 1]
    fim = max(corte.rfind(". "), corte.rfind("; "))
    if fim >= limite // 2:
        return corte[: fim + 1]
    return corte[: corte.rfind(" ")].rstrip(",;:—– ") + "…"


# ---------------------------------------------------------------- log diário

def separar_dias(texto: str) -> tuple[str, list[str]]:
    """Devolve (texto antes do primeiro dia, blocos de dia). Remove a seção de arquivo gerada."""
    if CABECALHO_ARQUIVO in texto:
        texto = texto[: texto.index(CABECALHO_ARQUIVO)]
    partes = re.split(r"(?m)^(?=## 📅)", texto)
    preambulo = partes[0] if partes and not partes[0].startswith(CABECALHO_DIA) else ""
    blocos = [b.rstrip() + "\n" for b in partes if b.startswith(CABECALHO_DIA)]
    return preambulo, blocos


def ordenar_dias(blocos: list[str]) -> list[str]:
    # estável: blocos do mesmo dia mantêm a ordem em que estavam
    return sorted(blocos, key=lambda b: data_de(b.splitlines()[0]) or date.max, reverse=True)


def rotacionar(cofre: Path, dias: int, aplicar: bool, hoje: date | None = None) -> list[str]:
    hoje = hoje or date.today()
    limite = hoje - timedelta(days=dias)
    arq_log = cofre / "01_LOG_DIARIO.md"
    preambulo, blocos = separar_dias(ler(arq_log))
    ficam, saem = [], {}
    for b in blocos:
        d = data_de(b.splitlines()[0])
        if d is None or d >= limite:
            ficam.append(b)
        else:
            saem.setdefault(f"{d.year:04d}-{d.month:02d}", []).append(b)

    relato = [f"log: {len(ficam)} dia(s) ficam, {sum(len(v) for v in saem.values())} vão para log/"]
    if not saem:
        return relato

    pasta = cofre / "log"
    meses = set(p.stem for p in pasta.glob("????-??.md")) | set(saem)
    for mes, novos in sorted(saem.items()):
        arq = pasta / f"{mes}.md"
        _, existentes = separar_dias(ler(arq))
        ano, m = mes.split("-")
        texto = f"# Log diário de {m}/{ano}\n\n" + "\n".join(ordenar_dias(existentes + novos))
        relato.append(f"  {arq.relative_to(cofre).as_posix()}: +{len(novos)} dia(s)")
        if aplicar:
            gravar(arq, texto)

    rodape = (
        f"{CABECALHO_ARQUIVO}\n\nDias anteriores a {limite:%d/%m/%Y}: "
        + ", ".join(f"[[log/{m}]]" for m in sorted(meses, reverse=True))
        + ".\n"
    )
    novo = preambulo + "\n".join(ordenar_dias(ficam)) + "\n" + rodape
    if aplicar:
        gravar(arq_log, novo)
    return relato


# ---------------------------------------------------------------- próximos passos

def separar_secoes(texto: str) -> tuple[str, list[list[str]]]:
    linhas = texto.splitlines()
    preambulo, secoes, atual = [], [], None
    for linha in linhas:
        if linha.startswith("## "):
            atual = [linha]
            secoes.append(atual)
        elif atual is None:
            preambulo.append(linha)
        else:
            atual.append(linha)
    return "\n".join(preambulo), secoes


def itens_da_secao(corpo: list[str]) -> list[tuple[str, list[str]]]:
    """Agrupa as linhas em ('item', linhas) ou ('texto', linhas). Item = '- [ ]' / '- [x]' + continuação recuada."""
    grupos: list[tuple[str, list[str]]] = []
    for linha in corpo:
        if re.match(r"^- \[[ xX]\]", linha):
            grupos.append(("item", [linha]))
        elif grupos and grupos[-1][0] == "item" and linha.startswith((" ", "\t")) and linha.strip():
            grupos[-1][1].append(linha)
        else:
            grupos.append(("texto", [linha]))
    return grupos


def titulo_do_item(linha: str) -> str:
    m = re.search(r"\*\*(.+?)\*\*", linha)
    t = m.group(1).strip() if m else re.sub(r"^- \[[ xX]\]\s*", "", linha)
    return t.rstrip(":").strip()


def anexar_detalhe(nota: Path, titulo_secao: str, itens: list[str]) -> str:
    texto = ler(nota).rstrip("\n")
    bloco = "\n".join(itens)
    marca = f"<!-- de 02_PROXIMOS_PASSOS: {titulo_secao} -->"
    if DETALHE_PASSOS in texto:
        i = texto.index(DETALHE_PASSOS) + len(DETALHE_PASSOS)
        return texto[:i] + "\n\n" + marca + "\n" + bloco + texto[i:] + "\n"
    return texto + f"\n\n{DETALHE_PASSOS}\n\n{marca}\n{bloco}\n"


def enxugar_passos(cofre: Path, aplicar: bool, hoje: date | None = None) -> list[str]:
    hoje = hoje or date.today()
    arq = cofre / "02_PROXIMOS_PASSOS.md"
    preambulo, secoes = separar_secoes(ler(arq))
    concluidos: list[str] = []
    detalhes: dict[Path, list[tuple[str, str]]] = {}
    sem_nota: list[str] = []
    novas_secoes = []

    for secao in secoes:
        cab, corpo = secao[0], secao[1:]
        links_cab = RE_LINK.findall(cab)
        nota_secao = next((n for n in (nota_existe(cofre, l) for l in links_cab) if n), None)
        nova = [cab]
        for tipo, linhas in itens_da_secao(corpo):
            if tipo == "texto":
                nova.extend(linhas)
                continue
            item = "\n".join(linhas)
            if re.match(r"^- \[[xX]\]", linhas[0]):
                concluidos.append(f"- {cab[3:].strip()}: {item[2:]}")
                continue
            if len(item) <= PASSO_MAX:
                nova.extend(linhas)
                continue
            nota = nota_secao or next(
                (n for n in (nota_existe(cofre, l) for l in RE_LINK.findall(item)) if n), None
            )
            if nota is None:
                sem_nota.append(titulo_do_item(linhas[0])[:80])
                nova.extend(linhas)
                continue
            link = nota.relative_to(cofre).with_suffix("").as_posix()
            curto = encurtar(titulo_do_item(linhas[0]), PASSO_MAX - len(link) - 20)
            nova.append(f"- [ ] **{curto}** → [[{link}]]")
            detalhes.setdefault(nota, []).append((cab[3:].strip(), item))
        novas_secoes.append(nova)

    relato = [
        f"passos: {len(concluidos)} concluído(s) arquivado(s), "
        f"{sum(len(v) for v in detalhes.values())} item(ns) com detalhe movido para {len(detalhes)} nota(s)"
    ]
    if sem_nota:
        relato.append(f"  {len(sem_nota)} item(ns) longo(s) sem nota de projeto: " + "; ".join(sem_nota[:5]))
    if not concluidos and not detalhes:
        return relato

    if aplicar:
        for nota, itens in detalhes.items():
            por_secao: dict[str, list[str]] = {}
            for sec, item in itens:
                por_secao.setdefault(sec, []).append(item)
            for sec, lista in por_secao.items():
                gravar(nota, anexar_detalhe(nota, sec, lista))
        if concluidos:
            arq_c = cofre / "log" / "passos_concluidos.md"
            antigo = ler(arq_c) or "# Itens concluídos retirados do 02_PROXIMOS_PASSOS\n"
            gravar(arq_c, antigo.rstrip("\n") + f"\n\n## {hoje:%d/%m/%Y}\n\n" + "\n".join(concluidos) + "\n")
        corpo = "\n\n".join("\n".join(s).rstrip() for s in novas_secoes)
        texto = (preambulo.rstrip() + "\n\n" if preambulo.strip() else "") + corpo + "\n"
        gravar(arq, re.sub(r"\n{3,}", "\n\n", texto))
    for nota, itens in detalhes.items():
        relato.append(f"  {nota.relative_to(cofre).as_posix()}: +{len(itens)}")
    return relato


# ---------------------------------------------------------------- índice

def enxugar_indice(cofre: Path, aplicar: bool) -> list[str]:
    arq = cofre / "00_INDICE.md"
    linhas = ler(arq).splitlines()
    mudou = 0
    for i, linha in enumerate(linhas):
        m = re.match(r"^(- \[\[[^\]]+\]\][^:]*:\s*)(.*)$", linha)
        if m and len(linha) > INDICE_MAX:
            linhas[i] = m.group(1) + encurtar(m.group(2), INDICE_MAX - len(m.group(1)))
            mudou += 1
    if mudou and aplicar:
        gravar(arq, "\n".join(linhas) + "\n")
    return [f"índice: {mudou} entrada(s) encurtada(s) para até {INDICE_MAX} caracteres"]


# ---------------------------------------------------------------- relatórios

def tamanho(cofre: Path) -> list[str]:
    out = []
    for nome, kb in LIMITES_KB.items():
        n = len(ler(cofre / nome).encode("utf-8"))
        aviso = "  ACIMA DO LIMITE" if n > kb * 1024 else ""
        out.append(f"{nome}: {n / 1024:.1f} KB (~{n // 4:,} tokens), limite {kb} KB{aviso}".replace(",", "."))
    return out


def revisar(cofre: Path) -> list[str]:
    notas = {p.relative_to(cofre).with_suffix("").as_posix(): p for p in cofre.rglob("*.md")
             if ".obsidian" not in p.parts and not p.name.endswith(".tmp")}
    quebrados = set()
    for rel, p in notas.items():
        if rel.startswith("log/"):
            continue
        for link in RE_LINK.findall(ler(p)):
            if link.strip() and nota_existe(cofre, link) is None and "{{" not in link:
                quebrados.add(f"{rel} → [[{link.strip()}]]")
    indice = ler(cofre / "00_INDICE.md")
    no_indice = {l.strip() for l in RE_LINK.findall(indice)}
    fora = sorted(r for r in notas if not r.startswith(("log/", "orquestracao/")) and r not in no_indice
                  and r not in {"00_INDICE", "01_LOG_DIARIO", "02_PROXIMOS_PASSOS", "README"})
    longos = [l[:70] for l in ler(cofre / "02_PROXIMOS_PASSOS.md").splitlines()
              if l.startswith("- [") and len(l) > PASSO_MAX]
    out = tamanho(cofre)
    out.append(f"links quebrados: {len(quebrados)}")
    out += [f"  {q}" for q in sorted(quebrados)[:30]]
    out.append(f"notas fora do índice: {len(fora)}")
    out += [f"  {f}" for f in fora[:30]]
    out.append(f"passos com mais de {PASSO_MAX} caracteres: {len(longos)}")
    return out


def main(argv: list[str] | None = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("acao", choices=["tamanho", "manter", "rotacionar", "passos", "indice", "revisar"])
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--cofre", type=Path, default=None)
    ap.add_argument("--dias", type=int, default=LOG_DIAS)
    a = ap.parse_args(argv)
    cofre = (a.cofre or cofre_padrao()).resolve()
    if not (cofre / "00_INDICE.md").exists():
        print(f"cofre não encontrado em {cofre}", file=sys.stderr)
        return 2

    if a.acao == "tamanho":
        out = tamanho(cofre)
    elif a.acao == "revisar":
        out = revisar(cofre)
    else:
        out = []
        if a.acao in ("manter", "rotacionar"):
            out += rotacionar(cofre, a.dias, a.aplicar)
        if a.acao in ("manter", "passos"):
            out += enxugar_passos(cofre, a.aplicar)
        if a.acao in ("manter", "indice"):
            out += enxugar_indice(cofre, a.aplicar)
        if a.aplicar:
            out += tamanho(cofre)
        else:
            out.append("(simulação: rode com --aplicar para gravar)")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
