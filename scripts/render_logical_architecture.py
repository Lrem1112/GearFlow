"""Render GearFlow's logical architecture from one editable scene.

Outputs: native draw.io, SVG, an embedded-font PDF at 180 mm width, and
a 600 dpi PNG rendered from that PDF. Requires ReportLab, Pillow, FontTools
and Poppler. SVG embeds only the glyphs used in the figure as WOFF subsets.
Set GEARFLOW_CJK_FONT and GEARFLOW_CJK_BOLD_FONT to use other TrueType fonts.
Only the .drawio and .png outputs are committed; SVG and PDF are local
intermediates (see .gitignore).
Run with: python scripts/render_logical_architecture.py
"""

from __future__ import annotations

import base64
import html
import io
import math
import os
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

from PIL import Image
from fontTools import subset
from fontTools.ttLib import TTFont as SourceFont
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "设计工件" / "02-系统架构与关键决策" / "assets"
STEM = "logical-architecture"
WIDTH, HEIGHT = 1200, 1000
PRINT_WIDTH_MM = 180
DPI = 600
FONT = os.environ.get("GEARFLOW_CJK_FONT", "C:/Windows/Fonts/msyh.ttc")
BOLD_FONT = os.environ.get("GEARFLOW_CJK_BOLD_FONT", "C:/Windows/Fonts/msyhbd.ttc")
INK, MUTED, LINE = "#243346", "#526171", "#516277"
ACCENT, PALE, SOFT = "#344F6D", "#F6F8FA", "#EDF2F7"
AI_INK, AI_FILL = "#62566D", "#F6F3F8"
WHITE = "#FFFFFF"


