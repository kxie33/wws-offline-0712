"""Ocean local game events, shared by the ship and air controllers (Python 2)."""
import json
import math
from arena_balance import ARP_VISUAL_SHIPS, ARP_TRACER_ALIASES, ARP_TORPEDO_FX
from arena_codec import select
import random
from arena_dispersion import ellipse, point as spread_point
import os
from collections import Counter
from arena_ballistics import METRES_PER_UNIT, FLIGHT_TIME_SCALE, native_time_left, solve_shell, ShellPath
from ship_extensions import extend

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'arena_battle.json'), 'rb') as f:
    CATALOG = json.load(f)
extend(CATALOG, 'battle')
from arena_balance import HIEI_SHELLS, hiei_shell, hiei_plates
from arena_balance import KONGO,kongo_ap
for _hull in (h for sid in tuple(KONGO)+(3552523984,) for h in CATALOG['armor'][str(sid)].values()):
    _hull['plates'] = hiei_plates(_hull['plates'])
for _src, (_dst, _) in HIEI_SHELLS.items():
    _base = CATALOG['shells'][str(_src)]
    CATALOG['shells'][str(_dst)] = dict(_base, **hiei_shell(_base))
    if str(_src) in CATALOG['projectiles']:
        CATALOG['projectiles'][str(_dst)] = CATALOG['projectiles'][str(_src)]

from arena_balance import TAKAO, MAYA, STEALTH_TORP, ARP_AMMO, ARP_TORP, ARP_AP, cruiser_shell
for _sid, _aliases in ARP_AMMO.items():
    for _src, (_dst, _) in _aliases.items():
        if _src==ARP_TORP:
            for _table in ('torpedoDepth','torpedoVisibility','floodProjectiles'):
                CATALOG[_table][str(_dst)] = CATALOG[_table][str(_src)]
            if _sid==TAKAO:
                CATALOG['torpedoVisibility'][str(_dst)] = 1.
                for _table in ('torpedoDepth','floodProjectiles'):
                    CATALOG[_table][str(STEALTH_TORP)] = CATALOG[_table][str(_dst)]
                CATALOG['torpedoVisibility'][str(STEALTH_TORP)] = .8
            continue
        _base = CATALOG['shells'][str(_src)]
        _new = dict(_base, **cruiser_shell(_sid,_src,_base))
        if _sid==MAYA and _src==ARP_AP:
            _new.update(apPath='maya',citadelDelayMetres=2.5)
        CATALOG['shells'][str(_dst)] = _new
        if 'burnProb' in _new:
            CATALOG['projectiles'][str(_dst)] = _new['burnProb']
from arena_balance import MYOKO_AMMO, MYOKO_LEAD, myoko_projectile
for _sid,_aliases in MYOKO_AMMO.items():
    for _src,(_dst,_) in _aliases.items():
        if _src==ARP_TORP:
            for _table in ('torpedoDepth','torpedoVisibility','floodProjectiles'):
                CATALOG[_table][str(_dst)] = CATALOG[_table][str(_src)]
        else:
            _base = CATALOG['shells'][str(ARP_AMMO[TAKAO][_src][0])]
            _new = dict(_base,**myoko_projectile(_sid,_src))
            CATALOG['shells'][str(_dst)] = _new
            if 'burnProb' in _new:
                CATALOG['projectiles'][str(_dst)] = _new['burnProb']
HIEI_AP = frozenset([HIEI_SHELLS[k][0] for k in (4293903056,4258251472)] +
                    [a[ARP_AP][0] for a in ARP_AMMO.values()]+[MYOKO_AMMO[MYOKO_LEAD][ARP_AP][0]])


def bind_sections():
    """Bind data to the fitted module. One mesh can serve several ships."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'arena_sections.json')
    with open(path,'rb') as f:
        sections = json.load(f)
    for sid,hulls in CATALOG['armor'].iteritems():
        for module,spec in hulls.iteritems():
            key = sid+'/'+module
            profile = sections[key]
            if profile['mesh']!=spec['mesh']:
                raise ValueError('Armor and damage locations disagree for '+key)
            spec['sections'] = profile

bind_sections()

def bind_visual_slots():
    """Join once, before per-ship fitting copies each individual slot."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'arena_main_slots.json'), 'rb') as f:
        primary = json.load(f)
    for sid,hulls in CATALOG['ships'].iteritems():
        for hull,modules in hulls.iteritems():
            for module,guns in modules.iteritems():
                if 'launchers' in guns:
                    continue
                key = '/'.join((sid,hull,module))
                slots = primary[key]
                if len(slots)!=guns['count'] or len(slots)>32:
                    raise ValueError('Client main slot count mismatch for '+key)
                guns['mainSlots'] = slots
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'arena_visual_slots.json'), 'rb') as f:
        visuals = json.load(f)
    for sid, hulls in CATALOG['secondaries'].iteritems():
        for hull, slots in hulls.iteritems():
            if not slots:
                continue
            key = sid+'/'+hull
            layout = visuals[key]
            if len(slots) != len(layout) or len(layout) > 32:
                raise ValueError('Client animation slot count mismatch for '+key)
            for slot, visual in zip(slots,layout):
                slot['visualSlot'] = visual

bind_visual_slots()
from copy import deepcopy
import sekiryu
sekiryu.register(CATALOG.values())
sekiryu.escorts(CATALOG)
for _table in CATALOG.values():
    if isinstance(_table, dict) and '3762206512' in _table:
        _table['3247355696'] = deepcopy(_table['3762206512'])
    if isinstance(_table, dict) and '4276041424' in _table:
        _table['3559864016'] = deepcopy(_table['4276041424'])
        _table['3560912592'] = deepcopy(_table['4276041424'])

from arena_balance import YAMATO_SHELLS, yamato_plates, yamato_shell
for _hull in (h for sid in ('3560912592','3559864016') for h in CATALOG['armor'][sid].values()):
    _hull['plates'] = yamato_plates(_hull['plates'])
for _src, (_dst, _) in YAMATO_SHELLS.items():
    _base = CATALOG['shells'][str(_src)]
    CATALOG['shells'][str(_dst)] = dict(_base, **yamato_shell(_base))
    if _base['ammoType']=='AP':
        CATALOG['shells'][str(_dst)]['citadelDelayMetres'] = 3.
    if str(_src) in CATALOG['projectiles']:
        CATALOG['projectiles'][str(_dst)] = CATALOG['projectiles'][str(_src)]
from arena_balance import YAMATO_SECONDARY, MUSASHI_SECONDARY
for _src, (_dst, _, _pen, _speed) in YAMATO_SECONDARY.items():
    _base = CATALOG['shells'][str(_src)]
    CATALOG['shells'][str(_dst)] = dict(_base,alphaPiercingHE=_pen,bulletSpeed=_speed or _base['bulletSpeed'])
    if str(_src) in CATALOG['projectiles']:
        CATALOG['projectiles'][str(_dst)] = CATALOG['projectiles'][str(_src)]
