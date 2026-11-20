"""Update and render the native use-case model to SVG and PNG (Pillow)."""
from pathlib import Path
import html
import math
import os
import re
import textwrap
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'docs' / '构想与需求分析' / 'assets'
FONT = os.environ.get('GEARFLOW_CJK_FONT', 'C:/Windows/Fonts/msyh.ttc')


def main():
    tree = ET.parse(ASSETS / 'use-case-diagram.drawio')
    graph = tree.getroot().find('.//mxGraphModel')
    root = graph.find('root')
    cells = {c.get('id'): c for c in root.findall('mxCell')}
    cells['UC-02'].set('value', '<font style="font-size:10px" color="#8892A0">UC-02</font><br>设备借用核查与整单审批')
    if 'UC-11' not in cells:
        c = ET.SubElement(root, 'mxCell', id='UC-11', value='<font style="font-size:10px" color="#8892A0">UC-11</font><br>AI 器材与配件建议生成',
                          style=cells['UC-01'].get('style'), vertex='1', parent='1')
        ET.SubElement(c, 'mxGeometry', x='340', y='260', width='190', height='76', **{'as': 'geometry'})
    cells['e15'].set('target', 'UC-11')
    cells['e15'].set('style', 'endArrow=none;html=1;strokeColor=#7C8695;')
    for key, source, target, value, style in [
        ('e18', 'member', 'UC-11', '', 'endArrow=none;html=1;strokeColor=#7C8695;'),
        ('e19', 'UC-11', 'UC-01', '«extend»', 'endArrow=open;html=1;dashed=1;strokeColor=#3F4A5A;fontSize=10;labelBackgroundColor=#FFFFFF;'),
    ]:
        if key not in cells:
            c = ET.SubElement(root, 'mxCell', id=key, source=source, target=target,
                              value=value, style=style, edge='1', parent='1')
            ET.SubElement(c, 'mxGeometry', relative='1', **{'as': 'geometry'})
    tree.write(ASSETS / 'use-case-diagram.drawio', encoding='utf-8', xml_declaration=True)
    cells = {c.get('id'): c for c in root.findall('mxCell')}
    assert len([k for k in cells if k.startswith('UC-')]) == 11
    width, height, scale = 1300, 860, 2
    svg = ET.Element('svg', xmlns='http://www.w3.org/2000/svg', width=str(width), height=str(height), viewBox=f'0 0 {width} {height}')
    img = Image.new('RGB', (width*scale, height*scale), 'white')
    draw = ImageDraw.Draw(img)

    def sv(tag, **attrs):
        return ET.SubElement(svg, tag, {k.replace('_', '-'): str(v) for k, v in attrs.items()})

    def text(x, y, label, size=12, color='#344256', align='middle'):
        font = ImageFont.truetype(FONT, size*scale)
        el = sv('text', x=x, y=y, fill=color, font_size=size,
                font_family='Microsoft YaHei, Noto Sans CJK SC, sans-serif',
                text_anchor=align, dominant_baseline='middle')
        el.text = label
        draw.text((int(x*scale), int(y*scale)), label, font=font,
                  fill=color, anchor='mm' if align=='middle' else 'lm')

    def line(points, dashed=False, arrow=False):
        sv('polyline', points=' '.join(f'{x},{y}' for x, y in points),
           fill='none', stroke='#68788c', stroke_width=1.2,
           stroke_dasharray='5,4' if dashed else 'none')
        for (x1,y1),(x2,y2) in zip(points,points[1:]):
            length = math.hypot(x2-x1,y2-y1)
            if not dashed:
                draw.line((x1*scale,y1*scale,x2*scale,y2*scale),fill='#68788c',width=2)
            elif length:
                for pos in range(0, int(length), 9):
                    end = min(pos+5,length)
                    draw.line(((x1+(x2-x1)*pos/length)*scale,(y1+(y2-y1)*pos/length)*scale,
                               (x1+(x2-x1)*end/length)*scale,(y1+(y2-y1)*end/length)*scale),fill='#68788c',width=2)
        if arrow:
            (ax,ay),(bx,by)=points[-2:]
            angle=math.atan2(by-ay,bx-ax)
            wing=[(bx-9*math.cos(angle+d),by-9*math.sin(angle+d)) for d in (-.45,.45)]
            line([wing[0],(bx,by),wing[1]])

    def geometry(cell):
        g=cell.find('mxGeometry')
        return tuple(float(g.get(k,'0')) for k in ('x','y','width','height'))

    def anchor(key, toward):
        x,y,w,h=geometry(cells[key]); cx,cy=x+w/2,y+h/2
        dx,dy=toward[0]-cx,toward[1]-cy
        if not dx and not dy:
            return cx,cy
        if key.startswith('UC-'):
            t=1/math.sqrt((dx/(w/2))**2+(dy/(h/2))**2)
        else:
            t=1/max(abs(dx)/(w/2),abs(dy)/(h/2))
        return cx+dx*t,cy+dy*t

    sv('rect', width=width,height=height,fill='white')
    x,y,w,h=geometry(cells['bnd'])
    sv('rect',x=x,y=y,width=w,height=h,fill='#ffffff',stroke='#3f4a5a',stroke_width=1.5)
    draw.rectangle((x*scale,y*scale,(x+w)*scale,(y+h)*scale),outline='#3f4a5a',width=3)
    # Associations and dependency lines are behind the model nodes.
    for c in cells.values():
        if c.get('edge')!='1':
            continue
        a,b=c.get('source'),c.get('target')
        assert a in cells and b in cells
        xa,ya,wa,ha=geometry(cells[a]); xb,yb,wb,hb=geometry(cells[b])
        ac,bc=(xa+wa/2,ya+ha/2),(xb+wb/2,yb+hb/2)
        points=[anchor(a,bc),anchor(b,ac)]
        if c.get('id')=='e15':
            points=[(240,120),(270,120),(270,298),(340,298)]
        style=c.get('style','')
        line(points,'dashed=1' in style,'endArrow=open' in style)
        label=c.get('value')
        if label:
            mx,my=(points[0][0]+points[-1][0])/2,(points[0][1]+points[-1][1])/2
            if c.get('id')=='e19':
                mx+=35
            sv('rect',x=mx-32,y=my-17,width=64,height=18,fill='white')
            draw.rectangle(((mx-32)*scale,(my-17)*scale,(mx+32)*scale,(my+1)*scale),fill='white')
            text(mx,my-8,label,10)
    for key,c in cells.items():
        if c.get('vertex')!='1':
            continue
        x,y,w,h=geometry(c); cx,cy=x+w/2,y+h/2
        value=c.get('value','')
        style=c.get('style','')
        if key=='bnd':
            text(x+16,y+24,value,15,align='start')
            continue
        if 'umlActor' in style:
            sv('circle',cx=cx,cy=y+10,r=10,fill='white',stroke='#3f4a5a',stroke_width=1.5)
            draw.ellipse(((cx-10)*scale,y*scale,(cx+10)*scale,(y+20)*scale),outline='#3f4a5a',width=3)
            line([(cx,y+20),(cx,y+43)])
            line([(cx-18,y+31),(cx+18,y+31)])
            line([(cx-16,y+60),(cx,y+43),(cx+16,y+60)])
            text(cx,y+78,value,13)
            continue
        if key.startswith('UC-'):
            sv('ellipse',cx=cx,cy=cy,rx=w/2,ry=h/2,fill='#f4f7fb',stroke='#5b6b80',stroke_width=1.2)
            draw.ellipse((x*scale,y*scale,(x+w)*scale,(y+h)*scale),fill='#f4f7fb',outline='#5b6b80',width=2)
        else:
            sv('rect',x=x,y=y,width=w,height=h,rx=6,fill='#fafaf8',stroke='#8a929e',stroke_dasharray='5,4')
            draw.rounded_rectangle((x*scale,y*scale,(x+w)*scale,(y+h)*scale),radius=10,fill='#fafaf8',outline='#8a929e',width=2)
        labels=[]
        for part in re.split(r'<br\s*/?>',value):
            plain=html.unescape(re.sub(r'<[^>]*>','',part))
            labels.extend(textwrap.wrap(plain,16) or [''])
        for i,label in enumerate(labels):
            text(cx,cy+(i-(len(labels)-1)/2)*19,label,10 if label.startswith('UC-') else 12)
    ET.ElementTree(svg).write(ASSETS/'use-case-diagram.svg',encoding='utf-8',xml_declaration=True)
    img.save(ASSETS/'use-case-diagram.png')
    print('Rendered 11 use cases, optional extend relation, native source, SVG and PNG.')


if __name__=='__main__':
    main()
