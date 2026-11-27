"""Servidor MCP do cofre de conhecimento (stdio).

Ferramentas: list_notes, search_notes (índice FTS5 em .indice/, ranqueado), read_note, write_note. Tudo fica preso à pasta do cofre
(VAULT_PATH, padrão ~/Documents/agent-kit/vault); caminhos com '..' ou absolutos são recusados.
Registro: o install.py do agent-kit registra este servidor no Claude Code, opencode, Antigravity,
Gemini CLI (e Qwen/Windsurf, se houver). À mão: claude mcp add -s user vault -- <python> <este arquivo>
Requer: pip install mcp (o instalador já instala)
"""
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

VAULT = Path(os.environ.get("VAULT_PATH") or Path.home() / "Documents" / "agent-kit" / "vault").resolve()
mcp = FastMCP("vault")


def _caminho(nota: str) -> Path:
    """Converte 'pasta/nota' ou 'pasta/nota.md' num arquivo dentro do cofre; recusa sair dele."""
    nota = nota.strip().replace("\\", "/").removeprefix("[[").removesuffix("]]")
    if not nota.endswith(".md"):
        nota += ".md"
    alvo = (VAULT / nota).resolve()
    if VAULT not in alvo.parents:
        raise ValueError("caminho fora do cofre")
    return alvo


def _rel(p: Path) -> str:
    return p.relative_to(VAULT).with_suffix("").as_posix()


@mcp.tool()
def list_notes(pasta: str = "") -> list[str]:
    """Lista as notas do cofre (sem .md), opcionalmente só de uma pasta (ex.: 'projetos')."""
    base = (VAULT / pasta).resolve() if pasta else VAULT
    if base != VAULT and VAULT not in base.parents:
        raise ValueError("pasta fora do cofre")
    return sorted(_rel(p) for p in base.rglob("*.md") if ".obsidian" not in p.parts)


def _indice_fts():
    """Índice SQLite FTS5 derivado das notas (em .indice/, fora do git). Atualiza só o que mudou."""
    import sqlite3

    pasta = VAULT / ".indice"
    pasta.mkdir(exist_ok=True)
    con = sqlite3.connect(pasta / "busca.sqlite")
    con.execute("CREATE TABLE IF NOT EXISTS arquivos (caminho TEXT PRIMARY KEY, mtime REAL, tamanho INTEGER)")
    con.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS notas USING fts5("
        "caminho UNINDEXED, titulo, texto, tokenize='unicode61 remove_diacritics 2')"
    )
    vistos = {}
    for p in VAULT.rglob("*.md"):
        if ".obsidian" in p.parts or ".indice" in p.parts:
            continue
        st = p.stat()
        vistos[_rel(p)] = (p, st.st_mtime, st.st_size)
    gravados = {c: (m, t) for c, m, t in con.execute("SELECT caminho, mtime, tamanho FROM arquivos")}
    for rel in set(gravados) - set(vistos):
        con.execute("DELETE FROM notas WHERE caminho = ?", (rel,))
        con.execute("DELETE FROM arquivos WHERE caminho = ?", (rel,))
    for rel, (p, mtime, tamanho) in vistos.items():
        if gravados.get(rel) == (mtime, tamanho):
            continue
        try:
            texto = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        con.execute("DELETE FROM notas WHERE caminho = ?", (rel,))
        con.execute("INSERT INTO notas (caminho, titulo, texto) VALUES (?, ?, ?)",
                    (rel, rel.replace("/", " ").replace("_", " "), texto))
        con.execute("INSERT OR REPLACE INTO arquivos VALUES (?, ?, ?)", (rel, mtime, tamanho))
    con.commit()
    return con


def _fora(rel: str, pasta: str, incluir_log: bool) -> bool:
    if pasta and not rel.startswith(pasta + "/"):
        return True
    return not incluir_log and (rel.startswith("log/") or rel == "01_LOG_DIARIO")


def _busca_simples(termo: str, limite: int, pasta: str, incluir_log: bool) -> list[dict]:
    termo_l = termo.lower()
    achados = []
    for p in VAULT.rglob("*.md"):
        rel = _rel(p)
        if ".obsidian" in p.parts or _fora(rel, pasta, incluir_log):
            continue
        try:
            texto = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        i = texto.lower().find(termo_l)
        if i >= 0 or termo_l in p.stem.lower():
            ini = max(0, i - 120) if i >= 0 else 0
            achados.append({"nota": rel, "trecho": texto[ini:ini + 300].replace("\n", " ")})
            if len(achados) >= limite:
                break
    return achados


@mcp.tool()
def search_notes(termo: str, limite: int = 20, pasta: str = "", incluir_log: bool = False) -> list[dict]:
    """Busca palavras nas notas, das mais relevantes para as menos (sem diferenciar maiúsculas e acentos).

    termo: palavras (todas precisam aparecer; se nada vier, basta uma). pasta: limita a uma pasta
    (ex.: 'projetos', 'guias_e_comandos'). incluir_log: inclui o 01_LOG_DIARIO e o histórico em log/ (padrão não).
    Devolve a nota e um trecho com as palavras entre [colchetes]."""
    import re

    limite = max(1, min(limite, 100))
    pasta = pasta.strip().strip("/").replace("\\", "/")
    palavras = re.findall(r"\w+", termo, flags=re.UNICODE)
    if not palavras:
        return []
    try:
        con = _indice_fts()
    except Exception:
        return _busca_simples(termo, limite, pasta, incluir_log)

    sql = (
        "SELECT caminho, snippet(notas, 2, '[', ']', '…', 40) FROM notas "
        "WHERE notas MATCH ? ORDER BY bm25(notas, 0, 5.0, 1.0)"
    )
    achados = []
    try:
        for juncao in (" ", " OR "):
            consulta = juncao.join(f'"{p}"*' for p in palavras)
            for caminho, trecho in con.execute(sql, [consulta]):
                if not _fora(caminho, pasta, incluir_log):
                    achados.append({"nota": caminho, "trecho": trecho.replace("\n", " ")})
                    if len(achados) >= limite:
                        break
            if achados:
                break
    finally:
        con.close()
    return achados


@mcp.tool()
def read_note(nota: str) -> str:
    """Lê uma nota pelo caminho no cofre (ex.: '00_INDICE' ou 'projetos/exemplo_projeto')."""
    alvo = _caminho(nota)
    if not alvo.exists():
        raise FileNotFoundError(f"nota não encontrada: {nota}")
    return alvo.read_text(encoding="utf-8")


@mcp.tool()
def write_note(nota: str, conteudo: str, modo: str = "substituir") -> str:
    """Grava uma nota. modo='substituir' (padrão) ou 'acrescentar' (adiciona ao fim). Cria as pastas que faltarem."""
    if modo not in {"substituir", "acrescentar"}:
        raise ValueError("modo deve ser 'substituir' ou 'acrescentar'")
    if len(conteudo) > 500_000:
        raise ValueError("conteúdo grande demais")
    alvo = _caminho(nota)
    alvo.parent.mkdir(parents=True, exist_ok=True)
    if modo == "acrescentar" and alvo.exists():
        conteudo = alvo.read_text(encoding="utf-8").rstrip("\n") + "\n\n" + conteudo
    alvo.write_text(conteudo, encoding="utf-8")
    return f"gravado: {_rel(alvo)}"


if __name__ == "__main__":
    mcp.run()
