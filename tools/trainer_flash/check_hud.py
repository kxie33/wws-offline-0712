"""Standalone Python 2 check of the in-battle help and input paths."""
import sys


class Obj(object):
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class PlayerAvatar(object):
    def onChatMessage(self, *args):
        return 'forwarded'

    def onLeaveWorld(self):
        return 'left'

    def sendBattleCommonChatMessage(self, msg):
        sent.append(msg)
        return True

    sendBattleTeamChatMessage = sendBattlePrebattleChatMessage = sendBattleCommonChatMessage


def onBattleChatMessage(sender, name, text, channel, extra):
    assert sender==0 and channel=='battle_team'
    messages.append(text.decode('utf8'))


keys = Obj()
for i, key in enumerate(list('0123456789JPH')+['MINUS','LALT']):
    setattr(keys,'KEY_'+key,i)
sys.modules['Keys'] = keys
sys.modules['BigWorld'] = Obj(time=lambda:2.,callback=lambda *a:1,cancelCallback=lambda n:None,
                              isKeyDown=lambda key:key==keys.KEY_LALT)
sent,messages,actions = [],[],[]
execfile('tools/trainer_hud.py')
a = PlayerAvatar()
a.battleStarted = a.isAlive = True
a.cell = Obj(useConsumable=actions.append)
a.getOwnVehicle = lambda:None
a.onChatMessage(0,'offline_trainer','','0|11|100|100|123|0')
_tr_loop(a)
assert 'cheat_help' in messages[-1]
for send in (a.sendBattleCommonChatMessage,a.sendBattlePrebattleChatMessage,a.sendBattleTeamChatMessage):
    messages[:] = []
    send(' CHEAT_HELP ')
    send(u'/cheat_help')
    assert len(messages)==10 and not sent
    assert send('hello') and sent.pop()=='hello'
messages[:] = []
event = Obj(key=keys.KEY_J,isKeyDown=lambda:True,isRepeatedEvent=lambda:False)
assert a._trainer_key(event) and len(messages)==5 and not actions
_tr_press(a,15)
messages[:] = []
a.sendBattleTeamChatMessage('cheat_help')
assert len(messages)==5
_tr_press(a,2)
assert actions==[112]
a.onChatMessage(0,'offline_trainer','','4|2|100|100|123|0')
a.sendBattleTeamChatMessage('cheat_help')
assert len(messages)==11 and _tr_labels[2] in messages[-1]
assert a.onChatMessage(0,'offline_xi','','')=='forwarded'
assert a.onLeaveWorld()=='left'
print 'OK local-only chat help, shortcuts, active state and cleanup'
