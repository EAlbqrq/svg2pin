"""
Núcleo do SVG → Pin 3D.

Lê um SVG, transforma cada forma visível em um polígono 2D (shapely) e gera o
modelo 3D do pin (manifold3d), exportado como STL binário.

Modelo do pin (de baixo para cima):
    z = 0 .................. fundo do pin (com o rebaixo redondo para o pino)
    z = base_mm ............ topo das formas "chão"
    z = base_mm + relief_mm  topo das formas "relevo"

A silhueta do pin é a união de todas as formas não ignoradas. A ordem de
desenho do SVG é respeitada: uma forma "chão" desenhada por cima de uma forma
"relevo" rebaixa aquela área, como acontece visualmente no SVG.
"""
from __future__ import annotations

import math
import struct
import zipfile
from dataclasses import dataclass, field
from functools import reduce
from typing import IO

import numpy as np
import svgelements as se
from manifold3d import CrossSection, Manifold
from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from i18n import Msg, tr

# Estados possíveis de cada forma
BASE = "chao"
RELIEF = "relevo"
IGNORE = "ignorar"

# Quantos segmentos usar ao aproximar curvas, relativo ao tamanho do desenho
CURVE_RESOLUTION = 800  # diagonal do desenho / CURVE_RESOLUTION = tamanho máx. de um segmento
CIRCLE_SEGMENTS = 96
MIN_FLOOR_UNDER_HOLE_MM = 0.4  # material mínimo que deve sobrar acima do rebaixo
MIN_FEATURE_MM = 0.3           # pedaços soltos mais finos que isso não imprimem: são removidos
TINY_SHAPE_RATIO = 1e-4        # forma com área < isso × área do desenho = sujeira (ignorada ao abrir)


@dataclass
class SvgShape:
    """Uma forma do SVG já convertida em polígono (coordenadas do SVG, y para baixo)."""
    index: int
    name: str
    geometry: BaseGeometry
    color: str  # cor original, "#rrggbb"
    state: str = RELIEF


@dataclass
class PinParams:
    size_mm: float = 40.0        # maior lado do pin
    base_mm: float = 2.5         # espessura do chão
    relief_mm: float = 1.0       # quanto o relevo sobe acima do chão
    hole_diameter_mm: float = 8.0
    hole_depth_mm: float = 1.0
    hole_center: tuple[float, float] | None = None  # em coordenadas do SVG; None = centro automático


@dataclass
class PinResult:
    vertices: np.ndarray
    triangles: np.ndarray
    width_mm: float
    height_mm: float
    total_height_mm: float
    scale: float                       # mm por unidade do SVG
    hole_center: tuple[float, float] | None  # centro do rebaixo usado (coordenadas do SVG)
    hole_mm: tuple[float, float, float] | None  # (x, y, raio) do rebaixo em mm, no modelo
    # só para a prévia: chão e relevo como malhas separadas, cada uma (vértices, triângulos)
    preview_floor: tuple[np.ndarray, np.ndarray]
    preview_relief: tuple[np.ndarray, np.ndarray] | None
    warnings: list[Msg] = field(default_factory=list)  # use str(w) para o texto


# --------------------------------------------------------------------------- SVG


def _color_hex(c) -> str | None:
    if c is None or c.value is None:
        return None
    return "#%02x%02x%02x" % (c.red, c.green, c.blue)


def _flatten_subpaths(path: se.Path, max_seg: float) -> list[tuple[list[tuple[float, float]], bool]]:
    """Converte um Path em listas de pontos. Retorna [(pontos, fechado), ...]."""
    result: list[tuple[list[tuple[float, float]], bool]] = []
    for sub in path.as_subpaths():
        pts: list[tuple[float, float]] = []
        closed = False
        for seg in sub:
            if isinstance(seg, se.Move):
                pts = [(seg.end.x, seg.end.y)]
            elif isinstance(seg, se.Close):
                closed = True
            elif isinstance(seg, se.Line):
                pts.append((seg.end.x, seg.end.y))
            else:  # curvas: Bezier quadrática/cúbica, arco
                try:
                    length = seg.length(error=1e-3)
                except Exception:
                    length = abs(seg.end - seg.start) * 2
                n = int(min(400, max(4, math.ceil(length / max_seg))))
                for i in range(1, n + 1):
                    p = seg.point(i / n)
                    pts.append((p.x, p.y))
        if len(pts) >= 2:
            result.append((pts, closed))
    return result


