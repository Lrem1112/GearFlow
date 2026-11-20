"""Generate editable draw.io activity diagrams and matching SVG/PNG exports.

Requires Pillow and a CJK font. No network services are used.
"""
from pathlib import Path
import math
import os
import textwrap
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs' / '构想与需求分析' / 'assets' / 'workflows'
LANES = ['设备负责人', '设备库管理员', 'GearFlow 系统']
BLUE, INK, BORDER = '#eaf2ff', '#18324f', '#bccbdb'
FONT = os.environ.get('GEARFLOW_CJK_FONT', 'C:/Windows/Fonts/msyh.ttc')


def n(key, lane, row, label='', kind='action'):
    return dict(id=key, lane=lane, row=row, label=label, kind=kind)


def e(a, b, label='', route=None):
    return dict(a=a, b=b, label=label, route=route)


MODELS = [
    dict(id='01-application-approval', title='图 5-4-1  逐件核查与整单审批', lanes=LANES,
         note='待审批不占档期、不能出库；整单批准后排期生效。正式驳回为整单驳回，不保留部分锁定。',
         nodes=[
             n('start', 0, 0, kind='start'),
             n('draft', 0, 1, '创建项目并填写成员、负责人、档期与设备需求'),
             n('pick', 0, 2, '手动选取设备；可先调用图 5-4-5 获取 AI 建议'),
             n('check', 2, 3, '仅选当前可使用实例；校验权限、自然日闭区间与有效占用'),
             n('conflict', 2, 4, '校验通过且无冲突？', 'decision'),
             n('fix', 0, 4, '显示原因；修改设备或时间，冲突时禁止提交'),
             n('submit', 0, 5, '确认设备清单并提交申请'),
             n('atomic', 2, 6, '重新校验并保存待审批申请，不占档期；失败则保留草稿'),
             n('saved', 2, 7, '提交校验成功？', 'decision'),
             n('review', 1, 8, '管理员回避本人负责的项目；逐件核查、协调设备需求'),
             n('reject', 1, 9, '管理员决定整单驳回？', 'decision'),
             n('rejected', 2, 10, '整单已驳回；待审批本不占档期，保留理由及历史'),
             n('end_reject', 2, 11, kind='end'),
             n('changed', 1, 10, '是否调配或增补设备？', 'decision'),
             n('confirm', 0, 11, '逐项审核管理员调配或增补的设备'),
             n('consent', 0, 12, '负责人确认变更？', 'decision'),
             n('ready', 1, 13, '全部核查及确认完成？', 'decision'),
             n('pending', 0, 14, '项目保持待审批，无出库资格；继续协调或补齐确认'),
             n('approve', 2, 15, '终审时重新校验全部设备当前状态、档期和负责人确认'),
             n('valid', 2, 16, '整单终审校验通过？', 'decision'),
             n('persist', 2, 17, '整单批准并一致保存有效预约；项目→活跃，排期生效'),
             n('result', 0, 18, '查看整单批准结果；之后可按件分批出库'),
             n('end', 0, 19, kind='end'),
         ], edges=[
             e('start','draft'), e('draft','pick'), e('pick','check'),
             e('check','conflict'), e('conflict','fix','否'), e('fix','pick','调整后','left'),
             e('conflict','submit','是'), e('submit','atomic'), e('atomic','saved'),
             e('saved','fix','否：信息变化','left'), e('saved','review','是'),
             e('review','reject'),e('reject','rejected','是'),e('rejected','end_reject'),
             e('reject','changed','否'),e('changed','confirm','是'),e('changed','ready','否'),
             e('confirm','consent'),e('consent','ready','是'),e('consent','pending','否','left2'),
             e('ready','pending','否'),e('pending','review','继续处理','left'),
             e('ready','approve','是'),e('approve','valid'),
             e('valid','pending','否：重新协调','right'), e('valid','persist','是'),e('persist','result'),
             e('result','end'),
         ]),
    dict(id='02-checkout', title='图 5-4-2  实物交接与出库确认', lanes=LANES,
         note='整单终审通过是前提；随后允许分批出库。总体照片或位置描述二选一，重复确认不重复出库。',
         nodes=[
             n('start',0,0,kind='start'),
             n('arrive',0,1,'负责人到库房领取已批准的设备'),
             n('select',1,2,'定位申请，选择本次交接的设备明细'),
             n('verify',2,3,'校验项目活跃、整单批准、确认记录、有效预约及设备可使用状态'),
             n('eligible',2,4,'满足出库条件？','decision'),
             n('blocked',0,4,'查看原因；协调设备或时间，变更按图 5-4-4 处理'),
             n('inspect',1,5,'现场核对编号、实物与配件；与负责人确认交接'),
             n('matches',1,6,'实物核对通过？','decision'),
             n('record',1,7,'填写交接记录及总体照片或位置描述，操作“确认出库”'),
             n('save',2,8,'再次校验并一致保存：设备→使用中；关联明细→已出库；记录操作者与时间'),
             n('ok',2,9,'保存成功？','decision'),
             n('retry',1,9,'显示失败原因并保留输入；核实已有结果后再重试'),
             n('done',0,10,'查看出库结果，完成设备交接'),
             n('end',0,11,kind='end'),
         ], edges=[
             e('start','arrive'),e('arrive','select'),e('select','verify'),e('verify','eligible'),
             e('eligible','blocked','否'),e('blocked','end','本次暂不出库','left'),
             e('eligible','inspect','是'),e('inspect','matches'),e('matches','blocked','否','left'),
             e('matches','record','是'),e('record','save'),e('save','ok'),
             e('ok','retry','否'),e('retry','verify','重试前复核','right'),
             e('ok','done','是'),e('done','end'),
         ]),
    dict(id='03-return-inspection', title='图 5-4-3  独立归还与验收', lanes=LANES,
         note='损坏等级仅轻微／中等／严重；责任人和成功上传的照片缺一不可。项目仅由管理员确认归档。',
         nodes=[
             n('start',0,0,kind='start'),
             n('return',0,1,'交还本次设备；允许仅归还项目中的部分设备'),
             n('receive',1,2,'定位借用明细，核对实物身份后操作“确认收到”'),
             n('received',2,3,'校验权限与原借用记录；保存归还时间，设备→待验收'),
             n('inspect',1,4,'逐件检查外观、功能与配件，记录总体存放信息'),
             n('normal',1,5,'验收是否正常？','decision'),
             n('good',2,6,'保存验收结果：设备→可使用；本条借用验收完成'),
             n('damage',1,7,'异常：填写损坏等级、描述，选定责任人并上传局部特写照片'),
             n('complete',2,8,'责任与照片均齐全？','decision'),
             n('blocked',1,8,'阻止提交，设备保持待验收；补齐责任人或重传照片'),
             n('repair',2,9,'设备→待维修；保存异常与验收结果'),
             n('retire',1,10,'管理员另行确认报废？','decision'),
             n('retired',2,11,'设备从待维修→已弃用；保留编号与历史'),
             n('summary',2,12,'本条验收完成后释放占用；更新进度，其他明细独立追踪'),
             n('all_done',2,13,'项目及全部明细已处理？','decision'),
             n('ongoing',0,13,'其他明细继续处理；本次操作结束，项目不自动归档'),
             n('archive',1,14,'管理员确认归档？','decision'),
             n('archived',2,15,'记录管理员与时间，项目→已归档'),
             n('finish',0,16,'查看归还、验收或归档结果'),
             n('end',0,17,kind='end'),
         ], edges=[
             e('start','return'),e('return','receive'),e('receive','received'),
             e('received','inspect'),e('inspect','normal'),e('normal','good','是'),
             e('normal','damage','否'),e('damage','complete'),e('complete','blocked','否'),
             e('blocked','damage','补齐后','left'),e('complete','repair','是'),e('repair','retire'),
             e('retire','retired','是'),e('retire','summary','否','right'),
             e('good','summary','','inner'),e('retired','summary'),e('summary','all_done'),
             e('all_done','ongoing','否'),e('ongoing','end','本次结束','left'),
             e('all_done','archive','是'),e('archive','archived','是'),
             e('archive','finish','否：稍后归档','right2'),e('archived','finish'),e('finish','end'),
         ]),
    dict(id='04-equipment-change', title='图 5-4-4  活跃项目的设备追加与替换', lanes=LANES,
         note='追加／替代申请须整单批准后才生效；原未出库预约明确取消后释放，其他已借设备继续追踪。',
         nodes=[
             n('start',0,0,kind='start'),
             n('request',0,1,'提出追加设备或更换设备需求'),
             n('type',0,2,'本次需要替换设备？','decision'),
             n('add',0,3,'新增设备需求，作为独立追加申请'),
             n('out',2,4,'待替换设备已出库？','decision'),
             n('back',1,5,'是：先按图 5-4-3 归还并完成验收，不直接改绑借用记录'),
             n('confirm',1,6,'负责人确认替换方案；取消原未出库预约并释放占用，保留历史'),
             n('draft',0,7,'创建追加或替代申请，明确设备与所需档期'),
             n('validate',2,8,'重新校验权限、设备与时间冲突；有冲突不得提交'),
             n('valid',2,9,'校验通过？','decision'),
             n('adjust',0,9,'根据提示调整设备或档期'),
             n('approval',1,10,'按图 5-4-1 逐件核查、整单终审；调配或增补需负责人确认'),
             n('approved',1,11,'本次申请整单批准？','decision'),
             n('rejected',0,11,'待审批继续协调；驳回不占档期，取消未出库预约才释放'),
             n('checkout',1,12,'整单批准后按图 5-4-2 出库；其他设备继续原借用流程'),
             n('end',0,13,kind='end'),
         ], edges=[
             e('start','request'),e('request','type'),e('type','add','否：追加'),
             e('type','out','是：替换','gutter'),e('add','draft','新需求','left'),
             e('out','back','是'),e('out','confirm','否','right'),e('back','draft','验收后','left'),
             e('confirm','draft'),e('draft','validate'),e('validate','valid'),
             e('valid','adjust','否'),e('adjust','draft','修改后','left'),
             e('valid','approval','是'),e('approval','approved'),e('approved','checkout','是'),
             e('approved','rejected','否'),e('rejected','end','本次未获批准','left'),e('checkout','end'),
         ]),
    dict(id='05-ai-suggestion', title='图 5-4-5  AI 器材建议与人工确认',
         lanes=['设备负责人','GearFlow 系统','外部 AI 服务'],
         note='AI 只生成建议草稿；没有审批、提交或交接权限。实例推荐和冲突判断由系统规则执行。',
         nodes=[
             n('start',0,0,kind='start'),
             n('input',0,1,'输入拍摄场景、人数与需求，请求器材建议'),
             n('quota',1,2,'校验调用权限、额度与输入，准备必要设备类型资料'),
             n('allowed',1,3,'允许本次调用？','decision'),
             n('manual',0,3,'显示原因；可手动准备清单，或按提示修改后重试'),
             n('generate',2,4,'根据需求与类型资料生成器材、配件与用途说明'),
             n('check',1,5,'处理超时及服务错误，校验输出格式和设备类型'),
             n('usable',1,6,'结果可展示？','decision'),
             n('failure',0,6,'显示失败或未匹配项；不自动加入，支持手动选择或重试'),
             n('retry',0,7,'负责人选择重新生成？','decision'),
             n('review',0,8,'逐项查看建议，接受、修改或忽略，核对实际适用性'),
             n('accept',0,9,'有确认接受的建议？','decision'),
             n('merge',1,10,'仅将确认项加入需求草稿；尚未提交或批准'),
             n('continue',0,11,'继续人工选择与图 5-4-1：匹配实例、校验档期后提交'),
             n('end',0,12,kind='end'),
         ], edges=[
             e('start','input'),e('input','quota'),e('quota','allowed'),
             e('allowed','manual','否'),e('manual','continue','手动继续','left'),
             e('allowed','generate','是'),e('generate','check'),e('check','usable'),
             e('usable','failure','否'),e('failure','retry'),e('retry','input','是：主动重试','right'),
             e('retry','continue','否：手动继续','left'),e('usable','review','是','left2'),
             e('review','accept'),e('accept','merge','是'),
             e('accept','continue','否：手动继续','left'),e('merge','continue'),e('continue','end'),
         ]),
]