def make_scene():
    boxes = []
    labels = []
    edges = []

    def label(key, x, y, value, size=22, bold=False, color=INK, align="center"):
        labels.append(dict(id=key, x=x, y=y, value=value, size=size,
                           bold=bold, color=color, align=align))

    def box(key, x, y, width, height, title="", subtitle="", fill=WHITE,
            stroke=LINE, dashed=False, title_size=25, subtitle_size=21,
            title_y=None, subtitle_y=None, container=False):
        boxes.append(dict(id=key, x=x, y=y, width=width, height=height,
                          fill=fill, stroke=stroke, dashed=dashed,
                          container=container))
        if title:
            label(key + "-title", x + width / 2,
                  title_y if title_y is not None else y + 32,
                  title, title_size, True, stroke)
        if subtitle:
            label(key + "-subtitle", x + width / 2,
                  subtitle_y if subtitle_y is not None else y + 65,
                  subtitle, subtitle_size, False, MUTED)

    def edge(key, source, target, points, dashed=False, arrow=True, color=LINE):
        edges.append(dict(id=key, source=source, target=target, points=points,
                          dashed=dashed, arrow=arrow, color=color))

    box("backend", 30, 175, 1140, 550, fill=PALE, stroke=ACCENT, container=True)
    label("backend-label", 60, 204, "业务应用 · Spring Boot", 25, True, ACCENT, "left")
    box("web", 60, 28, 1080, 88, "响应式 Web 界面 · Vue",
        "管理员总览 / 项目填报 / 审批 / 交接 / 验收 / AI 建议",
        stroke=ACCENT, title_size=27, title_y=61, subtitle_y=93)
    box("entry", 60, 235, 1080, 72, "API 与应用入口",
        "可信身份上下文 · 对象权限检查 · 参数校验与结果返回",
        fill=SOFT, title_size=24, title_y=262, subtitle_y=290)
    box("identity", 60, 370, 190, 92, "账号与权限", "账号·角色·身份")
    box("applications", 274, 370, 190, 92, "项目与审批", "命令 · 待办聚合")
    box("handover", 488, 370, 190, 92, "交接与验收", "出库·接收·留证")
    box("inventory", 702, 370, 190, 92, "台账与档期", "SPU·SKU·预约")
    box("ai-gateway", 936, 370, 204, 92, "AI 建议网关", "只读类型目录",
        fill=AI_FILL, stroke=AI_INK)
    box("policies", 60, 510, 832, 72, "共享业务策略",
        "项目权限 · 工作流与版本 · 可用性 · 证据校验",
        fill=SOFT, title_size=24, title_y=537, subtitle_y=566)
    box("consistency", 60, 628, 832, 72, "一致性边界与持久化适配",
        "事务 · 并发保护 · 幂等 · 审计 · 文件访问适配",
        fill=SOFT, title_size=24, title_y=655, subtitle_y=683)
    box("database", 60, 810, 340, 95, "MySQL", "业务 · 预约 · 审计 · AI 计量",
        stroke=ACCENT, title_size=26, title_y=844, subtitle_y=878)
    box("images", 470, 810, 340, 95, "图片存储", "建档 / 交接 / 异常留证",
        stroke=ACCENT, title_size=26, title_y=844, subtitle_y=878)
    box("external-ai", 936, 810, 204, 95, "外部 AI 服务", "仅返回建议",
        fill=AI_FILL, stroke=AI_INK, dashed=True,
        title_size=26, title_y=844, subtitle_y=878)

    edge("web-to-entry", "web", "entry", [(600, 116), (600, 235)])
    label("request-label", 620, 145, "业务请求", 21, color=MUTED, align="left")
    # A branching bus avoids multiple overlapping long connectors.
    edge("entry-bus", "entry", None, [(600, 307), (600, 335)], arrow=False)
    edge("entry-bus-horizontal", None, None, [(155, 335), (1038, 335)], arrow=False)
    for key, x in [("identity", 155), ("applications", 369), ("handover", 583),
                   ("inventory", 797), ("ai-gateway", 1038)]:
        edge("entry-to-" + key, "entry", key, [(x, 335), (x, 370)])

    # Core modules write business state; the AI gateway writes only usage metadata.
    for key, x in [("identity", 155), ("applications", 369), ("handover", 583), ("inventory", 797)]:
        edge(key + "-to-policy-bus", key, None, [(x, 462), (x, 480)], arrow=False)
    edge("policy-bus", None, None, [(155, 480), (797, 480)], arrow=False)
    edge("policy-bus-to-policies", None, "policies", [(476, 480), (476, 510)])
    edge("policies-to-consistency", "policies", "consistency", [(476, 582), (476, 628)])
    edge("ai-catalog-read", "ai-gateway", "inventory", [(936, 416), (892, 416)], color=AI_INK)
    edge("ai-usage-write", "ai-gateway", "consistency",
         [(936, 445), (916, 445), (916, 665), (892, 665)], color=AI_INK)
    label("ai-usage-log-label", 930, 535, "调用日志", 21, color=AI_INK, align="left")
    label("ai-usage-cost-label", 930, 565, "额度 · 费用", 21, color=AI_INK, align="left")
    edge("consistency-to-database", "consistency", "database", [(230, 700), (230, 810)])
    edge("consistency-to-images", "consistency", "images", [(640, 700), (640, 810)])
    label("database-access-label", 248, 759, "业务读写", 21, color=MUTED, align="left")
    label("image-access-label", 658, 759, "文件访问", 21, color=MUTED, align="left")
    edge("ai-to-provider", "ai-gateway", "external-ai", [(1038, 462), (1038, 810)],
         dashed=True, color=AI_INK)
    label("ai-request-label", 1058, 613, "建议请求", 21, color=AI_INK, align="left")
    label("ai-response-label", 1058, 645, "只返回建议", 21, color=AI_INK, align="left")

    edge("legend-call", None, None, [(60, 955), (130, 955)])
    label("legend-call-label", 150, 955, "组件调用 / 数据访问", 21, color=MUTED, align="left")
    edge("legend-ai", None, None, [(565, 955), (635, 955)], dashed=True, color=AI_INK)
    label("legend-ai-label", 655, 955, "受限 AI 调用", 21, color=MUTED, align="left")
    label("legend-response-label", 1140, 955, "响应路径省略", 21, color=MUTED, align="right")
    return boxes, labels, edges


def arrow_points(points, length=10, spread=0.42):
    (ax, ay), (bx, by) = points[-2:]
    angle = math.atan2(by - ay, bx - ax)
    return [(bx, by),
            (bx - length * math.cos(angle - spread), by - length * math.sin(angle - spread)),
            (bx - length * math.cos(angle + spread), by - length * math.sin(angle + spread))]


def register_fonts():
    pdfmetrics.registerFont(TTFont("GearFlow-Regular", FONT, subfontIndex=0))
    pdfmetrics.registerFont(TTFont("GearFlow-Bold", BOLD_FONT, subfontIndex=0))


