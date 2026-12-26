"""Temporary component states after a confirmed hull contact in a local battle."""
from arena_armor import box_ray
from arena_codec import select


# HitLocation.md3f4ee49, calcHitLocationID(type, moduleID).
MAIN_GUN, ENGINE, TUBE, RUDDER = 1000, 5000, 9000, 14000


def packed_state(fraction, seconds):
    # HitLocationState.unpack reads 10 health bits, 3 state bits, then
    # remaining centiseconds. These percentages never change ship HP.
    health = min(1023,max(1,int(round(fraction*1023))))
    return health | (2<<10 if seconds>0. else 0) | (int(round(seconds*100.))<<13)


class Modules(object):
    def __init__(self,ship,driver):
        self.owner = driver
        self.factors = ship.get('componentFactors',{})
        self.skills = ship.get('skills',{})
        systems = ship.get('systems',{})
        self.engine = systems.get('engine',{})
        parts = [(ENGINE,self.engine.get('location')),(RUDDER,systems.get('rudder'))]
        for base,key in ((MAIN_GUN,'guns'),(TUBE,'tubes')):
            parts += [(base+i,m) for i,m in enumerate(systems.get(key,()))]
        self.parts = [(key,m) for key,m in parts if m and m['hp']>0 and m['time']>0]
        self.until,self.health,self.credit = {},{},{}
        self.sent = False
        driver.modules = self

    def motion(self):
        engine,rudder = ENGINE in self.until,RUDDER in self.until
        skill = self.skills.get(20)
        power = self.engine.get('power',.4) if skill else 0.
        self.owner.power_factor = power if engine else 1.
        self.owner.engine_delay = self.engine.get('delay',1.) if engine and skill else 1.
        self.owner.rudder_factor = (1./skill['critRudderTimeCoefficient'] if skill else 0.) if rudder else 1.

    def publish(self,w,changes):
        if not changes:
            return []
        out = [select(self.owner.identity)]
        if not self.sent:
            # The client drops incremental changes until its initial
            # location array has been acknowledged. Empty means full HP.
            out.append(w.method('Vehicle','receiveHitLocationsInitialState',[[],[]]))
            self.sent = True
        for key,duration in changes:
            out.append(w.method('Vehicle','receiveHitLocationStateChange',
                                [key,packed_state(self.health.get(key,1.),duration)]))
        self.motion()
        return out+[select()]

    def repair(self,w,now,all_parts=False):
        if not self.until:
            return []
        repaired = []
        for key,end in sorted(self.until.items()):
            if all_parts or now>=end:
                del self.until[key]
                repaired.append((key,0.))
        return self.publish(w,repaired)

    def contact(self,w,now,hit):
        # No standalone proximity or splash check. Use only the segment
        # actually admitted by the hull mesh and settled as positive damage.
        start = hit.get('entry')
        if (not start or hit.get('damage',0)<=0 or hit.get('target')!=self.owner.identity
                or hit.get('kind') not in ('penetration','citadel','overpenetration')):
            return []
        end = hit.get('terminal',start)
        segment = tuple(b-a for a,b in zip(start,end))
        changes = []
        for key,part in self.parts:
            if key in self.until or not any(box_ray(b,start,segment,1.) for b in part['boxes']):
                continue
            family = ('SG' if key==RUDDER else 'engine' if key==ENGINE else
                      'GT' if key>=TUBE else 'GM')
            if part.get('armorMM') and hit.get('moduleShell'):
                shell = hit['moduleShell']
                if shell['ammoType']=='HE':
                    if shell.get('alphaPiercingHE',0.)<=part['armorMM']:
                        continue
                elif shell['ammoType']=='CS':
                    if shell['alphaPiercingCS'] < part['armorMM']:
                        continue
                elif shell['ammoType']=='AP':
                    pen = 1e-7*shell['bulletKrupp']*(shell['bulletMass']*hit['speed']**2)**.69*shell['bulletDiametr']**-1.07
                    if pen<part['armorMM']:
                        continue
            hp = self.health.get(key,1.)
            high,low = part['limits']
            at = max(0.,min(1.,(high-hp)/float(high-low))) if high!=low else 0.
            first,last = part['chance']
            chance = (first+(last-first)*at)*self.skills.get(18,{}).get('critProbCoefficient',1.)
            chance *= self.factors.get(family+'CritProb',1.)
            maximum = part['hp']*self.factors.get(family+'MaxHP',1.)
            if hit.get('owner') is not None:
                hit.setdefault('moduleHits',[]).append(family)
            self.health[key] = max(.001,hp-hit['damage']/float(maximum))
            # Same deterministic fractional progression as fire and AA.
            self.credit[key] = self.credit.get(key,0.)+max(0.,min(1.,chance))
            if self.credit[key]<1.-1.e-9:
                continue
            self.credit[key] -= 1.
            duration = part['time']*self.skills.get(2,{}).get('critTimeCoefficient',1.)
            duration *= self.factors.get(family+'RepairTime',1.)
            hit.setdefault('disabled',[]).append(family)
            self.until[key] = now+duration
            changes.append((key,duration))
        return self.publish(w,changes)
