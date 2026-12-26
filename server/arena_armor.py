"""Original 1219756 CM_*.armor triangle sections, read as data (Python 2)."""
import math
import struct
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(ROOT,'data','armor-materials.json'),'rb') as stream:
    MATERIALS = json.load(stream)
_meshes = {}
# Adjacent mesh faces can be offset by a few microunits (0.3 mm here).
FACE_GAP = 1.e-5
MAYA_DEEP_DIVE = math.sin(math.radians(18.))
# Native Hull defaults and ShipParamsBuilder's protection-zone ratio.
DEFAULT_FLOOD_CHANCE = .333
TORPEDO_BELT = frozenset(('Bulge','Cit_Bulge','Cit_Belt','Cit_Side','MidBelt','LowerBelt'))
HULL_DECKS = frozenset(('ForeDeck','UpperDeck','MainDeck','Deck','Cas_Deck','Bow_Deck','St_Deck','Cit_Deck','OCit_Deck'))


def _zone(hit,parts):
    """Map a game material to an HP location, never infer a citadel by text alone."""
    name = hit['name']
    if name=='Bulge':
        return None
    part = name.split('_',1)[0]
    if name=='Cit_Barbette':
        part = 'Cas'
    if part=='SSCasemate':
        part = 'SSC'
    if parts is None:
        return part if part in ('Cit','Bow','St','SS','Cas','SSC','OCit') else 'Cas'
    if part in parts:
        return part
    if part in ('Cit','OCit','Cas','SSC'):
        return 'Cas' if 'Cas' in parts else 'SSC' if 'SSC' in parts else 'Hull'
    # Internal common surfaces (Deck, Bottom, ArtBottom, etc.) do not
    # establish that the shell has left a surrounding compartment.
    return 'Hull'


def _inside(boxes,point):
    x,y,z = point
    return any(b[0]<=x<=b[3] and b[1]<=y<=b[4] and b[2]<=z<=b[5] for b in boxes)


def _location(plate,at):
    if 'local' in plate:
        return tuple(x+v*(at-plate['at']) for x,v in zip(plate['local'],plate['axis']))


def _compartment(parts,entered,point,following):
    """Require a pierced entry. Prefer the actual enclosing pair of mesh faces.

    A named box may fill gaps in an open interior, but cannot admit a shell
    across a shield, across an intact plate, or after a confirmed exit.
    """
    for name in reversed(entered):
        if name=='Hull':
            continue
        # A later re-entry starts a separate interval. Its eventual exit
        # cannot close the current interval across an intervening gap.
        boundary = next((hit for hit in following if _zone(hit,parts)==name),None)
        if boundary is not None:
            if not boundary.get('entering',False):
                return name
            if parts:
                continue
        if parts and point and _inside(parts[name]['boxes'],point):
            return name
        if not parts and following:
            return name
    if parts and point and entered:
        # Unnamed panels between two living sections can belong to a bow,
        # stern or superstructure. A box by itself can never award a citadel.
        for name in ('Bow','St','SS','SSC','Cas','OCit'):
            if name in parts and _inside(parts[name]['boxes'],point):
                return name
    return None


def _shares(parts,section):
    """Original damage routing, including locations with no parent hull."""
    if not parts:
        return [(section,1. if section=='Cit' else .33)]
    row = parts[section]
    result = [(section,row['coeff'])]
    parent = row['parent']
    if parent:
        result.append((parent,parts[parent]['coeff']*row['transmit']))
    return result


def commit_damage(result,remaining):
    """Spend independent location pools only on the selected impact."""
    shares = result.pop('_shares',())
    if shares:
        total = 0.
        for part,hp,amount in shares:
            left = remaining.get(part,hp)
            spent = min(left,amount)
            remaining[part] = left-spent
            total += spent
        result['damage'] = int(total+1.e-7)
    return result['damage']


def _face_order(hit):
    """At a shared boundary leave the previous space before entering another.

    On a combined entry the exterior label precedes the interior label. An
    ulp in the triangle intersection must not choose the final compartment.
    """
    name = hit['name']
    inner = 0 if name=='Bulge' else 2 if name.startswith('Cit_') and name!='Cit_Barbette' else 1
    inward = hit.get('entering',True)
    return inward,inner if inward else -inner,hit['material']