def verify_scene(boxes, labels, edges):
    ids = {box["id"] for box in boxes}
    for edge in edges:
        assert edge["source"] is None or edge["source"] in ids
        assert edge["target"] is None or edge["target"] in ids
        for x, y in edge["points"]:
            assert 0 <= x <= WIDTH and 0 <= y <= HEIGHT
    for text in labels:
        font = "GearFlow-Bold" if text["bold"] else "GearFlow-Regular"
        width = pdfmetrics.stringWidth(text["value"], font, text["size"])
        x = text["x"]
        left = x if text["align"] == "left" else x - width if text["align"] == "right" else x - width / 2
        assert left >= 10 and left + width <= WIDTH - 10, text
        for box in boxes:
            if text["id"] in (box["id"] + "-title", box["id"] + "-subtitle"):
                assert width <= box["width"] - 24, text
        # At 180 mm width, even subtitles remain above 8 pt.
        assert text["size"] * (PRINT_WIDTH_MM / 25.4 * 72 / WIDTH) >= 8


def render_svg(path, boxes, labels, edges, *, title=None, description=None):
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width="180mm", height="150mm",
                     viewBox=f"0 0 {WIDTH} {HEIGHT}", role="img",
                     **{"aria-labelledby": "title description"})
    ET.SubElement(svg, "title", id="title").text = title or "图 4-1 GearFlow 系统逻辑架构"
    ET.SubElement(svg, "desc", id="description").text = description or (
        "Vue 前端通过应用入口调用 Spring Boot 内的账号权限、项目审批、交接验收、台账档期和 AI 建议模块。"
        "核心业务依赖共享策略与一致性、持久化适配。AI 网关只读类型目录并受限调用外部服务，"
        "通过持久化适配保存调用日志、额度和费用，不向模型开放业务状态写入。")
    defs = ET.SubElement(svg, "defs")
    characters = "".join(text["value"] for text in labels)
    faces = []
    for font_path, weight in [(FONT, 400), (BOLD_FONT, 700)]:
        font = SourceFont(font_path, fontNumber=0)
        subsetter = subset.Subsetter(options=subset.Options())
        subsetter.populate(text=characters)
        subsetter.subset(font)
        font.flavor = "woff"
        stream = io.BytesIO()
        font.save(stream)
        data = base64.b64encode(stream.getvalue()).decode("ascii")
        faces.append("@font-face { font-family: 'GearFlow CJK'; font-style: normal; "
                     f"font-weight: {weight}; src: url(data:font/woff;base64,{data}) format('woff'); }}")
        font.close()
    ET.SubElement(defs, "style", type="text/css").text = "\n".join(faces)
    for key, color in [("arrow", LINE), ("ai-arrow", AI_INK)]:
        marker = ET.SubElement(defs, "marker", id=key, viewBox="0 0 10 8", refX="10", refY="4",
                               markerWidth="10", markerHeight="8", orient="auto", markerUnits="userSpaceOnUse")
        ET.SubElement(marker, "path", d="M 0 0 L 10 4 L 0 8 Z", fill=color)
    ET.SubElement(svg, "rect", width=str(WIDTH), height=str(HEIGHT), fill=WHITE)
    for box in boxes:
        attrs = dict(id=box["id"], x=str(box["x"]), y=str(box["y"]), width=str(box["width"]),
                     height=str(box["height"]), fill=box["fill"], stroke=box["stroke"])
        attrs["stroke-width"] = "1.8" if box["container"] else "1.6"
        if box["dashed"]:
            attrs["stroke-dasharray"] = "8 6"
        ET.SubElement(svg, "rect", attrs)
    for edge in edges:
        attrs = {"id": edge["id"], "points": " ".join(f"{x},{y}" for x, y in edge["points"]),
                 "fill": "none", "stroke": edge["color"], "stroke-width": "1.8",
                 "stroke-linejoin": "miter"}
        if edge["dashed"]:
            attrs["stroke-dasharray"] = "8 6"
        if edge["arrow"]:
            attrs["marker-end"] = "url(#ai-arrow)" if edge["color"] == AI_INK else "url(#arrow)"
        ET.SubElement(svg, "polyline", attrs)
    for text in labels:
        node = ET.SubElement(svg, "text", id=text["id"], x=str(text["x"]), y=str(text["y"]),
                             fill=text["color"], **{
                                 "font-family": '"GearFlow CJK", "Microsoft YaHei", "Noto Sans CJK SC", SimHei, sans-serif',
                                 "font-size": str(text["size"]),
                                 "font-weight": "700" if text["bold"] else "400",
                                 "text-anchor": {"left": "start", "right": "end", "center": "middle"}[text["align"]],
                                 "dominant-baseline": "central"})
        node.text = text["value"]
    ET.indent(svg, space="  ")
    ET.ElementTree(svg).write(path, encoding="utf-8", xml_declaration=True)


