"""Read supplied 15.11 client resources and convert them to 1219756 loose models.

Only original files in the two local installations are read. The builder writes
new resource paths under the specified staging directory; it never patches pkg.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import zlib

try:
    import numpy as np
except ModuleNotFoundError:
    np = None  # The package reader works without the visual model toolchain.

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'inputs'
MODERN = SOURCE / 'client'
BUILD = '13699633'
CACHE = ROOT / 'server/state/superships'
DECODER = SOURCE / 'research/rts-0712-model-evidence/tools/package/meshopt_decoder.js'
DECODER_SHA = '2cc4d9d42473e2243c3d2cf9e6b66ec778fd1fa0fa60ed81b2c9f57434133802'
PARTS = ('Bow', 'MidFront', 'MidBack', 'Stern')
MOUNT_FIELDS = ('artillery', 'torpedoes', 'atba', 'airDefense', 'directors', 'radars', 'finders', 'airArmament')
IDENTITY = tuple(float(i % 5 == 0) for i in range(16))
# 1219756's PBS_ship_skinned and camo variants declare g_world[51].
# Each bone uses three consecutive float4 rows in that array.
SKIN_PALETTE_SIZE = 17


def check(test, message):
    if not test:
        raise ValueError(message)


def read(fmt, data, pos=0):
    return struct.unpack_from('<' + fmt, data, pos)


def write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file() or path.read_bytes() != payload:
        temp = path.with_name(path.name + '.building')
        temp.write_bytes(payload)
        os.replace(temp, path)


def xml(root):
    ET.indent(root, space='  ')
    return ET.tostring(root, encoding='utf-8', short_empty_elements=False) + b'\n'


def add(parent, name, value):
    child = ET.SubElement(parent, name)
    child.text = str(value)
    return child


class Packages:
    def __init__(self, client=MODERN, build=BUILD, includes=('vehicles', 'system_data', 'gui', 'camouflage', 'basecontent'),
                 extensions=None):
        self.paths = {}
        self.files = {}
        for idx in sorted((client / 'bin' / build / 'idx').glob('*.idx')):
            if not idx.stem.startswith(includes):
                continue
            data = idx.read_bytes()
            check(data[:4] == b'ISFP', 'Unexpected local package index')
            names, files, volumes, _, name_at, file_at, vol_at = read('4I3Q', data, 16)
            volume_map = {}
            for i in range(volumes):
                at = 16 + vol_at + 24*i
                length, offset, key = read('3Q', data, at)
                file = data[at+offset:at+offset+length-1].decode().split('/')[-1]
                check(file.endswith('.pkg') and '\\' not in file, file)
                volume_map[key] = client / 'res_packages' / file
            nodes = {}
            for i in range(names):
                at = 16 + name_at + 32*i
                length, offset, key, parent = read('4Q', data, at)
                nodes[key] = parent, data[at+offset:at+offset+length-1].decode()
            for i in range(files):
                key, vol, offset, codec, _, size, crc, length = read('3Q4IQ', data, 16+file_at+48*i)
                parent, name = nodes[key]
                if not name.lower().endswith(extensions or ('.geometry','.dds','.dd0','.dd1','.dd2','.splash','.primitives',
                                               '.bin','.xml','.png','.jpg','.txt','.swf','.unbound')):
                    continue
                while parent in nodes:
                    parent, folder = nodes[parent]
                    name = folder+'/'+name
                self.paths[name.lower()] = name
                self.files[name.lower()] = (volume_map[vol], offset, size, codec, crc, length)

    def __contains__(self, path):
        return path.lower() in self.files

    def get(self, path):
        file, offset, size, codec, crc, length = self.files[path.lower()]
        check(codec in (0, 5), (path,codec))
        with file.open('rb') as stream:
            stream.seek(offset)
            raw = stream.read(size)
        if codec:
            raw = zlib.decompress(raw, -15)
        check(len(raw) == length and zlib.crc32(raw) == crc, 'Resource CRC mismatch: '+path)
        return raw


class Assets:
    """Resolve model, material, animation and primitive references by resource ID."""
    def __init__(self, packages):
        raw = self.raw = packages.get('content/assets.bin')
        check(raw[:4] == b'BDWB' and read('H', raw, 12)[0] == 64, 'Expected 13699633 assets')
        capacity, buckets, values, size, base = read('5Q',raw,16)
        self.text = {}
        for i,(key,mark) in enumerate(struct.iter_unpack('<II',memoryview(raw)[16+buckets:16+values])):
            if mark:
                off = 16 + base + read('I',raw,16+values+i*4)[0]
                self.text[key] = raw[off:raw.index(0,off)].decode()
        capacity, buckets, values = read('3Q',raw,56)
        self.records = {}
        for i,(key,mark) in enumerate(struct.iter_unpack('<QQ',memoryview(raw)[56+buckets:56+values])):
            if mark:
                value = read('I', raw, 56+values+4*i)[0]
                self.records[key] = ((value & 255)//4, value>>8)
        names = {}
        n, start = read('QQ',raw,80)
        for i in range(n):
            at = 80+start+i*32
            key,parent,ln,off = read('4Q',raw,at)
            names[key] = (parent,raw[at+16+off:at+16+off+ln-1].decode())
        self.paths, self.keys = {}, {}
        for key,(parent,name) in names.items():
            while parent in names:
                parent, folder = names[parent]
                name = folder + '/' + name
            self.paths[key] = name
            self.keys[name.lower()] = key
        count, offset = read('2Q',raw,96)
        self.tables = []
        for i in range(count):
            at = 16+offset+24*i
            magic,crc,length,off = read('IIQQ',raw,at)
            self.tables.append(at+off+16)
        check(len(self.tables)==10, 'Wrong build for ship visuals')
        self.types = Counter()

    def entry(self, key, section):
        db,index = self.records[key]
        check(db == section, self.paths[key])
        return self.tables[db]+index*(120,112,32,40)[db]

    def names(self,at,count):
        return [self.text[key] for key in read(str(count)+'I',self.raw,at)]

    def material(self,key):
        a = self.entry(key,0)
        n = read('I',self.raw,a)[0]
        ids, kinds = read('QQ',self.raw,a+16)
        tex = read('Q',self.raw,a+64)[0]
        out = {}
        for prop,flag in zip(self.names(a+ids,n),read(str(n)+'H',self.raw,a+kinds)):
            if flag&15==4:
                src = read('Q',self.raw,a+tex+8*(flag>>4))[0]
                if src:
                    out[prop] = self.paths[src]
        return out

    def visual(self, model):
        stem = model.rsplit('.',1)[0].lower()
        raw = self.raw
        a = self.entry(self.keys[stem+'.visual'],1)
        count,_,_,names,matrices,parents,geometry,under,above,ng,nl = read('7QBBHH',raw,a)
        pointnames = self.names(a+names,count)
        parent_ids = read(str(count)+'H',raw,a+parents)
        nodes = [(name,None if parent==65535 else pointnames[parent],read('16f',raw,a+matrices+i*64))
                 for i,(name,parent) in enumerate(zip(pointnames,parent_ids))]
        for suffix in ('.skel_ext','_ep.skel_ext'):
            if stem+suffix not in self.keys:
                continue
            addr = self.entry(self.keys[stem+suffix],2)
            _,num,ns,ps,ms = read('HH4x3Q',raw,addr)
            nodes.extend((name,parent,read('16f',raw,addr+ms+i*64))
                         for i,(name,parent) in enumerate(zip(self.names(addr+ns,num),self.names(addr+ps,num))))
        bound = read('3f4x3f',raw,a+64)
        render,lods = read('QQ',raw,a+96)
        groups = {}
        for i in range(ng):
            addr = a+render+i*40
            name,mat,vs,ix,mfm,skin,n,off = read('4IQBB6xQ',raw,addr)
            groups[name] = (self.text[name],self.text[mat],vs,ix,mfm,skin,self.names(addr+off,n))
        levels = []
        for i in range(nl):
            addr = a+lods+i*16
            extent,shadow,n,off = read('fHHQ',raw,addr)
            levels.append((extent,shadow,[groups[key] for key in read(str(n)+'I',raw,addr+off)]))
        return dict(nodes=nodes,bounds=bound,geometry=self.paths.get(geometry),levels=levels,under=under,above=above)


def unpack_sections(blob, at, count):
    sections = {}
    for i in range(count):
        addr = at+i*32
        length,n,off,ptr = read('4Q',blob,addr)
        name = blob[addr+8+off:addr+8+off+n-1].decode()
        sections[name] = blob[addr+ptr:addr+ptr+length]
        check(len(sections[name])==length, 'Truncated mesh section')
    return sections


class Geometry:
    def __init__(self, data, queue):
        nv,ni,vc,ic,cc,ac,vp,ip,vo,ioff,co,ao = read('6I6Q',data)
        self.extras = unpack_sections(data,co,cc)
        self.extras.update(unpack_sections(data,ao,ac))
        self.vertices = self.mapping(data, vp, vc)
        self.indices = self.mapping(data, ip, ic)
        self.vbuffers, self.ibuffers = [], []
        for i in range(nv):
            pos = vo+i*32
            offset,nlen,at,sz,stride,skin,bump = read('3QIHBB',data,pos)
            fmt = data[pos+8+at:pos+8+at+nlen-1].decode()
            check(fmt in ('set3/xyznuvtbpc','set3/xyznuvrpc','set3/xyznuviiiwwtbpc','set3/xyznuvpc',
                          'set3/xyznuviiiwwpc','set3/xyznuviiiwwr'), ('Unhandled vertex type',fmt,stride))
            queue.append((self.vbuffers,0,stride,data[pos+offset:pos+offset+sz]))
        for i in range(ni):
            pos = ioff+i*16
            offset,sz,stride = read('QI2xH',data,pos)
            check(stride in (2,4), 'Unsupported index size')
            queue.append((self.ibuffers,1,stride,data[pos+offset:pos+offset+sz]))

    @staticmethod
    def mapping(data, addr, count):
        result = {}
        for i in range(count):
            key,which,_,first,n = read('IHHII',data,addr+i*16)
            check(key not in result and n>0,'Duplicate or empty mesh')
            result[key] = which,first,n
        return result

    @staticmethod
    def decode(queue):
        if not queue:
            return
        check(hashlib.sha256(DECODER.read_bytes()).hexdigest()==DECODER_SHA,'Wrong meshoptimizer library')
        encoded = b''.join(struct.pack('<3I',kind,stride,len(src))+src for _,kind,stride,src in queue)
        raw = subprocess.check_output(['node',str(Path(__file__).with_name('ship_mesh_decode.js')),str(DECODER)],
                                      input=encoded,timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        at = 0
        for dest,kind,stride,src in queue:
            num = read('I',src,4)[0]
            buf = np.frombuffer(raw,offset=at,count=num*stride,dtype=np.uint8).reshape(num,stride)
            dest.append(buf if not kind else buf.view('<u%d'%stride).reshape(num))
            at += num*stride
        check(at==len(raw),'Unexpected decoded size')
        queue.clear()

    def arrays(self,vs,ix):
        iv,start,n = self.vertices[vs]
        ii,offset,ni = self.indices[ix]
        vertices = self.vbuffers[iv][start:start+n]
        indices = self.ibuffers[ii][offset:offset+ni]
        check(len(vertices)==n and len(indices)==ni and ni%3==0 and int(indices.max())<n,'Invalid index range')
        return vertices,indices


def index_buffer(indices,n,ranges=None):
    ranges=ranges or [(0,len(indices)//3,0,n)]
    ni=len(indices)
    fmt = b'list' if n<=65535 else b'list32'
    ip = struct.pack('<64sII',fmt,ni,len(ranges))+indices.astype('<u2' if n<=65535 else '<u4').tobytes()
    return ip+b''.join(struct.pack('<4I',*r) for r in ranges)


def static_mesh(vertices):
    # Drop the skin bytes for a baked pose, keeping the original wire width or tangent frame.
    check(vertices.shape[1] in (28,32,36),vertices.shape)
    return np.concatenate((vertices[:,:20],vertices[:,28:]),axis=1)


def skin_influences(vertices, bones):
    # Reverse-padded III and WW fields in set3. Indices are row offsets.
    check(vertices.shape[1] in (28,32,36) and bones, 'Invalid skin layout')
    offsets=vertices[:,[22,21,20]]
    weights=vertices[:,[26,25]].astype(np.int16)
    weights=np.column_stack((weights,255-weights.sum(axis=1)))
    # Quantising the two stored weights separately can leave a residual of
    # -1/255. Keep that third influence exactly as the client evaluates it.
    active=weights!=0
    check(weights.min()>=-1 and not np.any(offsets[active]%3)
          and offsets[active].max()<3*len(bones), 'Invalid skin influence')
    # The source may put the last bone in zero-weight slots. The shader
    # fetches those rows as well, before multiplying by the weights.
    return np.where(active,offsets//3,0),weights


def skin_batches(vertices,indices,bones):
    ids,weights=skin_influences(vertices,bones)
    if len(bones)<=SKIN_PALETTE_SIZE:
        raw=vertices[:,20:23]
        if raw.max()>=3*len(bones) or np.any(raw%3):
            vertices=vertices.copy()
            vertices[:,[22,21,20]]=ids*3
        yield vertices,indices,bones
        return
    # Keep every triangle whole. The same vertex can appear in two draws
    # with different palette slots, but its actual influences stay identical.
    triangles=indices.reshape(-1,3)
    batches=[]
    for face in triangles:
        used=set(ids[face][weights[face]!=0].tolist())
        for palette,faces in batches:
            if len(palette|used)<=SKIN_PALETTE_SIZE:
                break
        else:
            palette,faces=set(),[]
            batches.append((palette,faces))
        palette.update(used)
        faces.append(face)
    for palette,faces in batches:
        selected,local=np.unique(np.asarray(faces).ravel(),return_inverse=True)
        subset=vertices[selected].copy()
        ordered=sorted(palette)
        remap=np.zeros(len(bones),dtype='u1')
        remap[ordered]=np.arange(len(ordered))*3
        subset[:,[22,21,20]]=remap[ids[selected]]
        yield subset,local.ravel(),[bones[j] for j in ordered]


def wire_bind_pose(vertices,bones,pose):
    # PBS_wire in 1219756 has no skinning. Some carriers store rigging in
    # reflected local space. Apply the same bind transforms as the masts.
    check(vertices.shape[1]==32, 'Invalid skinned wire')
    matrices=np.asarray([pose[bone] for bone in bones])
    out=static_mesh(vertices)
    if np.allclose(matrices,np.eye(4),atol=0.0005):
        return out
    ids,weights=skin_influences(vertices,bones)
    transform=np.einsum('ij,ijkl->ikl',weights.astype('<f4')/255,matrices[ids])
    rotation=transform[:,:3,:3]
    check(np.allclose(rotation@rotation.transpose(0,2,1),np.eye(3),atol=0.001),
          'Expected rigid wire bind transforms')
    p=out[:,:12].view('<f4')
    p[:]=np.einsum('ij,ijk->ik',p,rotation)+transform[:,3,:3]
    normal=out[:,12:15].astype('<f4')-127
    out[:,12:15]=np.rint(np.einsum('ij,ijk->ik',normal,rotation)+127).clip(0,254)
    return out


def pack_direction(x):
    xyz = np.clip((x[:,:3].astype('<f4')-127.)/127.,-1.,1.)
    xyz = np.rint(xyz*(1023.,1023.,511.)).astype('<i4')
    return ((xyz[:,0]&2047)|((xyz[:,1]&2047)<<11)|((xyz[:,2]&1023)<<22)).astype('<u4')


def vertex_buffer(v,skin):
    count, stride = v.shape
    check((skin,stride) in ((0,24),(0,28),(1,36),(0,20),(1,28)),('Unexpected stride',stride,skin))
    wire = stride==24
    bumped = stride==28 and not skin or stride==36
    name = b'xyznuv' + (b'iiiww' if skin else b'') + (b'tb' if bumped else b'r' if wire else b'')
    layout = [('p','<f4',3)]
    if wire or not bumped and not skin:
        layout.append(('n','<f4',3))
    else:
        layout.append(('n','<u4'))
    layout.append(('uv','<f4',2))
    if wire:
        layout.append(('width','<f4'))
    if skin:
        layout.extend([('bones','u1',3),('weights','u1',2)])
    if bumped:
        layout.extend([('t','<u4'),('b','<u4')])
    out = np.empty(count,dtype=layout)
    out['p'] = v[:,:12].view('<f4')
    out['uv'] = v[:,16:20].view('<f2').astype('<f4')+.5
    if wire or not bumped and not skin:
        out['n'] = (v[:,12:15].astype('<f4')-127.)/127.
    else:
        out['n'] = pack_direction(v[:,12:16])
    if wire:
        out['width'] = v[:,20:24].view('<f4').ravel()
    if skin:
        out['bones'] = v[:,[22,21,20]]
        out['weights'] = v[:,[26,25]]
    if bumped:
        out['t'] = pack_direction(v[:,-8:-4])
        out['b'] = pack_direction(v[:,-4:])
    check(np.isfinite(out['p']).all() and np.isfinite(out['uv']).all(),'Non-finite model')
    return struct.pack('<64sI',name,count)+out.tobytes()


def primitive_file(sections):
    raw = bytearray(b'eN\xa1B')
    directory = bytearray()
    for name,payload in sections.items():
        key = name.encode('ascii')
        raw.extend(payload)
        raw.extend(bytes(-len(payload)%4))
        directory.extend(struct.pack('<I16xI',len(payload),len(key))+key+bytes(-len(key)%4))
    return bytes(raw+directory+struct.pack('<I',len(directory)))


def first_hull(ship):
    return next(entry['components'] for entry in ship['ShipUpgradeInfo'].values()
                if isinstance(entry,dict) and entry.get('ucType')=='_Hull')


def paths_for(ship):
    components = first_hull(ship)
    base = ship[components['hull'][0]]['model']
    result = [base] + [base[:-6]+'_'+suffix+'.model' for suffix in PARTS]
    for kind in MOUNT_FIELDS:
        for key in components.get(kind,()):
            for hp,unit in ship[key].items():
                if hp.startswith('HP_') and isinstance(unit,dict) and unit.get('model'):
                    result.append(unit['model'])
    return list(dict.fromkeys(result))


def target_model(path):
    name = PurePosixPath(path).name
    check(re.fullmatch(r'[a-zA-Z0-9_ .-]+\.model',name),name)
    if '/ship/' in path:
        check(path.startswith('content/gameplay/') and '..' not in path,path)
        return path
    return 'content/gameplay/xi/'+name


def target_texture(path):
    name = PurePosixPath(path).name
    check(re.fullmatch(r'[a-zA-Z0-9_ .-]+\.dds',name),name)
    return path if '/ship/' in path else 'content/gameplay/xi/textures/'+name


def dds_levels(blob):
    check(blob[:4]==b'DDS ', 'Invalid source texture')
    h,w,_,_,levels = read('5I',blob,12)
    fmt = blob[84:88]
    check(fmt in (b'DXT1',b'DXT5',b'DX10'),fmt)
    if fmt==b'DX10':
        check(read('I',blob,128)[0] in (98,99), 'Expected BC7')
    at = 148 if fmt==b'DX10' else 128
    for i in range(max(1,levels)):
        size = ((w+3)//4)*((h+3)//4)*(8 if fmt==b'DXT1' else 16)
        payload = blob[at:at+size]
        check(len(payload)==size,'Short mip')
        yield w,h,fmt,payload
        at += size
        w,h = max(1,w//2),max(1,h//2)
    check(at==len(blob),('Bad texture end',at,len(blob)))


def dds_header(w,h,fmt,mips):
    size = ((w+3)//4)*((h+3)//4)*(8 if fmt==b'DXT1' else 16)
    return struct.pack('<4s7I44xII4s20xI16x', b'DDS ',124,0xA1007,h,w,size,0,mips,
                       32,4,fmt,0x401008 if mips>1 else 0x1000)


def legacy_normal(w,h,fmt,payload):
    # The TL2 texture's blue channel stores a mask. PBS_ship reads a full
    # tangent-space XYZ vector. Recover its positive Z from the original XY.
    from PIL import Image
    rgb=Image.frombytes('RGBA',(w,h),payload,'bcn',{b'DXT1':1,b'DXT5':3,b'DX10':7}[fmt])
    pixels=np.array(rgb.convert('RGB'))
    xy=pixels[:,:,:2].astype('f4')/127.5-1.
    z=np.sqrt(np.maximum(0.,1.-np.sum(xy*xy,axis=2)))
    pixels[:,:,2]=np.rint((1.+z)*127.5).astype('u1')
    out=io.BytesIO()
    Image.fromarray(pixels).save(out,format='DDS',pixel_format='DXT1')
    return out.getvalue()[128:]


def dds_convert(pkg,src,max_size):
    from PIL import Image
    mips = {}
    for f in (src,src[:-1]+'0',src[:-1]+'1',src[:-1]+'2'):
        if f not in pkg:
            continue
        for w,h,fmt,payload in dds_levels(pkg.get(f)):
            if max(w,h)<=max_size:
                mips[w,h]=(fmt,payload)
    check(mips,'Empty DDS: '+src)
    width,height=max(mips)
    kind = mips[width,height][0]
    normal=src.lower().endswith(('_n.dds','_normal.dds'))
    if kind==b'DX10' or normal:
        kind=b'DXT1'
    result = bytearray(dds_header(width,height,kind,len(mips)))
    w,h = width,height
    for _ in range(len(mips)):
        fmt,raw=mips[w,h]
        if normal:
            raw=legacy_normal(w,h,fmt,raw)
            check(len(raw)==((w+3)//4)*((h+3)//4)*8,(src,w,h,len(raw)))
        elif fmt==b'DX10':
            image = Image.frombytes('RGBA',(w,h),raw,'bcn',7)
            out = io.BytesIO()
            image.convert('RGB').save(out,format='DDS',pixel_format='DXT1')
            raw = out.getvalue()[128:]
            check(len(raw)==((w+3)//4)*((h+3)//4)*8,(src,w,h,len(raw)))
        else:
            check(kind==fmt,src)
        result.extend(raw)
        w,h=max(1,w//2),max(1,h//2)
    return bytes(result)


def vec(values):
    return ' '.join('%.9g'%v for v in values)


def node_xml(root,nodes):
    elements = {None:root}
    todo = list(nodes)
    while todo:
        unresolved = []
        for name,parent,transform in todo:
            if parent not in elements:
                unresolved.append((name,parent,transform))
                continue
            check(name not in elements,('Duplicate node',name))
            node=elements[name]=ET.SubElement(elements[parent],'node')
            add(node,'identifier',name)
            matrix = ET.SubElement(node,'transform')
            for i in range(4):
                add(matrix,'row'+str(i),vec(transform[4*i:4*i+3]))
        check(len(unresolved)<len(todo),('Missing parent',unresolved[:1]))
        todo = unresolved


def model_xml(path,extent,next_path=None):
    root=ET.Element('root')
    add(root,'nodefullVisual',path)
    add(root,'extent',extent)
    if next_path:
        add(root,'parent',next_path)
    return xml(root)


def make_visual(nodes,bounds):
    root=ET.Element('root')
    node_xml(root,nodes)
    bb=ET.SubElement(root,'boundingBox')
    add(bb,'min',vec(bounds[:3]))
    add(bb,'max',vec(bounds[3:]))
    return root


# Launchpad enumerates every plane in the fitted RTS squadrons, including
# additional aircraft granted by a commander. The newer deck has only 14-16
# poses. Lay out two rows at the original deck height inside its endpoints.
# Key: (total spots, rear Z, row spacing, port X, starboard X).
RTS_PARKING={
    'PASA111':(40,-9.6,.70,-.49,.46),
    'PBSA111':(40,-7.7,.66,-.58,.30),
    'PJSA111':(32,-8.9,.87,-.50,.46),
}


def deck_poses(original,code):
    n,z,dz,left,right=RTS_PARKING[code]
    result=[]
    for i in range(n):
        t=list(IDENTITY)
        t[12:15]=[left if i%2 else right, original[13], z+dz*(i//2)+(.17 if i%2 else 0.)]
        result.append(('HP_Deck_%02d'%i,'Scene Root',tuple(t)))
    return result


def split_nodes(nodes,section):
    # 1219756 mounts effects, flags and turrets on a separate *_ports hierarchy.
    base = [('Scene Root',None,IDENTITY),(section+'_ports','Scene Root',IDENTITY)]
    plain = []
    for name,parent,transform in nodes:
        # EP_WakeTrace is already at the modern model's bow. The 1219756
        # effect applies its own offset from the ship origin (as on Henri IV).
        # Retain the separate screw trails at their actual stern positions.
        if name in ('EP_WakeTrace','HP_NoseWave_Speed'):
            continue
        if name.startswith('EP_'):
            if re.match('EP_Fire_[1-4]$',name):
                name = name.replace('EP_Fire_', 'HP_Fire_Burn_')
            elif name.startswith('EP_WakeTrace_screw_'):
                name=name.replace('EP_WakeTrace_screw_','HP_Sub_screw_')
            # Preserve the exact suffix (including the two spellings of Beam)
            # and original port transform. The XI controller resolves them by name.
            elif re.fullmatch(r'EP_Rage_[Bb]eam_[1-9][0-9]*',name):
                name = 'HP_' + name[3:]
            elif name.startswith('EP_Smoke_'):
                name = name.replace('EP_', 'HP_')
            else:
                continue
        if name.startswith('HP_'):
            check(parent in (section,'Scene Root'),(name,parent))
            base.append((name,section+'_ports',transform))
        elif not name.startswith(('MP_', 'SP_')):
            plain.append((name,parent,transform))
    if section=='MidFront':
        base.append(('HP_NoseWave_Speed',section+'_ports',IDENTITY))
    return plain,base


# The client uses the bottom 16 bits to look up a fixed material string.
# Match each missing class to its original UI group. Use a fresh ordinal
# within that class, preserving every individual plate, including zeroes.
XI_CLASSES = {
    **{i:97 for i in range(134,140)}, **{i:98 for i in range(174,180)},
    **{i:99 for i in range(214,220)},
    154:55,155:55,156:56,157:56,158:58,159:58,
    162:86,163:86,164:87,165:87,169:49,198:57,199:57,
    200:86,203:49,204:94,205:96,206:89,207:90,209:61,236:86,
    242:61,243:67,244:64,245:66,248:59,251:65,253:67,
}


def remap_armor(raw,plates):
    pos=32
    slots=[]
    for _ in range(read('I',raw,28)[0]):
        material,count=read('I24xI',raw,pos)
        slots.append((pos,material))
        pos+=32+count*16
    check(pos==len(raw),'Invalid armor record boundary')
    keys={int(v) for v in plates}|{v for _,v in slots}
    high=defaultdict(int)
    for key in keys:
        cls=key&65535
        high[cls]=max(high[cls],key>>16)
    remap={}
    for key in sorted(keys):
        if key&65535<=110:
            continue
        cls=XI_CLASSES[key&65535]
        high[cls]+=1
        value=high[cls]<<16|cls
        check(value<2**31 and value not in keys,('Bad legacy plate',value))
        remap[str(key)]=value
    check(len(set(remap.values()))==len(remap),'Duplicate legacy plate')
    output=bytearray(raw)
    for pos,key in slots:
        if str(key) in remap:
            struct.pack_into('<I',output,pos,remap[str(key)])
    return bytes(output),remap


def prop_key(node):
    return re.sub(r'\.\d+$','',node.split('_INDEX_')[0][3:]).lower()


def bind_matrices(nodes):
    tree={name:(parent,np.asarray(transform,dtype='<f4').reshape(4,4)) for name,parent,transform in nodes}
    result={None:np.eye(4,dtype='<f4')}
    def matrix(name):
        if name not in result:
            parent,local=tree[name]
            result[name]=local@matrix(parent)
        return result[name]
    for name in tree:
        matrix(name)
    return result


def bake_vertices(vertices,tf):
    v=vertices.copy()
    r=tf[:3,:3]
    p=v[:,:12].view('<f4')
    p[:]=p@r+tf[3,:3]
    # Preserve unit directions even for the scaled and non-uniformly scaled deck props.
    normal=np.linalg.inv(r).T
    for at in ((12,20,24) if v.shape[1]==28 else (12,)):
        a=v[:,at:at+3]
        d=(a.astype('<f4')-127.)@(normal if at==12 else r)
        d/=np.maximum(1.e-8,np.linalg.norm(d,axis=1)[:,None])
        a[:]=np.rint(d*127+127).clip(0,254).astype('u1')
    if v.shape[1]==24:
        v[:,20:24].view('<f4')[:]*=np.linalg.norm(r[0])
    return v


class DeckDetails:
    """Batch repeated local MP_ decorations by material and bake the bind pose.

    The old renderer would otherwise need thousands of individual models per
    fleet. Farther LODs include only props visible at that distance in the
    source client's LOD hierarchy.
    """
    def __init__(self,pk,assets,ships):
        wanted=set()
        for ship in ships:
            for path in paths_for(ship)[1:5]:
                wanted.update(prop_key(n) for n,_,_ in assets.visual(path)['nodes'] if n.startswith('MP_'))
        sources={PurePosixPath(path).stem.lower():path for path in assets.paths.values()
                 if '/misc/' in path and path.endswith('.model') and '/lods/' not in path}
        check(not wanted.difference(sources),sorted(wanted.difference(sources)))
        names=sorted(wanted)
        self.library={}
        for i in range(0,len(names),48):
            queue=[]
            for name in names[i:i+48]:
                visual=assets.visual(sources[name])
                geo=Geometry(pk.get(visual['geometry']),queue)
                self.library[name]=(visual['levels'],geo,bind_matrices(visual['nodes']))
            Geometry.decode(queue)

    def groups(self,nodes,level):
        transforms=bind_matrices([row for row in nodes if not row[0].startswith(('MP_','SP_','EP_'))])
        batches={}
        distance=(0,12,29,60)[min(3,level)]
        for n,parent,local in nodes:
            if not n.startswith('MP_'):
                continue
            levels,geo,pose=self.library[prop_key(n)]
            groups=next((rows for extent,shadow,rows in levels if extent>=distance),())
            if not groups:
                continue
            tf=np.asarray(local,dtype='<f4').reshape(4,4)@transforms[parent]
            for shape,mat,vs,ix,mfm,skin,bones in groups:
                vertices,indices=geo.arrays(vs,ix)
                if skin:
                    vertices=static_mesh(vertices)
                local_tf=tf if skin else pose[bones[0]]@tf
                v=bake_vertices(vertices,local_tf)
                key=mat.removesuffix('_skinned'),mfm,v.shape[1]
                batch=batches.setdefault(key,[[],[],0])
                batch[0].append(v)
                batch[1].append(indices.astype('<u4')+batch[2])
                batch[2]+=len(v)
        # One render set per vertex format, with a range for each material.
        # The old client limits the whole visual (including the ship) to 24.
        for stride in sorted({key[2] for key in batches}):
            verts,indices,ranges,materials=[],[],[],[]
            start=base=0
            for (mat,mfm,layout),(v,ix,n) in batches.items():
                if layout!=stride:
                    continue
                verts.extend(v)
                subset=np.concatenate(ix)+base
                indices.append(subset)
                ranges.append((start,len(subset)//3,base,n))
                materials.append((mat,mfm))
                start+=len(subset)
                base+=n
            yield ('DeckDetails_%02d'%stride,materials,vertex_buffer(np.concatenate(verts),False),
                   index_buffer(np.concatenate(indices),base,ranges))


class Builder:
    def __init__(self, packages, assets, dest):
        self.pk=packages
        self.assets=assets
        self.dest=dest
        self.textures={}
        self.models={}
        self.materials={}
        self.report={}
        self.files={}
        self.missing=Counter()
        self.plates={}
        self.carrier_sections={}

    def emit(self,name,payload):
        check(name.startswith(('content/gameplay/', 'gui/')) and '..' not in name,name)
        check(len(str((self.dest/name).absolute()))<244,name)
        write(self.dest/name,payload)
        self.files[name]=hashlib.sha256(payload).hexdigest()

    def tex(self,src):
        if src not in self.pk:
            check(src.startswith('content/gameplay/common/textures/'),src)
            return src
        target=target_texture(src)
        if target.lower() in self.textures:
            check(self.textures[target.lower()].lower()==src.lower(),(target,src,self.textures[target.lower()]))
            return target
        self.textures[target.lower()]=src
        cap = 2048 if '/ship/' in src and not src.lower().endswith(('_n.dds','_ao.dds')) else 1024
        self.emit(target,dds_convert(self.pk,src,cap))
        return target

    def material(self,key,name,skin):
        identifier=name.removeprefix('TL2_')
        wire='SHIPWIRE' in name
        common='SHIPGLASS' in name
        if common:
            return identifier,'content/gameplay/common/textures/transparent_glass_alpha.mfm'
        shader = 'PBS_wire' if wire else 'grid_alpha' if name.startswith('GRID') else 'PBS_ship'
        if skin and not wire:
            shader+='_skinned'
        matpath='content/gameplay/xi/m/%016x_%s.mfm'%(key,shader)
        if matpath not in self.materials:
            tex=self.assets.material(key)
            node=ET.Element('root')
            add(node,'fx','shaders/std_effects/'+shader+'.fx')
            for prop,src in sorted(tex.items()):
                if prop=='detailMap' or wire and prop in ('ambientOcclusionMap','normalMap'):
                    continue
                add(add(node,'property',prop),'Texture',self.tex(src))
            self.emit(matpath,xml(node))
            self.materials[matpath]=tex
        return identifier,matpath

    def register(self,path,visual,geometry):
        target=target_model(path)
        base=target[:-6]
        check(target.lower() not in self.models,target)
        self.models[target.lower()]=path
        bounds=visual['bounds']
        levels=visual['levels']
        nodes=visual['nodes']
        check(levels and nodes and len(bounds)==6,path)
        name=PurePosixPath(base).name
        detail_count=0
        section=name.split('_')[-1]
        if '/ship/' in path and section in PARTS:
            if path in self.carrier_sections:
                code=self.carrier_sections[path]
                first=next((tf for n,par,tf in nodes if n=='HP_Deck_00'),None)
                nodes=[row for row in nodes if not row[0].startswith('HP_Deck_')]
                if first:
                    nodes+=deck_poses(first,code)
            detail_count=sum(n.startswith('MP_') for n,_,_ in nodes)
            nodes,ports=split_nodes(nodes,section)
            self.emit(base+'_ports.model',model_xml(base+'_ports',1000))
            self.emit(base+'_ports.visual',xml(make_visual(ports,bounds)))
        else:
            nodes=[n for n in nodes if not n[0].startswith(('MP_','SP_','EP_'))]
        record=self.report[target]=dict(source=path,bounds=bounds,levels=[],nodes=len(nodes),deckDetails=detail_count)
        if path[:-6]+'.splash' in self.pk:
            self.emit(base+'.splash',self.pk.get(path[:-6]+'.splash'))
        paths=[base]+[base.rsplit('/',1)[0]+'/lods/'+name+'_lod%d'%i for i in range(1,len(levels))]
        wire_pose=None
        for i,(extent,shadow,groups) in enumerate(levels):
            level=paths[i]
            root=make_visual(nodes,bounds)
            sections={}
            if i==0:
                for k,raw in geometry.extras.items():
                    if k.endswith('.armor'):
                        raw,remap=remap_armor(raw,self.plates.get(path,{}))
                        if remap:
                            check(path in self.plates and 'materialMap' not in record,path)
                            record['materialMap']=remap
                        sections[k]=raw
                        record['armorSha256']=hashlib.sha256(raw).hexdigest()
                    elif k=='default':
                        sections['default.cmodl']=raw
                    else:
                        self.missing[k]+=1
            triangles=0
            def append_mesh(shape,materials,skin,bones,vb,ib):
                check(shape+'.vertices' not in sections,shape)
                sections[shape+'.vertices']=vb
                sections[shape+'.indices']=ib
                rs=ET.SubElement(root,'renderSet')
                add(rs,'treatAsWorldSpaceObject',str(bool(skin)).lower())
                for bone in bones:
                    check(any(n[0]==bone for n in nodes),bone)
                    add(rs,'node',bone)
                geo=ET.SubElement(rs,'geometry')
                add(geo,'vertices',shape+'.vertices')
                add(geo,'primitive',shape+'.indices')
                for idx,(mat,mfm) in enumerate(materials):
                    identifier,mf=self.material(mfm,mat,skin)
                    group=add(geo,'primitiveGroup',idx)
                    material=ET.SubElement(group,'material')
                    add(material,'identifier',identifier+('_%d'%idx if len(materials)>1 else ''))
                    add(material,'mfm',mf)
                return read('I',ib,64)[0]//3
            for shape,mat,vs,ix,mfm,skin,bones in groups:
                vertices,indices=geometry.arrays(vs,ix)
                if skin and 'SHIPWIRE' in mat:
                    if wire_pose is None:
                        wire_pose=bind_matrices(nodes)
                    vertices=wire_bind_pose(vertices,bones,wire_pose)
                    skin,bones=0,['Scene Root']
                elif not skin and vertices.shape[1]==32:
                    vertices=static_mesh(vertices)
                batches=skin_batches(vertices,indices,bones) if skin else [(vertices,indices,bones)]
                for j,(v,t,bindings) in enumerate(batches):
                    check(not skin or 0<len(bindings)<=SKIN_PALETTE_SIZE,('Skin palette limit',shape))
                    part=shape if not j else shape+'_palette%d'%j
                    triangles+=append_mesh(part,[(mat,mfm)],skin,bindings,
                                           vertex_buffer(v,skin),index_buffer(t,len(v)))
            if detail_count:
                for shape,materials,vb,ib in self.details.groups(visual['nodes'],i):
                    triangles+=append_mesh(shape,materials,0,['Scene Root'],vb,ib)
            check(len(root.findall('renderSet'))<=24,level)
            self.emit(level+'.model',model_xml(level,extent,paths[i+1] if i+1<len(paths) else None))
            self.emit(level+'.visual',xml(root))
            if sections:
                self.emit(level+'.primitives',primitive_file(sections))
            record['levels'].append([extent,triangles])

    def build(self,paths):
        missing=[path for path in dict.fromkeys(paths) if target_model(path).lower() not in self.models]
        for pos in range(0,len(missing),20):
            queue,rows=[],[]
            for path in missing[pos:pos+20]:
                v=self.assets.visual(path)
                rows.append((path,v,Geometry(self.pk.get(v['geometry']),queue)))
            Geometry.decode(queue)
            for row in rows:
                self.register(*row)


def build_models(out,codes=None):
    pk=Packages()
    assets=Assets(pk)
    builder=Builder(pk,assets,out)
    source=json.loads((CACHE/'selected.json').read_bytes())
    ships=sorted([v for v in source.values() if v.get('group')=='superShip' and (not codes or v['index'] in codes)],
                 key=lambda x:x['index'])
    check(ships and (not codes or len(ships)==len(codes)),'Ship selection')
    if any(s['A_Hull']['effects'].get('rageMode') for s in ships):
        from supership_effects import command_art
        for name,raw in command_art().items():
            builder.emit(name,raw)
    builder.details=DeckDetails(pk,assets,ships)
    for x in ships:
        paths=paths_for(x)
        print(x['index'],x['name'],len(paths),flush=True)
        builder.plates[paths[0]]=x[first_hull(x)['hull'][0]]['armor']
        if x['index'] in RTS_PARKING:
            builder.carrier_sections.update((path,x['index']) for path in paths[1:5])
        builder.build(paths)
    print(len(builder.report),'models',len(builder.textures),'textures',builder.missing,flush=True)
    return dict(models=builder.report,files=builder.files,skipped=builder.missing)


if __name__=='__main__':
    import argparse
    cli=argparse.ArgumentParser()
    cli.add_argument('codes',nargs='*')
    cli.add_argument('--out',type=Path,default=CACHE/'resources')
    args=cli.parse_args()
    report=build_models(args.out,args.codes)
    write(args.out.parent/'assets-report.json',json.dumps(report,indent=2,sort_keys=True).encode())

