"""1219756 Avatar commands. Always use avatar IDs on the wire and ship IDs in combat."""
import struct

from arena_codec import select
from arena_effects import PLAYER, distance


# QuickCommandConstants.QuickCMDConsts and TargetTypes in build 1219756.
COMMANDS = (None, 'map', 'tactic', 'support', 'sos', 'yes', 'no', 'gg',
            'luck', 'caramba', 'thanks', 'air_defence', 'back', 'vision', 'smoke')
SHIP, EMPTY = 0, 100
AYE, NEGATIVE = 5, 6
TACTICAL = ('focus','cover','smoke','hunt','cancel')


def decode_chat(raw):
    """Avatar.chatMessage has two length-prefixed strings, including the FF form."""
    fields=[]
    at=0
    for _ in range(2):
        if at>=len(raw):
            return None
        size=ord(raw[at])
        at+=1
        if size==255:
            if at+3>len(raw):
                return None
            size=struct.unpack('<I',raw[at:at+3]+'\0')[0]
            at+=3
        if not 0<size<=1024 or at+size>len(raw):
            return None
        fields.append(raw[at:at+size])
        at+=size
    if at!=len(raw):
        return None
    channels=('battle_team','battle_common','battle_prebattle')
    if fields[0] not in channels:
        fields.reverse()
    if fields[0] not in channels:
        return None
    try:
        text=fields[1].decode('utf-8').strip()
    except UnicodeDecodeError:
        return None
    if not text or any(ord(c)<32 for c in text):
        return None
    return fields[0],text


def intent(cmd,kind,identity,fleet):
    if not 0<cmd<len(COMMANDS):
        return None
    action=COMMANDS[cmd]
    if action=='tactic':
        if kind!=SHIP:
            return None
        target=next((s for s in fleet.living() if s.avatar==identity),None)
        if target is None or getattr(target,'detained',False):
            return None
        return ('focus' if target.team else 'cover',target.identity)
    if action in ('support','sos'):
        return 'cover',PLAYER
    if action in ('smoke','luck','thanks','gg'):
        return action,PLAYER
    return None


def available(s):
    return (s.identity!=PLAYER and not getattr(s,'reserve',False) and
            not getattr(s,'detained',False) and s.ship.get('species')!='Auxiliary' and
            s.name not in (':Repair:',':Romeo:',':Flagship:') and
            not any(s.ship.get(k) for k in ('transport','escort_only','anchored')))


def acknowledge(w,actor,ok):
    # A single team reply, without reusing a target from the player's command.
    args=[False,actor.avatar,AYE if ok else NEGATIVE,EMPTY,0]
    return [select(),w.method('Avatar','receive_CommonCMD',args)]


def reachable(duel,s,target):
    guns=s.ship.get('guns')
    return (guns and 1.<distance(s.position,target.position)<=guns['distance'] and
            duel.sight.in_view(s,target) and s.blocked_until.get(target.identity,0.)<=duel.clock)


def on_mission(duel,s):
    mission=getattr(duel,'objectives',None)
    if not getattr(mission,'scripted',False):
        return False
    if mission.stopped(s):
        return True
    known=[e for e in duel.fleet.hostiles(s.identity)
           if duel.sight.is_spotted(s.team,e) and duel.sight.in_view(s,e)]
    return mission.priority(s,known) is not None


def respond(duel,action,key,members,report=None):
    fleet=duel.fleet
    player=fleet.ships[PLAYER]
    anchor=fleet.ships.get(key) if action in ('focus','cover','smoke') else player
    if (not anchor or anchor.hp<=0 or getattr(anchor,'reserve',False) or
            getattr(anchor,'detained',False) or player.hp<=0):
        return []
    allies=[s for s in fleet.living(0) if available(s)]
    if not allies:
        return []
    allies.sort(key=lambda s:(s.identity not in members,distance(s.position,anchor.position)))

    def reply(s,result,target=None):
        if report:
            km=distance(player.position,target.position)*.03 if target else None
            return report(s,result,target.ship['species'] if target else None,km)
        return acknowledge(duel.w,s,result in ('focus','smoke'))

    if action=='help':
        return reply(allies[0],'help')
    if action=='cancel':
        for s in allies:
            s.radio_focus=None
        return reply(allies[0],'cancel')
    if action=='status':
        contacts={e.identity:e for e in fleet.hostiles(PLAYER)}
        for s in allies:
            if s.radio_focus:
                identity,until=s.radio_focus
                target=contacts.get(identity)
                if (duel.clock<until and target and duel.sight.is_spotted(0,target)
                        and reachable(duel,s,target) and not on_mission(duel,s)):
                    return reply(s,'status',target)
        return reply(allies[0],'idle')
    if action=='smoke':
        if duel.smoke.contains(anchor.position):
            return reply(allies[0],'screened') if report else []
        for s in allies:
            smoke=s.smoke_ai
            if (smoke and distance(s.position,anchor.position)<=smoke.spec['radius']
                    and not on_mission(duel,s)):
                packets=smoke.release(duel,s)
                if packets:
                    return packets+reply(s,'smoke')
        return reply(allies[0],'no_smoke')
    if action=='focus':
        if not anchor.team or not duel.sight.is_spotted(0,anchor):
            return []
        targets=[anchor]
    elif action=='hunt':
        targets=[e for e in fleet.hostiles(PLAYER)
                 if (key in ('nearest','weak') or e.ship['species']==key)
                 and duel.sight.is_spotted(0,e)]
        targets.sort(key=lambda e:(float(e.hp)/e.full if key=='weak' else 0,
                                   distance(e.position,player.position),e.identity))
    elif action=='cover':
        targets=[e for e in fleet.hostiles(PLAYER) if distance(e.position,anchor.position)<=12./.03
                 and duel.sight.is_spotted(0,e)]
        targets.sort(key=lambda e:distance(e.position,anchor.position))
    else:
        return []
    if not targets:
        return reply(allies[0],'no_threat' if action=='cover' else 'no_contact')
    # Fire support never diverts an escort, changes a route or steers torpedoes.
    # Only replace a previous order when at least one gunner can take the new one.
    free=[s for s in allies if s is not anchor and s.ship.get('guns') and not on_mission(duel,s)]
    for target in targets:
        ready=[s for s in free if reachable(duel,s,target)]
        if ready:
            for s in allies:
                s.radio_focus=None
            for s in ready[:2]:
                s.radio_focus=(target.identity,duel.clock+18.)
            return reply(ready[0],'focus',target)
    return reply(allies[0],'unavailable')
