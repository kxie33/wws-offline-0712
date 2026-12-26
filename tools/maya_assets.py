"""Stage local 13699633 Maya resources against the stock 1219756 Arpeggio bank."""
import sys
import re
from collections import defaultdict
from pathlib import Path
from copy import deepcopy
from xml.etree import ElementTree as ET
from packages import package_files
from voice_events import match_voice as match_shared_voice, voice_paths
from hiei_ui import mo_read, mo_write, check

BANK = 'banks/OfficialMods/Arpeggio/'
PORTRAIT = 'gui/crew_commander/base/Japan/Maya.png'


def match_voice(key, files, references):
    """Use Takao's shared clips to map changed event names. Keep radio directions separate."""
    event, states = key
    direct = {'Play_MGshot':'Highschool_Fleet_MG_Shot','Play_TAshot':'Highschool_Fleet_TA_shot',
              'Play_TorpedoHit':'Highschool_Fleet_Torpedo_Hit','Play_CaptureFort':'Highschool_Fleet_Capture_Fort',
              'Play_Blue_Stripe':'Alarm_Map_Border','Play_Death':'Damage_Death'}
    if event in direct:
        return 'Play_VO_'+direct[event], ()
    if event.startswith('Play_Task_'):
        return None
    if event == 'Play_Detection_enemy':
        return 'Play_VO_Detection_Enemy', (('VO_Spotting','VO_Spotting_'+dict(states)['DetectionEnemy']),)
    return match_shared_voice(key, files, references, by_plane_type=True)


def stage(new, old, dest):
    def bank(root, version):
        raw = package_files(root, version, 'sound_mods_official', {'mod.xml'}, BANK.rstrip('/'))['mod.xml']
        check(raw[1] == BANK+'mod.xml','Ambiguous bank')
        return ET.fromstring(raw[2])
    legacy = bank(old, '1219756')
    modern = bank(new, '13699633')
    refs = defaultdict(set)
    clips = {}
    for key, crew, files, _, _ in voice_paths(modern):
        if crew == 'Takao':
            for f in files:
                if f.lower() != 'tishina.wem':
                    refs[f.lower()].add(key)
        if crew == 'Maya':
            clips[key] = files
    selected = set()
    mapped = set()
    for key, crew, files, node, path in list(voice_paths(legacy)):
        if crew != 'Takao':
            continue
        target = match_voice(key, files, refs)
        if not target:
            continue
        names = [f for f in clips[target] if f.lower() != 'tishina.wem']
        if not names:
            continue
        row = deepcopy(path)
        row.find("StateList/State[Name='CrewName']/Value").text = 'Maya'
        group = row.find('FilesList')
        group.clear()
        for f in names:
            check(re.fullmatch(r'Maya_[A-Za-z0-9_]+\.wem', f), f)
            ET.SubElement(ET.SubElement(group,'File'),'Name').text = f
            selected.add(f)
        node.append(row)
        mapped.add(key)
    check(len(mapped)>90 and len(selected)>100,'Incomplete Maya voices')
    audio = package_files(new,'13699633','sound_mods_official',selected)
    out = dest/BANK
    out.mkdir(parents=True,exist_ok=True)
    for name,(_,path,data) in audio.items():
        check(path==BANK+name and data[:4]==b'RIFF' and data[8:12]==b'WAVE',name)
        (out/name).write_bytes(data)
    ET.indent(legacy)
    ET.ElementTree(legacy).write(out/'mod.xml',encoding='utf-8',xml_declaration=True)
    _,path,png = package_files(new,'13699633','gui',{'Maya.png'})['Maya.png']
    check(path==PORTRAIT and png.startswith(b'\x89PNG'),path)
    (dest/path).parent.mkdir(parents=True,exist_ok=True)
    (dest/path).write_bytes(png)
    mo = old/'bin/1219756/res_mods/0.7.12.0/texts/zh_cn/LC_MESSAGES/global.mo'
    labels = mo_read(mo)
    labels.update(IDS_MAYA='摩耶',IDS_SOUND_MOD_ARPEGGIO_MAYA='ARP 摩耶')
    (dest/'global.mo').write_bytes(mo_write(labels))
    check(mo_read(dest/'global.mo')==labels,'Maya locale')
    print(len(mapped),'events',len(selected),'clips')


if __name__ == '__main__':
    stage(*map(Path,sys.argv[1:]))
