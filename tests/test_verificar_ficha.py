import importlib.util, pathlib, unittest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("verificar_ficha", RAIZ / "scripts" / "verificar-ficha.py")
ficha = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ficha)


def montar(corpo="Texto.\nFontes: `README.md`.", secoes=ficha.OBRIGATORIAS):
    return "# p\n" + "".join(f"\n## {t}\n{corpo}\n" for t in secoes)


class FichaTest(unittest.TestCase):
    def erros(self, texto):
        return " | ".join(ficha.verificar(texto, RAIZ))

    def test_ficha_do_repositorio(self):
        self.assertEqual(self.erros((RAIZ / "docs" / "FICHA.md").read_text(encoding="utf-8")), "")

    def test_recusas(self):
        self.assertIn("falta a seção", self.erros(montar(secoes=ficha.OBRIGATORIAS[1:])))
        self.assertIn("fonte inexistente", self.erros(montar("Fontes: `nao-existe.md`.")))
        self.assertIn("fonte inexistente", self.erros(montar("Fontes: `../`.")))
        self.assertIn("linha 'Fontes:'", self.erros(montar("sem fontes")))
        self.assertIn("endereço IP", self.erros(montar("Host 192.0.2.1.\nFontes: `README.md`.")))


if __name__ == "__main__":
    unittest.main()
