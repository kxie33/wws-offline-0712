"""Stage the ARP carrier hooks on a local 1219756 offline overlay (Python 2)."""
import base64
import marshal
import os
from native_script_codec import decode, wrap

PARAMS = """
_sekiryu_parent = load

def _sekiryu_load(*args,**kwargs):
    result = _sekiryu_parent(*args,**kwargs)
    base = 'PJSA111_Sekiryu'
    name = 'PJSA711_ARP_Sekiryu'
    ability = 'PXY332_Nano_Factory'
    if base not in GameParams.data or name in GameParams.data:
        return result

    def fields(o):
        return o if isinstance(o,dict) else o.__dict__

    def changed(o,**items):
        data = dict(fields(o))
        data.update(items)
        if isinstance(o,dict):
            return data
        obj = GPData()
        obj.__dict__.update(data)
        return obj

    def publish(key,obj):
        ident = fields(obj)['id']
        if ident in GameParams.dataByID or key in GameParams.data:
            raise ValueError('Conflicting ARP carrier ID')
        GameParams.data[key] = GameParams.dataByID[ident] = obj

    event = GameParams.data['PXY006_CrashAll']
    spec = changed(fields(event)['Default'],workTime=1.,reloadTime=300.,numConsumables=-1)
    publish(ability,changed(event,id=3945962768,index='PXY332',name=ability,Default=spec))
    source = GameParams.data[base]
    bank = fields(source)['ShipAbilities']
    control = fields(bank)['AbilitySlot0']
    choices = []
    for key,variant in fields(control)['abils']:
        original = GameParams.data[key]
        mode = fields(original)[variant]
        tuned = changed(mode,reloadTime=fields(mode)['reloadTime']*SEKIRYU_CONTROL)
        tag = 'ArpSekiryu_'+variant
        updated = changed(original,**{tag:tuned})
        GameParams.data[key] = GameParams.dataByID[fields(original)['id']] = updated
        choices.append((key,tag))
    control = changed(control,abils=choices)
    slot = changed(fields(bank)['AbilitySlot2'],abils=[(ability,'Default')])
    hull = changed(fields(source)['A_Hull'],
        health=float(sekiryu_hp(fields(fields(source)['A_Hull'])['health'])),
        model='content/gameplay/japan/ship/aircarrier/JSA711_ARP_Sekiryu/JSA711_ARP_Sekiryu.model')
    tree = changed(fields(source)['ShipUpgradeInfo'],costCR=0,costXP=0,costGold=0)
    shield = GameParams.data[KLEIN_NAME]
    mode = changed(fields(shield)['H2018_PVP'],numConsumables=4)
    GameParams.data[KLEIN_NAME] = GameParams.dataByID[KLEIN_ID] = changed(shield,Sekiryu=mode)
    field = changed(fields(bank)['AbilitySlot1'],abils=[(KLEIN_NAME,'Sekiryu')])
    ship = fields(source)
    changes = {}
    for component,stock,ident,label,kind,mesh in SEKIRYU_PLANES:
        if fields(ship[component])['planeType']!=stock:
            raise ValueError('Unexpected aircraft on Sekiryu')
        model = 'content/gameplay/japan/aircraft/'+kind+'/'+mesh+'_Solar/'+mesh+'_Solar.model'
        plane = GameParams.data[stock]
        tuning = {}
        if component[:4] in SEKIRYU_ORDNANCE:
            for key in ('vitalityTime','vitalityTimeAir'):
                tuning[key] = fields(plane)[key]*SEKIRYU_STRIKE_HEALTH
            item,alias,bonus = SEKIRYU_ORDNANCE[component[:4]]
            ammo = GameParams.data[fields(plane)['bombName']]
            # Port torpedo damage is alphaDamage / 3 + damage.
            stat = 'damage' if component.startswith('PJUB') else 'alphaDamage'
            publish(alias,changed(ammo,id=item,name=alias,index=alias[:7],**{stat:fields(ammo)[stat]+bonus}))
            tuning['bombName'] = alias
        publish(label,changed(plane,name=label,index=label[:7],id=ident,model=model,**tuning))
        changes[component] = changed(ship[component],planeType=label)
    changes['A_AirArmament'] = changed(ship['A_AirArmament'],planesReserveCapacity=SEKIRYU_CAPACITY,
                                       deckPlaceCount=SEKIRYU_DECK)
    for part in ('A_ATBA','A_AirDefense'):
        attrs = fields(ship[part])
        edits = {}
        if part=='A_ATBA':
            edits.update(maxDist=attrs['maxDist']*SEKIRYU_GUN_RANGE,sigmaCount=SEKIRYU_SIGMA)
        for key,mount in attrs.items():
            if not key.startswith('HP_'):
                continue
            values = fields(mount)
            updated = {}
            if part=='A_ATBA' and 'idealRadius' in values:
                updated['idealRadius'] = values['idealRadius']*SEKIRYU_RADIUS
            for attr,scale in (('antiAirAuraDistance',SEKIRYU_AA_RANGE),('antiAirAuraStrength',SEKIRYU_AA_DAMAGE)):
                if attr in values:
                    updated[attr] = values[attr]*scale
            if updated:
                edits[key] = changed(mount,**updated)
        changes[part] = changed(ship[part],**edits)
    # Preserve existing Japanese captains while allowing the two ARP pilots.
    for ident in SEKIRYU_CREWS:
        captain = GameParams.dataByID[ident]
        personality = fields(captain)['CrewPersonality']
        allowed = fields(personality)['ships']
        names = list(fields(allowed)['ships'])
        if name not in names:
            names.append(name)
        person = changed(personality,ships=changed(allowed,ships=names))
        updated = changed(captain,CrewPersonality=person)
        GameParams.data[fields(captain)['name']] = GameParams.dataByID[ident] = updated
        _balance_previous[id(updated)] = updated
    publish(name,changed(source,id=3549411024,name=name,index='PJSA711',group='special',
        A_Hull=hull,ShipUpgradeInfo=tree,ShipAbilities=changed(bank,AbilitySlot0=control,AbilitySlot1=field,AbilitySlot2=slot),
        permoflages=[],nativePermoflage='',canEquipCamouflage=False,**changes))
    for key,item in GameParams.data.items():
        if not key.startswith('PCM') or fields(item).get('id') in XI_MODS:
            continue
        ships = fields(item).get('ships')
        if isinstance(ships,(tuple,list)) and base in ships and name not in ships:
            updated = changed(item,ships=type(ships)(list(ships)+[name]))
            GameParams.data[key] = GameParams.dataByID[fields(item)['id']] = updated
    return result

load = _sekiryu_load
"""