def _ordered_layers(crossings):
    plates = [hit for hit in crossings if hit['plate']>0.]
    index = 0
    while index+1<len(plates):
        end = index+1
        while end<len(plates) and abs(plates[end]['at']-plates[index]['at'])<1.e-8:
            end += 1
        if end>index+1:
            at = plates[index]['at']
            plates[index:end] = [dict(hit,at=at) for hit in sorted(plates[index:end],key=_face_order)]
        index = end
    return plates


def _ap_stop_section(crossings,stop,parts,entered):
    """Credit a stopped, unarmed AP shell only inside a pierced HP location."""
    # Generic panels (including rudders and gun mounts) also map to Hull.
    # Neither those nor a barbette prove entry into a damage compartment.
    active = set(entered)
    active.discard('Hull')
    in_citadel = False
    # Keep zero-thickness exits here. They close a section without adding
    # resistance. At the stop itself the shell is still on the near side.
    for face in reversed(crossings):
        if face['at']>=stop['at']-FACE_GAP:
            continue
        zone = _zone(face,parts)
        if zone not in active:
            continue
        if face['plate']<=0. and face.get('entering'):
            continue
        # Only the current interval counts, never a previous visit.
        active.remove(zone)
        if (not face.get('entering') or face['name']=='Cit_Barbette'
                or not face['name'].startswith(('Cas_','SSC_','SSCasemate','SS_','Bow_','St_','OCit_','Cit_'))):
            continue
        if zone!='Cit':
            return zone
        in_citadel = True
    # An unarmed shell inside an exposed citadel gets ordinary damage only.
    if in_citadel:
        if not parts or 'Cas' in parts:
            return 'Cas'
        return 'SSC' if 'SSC' in parts else 'Hull'