def layout(model):
    width = len(model['lanes']) * 350 + 60
    height = (max(a['row'] for a in model['nodes']) + 1) * 124 + 185
    nodes = {}
    for a in model['nodes']:
        a = dict(a)
        small = a['kind'] in ('start','end')
        a.update(x=205 + a['lane'] * 350, y=172 + a['row'] * 124,
                 w=24 if small else 270, h=24 if small else 86)
        nodes[a['id']] = a
    return width,height,nodes


def points(edge,nodes,width):
    a,b = nodes[edge['a']],nodes[edge['b']]
    if edge['route']:
        side = {'left':42,'left2':56,'inner':748,'gutter':398,'right2':width-38}.get(edge['route'],width-18)
        # Route through gaps above/below actions, not through other lane nodes.
        sy=a['y']+a['h']/2
        ty=b['y']-b['h']/2
        return [(a['x'],sy),(a['x'],a['y']+55),
                (side,a['y']+55),(side,b['y']-55),
                (b['x'],b['y']-55),(b['x'],ty)]
    if a['row']==b['row']:
        sign=1 if b['x']>a['x'] else -1
        return [(a['x']+sign*a['w']/2,a['y']),(b['x']-sign*b['w']/2,b['y'])]
    sy=a['y']+a['h']/2
    ty=b['y']-b['h']/2
    mid=(sy+ty)/2
    if a['x']==b['x']:
        return [(a['x'],sy),(b['x'],ty)]
    return [(a['x'],sy),(a['x'],mid),(b['x'],mid),(b['x'],ty)]


