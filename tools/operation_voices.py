"""Stage a local operation voice library from the installed language banks.

No recordings or external decoder binaries are included in the repository.
The game worker only reads the finished WAVs, never launches a decoder.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import wave

from packages import package_files

CUES = {
    'aegis_convoy':'01_01_MESSAGE_FIND_CONVOY',
    'aegis_wave':'01_01_MESSAGE_FOUND_WAVE2',
    'aegis_guard':'01_01_MESSAGE_NEW_TASK_DEFENCE',
    'whale_start':'01_02_MAIN_TASK_PHRASE_1',
    'whale_wave':'01_02_ENEMY_REINFORCEMENT_LEFT_SPAWN_01',
    'whale_exit':'01_02_MAIN_TASK_PROGRESSED',
    'whale_win':'01_02_MAIN_TASK_COMPLETED',
    'whale_loss':'01_02_MAIN_TASK_FAILED',
    'r14':'01_03_CSM_001_BRIEFING',
    'r15':'01_03_CHAT_015_CARRIER_GO_TREE',
    'r19':'01_03_CHAT_019_REGEN_ON',
    'raptor_repair':'01_03_CSM_009_FIXERISDEAD',
    'raptor_win':'01_03_CSM_007_MAIN_TASK_COMPLETE_CARRIER_SAVE',
    'raptor_sunk':'01_03_CSM_010_CARRIERISDEAD',
    'raptor_loss':'01_03_CSM_006_MAIN_TASK_FAIL_ALL_PLAYERS_DIE',
    'second':'01_04_035_ATTACK_2',
    'third':'01_04_035_ATTACK_3',
    'assault':'01_04_035_ATTACK_BIG',
    'victory':'01_04_0031_DEFENSE_MAIN_TASK_SUCCESS',
    'relief':'01_04_0032_DEFENSE_MAIN_TASK_SUCCESS',
    'defeat':'01_04_005_DEFENSE_MAIN_TASK_FAIL2',
    'frontier_alarm':'02_02_CSM_014_RED_ALERT',
    'frontier_win':'02_02_CSM_010_FINISH_SUCCESS',
    'f12':'02_02_CSM_012_FINISH_FAIL_3',
    'narai_port':'02_03_012_TARANSPORTS_IN_PORT',
    'narai_win':'02_03_CSM_010_MAIN_MESSAGE_WIN',
}


def lookup(root, build):
    index = (root/'bin'/build/'idx/sound_languages.idx').read_bytes()
    if index[:4] != b'ISFP':
        raise ValueError('Unexpected sound index')
    entries, _, _, _, names_at = struct.unpack_from('<4IQ',index,16)
    names = {}
    for at in range(16+names_at,16+names_at+entries*32,32):
        n,offset,key,parent = struct.unpack_from('<4Q',index,at)
        names[key] = (index[at+offset:at+offset+n-1].decode(),parent)
    wanted = {name.upper()+'.WEM':cue for cue,name in CUES.items()}
    for filename,parent in names.values():
        suffix = filename.upper().partition('_PVE_OP_')[2]
        if suffix in wanted and parent in names:
            language = names[parent][0]
            if not language.replace('_','').isalnum():
                raise ValueError('Unexpected language code')
            yield language,wanted[suffix],filename


def stage(sources, decoder, output):
    used = set()
    for root, build in sources:
        groups = defaultdict(dict)
        for lang,key,filename in lookup(root,build):
            if (lang,key) not in used:
                groups[lang][filename] = key
        for lang,files in sorted(groups.items()):
            data = package_files(root,build,'sound_languages',set(files),'banks/Languages/'+lang)
            folder = output/lang.lower()
            folder.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory() as temp:
                src = Path(temp)/'source.wem'
                for filename,key in files.items():
                    src.write_bytes(data[filename][2])
                    dest = folder/(key+'.wav')
                    subprocess.run([str(decoder),'-i','-o',str(dest),str(src)],
                                   check=True,stdout=subprocess.DEVNULL)
                    with wave.open(str(dest),'rb') as audio:
                        if not (audio.getsampwidth()==2 and audio.getnframes()>0):
                            raise ValueError(str(dest))
                    used.add((lang,key))
            print(build,lang,len(data),flush=True)
    print('Verified',len(used),'clips in',len({lang for lang,_ in used}),'languages')


if __name__=='__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('client',type=Path)
    args.add_argument('decoder',type=Path)
    args.add_argument('output',type=Path)
    args.add_argument('--modern',type=Path)
    args.add_argument('--build',default='13699633')
    args.add_argument('--narration',type=Path,help='Optional Chinese narration from newport_voice.ps1')
    opt = args.parse_args()
    sources = [(opt.modern,opt.build)] if opt.modern else []
    stage(sources+[(opt.client,'1219756')],opt.decoder,opt.output)
    if opt.narration:
        for key in ('start','repair'):
            source=opt.narration/('newport_'+key+'.wav')
            with wave.open(str(source),'rb') as audio:
                if audio.getframerate()!=22050 or not audio.getnframes():
                    raise ValueError('Expected local Chinese narration: '+str(source))
            dest=opt.output/'zh_cn'/(key+'.wav')
            dest.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(source,dest)