def shell_result(shell,crossings,speed,roll=.5,bomb=False,sections=None,factor=1.):
    """Resolve one game contact without mutating a target or its shared model.

    Only the fitted plate mesh can admit an impact. The local offline model
    retains the existing approximation for AP resistance and path length.
    """
    plates = _ordered_layers(crossings)
    if not plates:
        return dict(kind='miss',damage=0)
    parts = sections['parts'] if sections else None
    alpha = shell.get('alphaDamage',0.)*factor
    first = plates[0]
    ap_limit = 0.
    if sections and not bomb and shell['ammoType'] in ('AP','CS') and shell['bulletDiametr']>=.28:
        ap_limit = sections['apLimit']

    def outcome(kind,hit,section=None,point=None):
        result = dict(kind=kind,damage=0,section=section,material=hit['material'],
                      plate=hit['plate'],angle=hit['angle'],surface=first['name'],layer=hit['name'])
        if 'local' in first:
            result['entry'] = tuple(round(v,5) for v in first['local'])
        if point:
            result['terminal'] = tuple(round(v,5) for v in point)
        if kind=='overpenetration':
            result.update(damage=int(alpha*.1+1.e-7),heal=1.)
        elif kind in ('penetration','citadel') and section:
            shares = _shares(parts,section)
            coeff = sum(weight for name,weight in shares)
            scale = min(1.,ap_limit/coeff) if ap_limit and coeff>0. else 1.
            result['damage'] = int(alpha*coeff*scale+1.e-7)
            if parts:
                result['heal'] = parts[section]['heal']
                if kind!='citadel':
                    result['_shares'] = [(name,parts[name]['hp'],alpha*weight*scale) for name,weight in shares]
        return result

    def explode(hit,section,point=None):
        return outcome('citadel' if section=='Cit' else 'penetration',hit,section,point)

    if shell['ammoType']=='CS':
        # Semi-armor-piercing shells: fixed penetration at the first
        # plate, with the projectile's own ricochet angles and no AP fuse.
        angle = first['angle']
        low,high = shell['bulletRicochetAt'],shell['bulletAlwaysRicochetAt']
        if shell['bulletDiametr']*1000. <= 14.3*first['plate'] and (
                angle>=high or (angle>low and roll<(angle-low)/max(1.e-6,high-low))):
            return outcome('ricochet',first)
        zone = _zone(first,parts)
        if zone is None or first['plate']>shell['alphaPiercingCS']:
            return outcome('shatter',first)
        if zone=='Cit' and not first.get('entering',True):
            zone = 'Cas' if not parts or 'Cas' in parts else 'Hull'
        return explode(first,zone,first.get('local'))

    if shell['ammoType']=='HE':
        zone = _zone(first,parts)
        # The modern HE value is inclusive. Legacy shells keep the 0.7.12 rule.
        penetration = shell.get('alphaPiercingHE',0.)
        if zone is None or penetration < first['plate'] or (
                penetration == first['plate'] and not shell.get('inclusiveHE')):
            return outcome('shatter',first)
        # The entire damage location must be exposed at the first contact.
        # Never follow HE through a screen into a second compartment.
        if zone=='Cit' and (parts is None or not first.get('entering',True)):
            zone = 'Cas' if parts is None or 'Cas' in parts else 'Hull'
        return explode(first,zone,first.get('local'))

    caliber = shell['bulletDiametr']*1000.
    penetration = 1e-7*shell['bulletKrupp']*(shell['bulletMass']*speed*speed)**.69*shell['bulletDiametr']**-1.07
    fuse_at = None
    entered = []
    crossed_hull = entered_deck = False
    threshold = shell.get('bulletDetonatorThreshold',float('inf'))

    def terminal(index,at,stop=False):
        location = _location(first,at)
        zone = _compartment(parts,entered,location,plates[index:])
        if zone is None and stop and entered:
            # The inner boundary stopped it before the next space.
            zone = entered[-1]
        if zone is not None:
            return explode(plates[index] if stop else plates[index-1],zone,location)
        return outcome('overpenetration' if crossed_hull else 'shatter',plates[max(0,index-1)])

    def stopped(index,kind,arm_bomb=False):
        hit = plates[index]
        if entered and (fuse_at is not None or arm_bomb):
            return terminal(index,hit['at'],True)
        if entered and not bomb and shell['ammoType']=='AP':
            zone = _ap_stop_section(crossings,hit,parts,entered)
            if zone is not None:
                return outcome('penetration',hit,zone,_location(first,hit['at']))
        return outcome(kind,hit)

    for index,hit in enumerate(plates):
        if fuse_at is not None and hit['at']>=fuse_at:
            return terminal(index,fuse_at)
        angle,plate = hit['angle'],hit['plate']
        overmatch = caliber>14.3*plate
        if not overmatch:
            low,high = shell['bulletRicochetAt'],shell['bulletAlwaysRicochetAt']
            # Tachibana's 91-degree start disables ricochet even though
            # the legacy guaranteed-angle field is still 60 degrees.
            ricochet = angle>=low and (angle>=high or roll<(angle-low)/max(1e-6,high-low))
            if ricochet:
                return stopped(index,'ricochet')
        effective = plate/max(.001,math.cos(math.radians(max(0.,angle-shell.get('bulletCapNormalizeMaxAngle',0.)))))
        if effective>penetration:
            return stopped(index,'shatter',bomb and entered_deck and effective>=threshold)
        penetration -= effective
        if bomb and hit['name'] in HULL_DECKS:
            entered_deck = True
        if effective>=threshold and fuse_at is None:
            from arena_ballistics import METRES_PER_UNIT
            fuse_at = hit['at']+speed*shell.get('bulletDetonator',0.)/METRES_PER_UNIT
        zone = _zone(hit,parts)
        if zone is not None:
            crossed_hull = True
            if zone!='Hull' or not entered:
                if zone in entered:
                    entered.remove(zone)
                if hit.get('entering',True):
                    entered.append(zone)
                    # Only after a real inward penetration of the citadel.
                    if zone=='Cit' and fuse_at is not None and shell.get('citadelDelayMetres'):
                        fuse_at=min(fuse_at,hit['at']+shell['citadelDelayMetres']/METRES_PER_UNIT)
    if fuse_at is not None:
        return terminal(len(plates),fuse_at)
    return outcome('overpenetration' if crossed_hull else 'shatter',plates[-1])


def sub(a,b):
    return tuple(x-y for x,y in zip(a,b))


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def cross(a,b):
    return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])


def box_ray(bounds,start,vector,limit):
    near,far = 0.,limit
    for axis in xrange(3):
        low,high = bounds[axis],bounds[axis+3]
        if abs(vector[axis])<1e-12:
            if not low-1e-6<=start[axis]<=high+1e-6:
                return False
            continue
        a,b = (low-start[axis])/vector[axis],(high-start[axis])/vector[axis]
        near,far = max(near,min(a,b)),min(far,max(a,b))
        if near>far+1e-6:
            return False
    return True