def lines(label):
    return textwrap.wrap(label,15,break_long_words=True,break_on_hyphens=False) or ['']


def label_point(pts):
    a,b=max(zip(pts,pts[1:]),key=lambda ab:abs(ab[1][0]-ab[0][0])+abs(ab[1][1]-ab[0][1]))
    return ((a[0]+b[0])/2,(a[1]+b[1])/2-11)


def export(model,mxfile):
    width,height,nodes=layout(model)
    assert len(nodes)==len(model['nodes'])
    assert all(edge['a'] in nodes and edge['b'] in nodes for edge in model['edges'])
    incoming={edge['b'] for edge in model['edges']}
    outgoing={edge['a'] for edge in model['edges']}
    assert all(a['id'] in incoming for a in nodes.values() if a['kind'] not in ('start','note'))
    assert all(a['id'] in outgoing for a in nodes.values() if a['kind'] not in ('end','note'))

    svg=ET.Element('svg',xmlns='http://www.w3.org/2000/svg',width=str(width),height=str(height),viewBox=f'0 0 {width} {height}')
    def sv(tag,**attrs):
        return ET.SubElement(svg,tag,{k.replace('_','-'):str(v) for k,v in attrs.items()})
    def st(x,y,text,size=18,color=INK):
        item=sv('text',x=x,y=y,fill=color,font_size=size,font_family='Microsoft YaHei, Noto Sans CJK SC, sans-serif',text_anchor='middle',dominant_baseline='middle')
        item.text=text
    sv('rect',width=width,height=height,fill='white')
    st(width/2,31,model['title'],25)
    st(width/2,65,'泳道活动流程图 · 2026-10-21 规则确认版',16)
    for i,name in enumerate(model['lanes']):
        sv('rect',x=30+i*350,y=100,width=350,height=height-150,fill='#f8fafc',stroke=BORDER)
        sv('rect',x=30+i*350,y=100,width=350,height=38,fill=BLUE,stroke=BORDER)
        st(205+i*350,119,name,20)
    # PNG is rendered from the same geometry, avoiding a network renderer.
    scale=2
    img=Image.new('RGB',(width*scale,height*scale),'white')
    draw=ImageDraw.Draw(img)
    fonts={s:ImageFont.truetype(FONT,s*scale) for s in (16,17,18,20,25)}
    def box(bounds,fill,outline=BORDER):
        draw.rectangle(tuple(int(v*scale) for v in bounds),fill=fill,outline=outline,width=2)
    def pt(x,y,t,size=18,color=INK):
        draw.text((int(x*scale),int(y*scale)),t,font=fonts[size],fill=color,anchor='mm')
    pt(width/2,31,model['title'],25)
    pt(width/2,65,'泳道活动流程图 · 2026-10-21 规则确认版',16)
    for i,name in enumerate(model['lanes']):
        box((30+i*350,100,380+i*350,height-50),'#f8fafc')
        box((30+i*350,100,380+i*350,138),BLUE)
        pt(205+i*350,119,name,20)

    diagram=ET.SubElement(mxfile,'diagram',id=model['id'],name=model['title'])
    graph=ET.SubElement(diagram,'mxGraphModel',dx=str(width),dy=str(height),grid='1',gridSize='10',page='1',pageWidth=str(width),pageHeight=str(height))
    root=ET.SubElement(graph,'root')
    ET.SubElement(root,'mxCell',id='0')
    ET.SubElement(root,'mxCell',id='1',parent='0')
    def cell(key,label,style,x,y,w,h,parent='1'):
        obj=ET.SubElement(root,'mxCell',id=key,value=label,style=style,vertex='1',parent=parent)
        ET.SubElement(obj,'mxGeometry',x=str(x),y=str(y),width=str(w),height=str(h),**{'as':'geometry'})
    cell('title',model['title'],'text;html=0;fontSize=25;fontFamily=Microsoft YaHei;align=center;',30,10,width-60,45)
    for i,name in enumerate(model['lanes']):
        cell(f'lane{i}',name,'swimlane;html=0;startSize=38;horizontal=1;fontSize=20;fontFamily=Microsoft YaHei;fillColor=#eaf2ff;swimlaneFillColor=#f8fafc;strokeColor=#bccbdb;',30+i*350,100,350,height-150)
    edge_geometries=[]
    for idx,edge in enumerate(model['edges']):
        pts=points(edge,nodes,width)
        sv('polyline',points=' '.join(f'{x},{y}' for x,y in pts),fill='none',stroke=INK,stroke_width=1.6)
        draw.line([(int(x*scale),int(y*scale)) for x,y in pts],fill=INK,width=3)
        (ax,ay),(bx,by)=pts[-2:]
        angle=math.atan2(by-ay,bx-ax)
        arrow=[(bx,by)]+[(bx-10*math.cos(angle+d),by-10*math.sin(angle+d)) for d in (-.45,.45)]
        sv('polygon',points=' '.join(f'{x},{y}' for x,y in arrow),fill=INK)
        draw.polygon([(int(x*scale),int(y*scale)) for x,y in arrow],fill=INK)
        edge_geometries.append((idx,edge,pts))
    for a in nodes.values():
        x,y,w,h=a['x'],a['y'],a['w'],a['h']
        bounds=((x-w/2)*scale,(y-h/2)*scale,(x+w/2)*scale,(y+h/2)*scale)
        kind=a['kind']
        style='rounded=1;whiteSpace=wrap;html=0;fillColor=#ffffff;strokeColor=#527294;fontColor=#18324f;fontSize=17;fontFamily=Microsoft YaHei;'
        if kind in ('start','end'):
            sv('circle',cx=x,cy=y,r=w/2,fill=INK)
            draw.ellipse(bounds,fill=INK)
            if kind=='end':
                sv('circle',cx=x,cy=y,r=8,fill='white')
                sv('circle',cx=x,cy=y,r=5,fill=INK)
                draw.ellipse(((x-8)*scale,(y-8)*scale,(x+8)*scale,(y+8)*scale),fill='white')
                draw.ellipse(((x-5)*scale,(y-5)*scale,(x+5)*scale,(y+5)*scale),fill=INK)
            style='ellipse;fillColor=#18324f;strokeColor=#18324f;' if kind=='start' else 'shape=doubleEllipse;fillColor=#18324f;strokeColor=#18324f;'
        elif kind=='decision':
            coords=[(x,y-h/2),(x+w/2,y),(x,y+h/2),(x-w/2,y)]
            sv('polygon',points=' '.join(f'{xx},{yy}' for xx,yy in coords),fill='#fff4db',stroke='#b48b37')
            draw.polygon([(int(xx*scale),int(yy*scale)) for xx,yy in coords],fill='#fff4db',outline='#b48b37',width=2)
            style='rhombus;whiteSpace=wrap;html=0;fillColor=#fff4db;strokeColor=#b48b37;fontSize=17;fontFamily=Microsoft YaHei;'
        else:
            sv('rect',x=x-w/2,y=y-h/2,width=w,height=h,rx=12,fill='white',stroke='#527294')
            draw.rounded_rectangle(bounds,radius=12*scale,fill='white',outline='#527294',width=2)
        if a['label']:
            content=lines(a['label'])
            for j,line in enumerate(content):
                yy=y+(j-(len(content)-1)/2)*21
                st(x,yy,line,17)
                pt(x,yy,line,17)
        cell(a['id'],a['label'],style,x-w/2-(30+a['lane']*350),y-h/2-100,w,h,parent=f"lane{a['lane']}")
    # Edge labels are drawn last with a white background.
    for idx,edge,pts in edge_geometries:
        if edge['label']:
            x,y=label_point(pts)
            if model['id']=='01-application-approval' and edge['a']=='valid' and edge['b']=='pending':
                x,y=width-90,nodes['valid']['y']+70
            label=edge['label']
            tw=draw.textlength(label,font=fonts[16])/scale
            x=max(tw/2+8,min(width-tw/2-8,x))
            sv('rect',x=x-tw/2-4,y=y-11,width=tw+8,height=22,fill='white')
            st(x,y,label,16)
            box((x-tw/2-4,y-11,x+tw/2+4,y+11),'white','white')
            pt(x,y,label,16)
        obj=ET.SubElement(root,'mxCell',id=f'edge{idx}',value=edge['label'],source=edge['a'],target=edge['b'],parent='1',edge='1',style='edgeStyle=none;html=0;endArrow=block;endFill=1;rounded=0;fontSize=16;fontFamily=Microsoft YaHei;labelBackgroundColor=#ffffff;strokeColor=#18324f;')
        geo=ET.SubElement(obj,'mxGeometry',relative='1',**{'as':'geometry'})
        arr=ET.SubElement(geo,'Array',**{'as':'points'})
        for xx,yy in pts[1:-1]:
            ET.SubElement(arr,'mxPoint',x=str(xx),y=str(yy))
    # Notes are left-aligned and wrapped at the bottom of each export.
    note_lines=textwrap.wrap(model['note'],60)
    for j,line in enumerate(note_lines):
        st(width/2,height-29+j*20,line,16)
        pt(width/2,height-29+j*20,line,16)
    cell('note',model['note'],'text;whiteSpace=wrap;html=0;fontSize=16;fontFamily=Microsoft YaHei;align=center;',30,height-45,width-60,42)
    ET.ElementTree(svg).write(OUT/(model['id']+'.svg'),encoding='utf-8',xml_declaration=True)
    img.resize((width,height),Image.Resampling.LANCZOS).save(OUT/(model['id']+'.png'))


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    mxfile=ET.Element('mxfile',host='app.diagrams.net',type='device',version='24.7.17')
    for model in MODELS:
        export(model,mxfile)
    ET.ElementTree(mxfile).write(OUT/'gearflow-workflows.drawio',encoding='utf-8',xml_declaration=True)
    print(f'Generated {len(MODELS)} diagrams in {OUT}')


if __name__=='__main__':
    main()
