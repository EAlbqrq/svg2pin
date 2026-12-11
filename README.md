# SVG para Pin 3D

Transforma um SVG em um modelo 3D (3MF ou STL) de pin, com chão, relevo e um rebaixo redondo no fundo para colar o pino (pin back).

## Usar
Abra `dist\svg2pin.exe`. Precisa do WebView2 (já vem no Windows 11 e na maioria dos Windows 10).

1. **Abrir arquivo** ou arraste o `.svg` para a área da esquerda.
2. Escolha a ferramenta **Chão / Relevo / Ignorar** e clique (ou clique e arraste) nas formas na vista **2D**.
3. Ajuste alturas, tamanho e o espaço do pino. Arraste o círculo vermelho no 2D para mudar a posição do pino; **Centralizar** volta ao centro.
4. Confira na vista **3D** (arrastar: girar · botão direito: mover · roda: zoom). O rebaixo do pino aparece em vermelho embaixo da peça.
5. **Exportar como…** → 3MF (recomendado, guarda a unidade em mm) ou STL.

Na vista 2D: roda do mouse = zoom; arrastar no vazio ou com botão direito = mover. A barra entre as duas áreas pode ser arrastada.

**Presets** guardam as medidas (salvos em `%APPDATA%\SVG para Pin\presets.json`).

**Opções** (botão de engrenagem): idioma (Português / English) e atalhos de teclado, salvos em `%APPDATA%\SVG para Pin\settings.json`.
Atalhos padrão: `1` Chão · `2` Relevo · `3` Ignorar · `V` 2D/3D · `F` enquadrar · `C` centralizar pino · `Ctrl+O` abrir · `Ctrl+S` exportar 3MF · `Ctrl+Shift+S` exportar STL.

Formas ignoradas aparecem tracejadas e podem ser reativadas clicando dentro delas com a ferramenta Chão ou Relevo.

## Como o modelo é montado
- A silhueta do pin = todas as formas não ignoradas.
- A ordem de desenho do SVG vale: uma forma "Chão" desenhada por cima de um "Relevo" rebaixa aquela área.
- Textos precisam estar convertidos em curvas (Inkscape: Caminho → Objeto para caminho). Imagens bitmap são ignoradas.
- Contornos (stroke) viram área com a espessura do traço.
- Sujeira de vetorização: formas minúsculas já abrem como Ignorar, e pedaços soltos com menos de 0,3 mm são removidos do modelo (e não contam no tamanho). Um aviso mostra quantos.

## Desenvolvimento
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py --debug            # rodar sem compilar (--debug abre o DevTools)
.\.venv\Scripts\python.exe tests\test_core.py         # geometria
.\.venv\Scripts\python.exe tests\test_api.py          # ponte Python (3MF, presets, configurações, idioma, sujeira)
.\.venv\Scripts\python.exe tests\test_ui.py <pasta>   # abre a janela real, simula uso e salva prints
.\.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name svg2pin --add-data "ui;ui" --exclude-module trimesh --exclude-module matplotlib --exclude-module tkinter main.py
```
- `pin_core.py` — leitura do SVG e geração do 3D (svgelements + shapely + manifold3d), STL/3MF.
- `main.py` — janela (pywebview), a classe `Api` chamada pelo JavaScript e as configurações.
- `i18n.py` / `ui/i18n.js` — textos em PT/EN (Python / interface).
- `ui/` — interface (HTML/CSS/JS). `ui/vendor/` — Three.js 0.170 (licença MIT, em `three-LICENSE.txt`).