def _contours_to_shapely(contours: list[np.ndarray], rule: str) -> BaseGeometry:
    """Resolve a regra de preenchimento com manifold e converte para shapely."""
    if not contours:
        return Polygon()
    cs = CrossSection.even_odd(contours) if rule == "evenodd" else CrossSection.non_zero(contours)
    return crosssection_to_shapely(cs)


def crosssection_to_shapely(cs: CrossSection) -> BaseGeometry:
    rings = [Polygon(r) for r in cs.to_polygons() if len(r) >= 3]
    rings = [r.buffer(0) for r in rings]
    if not rings:
        return Polygon()
    # contornos do manifold não se cruzam, então XOR monta corretamente os buracos
    return reduce(lambda a, b: a.symmetric_difference(b), rings)


def shapely_to_crosssection(geom: BaseGeometry) -> CrossSection:
    contours: list[np.ndarray] = []
    for poly in _polygons(geom):
        contours.append(np.asarray(poly.exterior.coords[:-1], dtype=float))
        for interior in poly.interiors:
            contours.append(np.asarray(interior.coords[:-1], dtype=float))
    contours = [c for c in contours if len(c) >= 3]
    if not contours:
        return CrossSection()
    return CrossSection.even_odd(contours)


def _polygons(geom: BaseGeometry) -> list[Polygon]:
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    if hasattr(geom, "geoms"):
        out: list[Polygon] = []
        for g in geom.geoms:
            out.extend(_polygons(g))
        return out
    return []


def load_svg(source: str | IO[str]) -> tuple[list[SvgShape], list[Msg]]:
    """Lê o SVG (caminho do arquivo ou objeto de texto) e devolve as formas visíveis,
    na ordem de desenho, mais avisos."""
    warnings: list[Msg] = []
    svg = se.SVG.parse(source)

    elements = list(svg.elements())
    shapes_el = [e for e in elements if isinstance(e, se.Shape)]
    if any(isinstance(e, se.Text) for e in elements):
        warnings.append(Msg("warn_text"))
    if any(isinstance(e, se.Image) for e in elements):
        warnings.append(Msg("warn_image"))

    # bbox global para definir a resolução das curvas
    boxes = []
    for e in shapes_el:
        try:
            b = e.bbox()
            if b is not None:
                boxes.append(b)
        except Exception:
            pass
    if boxes:
        arr = np.array(boxes, dtype=float)
        diag = math.hypot(arr[:, 2].max() - arr[:, 0].min(), arr[:, 3].max() - arr[:, 1].min())
    else:
        diag = 100.0
    max_seg = max(diag / CURVE_RESOLUTION, 1e-6)

    shapes: list[SvgShape] = []
    for e in shapes_el:
        if e.values.get("visibility") == "hidden" or e.values.get("display") == "none":
            continue
        fill = _color_hex(e.fill)
        stroke = _color_hex(e.stroke)
        stroke_w = float(getattr(e, "implicit_stroke_width", None) or e.stroke_width or 0)
        if fill is None and (stroke is None or stroke_w <= 0):
            continue
        try:
            subpaths = _flatten_subpaths(se.Path(e), max_seg)
        except Exception:
            continue
        if not subpaths:
            continue

        parts: list[BaseGeometry] = []
        if fill is not None:
            contours = [np.asarray(p, dtype=float) for p, _ in subpaths if len(p) >= 3]
            rule = str(e.values.get("fill-rule", "nonzero")).strip().lower()
            g = _contours_to_shapely(contours, rule)
            if not g.is_empty:
                parts.append(g)
        if stroke is not None and stroke_w > 0:
            for pts, closed in subpaths:
                line = LineString(pts + [pts[0]] if closed else pts)
                if line.length > 0:
                    parts.append(line.buffer(stroke_w / 2, join_style="mitre", mitre_limit=4))
        geom = unary_union(parts).buffer(0) if parts else Polygon()
        if geom.is_empty or geom.area <= 0:
            continue

        idx = len(shapes)
        tag = type(e).__name__.lower()
        el_id = e.id if getattr(e, "id", None) else None
        name = f"{idx + 1}. {tag}" + (f" ({el_id})" if el_id else "")
        shapes.append(SvgShape(idx, name, geom, fill or stroke or "#888888"))

    if not shapes:
        warnings.append(Msg("warn_no_shapes"))
    else:
        tiny = guess_states(shapes)
        if tiny:
            warnings.append(Msg("warn_tiny_ignored", n=tiny))
    return shapes, warnings


