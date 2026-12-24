from __future__ import print_function
import os,sys,json,binascii,pickle,zlib,struct,time
from bisect import bisect_right
ROOT=os.path.dirname(os.path.abspath(__file__))
DEFAULT_PLAYER_NAME=u'OfflinePlayer'


def player_name(state):
    name=state.get('playerName')
    if not name:
        fixture='local-login-test.json' if os.getenv('WWS0712_UI_TEST')=='1' else 'local-login.json'
        try:
            with open(os.path.join(ROOT,'state',fixture),'rb') as source:
                name=json.load(source).get('playerName')
        except (IOError,ValueError):
            pass
    name=name or DEFAULT_PLAYER_NAME
    return name.decode('utf-8') if isinstance(name,str) else name


def player_name_bytes(state):
    return player_name(state).encode('utf-8')
# 0.7.12 GatewaysConstants and PlayerAccount.__onStreamCompletePredef.
ROUTES={'onGetPrices':(1,14), 'onGetBaseGP':(1,39), 'onGetClientSettings':(1,19),
        'onGetAccountStats':(1,13), 'onGetPreBattleInfo':(1,27), 'onGetRankBattlesInfo':(1,16),
        'receiveSSEState':(1,5), 'receiveSSEProgress':(1,6), 'receiveState':(5,42),
        'onGetCampaigns':(18,1), 'receiveBattleResults':(1,2), 'onGetSystemMessage':(1,4)}
def stream(name,value):
    gateway,command=ROUTES[name]
    if name=='receiveBattleResults':
        # Account uses its MessagePack decoder only for this result stream.
        import native_msgpack
        data=zlib.compress(native_msgpack.dumps(value))
    else:
        data=zlib.compress(pickle.dumps(value,2))
    crc=zlib.crc32(data)
    if crc>2147483647: crc-=4294967296
    desc=pickle.dumps((len(data),crc),2)
    return dict(resourceId=(gateway<<8)+command,description=binascii.hexlify(desc).decode('ascii'),data=binascii.hexlify(data).decode('ascii'))
SHIPS=(4293834736,4277122768,4279220208)
# Cumulative thresholds from this client's AccountLevelingCommon. Existing
# profiles without a progress counter keep their previously unlocked port.
ACCOUNT_THRESHOLDS=(0,1,5,10,15,20,25,30,35,45,55,70,85,130,200)

def account_tier(points):
    return bisect_right(ACCOUNT_THRESHOLDS,points)

def account_stats(state):
    points=state.get('accountPoints',ACCOUNT_THRESHOLDS[-1])
    tier=account_tier(points)
    seen_features=0x7fffffff if tier==len(ACCOUNT_THRESHOLDS) else 0
    return stream('onGetAccountStats',('full',{1:dict(
        dossier=struct.pack('<37H6I',13,24,*([0]*35+[int(time.time()),0,0,0,0,0])),
        denunciationsLeft=7,praisesLeft=7,karma=0,clubsCreated=0,accTier=tier,accPoints=points,
        accSeen=tier,accSeenFeat=seen_features),'shouldRedirectOnCompletion':False}))

def account_calls(active):
    from BattleDefinitions import dock_maps
    from port_changes import blob
    def compressed(value):
        return zlib.compress(pickle.dumps(value,2))
    def call(name,data=''):
        return dict(name=name,data=binascii.hexlify(data).decode('ascii'))
    return [
        call('curVersion_release_7_12_0_1219756'),
        call('onAccountReallyCreated'),
        call('setServerTime',struct.pack('<I',int(time.time()))),
        call('onGetMapsList',blob(compressed(dock_maps()))+blob(compressed([]))+chr(1)),
        call('onGetDisabledMapsList',blob(pickle.dumps([],2))),
        call('getNationForTutorial',chr(0)),
        call('receiveActiveShip',struct.pack('<I',active))]
