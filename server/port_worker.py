"""Process only this 1219756 local backend's port requests in order."""
from __future__ import print_function
import os,sys,copy,ctypes,struct,json,time,sqlite3,traceback,errno,gc
import port_store,port_tiny,port_changes,port_items,port_crew,port_ships,port_campaigns,port_boxes
import port_tasks,port_web,Queue
from native_bootstrap import ROOT

STATE=os.path.join(ROOT,'state')
REQUESTS_PER_TICK = 16

def battle_collections(active,previous):
    # Keep young-generation collections running. Scanning every immutable
    # mesh and catalog in the worker during a busy frame can take a whole
    # snapshot interval. Restore the original policy on every exit path.
    if active and previous is None:
        previous=gc.get_threshold()
        gc.set_threshold(2500,18,1000000)
    elif not active and previous is not None:
        gc.set_threshold(*previous)
        previous=None
        gc.collect(2)
    return previous

def receipt_scope(session,login,arena):
    key='%s-%s'%(session,login)
    if arena is not None and arena.account_generation:
        key+='-account-%d'%arena.account_generation
    return key

def unblob(data):
    if not data:raise ValueError('Missing byte string')
    n=ord(data[0])
    skip=1
    if n==255:
        n=struct.unpack('<I',data[1:4]+'\0')[0]
        skip=4
    if len(data)!=n+skip:raise ValueError('Invalid byte string size')
    return data[skip:]

def transact(db,session,raw):
    tx=struct.unpack('<I',raw[:4])[0]
    previous=db.execute('SELECT payload FROM receipts WHERE session=? AND tx=?',(session,tx)).fetchone()
    if previous:
        if str(previous[0])!=raw:raise ValueError('Conflicting transaction')
        return [port_changes.result(tx)]
    ops=port_tiny.loads(unblob(raw[4:-4]))
    if not isinstance(ops,list) or not 1<=len(ops)<=64:raise ValueError('Invalid operation list')
    before=port_store.read(db)
    port_store.select_ship(before)
    state=copy.deepcopy(before)
    names=[]
    for row in ops:
        if not isinstance(row,dict):raise ValueError('Invalid operation')
        op=row.pop('op')
        if not isinstance(op,str):raise ValueError('Invalid action name')
        names.append(op)
        if not any(module.apply(state,op,row) for module in (port_ships,port_crew,port_boxes,port_items)):
            raise ValueError('Unhandled dock operation '+repr(op))
    calls=port_changes.updates(before,state)+[port_changes.result(tx)]
    port_store.save(db,state)
    db.execute('INSERT INTO receipts VALUES (?,?,?)',(session,tx,sqlite3.Binary(raw)))
    print('transaction',tx,','.join(names))
    return calls

def dispatch(db,session,method,raw):
    if method==192:return transact(db,session,raw)
    # Account.enqueue in 1219756. Always complete the native WaitModal.
    if method==152 and len(raw)==26 and raw[:2]=='\x02\x01':
        print('enqueue unavailable',struct.unpack('<qqii',raw[2:]))
        return [port_changes.call('onActionFailed',struct.pack('<hh',-1,294))]
    if method not in (143,148,149,151,164):return []
    gateway,command=struct.unpack('BB',raw[:2])
    if method==164:
        if (gateway,command)==(1,23):
            settings=unblob(raw[2:])
            if len(settings)>32768 or not isinstance(port_tiny.loads(settings),dict):
                raise ValueError('Invalid client settings')
            state=port_store.read(db)
            state['settings']=settings
            port_store.save(db,state)
        return []
    fmt={143:'',148:'q',149:'qq',151:'qqq'}[method]
    args=list(struct.unpack('<'+fmt,raw[2:]))
    if gateway!=18 and (gateway,command) not in ((1,25),(1,5)):return []
    before=port_store.read(db)
    state=copy.deepcopy(before)
    for service in (port_campaigns,port_boxes,port_tasks):
        calls=service.handle(state,gateway,command,args)
        if calls is not None:
            sequence=port_changes.updates(before,state)+calls
            if state!=before:port_store.save(db,state)
            print('command',gateway,command,args)
            return sequence
    return []