def render_pdf(path, boxes, labels, edges, *, title=None, description=None):
    scale = PRINT_WIDTH_MM / 25.4 * 72 / WIDTH
    pdf = canvas.Canvas(str(path), pagesize=(WIDTH * scale, HEIGHT * scale), pageCompression=1)
    pdf.setTitle(title or "GearFlow logical architecture - Figure 4-1")
    pdf.setAuthor("GearFlow project team")
    pdf.setSubject(description or "Logical components, consistency boundary, storage and bounded AI integration")
    pdf.scale(scale, scale)
    pdf.setFillColor(HexColor(WHITE))
    pdf.rect(0, 0, WIDTH, HEIGHT, stroke=0, fill=1)
    for box in boxes:
        pdf.setStrokeColor(HexColor(box["stroke"]))
        pdf.setFillColor(HexColor(box["fill"]))
        pdf.setLineWidth(1.8 if box["container"] else 1.6)
        pdf.setDash([8, 6] if box["dashed"] else [])
        pdf.rect(box["x"], HEIGHT - box["y"] - box["height"], box["width"], box["height"], stroke=1, fill=1)
    for edge in edges:
        pdf.setStrokeColor(HexColor(edge["color"]))
        pdf.setFillColor(HexColor(edge["color"]))
        pdf.setLineWidth(1.8)
        pdf.setDash([8, 6] if edge["dashed"] else [])
        line = pdf.beginPath()
        for index, (x, y) in enumerate(edge["points"]):
            if index == 0:
                line.moveTo(x, HEIGHT - y)
            else:
                line.lineTo(x, HEIGHT - y)
        pdf.drawPath(line)
        if edge["arrow"]:
            arrow = pdf.beginPath()
            for index, (x, y) in enumerate(arrow_points(edge["points"])):
                if index == 0:
                    arrow.moveTo(x, HEIGHT - y)
                else:
                    arrow.lineTo(x, HEIGHT - y)
            arrow.close()
            pdf.drawPath(arrow, fill=1, stroke=0)
    pdf.setDash([])
    for text in labels:
        font = "GearFlow-Bold" if text["bold"] else "GearFlow-Regular"
        pdf.setFont(font, text["size"])
        pdf.setFillColor(HexColor(text["color"]))
        width = pdfmetrics.stringWidth(text["value"], font, text["size"])
        x = text["x"] if text["align"] == "left" else text["x"] - width if text["align"] == "right" else text["x"] - width / 2
        ascent, descent = pdfmetrics.getAscentDescent(font, text["size"])
        baseline = HEIGHT - text["y"] - (ascent + descent) / 2
        pdf.drawString(x, baseline, text["value"])
    pdf.showPage()
    pdf.save()


