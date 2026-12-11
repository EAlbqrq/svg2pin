"""
SVG para Pin 3D — janela principal (pywebview).

A interface fica em ui/ (HTML/CSS/JS + Three.js). Este arquivo expõe para o
JavaScript a classe Api, que chama o núcleo (pin_core) para ler o SVG,
gerar a malha 3D, exportar e guardar presets.
"""
from __future__ import annotations

import io
import json
import os
import sys
import threading
from dataclasses import asdict, fields

import webview

import i18n
import pin_core as pc
from i18n import tr

APP_TITLES = {"pt": "SVG para Pin 3D", "en": "SVG to Pin 3D"}
DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "SVG para Pin")
PRESETS_FILE = os.path.join(DATA_DIR, "presets.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
PARAM_KEYS = [f.name for f in fields(pc.PinParams) if f.name != "hole_center"]
DEFAULT_PRESET_NAMES = {"Padrão", "Default"}  # nomes reservados ao preset embutido


def resource_path(*parts: str) -> str:
    """Caminho de arquivos empacotados (funciona rodando o .py ou o .exe do PyInstaller)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def _read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: str, data: dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_settings() -> dict:
    """Configurações salvas: idioma, atalhos ({ação: tecla}) e largura do painel."""
    data = _read_json(SETTINGS_FILE)
    lang = data.get("lang") if data.get("lang") in i18n.LANGUAGES else "pt"
    keys = data.get("keys") if isinstance(data.get("keys"), dict) else {}
    keys = {str(k): str(v) for k, v in keys.items() if isinstance(v, str)}
    side = data.get("sideWidth")
    side = int(side) if isinstance(side, (int, float)) and 250 <= side <= 900 else None
    return {"lang": lang, "keys": keys, "sideWidth": side}


class Api:
    """Métodos chamados pelo JavaScript via window.pywebview.api.<nome>(...)."""

    def __init__(self) -> None:
        self._window: webview.Window | None = None
        self._shapes: list[pc.SvgShape] = []
        self._name = "pin"
        self._load_warnings: list = []  # avisos do arquivo aberto (traduzidos ao pedir)
        self._lock = threading.Lock()

    # ------------------------------------------------------------- configurações

    def settings_get(self) -> dict:
        return load_settings()

    def settings_save(self, data: dict) -> dict:
        current = load_settings()
        if data.get("lang") in i18n.LANGUAGES:
            current["lang"] = data["lang"]
        if isinstance(data.get("keys"), dict):
            current["keys"] = {str(k): str(v) for k, v in data["keys"].items() if isinstance(v, str)}
        if isinstance(data.get("sideWidth"), (int, float)) and 250 <= data["sideWidth"] <= 900:
            current["sideWidth"] = int(data["sideWidth"])
        _write_json(SETTINGS_FILE, current)
        i18n.set_language(current["lang"])
        if self._window is not None:
            self._window.set_title(APP_TITLES[current["lang"]])
        return current

    # ------------------------------------------------------------- SVG

    def open_dialog(self) -> dict | None:
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN, file_types=(tr("filetype_svg"), tr("filetype_all")))
        if not result:
            return None
        path = result[0]
        return self._load(path, os.path.basename(path))

    def load_text(self, name: str, text: str) -> dict:
        """Usado quando o arquivo é arrastado para a janela."""
        return self._load(io.StringIO(text), name)

    def _load(self, source, name: str) -> dict:
        try:
            shapes, warnings = pc.load_svg(source)
        except Exception as exc:
            return {"error": tr("err_read_svg", err=exc)}
        if not shapes:
            return {"error": "\n".join(map(str, warnings))}
        with self._lock:
            self._shapes = shapes
            self._name = os.path.splitext(name)[0] or "pin"
            self._load_warnings = warnings
        allgeom = pc.unary_union([s.geometry for s in shapes])
        return {
            "name": name,
            "bounds": list(allgeom.bounds),
            "warnings": self.load_warnings(),
            "shapes": [
                {"index": s.index, "name": s.name, "color": s.color, "state": s.state,
                 "d": pc.geometry_to_svg_path(s.geometry)}
                for s in shapes
            ],
        }

    def load_warnings(self) -> list[str]:
        """Avisos do arquivo aberto, no idioma atual."""
        return [str(w) for w in self._load_warnings]

    # ------------------------------------------------------------- 3D

    def _apply(self, states: list[str], params: dict, hole_center) -> pc.PinParams:
        if len(states) != len(self._shapes):
            raise ValueError(tr("err_stale"))
        for shape, state in zip(self._shapes, states):
            if state not in (pc.BASE, pc.RELIEF, pc.IGNORE):
                raise ValueError(tr("err_bad_state", state=state))
            shape.state = state
        values = {k: float(params[k]) for k in PARAM_KEYS}
        if any(v < 0 for v in values.values()):
            raise ValueError(tr("err_negative"))
        center = (float(hole_center[0]), float(hole_center[1])) if hole_center else None
        return pc.PinParams(hole_center=center, **values)

    def build(self, states: list[str], params: dict, hole_center) -> dict:
        """Gera a malha para a prévia 3D e as informações de tamanho."""
        try:
            with self._lock:
                p = self._apply(states, params, hole_center)
                result = pc.build_pin(self._shapes, p)
        except Exception as exc:
            return {"error": str(exc)}
        def pack(part):
            if part is None:
                return None
            verts, tris = part
            return {"vertices": [round(float(v), 4) for v in verts.ravel()], "triangles": tris.ravel().tolist()}

        return {
            "floor": pack(result.preview_floor),    # prévia 3D: chão (cinza) e relevo (laranja)
            "relief": pack(result.preview_relief),  # como malhas separadas
            "width": result.width_mm,
            "height": result.height_mm,
            "total": result.total_height_mm,
            "triangleCount": int(len(result.triangles)),
            "warnings": [str(w) for w in result.warnings],
            "mmPerUnit": result.scale,   # para desenhar o círculo do pino no 2D
            "holeCenter": list(result.hole_center) if result.hole_center else None,
            "holeMm": list(result.hole_mm) if result.hole_mm else None,  # [x, y, raio] no 3D
            "baseMm": p.base_mm,
            "holeDepthMm": p.hole_depth_mm,
        }

    def export(self, fmt: str, states: list[str], params: dict, hole_center) -> dict:
        fmt = "3mf" if fmt == "3mf" else "stl"
        try:
            with self._lock:
                p = self._apply(states, params, hole_center)
                result = pc.build_pin(self._shapes, p)
                name = self._name
        except Exception as exc:
            return {"error": str(exc)}
        target = self._window.create_file_dialog(
            webview.FileDialog.SAVE, save_filename=f"{name}_pin.{fmt}", file_types=(tr(f"filetype_{fmt}"),))
        if not target:
            return {"cancelled": True}
        path = target if isinstance(target, str) else target[0]
        if not path.lower().endswith("." + fmt):
            path += "." + fmt
        try:
            writer = pc.write_3mf if fmt == "3mf" else pc.write_stl
            writer(path, result.vertices, result.triangles, name)
        except OSError as exc:
            return {"error": tr("err_save", err=exc)}
        return {"path": path, "warnings": [str(w) for w in result.warnings]}

    # ------------------------------------------------------------- presets

    def presets_list(self) -> list[dict]:
        # o nome do preset embutido é traduzido na interface
        builtin = [{"name": "", "builtin": True,
                    "params": {k: v for k, v in asdict(pc.PinParams()).items() if k in PARAM_KEYS}}]
        return builtin + [{"name": n, "builtin": False, "params": p} for n, p in _read_json(PRESETS_FILE).items()]

    def preset_save(self, name: str, params: dict) -> list[dict]:
        name = name.strip()[:40]
        if name and name not in DEFAULT_PRESET_NAMES:
            data = _read_json(PRESETS_FILE)
            data[name] = {k: float(params[k]) for k in PARAM_KEYS}
            _write_json(PRESETS_FILE, data)
        return self.presets_list()

    def preset_delete(self, name: str) -> list[dict]:
        data = _read_json(PRESETS_FILE)
        if data.pop(name, None) is not None:
            _write_json(PRESETS_FILE, data)
        return self.presets_list()


def _dark_title_bar(window: webview.Window) -> None:
    """Deixa a barra de título nativa do Windows no modo escuro (Windows 10 20H1+ / 11)."""
    try:
        import ctypes
        hwnd = window.native.Handle.ToInt64()
        value = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (novo / antigo)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), 4) == 0:
                break
        # força o Windows a redesenhar a barra
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)
    except Exception:
        pass


def create_main_window() -> tuple[webview.Window, Api]:
    lang = load_settings()["lang"]
    i18n.set_language(lang)
    api = Api()
    window = webview.create_window(
        APP_TITLES[lang], url=resource_path("ui", "index.html"), js_api=api,
        width=1180, height=760, min_size=(860, 560), background_color="#18191b")
    api._window = window
    # aplicado em dois eventos: às vezes o "shown" chega antes da janela estar pronta
    window.events.shown += lambda: _dark_title_bar(window)
    window.events.loaded += lambda: _dark_title_bar(window)
    return window, api


def main() -> None:
    create_main_window()
    # http_server: a interface usa módulos JS (Three.js), que não carregam via file://
    webview.start(http_server=True, debug="--debug" in sys.argv)


if __name__ == "__main__":
    main()
