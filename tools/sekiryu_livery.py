"""Bake the Solar Wake livery in the installed carrier's UV coordinates."""
import struct
from xml.etree import ElementTree as ET
from pathlib import Path
import numpy as np


BASE = 'JSA038_Sekiryu_1945'
NAME = 'JSA711_ARP_Sekiryu'
PARTS = ('Hull','DeckHouse','Bulge')
ROOT = Path('content/gameplay/japan/ship/aircarrier')


def buffers(path):
    raw = path if isinstance(path,bytes) else path.read_bytes()
    end = len(raw)-4
    cursor = end-struct.unpack_from('<I',raw,end)[0]
    start = 4
    sections = {}
    while cursor < end:
        size,n = struct.unpack_from('<I16xI',raw,cursor)
        key = raw[cursor+24:cursor+24+n].decode()
        sections[key] = memoryview(raw)[start:start+size]
        cursor += 24+((n+3)&~3)
        start += (size+3)&~3
    return sections


def meshes(base):
    for file in sorted(base.glob('*.visual')):
        if not file.with_suffix('.primitives').exists():
            continue
        data = buffers(file.with_suffix('.primitives'))
        for geom in ET.parse(file).iter('geometry'):
            for group in geom.findall('primitiveGroup'):
                part = group.findtext('material/identifier','').replace('SHIPMAT_PBS_','')
                if part not in PARTS:
                    continue
                vb = data[geom.findtext('vertices')]
                ib = data[geom.findtext('primitive')]
                fmt,n = struct.unpack_from('<64sI',vb)
                stride = (len(vb)-68)//n
                assert fmt.startswith(b'xyznuv') and stride>=24
                v = np.ndarray((n,6),'<f4',vb,68,(stride,4))
                form,count = struct.unpack_from('<64sI',ib)
                ix = np.frombuffer(ib,'<u4' if form.startswith(b'list32') else '<u2',count,72)
                start,num = struct.unpack_from('<II',ib,72+ix.nbytes+16*int(group.text))
                yield part,v[:,[0,1,2,4,5]],ix[start:start+3*num].reshape(-1,3)

def raster(vertices, faces, width, height):
    """Interpolate ship coordinates at covered texel centres, including split UVs."""
    tri = vertices[faces]
    uv = tri[:,:,3:]*np.array([width,height])-.5
    low = np.maximum(0,np.ceil(uv.min(1)).astype(int))
    high = np.minimum([width-1,height-1],np.floor(uv.max(1)).astype(int))
    sizes = np.maximum(high-low+1,0)
    area = np.prod(sizes,axis=1)
    ends = area.cumsum()
    image = np.full((height,width,3),np.nan,dtype='f')
    start = 0
    while start < len(tri):
        stop = max(start+1,ends.searchsorted(ends[start]+240000,side='right'))
        i = np.repeat(np.arange(start,stop),area[start:stop])
        start = stop
        if not len(i):
            continue
        offset = np.arange(len(i)) - (ends[i]-area[i]) + ends[i[0]]-area[i[0]]
        x = low[i,0] + offset%sizes[i,0]
        y = low[i,1] + offset//sizes[i,0]
        a,b,c = uv[i].transpose(1,2,0)
        u,v = b-a
        s,t = c-a
        p,q = x-a[0],y-a[1]
        det = u*t-v*s
        with np.errstate(invalid='ignore',divide='ignore'):
            m,n = (p*t-q*s)/det,(q*u-p*v)/det
            ok = (m>=-1e-6)&(n>=-1e-6)&(m+n<=1.000001)&(abs(det)>1e-7)
        a,b,c = tri[i[ok],:,:3].transpose(1,0,2)
        image[y[ok],x[ok]] = a+(b-a)*m[ok,None]+(c-a)*n[ok,None]
    return image


