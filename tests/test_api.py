"""Testa a classe Api (sem abrir janela): carregar, gerar, 3MF, presets, configurações, idioma."""
import os, sys, tempfile, zipfile, xml.etree.ElementTree as ET
tmp = tempfile.mkdtemp()
os.environ["APPDATA"] = tmp  # presets e configurações vão para pasta temporária
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, trimesh
import main, pin_core as pc

EX = os.path.join(os.path.dirname(__file__), "..", "exemplos")
api = main.Api()
doc = api.load_text("teste.svg", open(os.path.join(EX, "teste_estrela.svg"), encoding="utf-8").read())
assert len(doc["shapes"]) == 5 and doc["shapes"][2]["d"].count("M") == 2  # argola: contorno + furo
states = [s["state"] for s in doc["shapes"]]
params = {"size_mm": 40, "base_mm": 2.5, "relief_mm": 1, "hole_diameter_mm": 8, "hole_depth_mm": 1}
b = api.build(states, params, None)
assert "error" not in b, b
for part in ("floor", "relief"):  # peças da prévia: fechadas e com volume
    v = np.array(b[part]["vertices"]).reshape(-1, 3); t = np.array(b[part]["triangles"]).reshape(-1, 3)
    assert trimesh.Trimesh(v, t).is_watertight and trimesh.Trimesh(v, t).volume > 0, part
assert np.array(b["relief"]["vertices"]).reshape(-1, 3)[:, 2].min() >= 2.5 - 1e-6  # relevo começa no topo do chão
hx, hy, hr = b["holeMm"]; print("furo mm:", round(hx, 2), round(hy, 2), hr)
assert abs(hx - 20) < 0.5 and abs(hy - 20) < 0.5 and hr == 4
assert b["holeCenter"] is not None

# furo movido para cima no SVG (y menor) -> y maior em mm
b2 = api.build(states, params, [100, 60]); assert b2["holeMm"][1] > 25, b2["holeMm"]

# validação de entrada vinda do JS
assert "error" in api.build(states[:-1], params, None)
assert "error" in api.build(["xx"] + states[1:], params, None)
assert "error" in api.build(states, {**params, "size_mm": -5}, None)
assert "error" in api.build(["ignorar"] * 5, params, None)

# 3MF
api.build(states, params, None)  # restaura os tipos
r = pc.build_pin(api._shapes, pc.PinParams())
out = os.path.join(tmp, "p.3mf"); pc.write_3mf(out, r.vertices, r.triangles, "teste<&>")
with zipfile.ZipFile(out) as z:
    names = set(z.namelist()); root = ET.fromstring(z.read("3D/3dmodel.model"))
ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
assert {"[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model"} <= names
assert root.get("unit") == "millimeter"
nv = len(root.findall(".//m:vertex", ns)); nt = len(root.findall(".//m:triangle", ns))
assert nv == len(r.vertices) and nt == len(r.triangles); print("3MF ok:", nv, "vértices,", nt, "triângulos")

# presets (o preset embutido vem com nome vazio: a interface traduz)
names = [p["name"] for p in api.preset_save("Pequeno 25", {**params, "size_mm": 25})]
assert names == ["", "Pequeno 25"], names
assert api.presets_list()[1]["params"]["size_mm"] == 25
for reserved in ("Padrão", "Default"):  # não cria preset com nome do embutido
    assert [p["name"] for p in api.preset_save(reserved, params)] == ["", "Pequeno 25"]
assert [p["name"] for p in api.preset_delete("Pequeno 25")] == [""]

# configurações + idioma
s = api.settings_get(); assert s == {"lang": "pt", "keys": {}, "sideWidth": None}, s
api.settings_save({"lang": "en", "keys": {"fit": "G"}, "sideWidth": 400})
s = api.settings_get(); assert s == {"lang": "en", "keys": {"fit": "G"}, "sideWidth": 400}, s
api.settings_save({"lang": "xx", "sideWidth": 5})  # valores inválidos são ignorados
assert api.settings_get()["lang"] == "en" and api.settings_get()["sideWidth"] == 400
assert "text" in api.load_warnings()[0], api.load_warnings()  # aviso do arquivo já aberto mudou de idioma
assert "outside" in " ".join(api.build(states, {**params, "hole_diameter_mm": 60}, None)["warnings"])
api.settings_save({"lang": "pt"})
assert "textos" in api.load_warnings()[0]

# sujeira: abre ignorada; mesmo forçada como chão, não entra no modelo nem no tamanho
d = api.load_text("sujeira.svg", open(os.path.join(EX, "teste_sujeira.svg"), encoding="utf-8").read())
st = [s["state"] for s in d["shapes"]]
assert st[2:] == ["ignorar"] * 6 and any("minúscula" in w for w in d["warnings"]), (st, d["warnings"])
st[0] = "ignorar"
b = api.build(st, params, None); assert round(b["width"], 1) == 29.1 and round(b["height"], 1) == 40.0, b["width"]
b = api.build(st[:2] + ["chao"] * 6, params, None)
assert round(b["width"], 1) == 29.1 and any("removidos" in w for w in b["warnings"]), b["warnings"]
print("TODOS OS TESTES DA API PASSARAM")
