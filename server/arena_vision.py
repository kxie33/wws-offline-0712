"""Direct sea and aircraft spotting in the unobstructed Ocean scene.

Fitted hull values, main-battery bloom, fire, smoke and active ship searches.
"""
from __future__ import print_function
from arena_air import FLY, IN_LAND_QUEUE, FLIGHT_DATA, returning
from arena_consumables import RADAR, SONAR
from arena_effects import distance, minimap, PLAYER, BOT, CATALOG
from arena_codec import select


BY_SHIP, BY_PLANE, BY_RADAR, BY_XRAY, BY_SMOKE = 1, 2, 4, 8, 16
ASSURED_SHIP_RANGE = 66.6666


class OceanVision(object):
    def __init__(self,duel,ship,bot):
        self.duel = duel
        self.profiles = {PLAYER:ship['visibility'],BOT:bot['visibility']}
        self.enemy_visible = None
        self.own_flags = None
        self.own_distances = None
        self.last_player = None
        self.firing_until = {}
        self.weather = None

    def set_weather(self,conditions):
        self.weather = conditions

    def weather_limits(self,ship,plane):
        if self.weather:
            return min(ship,self.weather[1]*.03),min(plane,self.weather[2]*.03)
        return ship,plane

    def fired(self,identity):
        profile = self.profiles[identity]
        duration = profile.get('gunBloomSeconds', CATALOG['weatherRules']['mgVisibilityTime'])
        self.firing_until[identity] = self.duel.clock+duration

    def limits(self,target):
        d = self.duel
        profile = self.profiles[target.identity]
        fired = self.firing_until.get(target.identity,-1.) >= d.clock
        burning = (d.consumables.burning_until>d.clock if target.identity==PLAYER else
                   any(t>d.clock for t in d.enemy_fires.until))
        ship,plane = profile['ship'],profile['plane']
        if fired:
            guns = d.guns if target.identity==PLAYER else d.bot_guns
            if guns:
                reach = d.consumables.gun_range(guns['distance']) if target.identity==PLAYER else guns['distance']
                # EntityVisibilityByShip uses the actual gun reach while firing
                # when it exceeds base concealment. Scene units are 30 m.
                ship = max(ship,reach*.03)
            plane += max(profile.get('gunPlane',0.),profile.get('firePlane',0.) if burning else 0.)
        elif burning:
            plane += profile.get('firePlane',0.)
        if burning and not (fired and ship>profile['ship']):
            ship += profile.get('fireShip',0.)
        return self.weather_limits(ship,plane)

    def _plane_spots(self,group,target,profile):
        if group['state'] not in (FLY,IN_LAND_QUEUE) or not group['count']:
            return False
        params = FLIGHT_DATA['planes'].get(str(group['icon']),
                 FLIGHT_DATA['floatplanes'].get(str(group['icon']),{}))
        limit = min(profile['plane'],params.get('visionShip',0.))/.03
        if self.weather:
            limit = min(limit,self.weather[2])
        if distance(group['pos'],target.position)>limit:
            return False
        terrain=getattr(target,'terrain',None)
        hull=(target.position[0],2.,target.position[2])
        return terrain is None or not terrain.blocks(group['pos'],hull)

    def flags(self,target,observer,planes):
        ship,plane = self.limits(target)
        gap = distance(observer.position,target.position)
        assured = ASSURED_SHIP_RANGE*getattr(observer,'observation',(1.,1.))[1]
        flags = BY_SHIP if gap<=ship/.03 else 0
        smoke = self.duel.smoke
        inside = smoke.contains(target.position)
        if smoke.blocks(observer.position,target.position):
            flags = BY_XRAY if gap<=assured else 0
            if inside:
                profile = self.profiles[target.identity]
                fired = self.firing_until.get(target.identity,-1.)>=self.duel.clock
                visibility = profile.get('gunSmoke' if fired else 'smoke',0.)/.03
                if gap<=min(ship/.03,visibility):
                    flags |= BY_SMOKE
        terrain=getattr(observer,'terrain',None)
        if terrain is not None and flags&(BY_SHIP|BY_SMOKE):
            eye = (observer.position[0],2.,observer.position[2])
            hull = (target.position[0],2.,target.position[2])
            if terrain.blocks(eye,hull):
                flags = BY_XRAY if gap<=assured else 0
        if not inside and any(self._plane_spots(g,target,dict(plane=plane)) for g in planes):
            flags |= BY_PLANE
        if observer.identity==PLAYER:
            reach = max(self.duel.consumables.ship_search_range(RADAR),
                        self.duel.consumables.ship_search_range(SONAR))
            if reach and gap<=reach:
                flags |= BY_RADAR
        return flags

    def own_planes(self):
        a = self.duel.air
        planes = list(a.groups)
        planes.extend(c.group for c in a.catapults)
        return planes

    def enemy_planes(self):
        a = self.duel.air
        if not a.patrol:
            return []
        # Enemy patrols have no deck-state field: they are active until removed.
        return [dict(a.patrol,state=FLY)]

    def torpedo_visible(self,owner,item,position):
        d = self.duel
        fleet = getattr(d,'fleet',None)
        if owner==PLAYER or (fleet and fleet.ships[owner].team==0):
            return True
        # 1219756 VisibilityDistance.TORPEDO_BY_SHIP (scene units per km).
        if fleet:
            bank = getattr(fleet.ships[owner], 'torpedoes', None)
        else:
            bank = getattr(d, 'bot_torpedoes', None)
        meta = getattr(bank, 'projectile_stats', {}).get(str(item), {})
        reach = meta.get('torpedoVisibility',CATALOG['torpedoVisibility'].get(str(item),1.))*33.3333
        observers = fleet.living(0) if fleet else ([d.player] if d.hp>0 else [])
        hydro = d.consumables.ship_search_range(SONAR,field='distTorpedo')
        if d.consumables.active(RADAR):
            hydro = max(hydro,d.consumables.items[RADAR].get('distTorpedo',0.))
        # Called only until the first publication of each enemy torpedo.
        for ship in observers:
            if distance(ship.position,position)<=max(reach*getattr(ship,'observation',(1.,1.))[0],
                                                   hydro if ship.identity==PLAYER else 0.):
                if ship.identity==PLAYER and hasattr(d,'effects'):
                    d.effects.detected_torps = getattr(d.effects,'detected_torps',0)+1
                return True
        return False

    def plane_visible(self,target,ships=None,planes=None):
        params = FLIGHT_DATA['planes'].get(str(target['icon']),
                 FLIGHT_DATA['floatplanes'].get(str(target['icon']),{}))
        factor = target['params'].get('returnVisibility',1.) if returning(target) else 1.
        sea,air = self.weather_limits(params.get('detectShip',0.)*factor,params.get('detectPlane',0.)*factor)
        if ships is None:
            ships = [self.duel.player]
        if any(distance(s.position,target['pos'])<=sea/.03 for s in ships):
            return True
        for group in self.own_planes() if planes is None else planes:
            if group['state'] not in (FLY,IN_LAND_QUEUE) or not group['count']:
                continue
            observer = FLIGHT_DATA['planes'].get(str(group['icon']),
                       FLIGHT_DATA['floatplanes'].get(str(group['icon']),{}))
            reach = min(air,observer.get('visionPlane',0.))/.03
            if distance(group['pos'],target['pos'])<=reach:
                return True
        return False

    def can_see_player(self):
        d = self.duel
        return bool(self.flags(d.player,d.bot,self.enemy_planes()))

    def update(self,force=False):
        d,w = self.duel,self.duel.w
        visible = bool(self.flags(d.bot,d.player,self.own_planes()))
        own = self.flags(d.player,d.bot,self.enemy_planes())
        if own:
            self.last_player = d.player.position
        out = [select()]
        ship_distance,plane_distance = self.limits(d.player)
        distances = dict(byShip=ship_distance/.03,byPlane=plane_distance/.03,
                         bySmoke=self.profiles[PLAYER].get('smoke',0.)/.03)
        if force or self.own_distances!=distances:
            out.append(w.property('Avatar','visibilityDistances',distances))
            self.own_distances = distances
        if force or self.enemy_visible!=visible:
            print('ocean vision',round(d.clock,2),BOT,'visible',int(visible))
            if visible:
                # Native AvatarSystem creates MapPosition on minimap discovery.
                # ShipMarker.show caches that component; enabling the marker
                # first leaves its cached mapPosition null for the whole reveal.
                out.append(w.method('Avatar','updateMinimapVisionInfo',
                                    [[minimap(d.player),minimap(d.bot)],[]]))
            out += [select(BOT),w.property('Vehicle','uiEnabled',int(visible)),select(),
                    w.method('Avatar','startAppearing' if visible else 'startDissapearing',[BOT])]
            if not visible:
                d.goal = 0
                d.secondary_goal = 0
            self.enemy_visible = visible
        if force or self.own_flags!=own:
            out.append(w.method('Avatar','onVisibilityChanged',[own]))
            self.own_flags = own
        d.air.enemy_visible = visible
        contact = minimap(d.bot) if visible else dict(vehicleID=BOT,packedData=1<<31)
        out.append(w.method('Avatar','updateMinimapVisionInfo',[[minimap(d.player),contact],[]]))
        return out