AVATAR = """
_nano_parent = PlayerAvatar.onChatMessage
def _nano_sync(self,senderId,channelId,message,extraData):
    if senderId!=0 or channelId!='offline_nanofactory':
        return _nano_parent(self,senderId,channelId,message,extraData)
    import me7c090e8.m9c22caa8 as board
    pool,groups = extraData.split('|')
    manager = self.planesManager
    for pair in filter(None,pool.split(',')):
        kind,value = pair.split(':')
        manager.boardService.hangar.pool[kind] = int(value)
    for pair in filter(None,groups.split(',')):
        index,count = map(int,pair.split(':'))
        manager.ownSquadrons[index].numPlanes = count
    board.hangarPoolStateChanged()

PlayerAvatar.onChatMessage = _nano_sync
"""


def slot_patch(raw):
    """Remove the old menu filter while retaining the shared XI slot logic."""
    code = decode(raw)
    legacy = code.co_filename=='OfflineSolarSlots'
    if legacy:
        code = marshal.loads(base64.b64decode(code.co_consts[2]))
    if '_offline_mod_choices' not in code.co_names:
        raise ValueError('Missing XI slots')
    return wrap(raw,code) if legacy else raw


def avatar_patch(raw):
    from native_fleet_chat import AVATAR as fleet_chat
    code = decode(raw)
    if code.co_filename=='OfflineSekiryu':
        code = marshal.loads(base64.b64decode(code.co_consts[2]))
    payload = base64.b64encode(marshal.dumps(code))
    prefix = 'import marshal,base64\nexec marshal.loads(base64.b64decode(%r)) in globals()\n'%payload
    return wrap(raw,compile(prefix+AVATAR+fleet_chat,'OfflineSekiryu','exec'))


def build(server, stage):
    # Always rebuild the shared rules before binding the new airframes and
    # their two extra slots. This also works on an existing solar overlay.
    import native_balance
    relative = 'client/bin/1219756/res_mods/0.7.12.0/scripts.zip'
    manifest = 'state/native-rts-controls-installed.json'
    output = os.path.join(stage,relative)
    record = os.path.join(stage,manifest)
    for path in (output,record):
        if os.path.exists(path):
            raise ValueError('Use a fresh staging path')
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
    native_balance.build(os.path.join(server,relative),output,os.path.join(server,manifest),
                         install_carrier=True)
    os.rename(output+'.json',record)
