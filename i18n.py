"""
Mensagens do lado Python (avisos e erros) em português e inglês.
As mensagens da interface ficam em ui/i18n.js.
"""
from __future__ import annotations

LANGUAGES = ("pt", "en")
_lang = "pt"

MESSAGES: dict[str, dict[str, str]] = {
    "warn_text": {
        "pt": "O SVG tem textos. Converta os textos em curvas no seu editor "
              "(Inkscape: Caminho > Objeto para caminho), senão eles são ignorados.",
        "en": "The SVG contains text. Convert text to paths in your editor "
              "(Inkscape: Path > Object to Path), otherwise it is ignored.",
    },
    "warn_image": {
        "pt": "O SVG tem imagens (bitmap) embutidas; elas são ignoradas.",
        "en": "The SVG contains embedded bitmap images; they are ignored.",
    },
    "warn_no_shapes": {
        "pt": "Nenhuma forma preenchida foi encontrada no SVG.",
        "en": "No filled shapes were found in the SVG.",
    },
    "warn_tiny_ignored": {
        "pt": "{n} forma(s) minúscula(s) (sujeira do desenho) foram marcadas como Ignorar.",
        "en": "{n} tiny shape(s) (drawing specks) were set to Ignore.",
    },
    "warn_thin_removed": {
        "pt": "{n} pedaço(s) solto(s) com menos de {w:g} mm foram removidos (finos demais para imprimir).",
        "en": "{n} loose piece(s) thinner than {w:g} mm were removed (too thin to print).",
    },
    "warn_thin_relief": {
        "pt": "{n} detalhe(s) do relevo com menos de {w:g} mm viraram chão (finos demais para imprimir).",
        "en": "{n} relief detail(s) thinner than {w:g} mm became floor (too thin to print).",
    },
    "warn_no_relief": {
        "pt": "Nenhuma área de relevo: o pin ficou liso (só o chão).",
        "en": "No relief area: the pin is flat (floor only).",
    },
    "warn_hole_outside": {
        "pt": "O espaço do pino sai para fora do pin. Diminua o diâmetro ou mude a posição.",
        "en": "The pin-back recess goes outside the pin. Reduce the diameter or move it.",
    },
    "warn_hole_deep": {
        "pt": "O espaço do pino ({depth:g} mm) deixa menos de {min:g} mm de material no chão "
              "({base:g} mm). Pode furar ou ficar frágil.",
        "en": "The pin-back recess ({depth:g} mm) leaves less than {min:g} mm of material in the "
              "floor ({base:g} mm). It may break through or be fragile.",
    },
    "err_no_active": {
        "pt": "Nenhuma forma ativa (todas estão como Ignorar).",
        "en": "No active shapes (all are set to Ignore).",
    },
    "err_size_zero": {
        "pt": "Tamanho e espessura do chão precisam ser maiores que zero.",
        "en": "Size and floor thickness must be greater than zero.",
    },
    "err_read_svg": {"pt": "Não consegui ler o SVG: {err}", "en": "Could not read the SVG: {err}"},
    "err_save": {"pt": "Não consegui salvar: {err}", "en": "Could not save: {err}"},
    "err_stale": {"pt": "Lista de formas desatualizada.", "en": "Shape list is out of date."},
    "err_bad_state": {"pt": "Tipo inválido: {state}", "en": "Invalid type: {state}"},
    "err_negative": {"pt": "As medidas não podem ser negativas.", "en": "Measurements cannot be negative."},
    "filetype_svg": {"pt": "Arquivos SVG (*.svg)", "en": "SVG files (*.svg)"},
    "filetype_all": {"pt": "Todos os arquivos (*.*)", "en": "All files (*.*)"},
    "filetype_3mf": {"pt": "Modelo 3MF (*.3mf)", "en": "3MF model (*.3mf)"},
    "filetype_stl": {"pt": "Modelo STL (*.stl)", "en": "STL model (*.stl)"},
}


def set_language(lang: str) -> None:
    global _lang
    _lang = lang if lang in LANGUAGES else "pt"


def get_language() -> str:
    return _lang


def tr(key: str, **kwargs) -> str:
    """Texto traduzido para o idioma atual."""
    text = MESSAGES[key].get(_lang) or MESSAGES[key]["pt"]
    return text.format(**kwargs) if kwargs else text


class Msg:
    """Mensagem traduzida só na hora de mostrar (para trocar de idioma sem reabrir o arquivo)."""

    def __init__(self, key: str, **kwargs) -> None:
        self.key = key
        self.kwargs = kwargs

    def __str__(self) -> str:
        return tr(self.key, **self.kwargs)

    def __repr__(self) -> str:
        return f"Msg({self.key!r})"
