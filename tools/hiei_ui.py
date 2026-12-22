"""Stage Hiei labels and icons from the local 1219756 installation."""
import struct
import sys
from packages import package_files
from pathlib import Path


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def mo_read(mo):
    b=mo.read_bytes()
    magic,version,n,keys,vals,_,_=struct.unpack_from('<7I',b,0)
    check(magic==0x950412de and version==0,'Invalid locale')
    def item(tab,i):
        ln,at=struct.unpack_from('<II',b,tab+8*i)
        return b[at:at+ln]
    return {item(keys,i).decode('utf8'):item(vals,i).decode('utf8') for i in range(n)}


def mo_write(entries):
    names=sorted(entries)
    head=struct.pack('<7I',0x950412de,0,len(names),28,28+8*len(names),0,0)
    table=bytearray()
    payload=bytearray()
    start=len(head)+16*len(names)
    for values in (names,[entries[k] for k in names]):
        for text in values:
            raw=text.encode('utf8')
            table.extend(struct.pack('<II',len(raw),start+len(payload)))
            payload.extend(raw+b'\0')
    return head+table+payload

if __name__ == '__main__':
    source, output = map(Path, sys.argv[1:])
    entries = mo_read(source)
    icons = output/'gui/modernization_icons'
    icons.mkdir(parents=True, exist_ok=True)
    client = next(a for a in source.parents if a.name == 'client')
    names = ['icon_modernization_PCM006_MainGun_Mod_II.png', 'consumable_PCY005_Spotter.png',
             'icon_modernization_PCM024_Engine_Mod_II.png']
    names += ['icon_modernization_PCM030_MainWeapon_Mod_I.png',
              'icon_modernization_PCM020_DamageControl_Mod_I.png',
              'icon_modernization_PCM012_SecondaryGun_Mod_II.png']
    names.append('icon_modernization_PCM027_ConcealmentMeasures_Mod_I.png')
    shield = ['consumable_PXY321_Invulnerable_PVP'+suffix for suffix in ('.png','_empty.png')]
    aliases = [('PCY001_CrashCrew','PXY323_Hiei_Nano','纳米损害管制 I','修复受损模块、扑灭火灾并阻止进水。基础持续 15 秒，冷却 75 秒。'),
               ('PCY009_CrashCrewPremium','PXY324_Hiei_NanoPremium','纳米损害管制 II','修复受损模块、扑灭火灾并阻止进水。基础持续 15 秒，冷却 60 秒。'),
               ('PCY002_RegenCrew','PXY326_Hiei_Rebuild','船体纳米重构 I','每秒恢复 2% 最大生命值，持续 20 秒。基础冷却 80 秒，可用 3 次。'),
               ('PCY010_RegenCrewPremium','PXY327_Hiei_RebuildPremium','船体纳米重构 II','每秒恢复 2% 最大生命值，持续 20 秒。基础冷却 70 秒，可用 4 次。'),
               ('PCY019_RLSSearch','PXY325_Hiei_Radar','海雾式雷达','探测 16.5 公里内的敌舰，持续 90 秒。基础冷却 80 秒，可用 3 次。')]
    aliases.append(('PCY003_AirDefenseDisp','PXY328_Maya_AA','对空警戒射击',
                    '防空火力增强至 3 倍，持续 40 秒，基础冷却 60 秒，可用 3 次。'))
    extra = ['consumable_'+src+suffix for src,_,_,_ in aliases for suffix in ('.png','_empty.png')]
    art = package_files(client, '1219756', 'gui', set(names+shield+extra))
    dest = output/'gui/consumables'
    dest.mkdir(parents=True, exist_ok=True)
    for src,key,title,desc in aliases:
        entries['IDS_DOCK_CONSUME_TITLE_'+key.upper()] = entries['IDS_TITLE_'+key.upper()] = title
        entries['IDS_DOCK_CONSUME_DESCRIPTION_'+key.upper()] = entries['IDS_DESC_'+key.upper()] = desc
        for suffix in ('.png','_empty.png'):
            (dest/('consumable_'+key+suffix)).write_bytes(art['consumable_'+src+suffix][2])
    for icon in shield:
        (dest/icon.replace('PXY321_Invulnerable_PVP','PXY322_Hiei_Klein')).write_bytes(art[icon][2])
    entries['IDS_TITLE_PXY322_HIEI_KLEIN'] = '主动克莱因力场'
    entries['IDS_DESC_PXY322_HIEI_KLEIN'] = '20 秒内免受伤害。基础冷却 35 秒，每场基础可用 5 次。'
    entries['IDS_DOCK_CONSUME_TITLE_PXY322_HIEI_KLEIN'] = entries['IDS_TITLE_PXY322_HIEI_KLEIN']
    entries['IDS_DOCK_CONSUME_DESCRIPTION_PXY322_HIEI_KLEIN'] = entries['IDS_DESC_PXY322_HIEI_KLEIN']
    for code,label in [('PJPA901_HIEI_HE','持续高爆压制'),('PJPA902_HIEI_AP','AP电磁'),
                       ('PJPA903_HIEI_AP5','AP电磁')]:
        entries['IDS_'+code] = entries['IDS_TITLE_'+code] = label
        speed, reload_time = {'PJPA901_HIEI_HE':(805,15),'PJPA902_HIEI_AP':(4650,25),
                              'PJPA903_HIEI_AP5':(4740,25)}[code]
        entries['IDS_DESC_'+code] = '初速 %d 米/秒，基础装填时间 %d 秒。'%(speed,reload_time)
    for i,(name,title,desc) in enumerate([
        ('PCM063_Hiei_Main','比叡专属 · 炮塔驱动','主炮转速 +50%，主炮装填时间 -20%。'),
        ('PCM064_Hiei_Control','比叡专属 · 火控系统','主炮、副炮散布半径分别降低 20%、30%，射程分别增加 15%、30%。'),
        ('PCM065_Hiei_Drive','比叡专属 · 动力与舵机','前进及倒车达到最大功率时间 -50%，换舵时间 -30%。'),
        ('PCM066_Hiei_Armor','比叡专属 · 炮塔装甲','主炮耐久 +100%，失效概率 -60%，修复时间 -50%。'),
        ('PCM067_Hiei_Seal','比叡专属 · 损害管制','起火和进水概率 -40%，持续时间 -30%。'),
        ('PCM068_Hiei_Battery','比叡专属 · 近防阵列','防空伤害 +50%，防空射程 +25%，副炮装填时间 -20%。')]):
        entries['IDS_TITLE_'+name.upper()] = title
        entries['IDS_DESC_'+name.upper()] = desc
        (icons/('icon_modernization_'+name+'.png')).write_bytes(art[names[i]][2])
    for key,title,desc,icon in [
        ('PCM070_Takao_Stealth','高雄专属 · 海雾隐蔽系统','海面和空中被发现距离 -20%，敌方对本舰射击的散布半径 +20%。',-1),
        ('PCM071_Maya_Control','摩耶专属 · 联合火控系统','副炮射程 +30%，副炮装填时间 -25%，主炮散布半径 -20%，主炮射程 +15%。',5)]:
        entries['IDS_TITLE_'+key.upper()] = title
        entries['IDS_DESC_'+key.upper()] = desc
        (icons/('icon_modernization_'+key+'.png')).write_bytes(art[names[icon]][2])
    entries['IDS_TITLE_PCM069_TAKAO_DRIVE'] = '高雄专属 · 海雾推进系统'
    entries['IDS_DESC_PCM069_TAKAO_DRIVE'] = '达到最大功率时间 -80%，换舵时间 -30%。'
    (icons/'icon_modernization_PCM069_Takao_Drive.png').write_bytes(art[names[2]][2])
    for alias,title in [('PJPA904_TAKAO_HE','持续高爆压制'),('PJPA905_TAKAO_AP','AP电磁'),
                        ('PJPA906_MAYA_HE','持续高爆压制'),('PJPA907_MAYA_AP','AP电磁'),
                        ('PJPA908_MAYA_SECONDARY','127 毫米 HE'),('PJPT131_TAKAO_TORPEDO','高雄式 610 毫米鱼雷'),
                        ('PJPT132_MAYA_TORPEDO','摩耶式 610 毫米鱼雷')]:
        entries['IDS_'+alias] = entries['IDS_TITLE_'+alias] = title
    entries['IDS_PJPT133_TAKAO_STEALTH'] = entries['IDS_TITLE_PJPT133_TAKAO_STEALTH'] = '高雄式隐蔽鱼雷'
    for number,ship,label in [(72,'Maya','摩耶'),(74,'Takao','高雄')]:
        for offset,suffix,title,detail,icon in [
            (0,'Seal','损害控制系统','起火和进水概率各降低 30%。',4),
            (1,'Aim','综合瞄准系统','主炮转速 +50%，装填时间 -15%，散布半径 -14%。鱼雷发射管转速 +50%，副炮射程 +7.5%，散布半径 -10%。',0)]:
            code = 'PCM%03d_%s_%s'%(number+offset,ship,suffix)
            entries['IDS_TITLE_'+code.upper()] = label+'专属 · '+title
            entries['IDS_DESC_'+code.upper()] = detail
            (icons/('icon_modernization_'+code+'.png')).write_bytes(art[names[icon]][2])
    lookout='icon_modernization_PCM026_LookoutStation_Mod_I.png'
    target_art=package_files(client,'1219756','gui',[lookout])[lookout][2]
    for code,title,detail in [
            ('PCM082_Maya_Drive', '摩耶专属 · 海雾推进系统', '达到最大功率时间 -50%，换舵时间 -30%。'),
            ('PCM083_Maya_Lookout', '摩耶专属 · 防空警戒系统', '观察距离 +30%，鱼雷发现距离 +30%，强制发现距离 +75%，防空炮伤害 +20%。'),
            ('PCM084_Takao_Lookout', '高雄专属 · 雷击观测系统', '观察距离 +30%，鱼雷发现距离 +30%，强制发现距离 +75%，鱼雷发射扇面宽度 -20%。')]:
        entries['IDS_TITLE_'+code.upper()]=title
        entries['IDS_DESC_'+code.upper()]=detail
        (icons/('icon_modernization_'+code+'.png')).write_bytes(target_art if 'Lookout' in code else art[names[2]][2])
    (output/'global.mo').write_bytes(mo_write(entries))
    check(mo_read(output/'global.mo') == entries, 'Locale verification failed')
