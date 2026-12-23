"""Stage ARP Sekiryu's local aircraft material bindings and flight deck."""
import sys
from pathlib import Path
from copy import deepcopy
import struct
from xml.etree import ElementTree as ET

import numpy as np
from packages import package_files
from ship_asset_builder import primitive_file
from sekiryu_livery import ROOT, NAME, buffers, raster, dds
from hiei_ui import mo_read, mo_write

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import arena_balance as balance

PARTS = ('hull','chassis_off','propeller_mod')


def geometry(sections, part):
    vb = sections[part+'Shape.vertices']
    ib = sections[part+'Shape.indices']
    layout,n = struct.unpack_from('<64sI',vb)
    assert layout.startswith(b'xyznuvtb') and len(vb)==68+32*n
    kind,count,groups = struct.unpack_from('<64sII',ib)
    assert kind.startswith(b'list\0') and groups==1
    vertices = np.frombuffer(vb,'<f4',offset=68).reshape(n,8)[:,[0,1,2,4,5]]
    faces = np.frombuffer(ib,'<u2',count,72).reshape(-1,3)
    return vertices,faces


def solar(part,xyz,fighter):
    x,y,z = xyz.T
    u = abs(x)
    col = np.empty((len(x),3),'f')
    ivory,carbon,steel = (220,226,229),(20,26,37),(60,74,89)
    col[:] = ivory
    glow = np.zeros(len(x),'f')
    if part=='propeller_mod':
        col[:] = carbon
        glow[np.hypot(x,y-(.139 if fighter else .15))>.096] = .64
    else:
        # Project from both faces of the wings. The two aircraft have
        # different leading edges and fuselage heights.
        wing = (u>.049)&(z>-.29)
        tail = z<-.365
        t = u/.465
        chord = z+.09-.048*t+(.009 if fighter else -.008)
        col[wing] = carbon
        col[wing&(chord>.051-.02*t)] = steel
        col[wing&(t>.83)] = ivory
        col[wing&(t>.94)] = carbon
        seam = (abs(t*14-np.rint(t*14))<.033)|(abs(chord+.035)<.0015)
        col[wing&seam] *= .60
        line = chord-.027*np.cos((t-.17)*8.6)
        iris = np.hypot(u-.29,(chord+.014)*1.03)
        col[wing&(iris<.058)] = carbon
        feathers = (abs(line)<.009)|(abs(line+.025)<.0035)
        feathers |= (abs(chord+.055-.082*(t-.4))<.005)&(t>.42)
        feathers |= (abs(t-.89)<.014)
        glow[wing&feathers&(iris>.049)] = .92
        glow[wing&((abs(iris-.042)<.0045)|(iris<.012))] = 1.
        rays = np.arctan2(chord+.014,u-.29)
        glow[wing&(iris>.019)&(iris<.034)&(np.cos(8*rays)>.26)] = .8
        # The nose, glazing, spine, tail flashes and keel stay legible at
        # tactical camera distances. Leave white space between the bands.
        body = ~wing
        cowling = z>(.051 if fighter else .097)
        col[body&cowling] = carbon
        col[body&(y>(.177 if fighter else .191))&(z>-.263)&(z<.01)] = (20,47,63)
        stripe = y-(.141 if fighter else .152)+.037*z
        col[body&(abs(stripe)<.016)] = steel
        glow[body&(abs(stripe)<.0055)] = .8
        glow[body&(abs(z-(.061 if fighter else .11))<.007)] = 1.
        col[tail&(u>.048)] = carbon
        glow[tail&((abs(z+.507-u*.37)<.008)|(abs(u-.124)<.005))] = .85
        col[tail&(y>.22)] = carbon
        glow[tail&(abs(y-.25-.18*(z+.51))<.009)] = 1.
    col[glow>0] = (255,219,12)
    mg = np.empty_like(col)
    mg[:] = [85,26,0]
    mg[:,2] = 255*glow
    return np.hstack((col,mg)).clip(0,255).astype('uint8')