def process(db,session,method,raw):
    try:
        with db:
            db.execute('BEGIN IMMEDIATE')
            return dispatch(db,session,method,raw)
    except port_items.PurchaseError as error:
        # A rejected transaction still has to release the stock client's dock lock.
        tx=struct.unpack('<I',raw[:4])[0]
        return [port_changes.result(tx,(error.code,{})),port_changes.notice(error.notice)]
    except Exception:
        traceback.print_exc()
        if method==192 and len(raw)>=4:
            return [port_changes.result(struct.unpack('<I',raw[:4])[0],('unknown_error',{}))]
        return []

def read_json(path):
    with open(path,'rb') as f:return json.load(f)

def read_request(path,started):
    try:
        if os.path.getmtime(path)>=started:
            return read_json(path)
    except (IOError,OSError) as error:
        # Windows can briefly deny a read just after an atomic publish.
        # Keep the same sequence and let the battle advance before retrying.
        if error.errno not in (errno.ENOENT,errno.EACCES):
            raise
    return None

def publish(name,payload,directory=None):
    path=os.path.join(STATE if directory is None else directory,name)
    # One buffered write per frame. dump() walks every field of every
    # wire message in Python 2, while dumps() can use its C encoder.
    data=json.dumps(payload,separators=(',',':'))
    with open(path+'.tmp','wb') as f:f.write(data)
    # PowerShell can still be reading the last worker's ready file. Do not
    # remove it before an atomic replacement or fail on a transient share lock.
    if os.name=='nt' and name=='worker-ready.json':
        move=ctypes.windll.kernel32.MoveFileExW
        for attempt in xrange(51):
            if move(unicode(path+'.tmp'),unicode(path),1):
                return
            error=ctypes.GetLastError()
            if error not in (5,32,33) or attempt==50:
                raise ctypes.WinError(error)
            time.sleep(.01)
    else:
        if os.path.exists(path):os.remove(path)
        os.rename(path+'.tmp',path)

