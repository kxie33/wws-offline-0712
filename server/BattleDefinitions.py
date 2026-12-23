"""0.7.12 map catalogue record serialized by the local port bootstrap."""
import os
import json
import random
from scenario_catalog import NATIVE_SPACES


RANDOM_MODES = {
    'Standard': ('standard', 'Standard', 1),
    'Domination': ('domination', 'Domination', 7),
    'ArmsRace': ('arms_race', 'Domination', 7),
}
RANDOM_QUEUE, COOP_QUEUE = 1, 2
TEAM_SIZES = {RANDOM_QUEUE:12, COOP_QUEUE:8}
MATCH_GROUPS = {RANDOM_QUEUE:'pvp', COOP_QUEUE:'cooperative'}
# Extra title for the loading screen only. The 1219756 map selector and
# actual battle still use the shared Domination layout and capture components.
ARMS_RACE_ROOM = 15


def room_display_mode(mode,setting):
    return ARMS_RACE_ROOM if mode=='arms_race' else setting.gameMode


# initBattleTypes expands every *sorted, distinct* scenario into the ten
# gCommonTeamsList rows. Arms Race shares the native Domination scenario.
NATIVE_SIZES = (1,2,3,4,5,6,7,8,9,12)
SCENARIOS = sorted(set(mode[1] for mode in RANDOM_MODES.values()))
OCEAN_MAP = '00_CO_ocean'
MAP_CATALOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),'data','arena_maps.json')

_catalog = None


def random_mode():
    return RANDOM_MODES.get(os.environ.get('WWS0712_RANDOM_BATTLE'))


def practice_mode():
    # Only the dedicated test profile can request a small practice scene.
    return (os.environ.get('WWS0712_UI_TEST')=='1' and
            not os.environ.get('WWS0712_RANDOM_BATTLE') and
            os.environ.get('WWS0712_FLEET')!='1')


def queue_modes(queue,tier):
    if queue not in TEAM_SIZES:
        raise ValueError('Unknown battle queue')
    modes = [RANDOM_MODES['Standard'], RANDOM_MODES['Domination']]
    if queue==RANDOM_QUEUE and tier in (9,10,11):
        modes.append(RANDOM_MODES['ArmsRace'])
    return modes


def queue_mode(queue,tier,previous=None):
    if practice_mode():
        return None
    if queue==RANDOM_QUEUE and random_mode():
        return random_mode()
    choices = queue_modes(queue,tier)
    return random.choice([m for m in choices if m[0]!=previous] or choices)


def native_battle_type(mode,queue):
    if not mode:
        return 0
    return SCENARIOS.index(mode[1])*len(NATIVE_SIZES)+NATIVE_SIZES.index(TEAM_SIZES[queue])


class MapSetting:
    def __init__(self):
        self.mapId=0
        self.mapName='spaces/00_CO_ocean'
        self.logic='Default'
        self.gameMode=1
        self.scenario='Standard'
        self.scenarioConfigId=0
        self.matchGroup='pvp'
        self.scenarioUiCategoryId=0
        self.weatherParams={}


def map_catalog():
    global _catalog
    if _catalog is None:
        with open(MAP_CATALOG_PATH,'rb') as source:
            _catalog=json.load(source)['maps']
        _catalog[OCEAN_MAP] = dict(_catalog[OCEAN_MAP],rotation=dict(
            standard=[1,11],domination=[1,11],arms_race=[9,11]))
    return _catalog


def random_map_options(mode):
    if not mode:
        return [OCEAN_MAP]
    return [key for key,row in sorted(map_catalog().items()) if mode[0] in row['rotation']]


def choose_map(mode,previous=None,tier=None,queue=RANDOM_QUEUE):
    requested = os.environ.get('WWS0712_BATTLE_MAP') if queue==RANDOM_QUEUE else None
    enabled = random_map_options(mode)
    if requested:
        if requested not in enabled and requested!=OCEAN_MAP:
            raise ValueError('Unavailable map for this battle mode: '+requested)
        return requested
    if not mode:
        return OCEAN_MAP
    eligible = []
    for key in enabled:
        band = map_catalog()[key]['rotation'][mode[0]]
        # Normal 1219756 maps end at X. Use their X layouts for XI ships.
        upper = 11 if band[1]==10 else band[1]
        if tier is None or band[0]<=tier<=upper:
            eligible.append(key)
    if not eligible:
        raise ValueError('No rotation map for %s at tier %s' % (mode[0],tier))
    choices = [key for key in eligible if key!=previous] or eligible
    return random.choice(choices)


def advertised_maps(mode):
    enabled = random_map_options(mode)
    return [OCEAN_MAP]+[key for key in enabled if key!=OCEAN_MAP]


def random_map(mode,key=OCEAN_MAP,keys=None):
    setting = MapSetting()
    if mode:
        _,setting.scenario,setting.gameMode = mode
    if key!=OCEAN_MAP:
        setting.mapId=(keys or advertised_maps(mode)).index(key)
        setting.mapName='spaces/'+key
        setting.scenarioConfigId=setting.mapId
    return setting


OPERATION_MAPS=['s02_Naval_Defense','s01_NavalBase','s03_Labyrinth','s06_Atoll']+list(NATIVE_SPACES)

def dock_map_keys():
    if practice_mode():
        return [OCEAN_MAP]
    keys = set(key for mode in RANDOM_MODES.values() for key in random_map_options(mode))
    return [OCEAN_MAP]+sorted(keys-{OCEAN_MAP}-set(OPERATION_MAPS))+OPERATION_MAPS


def queue_setting(mode,key,queue,keys=None):
    keys = keys or dock_map_keys()
    setting = random_map(mode,key,keys)
    setting.matchGroup = MATCH_GROUPS[queue]
    if mode:
        setting.scenarioConfigId = SCENARIOS.index(setting.scenario)*len(keys)+setting.mapId
    return setting


def dock_maps():
    # Names are indexed by mapId. A physical map can have several settings
    # (scenario and queue) but keeps the same ID on loading and after battle.
    keys = dock_map_keys()
    settings = []
    if practice_mode():
        settings.append(random_map(None))
    else:
        for queue in sorted(TEAM_SIZES):
            for name in ('Standard','Domination'):
                mode=RANDOM_MODES[name]
                options = advertised_maps(mode)
                if queue==RANDOM_QUEUE and name=='Standard':
                    options = options+[key for key in OPERATION_MAPS if key not in options]
                for key in options:
                    settings.append(queue_setting(mode,key,queue,keys))
    return ['spaces/'+key for key in keys],settings
