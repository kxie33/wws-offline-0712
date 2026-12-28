# -*- coding: utf-8 -*-
# Runtime module loaded inside the offline Avatar namespace.
import BigWorld as _tw
import Keys as _tk

_tr_chat = PlayerAvatar.onChatMessage
_tr_leave = PlayerAvatar.onLeaveWorld
_tr_prefs = [False,True,0]
_tr_keys = dict((getattr(_tk,'KEY_'+str(i),-100-i),i) for i in range(10))
_tr_auto = 13
_tr_keep = (2,4,7,8,9,10)
_tr_toggles = _tr_keep+(_tr_auto,)
_tr_keys.update({getattr(_tk,'KEY_MINUS',-20):10,_tk.KEY_B:_tr_auto,_tk.KEY_J:16,_tk.KEY_P:14,_tk.KEY_H:15})
_tr_labels = (u'持续修改已关闭',u'生命值已回满',u'无敌',u'维修完成',u'快速装填',u'装填完成',u'机库已补满',u'快速整备',u'无限消耗品',u'主炮精准',u'快速转炮',u'就绪',u'当前舰船没有机库',u'自动战斗',u'本舰不支持自动战斗')



def _tr_line(text):
    onBattleChatMessage(0,'Trainer',text.encode('utf-8') if isinstance(text,unicode) else text,'battle_team',None)


def _tr_help(a):
    for line in (u'Alt+6 补满机库 | 7 飞机整备 -90%' if getattr(a,'_tr_cv',False) else
                 u'Alt+B 自动战斗、规避和选弹（仅本局，再按接管）',
                 u'Alt+1 回满血量 | 2 无敌 | 3 修复、灭火、排水',
                 u'Alt+4 装填时间 -90% | 5 立即装填 | 8 无限消耗品、无冷却',
                 u'Alt+9 主炮散布 -90% | 减号 转炮速度 +300%',
                 u'Alt+0 全关 | P 跨局保持 | H 提示 | J 帮助'):
        _tr_line(line)
    active = [_tr_labels[i] for i in _tr_toggles if getattr(a,'_tr_mask',0)&(1<<i)]
    if active:
        _tr_line(u'已开启：'+u'、'.join(active))


def _tr_chat_handler(original):
    def send(self,msg):
        if isinstance(msg,basestring) and msg.strip().lower() in ('cheat_help','/cheat_help'):
            _tr_help(self)
            return
        return original(self,msg)
    return send


for _tr_method in ('sendBattleTeamChatMessage','sendBattleCommonChatMessage','sendBattlePrebattleChatMessage'):
    if hasattr(PlayerAvatar,_tr_method):
        setattr(PlayerAvatar,_tr_method,_tr_chat_handler(getattr(PlayerAvatar,_tr_method)))


def _tr_msg(a,text):
    if _tr_prefs[1] and a.battleStarted:
        _tr_line(text)


def _tr_sync(a,action):
    v = a.getOwnVehicle()
    if v is None:
        return
    for name in ('artillery','torpedoes'):
        bank = getattr(v.components,name,None)
        guns = getattr(bank,'guns',()) or ()
        if hasattr(guns,'itervalues'):
            guns = guns.itervalues()
        for gun in guns:
            if action==5:
                gun.shooter.setReloadPart(1.)
            if name=='artillery':
                r = getattr(gun,'rotator',None)
                if r is not None and hasattr(r,'yawSpeed'):
                    if a._tr_mask & 1024:
                        if id(r) not in a._tr_rot:
                            a._tr_rot[id(r)] = (r,r.yawSpeed)
                            r.yawSpeed *= 4.
                    elif id(r) in a._tr_rot:
                        r.yawSpeed = a._tr_rot.pop(id(r))[1]
    if a._tr_cv and (a._tr_mask & 128 or action in (0,7)):
        hangar = a.planesManager.boardService.hangar
        for worker in hangar.workers:
            if not worker.squadron or not worker.preparationTime:
                continue
            old = worker.preparationTime
            fast = bool(a._tr_mask & 128)
            if fast and a._tr_workers.get(id(worker))!=old:
                worker.preparationTime = old*.1
                a._tr_workers[id(worker)] = worker.preparationTime
            elif not fast and a._tr_workers.pop(id(worker),None)==old:
                worker.preparationTime = old*10.
            if old!=worker.preparationTime:
                now = _tw.time()
                worker.startTime = now-(now-worker.startTime)*worker.preparationTime/old
    if a._tr_mask & 256 or a._tr_ammo:
        import mbea0a802 as api
        for k,item in v.components.consumables.consumablesDict.items():
            if a._tr_mask & 256:
                if k not in a._tr_ammo:
                    a._tr_ammo[k] = item.numConsumables
                    if item.numConsumables>=0:
                        v.increaseConsumableCount(k,99-item.numConsumables)
                if item.state in (api.ConsumableStates.RELOAD,api.ConsumableStates.NO_AMMO):
                    job = getattr(item,'_varyId',None)
                    if job is not None:
                        api.Vary.stop(job)
                    item.setReady()
                if 0<=item.numConsumables<90:
                    v.increaseConsumableCount(k,99-item.numConsumables)
            elif k in a._tr_ammo:
                count = a._tr_ammo.pop(k)
                if count>=0:
                    v.increaseConsumableCount(k,count-item.numConsumables)