def guess_states(shapes: list[SvgShape]) -> int:
    """Palpite inicial: a maior forma vira chão, o resto vira relevo e formas minúsculas
    (sujeira de vetorização) ficam ignoradas. Retorna quantas foram ignoradas."""
    biggest = max(shapes, key=lambda s: s.geometry.area)
    minx, miny, maxx, maxy = unary_union([s.geometry for s in shapes]).bounds
    tiny_area = (maxx - minx) * (maxy - miny) * TINY_SHAPE_RATIO
    tiny = 0
    for s in shapes:
        if s is biggest:
            s.state = BASE
        elif s.geometry.area < tiny_area:
            s.state = IGNORE
            tiny += 1
        else:
            s.state = RELIEF
    return tiny


def drop_thin_parts(geom: BaseGeometry, min_width: float) -> tuple[BaseGeometry, int]:
    """Remove polígonos soltos mais finos que min_width. Retorna (resto, quantos saíram)."""
    keep, removed = [], 0
    for poly in _polygons(geom):
        if poly.buffer(-min_width / 2).is_empty:
            removed += 1
        else:
            keep.append(poly)
    return (unary_union(keep) if keep else Polygon()), removed


# --------------------------------------------------------------------------- 2D


def compose_regions(shapes: list[SvgShape]) -> tuple[BaseGeometry, BaseGeometry]:
    """Retorna (silhueta, área do relevo) em coordenadas do SVG, respeitando a ordem de desenho."""
    active = [s for s in shapes if s.state != IGNORE]
    if not active:
        return Polygon(), Polygon()
    outline = unary_union([s.geometry for s in active])
    relief: BaseGeometry = Polygon()
    for s in active:  # ordem de desenho: quem vem depois fica por cima
        if s.state == RELIEF:
            relief = relief.union(s.geometry)
        elif s.state == BASE and not relief.is_empty:
            relief = relief.difference(s.geometry)
    return outline, relief


def auto_hole_center(outline: BaseGeometry) -> tuple[float, float] | None:
    """Ponto central da silhueta (centróide, ou um ponto interno se o centróide cair fora)."""
    if outline.is_empty:
        return None
    c = outline.centroid
    if not outline.contains(c):
        c = outline.representative_point()
    return (c.x, c.y)


def svg_to_mm_transform(outline: BaseGeometry, size_mm: float) -> tuple[float, float, float]:
    """(escala, minx, maxy) para converter SVG → mm, com Y invertido e origem no canto."""
    minx, miny, maxx, maxy = outline.bounds
    span = max(maxx - minx, maxy - miny)
    scale = size_mm / span if span > 0 else 1.0
    return scale, minx, maxy


def _to_mm(geom: BaseGeometry, scale: float, minx: float, maxy: float) -> BaseGeometry:
    # x' = (x - minx) * s ;  y' = (maxy - y) * s   (espelha Y: SVG tem Y para baixo)
    return affinity.affine_transform(geom, [scale, 0, 0, -scale, -minx * scale, maxy * scale])


# --------------------------------------------------------------------------- 3D