def paint(part, xyz):
    """Solar Wake: pearl shell, inset graphite rails and a split sun flight deck."""
    x,y,z = xyz.T
    u = abs(x)
    a = abs(z)
    deck = (part=='DeckHouse') & (abs(y-.971)<.017) & (u<1.22)
    island = y>1.
    col = np.empty((len(x),3),'f')
    col[:] = [198,205,212]
    ink = (23,30,42)
    shadow = (55,66,84)
    white = (223,226,226)
    gold = (198,119,20)
    light = np.zeros(len(x),'f')

    def emit(mask,strength=1.):
        light[mask] = np.maximum(light[mask],strength)

    # Paired wing crests. Work in ship coordinates so each brush stroke
    # continues across plating, mirrored UV islands and separate submeshes.
    side = (y>.012)&(y<.94)
    col[y<=.012] = ink
    col[side] = [187,196,207]
    col[side&(y>.32+.07*np.cos(z*1.7))] = white
    col[side&(y<.087)] = shadow
    col[side&(abs(y-.082)<.01)] = gold
    col[side&(abs(y-.805)<.048)] = ink
    emit(side&(abs(y-.805)<.012)&(z%1.25<1.16),.48)

    # Width and offsets for the four control points of a cubic stroke.
    # Keep the gold bevel visible even where the emissive core blooms.
    edge = np.full(len(z),2.,dtype='f')
    def stroke(start,end,heights,widths):
        i = np.flatnonzero(side&(z>min(start,end))&(z<max(start,end)))
        t = (z[i]-start)/(end-start)
        s = 1-t
        def cubic(a,b,c,d):
            return s*s*s*a+3*t*s*s*b+3*s*t*t*c+t*t*t*d
        edge[i] = np.minimum(edge[i],abs(y[i]-cubic(*heights))-cubic(*widths))

    # One long, shallow spine with two feathered, curling ends.
    stroke(-10.6,10.8,(.49,.23,.34,.57),(.002,.029,.025,.003))
    stroke(-9.3,6.8,(.367,.184,.305,.415),(.0,.022,.009,.0))
    for origin,scale in ((6.88,1.),(-5.48,-1.14)):
        def wing(a,b,h,w):
            stroke(origin+scale*a,origin+scale*b,h,w)
        wing(-3.9,.03,(.22,.18,.65,.43),(0,.016,.066,.022))
        wing(-2.7,-.15,(.32,.57,.8,.49),(0,.017,.044,.004))
        wing(-1.64,-.63,(.58,.73,.71,.65),(0,.018,.013,0))
        wing(-1.82,.04,(.08,.41,.48,.42),(0,.041,.027,.019))
        wing(-1.03,.01,(.053,.286,.39,.406),(0,.018,.034,.003))
        wing(-.12,3.7,(.435,.14,.39,.69),(.02,.05,.016,0))
        wing(.38,3.18,(.329,-.005,.224,.5),(.004,.04,.021,0))
        wing(.72,2.23,(.282,.058,.069,.129),(0,.028,.015,0))
        wing(.39,2.89,(.476,.7,.51,.49),(0,.039,.012,0))
        wing(1.54,3.18,(.594,.667,.581,.734),(0,.018,.01,0))
        # Split diamond pendants and narrow engraved inner facets.
        for loc,h,radius in ((.035,.235,.117),(-2.92,.463,.078),(2.53,.59,.055)):
            dist = abs((z-origin)/scale-loc)*.68+abs(y-h)
            edge = np.minimum(edge,abs(dist-radius)-.014)
            edge = np.minimum(edge,dist-radius*.32)
    stroke(-3.3,.82,(.35,.75,.64,.35),(0,.02,.04,.01))
    stroke(-1.64,1.3,(.65,.81,.29,.27),(0,.013,.034,0))
    stroke(-1.51,.98,(.09,.41,.42,.30),(0,.032,.017,0))
    stroke(.29,3.86,(.41,.04,.13,.5),(.003,.033,.048,0))
    stroke(1.06,3.1,(.19,.032,.06,.29),(0,.023,.023,0))
    col[side&(edge<.023)] = shadow
    col[side&(edge<.014)] = gold
    emit(side&(edge<.004),.42)
    emit(side&(edge<-.007),.74)
    # Island tiers, antenna caps, flight tower window band.
    col[island] = white
    col[island&((y>1.82)|((y+.22*z)% .68<.19))] = ink
    emit(island&((y%.37<.033)|(abs(y-1.49)<.035)))
    emit(island&((z+y*.35)%.74<.032)&(y<1.82),.65)
    if part=='DeckHouse':
        col[deck] = ink
        light[deck] = 0
        # Segmented sun dial aft of the island with a luminous axial keel.
        f = z+1.45
        r = np.hypot(x,f)
        theta = np.arctan2(f,x)
        sector = abs((theta+np.pi/12)%(np.pi/6)-np.pi/12)
        rim = .98-.31*np.clip((z-6.25)/3.6,0,1)
        line = rim-.27*np.clip((abs(z-.29)-6.)*1.8,0,1)
        col[deck&(u>rim+.045)] = white
        col[deck&(abs(u-rim-.085)<.025)] = gold
        col[deck&(u<line-.085)] = shadow
        col[deck&(u<.43)] = ink
        col[deck&(abs(u-.38)<.012)] = white
        col[deck&(r<.925)] = ink
        emit(deck&(abs(u-rim)<.024))
        emit(deck&(r>.92)&(abs(u-line+.104)<.013)&(z%.54<.49),.76)
        emit(deck&(r>.93)&(abs(u-.435)<.018)&(z%.95<.73))
        emit(deck&(u<.016)&(z%.5<.3)&(r>.89),.55)
        emit(deck&(u<.265)&(abs(z-8.82+u*1.5)<.055))
        emit(deck&(u<.265)&(abs(z-8.5+u*1.5)<.032))
        emit(deck&(u>.53)&(u<.82)&(z< -7.35)&((z-u)%.29<.105))
        emit(deck&(u>.47)&(u<rim-.08)&(abs(z+u*.98-5.6)<.031))
        emit(deck&(u>.45)&(u<rim-.08)&(abs(z+u*.98-5.41)<.016))
        emit(deck&((abs(r-.872)<.014)|(abs(r-.473)<.019)))
        emit(deck&(r>.54)&(r<.795)&(sector<.095))
        emit(deck&(abs(r-.71)<.027)&(sector>.16),.68)
        emit(deck&(r<.37)&(r>.225)&(sector<.205))
        emit(deck&(r<.145))
        # Paired launch rails and a sequence of angled runway gates.
        emit(deck&(r>.93)&(u>.18)&(u<.327)&(abs(z+2*u-3.6)<.031))
        emit(deck&(r>.93)&(u>.18)&(u<.327)&(abs(z+2*u+5.9)<.031))
        col[deck&(u>.18)&(u<.307)&(abs(z+u*1.3)%.91<.055)&(r>.93)] = white
    # Very fine surface breakup and seams. Lighting detail comes from the
    # installed ambient and tangent-space maps referenced by the material.
    seam = ((z+.18)%.493<.006)|(u%.27<.005)
    col[seam] *= .83
    col *= (1.+.018*np.sin(x*347+y*131+z*489))[:,None]
    mg = np.zeros_like(col)
    mg[:,0] = np.where(deck,73,121)
    mg[:,1] = np.where(col[:,0]<80,58,12)
    glowing = light>0
    col[glowing] = [255,193,4]+light[glowing,None]*[0,42,32]
    mg[glowing,0:2] = (38,0)
    mg[:,2] = 255*light
    return np.hstack([col,mg]).clip(0,255).astype('uint8')


