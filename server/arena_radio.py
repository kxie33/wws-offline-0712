# coding: utf-8
"""Short, match-local conversations. No orders, spotting data or game RNG."""
import random

from arena_codec import select
from arena_effects import PLAYER


FAREWELLS = (
    u'我先回港泡茶了，谁要一杯？',
    u'这下有空看你们表演了。',
    u'今天这船底，看来又得重新刷漆了。',
    u'帮我把这局打完，我去跟船厂解释一下。',
    u'剩下的交给你们了，我在观众席加油。',
    u'下轮我一定记得多看一眼小地图。',
)
LAST_WORDS = {
    'torpedo': (u'差一点就从雷缝里钻过去了。', u'刚才那条雷，我是真没躲开。'),
    'fire': (u'火灭了，船也没了。', u'早知道留一手损管了。'),
    'flood': (u'进水太快，水泵都快冒烟了。', u'船舱里已经可以养鱼了。'),
    'ram': (u'这次靠得有点太近了。', u'两条船，愣是没给对方留条路。'),
    'bomb': (u'下次我跟紧防空船。', u'头顶这波炸弹是真准。'),
}
REPLIES = (u'放心，咱们还在打。', u'先别走，结局还没定呢。', u'看我的，争取给你个好消息。')
ROLE_REPLIES = {
    'escort': u'我还在护航，放心吧。',
    'sniper': u'我还留着一轮齐射呢。',
    'scout': u'我会多看着点前面。',
    'torpedo': u'等我找个好角度送一排雷。',
    'rush': u'看我的，这次我争取冲完还能回来。',
}


def recollection(member, afloat):
    """Only recall a past sortie of this same recruit, never a reused seat."""
    last = member.get('lastSortie') or {}
    if not last:
        return None
    if last.get('jointKills'):
        return (u'上回和舰长一起拿下了目标，这把再配合一次。' if afloat else
                u'上回跟舰长合力打沉了敌舰，这次得靠你们了。')
    if last.get('kills',0)>=2:
        return (u'上回我击沉了%d艘，这局再努努力。'%last['kills'] if afloat else
                u'上回还能击沉%d艘，这回先坐观众席了。'%last['kills'])
    if last.get('outcome')=='win':
        return (u'上回跟舰长一起赢了，再争取一场。' if afloat else
                u'咱们上次赢了，这次也加油啊。')
    if last.get('outcome')=='loss':
        return (u'上回没赢，这次想把场子找回来。' if afloat else
                u'上回输得不甘心，这把替我争口气。')
    return None


class FleetChat(object):
    """Two exchanges at most. Only a fresh sinking may start one."""
    def __init__(self, objectives, seed):
        self.operation = bool(getattr(objectives,'newport',False) or hasattr(objectives,'op'))
        self.members = getattr(objectives,'division',None) or {}
        self.rng = random.Random(seed)
        self.seen, self.speakers, self.lines = set(), set(), set()
        self.pending = None
        self.exchanges = 0
        self.poll = self.quiet_until = self.next_exchange = 0.

    def quiet(self, now):
        self.quiet_until = max(self.quiet_until,now+7.)

    def eligible(self, s):
        return (s.identity!=PLAYER and s.identity not in self.speakers and
                not (self.operation and s.team) and not getattr(s,'reserve',False) and
                s.ship.get('species')!='Auxiliary' and s.name not in (':Repair:',':Romeo:',':Flagship:') and
                not getattr(s,'detained',False) and
                not any(s.ship.get(k) for k in ('transport','escort_only','anchored')))

    def line(self, s, cause, prior):
        member = self.members.get(s.identity,{})
        reply = prior is not None
        if reply and prior==FAREWELLS[0]:
            return self.rng.choice((u'给我留一杯，不加糖。',u'等我打完再喝，别放凉了。'))
        memory = recollection(member,reply)
        if memory and memory not in self.lines:
            return memory
        if reply:
            role = ROLE_REPLIES.get(member.get('role'))
            if role and self.rng.random()<.6:
                return role
            pool = REPLIES
        else:
            if cause in ('ship','airTorpedo'):
                cause = 'torpedo'
            pool = LAST_WORDS[cause]+FAREWELLS[:2] if cause in LAST_WORDS else FAREWELLS
        options = [line for line in pool if line not in self.lines]
        return self.rng.choice(options) if options else None

    def tick(self, now, fleet, w):
        if now<self.poll or (self.exchanges>=2 and not self.pending):
            return []
        self.poll = now+1.
        fresh = set(fleet.finisher)-self.seen
        self.seen.update(fresh)
        if not self.pending and now>=self.next_exchange:
            candidates = [fleet.ships[k] for k in sorted(fresh) if k in fleet.ships
                          and fleet.ships[k].hp<=0 and self.eligible(fleet.ships[k])]
            if candidates:
                clan = [s for s in candidates if s.identity in self.members]
                speaker = self.rng.choice(clan or candidates)
                self.pending = (now+self.rng.randint(3,6),speaker.identity,None)
        if not self.pending:
            return []
        when,key,prior = self.pending
        if now<max(when,self.quiet_until):
            return []
        self.pending = None
        s = fleet.ships.get(key)
        if now>when+15. or not s or not self.eligible(s) or (s.hp>0)!=(prior is not None):
            return []
        text = self.line(s,fleet.finisher.get(key,''),prior)
        if not text:
            return []
        self.speakers.add(key)
        self.lines.add(text)
        if prior is None:
            self.exchanges += 1
            self.next_exchange = now+self.rng.randint(55,95)
            friends = [a for a in fleet.living(s.team) if self.eligible(a)]
            clan = [a for a in friends if a.identity in self.members]
            if friends and (clan or text==FAREWELLS[0] or self.rng.random()<.8):
                other = self.rng.choice(clan or friends)
                self.pending = (now+self.rng.randint(4,8),other.identity,text)
        channel = 'offline_fleet_all' if s.team else 'offline_fleet_team'
        name = s.name.encode('utf-8') if isinstance(s.name,unicode) else s.name
        return [select(),w.method('Avatar','onChatMessage',[0,channel,text.encode('utf-8'),name])]