for _dst,_,_src,_speed in MUSASHI_SECONDARY.values():
    _base = CATALOG['shells'][str(_src)]
    CATALOG['shells'][str(_dst)] = dict(_base,bulletSpeed=_speed)
    CATALOG['projectiles'][str(_dst)] = CATALOG['projectiles'][str(_src)] if _base['ammoType']=='HE' else 0.
HIEI_AP = HIEI_AP.union([YAMATO_SHELLS[4277125840][0]])

PLAYER, BOT = 1001, 2001
# CollisionMath in client 1219756. Only shot stops reserve two low flag bits.
NO_HIT, HIT_WATER, HIT_GROUND, HIT_ENTITY = 0, 1, 2, 3
# Ocean uses the 12x12 border model, centered on the origin, 100 units per cell.
# This play area is distinct from the minimap encoder's global coordinate range.
OCEAN_HALF_SIZE = 600.
SCALE = 2.61 * 1.852 / 3.6 / 15.
BALLISTIC_METRES_PER_UNIT = METRES_PER_UNIT
BALLISTIC_TIME_SCALE = FLIGHT_TIME_SCALE
# A timing reference only. Ships can intercept a shot before this point.
SHELL_CONTACT_APPROACH = 18.
MAIN, TORPEDO, BOMB, PLANE, FRAG, SECONDARY = 0, 1, 2, 3, 5, 6
PLAYER_MAIN_DISPERSION = 1.
BOMB_ARMOR_RIBBONS = {
    'overpenetration': (20,'RIBBON_BOMB_OVER_PENETRATION'),
    'penetration': (21,'RIBBON_BOMB_PENETRATION'),
    'shatter': (22,'RIBBON_BOMB_NO_PENETRATION'),
    'ricochet': (23,'RIBBON_BOMB_RICOCHET'),
    'citadel': (8,'RIBBON_CITADEL'),
}


def spawn_positions():
    # A repeatable native spotting exercise, isolated from the daily save.
    if all(os.environ.get(k)=='1' for k in
           ('WWS0712_UI_TEST','WWS0712_QA_PASSIVE','WWS0712_QA_VISION')):
        return (-250.,0.,300.),(250.,0.,-300.)
    return (-30.,0.,212.),(-30.,0.,-15.)


def armor_belt_fixture():
    return all(os.environ.get(k)=='1' for k in
               ('WWS0712_UI_TEST','WWS0712_QA_PASSIVE','WWS0712_QA_ARMOR_BELT'))


def spawn_yaws():
    return math.pi,math.pi/2. if armor_belt_fixture() else 0.


def fleet_spawn_positions():
    # Fleet combat needs a scouting phase; the 6.8 km duel spawn puts a
    # stationary carrier inside two main batteries before its first sortie.
    return ((-180.,0.,420.),(-180.,0.,-260.),(120.,0.,420.),(160.,0.,-340.))


def _imported_torpedoes(catalog, package, path):
    """An optional offline export. Exact stock and future packaged banks win."""
    banks, filters = {}, {}
    if not package or not os.path.isfile(path):
        return banks, filters
    try:
        with open(path, 'rb') as stream:
            data = json.load(stream)
    except (IOError, ValueError):
        return banks, filters
    if (not isinstance(data,dict) or data.get('version') != 1 or
            data.get('clientSha256') != package['clientSha256'] or
            not isinstance(data.get('banks'),dict) or not isinstance(data.get('projectiles'),dict)):
        return banks, filters
    tables = ('torpedoDepth', 'torpedoVisibility', 'floodProjectiles')
    for key, bank in data['banks'].iteritems():
        if key.count('/') != 2:
            continue
        sid, hull, unit = key.split('/')
        options = catalog['ships'].get(sid, {}).get(hull)
        if sid not in package['port'] or options is None or unit in options:
            continue
        try:
            items = [row[0] for row in bank['ammo']]
            if (len(items) not in (1,2) or len(set(items)) != len(items)
                    or not 0 < bank['count'] == len(bank['launchers']) <= 32
                    or any(l['ammo']['id'] != items[0] for l in bank['launchers'])):
                continue
            ignored = {items[0]:tuple(bank['ignoreClasses'])}
            if len(items) == 2:
                if bank.get('deepWaterIndex') != 1 or len(bank['ammoPower']) != 2:
                    continue
                ignored[items[1]] = ('Destroyer','Submarine')
            # Validate the whole bank before publishing either projectile.
            metadata = {i:data['projectiles'][str(i)] for i in items}
            if any(catalog[k].get(str(i), meta[k]) != meta[k]
                   for i, meta in metadata.iteritems() for k in tables):
                continue
        except (IndexError, KeyError, TypeError):
            continue
        for item, meta in metadata.iteritems():
            for table in tables:
                catalog[table].setdefault(str(item), meta[table])
            if ignored[item]:
                filters[item] = ignored[item]
        banks[(sid, hull, unit)] = dict(bank, imported=True)
    return banks, filters


from ship_extensions import PACKAGE
IMPORTED_TUBES, TORPEDO_FILTERS = _imported_torpedoes(
    CATALOG, PACKAGE, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'imported_torpedoes.json'))


from main_battery import load as load_main_battery
MAIN_BATTERY = load_main_battery(CATALOG)


def loadout(sid, modules):
    hull = str(modules['_Hull'])
    options = CATALOG['ships'].get(str(sid), {}).get(hull, {})
    guns = options.get(str(modules.get('_Artillery')))
    auras = (guns or {}).get('auras',[])+CATALOG['defenses'][str(sid)][hull]
    unit = str(modules.get('_Torpedoes'))
    tubes = options.get(unit) or IMPORTED_TUBES.get((str(sid),hull,unit))
    return dict(guns=guns,tubes=tubes,auras=auras,
                aa=(guns or {}).get('aa',[])+CATALOG['antiAir'][str(sid)][hull],
                fire=CATALOG['fires'][str(sid)][hull],
                flood=CATALOG['floods'][str(sid)][hull],
                secondaries=CATALOG['secondaries'][str(sid)][hull],
                visibility=CATALOG['visibility'][str(sid)][hull],armor=CATALOG['armor'].get(str(sid),{}).get(hull))


def distance(a, b):
    return math.hypot(b[0] - a[0], b[2] - a[2])


def shell_air_resistance(ammunition):
    radius = ammunition['bulletDiametr'] * .5
    return .5 * 1.225 * ammunition['bulletAirDrag'] * math.pi * radius**2 / max(1.,ammunition['bulletMass'])