def _face_tree(faces):
    """Index armor triangles within a material section by their local bounds."""
    if len(faces)<=12:
        return None
    entries = []
    for order,(a,ab,ac,normal) in enumerate(faces):
        b = tuple(a[i]+ab[i] for i in xrange(3))
        c = tuple(a[i]+ac[i] for i in xrange(3))
        low = tuple(min(a[i],b[i],c[i]) for i in xrange(3))
        high = tuple(max(a[i],b[i],c[i]) for i in xrange(3))
        center = tuple((low[i]+high[i])*.5 for i in xrange(3))
        entries.append((low,high,center,order,a,ab,ac,normal))

    def node(items):
        low = tuple(min(item[0][i] for item in items) for i in xrange(3))
        high = tuple(max(item[1][i] for item in items) for i in xrange(3))
        # Match the edge tolerance of the triangle test at subdivision planes.
        margin = tuple(2e-6+(high[i]-low[i])*1e-6 for i in xrange(3))
        bounds = tuple(low[i]-margin[i] for i in xrange(3))+tuple(high[i]+margin[i] for i in xrange(3))
        if len(items)<=12:
            return bounds,[item[3:] for item in items],None,None
        axis = max(xrange(3),key=lambda i:high[i]-low[i])
        mid = len(items)//2
        items.sort(key=lambda item:item[2][axis])
        return bounds,None,node(items[:mid]),node(items[mid:])

    return node(entries)


class ArmorMesh(object):
    def __init__(self,data,materials=None,axes=None):
        if len(data)<32 or struct.unpack_from('<I',data)[0]!=0x80000001:
            raise ValueError('Unsupported 1219756 armor header')
        self.bounds = struct.unpack_from('<6f',data,4)
        if axes:
            from import_armor import transform, transform_box
            self.bounds = transform_box(self.bounds, axes)
        count = struct.unpack_from('<I',data,28)[0]
        if not 0<=count<10000:
            raise ValueError('Invalid armor section count')
        if materials is not None and len(materials)!=count:
            raise ValueError('Invalid armor translation')
        self.parts,self.triangles = [],0
        self._face_trees = []
        offset = 32
        for index in xrange(count):
            if offset+32>len(data):
                raise ValueError('Truncated armor section')
            material = struct.unpack_from('<I',data,offset)[0]
            if materials is not None:
                material = materials[index]
            bounds = struct.unpack_from('<6f',data,offset+4)
            if axes:
                bounds = transform_box(bounds, axes)
            vertices = struct.unpack_from('<I',data,offset+28)[0]
            offset += 32
            if vertices%3 or vertices>1000000 or offset+vertices*16>len(data):
                raise ValueError('Invalid armor triangle count')
            faces = []
            for vertex in xrange(0,vertices,3):
                a,b,c = [struct.unpack_from('<3f',data,offset+(vertex+n)*16) for n in xrange(3)]
                if axes:
                    a,b,c = (transform(p, axes) for p in (a,b,c))
                ab,ac = sub(b,a),sub(c,a)
                normal = cross(ab,ac)
                length = math.sqrt(dot(normal,normal))
                if length>1e-10:
                    faces.append((a,ab,ac,tuple(x/length for x in normal)))
            offset += vertices*16
            self.parts.append((material,bounds,faces))
            self._face_trees.append(_face_tree(faces))
            self.triangles += vertices//3
        if offset!=len(data):
            raise ValueError('Trailing armor bytes: %d'%(len(data)-offset))

    def trace(self,start,vector,limit=float('inf')):
        """All material crossings, including internal citadel and zero plates.

        The parameter is in units of the supplied vector, which need not be
        normalized. Edge hits shared by adjacent triangles count once.
        """
        if not box_ray(self.bounds,start,vector,limit):
            return []
        result = []
        x,y,z = start
        dx,dy,dz = vector
        for part,(material,bounds,faces) in enumerate(self.parts):
            if not box_ray(bounds,start,vector,limit):
                continue
            tree = self._face_trees[part]
            groups = []
            if tree is None:
                groups.append(((i,)+face for i,face in enumerate(faces)))
            else:
                pending = [tree]
                while pending:
                    node_bounds,items,left,right = pending.pop()
                    if box_ray(node_bounds,start,vector,limit):
                        if items is not None:
                            groups.append(items)
                        else:
                            pending.extend((right,left))
            for items in groups:
                for order,a,ab,ac,normal in items:
                    ax,ay,az = a
                    bx,by,bz = ab
                    cx,cy,cz = ac
                    hx,hy,hz = dy*cz-dz*cy,dz*cx-dx*cz,dx*cy-dy*cx
                    determinant = bx*hx+by*hy+bz*hz
                    if abs(determinant)<1e-10:
                        continue
                    inverse = 1./determinant
                    sx,sy,sz = x-ax,y-ay,z-az
                    u = inverse*(sx*hx+sy*hy+sz*hz)
                    if u < -1e-7 or u>1.+1e-7:
                        continue
                    qx,qy,qz = sy*bz-sz*by,sz*bx-sx*bz,sx*by-sy*bx
                    v = inverse*(dx*qx+dy*qy+dz*qz)
                    if v < -1e-7 or u+v>1.+1e-7:
                        continue
                    at = inverse*(cx*qx+cy*qy+cz*qz)
                    if -1e-7<=at<=limit+1e-7:
                        result.append((max(0.,at),material,part,order,normal))
        result.sort(key=lambda row:row[:4])
        unique = []
        for at,material,_,unused,normal in result:
            if not unique or abs(unique[-1][0]-at)>1e-5 or unique[-1][1]!=material:
                unique.append((at,material,normal))
        return unique