def _tr_press(a,code):
    if not a.battleStarted or not a.isAlive or not getattr(a,'_offline_xi_top',True):
        return
    now = _tw.time()
    if now-a._tr_pressed.get(code,-10.)<.24:
        return
    a._tr_pressed[code] = now
    if code==16:
        _tr_help(a)
    elif code in (14,15):
        i = code-14
        _tr_prefs[i] = not _tr_prefs[i]
        if i==0:
            _tr_prefs[2] = a._tr_mask & ~(1<<_tr_auto) if _tr_prefs[0] else 0
        _tr_line((u'跨战斗保持' if i==0 else u'快捷键提示')+(u' 已开启' if _tr_prefs[i] else u' 已关闭'))
    else:
        a.cell.useConsumable(110+code)


def _tr_alt():
    return _tw.isKeyDown(_tk.KEY_LALT) or _tw.isKeyDown(getattr(_tk,'KEY_RALT',_tk.KEY_LALT))


def _tr_key(a,event):
    code = _tr_keys.get(event.key)
    if not getattr(a,'_tr_live',False) or code is None or not _tr_alt() or not a.battleStarted or not a.isAlive:
        return False
    if event.isKeyDown() and not event.isRepeatedEvent():
        _tr_press(a,code)
    return True


def _tr_loop(a):
    if not getattr(a,'_tr_live',False):
        return
    a._tr_job = _tw.callback(.05,lambda:_tr_loop(a))
    if not a.battleStarted or not a.isAlive:
        return
    try:
        if not a._tr_started:
            a._tr_started = True
            _tr_msg(a,u'按 Alt+J 或在战斗聊天输入 cheat_help 查看快捷键')
            if _tr_prefs[0]:
                for k in _tr_keep:
                    if (_tr_prefs[2] & (1<<k)) and (k!=7 or a._tr_cv):
                        a.cell.useConsumable(110+k)
        down = set(k for k in _tr_keys if k>=0 and _tw.isKeyDown(k)) if _tr_alt() else set()
        for k in down-a._tr_down:
            _tr_press(a,_tr_keys[k])
        a._tr_down = down
        if a._tr_mask & (128|256|1024) or a._tr_ammo or a._tr_rot:
            _tr_sync(a,-1)
    except Exception:
        if not getattr(a,'_tr_error',False):
            import traceback
            traceback.print_exc()
            a._tr_error = True


def _tr_receive(self,senderId,channelId,message,extraData):
    if senderId==0 and channelId=='offline_newport':
        onBattleChatMessage(0,'Newport',message,'battle_team',None)
        return
    if senderId==0 and channelId=='offline_control_ready':
        import mbea0a802 as api
        vehicle = self.getOwnVehicle()
        if vehicle is not None:
            kind = int(extraData or 0)
            item = vehicle.components.consumables.consumablesDict.get(kind)
            if item is not None and item.state==api.ConsumableStates.RELOAD:
                job = getattr(item,'_varyId',None)
                if job is not None:
                    api.Vary.stop(job)
                item.setReady()
        return
    if senderId!=0 or channelId!='offline_trainer':
        return _tr_chat(self,senderId,channelId,message,extraData)
    fields = extraData.split('|')
    mask,action,hp,maximum,sid,cv = map(int,fields[:6])
    fresh = not getattr(self,'_tr_live',False)
    if fresh:
        self._tr_live,self._tr_started = True,False
        self._tr_ammo,self._tr_rot,self._tr_down,self._tr_pressed = {},{},set(),{}
        self._tr_workers = {}
    was_auto = getattr(self,'_tr_mask',0) & (1<<_tr_auto)
    self._tr_mask,self._tr_hp,self._tr_max,self._tr_cv = mask,hp,maximum,cv
    if fresh:
        self._tr_job = _tw.callback(.1,lambda:_tr_loop(self))
    if action!=11:
        if _tr_prefs[0] and action not in (12,14):
            _tr_prefs[2] = mask & ~(1<<_tr_auto)
        suffix = (u' 已开启' if mask&(1<<action) else u' 已关闭') if action in _tr_toggles else ''
        if action in (_tr_auto,14) or (action==0 and was_auto):
            _tr_line(_tr_labels[action]+suffix)
        else:
            _tr_msg(self,_tr_labels[action]+suffix)
        try:
            if action==6 and len(fields)==8:
                import me7c090e8.m9c22caa8 as board
                hangar = self.planesManager.boardService.hangar
                for pair in fields[6].split(','):
                    kind,value = pair.split(':')
                    hangar.pool[kind] = int(value)
                for pair in filter(None,fields[7].split(',')):
                    index,count = map(int,pair.split(':'))
                    self.planesManager.ownSquadrons[index].numPlanes = count
                board.hangarPoolStateChanged()
            _tr_sync(self,action)
        except Exception:
            import traceback
            traceback.print_exc()


def _tr_exit(self,*args,**kwargs):
    if getattr(self,'_tr_live',False):
        self._tr_live = False
        try:
            _tw.cancelCallback(self._tr_job)
        except Exception:
            pass
    return _tr_leave(self,*args,**kwargs)


PlayerAvatar._trainer_key = _tr_key
PlayerAvatar.onChatMessage = _tr_receive
PlayerAvatar.onLeaveWorld = _tr_exit