def shell_flight_seconds(length, horizontal_speed, resistance):
    metres = length * BALLISTIC_METRES_PER_UNIT
    travel = math.expm1(resistance*metres)/resistance if resistance else metres
    return max(.3,travel/(max(horizontal_speed,1.)*BALLISTIC_TIME_SCALE))


def inside_ocean(pos):
    limit = OCEAN_HALF_SIZE
    return min(limit,max(-limit,pos[0])),pos[1],min(limit,max(-limit,pos[2]))


def shift(pos, yaw, along, across=0., height=0.):
    s, c = math.sin(yaw), math.cos(yaw)
    return pos[0] + s * along + c * across, height, pos[2] + c * along - s * across


def direction(a, b):
    return math.atan2(b[0] - a[0], b[2] - a[2])


def barrel_counts(guns,mounts):
    counts = guns.get('mountBarrels')
    return [min(4,counts[index] if counts else guns['barrels']) for index in mounts]


def client_mount(gun, index):
    """Map simulation mounts to the fixed model's visual slots only."""
    layout = gun.get('clientBarrels')
    return gun.get('clientSlot', min(index, len(layout)-1)) if layout else index


def client_barrel_id(gun, mount, barrel, secondary):
    slot = client_mount(gun, mount if secondary is None else secondary)
    if 'clientBarrels' in gun:
        barrel %= gun['clientBarrels'][slot]
    return slot | (128 if secondary is not None else 0) | (barrel << 5)


def _local(point, center, yaw, radius):
    """Map the rotated arcade footprint to the unit circle."""
    dx, dz = point[0]-center[0], point[2]-center[2]
    s, c = math.sin(yaw), math.cos(yaw)
    return (dx*c-dz*s)/radius, (dx*s+dz*c)/(radius+7.)


def _passage(event, now, other, armor, pose):
    """Sweep a trail relative to one ship, stopping at shore or range."""
    start = event.get('checked',event['born'])
    end = min(now,event['at'])
    origin = event['point']
    vx, _, vz = event['vector']
    def at(t):
        delta = t-event['born']
        return origin[0]+vx*delta, origin[1], origin[2]+vz*delta
    if pose is None:
        previous,yaw = other.position,other.yaw
    else:
        _,previous,yaw = pose
    if start>=end:
        return None
    if armor is not None:
        # Reject distant ships before walking the triangles. The endpoints
        # include both hull translation and rotation through this update.
        bounds = armor.mesh.bounds
        radius = math.hypot(max(-bounds[0],bounds[3]),max(-bounds[2],bounds[5]))
        if distance(at(start),previous)>radius+distance(previous,other.position)+math.hypot(vx,vz)*(end-start):
            return None
        # Class filtering has already rejected destroyers. A modern deep
        # track can pass beneath the entire legacy cruiser mesh. Limit only
        # this target's contact plane, leaving the trail and other ships alone.
        if event.get('item') in TORPEDO_FILTERS and bounds[1] < 0.:
            origin = (origin[0],max(origin[1],bounds[1]*.70),origin[2])
        turn = (other.yaw-yaw+math.pi)%(2.*math.pi)-math.pi
        def relative(t):
            f = (t-start)/(now-start)
            angle = yaw+turn*f
            s,c = math.sin(angle),math.cos(angle)
            x,y,z = at(t)
            dx = x-previous[0]-(other.position[0]-previous[0])*f
            dz = z-previous[2]-(other.position[2]-previous[2])*f
            return dx*c-dz*s,y-previous[1]-(other.position[1]-previous[1])*f,dx*s+dz*c
        # Subdivide unusually long turns, including wraparound at +/- pi.
        steps = max(1,int(math.ceil(abs(turn)/.05)))
        t0,p0 = start,relative(start)
        for i in xrange(1,steps+1):
            t1 = start+(end-start)*i/steps
            p1 = relative(t1)
            contact = armor.submerged_contact(p0,p1)
            if contact:
                fraction,region = contact
                when = t0+(t1-t0)*fraction
                return at(when),when,region
            t0,p0 = t1,p1
        return None
    # Synthetic actors without a hull are points, never inflated hit zones.
    x,_,z = at(start)
    u,v = x-previous[0],z-previous[2]
    dx = vx-(other.position[0]-previous[0])/(now-start)
    dz = vz-(other.position[2]-previous[2])/(now-start)
    t = max(0.,min(end-start,-(u*dx+v*dz)/max(1e-12,dx*dx+dz*dz)))
    if math.hypot(u+dx*t,v+dz*t)<1e-6:
        return at(start+t),start+t,None
    return None


def minimap(driver):
    # md163b6be MinimapInfoPacker, DataPacker. The top bit is reserved
    # for the hidden sentinel, with x, z, heading starting at the low bit.
    def pack(value, limit, bits):
        value = min(1., max(0., .5 + value / (2. * limit)))
        return int(round(value * ((1 << bits) - 1)))
    x, _, z = driver.position
    packed = pack(x, 2500., 11) | (pack(z, 2500., 11) << 11)
    packed |= pack(driver.yaw, math.pi + .00001, 9) << 22
    return dict(vehicleID=driver.identity, packedData=packed)


def shot_decal(plate, shell):
    # Client ShotDecal.packPosDirSize: hull-local XYZ, yaw, pitch, size.
    # DataPacker puts the first field in the least significant bits.
    if not plate.get('local') or not plate.get('axis'):
        return None
    x,y,z = plate['local']
    # Face the projector out of the struck surface, independent of mesh
    # winding. Keep the incoming axis unchanged for damage resolution.
    axis = plate['axis']
    normal = plate.get('decalNormal',axis)
    sign = -1. if sum(a*b for a,b in zip(axis,normal))>=0. else 1.
    dx,dy,dz = (sign*v for v in normal)
    size = min(.48,max(.09,shell.get('bulletDiametr',.2)*.85))
    pi = math.pi+1.e-5
    fields = ((x,-5.,5.,10),(y,-1.,4.,8),(z,-20.,20.,14),
              (math.atan2(dx,dz),-pi,pi,12),
              (math.atan2(dy,math.hypot(dx,dz)),-pi/2,pi/2,12),(size,0.,1.,8))
    data = shift_bits = 0
    for value,low,high,bits in fields:
        if not low<=value<=high:
            return None
        data |= int(round((value-low)/(high-low)*((1<<bits)-1))) << shift_bits
        shift_bits += bits
    return data


def gun_spread_factor(owner, guns):
    if owner.identity==PLAYER:
        return 1.
    return .85 * (1.08*.92 if 7<=guns.get('shipTier',0)<=11 else 1.)


