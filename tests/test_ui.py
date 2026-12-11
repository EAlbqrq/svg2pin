"""Teste automático da janela real: abre SVGs (simulando arrastar), pinta formas com cliques
em coordenadas de tela, des-ignora, troca idioma e atalhos, alterna 2D/3D e tira prints.
Uso: python tests/test_ui.py <pasta_dos_prints>"""
import ctypes
import json
import os
import sys
import tempfile
import time
from ctypes import wintypes

os.environ["APPDATA"] = tempfile.mkdtemp()  # não mexe nas configurações reais
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import webview


import main

OUT = sys.argv[1]
EX = os.path.join(os.path.dirname(__file__), "..", "exemplos")
results = {}

# helpers JS: soltar arquivo, clicar num ponto do SVG (coordenadas do desenho), tecla
JS_HELPERS = """
window.__drop = (name, text) => {
  const dt = new DataTransfer();
  dt.items.add(new File([text], name, {type: 'image/svg+xml'}));
  window.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true}));
};
window.__clickSvg = (x, y) => {
  const svg = document.querySelector('#view2d');
  const p = svg.createSVGPoint(); p.x = x; p.y = y;
  const s = p.matrixTransform(svg.getScreenCTM());
  const target = document.elementFromPoint(s.x, s.y);
  target.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, button: 0, clientX: s.x, clientY: s.y}));
  window.dispatchEvent(new PointerEvent('pointerup', {bubbles: true}));
};
window.__key = (key, code, opts = {}) => window.dispatchEvent(new KeyboardEvent('keydown', {key, code, bubbles: true, ...opts}));
window.__classes = () => [...document.querySelectorAll('#shapes path')].map(p => p.getAttribute('class').replace(' hover', '')).join(',');
true;
"""


def shot(window, name):
    """Captura só o conteúdo da janela do programa (PrintWindow), mesmo se estiver coberta
    por outras janelas — nunca o resto da tela."""
    from PIL import Image
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    hwnd = window.native.Handle.ToInt64()
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = user32.GetWindowDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mem, bmp)
    user32.PrintWindow(hwnd, mem, 2)  # PW_RENDERFULLCONTENT: inclui o conteúdo do WebView2

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]
    bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(bmp); gdi32.DeleteDC(mem); user32.ReleaseDC(hwnd, hdc)
    Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1).save(os.path.join(OUT, name))


def js(window, code):
    return window.evaluate_js(code)


def drop(window, filename):
    text = open(os.path.join(EX, filename), encoding="utf-8").read()
    js(window, f"window.__drop({json.dumps(filename)}, {json.dumps(text)})")
    time.sleep(2.5)


def driver(window):
    try:
        window.events.loaded.wait(20)
        for _ in range(50):
            if js(window, "!!(window.pywebview && window.pywebview.api && window.pywebview.api.build)"):
                break
            time.sleep(0.2)
        time.sleep(0.5)
        js(window, JS_HELPERS)

        # ---- estrela: pintar e des-ignorar com cliques reais na tela
        drop(window, "teste_estrela.svg")
        results["dims_inicial"] = js(window, "document.querySelector('#dims').textContent")
        js(window, "document.querySelector('[data-tool=chao]').click(); __clickSvg(107, 100)")      # círculo do meio (ao lado do ponto do pino) -> chão
        js(window, "document.querySelector('[data-tool=ignorar]').click(); __clickSvg(145, 160)")   # linha -> ignorar
        js(window, "__clickSvg(20, 100)")                                                         # fundo -> ignorar
        time.sleep(0.4)
        results["apos_ignorar"] = js(window, "__classes()")
        # des-ignorar: clicar DENTRO das formas ignoradas (não só no contorno)
        js(window, "document.querySelector('[data-tool=chao]').click(); __clickSvg(20, 100)")
        js(window, "document.querySelector('[data-tool=relevo]').click(); __clickSvg(145, 160)")
        time.sleep(1.5)
        results["apos_designorar"] = js(window, "__classes()")
        shot(window, "ui_2d.png")

        # ---- atalhos: '3' = Ignorar, 'V' = alterna 3D
        js(window, "__key('3', 'Digit3')")
        results["tecla_3"] = js(window, "document.querySelector('.tool-seg .on').dataset.tool")
        js(window, "__key('v', 'KeyV')")
        time.sleep(2)
        results["tecla_v_view"] = js(window, "document.querySelector('.view-toggle .on').dataset.view")
        shot(window, "ui_3d.png")

        # ---- opções: inglês + trocar atalho de Enquadrar para G
        js(window, "document.querySelector('#optionsBtn').click()")
        js(window, "document.querySelector('[data-lang=en]').click()")
        time.sleep(1.5)
        js(window, "[...document.querySelectorAll('.key-row')].find(r => r.textContent.startsWith('Fit view')).querySelector('.kbd').click()")
        js(window, "__key('g', 'KeyG')")
        time.sleep(0.5)
        results["opcoes_en"] = js(window, "document.querySelector('#keyList').innerText.replace(/\\n/g, ' | ')")
        shot(window, "ui_options.png")
        js(window, "document.querySelector('#closeOptionsBtn').click()")
        results["botoes_en"] = js(window, "[ '#openBtn', '#exportBtn', '.tools .card-label' ].map(s => document.querySelector(s).textContent.trim()).join(' | ')")
        results["avisos_en"] = js(window, "document.querySelector('#warnings').innerText")
        results["titulo"] = window.title
        results["settings_salvo"] = main.load_settings()

        # ---- sujeira
        js(window, "document.querySelector('[data-lang]') && document.querySelector('#optionsBtn').click(); document.querySelector('[data-lang=pt]').click(); document.querySelector('#closeOptionsBtn').click()")
        time.sleep(1)
        drop(window, "teste_sujeira.svg")
        js(window, "document.querySelector('[data-tool=ignorar]').click(); __clickSvg(10, 10)")  # ignora o fundo branco
        time.sleep(1.5)
        results["sujeira_contagem"] = js(window, "['chao','relevo','ignorar'].map(k => document.querySelector('#cnt-'+k).textContent).join('/')")
        results["sujeira_dims"] = js(window, "document.querySelector('#dims').textContent")
        results["sujeira_avisos"] = js(window, "document.querySelector('#warnings').innerText")
        js(window, "document.querySelector('[data-view=\"3d\"]').click()")
        time.sleep(2)
        shot(window, "ui_sujeira_3d.png")
    except Exception as exc:  # noqa: BLE001
        results["erro"] = repr(exc)
    finally:
        print(json.dumps(results, ensure_ascii=False, indent=1))
        window.destroy()


window, api = main.create_main_window()
webview.start(driver, (window,), http_server=True)
