import os, sys, tempfile, math
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import trimesh
import pin_core as pc

HERE = os.path.dirname(os.path.abspath(__file__))
SVG = os.path.join(HERE, "..", "exemplos", "teste_estrela.svg")

shapes, warns = pc.load_svg(SVG)
print("formas:", [(s.name, s.state, round(s.geometry.area,1)) for s in shapes])
print("avisos:", warns)
assert len(shapes) == 5, len(shapes)
assert shapes[0].state == pc.BASE and all(s.state == pc.RELIEF for s in shapes[1:])
assert any("textos" in str(w) for w in warns)
# argola evenodd: área = pi*(15²-7²)
ring = shapes[2].geometry.area; exp = math.pi*(225-49)
assert abs(ring-exp)/exp < 0.01, (ring, exp)
# estrela escalada 1.5x pelo transform do grupo
assert shapes[1].geometry.bounds[2]-shapes[1].geometry.bounds[0] > 140

# círculo central "chão" desenhado por cima da estrela -> rebaixa o meio
shapes[3].state = pc.BASE
outline, relief = pc.compose_regions(shapes)
assert not relief.contains(pc.Point(100,100)), "chão por cima deveria rebaixar o centro"
assert relief.contains(pc.Point(100,70))

p = pc.PinParams(size_mm=40, base_mm=2.5, relief_mm=1.0, hole_diameter_mm=8, hole_depth_mm=1)
r = pc.build_pin(shapes, p)
print("dim:", round(r.width_mm,2), round(r.height_mm,2), r.total_height_mm, "avisos:", r.warnings)
m = trimesh.Trimesh(r.vertices, r.triangles)
print("watertight:", m.is_watertight, "volume:", round(m.volume,2), "bounds:", m.bounds.round(3).tolist())
assert m.is_watertight and m.volume > 0
assert abs(r.width_mm-40) < 0.05
assert abs(m.bounds[1][2]-3.5) < 1e-6 and abs(m.bounds[0][2]) < 1e-6
# volume esperado: chão + relevo - furo
scale = 40/190
outline_mm_area = outline.area*scale**2; relief_area = relief.area*scale**2
exp_vol = outline_mm_area*2.5 + relief_area*1.0 - math.pi*16*1.0
print("volume esperado ~", round(exp_vol,2))
assert abs(m.volume-exp_vol)/exp_vol < 0.01

# orientação: estrela aponta para cima no SVG (y menor) -> deve ficar com Y maior no 3D
star_mm = pc._to_mm(shapes[1].geometry, scale, *pc.svg_to_mm_transform(outline, 40)[1:])
assert star_mm.bounds[3] > 35, star_mm.bounds   # ponta da estrela perto do topo

# furo: raio cast vindo de baixo no centro deve entrar 1 mm
from shapely.geometry import Point as P
import numpy as np
from manifold3d import Manifold, Mesh
M = Manifold(Mesh(vert_properties=r.vertices.astype(np.float32), tri_verts=r.triangles.astype(np.uint32)))
def solid_at(z, x, y):
    return pc.crosssection_to_shapely(M.slice(z)).contains(P(x,y))
print("centro z=0.5:", solid_at(0.5,20,20), " z=1.5:", solid_at(1.5,20,20), " borda z=0.5:", solid_at(0.5,20,5))
assert not solid_at(0.5,20,20) and solid_at(1.5,20,20) and solid_at(0.5,20,5)

out = os.path.join(tempfile.gettempdir(), "pin_teste.stl")
pc.write_stl(out, r.vertices, r.triangles)
m2 = trimesh.load(out)
assert len(m2.faces) == len(r.triangles) and m2.is_watertight
print("STL ok:", out, os.path.getsize(out), "bytes")

# avisos: furo grande demais / profundo demais
r2 = pc.build_pin(shapes, pc.PinParams(size_mm=40, base_mm=1.2, hole_diameter_mm=50, hole_depth_mm=1))
print("avisos esperados:", r2.warnings); assert len(r2.warnings) == 2
# tudo ignorado
for s in shapes: s.state = pc.IGNORE
try: pc.build_pin(shapes, p); raise SystemExit("deveria falhar")
except ValueError as e: print("erro esperado:", e)
print("TODOS OS TESTES PASSARAM")
