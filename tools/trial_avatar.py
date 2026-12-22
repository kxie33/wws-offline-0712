# -*- coding: utf-8 -*-
"""Local Avatar hook for the E prototype. Loaded only by the 1219756 overlay."""
_trial_prior = PlayerAvatar.onChatMessage
_trial_leave = PlayerAvatar.onLeaveWorld


def _trial_display(self, shield):
    label = getattr(self, '_trial_label', None)
    if label is None and not getattr(self, '_trial_no_text', False):
        self._trial_no_text = True
        import GUI
        if all(hasattr(GUI, k) for k in ('Text', 'addRoot', 'delRoot')):
            label = GUI.Text('')
            label.position = (0., -.71, .2)
            label.colour = (100, 235, 255, 255)
            GUI.addRoot(label)
            self._trial_label = label
    if label is not None:
        label.text = 'SHIELD  %d / 20200' % shield
        return True
    return False


def _trial_drop_fx(self, rows):
    active = getattr(self, '_trial_fx', [])
    if rows in active:
        active.remove(rows)
    for node, obj in rows:
        try:
            obj.visible = False
            node.detach(obj)
        except Exception:
            pass
    del rows[:]


def _trial_fire_fx(self, payload):
    import BigWorld as world
    import Math
    import math
    rows = []
    try:
        _, mode, barrel, key, x, z, duration = payload.split('|')
        rocket = int(mode) == 1
        key, duration = int(key), float(duration)
        if not .05 <= duration <= 10.:
            return
        ship = self.getOwnVehicle()
        hull = ship.components.hull.compositeModel
        node = hull.node(('HP_AGR_' if rocket else 'HP_GGM_') + str(1+int(barrel)))
        if node is None:
            node = hull.node('HP_GGM_1')
        origin = Math.Matrix(node).translation
        target = Math.Vector3(float(x), 1., float(z))
        if not hasattr(self, '_trial_fx'):
            self._trial_fx = []
        self._trial_fx.append(rows)
        for name in (('jet','jet','wake','wake') if rocket else ('ray','ray','flare')):
            obj = world.Model('content/gameplay/xi/trial/'+name+'.model', hull.graph)
            obj.visible = False
            node.attach(obj)
            rows.append((node,obj))
        start = world.time()

        def render():
            if not rows:
                return
            try:
                age = world.time()-start
                if age >= duration or not self.battleStarted or not self.isAlive or ship.isDestroyed:
                    _trial_drop_fx(self,rows)
                    return
                frame = Math.Matrix(node)
                inverse = Math.Matrix(node)
                inverse.invert()
                u = max(0., age/duration)
                end = target
                enemy = world.entity(key) if hasattr(world,'entity') else None
                if enemy is not None and hasattr(enemy,'position'):
                    end = enemy.position + Math.Vector3(0.,1.,0.)
                source = origin if rocket else frame.translation + Math.Vector3(0.,.09,0.)
                delta = end-source
                distance = max(.001, math.sqrt(delta.dot(delta)))
                if rocket:
                    height = min(25.,distance*.075)
                    def path(t):
                        return source+delta*t+Math.Vector3(0.,4.*height*t*(1.-t),0.)
                    tip = path(u)
                for i, (_,obj) in enumerate(rows):
                    if rocket:
                        length = 5.+.65*math.sin(age*44.) if i<2 else 23.
                        pos = tip
                        ray = path(max(0.,u-length/distance))-tip
                        width = .72 if i<2 else .27
                    else:
                        pos, ray = source, delta
                        width = (.36 if i<2 else 1.2)*min(1.,(1.-u)*3.)
                    size = math.sqrt(ray.dot(ray))
                    if size < .001:
                        obj.visible = False
                        continue
                    yaw = math.atan2(ray.x,ray.z)
                    pitch = -math.atan2(ray.y,math.sqrt(ray.x**2+ray.z**2))
                    scale,rot = Math.Matrix(),Math.Matrix()
                    if not rocket and i==2:
                        scale.setScale((width,width,width))
                        pos = end
                    else:
                        scale.setScale((width,1.,size*.5))
                        rot.setRotateZ((i%2)*math.pi*.5)
                        scale.postMultiply(rot)
                    rot.setRotateX(pitch)
                    scale.postMultiply(rot)
                    rot.setRotateY(yaw)
                    scale.postMultiply(rot)
                    scale.translation = pos
                    scale.postMultiply(inverse)
                    obj.root.localMatrix = scale
                    obj.visible = True
                world.callback(.025,render)
            except Exception as exc:
                _trial_drop_fx(self,rows)
                print('[TrialFX] frame %s' % exc)
        render()
    except Exception as exc:
        _trial_drop_fx(self,rows)
        print('[TrialFX] attach %s' % exc)


def _trial_receive(self, senderId, channelId, message, extraData):
    if senderId != 0 or channelId != 'offline_trial':
        return _trial_prior(self, senderId, channelId, message, extraData)
    if not self.battleStarted:
        return
    if not message and extraData and extraData.startswith('FX|'):
        _trial_fire_fx(self,extraData)
        return
    if message:
        if message.startswith('Shield') and getattr(self,'_trial_label',None) is not None:
            return
        onBattleChatMessage(0, 'E', message, 'battle_team', None)
        return
    try:
        mode, left, shield = extraData.split('|')
        mode, left, shield = int(mode), float(left), int(shield)
        if mode not in (0,1) or not 0 <= shield <= 20200:
            return
        vehicle = self.getOwnVehicle()
        bank = getattr(getattr(vehicle, 'components', None), 'artillery', None)
        guns = getattr(bank, 'guns', ()) or ()
        if hasattr(guns, 'itervalues'):
            guns = guns.itervalues()
        fraction = max(0., min(1., 1.-left/(105. if mode else 15.)))
        for gun in guns:
            gun.shooter.setReloadPart(fraction)
    except Exception as exc:
        if not getattr(self,'_trial_timer_error',False):
            print('[Trial] reload sync failed %s' % exc)
            self._trial_timer_error = True
        return
    try:
        if not _trial_display(self,shield):
            old = getattr(self,'_trial_hp',shield)
            if shield > old and shield < 20200 and shield//5050 > old//5050:
                onBattleChatMessage(0,'E','Shield %d / 20200'%shield,'battle_team',None)
            self._trial_hp = shield
    except Exception as exc:
        print('[Trial] shield view unavailable %s' % exc)


def _trial_cleanup(self,*args,**kwargs):
    if getattr(self,'_trial_label',None) is not None:
        try:
            import GUI
            GUI.delRoot(self._trial_label)
        except Exception:
            pass
        self._trial_label = None
    for rows in list(getattr(self,'_trial_fx',())):
        _trial_drop_fx(self,rows)
    return _trial_leave(self,*args,**kwargs)


PlayerAvatar.onChatMessage = _trial_receive
PlayerAvatar.onLeaveWorld = _trial_cleanup