def atlas(sections, fighter, size=1024):
    image = np.zeros((size,size,6),dtype='uint8')
    valid = np.zeros((size,size),bool)
    for part in PARTS:
        grid = raster(*geometry(sections,part),size,size)
        ok = np.isfinite(grid[:,:,0])&~valid
        image[ok] = solar(part,grid[ok],fighter)
        valid |= ok
    for _ in range(5):
        mask = valid.copy()
        for axis in (0,1):
            for step in (-1,1):
                add = ~valid & np.roll(mask,step,axis)
                image[add] = np.roll(image,step,axis)[add]
                valid |= add
    return image


def element(parent,name,text):
    child = ET.SubElement(parent,name)
    child.text = str(text)
    return child


def aircraft_nodes(visual,kind):
    """Keep the 1219756 squadron attachment points even on a static Solar mesh."""
    def node(parent,label,pos='0 0 0',aft=False):
        part = ET.SubElement(parent,'node')
        element(part,'identifier',label)
        matrix = ET.SubElement(part,'transform')
        rows = ('-1 0 0','0 1 0','0 0 -1') if aft else ('1 0 0','0 1 0','0 0 1')
        for i,row in enumerate(rows+(pos,)):
            element(matrix,'row'+str(i),row)
        return part

    body = node(node(visual,'Scene Root'),'hull')
    if kind == 'bomber':
        node(body,'propeller_mod')
        hub = node(body,'propeller_disk','.000234 .149986 .181838')
        node(node(hub,'disk'),'disk_1')
        node(body,'HP_gunFireBack','0 .22616 -.238389',aft=True)
    elif kind == 'fighter':
        hub = node(body,'propeller_disk','0 .139743 .126532')
        node(node(hub,'disk'),'disk_1','0 -.139743 -.126532')
        node(body,'HP_gunFireFront1','-.1605 .112256 .01166')
        node(body,'HP_gunFireFront2','.16048 .112256 .01166')
        node(body,'propeller_mod')
    else:
        raise ValueError('Unknown Solar aircraft type: '+kind)
    for part in ('chassis_off','chassis_on','hull_wire'):
        node(body,part)
    # Extra Solar effects follow the original nodes to preserve native indices.
    for label,pos in [('HP_Bomb','0 .08 -.05'),('HP_Torpedo','0 .08 -.05'),
                      ('HP_Engine','0 .14 .1'),('HP_Fire','0 .16 -.08')]:
        node(body,label,pos)


def model(stage,kind,mesh,path,raw):
    # Only the ARP plane definitions select the Solar material and mesh.
    stock = Path(path).with_suffix('')
    assert stock.name==mesh and stock.parent.parent.name==kind
    key = mesh+'_Solar'
    folder = stock.parent.parent/key
    dest = stage/folder
    dest.mkdir(parents=True,exist_ok=True)
    sections = buffers(raw)
    tex = atlas(sections,kind=='fighter')
    material = ET.Element('root')
    element(material,'fx','shaders/std_effects/PBS_ship_emissive.fx')
    for prop,tag,rgb in (
            ('diffuseMap','a',tex[:,:,:3]),('metallicGlossMap','mg',tex[:,:,3:]),
            ('normalMap','n',np.full((8,8,3),(128,128,255),dtype='uint8')),
            ('ambientOcclusionMap','ao',np.full((8,8,3),255,dtype='uint8'))):
        name = key+'_'+tag+'.dds'
        (dest/name).write_bytes(dds(rgb))
        element(element(material,'property',prop),'Texture',(folder/name).as_posix())
    ET.ElementTree(material).write(dest/(key+'.mfm'),encoding='utf-8')
    doc = ET.Element('root')
    element(doc,'nodefullVisual',(folder/key).as_posix())
    element(doc,'extent',100000)
    ET.ElementTree(doc).write(dest/(key+'.model'),encoding='utf-8')
    visual = ET.Element('root')
    aircraft_nodes(visual,kind)
    bb = ET.SubElement(visual,'boundingBox')
    element(bb,'min','-.50 -.02 -.59')
    element(bb,'max','.50 .32 .24')
    # 1219756 resolves each section against the visual's own .primitives.
    # A full resource path here gets appended to the Solar filename.
    bindings = {}
    for part in PARTS:
        rs = ET.SubElement(visual,'renderSet')
        element(rs,'treatAsWorldSpaceObject','false')
        element(rs,'node',part)
        geo = ET.SubElement(rs,'geometry')
        for tag,suffix in (('vertices','vertices'),('primitive','indices')):
            section = part+'Shape.'+suffix
            bindings[section] = sections[section]
            element(geo,tag,section)
        mat = ET.SubElement(element(geo,'primitiveGroup',0),'material')
        element(mat,'identifier','SHIPMAT_EMISSIVE_PBS_Hull')
        element(mat,'mfm',(folder/(key+'.mfm')).as_posix())
    (dest/(key+'.primitives')).write_bytes(primitive_file(bindings))
    ET.ElementTree(visual).write(dest/(key+'.visual'),encoding='utf-8')


