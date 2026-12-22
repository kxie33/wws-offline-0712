"""Build only the local offline overlay, preserving previous Avatar and ShipInput mods."""
import base64
import hashlib
import json
import marshal
import os
import sys
import zipfile
from native_script_codec import decode, wrap

SHIP = """
_tr_original_key = ShipInput.handleKeyEvent
def _tr_ship_key(self,event):
    a = self._main.avatar
    if getattr(a,'_trainer_key',None) and a._trainer_key(event):
        return True
    return _tr_original_key(self,event)
ShipInput.handleKeyEvent = _tr_ship_key
"""


def build(source,manifest,dest):
    with open(manifest,'rb') as f:
        record = json.load(f)
    with open(source,'rb') as f:
        if hashlib.sha256(f.read()).hexdigest()!=record['sha256']:
            raise ValueError('Overlay mismatch')
    with open(os.path.join(os.path.dirname(__file__),'trainer_hud.py'),'rb') as f:
        # The injected prefix precedes the source encoding cookie. Keep the
        # Python 2 compiler input ASCII and preserve Unicode literal code points.
        hud = f.read().decode('utf-8').replace('\r\n','\n').encode('ascii','backslashreplace')
    hud += '''
import CrewModifiers as _arp_crew
_arp_handlers = _arp_crew.CrewModifiers._CrewModifiers__SKILL_APPLIERS
def _arp_torpedo_reload(mods, params, ship, effectiveness, original=_arp_crew.applySkillTorpedoReload):
    result = original(mods, params, ship, effectiveness)
    if getattr(params,'torpTraverse',None):
        mods.torpedoTurnSpeedCoefficient *= 1.+(params.torpTraverse-1.)*effectiveness
    return result
if isinstance(_arp_handlers,dict) and _arp_handlers.get(4) is _arp_crew.applySkillTorpedoReload:
    _arp_handlers[4] = _arp_torpedo_reload
'''
    parts = {'scripts/Avatar.pyc':hud,'scripts/m8ad84a60/m2dca3c38/ShipInput.pyc':SHIP}
    with open(os.path.join(os.path.dirname(__file__),'offline_visibility.py'),'rb') as f:
        parts['scripts/Vehicle.pyc'] = f.read()
    parts['scripts/md4b64024/SoundSystem.pyc'] = "soundSystem.validCrewNames.update(('Maya','Yamato'))\n"
    if os.path.exists(dest) or os.path.exists(dest+'.json'):
        raise ValueError('Use an empty staging file')
    with zipfile.ZipFile(source) as src:
        if not set(parts).issubset(record['modules']) or not set(parts).issubset(src.namelist()):
            raise ValueError('Expected offline client overlay')
        with zipfile.ZipFile(dest,'w') as out:
            for info in src.infolist():
                raw = src.read(info.filename)
                if info.filename in parts:
                    code = decode(raw)
                    if set(code.co_names).intersection(('_tr_receive','_tr_ship_key')):
                        raise ValueError('Trainer already present')
                    prefix = 'import marshal,base64\nexec marshal.loads(base64.b64decode(%r)) in globals()\n'%base64.b64encode(marshal.dumps(code))
                    raw = wrap(raw,compile(prefix+parts[info.filename],'OfflineTrainer','exec'))
                out.writestr(info,raw)
    with zipfile.ZipFile(source) as src,zipfile.ZipFile(dest) as out:
        if out.testzip() or src.namelist()!=out.namelist() or any(
                src.read(n)!=out.read(n) for n in src.namelist() if n not in parts):
            raise ValueError('Unexpected changes')
    with open(dest,'rb') as f:
        record['sha256'] = hashlib.sha256(f.read()).hexdigest()
    with open(dest+'.json','wb') as f:
        json.dump(record,f,indent=2)


if __name__=='__main__':
    build(*sys.argv[1:])
