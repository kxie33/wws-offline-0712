"""Stage independent module pages, catalog text and original refit silhouettes."""
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageDraw
from locale_mo import mo_read, mo_write

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
from refit_plans import REFIT_PLANS, SAN_JUAN, SAN_JUAN_ROUNDS, refit_unit

MOD = Path('client/bin/1219756/res_mods/0.7.12.0')
# Short title, display name, turret layout from stern to bow, caliber, tube count,
# accent color and a short shop description.
LABELS = {
    'PASB961': ('疾风', '佛蒙特·疾风', '3333', 457, 0, '#63e1ce',
                '佛蒙特保留十二门 457 毫米主炮，航速提升至 38 节，另装法系引擎增压。装填仍需 40 秒，打完一轮正好换个方向。'),
    'PASD962': ('重锤', '基林·重锤', '333', 203, 5, '#ffa958',
                '把得梅因的三座三联装 203 毫米炮搬上基林，5.5 秒一轮。烟幕和两座五联装鱼雷都还在，装甲也还是驱逐舰的装甲。'),
    'PJSB963': ('时雨', '大和·时雨', '444', 380, 0, '#f27266',
                '大和换装勃艮第的三座四联装 380 毫米主炮，配主炮装填助推器。两座 155 毫米副炮保留，其余副炮换成藏王的双联装 100 毫米速射炮。'),
    'PRSD964': ('暴雪', '哈巴罗夫斯克·暴雪', '2222', 152, 5, '#99c8ff',
                '43 节的哈巴罗夫斯克搭载四座伍斯特双联装 152 毫米炮，4.6 秒装填。适合在远距离拉开角度，边跑边打。'),
    'PASB965': ('恶地', '蒙大拿·恶地', '3333', 406, 0, '#e9b56a',
                '以蒙大拿为舰体，换装大选帝侯的十二门 406 毫米主炮和十座双联装 128 毫米副炮，增设德系水听。副炮基础射程 7.7 公里。'),
    'PASC966': ('雾港', '得梅因·雾港', '333', 203, 0, '#8cddd9',
                '保留得梅因的自动装填主炮。撤下雷达与舰载机，改装米诺陶斯的烟幕和强化维修小组。开火前先确认队友还能提供视野。'),
    'PGSC967': ('北极光', '兴登堡·北极光', '3333', 203, 4, '#83e39b',
                '德系舰体搭配藏王的十二门 203 毫米炮，鱼雷换成米诺陶斯的四座四联装发射器。射程约 10 公里，保留原舰水听。'),
    'PFSC968': ('雷鸣', '亨利四世·雷鸣', '333', 305, 3, '#c5a8ff',
                '以亨利四世为底，装上阿拉斯加的九门 305 毫米主炮和斯大林格勒的副炮。以雷达取代装填助推器，保留引擎增压。'),
    'PBSC969': ('风暴', '米诺陶斯·风暴', '22222', 152, 4, '#ed998f',
                '五座伍斯特双联装 152 毫米炮，可切换高爆弹和穿甲弹。改用美系雷达，保留水听、强化维修和鱼雷，失去烟幕。'),
    'PZSD970': ('海锋', '岳阳·海锋', '222', 130, 5, '#68b8ed',
                '岳阳换装哈巴罗夫斯克双联装 130 毫米炮和基林的五联装常规鱼雷。鱼雷射程 10.5 公里，能命中驱逐舰。另装英系水听。'),
    SAN_JUAN: ('圣胡安', '圣胡安', '22222222', 127, 4, '#f6c470',
               '亚特兰大级轻巡洋舰。八座双联装 127 毫米主炮每 4.17 秒装填一次，射程 13.34 公里。两种炮弹初速均为 1,029.6 米/秒，高爆弹穿深 28.35 毫米。鱼雷航程 7 公里，航速 68 节。'),
}


