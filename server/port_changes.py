# coding: utf-8
"""Native deltas for the 0.7.12 dock. Amounts are deltas, inventory counts absolute."""
import pickle, struct, zlib
import port_tiny, port_crew, port_boxes
from native_bootstrap import player_name_bytes, stream

def blob(data):
    size=len(data)
    if size>65520: raise ValueError('Port message exceeds limit')
    return (chr(size) if size<255 else chr(255)+struct.pack('<I',size)[:3])+data

def call(name, data):
    return dict(name=name,data=data.encode('hex'))

def result(tx,error=None):
    return call('receiveTransactionState',struct.pack('<I',tx)+blob(port_tiny.dumps(error or {})))

def notice(text):
    # 1219756 ADMIN_TEXT_MESSAGE carries a compressed UTF-8 body.
    body=zlib.compress(pickle.dumps(text.encode('utf-8'),2))
    return stream('onGetSystemMessage',dict(typeId=11,data=body))

def slot_delta(first,second):
    out={}
    for i,(a,b) in enumerate(zip(first,second)):
        if a==b:continue
        d={}
        if i in (1,2):
            if a[1]!=b[1]:d['autobuy']=b[1]
            if i==1 and a[2]!=b[2]:d['colorSchemes']=dict(b[2])
            a,b=a[0],b[0]
        if i in (0,2):
            size=max(len(a),len(b))
            a=list(a)+[0]*(size-len(a))
            b=list(b)+[0]*(size-len(b))
        common=min(len(a),len(b))
        # The 1219756 reader rejects tag 6. Send concrete (disabled, item)
        # pairs for the changed prefix, including each intervening slot.
        end=max([j+1 for j in range(common) if a[j]!=b[j]] or [0])
        edits=[([],v) for v in b[:end]]
        if edits:d['slots']=edits
        if len(b)>common:d['add_slots']=[([],v) for v in b[common:]]
        if len(a)>common:d['del_slots']=len(a)-common
        if d:out[i]=d
    return out

def changes(before,after):
    from port_ships import client_ship, client_storage
    result=port_crew.changes(before,after)
    result.update(port_boxes.changes(before,after))
    if before['dogTags'][0]!=after['dogTags'][0]:
        result['dogTags']={'doll':after['dogTags'][0]}
    for k,name in [('credits','moneyCR'),('gold','moneyGL'),('freeXP','moneyXP'),('eliteXP','moneyELXP'),
                   ('premiumLeft','premium'),('wowsPremiumLeft','wows_premium')]:
        d=after['wallet'][k]-before['wallet'][k]
        if d:result[name]=d
    if before['slots']!=after['slots']:result['freeShipSlots']=after['slots']-before['slots']
    a,b=before['storage'],after['storage']
    storage={k:b.get(k,-1) for k in set(a)|set(b) if a.get(k,-1)!=b.get(k,-1)}
    if storage:result['storage']=client_storage(storage)
    for sid in set(before['hold'])|set(after['hold']):
        a,b=before['hold'].get(sid,{}),after['hold'].get(sid,{})
        if a!=b:
            result.setdefault('hold',{})[sid]={k:b.get(k,0) for k in set(a)|set(b) if a.get(k)!=b.get(k)}
    a,b=dict(before['ships']),dict(after['ships'])
    if set(a)-set(b):result['removedShips']=sorted(set(a)-set(b))
    if set(b)-set(a):result['addedShips']={k:client_ship(k,b[k]) for k in set(b)-set(a)}
    for sid in set(a)&set(b):
        old,new=a[sid],b[sid]
        row={k:new[i] for i,k in enumerate(('own','exp','ucs')) if new[i]!=old[i]}
        if 'ucs' in row:row['ucs']=client_ship(sid,new)[2]
        slots=slot_delta(old[3],new[3])
        if slots:row['slots']=slots
        if row:result.setdefault('changedShips',{})[sid]=row
    return result

def updates(before,after):
    diff=changes(before,after)
    out=[]
    # Unlocking a branch can populate more storage keys than a single native
    # TinyPickle dictionary can carry. Publish the modules before the ships.
    bulk_keys=('storage','addedShips')
    if any(len(diff.get(key,{}))>30 for key in bulk_keys):
        for key in bulk_keys:
            rows=sorted(diff.pop(key,{}).items())
            for start in xrange(0,len(rows),30):
                out.append(call('receiveChanges',blob(port_tiny.dumps({key:dict(rows[start:start+30])}))))
    if diff:out.append(call('receiveChanges',blob(port_tiny.dumps(diff))))
    out.extend(port_boxes.notifications(before,after))
    if diff.get('moneyGL',0)>0 and before['lootboxes']['inStorage']>after['lootboxes']['inStorage']:
        title = u'超级集装箱' if before['lootboxes']['curBoxType']==port_boxes.SUPER else u'经验集装箱'
        out.append(notice(u'%s额外获得　金币 +%d'%(title,diff['moneyGL'])))
    if before['activeShip']!=after['activeShip']:
        out.append(call('receiveActiveShip',struct.pack('<I',after['activeShip'])))
    if before.get('playerName') != after.get('playerName'):
        new_name = player_name_bytes(after)
        if player_name_bytes(before) != new_name:
            out.append(call('changeName', blob(new_name)))
    return out
