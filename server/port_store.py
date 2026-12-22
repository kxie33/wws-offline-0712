"""SQLite state for the independent 1219756 player and test ports."""
import os, sqlite3, time
from xml.etree import ElementTree
import native_msgpack as codec
from native_bootstrap import ROOT, starter

TEST_PROFILE = os.getenv('WWS0712_UI_TEST')=='1'
DB = os.path.join(ROOT, 'saves', 'qa-0712-ui-test.sqlite3' if TEST_PROFILE else 'qa-0712.sqlite3')
PREFS = os.path.join(ROOT, 'client', 'bin', '1219756', 'preferences.xml')

def restore(raw):
    state = codec.loads(str(raw))
    state['ships'] = [(sid, tuple(ship)) for sid,ship in state['ships']]
    cap,rows,assignment = state['crews']
    state['crews'] = (cap, [tuple(row) for row in rows], tuple(assignment))
    state['dogTags'] = tuple(state['dogTags'])
    return state

def select_ship(state, prefs=PREFS):
    try:
        sid = int(ElementTree.parse(prefs).findtext('.//lobby_values/ship'))
    except (IOError, ValueError, TypeError, ElementTree.ParseError):
        return
    if dict(state['ships']).get(sid, (False,))[0]:
        state['activeShip'] = sid

def save(db,state):
    for key in ('premiumLeft','wowsPremiumLeft'):
        state[key+'Until']=int(time.time())+state['wallet'][key] if state['wallet'][key] else 0
    db.execute('INSERT OR REPLACE INTO dock VALUES(1,?)', (sqlite3.Binary(codec.dumps(state)),))
    db.execute('INSERT OR REPLACE INTO profile VALUES(1,?,?)', (state['wallet']['credits'],state['activeShip']))

def read(db):
    state=restore(db.execute('SELECT data FROM dock WHERE id=1').fetchone()[0])
    for key in ('premiumLeft','wowsPremiumLeft'):
        if key+'Until' in state:
            state['wallet'][key]=max(0,state[key+'Until']-int(time.time()))
    return state

def load_profile(path=DB, prefs=PREFS, qa=TEST_PROFILE):
    db = sqlite3.connect(path)
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS profile(id INTEGER PRIMARY KEY,credits INTEGER,activeShip INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS dock(id INTEGER PRIMARY KEY,data BLOB NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS receipts(session TEXT,tx INTEGER,payload BLOB,PRIMARY KEY(session,tx))')
            db.execute('BEGIN IMMEDIATE')
            new_dock=not db.execute('SELECT 1 FROM dock WHERE id=1').fetchone()
            if not new_dock:
                state=read(db)
            else:
                old=db.execute('SELECT credits,activeShip FROM profile WHERE id=1').fetchone()
                state=starter(qa=qa,legacy_ship=old[1] if old else None)
                if old:
                    state['wallet']['credits']=old[0]
                    if old[1] in dict(state['ships']):state['activeShip']=old[1]
            import port_crew,port_ships,port_items,port_boxes
            port_boxes.seed(state,grant_test=new_dock and qa)
            port_ships.seed_premium(state)
            # Migrate missing fields without ever replenishing an existing save.
            state['wallet'].setdefault('coal',0)
            state['wallet'].setdefault('steel',0)
            if not state.get('portSetup'):
                port_ships.seed(state)
                if new_dock and qa:
                    port_crew.seed(state)
                    port_items.seed(state)
                state['portSetup']=1
            port_crew.expire(state)
            # Explicitly fitted old items must use the new native IDs too.
            hiei = dict(state['ships']).get(port_ships.HIEI)
            if hiei and hiei[0]:
                fitted = hiei[3][2][0]
                if fitted:
                    fitted[0] = {4293042096:port_ships.NANO,4284653488:port_ships.NANO_PREMIUM}.get(fitted[0],fitted[0])
                if len(fitted)>1:
                    fitted[1] = {4291993520:port_ships.REBUILD,4283604912:port_ships.REBUILD_PREMIUM}.get(fitted[1],fitted[1])
                if len(fitted)>2 and fitted[2] in (4288847792,4280459184):
                    port_items.give(state,fitted[2])
                    fitted[2] = port_ships.HIEI_RADAR
            for sid in (port_ships.ARP_YAMATO,port_ships.MUSASHI):
                yamato = dict(state['ships']).get(sid)
                if not yamato or not yamato[0]:
                    continue
                fitted = yamato[3][2][0]
                updated = port_ships.yamato_abilities(fitted)
                for old_id,new_id in zip(fitted,updated):
                    if old_id!=new_id and old_id not in (port_ships.REBUILD,port_ships.REBUILD_PREMIUM):
                        port_items.give(state,old_id)
                fitted[:] = updated
            for sid, fighters in port_ships.ARP_FIGHTERS.items():
                cruiser = dict(state['ships']).get(sid)
                if cruiser and cruiser[0]:
                    fitted = cruiser[3][2][0]
                    if len(fitted)>3 and fitted[3] in (4291993520,4283604912):
                        fitted[3]=port_ships.SHIPS[sid]['abilities'][3][int(fitted[3]==4283604912)]
                    if sid==port_ships.MAYA and len(fitted)>1 and fitted[1]==4290944944:
                        fitted[1] = port_ships.MAYA_DEFENSE
                    if len(fitted)>2 and fitted[2] in fighters:
                        port_items.give(state,fitted[2])
                        fitted[2] = port_ships.HIEI_RADAR
            import sekiryu
            carrier = dict(state['ships']).get(sekiryu.SHIP)
            if carrier and carrier[0]:
                fitted = carrier[3][2][0]
                if len(fitted)>1 and fitted[1] in port_ships.SHIPS[sekiryu.BASE]['abilities'][1]:
                    port_items.give(state,fitted[1])
                    fitted[1] = 0
            for sid in port_ships.KONGO:
                vessel = dict(state['ships']).get(sid)
                if vessel and vessel[0]:
                    fitted = vessel[3][2][0]
                    for slot,key in enumerate(fitted[:3]):
                        options = port_ships.SHIPS[sid]['abilities'][slot]
                        if key and key not in options:
                            port_items.give(state,key)
                            fitted[slot] = 0
            takao = dict(state['ships']).get(port_ships.ARP_TAKAO)
            if takao and takao[0]:
                state['hold'].setdefault(port_ships.ARP_TAKAO,{})[port_ships.RED_TAKAO] = 1
            for sid in sorted(port_ships.ARP_CREWS):
                port_crew.deliver_arp(state, sid)
            for sid in sorted(port_ships.AZUR_CREWS):
                port_crew.deliver_azur(state, sid)
            select_ship(state,prefs)
            save(db,state)
            return state
    finally:
        db.close()