def write(streams,queue=False,state=None):
    path=os.path.join(ROOT,'state/native-outbox.json' if queue else 'data/native-bootstrap.json')
    if queue and os.path.exists(path):raise RuntimeError('previous batch pending')
    if queue:
        payload=dict(streams=streams)
    else:
        if state is None:
            from port_store import load_profile
            state=load_profile()
        version,created,clock,maps,disabled,tutorial,active=account_calls(state['activeShip'])
        dock={k:state[k] for k in DOCK_FIELDS}
        from port_ships import client_ship, client_storage
        dock['ships']=[(sid,client_ship(sid,data)) for sid,data in dock['ships']]
        dock['storage']=client_storage(dock['storage'])
        # Keep the same map index on both sides of the port / arena handoff.
        # This local metadata is not part of the native message sequence.
        from BattleDefinitions import dock_map_keys
        payload=dict(playerName=player_name(state),mapKeys=dock_map_keys(),
                     sequence=[version,clock]+streams+[created,stream('receiveState',dock),maps,disabled,tutorial,active])
    with open(path+'.tmp','w') as f:json.dump(payload,f)
    if not queue and os.path.isfile(path):os.remove(path)
    os.rename(path+'.tmp',path)
def crews(ships):
    # CommonCrew.DUMP_FIELDS and CrewsAssignments.restore from the 1219756 client.
    rows=[]
    assignments={}
    for i,sid in enumerate(ships,1):
        params=4293043920 if sid==4277122768 else 4293044208
        rows.append((i,params,'',0,1,[],sid,0,0,0,0,[0,0,0]))
        assignments[i]=sid
    return (4,rows,(assignments,{}))
DOCK_FIELDS='wallet slots unlocks storage hold bots rents ships locked battleLocked broken unarmed crews lootboxes collection dogTags twitch email'.split()
def starter(qa=False,legacy_ship=None):
    ships=SHIPS if qa else (SHIPS[0],)
    if not qa and legacy_ship in SHIPS[1:]:
        ships+=(legacy_ship,)
    wallet=dict(credits=10000,splitCredits={},externalCredits=0,freeXP=0,eliteXP=0,gold=0,
                splitGold={},eventum_1=0,eventum_2=0,premiumLeft=0,wowsPremiumLeft=0,
                isSyncedWithWallet=True,walletStatus=True,coal=0,steel=0)
    if qa:
        wallet.update(credits=500000000,freeXP=20000000,eliteXP=3000000,gold=100000,
                      coal=1200000,steel=100000)
    state=dict(wallet=wallet,slots=12 if qa else 3,activeShip=SHIPS[1] if qa else ships[0],
                unlocks=[],storage={},hold={},bots=[],rents={},
                ships=[(sid,(True,0,'',[[],([],0,[]),([],0),[]])) for sid in ships],locked={},battleLocked={},broken={},unarmed={},
                crews=crews(ships),lootboxes=dict(boughtToday=0,lootExp=0,dropAt=0,inStorage=0,
                curBoxType=0,isLucky=False),collection=dict(currentAlbum=None,albums={}),
                dogTags=({'dollID':4293905328,'slots':{1:4293872560}},[4293905328,4293872560]),twitch=False,email=False)
    if not qa and legacy_ship is None:
        state['accountPoints']=0
    return state

def initial_streams(state=None):
    import port_campaigns,port_tasks
    state=state or {}
    return [stream('onGetPrices',{}),stream('onGetBaseGP',{}),stream('onGetClientSettings',dict(quantationRules=dict(account={},vehicle={}),isIntroMissionBannerEnabled=False,UIsettings=state.get('settings',''))),
            stream('onGetPreBattleInfo',dict(preBattleId=0,preBattleType=0)),
            stream('onGetRankBattlesInfo',({},{},0,'')),
            stream('onGetCampaigns',port_campaigns.initial(state)),
            stream('receiveSSEState',port_tasks.initial(state)),
            account_stats(state)]
if __name__=='__main__':
    from port_store import load_profile
    state=load_profile()
    batch=initial_streams(state)
    write(batch[4:] if '--remaining' in sys.argv else batch, '--queue' in sys.argv,state)