def art(root, code, layout, caliber, accent):
    """Draw a side elevation at native UI sizes. No client textures are needed."""
    kind = code[3]
    deck = {'B':76, 'C':79, 'D':82}[kind]
    split = 1 if len(layout)==3 else 2
    if len(layout)==5:
        split = 3
    def draw(path, size, ink=None):
        im = Image.new('RGBA', (856,504))
        pen = ImageDraw.Draw(im)
        def poly(color,*pts):
            pen.polygon([(round(x*4),round(y*4)) for x,y in pts], fill=ink or color)
        def block(x,y,w,h,c):
            poly(c,(x,y),(x+w,y),(x+w,y+h),(x,y+h))
        def line(x,y,u,v,c,width=1):
            pen.line((x*4,y*4,u*4,v*4),fill=ink or c,width=round(width*4))
        dark,steel,light,top = '#243847','#547383','#91acb8','#d6e9ec'
        # Aft mast and rigging, funnels, stepped fire-control tower.
        mast = 87 if len(layout)<5 else 94
        bridge = 126 if kind!='D' else 122
        height = {'B':39,'C':34,'D':27}[kind]
        line(mast,deck-26,bridge,deck-height,light,.5)
        line(mast,deck-26,42,deck-3,light,.4)
        line(bridge,deck-height,172,deck-4,light,.4)
        for x,h in ((mast,26),(bridge,height)):
            line(x,deck-h,x,deck,top,1)
            line(x-6,deck-h+4,x+6,deck-h+4,light,.8)
            line(x-5,deck,x,deck-h+5,light,.8)
            block(x-2,deck-h+1,4,1,top)
        for x in ([101] if code in ('PJSB963','PASB965') else [99,110]):
            y = deck-height*.61
            poly(steel,(x-3,deck),(x-6,y),(x+1,y),(x+5,deck))
            line(x-6,y,x+1,y,dark,3)
            line(x-5,y+3,x+2,y+3,accent,1.7)
            line(x+1,y+2,x+4,deck-2,light,1)
        for x,h in ((mast,14),(bridge,height-9)):
            for j in range(3):
                w = (10-2*j) if kind!='D' else (8-2*j)
                y = deck-h*(j+1)/3
                block(x-w,y,2*w,deck-y,steel)
                block(x+1,y,w-1,deck-y,light)
                block(x-w-1,y,2*w+2,1.2,top)
                for k in range(-w+1,w,3):
                    block(x+k,y+1.7,1.8,1.1,dark)
        block(60,deck-6,90,9,steel)
        block(65,deck-6,82,1,top)
        for x in range(69,147,10):
            block(x,deck-5,6,3,light)
            block(x+2,deck-4,3,1,dark)
        # Raised superfiring mounts. The gun length scales with caliber.
        if code == SAN_JUAN:
            # Three fore, three aft. The two wing turrets overlap in profile.
            stations = [(31,3,-1),(48,8,-1),(65,13,-1),(103,7,-1),
                        (146,13,1),(163,8,1),(180,3,1)]
        else:
            stations = []
            for i in range(len(layout)):
                aft = i<split
                j = i if aft else len(layout)-1-i
                stations.append((38+18*j if aft else 176-20*j,3+5*j,-1 if aft else 1))
        for i,(x,height,sign) in enumerate(stations):
            y = deck-height
            w = 5+caliber/100
            block(x-w+1,y+1,w*2-2,deck-y+1,steel)
            poly(light,(x-w,y+1),(x-w+2,y-4),(x+w-2,y-5),(x+w,y+1))
            line(x-w+2,y-4,x+w-2,y-5,top,1.3)
            for barrel in range(int(layout[i])):
                offset = barrel*1.25
                line(x+sign*(w-2),y-3+offset,x+sign*(13+caliber/34),
                     y-7+offset,top if not barrel else steel,1)
        poly(steel,(5,deck),(86,deck),(145,deck-2),(209,deck-5),(195,94),(24,94))
        poly(light,(5,deck),(86,deck),(145,deck-2),(209,deck-5),(205,deck),(11,deck+4))
        poly(dark,(12,deck+5),(59,deck+3),(81,92),(128,deck+2),(143,92),(201,deck+4),(194,95),(23,95))
        poly(accent,(55,deck+1),(63,deck+1),(84,92),(76,92))
        poly(accent,(134,deck),(149,deck),(132,93),(121,93))
        for x in range(26,192,5):
            block(x,deck+2-(x//90),1.3,1,dark)
        line(22,94,195,94,'#ac453b',2)
        line(26,96,191,96,dark,1)
        if ink:
            im = im.crop(im.getbbox())
        path = root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        im.resize(size,Image.Resampling.LANCZOS).save(path)
    for folder,color in [('ship_icons','white'),('ship_dead_icons','#86939b'),('ship_own_icons','#86ffcf')]:
        draw(folder+'/'+code+'.png',(122,22),color)
    for folder in ('ship_previews','ship_previews_ds','ship_previews/medium'):
        draw(folder+'/'+code+'.png',(435,256) if folder.endswith('medium') else (214,126))
    draw('ships_silhouettes/'+code+'.png',(404,155),'white')
    for suffix,color in [('', 'white'),('_bg','#344550'),('_bgdead','#53565c')]:
        draw('ship_bars/'+code+'_h'+suffix+'.png',(181 if suffix else 179,48),color)
    cfg = root/'ship_bars'/code/'config.xml'
    cfg.parent.mkdir(exist_ok=True)
    cfg.write_text('<data><health left="4" top="5" right="4" bottom="3"/></data>',encoding='ascii')


def stage(server, output):
    root = output/MOD/'gui'
    texts = {}
    for _,name in SAN_JUAN_ROUNDS.values():
        title = {'HE':'127 毫米高爆弹 Mk 32', 'AP':'127 毫米穿甲弹 Mk 38',
                 'Mk15':'533 毫米鱼雷 Mk 15'}[name.rsplit('_',1)[1]]
        texts['IDS_'+name[:7]] = texts['IDS_'+name.upper()] = title
    for plan in REFIT_PLANS.values():
        code = plan['code']
        short, title, layout, caliber, tubes, accent, desc = LABELS[code]
        art(root,code,layout,caliber,accent)
        labels = {'_Hull':title, '_Artillery':'%d 毫米主炮'%caliber,
                  '_Suo':'试验型火控', '_Engine':'高速动力组' if plan['speed'] else '标准动力组'}
        if tubes:
            labels['_Torpedoes'] = '%d 联装鱼雷发射器'%tubes
        tree = ET.Element('module_tree')
        ET.SubElement(tree,'arrows')
        modules = ET.SubElement(tree,'modules')
        ET.SubElement(tree,'ships')
        for kind in ('_Artillery','_Hull','_Torpedoes','_Suo','_Engine'):
            if kind not in labels:
                continue
            _,index,name = refit_unit(plan,kind)
            ET.SubElement(modules,'module',name=name,x=str(len(modules)),y='0')
            texts['IDS_'+index] = texts['IDS_'+name.upper()] = labels[kind]
        path = root/'lobby/moduletree'/(code+'.xml')
        path.parent.mkdir(parents=True,exist_ok=True)
        ET.indent(tree)
        ET.ElementTree(tree).write(path,encoding='utf-8')
        texts['IDS_'+code] = texts['IDS_'+code+'_FULL'] = texts['IDS_'+plan['name'].upper()] = title
        texts['IDS_'+code+'_SHORT'] = short
        texts['IDS_'+code+'_DESCR'] = '试验舰 · '+desc
        texts['IDS_'+code+'_YEAR'] = '试验设计'
        texts['IDS_'+code+'_NUMBER'] = code[4:]
    for path in (server/MOD/'texts').glob('*/LC_MESSAGES/global.mo'):
        entries = mo_read(path)
        if any(k in entries and entries[k]!=v for k,v in texts.items()):
            raise ValueError('Locale collision in '+str(path))
        entries.update(texts)
        dest = output/path.relative_to(server)
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(mo_write(entries))
        if mo_read(dest)!=entries:
            raise ValueError(dest)


if __name__=='__main__':
    stage(*map(Path,sys.argv[1:]))
