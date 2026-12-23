"""Individual orders for the Ocean operation, kept off shared ship templates."""
from __future__ import print_function
import math
import random
from arena_effects import distance, direction, shift, PLAYER
from arena_ballistics import METRES_PER_UNIT

KM=1000./METRES_PER_UNIT
ROLES={'Destroyer':('balanced','rush','torpedo','scout'),
       'Cruiser':('balanced','escort','hunter','kite'),
       'Battleship':('balanced','push','sniper','line')}
WEIGHTS={'Destroyer':(45,20,20,15),'Cruiser':(40,20,20,20),'Battleship':(40,25,20,15)}
CHARGE=('rush','push')


def eligible(s):
    return (s.identity not in (PLAYER,1008) and s.ship.get('species') in ROLES
            and not any(s.ship.get(k) for k in ('anchored','escort_only','transport')))


def assign(group,rng,forced=None):
    """One draw per identity. Limit extreme orders separately for each wave."""
    forced=forced or {}
    sailors=[s for s in group if eligible(s)]
    rng.shuffle(sailors)
    sailors.sort(key=lambda s:s.identity not in forced)
    counts={}
    for s in sailors:
        kind=s.ship['species']
        role=forced.get(s.identity)
        if role not in ROLES[kind]:
            roll=rng.randrange(100)
            for role,weight in zip(ROLES[kind],WEIGHTS[kind]):
                roll-=weight
                if roll<0:
                    break
            if (counts.get(role,0)>=(1 if role=='sniper' else 2) or
                    (role in CHARGE and sum(counts.get(k,0) for k in CHARGE)>=2) or
                    sum(v for k,v in counts.items() if k!='balanced')>=len(sailors)-2):
                role='balanced'
        counts[role]=counts.get(role,0)+1
        s.ocean=Pilot(role,s,s.identity in forced)
    print('ocean roles',','.join('%d=%s'%(s.identity,s.ocean.role) for s in sailors))


class Pilot(object):
    def __init__(self,role,s,wingman=False):
        self.role=role
        self.wingman=wingman
        self.focus=self.partner=None
        self.retarget=self.next_run=self.run_until=self.withdraw_until=0.
        self.side=s.standoff.side
        self.reach=(s.ship.get('guns') or {}).get('distance',8.*KM)
        self.torp=max([x['ammo']['range'] for x in s.torpedoes.launchers] or [0.])

    def target(self,now,s,known,normal):
        preferred={'hunter':'Destroyer','sniper':'Battleship','torpedo':'Battleship'}.get(self.role)
        if not preferred:
            return normal
        # Only override for a visible target inside actual gun range.
        if now<self.retarget:
            return next((v for v in known if v.identity==self.focus
                         and distance(s.position,v.position)<=self.reach),normal)
        options=[v for v in known if v.ship['species']==preferred and
                 1.<distance(s.position,v.position)<=self.reach]
        if options:
            normal=min(options,key=lambda v:distance(s.position,v.position))
        self.focus=normal.identity if normal else None
        self.retarget=now+12. if normal else now
        return normal

    def formation(self,s,allies,station):
        anchors=[a for a in allies if a is not s and a.ship['species']=='Battleship']
        if self.wingman and self.role=='escort':
            # A recruited escort screens the player, even on a non-battleship.
            anchors=[a for a in allies if a.identity==PLAYER] or anchors
        if self.role=='line':
            # The first ship in a line leads instead of following its follower.
            anchors=[a for a in anchors if a.identity<s.identity or
                     getattr(getattr(a,'ocean',None),'role',None)!='line']
        if not anchors:
            return None
        anchor=next((a for a in anchors if a.identity==self.partner),None)
        if not anchor:
            anchor=min(anchors,key=lambda a:distance(s.position,a.position))
            self.partner=anchor.identity
        heading=anchor.yaw if anchor.speed>2 else direction(anchor.position,station)
        offset=(-75.,self.side*46.) if self.role=='line' else (60.,self.side*70.)
        point=shift(anchor.position,heading,*offset)
        if distance(s.position,point)<45.:
            # Keep a lead on the moving station instead of turning back to the
            # mission waypoint as soon as the ship reaches its formation slot.
            return shift(point,heading,65.),max(.48,min(.86,anchor.speed/s.maximum))
        return point,.87

    def helm(self,now,s,target,known,fleet,station):
        # The shared steering layer retains the final say on traffic and boundaries.
        role=self.role
        allies=fleet.living(s.team)
        escort=self.formation(s,allies,station) if role in ('escort','line') else None
        if target is None:
            if escort:
                return escort
            if role=='scout' and distance(s.position,station)>75.:
                return station,.97
            return None
        nearest=min(known,key=lambda a:distance(s.position,a.position))
        near=distance(s.position,nearest.position)
        gap=distance(s.position,target.position)
        bearing=direction(s.position,target.position)
        friends=sum(a is not s and distance(s.position,a.position)<6.*KM for a in allies)
        close=sum(distance(s.position,v.position)<7.*KM for v in known)
        danger=s.hp<.32*s.full or close>=friends+3
        if near<4.5*KM and (danger or (role=='rush' and near<3.5*KM)):
            self.run_until=0.
            self.withdraw_until=now+16.
        if now<self.withdraw_until and near<6.*KM:
            away=direction(nearest.position,s.position)
            return shift(s.position,away+self.side*.48,90.),.95
        if escort and near>4.5*KM:
            return escort
        # Stay on the operation route until contact. Do not chase to a map edge.
        if gap>self.reach or (distance(s.position,station)>12.*KM and
                             distance(target.position,station)>distance(s.position,station)):
            return None
        if role=='rush':
            if (now>=self.next_run and 4.*KM<gap<7.*KM and s.hp>=.6*s.full
                    and close<=2 and friends):
                self.run_until,self.next_run=now+32.,now+90.
            if now<self.run_until:
                if not danger and friends and close<=2 and s.hp>=.6*s.full and near>3.5*KM:
                    return shift(s.position,bearing+self.side*.34,90.),.96
                self.run_until=0.
            return None
        if role=='torpedo' and not self.torp:
            return None
        if role=='hunter' and target.ship['species']!='Destroyer':
            return None
        if role in ('line','escort') and near>4.5*KM:
            return None
        desired={'torpedo':.78*self.torp,'scout':6.5*KM,'hunter':4.8*KM,
                 'kite':9.*KM,'push':4.5*KM,'sniper':10.5*KM,
                 'line':6.*KM,'escort':5.5*KM}[role]
        desired=min(.82*self.reach,max(3.8*KM,desired))
        if danger:
            desired=max(desired,min(7.5*KM,.85*self.reach))
        if gap>desired+1.8*KM:
            if role in ('push','hunter','scout'):
                return shift(s.position,bearing+self.side*.19,90.),.93
            return None
        # Tangential fire along a stable flank, gradually turning out when too close.
        angle=math.pi/2+max(-.65,min(1.12,(desired-gap)/(2.2*KM)))
        return shift(s.position,bearing+self.side*angle,90.),s.standoff.speed