def packets(w, shots=(), trails=(), stops=(), effects=()):
    # Keep each Variable8 receiveShotPack below 255 bytes, even for the
    # largest salvo. Multiple packets may be returned in a single tick.
    result = []
    for index, (items, stride) in enumerate(((shots, 3), (trails, 5), (stops, 10), (effects, 10))):
        for i in xrange(0, len(items), stride):
            args = [[], [], [], [], []]
            args[index] = items[i:i + stride]
            result.append(w.method('Avatar', 'receiveShotPack', args))
    return result


def _muzzle(owner,guns,mount,barrel,secondary):
    if secondary is not None and 'visualSlot' in guns:
        across,along = guns['visualSlot'][:2]
    elif owner.identity!=PLAYER and secondary is None and 'mainSlots' in guns:
        across,along = guns['mainSlots'][mount][:2]
    else:
        along,across = 3.-2.*mount,.25*(barrel-1)
    return shift(owner.position,owner.yaw,along,across,1.3)


def _pitch(trajectory,length,start,end):
    return (trajectory.pitch if trajectory else
            min(.45,length*.00036)+math.atan2(end[1]-start[1],length))


class Effects(object):
    """Resolve moving shots against the fitted ships and first surface."""
    def __init__(self, w):
        self.w = w
        self.serial = self.volley = 0
        self.pending = []
        self._poses = {}
        self.shots = Counter()
        self.impacts = []
        self.armor_contacts = []
        self.shell_contacts = []
        self.section_hp = {}
        self.recovery = {}
        self.hit_order = {}
        self.armored = False
        self.terrain = None
        self.torpedo_visible = None
        self.damage_factors = {}
        self.main_dispersion = {}
        self.dispersion_rng = random.Random()
        self.track_potential = False
        self.potential = 0.

    def _add(self, owner, kind, power, radius, point, at, source, graphic=False, **extra):
        self.serial = self.serial % 65535 + 1
        self.pending.append(dict(owner=owner, kind=kind, power=power, radius=radius,
                                 point=point, at=at, source=source, shot=self.serial,
                                 graphic=graphic, **extra))
        return self.serial

    def clear_main_mounts(self,owner,aim,guns,ammo,mounts):
        """Test ready AI guns on the undisplaced arc, without rolling a salvo."""
        if self.terrain is None:
            return mounts
        key = str(guns['ammo'][ammo][0])
        ammunition = guns.get('shellOverrides',{}).get(key) or CATALOG['shells'].get(key)
        open_box = getattr(self.terrain,'_open_box',None)
        clear = []
        for mount in mounts:
            pos = _muzzle(owner,guns,mount,1,None)
            if not (open_box and open_box(pos[0],pos[2],aim[0],aim[2],0.)):
                length = max(.5,distance(pos,aim))
                trajectory = solve_shell(ammunition,length,pos[1],aim[1])
                pitch = _pitch(trajectory,length,pos,aim)
                if self._shell_landfall(pos,aim,length,pitch,trajectory):
                    continue
            clear.append(mount)
        return clear

    @staticmethod
    def shell_parameters(owner,guns,item,power,secondary,modifiers):
        """Snapshot the same shell for a prediction and a real shot."""
        boosted = (guns.get('shellOverrides') or {}).get(str(item))
        ammunition = boosted or CATALOG['shells'].get(str(item))
        if secondary is None and ammunition and ammunition['ammoType']=='AP' and 'apDamageFactor' in guns:
            factor = guns['apDamageFactor']
            boosted = ammunition = dict(ammunition,alphaDamage=ammunition['alphaDamage']*factor)
            power = int(round(power*factor))
        if ammunition and ammunition['ammoType']=='HE' and guns.get('heFactor',1.)!=1.:
            boosted = ammunition = dict(ammunition,alphaPiercingHE=ammunition['alphaPiercingHE']*guns['heFactor'])
        if (secondary is not None and ammunition and ammunition['ammoType']=='HE' and
                modifiers and 'GSPenetrationCoeffHE' in modifiers):
            boosted = ammunition = dict(ammunition)
            ammunition['alphaPiercingHE'] *= modifiers['GSPenetrationCoeffHE']
        if modifiers and ammunition and secondary is None:
            # Snapshot the active game modifiers per volley. In-flight events
            # stay independent of later mode changes and of the shared catalog.
            boosted = ammunition = dict(ammunition)
            value = modifiers.get('GMDamageCoeff',1.)
            if ammunition['ammoType']=='AP':
                value *= modifiers.get('GMAPDamageCoeff',1.)
                ammunition['bulletKrupp'] *= modifiers.get('artilleryKruppMultiplier',1.)
            elif ammunition['ammoType']=='HE':
                ammunition['alphaPiercingHE'] *= modifiers.get('GMPenetrationCoeffHE',1.)
            ammunition['alphaDamage'] *= value
            power = int(round(power*value))
        if secondary is None and ammunition and ammunition['ammoType']=='AP' and item in HIEI_AP:
            sid=getattr(getattr(owner,'collider',None),'ship_id',None)
            if sid in KONGO or sid==3552523984:
                boosted = ammunition = kongo_ap(sid,ammunition)
        return ammunition,boosted,power

    def shells(self, now, owner, aim, guns, ammo, mounts, power, secondary=None, modifiers=None, target_shift=1.):
        item, speed, _, _ = guns['ammo'][ammo]
        source = 'main'+guns['ammoTypes'][ammo]
        if secondary is not None:
            source = 'secondary'+guns['ammoTypes'][ammo] if owner.identity==PLAYER else 'receivedSecondary'+guns['ammoTypes'][ammo]
        start = owner.position
        length = max(.5, distance(start, aim))
        yaw = direction(start, aim)
        self.volley += 1
        shots = []
        barrels = barrel_counts(guns,mounts)
        count = sum(barrels)
        self.shots[source if owner.identity==PLAYER or secondary is not None else 'received'+guns['ammoTypes'][ammo]] += count
        ammunition,boosted,power = self.shell_parameters(owner,guns,item,power,secondary,modifiers)
        resistance = shell_air_resistance(ammunition) if ammunition else 0.
        mods = modifiers or {}
        spread = guns.get('radiusFactor',1.)*target_shift
        spread *= gun_spread_factor(owner,guns)
        maximum = guns['distance']
        if secondary is None:
            spread *= getattr(self,'trainer_spread',1.) if owner.identity==PLAYER else 1.
            spread *= self.main_dispersion.get(owner.identity,PLAYER_MAIN_DISPERSION)
            spread *= mods.get('GMIdealRadius',1.)
            spread *= guns.get('ammoSpread',{}).get(guns['ammoTypes'][ammo],1.)
            maximum = mods.get('effectiveRange',maximum*mods.get('GMMaxDist',1.))
            if 'GMMaxDistAbsoluteCap' in mods:
                maximum = min(maximum,mods['GMMaxDistAbsoluteCap']/BALLISTIC_METRES_PER_UNIT)
        else:
            spread *= mods.get('GSIdealRadius',1.)
            maximum *= mods.get('GSMaxDist',1.)
        # The game's reticle is perpendicular to the on-screen impact vector.
        # Project its vertical offsets onto the water once per salvo. Use the
        # same displaced position for both the client animation and scoring.
        projection = 1.
        if spread:
            centre = solve_shell(ammunition,length,1.3,aim[1])
            if centre:
                slope = abs(centre.at_distance(length).slope)
                projection = math.hypot(1.,slope)/max(.01,slope)
        for index, mount in enumerate(mounts):
            profile = guns['dispersion'][mount]
            radii = ellipse(profile,length,maximum,spread)
            for barrel in xrange(barrels[index]):
                pos = _muzzle(owner,guns,mount,barrel,secondary)
                sigma=guns.get('sigmaFactor',1.)
                if owner.identity!=PLAYER and 7<=guns.get('shipTier',0)<=11:
                    sigma*=1.10
                across,vertical = spread_point(self.dispersion_rng,radii,profile,sigma)
                if guns['ammoTypes'][ammo]=='AP':
                    across *= guns.get('apHorizontalFactor',1.)
                    vertical *= guns.get('apVerticalFactor',1.)
                point = shift(aim,yaw,vertical*projection,across,aim[1]) if spread else aim
                heading = direction(pos, point)
                path = max(.5,distance(pos,point))
                trajectory = solve_shell(ammunition, path, pos[1], point[1])
                if point[1]>0. and trajectory:
                    trajectory = trajectory.surface_end(ammunition,maximum)
                    end = trajectory.at_time(trajectory.seconds)
                    path = end.distance
                    point = shift(pos,heading,path,height=max(0.,end.height))
                pitch = _pitch(trajectory,path,pos,point)
                h = speed * math.cos(pitch)
                delay = max(.3,trajectory.seconds) if trajectory else shell_flight_seconds(path,h,resistance)
                flight = ShellPath(pos,point,path,pitch,trajectory,delay,resistance)
                axis = math.sin(heading),math.cos(heading)
                vector = h*axis[0],speed*math.sin(pitch),h*axis[1]
                land = self._shell_landfall(pos,point,path,pitch,trajectory,flight)
                water = flight.water()
                if land and water and path*land[0]>water[0]:
                    land = None
                limit = path*land[0] if land else (water[0] if water else path)
                land_at = now+flight.seconds(limit) if land else None
                approach = now+flight.seconds(max(0.,path-SHELL_CONTACT_APPROACH))
                key = self._add(owner.identity, MAIN if secondary is None else SECONDARY,
                                power,0.,water[1] if water else point,now+(flight.seconds(water[0]) if water else delay),
                                source,True,item=item,approach=approach,origin=pos,flight=flight,limit=limit,
                                land=land[1] if land else None,land_at=land_at,
                                born=now,path=path,trajectory=trajectory,axis=axis,boosted=boosted,
                                salvoID=self.volley if secondary is None else -1)
                # The stock camera excludes negative salvo IDs from both
                # Z cycling and automatic tracking. shotID still owns the
                # individual tracer and its normal impact effect.
                if secondary is not None and guns.get('clientBarrels') == []:
                    # The stock RTS hull has no valid ATBA animation index.
                    # The projectile above still participates in combat.
                    continue
                visual = ammunition['tracerID'] if (secondary is None and ammunition
                          and ammunition['ammoType']=='CS') else item
                if item in ARP_TRACER_ALIASES and getattr(getattr(owner,'collider',None),'ship_id',None) in ARP_VISUAL_SHIPS:
                    visual = ARP_TRACER_ALIASES[item][0]
                shots.append(dict(paramsID=visual, pos=pos, dir=vector, tarPos=point, ownerID=owner.identity,
                                  salvoID=self.volley if secondary is None else -1, shotID=key,
                                  gunBarrelID=client_barrel_id(guns,mount,barrel,secondary),
                                  serverTimeLeft=native_time_left(delay), shooterHeight=pos[1], hitDistance=path))
        return packets(self.w, shots=shots)

    def _shell_landfall(self,start,end,length,pitch,trajectory,flight=None):
        if self.terrain is None:
            return None
        # The horizontal projection is straight even for a curved flight.
        open_box = getattr(self.terrain,'_open_box',None)
        if open_box and open_box(start[0],start[2],end[0],end[2],0.):
            return None
        flight = flight or ShellPath(start,end,length,pitch,trajectory,1.,0.)
        count = max(1,int(math.ceil(length/16.)))
        def position(fraction):
            return flight.at(length*fraction)

        # Keep the cheap coast grid as a broad phase. Recheck possible
        # landfalls against the native client surface, only for shells.
        fine = getattr(self.terrain,'shell_heights',None)
        height = fine.height if fine else self.terrain.height
        previous = start
        for step in xrange(1,count+1):
            fraction = step/float(count)
            sample = position(fraction)
            if self.terrain.blocks(previous,sample):
                # A straight chord is only a broad check. Find the first
                # crossing on the rendered curve, then put the effect on
                # the interpolated terrain rather than below a steep slope.
                left = (step-1)/float(count)
                spacing = .19 if fine else self.terrain.step*.25
                probes = max(1,int(math.ceil(length/(count*spacing))))
                for i in xrange(1,probes+1):
                    right = (step-1+i/float(probes))/count
                    x,y,z = position(right)
                    if height(x,z)<max(0.,y):
                        left = right
                        continue
                    for _ in xrange(12):
                        mid = (left+right)*.5
                        x,y,z = position(mid)
                        if height(x,z)>=max(0.,y):
                            right = mid
                        else:
                            left = mid
                    x,_,z = position(right)
                    return right,(x,height(x,z),z)
            previous=sample
        return None

    def trails(self, now, owner, start, yaw, item, speed, arming, count, power, span, source, limit, origins=None,aims=None):
        self.volley += 1
        if owner==PLAYER:
            self.shots['airTorpedo' if source=='air' else 'ship'] += count
        elif owner==BOT and source!='air':
            self.shots['receivedTorpedo'] += count
        trails = []
        for i in xrange(count):
            delta = (i - (count - 1) / 2.) / max(1, count - 1)
            if origins is not None:
                pos = origins[i]
            else:
                depth = CATALOG['torpedoDepth'].get(str(item),.14)
                pos = shift(start, yaw, 0., span * delta if source == 'air' else 0., -depth)
            heading = direction(pos,aims[i]) if aims is not None else yaw + delta * span
            vector = (math.sin(heading) * speed, 0., math.cos(heading) * speed)
            trail = dict(paramsID=item,pos=pos,dir=vector,ownerID=owner,salvoID=self.volley,skinID=0)
            published = self.torpedo_visible is None or self.torpedo_visible(owner,item,pos)
            seconds = limit/speed
            shore = None
            if self.terrain is not None:
                end = tuple(p+v*seconds for p,v in zip(pos,vector))
                if self.terrain.blocks((pos[0],0.,pos[2]),(end[0],0.,end[2])):
                    shore = self.terrain.clip_water(pos,end)
                    seconds = distance(pos,shore)/speed
            key = self._add(owner, TORPEDO, power, 0., pos, now + seconds,
                            source, True, vector=vector, born=now, armed=now + arming,
                            item=item,trail=trail,published=published,shore=shore,
                            salvoID=self.volley)
            trail['shotID'] = key
            if published:
                trails.append(trail)
        return packets(self.w, trails=trails)

    def drops(self, now, owner, points, delay, power, item, interval=.01):
        # Squadron.updateBombing takes points off the end of the list.
        self.volley += 1
        if owner==PLAYER:
            self.shots['bomb'] += len(points)
        for i,point in enumerate(reversed(points)):
            origin = (point[0],point[1]+35.,point[2])
            height = self.terrain.height(point[0],point[2]) if self.terrain else -1.
            land = (point[0],height,point[2]) if height>=max(0.,point[1]) else None
            self._add(owner, BOMB, power, 5.5, point, now + .01 + delay + i*interval, 'air',
                      item=item,origin=origin,land=land,salvoID=self.volley)

    def _trace_main(self,event,now,kind,point,target=None,damage=0,result=None):
        if not getattr(self,'trace_match',None) or event['owner']!=PLAYER or event['kind']!=MAIN:
            return
        import sys
        result=result or {}
        line=dict(match=self.trace_match,t=round(now,3),shot=event.get('shot'),
                  salvo=event.get('salvoID'),ammo=event.get('item'),source=event['source'],
                  fired=event.get('born'),origin=event.get('origin'),stop=point,
                  kind=kind,target=target,damage=damage,near=event.get('near'),
                  localEntry=result.get('entry'),plate=result.get('plate'),angle=result.get('angle'),material=result.get('material'))
        if kind=='ground' and self.terrain is not None and point:
            fine = getattr(self.terrain,'shell_heights',None)
            x,_,z = point
            line.update(map=getattr(self.terrain,'map_name',None),
                        coarseY=round(self.terrain.height(x,z),3),
                        nativeY=round(fine.height(x,z),3) if fine else None,
                        end=getattr(event.get('flight'),'point',None))
        sys.stdout.write('ocean shell '+json.dumps(line,separators=(',',':'))+'\n')

    def interior_path(self,ammo,item,armor):
        interior = self.armored and ammo['ammoType']=='AP'
        if interior and item in HIEI_AP:
            interior = ammo.get('apPath','hiei')
            if interior=='kongo' and armor.species!='Battleship':
                interior='hiei'
        return interior

    def _shell_contact(self,event,now,other,segment):
        if not segment:
            return None
        flight = event['flight']
        lo,hi = segment
        born = event['born']
        previous,start,yaw = self._poses.get(other.identity,(born,other.position,other.yaw))
        position = other.position
        collider = getattr(other,'collider',None)
        armor = getattr(other,'armor',None)
        radius = armor.radius if armor else getattr(collider,'radius',0.)
        if not radius:
            return None
        # Project the swept bounding circle onto the trajectory. It can
        # discard distant candidates, never award damage or a ribbon.
        x,z = position[0]-flight.origin[0],position[2]-flight.origin[2]
        ammo = event.get('boosted') or CATALOG['shells'].get(str(event.get('item')))
        rim = (ammo.get('bulletDiametr',0.)*.5/BALLISTIC_METRES_PER_UNIT
               if ammo and event.get('kind')==MAIN else 0.)
        margin = radius+distance(start,position)+rim
        # Very short visual paths have a minimum timing distance of 0.5,
        # so their horizontal direction is not necessarily a unit vector.
        if flight.length>.5:
            along = x*flight.dx+z*flight.dz
            if along+margin<lo or along-margin>hi or abs(x*flight.dz-z*flight.dx)>margin:
                return None
            lo,hi = max(lo,along-margin),min(hi,along+margin)
        if lo>=hi:
            return None
        if armor is None:
            if not collider.armor:
                return None
            from arena_armor import HullArmor
            armor = other.armor = HullArmor(collider.armor)
        turn = (other.yaw-yaw+math.pi)%(2.*math.pi)-math.pi
        def pose(seconds):
            if previous>=now or start==position and not turn:
                return position,other.yaw
            f = min(1.,max(0.,(born+seconds-previous)/(now-previous)))
            return tuple(a+(b-a)*f for a,b in zip(start,position)),yaw+turn*f
        if self.armored and not ammo:
            return None
        interior = self.interior_path(ammo,event.get('item'),armor)
        if getattr(self,'trace_match',None) and event['owner']==PLAYER and event['kind']==MAIN:
            along=min(hi,max(lo,x*flight.dx+z*flight.dz))
            pt=flight.at(along)
            centre,heading=pose(flight.seconds(along))
            gap=distance(pt,centre)
            if 'near' not in event or gap<event['near']['gap']:
                event['near']=dict(id=other.identity,gap=gap,point=pt,centre=centre,yaw=heading)
        entry = armor.flight_contact(flight,lo,hi,pose,interior)
        if entry is None and rim>0.:
            # Probe only the projectile rim. Keep the original time interval,
            # moving plate geometry and normal armor resolution.
            for lateral,vertical in ((rim,0.),(-rim,0.),(0.,rim),(0.,-rim)):
                offset = (flight.dz*lateral,vertical,-flight.dx*lateral)
                def shifted(seconds):
                    centre,heading = pose(seconds)
                    return tuple(p-d for p,d in zip(centre,offset)),heading
                hit = armor.flight_contact(flight,lo,hi,shifted,interior)
                if hit and (entry is None or hit[0]<entry[0]):
                    face = hit[1][0]
                    point = tuple(p+d for p,d in zip(face['point'],offset))
                    if point[1]>=0.:
                        face['point'] = point
                        entry = hit
        if entry is None:
            return None
        travel,crossings = entry
        point = crossings[0]['point']
        if not self.armored:
            return point,True,event['power'],None
        speed = (flight.trajectory.at_distance(travel).speed if flight.trajectory else
                 ammo['bulletSpeed']*math.exp(-flight.drag*travel*BALLISTIC_METRES_PER_UNIT))
        return self._score_armor(event,other,ammo,crossings,speed)

    @staticmethod
    def shell_sections(armor,ammunition):
        sections = armor.sections
        # The legacy Khabarovsk and Harugumo have no AP cap. Apply the
        # modern destroyer limit to SAP without changing their AP profiles.
        if (ammunition.get('ammoType')=='CS' and ammunition['bulletDiametr']>=.28
                and armor.species=='Destroyer' and sections and not sections['apLimit']):
            sections = dict(sections,apLimit=.1)
        return sections

    def _score_armor(self,event,other,ammunition,crossings,speed):
        from arena_armor import shell_result
        plate = next((hit for hit in crossings if hit['plate']>0.),None)
        if plate is None:
            return None
        sections = self.shell_sections(other.armor,ammunition)
        result = shell_result(ammunition,crossings,speed,(event['shot']*.61803398875)%1.,
                              bomb=event['kind']==BOMB,sections=sections,
                              factor=self.damage_factors.get(event['owner'],1.))
        if event['kind'] in (MAIN,SECONDARY):
            result['moduleShell'] = ammunition
            result['decal'] = shot_decal(plate,ammunition)
        result.update(owner=event['owner'],target=other.identity,item=event['item'],
                      speed=speed,source=event['source'],weapon=event['kind'],
                      shotID=event.get('shot',0),salvoID=event.get('salvoID',-1),
                      hitPosition=result.get('terminal') or result.get('entry') or (0.,0.,0.))
        return plate['point'],result['kind']!='miss',result['damage'],result

    def _contact(self,event,now,other,segment=None):
        point,result,power = event['point'],None,event['power']
        kind = event['kind']
        if kind == TORPEDO and event.get('item') in TORPEDO_FILTERS:
            if getattr(getattr(other,'collider',None),'species',None) in TORPEDO_FILTERS[event['item']]:
                return None
        if kind in (MAIN,SECONDARY):
            contact = self._shell_contact(event,now,other,segment)
            if contact is None:
                return None
            point,inside,power,result = contact
        else:
            bomb_item = CATALOG['bombs'].get(str(event.get('item'))) if kind==BOMB else None
            trace_bomb = kind==BOMB and (self.armored or bomb_item and bomb_item['ammoType']=='AP')
            armor = getattr(other,'armor',None)
            if armor is None and (kind==TORPEDO or trace_bomb) and getattr(getattr(other,'collider',None),'radius',0.):
                from arena_armor import HullArmor
                armor = other.armor = HullArmor(other.collider.armor)
            if 'vector' in event:
                # The first pass starts at launch, never at a pre-launch
                # ship position. All later sweeps share the last frame.
                pose = self._poses.get(other.identity) if 'checked' in event else None
                contact = _passage(event,now,other,armor,pose)
                if contact is None:
                    return None
                point,when,region = contact
                inside = when>=event['armed']
                flood_chance = getattr(other,'flood_chance',None)
                if inside and armor is not None and flood_chance is not None:
                    power = armor.torpedo_damage(power,region,flood_chance)
            elif trace_bomb:
                if not armor or not bomb_item:
                    return None
                end = (point[0],point[1]-35.,point[2])
                crossings = armor.trace(event['origin'],end,other.position,other.yaw)
                contact = self._score_armor(event,other,bomb_item,crossings,bomb_item['bulletSpeed'])
                if contact is None:
                    return None
                point,inside,power,result = contact
            else:
                x,z = _local(point,other.position,other.yaw,event['radius'])
                inside = x*x+z*z<=1.
        if result is None and inside and power and event['owner'] in self.damage_factors:
            power = int(round(power*self.damage_factors[event['owner']]))
        return point,inside,power,result

    def recoverable(self,owner,target,kind,source,amount):
        """One entry per score batch, even when its shells hit different parts."""
        batch = self.recovery.pop((owner,target,kind,source),None)
        if batch:
            points,budget = batch
            return int(budget*min(amount,points)/points+1.e-7)

    def has_armor_feedback(self,kind):
        return (self.armored and kind in (MAIN,SECONDARY,BOMB) or
                kind==BOMB and any(c.get('weapon')==BOMB and c['owner']==PLAYER for c in self.armor_contacts))

    def resolve(self, now, player, enemy, health=None):
        return self._resolve(now,lambda event:[enemy if event['owner']==PLAYER else player],False,(player,enemy),health)

    def resolve_many(self,now,actors,health=None):
        """Resolve each projectile against its first living hostile collider.

        Drivers expose identity/team/hp. Damage keys and impact records include
        the struck identity; selecting a different ship cannot redirect damage.
        """
        actors = dict((actor.identity,actor) for actor in actors)
        opponents = {}
        def targets(event):
            owner = actors.get(event['owner'])
            if owner is None:
                return ()
            if owner.team not in opponents:
                opponents[owner.team] = [a for a in actors.itervalues() if a.hp>0 and a.team!=owner.team]
            return opponents[owner.team]
        return self._resolve(now,targets,True,actors.values(),health)

    def _swept_bounds(self,candidates):
        # Rotation cannot extend a hull outside its bounding circle. Enclose
        # the entire translation since the last sample, including fast turns.
        bounds = []
        for other in candidates:
            body = getattr(other,'armor',None) or getattr(other,'collider',None)
            # Include point fixtures and the edge tolerance of the final
            # mesh test. These bounds are only used to rule out misses.
            radius = getattr(body,'radius',0.)+1.e-5
            x,_,z = other.position
            old = self._poses.get(other.identity)
            a,_,b = old[1] if old else other.position
            bounds.append((min(x,a)-radius,max(x,a)+radius,min(z,b)-radius,max(z,b)+radius,other))
        return bounds

    def _resolve(self,now,targets,many,actors,health):
        self.impacts = []
        self.armor_contacts = []
        self.shell_contacts = []
        self.recovery = {}
        self.hit_order = {}
        arp = set(a.identity for a in actors
                  if getattr(getattr(a,'collider',None),'ship_id',None) in ARP_VISUAL_SHIPS)
        waiting, trails, stops, effects, landed = [], [], [], [], []
        bounds = {}
        for event in self.pending:
            deadline = event.get('land_at') or event['at']
            segment = None
            if 'flight' in event:
                lo = event.get('swept',0.)
                hi = event['limit'] if now>=deadline else event['flight'].distance(now-event['born'])
                if hi<=lo and now<deadline:
                    waiting.append(event)
                    continue
                segment = lo,hi
                event['swept'] = hi
            elif 'vector' not in event and now<deadline:
                waiting.append(event)
                continue
            if 'trail' in event and not event['published'] and now<event['at']:
                point = tuple(p+v*(now-event['born']) for p,v in zip(event['point'],event['vector']))
                if self.torpedo_visible(event['owner'],event['item'],point):
                    trails.append(dict(event['trail'],pos=point))
                    event['published'] = True
            contacts = []
            land = event.get('land')
            origin = event.get('origin',event['point'])
            candidates = targets(event)
            nearby = candidates
            if many and (segment or 'vector' in event) and candidates:
                # The same team shares its candidate list for the whole tick.
                team = candidates[0].team
                if team not in bounds:
                    bounds[team] = self._swept_bounds(candidates)
                if segment:
                    flight = event['flight']
                    x,_,z = flight.origin
                    dx,dz = flight.dx,flight.dz
                else:
                    # Include the whole trail segment, even if a delayed
                    # frame covers a long crossing or runs past its shore.
                    x,_,z = event['point']
                    dx,_,dz = event['vector']
                    lo = event.get('checked',event['born'])-event['born']
                    hi = min(now,event['at'])-event['born']
                x0,x1 = x+lo*dx,x+hi*dx
                z0,z1 = z+lo*dz,z+hi*dz
                if x1<x0:x0,x1 = x1,x0
                if z1<z0:z0,z1 = z1,z0
                nearby = [s for west,east,south,north,s in bounds[team]
                          if west<=x1 and east>=x0 and south<=z1 and north>=z0]
            for other in nearby:
                contact = self._contact(event,now,other,segment)
                if contact is not None and (contact[1] or 'vector' in event):
                    hit = contact[0]
                    if land is not None:
                        before_land = hit[1]>land[1] if event['kind']==BOMB else distance(origin,hit)<distance(origin,land)
                        if not before_land:
                            continue
                    contacts.append((distance(origin,hit),other.identity,contact))
            if 'vector' in event:
                event['checked'] = now
            if contacts:
                travel,identity,(point,inside,power,result) = min(contacts,key=lambda item:item[:2])
            elif now<deadline:
                waiting.append(event)
                continue
            else:
                land = event.get('land') or event.get('shore')
                point,inside,power,result = land or event['point'],False,0,None
                if 'vector' in event and land is None:
                    point = tuple(p+v*(event['at']-event['born']) for p,v in zip(point,event['vector']))
            # Potential damage is a separate statistic at the actual stop.
            if (self.track_potential and event['owner']!=PLAYER and event['kind'] in (MAIN,SECONDARY)
                    and (inside or not land) and any(other.identity==PLAYER and
                    distance(point,other.position)<=700./BALLISTIC_METRES_PER_UNIT for other in candidates)):
                item = event.get('boosted') or CATALOG['shells'].get(str(event.get('item')),{})
                self.potential += item.get('alphaDamage',event['power'])
            if inside:
                when = event['at']
                if 'flight' in event:
                    flight = event['flight']
                    along = travel/max(1.e-9,math.hypot(flight.dx,flight.dz))
                    when = event['born']+flight.seconds(min(along,flight.length))
                elif 'vector' in event:
                    vx,_,vz = event['vector']
                    when = event['born']+travel/max(1.e-9,math.hypot(vx,vz))
                if event['kind']==MAIN and event['owner']==PLAYER:
                    event['impact_point']=point
                landed.append((when,identity,event,power,result))
                material = HIT_ENTITY
                if event['kind']==TORPEDO and (identity in arp or event['owner'] in arp):
                    # One cosmetic explosion, even if both participants are ARP.
                    effects.append(dict(pos=(point[0],max(0.,point[1]),point[2]),
                                        paramsID=ARP_TORPEDO_FX,hitType=HIT_WATER))
            elif contacts:
                # An unarmed contact stops quietly, even on a route to land.
                material = NO_HIT
            elif land is not None:
                material = HIT_GROUND
                if 'vector' in event:
                    point = (point[0],0.,point[2])
            elif 'flight' in event and point[1]>1.e-6:
                # A range-limited elevated miss has no surface contact.
                material = NO_HIT
            else:
                material = HIT_WATER
            if not inside and event['kind']==MAIN:
                self._trace_main(event,now,'ground' if material==HIT_GROUND else
                                 'water' if material==HIT_WATER else 'range',point)
            if event['graphic'] and event.get('published',True):
                stops.append(dict(pos=point, ownerID=event['owner'], shotID=event['shot'],
                                  hitType=material << 2))
            elif not event['graphic'] and event.get('item'):
                effects.append(dict(pos=point, paramsID=event['item'], hitType=material))
        self.pending = waiting
        self._poses = dict((a.identity,(now,tuple(a.position),a.yaw)) for a in actors)
        hits = self._settle_contacts(landed,many,health)
        decals = []
        for contact in self.armor_contacts:
            if contact.get('decal') is not None:
                decals.extend([select(contact['target']),self.w.method('Vehicle','onShotDecal',
                               [contact['decal']]),select()])
        return packets(self.w, trails=trails, stops=stops, effects=effects)+decals, hits

    def _settle_contacts(self,landed,many,health):
        """Order actual arrivals within this frame, before spending location HP.

        A later contact can still show the stop effect. It cannot spend a
        dead ship's pools, start a fire or award a second lethal ribbon.
        """
        from arena_armor import commit_damage
        hits = {}
        available = dict(health) if health is not None else None
        landed.sort(key=lambda row:row[0])
        for index,(impact_time,identity,event,power,result) in enumerate(landed):
            if available is not None and available[identity]<=0:
                self._trace_main(event,impact_time,'already_sunk',event.get('impact_point'),identity)
                continue
            owner,kind,source = event['owner'],event['kind'],event['source']
            batch = owner,identity,kind,source
            if result:
                power = commit_damage(result,self.section_hp.setdefault(identity,{}))
            if available is not None:
                power = min(available[identity],power)
                available[identity] -= power
            if not result and kind==MAIN:
                self._trace_main(event,impact_time,'hit',event.get('impact_point'),identity,power)
            if result:
                result['damage'] = power
                self._trace_main(event,impact_time,result['kind'],event.get('impact_point'),identity,power,result)
                if power and 'heal' in result:
                    points,budget = self.recovery.get(batch,(0,0.))
                    self.recovery[batch] = points+power,budget+power*result['heal']
                self.armor_contacts.append(result)
            elif event['kind']==TORPEDO and power:
                # Torpedoes have no shell_result() record but still need a
                # receiveShellInfo message for damage fly-offs.
                self.shell_contacts.append(dict(owner=owner,target=identity,
                    weapon=event['kind'],kind='torpedo',item=event.get('item',0),
                    damage=power,shotID=event.get('shot',0),
                    salvoID=event.get('salvoID',-1),hitPosition=(0.,0.,0.),
                    material=0))
            record = owner,(event.get('boosted') or {}).get('fireKey',event.get('item',0))
            self.impacts.append(record+(identity,) if many else record)
            if power:
                key = batch if many else (owner,kind,source)
                damage,number = hits.get(key,(0,0))
                hits[key] = damage+power,number+1
                self.hit_order[key] = index
        return hits