def render_drawio(path, boxes, labels, edges, *, title=None, diagram_id=None):
    file = ET.Element("mxfile", host="app.diagrams.net", type="device")
    diagram = ET.SubElement(file, "diagram", name=title or "图 4-1 系统逻辑架构",
                            id=diagram_id or "gearflow-logical")
    graph = ET.SubElement(diagram, "mxGraphModel", dx=str(WIDTH), dy=str(HEIGHT), grid="1", gridSize="10",
                          guides="1", tooltips="1", connect="1", arrows="1", fold="1", page="1",
                          pageScale="1", pageWidth=str(WIDTH), pageHeight=str(HEIGHT), math="0", shadow="0")
    root = ET.SubElement(graph, "root")
    ET.SubElement(root, "mxCell", id="0")
    ET.SubElement(root, "mxCell", id="1", parent="0")
    for box in boxes:
        style = (f"rounded=0;whiteSpace=wrap;html=1;fillColor={box['fill']};"
                 f"strokeColor={box['stroke']};strokeWidth=1.6;dashed={int(box['dashed'])};"
                 "dashPattern=8 6;container=0;pointerEvents=0;")
        cell = ET.SubElement(root, "mxCell", id=box["id"], value="", style=style, vertex="1", parent="1")
        ET.SubElement(cell, "mxGeometry", x=str(box["x"]), y=str(box["y"]),
                      width=str(box["width"]), height=str(box["height"]), **{"as": "geometry"})
    for edge in edges:
        style = (f"html=1;rounded=0;strokeColor={edge['color']};strokeWidth=1.8;"
                 f"dashed={int(edge['dashed'])};dashPattern=8 6;startArrow=none;"
                 f"endArrow={'block' if edge['arrow'] else 'none'};endFill=1;endSize=9;")
        # Explicit points preserve the publication layout on opening the source.
        cell = ET.SubElement(root, "mxCell", id=edge["id"], value="", style=style, edge="1", parent="1")
        geo = ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
        for role, point in [("sourcePoint", edge["points"][0]), ("targetPoint", edge["points"][-1])]:
            ET.SubElement(geo, "mxPoint", x=str(point[0]), y=str(point[1]), **{"as": role})
        if len(edge["points"]) > 2:
            array = ET.SubElement(geo, "Array", **{"as": "points"})
            for x, y in edge["points"][1:-1]:
                ET.SubElement(array, "mxPoint", x=str(x), y=str(y))
    for text in labels:
        font = "GearFlow-Bold" if text["bold"] else "GearFlow-Regular"
        width = pdfmetrics.stringWidth(text["value"], font, text["size"]) + 12
        left = text["x"] if text["align"] == "left" else text["x"] - width if text["align"] == "right" else text["x"] - width / 2
        style = (f"text;html=1;strokeColor=none;fillColor=none;align={text['align']};"
                 f"verticalAlign=middle;whiteSpace=nowrap;overflow=visible;spacing=0;"
                 f"fontFamily=Microsoft YaHei;fontSize={text['size']};fontColor={text['color']};"
                 f"fontStyle={int(text['bold'])};")
        cell = ET.SubElement(root, "mxCell", id=text["id"], value=html.escape(text["value"]),
                             style=style, vertex="1", parent="1")
        ET.SubElement(cell, "mxGeometry", x=str(left), y=str(text["y"] - 18), width=str(width),
                      height="36", **{"as": "geometry"})
    ET.indent(file, space="  ")
    ET.ElementTree(file).write(path, encoding="utf-8", xml_declaration=True)


def write_outputs(stem, boxes, labels, edges, *, title=None, description=None):
    """Export a 1200 x 1000 scene with the shared print and font settings."""
    poppler = shutil.which("pdftoppm")
    if not poppler:
        raise RuntimeError("pdftoppm is required for the verified 600 dpi raster export")
    register_fonts()
    verify_scene(boxes, labels, edges)
    OUT.mkdir(parents=True, exist_ok=True)
    render_drawio(OUT / f"{stem}.drawio", boxes, labels, edges,
                  title=title, diagram_id=f"gearflow-{stem}" if title else None)
    render_svg(OUT / f"{stem}.svg", boxes, labels, edges, title=title, description=description)
    render_pdf(OUT / f"{stem}.pdf", boxes, labels, edges, title=title, description=description)
    subprocess.run([poppler, "-singlefile", "-png", "-r", str(DPI),
                    str(OUT / f"{stem}.pdf"), str(OUT / stem)], check=True)
    image_path = OUT / f"{stem}.png"
    with Image.open(image_path) as rendered:
        rendered.save(image_path, dpi=(DPI, DPI), optimize=True)
        print(f"PNG: {rendered.width} x {rendered.height} px at {DPI} dpi")
    print(f"Figure: {PRINT_WIDTH_MM} x {PRINT_WIDTH_MM * HEIGHT / WIDTH:g} mm; minimum text 8.93 pt")
    print(f"Wrote editable draw.io, SVG, PDF and PNG to {OUT}")


def main():
    write_outputs(STEM, *make_scene())


if __name__ == "__main__":
    main()