def parking(client,stage):
    rel = ROOT/NAME/(NAME+'_Stern_ports.visual')
    tree = ET.parse(client/rel)
    nodes = {n.findtext('identifier'):n for n in tree.iter('node')}
    prototype = nodes['HP_Deck_00']
    parent = next(n for n in nodes.values() if prototype in list(n))
    count = balance.SEKIRYU_DECK
    for i in range(count):
        key = 'HP_Deck_%02d'%i
        if key not in nodes:
            nodes[key] = deepcopy(prototype)
            parent.append(nodes[key])
            nodes[key].find('identifier').text = key
        row = nodes[key].find('transform/row3')
        # Two rows from stern to bow, stopping short of the launch point.
        row.text = '%.2f %s %.3f'%(-.50 if i%2 else .46,row.text.split()[1],
                                    -8.9+.87*(i//2)+.17*(i%2))
    (stage/rel).parent.mkdir(exist_ok=True,parents=True)
    tree.write(stage/rel,encoding='utf-8',short_empty_elements=False)

def badge(slot):
    """Generate gold line-art equipment insignia on a dark enamel shield."""
    from PIL import Image
    y,x = np.mgrid[-1:1:240j,-1:1:240j]
    r = np.hypot(x,y)
    image = np.zeros((240,240,4),dtype='uint8')
    image[r<.94] = [18,36,52,255]
    image[abs(r-.915)<.026] = [205,155,58,255]
    image[abs(r-.83)<.009] = [134,147,150,255]
    def line(points,w=.035):
        for (a,b),(c,d) in zip(points,points[1:]):
            t = np.clip(((x-a)*(c-a)+(y-b)*(d-b))/((c-a)**2+(d-b)**2),0,1)
            image[np.hypot(x-a-t*(c-a),y-b-t*(d-b))<w] = [255,216,97,255]
    def ring(a,b,size):
        image[abs(np.hypot(x-a,y-b)-size)<.031] = [255,216,97,255]
    if slot in (0,1):
        line([(-.47,-.41),(0,-.59),(.47,-.41),(.42,.2),(0,.59),(-.42,.2),(-.47,-.41)])
        if slot:
            line([(0,-.28),(0,.25)])
            line([(-.26,0),(.26,0)])
        else:
            line([(-.27,-.06),(0,.19),(.27,-.06)])
    if slot==2:
        ring(0,.05,.46)
        line([(-.15,-.56),(.15,-.56)])
        line([(0,-.57),(0,-.41)])
        line([(0,-.24),(0,.05),(.22,.17)])
    if slot==3:
        ring(0,0,.12)
        for a in np.arange(3)*np.pi*2/3:
            line([(u*np.cos(a)-v*np.sin(a),v*np.cos(a)+u*np.sin(a))
                  for u,v in [(.13,0),(.47,-.22),(.63,-.04),(.55,.07),(.13,0)]])
    if slot==4:
        line([(-.64,0),(-.33,-.26),(0,-.34),(.33,-.26),(.64,0),(.33,.26),(0,.34),(-.33,.26),(-.64,0)])
        ring(0,0,.18)
        line([(-.44,.5),(.44,-.5)],.06)
    if slot in (5,6):
        if slot==5:
            line([(0,-.58),(0,.48)],.076)
            line([(-.57,.04),(0,-.17),(.57,.04)],.072)
            line([(-.18,.5),(0,.4),(.18,.5)])
        else:
            for v in (-.36,0,.36):
                line([(-.45,v+.11),(0,v-.14),(.45,v+.11)],.067)
    if slot==7:
        ring(0,0,.42)
        ring(0,0,.12)
        for a in range(4):
            line([(np.cos(a*np.pi/2)*q,np.sin(a*np.pi/2)*q) for q in (.28,.63)])
    return Image.fromarray(image).resize((60,60),Image.Resampling.LANCZOS)


def strike_text(entries):
    entries['IDS_PARAMS_MODIFIER_TORPEDOBOMBER'] = '鱼雷轰炸机'
    for family,(_,code,_) in balance.SEKIRYU_ORDNANCE.items():
        entries['IDS_'+code.upper()] = '赤龙式航空鱼雷' if family=='PJUB' else '赤龙式高爆炸弹'


def interface(client,stage):
    locale = Path('texts/zh_cn/LC_MESSAGES/global.mo')
    entries = mo_read(client/locale)
    strike_text(entries)
    icons = stage/'gui/modernization_icons'
    icons.mkdir(exist_ok=True,parents=True)
    labels = [
        ('甲板防护','副炮与防空炮耐久 +35%。'),
        ('隔离舱','起火和进水概率 -15%。'),
        ('整备工场','所有舰载机整备时间 -30%。'),
        ('动力调节','前进和倒车达到最大功率的时间 -30%，舵机修复时间 -20%。'),
        ('光学遮蔽','海面和空中被侦测距离 {visibilityDistCoeff:+.0%}，敌方对本舰的炮弹散布半径 {shootShift:+.0%}。'),
        ('机体强化','战斗机、鱼雷机和俯冲轰炸机生命值 +30%。'),
        ('航空推进','舰载机飞行速度 +20%。'),
        ('近卫火控','防空伤害 +15%，副炮装填时间 -10%。')]
    for code,slot,_,_,effects in balance.SEKIRYU_MODS.values():
        title,desc = labels[slot]
        entries['IDS_TITLE_'+code.upper()] = '赤龙专属 · '+title
        entries['IDS_DESC_'+code.upper()] = desc.format(**{k:v-1 for k,v in effects.items()})
        badge(slot).save(icons/('icon_modernization_'+code+'.png'))
    for _,stock,_,code,_,_ in balance.SEKIRYU_PLANES:
        entries['IDS_'+code.upper()] = 'ARP '+entries['IDS_'+stock.upper()]
    for key,name in [('GUNZOU','千早群像'),('IONA','伊欧娜')]:
        entries['IDS_'+key] = name
        entries['IDS_SOUND_MOD_ARPEGGIO_'+key] = 'ARP '+name
    (stage/locale).parent.mkdir(exist_ok=True,parents=True)
    (stage/locale).write_bytes(mo_write(entries))


def stage_aircraft(client,stage):
    if client.resolve()==stage.resolve():
        raise ValueError('Use a separate staging directory')
    meshes = {(kind,mesh) for _,_,_,_,kind,mesh in balance.SEKIRYU_PLANES}
    files = package_files(client.parents[3],'1219756','vehicles_level10',
                          {mesh+'.primitives' for _,mesh in meshes})
    for kind,mesh in sorted(meshes):
        _,path,raw = files[mesh+'.primitives']
        model(stage,kind,mesh,path,raw)
    parking(client,stage)
    interface(client,stage)


if __name__=='__main__':
    stage_aircraft(*map(Path,sys.argv[1:]))
