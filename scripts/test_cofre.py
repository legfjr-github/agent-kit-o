"""Testes do cofre.py: python -m unittest scripts/test_cofre.py"""
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cofre  # noqa: E402

HOJE = date(2026, 11, 27)


def montar(base: Path) -> Path:
    (base / "projetos").mkdir()
    (base / "00_INDICE.md").write_text(
        "# Índice\n\n- [[projetos/alfa]]: **Alfa**: " + "descrição longa. " * 30 + "\n- [[projetos/beta]]: curta\n",
        encoding="utf-8",
    )
    (base / "01_LOG_DIARIO.md").write_text(
        "## 📅 27/11/2026\n\n### hoje\n- a\n\n"
        "## 📅 10/11/2026\n\n### antigo\n- b\n\n"
        "## 📅 25/11/2026\n\n### recente\n- c\n\n"
        "## 📅 30/10/2026\n\n### outubro\n- d\n",
        encoding="utf-8",
    )
    (base / "02_PROXIMOS_PASSOS.md").write_text(
        "# Passos\n\n> instrução\n\n"
        "## Alfa ([[projetos/alfa]])\n\n"
        "- [ ] **Item curto (20/11/2026):** faz x.\n"
        "- [ ] **Item longo (21/11/2026):** " + "detalhe técnico " * 30 + "\n"
        "- [x] **Feito (19/11/2026):** pronto.\n\n"
        "## Sem link\n\n"
        "- [ ] **Longo sem nota:** " + "texto " * 60 + "\n",
        encoding="utf-8",
    )
    (base / "projetos" / "alfa.md").write_text("# Alfa\n\nTexto.\n", encoding="utf-8")
    (base / "projetos" / "beta.md").write_text("# Beta\n\n[[projetos/gama]]\n", encoding="utf-8")
    return base


class TestCofre(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = montar(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_simulacao_nao_grava(self):
        antes = {p: p.read_text(encoding="utf-8") for p in self.c.rglob("*.md")}
        cofre.rotacionar(self.c, 7, False, HOJE)
        cofre.enxugar_passos(self.c, False, HOJE)
        cofre.enxugar_indice(self.c, False)
        depois = {p: p.read_text(encoding="utf-8") for p in self.c.rglob("*.md")}
        self.assertEqual(antes, depois)

    def test_rotacao_preserva_tudo_e_ordena(self):
        cofre.rotacionar(self.c, 7, True, HOJE)
        log = (self.c / "01_LOG_DIARIO.md").read_text(encoding="utf-8")
        self.assertLess(log.index("27/11/2026"), log.index("25/11/2026"))
        self.assertNotIn("### antigo", log)
        self.assertIn("[[log/2026-11]]", log)
        nov = (self.c / "log" / "2026-11.md").read_text(encoding="utf-8")
        out = (self.c / "log" / "2026-10.md").read_text(encoding="utf-8")
        self.assertIn("### antigo", nov)
        self.assertIn("### outubro", out)

    def test_rotacao_idempotente_e_acumula(self):
        cofre.rotacionar(self.c, 7, True, HOJE)
        cofre.rotacionar(self.c, 7, True, HOJE)
        nov = (self.c / "log" / "2026-11.md").read_text(encoding="utf-8")
        self.assertEqual(nov.count("### antigo"), 1)
        log = (self.c / "01_LOG_DIARIO.md").read_text(encoding="utf-8")
        self.assertEqual(log.count(cofre.CABECALHO_ARQUIVO), 1)
        # dias depois, o 25/11 também sai e se junta ao mês
        cofre.rotacionar(self.c, 7, True, date(2026, 12, 5))
        nov = (self.c / "log" / "2026-11.md").read_text(encoding="utf-8")
        self.assertLess(nov.index("25/11/2026"), nov.index("10/11/2026"))

    def test_passos(self):
        cofre.enxugar_passos(self.c, True, HOJE)
        passos = (self.c / "02_PROXIMOS_PASSOS.md").read_text(encoding="utf-8")
        self.assertIn("> instrução", passos)
        self.assertIn("**Item curto (20/11/2026):** faz x.", passos)
        self.assertIn("- [ ] **Item longo (21/11/2026)** → [[projetos/alfa]]", passos)
        self.assertNotIn("Feito (19/11/2026)", passos)
        self.assertIn("Longo sem nota", passos)  # sem nota, fica como está
        nota = (self.c / "projetos" / "alfa.md").read_text(encoding="utf-8")
        self.assertIn(cofre.DETALHE_PASSOS, nota)
        self.assertIn("detalhe técnico", nota)
        concl = (self.c / "log" / "passos_concluidos.md").read_text(encoding="utf-8")
        self.assertIn("Feito (19/11/2026)", concl)
        # segunda passada não muda nada
        antes = passos
        cofre.enxugar_passos(self.c, True, HOJE)
        self.assertEqual(antes, (self.c / "02_PROXIMOS_PASSOS.md").read_text(encoding="utf-8"))

    def test_indice(self):
        cofre.enxugar_indice(self.c, True)
        for linha in (self.c / "00_INDICE.md").read_text(encoding="utf-8").splitlines():
            self.assertLessEqual(len(linha), cofre.INDICE_MAX)
        self.assertIn("- [[projetos/beta]]: curta", (self.c / "00_INDICE.md").read_text(encoding="utf-8"))

    def test_revisar(self):
        saida = "\n".join(cofre.revisar(self.c))
        self.assertIn("projetos/beta → [[projetos/gama]]", saida)
        self.assertIn("links quebrados: 1", saida)


if __name__ == "__main__":
    unittest.main()