def build_pin(shapes: list[SvgShape], p: PinParams) -> PinResult:
    warnings: list[Msg] = []
    outline, relief = compose_regions(shapes)
    if outline.is_empty:
        raise ValueError(tr("err_no_active"))
    if p.size_mm <= 0 or p.base_mm <= 0:
        raise ValueError(tr("err_size_zero"))

    # Pedaços soltos finos demais (sujeira) saem antes de calcular a escala, senão
    # eles contam no tamanho do pin. Repete porque a escala muda quando algo sai.
    removed = 0
    for _ in range(4):
        scale, _, _ = svg_to_mm_transform(outline, p.size_mm)
        outline, n = drop_thin_parts(outline, MIN_FEATURE_MM / scale)
        removed += n
        if n == 0:
            break
    if outline.is_empty:
        raise ValueError(tr("err_no_active"))
    if removed:
        warnings.append(Msg("warn_thin_removed", n=removed, w=MIN_FEATURE_MM))
    scale, minx, maxy = svg_to_mm_transform(outline, p.size_mm)

    tol = 0.01  # mm: simplificação para limpar pontos redundantes
    outline_mm = _to_mm(outline, scale, minx, maxy).buffer(0).simplify(tol)
    relief_mm = _to_mm(relief, scale, minx, maxy).buffer(0).simplify(tol) if not relief.is_empty else Polygon()
    relief_mm = relief_mm.intersection(outline_mm)
    relief_mm, thin_relief = drop_thin_parts(relief_mm, MIN_FEATURE_MM)
    if thin_relief:
        warnings.append(Msg("warn_thin_relief", n=thin_relief, w=MIN_FEATURE_MM))

    floor = shapely_to_crosssection(outline_mm).extrude(p.base_mm)
    top = None
    if p.relief_mm > 0 and not relief_mm.is_empty:
        top = shapely_to_crosssection(relief_mm).extrude(p.relief_mm).translate([0, 0, p.base_mm])
    elif relief_mm.is_empty:
        warnings.append(Msg("warn_no_relief"))

    # rebaixo redondo no fundo
    center = p.hole_center or auto_hole_center(outline)
    hole_mm = None
    if center and p.hole_diameter_mm > 0 and p.hole_depth_mm > 0:
        cx, cy = _to_mm(Point(center), scale, minx, maxy).coords[0]
        r = p.hole_diameter_mm / 2
        hole_mm = (cx, cy, r)
        hole_2d = Point(cx, cy).buffer(r, quad_segs=CIRCLE_SEGMENTS // 4)
        if not hole_2d.within(outline_mm):
            warnings.append(Msg("warn_hole_outside"))
        if p.hole_depth_mm > p.base_mm - MIN_FLOOR_UNDER_HOLE_MM:
            warnings.append(Msg("warn_hole_deep", depth=p.hole_depth_mm, min=MIN_FLOOR_UNDER_HOLE_MM, base=p.base_mm))
        # sai 0.01 mm abaixo do fundo para o corte ficar limpo
        cyl = Manifold.cylinder(p.hole_depth_mm + 0.01, r, -1.0, CIRCLE_SEGMENTS).translate([cx, cy, -0.01])
        floor = floor - cyl

    body = floor + top if top is not None else floor
    verts, tris = _mesh_arrays(body)
    minx_mm, miny_mm, maxx_mm, maxy_mm = outline_mm.bounds
    total_h = p.base_mm + (p.relief_mm if top is not None else 0.0)
    return PinResult(verts, tris, maxx_mm - minx_mm, maxy_mm - miny_mm, total_h,
                     scale, center, hole_mm, _mesh_arrays(floor),
                     _mesh_arrays(top) if top is not None else None, warnings)


def _mesh_arrays(m: Manifold) -> tuple[np.ndarray, np.ndarray]:
    mesh = m.to_mesh()
    return (np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3],
            np.asarray(mesh.tri_verts, dtype=np.int64))


def write_stl(path: str, verts: np.ndarray, tris: np.ndarray, name: str = "pin") -> None:
    """Grava STL binário (milímetros)."""
    v = verts[tris]  # (n, 3, 3)
    normals = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
    lens = np.linalg.norm(normals, axis=1, keepdims=True)
    lens[lens == 0] = 1
    normals = normals / lens
    data = np.zeros(len(tris), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    data["n"] = normals
    data["v"] = v
    with open(path, "wb") as f:
        header = f"{name} - gerado por SVG para Pin".encode("ascii", "replace")[:80]
        f.write(header.ljust(80, b" "))
        f.write(struct.pack("<I", len(tris)))
        f.write(data.tobytes())


def geometry_to_svg_path(geom: BaseGeometry, decimals: int = 3) -> str:
    """Converte a geometria em um atributo d de <path> (usar com fill-rule="evenodd")."""
    parts: list[str] = []
    for poly in _polygons(geom):
        for ring in [poly.exterior, *poly.interiors]:
            pts = ring.coords[:-1]
            if len(pts) < 3:
                continue
            parts.append("M" + "L".join(f"{x:.{decimals}f} {y:.{decimals}f}" for x, y in pts) + "Z")
    return "".join(parts)


def write_3mf(path: str, verts: np.ndarray, tris: np.ndarray, name: str = "pin") -> None:
    """Grava 3MF (unidade: milímetro, já declarada no arquivo)."""
    v_xml = "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in verts)
    t_xml = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
    safe = "".join(ch for ch in name if ch.isalnum() or ch in " -_") or "pin"
    model = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<model unit="millimeter" xml:lang="pt-BR" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        f'<resources><object id="1" type="model" name="{safe}"><mesh>'
        f"<vertices>{v_xml}</vertices><triangles>{t_xml}</triangles>"
        '</mesh></object></resources><build><item objectid="1"/></build></model>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
        "</Relationships>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", model)
