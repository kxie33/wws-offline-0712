"""Stage equipment text and native slot badges for the local 1219756 client."""
import argparse
import sys
from pathlib import Path

from hiei_ui import mo_read, mo_write
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import arena_balance as balance


FIELDS = {
    'GMShotDelay': ('主炮装填时间', 'Main battery reload'),
    'GMIdealRadius': ('主炮散布', 'Main battery dispersion'),
    'GMRotationSpeed': ('主炮转速', 'Turret traverse speed'),
    'GMMaxDist': ('主炮射程', 'Main battery range'),
    'GSShotDelay': ('副炮装填时间', 'Secondary reload'),
    'SGRepairTime': ('舵机修复时间', 'Steering gear repair time'),
    'GMRepairTime': ('主炮修复时间', 'Main battery repair time'),
    'shootShift': ('敌方散布', 'Incoming shell dispersion'),
    'rlsSearchWorkTime': ('雷达持续时间', 'Radar action time'),
    'airDefenseDispWorkTime': ('防御型对空火力持续时间', 'Defensive AA action time'),
    'sonarSearchWorkTime': ('水听持续时间', 'Hydroacoustic Search action time'),
    'GTCritProb': ('发射管失效概率', 'Launcher incapacitation chance'),
    'GTRotationSpeed': ('发射管转速', 'Launcher traverse'),
    'airplanesSpeed': ('舰载机速度', 'Aircraft speed'),
    'airplanesBomberVitalityTime': ('攻击机耐久', 'Attack aircraft HP'),
    'airplanesFighterVitalityTime': ('战斗机耐久', 'Fighter HP'),
    'xiRepairTime': ('维修小组持续时间', 'Repair Party action time'),
    'visibilityDistCoeff': ('被发现距离', 'Detectability'),
    'xiTorpedoSpeed': ('鱼雷速度', 'Torpedo speed'),
    'GTShotDelay': ('鱼雷装填时间', 'Torpedo reload'),
    'smokeGeneratorLifeTime': ('烟幕存留时间', 'Smoke lifetime'),
    'smokeGeneratorWorkTime': ('发烟持续时间', 'Smoke generator action time'),
    'engineForwardUpTime': ('前进加速时间', 'Acceleration time'),
    'engineBackwardUpTime': ('倒车加速时间', 'Reverse acceleration time'),
    'SGRudderTime': ('换舵时间', 'Rudder shift'),
    'airplanesPrepareTime': ('舰载机整备时间', 'Aircraft servicing time'),
    'xiBoostBonus': ('引擎增压额外航速', 'Additional speed under Engine Boost'),
    'xiSonarReload': ('水听冷却时间', 'Hydroacoustic Search cooldown'),
    'xiAPDamage': ('主炮 AP 伤害', 'Main battery AP damage'),
    'xiWorkTime': ('消耗品持续时间', 'Consumable action time'),
    'xiBomberHealth': ('鱼雷机耐久', 'Torpedo bomber HP'),
    'xiAirTorpedoArming': ('航空鱼雷引信时间', 'Aerial torpedo arming time'),
    'xiAirTorpedoDamage': ('航空鱼雷伤害', 'Aerial torpedo damage'),
    'scoutWorkTime': ('侦察机持续时间', 'Spotter action time'),
    'AAAura': ('防空伤害', 'AA damage'),
    'burnTime': ('火灾持续时间', 'Fire duration'),
    'floodTime': ('进水持续时间', 'Flooding duration'),
}
CHARGES = {'*': ('有限次消耗品', 'Limited consumables'),
           'sonar': ('水听', 'Hydroacoustic Search'), 'scout': ('侦察机', 'Spotter'),
           'fighter': ('战斗机', 'Fighter')}


def describe(ident, effects, lang):
    rows = ['%s %+.4g%%' % (FIELDS[k][lang], (v-1.)*100) for k,v in effects.items()]
    for kind,delta in balance.UNIQUE_CHARGES.get(ident,{}).items():
        rows.append(('%s 次数 %+d' if not lang else '%s charges %+d') % (CHARGES[kind][lang],delta))
    return ('，' if not lang else ', ').join(rows)


def update(entries, locale):
    lang = int(not locale.startswith('zh'))
    for ident,(name,slot,_,_,effects,owners) in balance.UNIQUE_MODS.items():
        owner = entries.get('IDS_'+owners[0][:7]) or name.split('_')[-1]
        entries['IDS_TITLE_'+name.upper()] = ('传奇升级品 · ', 'Unique upgrade · ')[lang]+owner
        entries['IDS_DESC_'+name.upper()] = describe(ident,effects,lang)
    for ident,(name,slot,_,_,effects,_) in balance.XI_MODS.items():
        if name.startswith(('PCM106_','PCM107_','PCM108_','PCM109_')):
            entries['IDS_DESC_'+name.upper()] = describe(ident,effects,lang)
    # Keep the native title. The original UI does not distinguish the two
    # versions of Yamato when browsing the armory.
    if locale.startswith(('zh','en')):
        for key in list(entries):
            if not key.startswith('IDS_DESC_PCM') or '_SPECIAL_MOD_I_' not in key:
                continue
            code = key.split('_')[2]
            if code in balance.LEGENDARY:
                prefix = (entries.get('IDS_PJSB018','Yamato')+' · ') if code=='PCM046' else ''
                entries[key] = prefix+describe(None,balance.LEGENDARY[code],lang)


def stage(mod,output):
    if output.resolve().is_relative_to(mod.resolve()):
        raise ValueError('Use a separate staging folder')
    for path in sorted((mod/'texts').glob('*/LC_MESSAGES/global.mo')):
        entries = mo_read(path)
        update(entries,path.parents[1].name)
        dest = output/path.relative_to(mod)
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(mo_write(entries))
        if mo_read(dest)!=entries:
            raise ValueError(path)
    folder = output/'gui/modernization_icons'
    folder.mkdir(exist_ok=True,parents=True)
    for name,slot,_,_,_,_ in balance.UNIQUE_MODS.values():
        # Reuse the project's existing badges for slots 5 and 6 when installed.
        source = 'PCM107_XI_Maine' if slot==4 else 'PCM106_XI_Satsuma'
        path = mod/'gui/modernization_icons'/('icon_modernization_'+source+'.png')
        dest = folder/('icon_modernization_'+name+'.png')
        if path.is_file():
            dest.write_bytes(path.read_bytes())
        else:
            from sekiryu_airwing import badge
            badge(slot).save(dest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mod',type=Path)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    stage(args.mod,args.output)