def atlas(part, vertices, indices):
    grid = raster(vertices,indices,2048,1024 if part=='Bulge' else 2048)
    valid = np.isfinite(grid[:,:,0])
    pixels = np.zeros(valid.shape+(6,),dtype='uint8')
    flat = np.flatnonzero(valid)
    for ids in np.array_split(flat,16):
        pixels.reshape(-1,6)[ids] = paint(part,grid.reshape(-1,3)[ids])
    # Dilate island edges to keep the mip chain free of black seams.
    for _ in range(6):
        mask = valid.copy()
        for axis in (0,1):
            for step in (-1,1):
                fill = ~valid & np.roll(mask,step,axis)
                pixels[fill] = np.roll(pixels,step,axis)[fill]
                valid |= fill
    return pixels


def dds(rgb):
    from PIL import Image
    from io import BytesIO
    image = Image.fromarray(np.ascontiguousarray(rgb))
    levels = []
    while True:
        out = BytesIO()
        image.save(out,format='DDS',pixel_format='DXT1')
        levels.append(out.getvalue())
        if max(image.size)==1:
            break
        image = image.resize(tuple(max(1,n//2) for n in image.size),Image.Resampling.BOX)
    header = bytearray(levels[0][:128])
    struct.pack_into('<I',header,8,0xa1007)
    struct.pack_into('<I',header,28,len(levels))
    struct.pack_into('<I',header,108,0x401008)
    return header+b''.join(level[128:] for level in levels)


def bindings(client, stage):
    """Point all levels of detail at the new materials. Reuse local mesh files."""
    base = client/ROOT/BASE
    output = stage/ROOT/NAME
    links = {}
    for source in base.rglob('*'):
        if not source.is_file():
            continue
        relative = source.relative_to(base).as_posix().replace(BASE,NAME)
        target = output/relative
        target.parent.mkdir(exist_ok=True,parents=True)
        if source.suffix in ('.splash','.primitives'):
            links[target.relative_to(stage).as_posix()] = source.relative_to(client).as_posix()
        elif source.suffix=='.model':
            target.write_text(source.read_text().replace(BASE,NAME))
        elif source.suffix=='.visual':
            visual = ET.parse(source)
            for item in visual.iter('material'):
                part = item.findtext('identifier','').replace('SHIPMAT_PBS_','')
                if part not in PARTS:
                    continue
                item.find('identifier').text = 'SHIPMAT_EMISSIVE_PBS_'+part
                material = ROOT/NAME/(part+'.mfm')
                item.find('mfm').text = material.as_posix()
            visual.write(target,encoding='utf-8',short_empty_elements=False)
    for part in PARTS:
        doc = ET.Element('root')
        ET.SubElement(doc,'fx').text = 'shaders/std_effects/PBS_ship_emissive.fx'
        original = BASE+('_'+part if part!='Hull' else '')
        for prop,suffix in [('ambientOcclusionMap','ao'),('diffuseMap','a'),
                            ('metallicGlossMap','mg'),('normalMap','n')]:
            node = ET.SubElement(doc,'property')
            node.text = prop
            stem = original if suffix in ('n','ao') else NAME+'_'+part
            path = ROOT/'textures'/(stem+'_'+suffix+'.dds')
            if not (client/path).is_file() and not (stage/path).is_file():
                raise ValueError(path)
            ET.SubElement(node,'Texture').text = path.as_posix()
        ET.ElementTree(doc).write(output/(part+'.mfm'),encoding='utf-8')
    return links


def build(client, stage):
    dest = stage/ROOT/'textures'
    dest.mkdir(parents=True,exist_ok=True)
    done = set()
    for part,v,idx in meshes(client/ROOT/BASE):
        # Conversion uses tiny placeholder boxes on the other hull segments.
        if len(idx)<100:
            continue
        if part in done:
            raise ValueError('Unexpected split carrier mesh')
        done.add(part)
        tex = atlas(part,v,idx)
        for ch,suffix in enumerate(['a','mg']):
            raw = dds(tex[:,:,3*ch:3*ch+3])
            (dest/(NAME+'_'+part+'_'+suffix+'.dds')).write_bytes(raw)
    if done!=set(PARTS):
        raise ValueError('Incomplete hull')
    return bindings(client,stage)

def interface(client, stage):
    from hiei_ui import mo_read, mo_write
    from PIL import Image, ImageDraw
    code = 'PJSA711'
    gui = stage/'gui'

    def save(icon, name, size):
        dest = gui/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        icon.resize(size,Image.Resampling.LANCZOS).save(dest)

    def silhouette(fill):
        icon = Image.new('RGBA',(744,192))
        pen = ImageDraw.Draw(icon)
        pen.polygon([(14,105),(722,105),(702,144),(639,171),(92,171),(54,147)],fill)
        pen.rectangle((23,92,717,107),fill)
        pen.rectangle((416,69,517,94),fill)
        pen.rectangle((463,53,508,75),fill)
        pen.rectangle((454,48,513,56),fill)
        for x,h in ((432,27),(484,19),(531,41)):
            pen.line((x,91,x,h),fill,5)
            pen.line((x-12,h+9,x+12,h+9),fill,3)
        for x in (65,120,197,353,550,644):
            pen.rectangle((x,83,x+18,98),fill)
        return icon
    for folder,color in [('ship_own_icons',(255,217,105,255)),('ship_icons',(184,191,195,255)),
                         ('ship_dead_icons',(0,0,0,90)),('ships_silhouettes',(215,214,177,255))]:
        save(silhouette(color),folder+'/'+code+'.png',(404,155) if folder=='ships_silhouettes' else (122,22))
    for suffix,color in [('',(182,182,182,255)),('_bg',(0,0,0,77)),('_bgdead',(102,0,0,77))]:
        save(silhouette(color),'ship_bars/'+code+'_h'+suffix+'.png',(186,48))
    bar = gui/'ship_bars'/code
    bar.mkdir(parents=True,exist_ok=True)
    (bar/'config.xml').write_text('<data><health left="3" top="12" right="5" bottom="5"/></data>')
    for empty in ('','_empty'):
        img = Image.new('RGBA',(240,240))
        pen = ImageDraw.Draw(img)
        glow = (186,190,193,180) if empty else (255,219,50,255)
        pen.ellipse((13,13,227,227),(14,28,41,210),glow,7)
        for deg in range(0,360,30):
            pen.arc((29,29,211,211),deg+3,deg+24,glow,12)
        pen.polygon([(120,47),(134,106),(185,134),(185,145),(132,134),(126,161),
                     (147,177),(145,185),(120,179),(95,185),(93,177),(114,161),
                     (108,134),(55,145),(55,134),(106,106)],'white')
        save(img,'consumables/consumable_PXY332_Nano_Factory'+empty+'.png',(60,60))
    locale = Path('texts/zh_cn/LC_MESSAGES/global.mo')
    strings = mo_read(client/locale)
    for suffix,value in [('', 'ARP 赤龙'),('_FULL','ARP 赤龙'),('_SHORT','ARP 赤龙'),
                         ('_YEAR','1945'),('_NUMBER','0'),
                         ('_DESCR','海雾航空母舰。金色日轮标记飞行甲板，纳米工场可在战斗中重建损失的舰载机。')]:
        strings['IDS_'+code+suffix] = value
    for prefix in ('IDS_','IDS_DOCK_CONSUME_'):
        strings[prefix+'TITLE_PXY332_NANO_FACTORY'] = '纳米工场'
        tag = 'DESC' if prefix=='IDS_' else 'DESCRIPTION'
        strings[prefix+tag+'_PXY332_NANO_FACTORY'] = '按各机种损失比例补充舰载机，每次最多恢复机库总容量的30%。次数不限，基础冷却300秒。'
    (stage/locale).parent.mkdir(exist_ok=True,parents=True)
    (stage/locale).write_bytes(mo_write(strings))


if __name__=='__main__':
    import json
    import sys
    source, dest = map(Path,sys.argv[1:])
    if source.resolve()==dest.resolve():
        raise ValueError('Use a separate staging directory')
    links = build(source,dest)
    links['gui/lobby/moduletree/PJSA711.xml'] = 'gui/lobby/moduletree/PJSA111.xml'
    interface(source,dest)
    (dest.parent/'sekiryu-links.json').write_text(json.dumps(links,indent=2))