def main(pid):
    kernel=ctypes.windll.kernel32
    kernel.OpenProcess.restype=ctypes.c_void_p
    handle=ctypes.c_void_p(kernel.OpenProcess(0x100000,False,pid))
    if not handle.value:raise ValueError('Backend is gone')
    ready=read_json(os.path.join(STATE,'ready.json'))
    if ready['pid']!=pid or ready['bind']!='127.0.0.1:20712':raise ValueError('Unexpected port')
    ipc=ready['nativeIpcDirectory']
    session='%s-%s'%(pid,ready['startedUnix'])
    db=sqlite3.connect(port_store.DB)
    arena=None
    if ready.get('battleWireExperiment'):
        from port_arena import Arena
        arena=Arena(db,clock=getattr(time,'clock',time.time))
    seq=1
    login=0
    request_budget=REQUESTS_PER_TICK
    last_tick=time.time()
    web_calls=Queue.Queue()
    web_seq=0
    http=port_web.start(web_calls.put)
    publish('worker-ready.json',dict(serverPid=pid,startedUnix=ready['startedUnix'],pid=os.getpid()))
    timer = ctypes.windll.winmm if arena else None
    precise_timer = False
    previous_gc = None
    profile = ready.get('testProfile')
    last_frame = None
    next_report = 0.
    try:
        while kernel.WaitForSingleObject(handle,0)==258 and not os.path.exists(os.path.join(STATE,'stop.flag')):
            running = arena is not None and arena.phase=='running'
            if running!=(previous_gc is not None):
                previous_gc=battle_collections(running,previous_gc)
                last_frame=None
                next_report=0.
            if timer and running!=precise_timer:
                if running:
                    precise_timer = timer.timeBeginPeriod(1)==0
                    if not precise_timer:
                        timer = None
                else:
                    timer.timeEndPeriod(1)
                    precise_timer = False
            name='%d-%012d.json'%(pid,seq)
            path=os.path.join(ipc,'native-requests',name)
            calls=[]
            request=read_request(path,ready['startedUnix'])
            outgoing={}
            # Leave a window for ordered input even when a full-fleet tick
            # takes long enough that the very next tick is already due.
            if request is None or request_budget==0:
                request_budget=REQUESTS_PER_TICK
                if running:
                    frame_start=arena.clock()
                try:
                    outgoing=arena.tick() if arena and login else {}
                except Exception:
                    traceback.print_exc()
                    outgoing=arena.recover()
            if outgoing:
                if running:
                    before_publish=arena.clock()
                    # Local IPC metadata only. Use wall time across processes,
                    # never to advance physics or timestamp a native packet.
                    outgoing['frameUnixMs']=int(time.time()*1000)
                arena.serial+=1
                # Publish the physics frame before handling input against
                # that frame, even when the next tick will already be due.
                tick_name='%d-%012d-arena-%012d.json'%(pid,seq,arena.serial)
                publish(os.path.join('native-responses',tick_name),
                        dict(outgoing,serverPid=pid,loginNumber=login,request=tick_name),ipc)
                if running and arena.phase=='running':
                    now=arena.clock()
                    cost=now-frame_start
                    gap=now-last_frame if last_frame is not None else 0.
                    last_frame=now
                    if (profile and (cost>.045 or gap>.08)) or (
                            now>=next_report and (cost>.08 or gap>.12)):
                        next_report=now+1.
                        events=arena.duel.effects.pending
                        sys.stdout.write('arena timing %s cost_ms %s gap_ms %s pending %s trails %s simulation_ms %s publish_ms %s\n'%(
                            round(arena.duel.clock,3),round(cost*1000.,2),round(gap*1000.,2),len(events),
                            sum('vector' in event for event in events),round((before_publish-frame_start)*1000.,2),
                            round((now-before_publish)*1000.,2)))
                outgoing={}
                if request is None:
                    continue
            if request is not None:
                seq+=1
                request_budget-=1
                if request.get('transient'):
                    try:os.remove(path)
                    except OSError:pass
                if request['serverPid']!=pid:continue
                login=request['loginNumber']
                try:
                    if arena and login!=arena.session:
                        # Read once per login. A service-only worker may
                        # outlive the process which built this port profile.
                        try:
                            arena.login_maps=read_json(os.path.join(ROOT,'data','native-bootstrap.json')).get('mapKeys')
                        except (IOError,ValueError):
                            arena.login_maps=None
                    outgoing=arena.handle(request) if arena else None
                except Exception:
                    traceback.print_exc()
                    outgoing=arena.recover()
                if outgoing is None and request['entityType']==3:
                    calls=process(db,receipt_scope(session,login,arena),request['methodId'],request['payload'].decode('hex'))
            elif arena and arena.phase!='port':
                time.sleep(.003 if running else .01)
                continue
            elif login and not web_calls.empty():
                calls=web_calls.get_nowait()
                import operation_center
                if isinstance(calls,operation_center.Launch):
                    outgoing=calls.submit(arena)
                    calls=[]
                web_seq+=1
                name='%d-%012d-web-%012d.json'%(pid,seq,web_seq)
            elif login and time.time()-last_tick>=1:
                last_tick=time.time()
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    state=port_store.read(db)
                    before=copy.deepcopy(state)
                    port_store.select_ship(state)
                    port_boxes.refresh(state,last_tick)
                    if port_crew.expire(state) or before['lootboxes']!=state['lootboxes']:
                        before['activeShip']=state['activeShip']
                        calls=port_changes.updates(before,state)
                    if state!=before:port_store.save(db,state)
                name='%d-%012d-tick-%d.json'%(pid,seq,int(last_tick))
            else:
                time.sleep(.05)
                continue
            if calls or outgoing:
                content=outgoing or dict(sequence=calls)
                data=dict(content,serverPid=pid,loginNumber=login,request=name)
                publish(os.path.join('native-responses',name),data,ipc)
            sys.stdout.flush()
    finally:
        battle_collections(False,previous_gc)
        if precise_timer:
            timer.timeEndPeriod(1)
        http.shutdown()
        http.server_close()
        db.close()
        kernel.CloseHandle(handle)

if __name__=='__main__':main(int(sys.argv[1]))
