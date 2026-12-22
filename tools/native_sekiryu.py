"""Stage the ARP carrier hooks on a local 1219756 offline overlay (Python 2)."""
import base64
import copy
import hashlib
import json
import marshal
import os
import zipfile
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
    slot = changed(fields(bank)['AbilitySlot2'],abils=[(ability,'Default')])
    hull = changed(fields(source)['A_Hull'],
        model='content/gameplay/japan/ship/aircarrier/JSA711_ARP_Sekiryu/JSA711_ARP_Sekiryu.model')
    tree = changed(fields(source)['ShipUpgradeInfo'],costCR=0,costXP=0,costGold=0)
    publish(name,changed(source,id=3549411024,name=name,index='PJSA711',group='special',
        A_Hull=hull,ShipUpgradeInfo=tree,ShipAbilities=changed(bank,AbilitySlot2=slot),
        permoflages=[],nativePermoflage='',canEquipCamouflage=False))
    for key,item in GameParams.data.items():
        if not key.startswith('PCM'):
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


def build(server, stage):
    relative = 'client/bin/1219756/res_mods/0.7.12.0/scripts.zip'
    manifest = 'state/native-rts-controls-installed.json'
    source = os.path.join(server,relative)
    output = os.path.join(stage,relative)
    with open(os.path.join(server,manifest),'rb') as f:
        record = json.load(f)
    with open(source,'rb') as f:
        if hashlib.sha256(f.read()).hexdigest()!=record['sha256']:
            raise ValueError('Unexpected overlay hash')
    scripts = {'scripts/GameParams.pyc':PARAMS,'scripts/Avatar.pyc':AVATAR}
    if not set(scripts).issubset(record['modules']):
        raise ValueError('Missing offline modules')
    with zipfile.ZipFile(source) as original:
        with zipfile.ZipFile(output,'w') as dest:
            for info in original.infolist():
                name = info.filename
                data = original.read(name)
                if name in scripts:
                    code = decode(data)
                    if code.co_filename=='OfflineSekiryu':
                        code = marshal.loads(base64.b64decode(code.co_consts[2]))
                    payload = base64.b64encode(marshal.dumps(code))
                    prefix = 'import marshal,base64\nexec marshal.loads(base64.b64decode(%r)) in globals()\n'%payload
                    data = wrap(data,compile(prefix+scripts[name],'OfflineSekiryu','exec'))
                dest.writestr(copy.copy(info),data)
        with zipfile.ZipFile(output) as result:
            if result.testzip() or result.namelist()!=original.namelist():
                raise ValueError('Bad staged archive')
            for name in original.namelist():
                if name in scripts:
                    if decode(result.read(name)).co_filename!='OfflineSekiryu':
                        raise ValueError(name)
                elif result.read(name)!=original.read(name):
                    raise ValueError(name)
    with open(output,'rb') as f:
        record['sha256'] = hashlib.sha256(f.read()).hexdigest()
    state = os.path.join(stage,'state')
    if not os.path.isdir(state):
        os.makedirs(state)
    with open(os.path.join(stage,manifest),'wb') as f:
        json.dump(record,f,indent=2)
