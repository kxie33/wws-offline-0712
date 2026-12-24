# coding: utf-8
"""Paced team radio and local battle conversations, independent of combat RNG."""
import random

import arena_commands as commands
import arena_dialogue as dialogue
from arena_codec import select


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


def message(w,s,text):
    channel = 'offline_fleet_all' if s.team else 'offline_fleet_team'
    name = s.name.encode('utf-8') if isinstance(s.name,unicode) else s.name
    return [select(),w.method('Avatar','onChatMessage',[0,channel,text.encode('utf-8'),name])]


class FleetChat(object):
    def __init__(self, objectives, seed):
        self.operation = bool(getattr(objectives,'newport',False) or hasattr(objectives,'op'))
        self.members = getattr(objectives,'division',None) or {}
        self.rng = random.Random(seed)
        self.seen, self.speakers, self.lines, self.topics = set(), set(), set(), set()
        self.pending = self.request = None
        self.exchanges = self.spoken = 0
        self.limit = self.rng.randint(4,9)
        self.poll = self.quiet_until = self.next_exchange = 0.
        self.next_order = self.next_cancel = self.next_answer = self.mission_until = 0.
        self.typed_order = False
        self.last_answer = None

    def quiet(self, now):
        self.quiet_until = max(self.quiet_until,now+7.)

    def announcement(self, now):
        self.mission_until=now+5.
        self.quiet(now)

    def command(self, duel, cmd, first, second):
        self.quiet(duel.clock)
        request=commands.intent(cmd,first,second,duel.fleet)
        if request:
            self.schedule(duel.clock,*request)

    def chat(self, now, text, channel='battle_team'):
        order=dialogue.order(text)
        if order:
            if channel!='battle_team':
                return
            action,option=order
            key=commands.PLAYER if action in ('cover','smoke') else option
            self.schedule(now,action,key,typed=True)
            return
        kind=dialogue.topic(text)
        if kind:
            self.schedule(now,kind,None)

    def schedule(self,now,kind,key,typed=False):
        if kind=='cancel':
            # A quick correction can supersede a queued salvo, never a smoke request.
            if now<self.next_cancel or (self.request and self.request[1]=='smoke'):
                return
            self.next_cancel=now+4.
        elif kind in commands.TACTICAL:
            if now<self.next_order:
                return
            self.next_order=now+4.
            self.next_cancel=now
        else:
            if now<self.next_answer or self.request:
                return
            self.next_answer=now+self.rng.randint(6,10)
        self.quiet(now)
        self.typed_order=typed
        self.request=(now+self.rng.uniform(.6,1.6),kind,key)

    def answer(self,now,fleet,w,duel):
        when,kind,key=self.request
        if now<when:
            return []
        tactical=kind in commands.TACTICAL
        if not tactical and now<self.mission_until:
            return []
        self.request=None
        if now>when+8.:
            return []
        if self.typed_order and kind!='sitrep':
            def report(s,result,species,km):
                return message(w,s,dialogue.report(result,species,km))
            return commands.respond(duel,kind,key,self.members,report)
        if tactical:
            return commands.respond(duel,kind,key,self.members)
        allies=[s for s in fleet.living(0) if commands.available(s)]
        veterans=[s for s in allies if self.members.get(s.identity,{}).get('lastSortie')]
        if not allies or (kind=='memory' and not veterans):
            return []
        if kind=='memory':
            s=self.rng.choice(veterans)
            last=self.members[s.identity]['lastSortie']
            text=recollection(self.members[s.identity],True)
            if not text:
                text=u'上次一起出战，我打了%d伤害。'%last.get('damage',0)
        else:
            clan=[s for s in allies if s.identity in self.members]
            s=self.rng.choice(clan or allies)
            if kind=='sitrep':
                damage=sum(sum(hits.values()) for (owner,_),hits in fleet.damage.items()
                           if owner==s.identity)
                text=u'我这边耐久 %d/%d，本局伤害 %d，击沉 %d 艘。'%(
                    s.hp,s.full,damage,fleet.kills[s.identity])
            else:
                text=self.rng.choice([t for t in dialogue.ANSWERS[kind] if t!=self.last_answer])
        self.last_answer=text
        self.quiet(now)
        return message(w,s,text)

    def eligible(self, s):
        return (s.identity not in self.speakers and not (self.operation and s.team)
                and commands.available(s))

    def opening(self,s,cause):
        memory=recollection(self.members.get(s.identity,{}),False)
        if memory and memory not in self.lines and 'watch' not in self.topics:
            return 'watch',memory
        cause=dialogue.CAUSE.get(cause)
        pool=[k for k in dialogue.GENERAL if k not in self.topics]
        if cause and cause not in self.topics and self.rng.random()<.68:
            kind=cause
        else:
            kind=self.rng.choice(pool or dialogue.GENERAL)
        options=[t for t in dialogue.TOPICS[kind][0] if t not in self.lines]
        return kind,self.rng.choice(options) if options else None

    def reply(self,s,kind):
        member=self.members.get(s.identity,{})
        if kind in ('watch','seats'):
            memory=recollection(member,True)
            if memory and memory not in self.lines:
                return memory
            role=dialogue.ROLE_REPLIES.get(member.get('role'))
            if role and self.rng.random()<.75:
                return self.rng.choice(role)
        return self.rng.choice(dialogue.TOPICS[kind][1])

    def tick(self, now, fleet, w, duel=None):
        if self.request:
            answer=self.answer(now,fleet,w,duel)
            if answer:
                return answer
        if now<self.poll or self.spoken>=self.limit:
            return []
        self.poll=now+1.
        fresh=set(fleet.finisher)-self.seen
        self.seen.update(fresh)
        if not self.pending and now>=self.next_exchange:
            candidates=[fleet.ships[k] for k in sorted(fresh) if k in fleet.ships
                        and fleet.ships[k].hp<=0 and self.eligible(fleet.ships[k])]
            if candidates:
                clan=[s for s in candidates if s.identity in self.members]
                speaker=self.rng.choice(clan or candidates)
                self.pending=(now+self.rng.randint(3,6),speaker.identity,None)
        if not self.pending:
            return []
        when,key,prior=self.pending
        if now<max(when,self.quiet_until):
            return []
        self.pending=None
        s=fleet.ships.get(key)
        if now>when+15. or not s or not self.eligible(s) or (s.hp>0)!=(prior is not None):
            return []
        self.speakers.add(key)
        if prior is None:
            kind,text=self.opening(s,fleet.finisher.get(key,''))
            self.topics.add(kind)
            self.exchanges+=1
            self.next_exchange=now+self.rng.randint(38,94)
            friends=[a for a in fleet.living(s.team) if self.eligible(a)]
            clan=[a for a in friends if a.identity in self.members]
            if self.spoken+1<self.limit and friends and (clan or kind=='tea' or self.rng.random()<.8):
                other=self.rng.choice(clan or friends)
                self.pending=(now+self.rng.randint(4,8),other.identity,kind)
        else:
            text=self.reply(s,prior)
        if not text or text in self.lines:
            return []
        self.lines.add(text)
        self.spoken+=1
        return message(w,s,text)