class HullArmor(object):
    def __init__(self,spec):
        key = spec['mesh']
        if len(key)!=64 or any(c not in '0123456789abcdef' for c in key):
            raise ValueError('Invalid armor resource key')
        if key not in _meshes:
            if 'source' in spec:
                from import_armor import read_source
                source = spec['source']
                mesh = ArmorMesh(read_source(source),source.get('materials'),
                                 spec.get('rtsFit',{}).get('axes'))
            else:
                with open(os.path.join(ROOT,'data','armor',key+'.armor'),'rb') as stream:
                    mesh = ArmorMesh(stream.read())
            if len(_meshes)>=8:
                _meshes.pop(next(iter(_meshes)))
            _meshes[key] = mesh
        self.mesh = _meshes[key]
        x0,y0,z0,x1,y1,z1 = self.mesh.bounds
        self.radius = math.hypot(max(-x0,x1),max(-z0,z1))
        self.diameter = math.hypot(2.*self.radius,y1-y0)
        self.plates = dict((int(k),float(v)) for k,v in spec['plates'].items())
        self.sections = spec.get('sections')
        self.torpedo_reduction = spec.get('torpedoReduction')
        self.full_torpedo_belt = spec.get('fullTorpedoBelt',False)
        self.species = spec['species']
        self._maya_low_citadel = None
        self.unassigned = set(material for material,bounds,triangles in self.mesh.parts)-set(self.plates)

    def _low_citadel(self):
        # Use actual damage-bearing faces, not the auxiliary compartment
        # boxes. One exposed section disqualifies the entire fitted hull.
        parts = self.sections and self.sections['parts']
        if not parts or 'Cit' not in parts:
            return False
        found = False
        for material,_,faces in self.mesh.parts:
            if self.plates.get(material,0.)<=0.:
                continue
            if _zone(dict(name=MATERIALS[material&65535]),parts)!='Cit':
                continue
            for a,ab,ac,_ in faces:
                found = True
                if max(a[1],a[1]+ab[1],a[1]+ac[1])>FACE_GAP:
                    return False
        return found

    def submerged_contact(self,start,end):
        """First fitted hull surface on a segment in ship coordinates."""
        delta = sub(end,start)
        for fraction,material,normal in self.mesh.trace(start,delta,1.):
            if self.plates.get(material,0.)>0.:
                return min(1.,fraction),MATERIALS[material&65535]

    def torpedo_damage(self,power,region,flood_chance):
        """Apply the dock protection ratio at the surface actually struck."""
        retained = max(0.,min(1.,flood_chance/DEFAULT_FLOOD_CHANCE))
        if (region in TORPEDO_BELT or getattr(self,'full_torpedo_belt',False)) and self.torpedo_reduction is not None:
            return int(round(power*(1.-self.torpedo_reduction)))
        if region in TORPEDO_BELT:
            return int(round(power*retained))
        return power

    def trace(self,start,end,position,yaw):
        """Transform the original unit-scale hull, preserving vertical aim."""
        s,c = math.sin(yaw),math.cos(yaw)
        def local(point):
            dx,dz = point[0]-position[0],point[2]-position[2]
            return dx*c-dz*s,point[1]-position[1],dx*s+dz*c
        origin,target = local(start),local(end)
        vector = sub(target,origin)
        length = math.sqrt(dot(vector,vector))
        if length<1e-9:
            return []
        unit = tuple(v/length for v in vector)
        hits = []
        crossings = self.mesh.trace(origin,unit,length)
        if not crossings:
            return hits
        world_direction = tuple(x/length for x in sub(end,start))
        for at,material,normal in crossings:
            # Native GameParams has no thickness for some unused visual
            # surfaces (for example Izumo bridge meshes). Do not invent one.
            if material not in self.plates:
                continue
            name = MATERIALS[material&65535]
            angle = math.degrees(math.acos(min(1.,max(0.,abs(dot(unit,normal))))))
            hits.append(dict(at=at,material=material,plate=self.plates[material],name=name,
                             local=tuple(a+v*at for a,v in zip(origin,unit)),axis=unit,decalNormal=normal,
                             entering=dot(unit,normal)>0.,
                             angle=angle,point=tuple(a+v*at for a,v in zip(start,world_direction))))
        return hits

    def flight_contact(self,flight,lo,hi,pose,interior):
        """First fitted plate on this step, in coordinates moving with the ship."""
        def sample(along):
            position,yaw = pose(flight.seconds(along))
            x,y,z = flight.at(along)
            dx,dz = x-position[0],z-position[2]
            s,c = math.sin(yaw),math.cos(yaw)
            return (dx*c-dz*s,y-position[1],dx*s+dz*c)

        def segment(a,b,start,end):
            vector = sub(end,start)
            if dot(vector,vector)<1.e-18:
                return None
            for fraction,material,normal in self.mesh.trace(start,vector,1.):
                if self.plates.get(material,0.)<=0.:
                    continue
                fraction = min(1.,fraction)
                along = a+(b-a)*fraction
                point = flight.at(along)
                if point[1]<-1.e-6:
                    return None
                # The finite sweep above is the sole admission criterion.
                # Deeper sections are considered only after a real entry.
                length = math.sqrt(dot(vector,vector))
                unit = tuple(v/length for v in vector)
                angle = math.degrees(math.acos(min(1.,abs(dot(unit,normal)))))
                entry = tuple(p+v*fraction for p,v in zip(start,vector))
                hits = [dict(at=0.,point=point,material=material,plate=self.plates[material],
                             local=entry,axis=unit,decalNormal=normal,entering=dot(unit,normal)>0.,
                             name=MATERIALS[material&65535],angle=angle)]
                if interior:
                    # Experimental diving AP. Do not change the real entry,
                    # first impact angle, or collision with terrain and water.
                    dive,ceiling=(.55,.24) if interior=='kongo' else (.18,.16)
                    if interior=='maya':
                        if self.species=='Cruiser' and self._maya_low_citadel is None:
                            self._maya_low_citadel = self._low_citadel()
                        if self.species=='Battleship' or self._maya_low_citadel:
                            dive = MAYA_DEEP_DIVE
                    if (interior in ('hiei','kongo','maya') and 0. <= entry[1] <= ceiling
                            and -dive < unit[1] <= 0. and hits[0]['entering'] and angle < 60.):
                        scale = math.sqrt((1.-dive**2)/(unit[0]**2+unit[2]**2))
                        unit = (unit[0]*scale,-dive,unit[2]*scale)
                        hits[0]['axis'] = unit
                    exit = tuple(p+v*self.diameter for p,v in zip(entry,unit))
                    # Keep distinct, co-located surfaces at the point of
                    # admission. Only the face already tested is redundant.
                    hits.extend(h for h in self.trace(entry,exit,(0.,0.,0.),0.)
                                if h['at']>1.e-5 or h['material']!=material)
                return along,hits

        start = sample(lo)
        for stop in flight.segments(lo,hi):
            end = sample(stop)
            # Iterative, near half first. Avoid a self-referencing closure
            # retaining the flight, actor and pose until the next cyclic GC.
            pending = [(lo,stop,start,end,0)]
            while pending:
                a,b,first,last,depth = pending.pop()
                mid = (a+b)*.5
                middle = sample(mid)
                if depth<12 and any(abs(middle[k]-.5*(first[k]+last[k]))>1.e-5 for k in xrange(3)):
                    pending.append((mid,b,middle,last,depth+1))
                    pending.append((a,mid,first,middle,depth+1))
                    continue
                contact = segment(a,b,first,last)
                if contact:
                    return contact
            lo,start = stop,end
