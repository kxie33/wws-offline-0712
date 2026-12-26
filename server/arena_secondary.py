"""Native secondary batteries, timers and shot trails in the Ocean match."""
import math
from arena_codec import select
from arena_effects import client_mount, distance, direction, shift, PLAYER, BOT


def secondary_clear(owner,point,smoke,gun=None):
    """Team spotting and a ship's own clear line to a target are separate."""
    terrain = owner.terrain
    if terrain is None and not smoke.puffs:
        return True
    start = owner.position
    if gun:
        across,along = gun['visualSlot'][:2]
        start = shift(start,owner.yaw,along,across,1.3)
    else:
        start = (start[0],2.,start[2])
    end = (point[0],2.,point[2])
    return not ((smoke.puffs and smoke.blocks(start,end)) or
                (terrain is not None and terrain.blocks(start,end)))


def secondary_unlock(w,key):
    # A team contact can retain its map marker. In that case the client
    # never receives a disappearance, so release this priority explicitly.
    return [select(),w.method('Avatar','onChatMessage',[0,'offline_atba_clear','',str(key)])]


def secondary_can_fire(owner,gun,target,aim,smoke):
    if not slot_visible(gun,math.degrees(direction(owner.position,aim)-owner.yaw)):
        return False
    if not secondary_clear(owner,target.position,smoke,gun):
        return False
    return aim==target.position or secondary_clear(owner,aim,smoke,gun)


def _contains(angle,lo,hi):
    """Client intervals can wrap at the back of the visual or use 0..360."""
    return hi-lo>=360. or (angle-lo)%360. <= (hi-lo)%360.


def slot_visible(slot, angle):
    # Matrix row 3 places this individual effect on the mesh. Row 2
    # supplies its local rotation; the client sector is relative to that.
    visual = slot.get('visualSlot')
    if visual is None:
        return False
    across,along,rotation,lo,hi = visual[:5]
    if across and across*math.sin(math.radians(angle))<=1.e-8:
        return False
    local = angle-rotation
    return (_contains(local,lo,hi) and
            not any(_contains(local,a,b) for a,b in visual[5:]))


def secondary_targets(owner,target,guns,gap,mods):
    if target is None or gap<=1.:
        return [0]*len(guns)
    scale = mods.get('GSMaxDist',1.)
    angle = math.degrees(direction(owner.position,target.position)-owner.yaw)
    return [target.identity if gap<=g['distance']*scale and slot_visible(g,angle) else 0 for g in guns]


def client_targets(guns, active):
    """Keep simulation timers independent and send exactly one target per model slot."""
    if not guns or 'clientBarrels' not in guns[0]:
        return active
    if not guns[0]['clientBarrels']:
        return []
    targets = [0]*len(guns[0]['clientBarrels'])
    for i, target in enumerate(active):
        if target:
            targets[client_mount(guns[i], i)] = target
    return targets


def secondary_animation(w, owner, mask):
    # The client unpacks a UINT32 bit set, unlike the per-trail slot index.
    # Zero means no animation and 3 means slots 0 and 1, not slot 3.
    if not mask:
        return []
    return [select(owner),w.method('Vehicle','shootATBAGuns',[mask]),select()]


class SecondaryBatteries(object):
    def __init__(self, duel, ship, bot):
        self.duel = duel
        self.guns = {PLAYER:ship['secondaries'],BOT:bot['secondaries']}
        self.ready = {key:[0.]*len(guns) for key,guns in self.guns.items()}
        self.targets = {key:[0]*len(guns) for key,guns in self.guns.items()}

    def tick(self):
        d, out = self.duel, []
        for owner,target in ((d.player,d.bot),(d.bot,d.player)):
            key = owner.identity
            guns = self.guns[key]
            if not guns:
                continue
            gap = distance(owner.position,target.position)
            enabled = (d.aa and bool(d.sight.flags(d.bot,d.player,d.sight.own_planes()))) if key==PLAYER else d.sight.can_see_player()
            if key == BOT and getattr(d,'passive_target',False):
                enabled = False
            if (enabled or key==PLAYER and d.secondary_goal) and not secondary_clear(owner,target.position,d.smoke):
                enabled = False
                if key==PLAYER and d.secondary_goal:
                    out += secondary_unlock(d.w,d.secondary_goal)
                    d.secondary_goal = 0
            # Range, reload, shell and barrel count come from the fitted hull.
            mods = d.xi.secondary_modifiers() if key==PLAYER else {}
            if key==PLAYER and 26 in d.skills and d.secondary_goal!=target.identity:
                enabled = False
            active = secondary_targets(owner,target if enabled else None,guns,gap,mods)
            if active != self.targets[key]:
                self.targets[key] = active
                visual_targets = client_targets(guns,active)
                if visual_targets:
                    out += [select(key),d.w.property('Vehicle','atbaTargets',visual_targets),select()]
            mask, trails = 0, []
            for i,g in enumerate(guns):
                if not active[i] or self.ready[key][i] > d.clock:
                    continue
                aim = target.projected(gap*30./(g['ammo'][0][1]*2.75))
                if not secondary_can_fire(owner,g,target,aim,d.smoke):
                    continue
                factor = d.player_reload() if key==PLAYER else owner.reload_factor
                self.ready[key][i] = d.clock+g['delay']*factor*mods.get('GSShotDelay',1.)
                if g.get('clientBarrels') != []:
                    mask |= 1 << client_mount(g,i)
                # Match the short arcade encounter's main battery budget.
                # Limit points per confirmed hull contact without changing
                # the fitted collision mesh or native effect timing.
                total = sum(min(4.,x['barrels'])/x['delay'] for x in guns)
                health = d.enemy_full if key==PLAYER else d.full
                power = min(g['power'],max(1,int(health*.001/total)))
                trails += d.effects.shells(d.clock,owner,aim,g,0,[0],power,secondary=i,modifiers=mods,
                                           target_shift=d.target_shift[target.identity])
            out += secondary_animation(d.w,key,mask)
            out += trails
        return out
