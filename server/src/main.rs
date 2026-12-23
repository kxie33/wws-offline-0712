//! Loopback-only native protocol bring-up. Login is refused until BaseApp is ready.
#[cfg(test)]
mod base_transport;
mod account_bootstrap;
mod local_login;
mod wows_base;
use std::fs::{self, OpenOptions};
use std::io::{self, Write};
use std::net::{Ipv4Addr, SocketAddrV4};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use rsa::pkcs8::{DecodePrivateKey, EncodePrivateKey, EncodePublicKey, LineEnding};
use rsa::RsaPrivateKey;
use rand::rngs::OsRng;
use serde_json::json;
use wgtk::app::login::{self, element::LoginError};
use blowfish::{Blowfish, cipher::KeyInit};

fn record(log: &mut impl Write, event: serde_json::Value) -> io::Result<()> {
    serde_json::to_writer(&mut *log, &event)?;
    writeln!(log)?;
    log.flush()
}

fn decode_hex(input: &str) -> io::Result<Vec<u8>> {
    if input.len() > 4_000_000 || input.len() % 2 != 0 { return Err(io::ErrorKind::InvalidData.into()); }
    input.as_bytes().chunks(2).map(|pair| {
        let digits = std::str::from_utf8(pair).map_err(|_| io::ErrorKind::InvalidData)?;
        u8::from_str_radix(digits, 16).map_err(|_| io::ErrorKind::InvalidData.into())
    }).collect()
}

fn queue_file_unavailable(error: &io::Error) -> bool {
    error.kind() == io::ErrorKind::NotFound || matches!(error.raw_os_error(), Some(32 | 33))
}

fn claim_response(path: &Path) -> io::Result<Option<PathBuf>> {
    let claimed = path.with_extension("claimed");
    match fs::rename(path, &claimed) {
        Ok(()) => Ok(Some(claimed)),
        Err(error) if queue_file_unavailable(&error) => Ok(None),
        Err(error) => Err(error),
    }
}

fn answer_local_login(
    app: &mut login::App,
    base: &mut wows_base::WowsBase,
    base_address: SocketAddrV4,
    credentials: Option<&Path>,
    initial_signup: bool,
    retries: &mut local_login::LoginRetries,
    login: login::LoginEvent,
) -> io::Result<Option<bool>> {
    let Some(credentials) = credentials.filter(|_| login.addr.ip().is_loopback()) else {
        app.answer_login_error(login.addr, LoginError::NoBaseApp,
            "Local Account port synchronization is not ready".into());
        return Ok(None);
    };
    let Ok(cipher) = Blowfish::new_from_slice(&login.request.blowfish_key) else {
        app.answer_login_error(login.addr, LoginError::MalformedRequest, String::new());
        return Ok(Some(false));
    };
    use local_login::LoginAttempt::*;
    let (code, message) = match local_login::attempt(credentials, &login.request, initial_signup) {
        Ok(result @ (Accepted | Registered(_) | Remembered(_))) => {
            if let Registered(ref name) = result { base.set_player_name(name)?; }
            let ticket = base.stage_session(login.addr.ip(), Arc::new(cipher))?;
            let token = match result {
                Remembered(token) => {
                    eprintln!("Local login: remembered session accepted");
                    Ok(token)
                }
                _ => retries.issue(credentials),
            };
            let reply = match token {
                Ok(token) => serde_json::json!({"token2": token}).to_string(),
                Err(_) => {
                    eprintln!("Local login: remember option unavailable");
                    "{}".into()
                }
            };
            app.answer_login_success(login.addr, base_address.into(), ticket, reply);
            return Ok(Some(true));
        }
        Ok(NeedsRegistration) => (LoginError::InvalidUser, "请填写本地账号和密码，再点击注册。"),
        Ok(InvalidCredentials) => (LoginError::InvalidPassword, "本地账号或密码不正确。"),
        Ok(InvalidRegistration) => (LoginError::InvalidUser, "请检查账号格式和密码长度。账号支持数字、英文字母或邮箱格式，密码须为 8–64 个可打印的英文字符。"),
        Ok(AlreadyRegistered) => (LoginError::InvalidUser, "此离线存档已有本地账号，请使用原账号登录。"),
        Err(error) => {
            eprintln!("Local account verifier: {error}");
            (LoginError::DatabaseGeneralFailure, "无法读取或保存本地账号。")
        }
    };
    app.answer_login_error(login.addr, code, message.into());
    Ok(Some(false))
}

fn send_streams(base: &mut wows_base::WowsBase, outgoing: &serde_json::Value, allow_battle_wire: bool) -> io::Result<usize> {
    let mut peers = 0;
    if let Some(replies) = outgoing["replies"].as_array() {
        for reply in replies {
            let address = reply["peer"].as_str().and_then(|value| value.parse().ok()).ok_or(io::ErrorKind::InvalidData)?;
            let request_id = reply["requestId"].as_u64().filter(|id| *id <= u32::MAX as u64).ok_or(io::ErrorKind::InvalidData)? as u32;
            let data = decode_hex(reply["data"].as_str().ok_or(io::ErrorKind::InvalidData)?)?;
            peers = base.push_reply(address, request_id, data)?;
        }
    }
    if let Some(messages) = outgoing["wireMessages"].as_array().filter(|_| allow_battle_wire) {
        let live = ["transient", "battleInput"].iter().any(|key| outgoing[key].as_bool() == Some(true));
        let batch = live || outgoing["batchWire"].as_bool() == Some(true);
        let mut updates = Vec::with_capacity(if batch { messages.len() } else { 0 });
        for message in messages {
            let id = message["id"].as_u64().filter(|id| *id < 255).ok_or(io::ErrorKind::InvalidData)? as u8;
            let fixed = message["fixed"].as_bool().ok_or(io::ErrorKind::InvalidData)?;
            let data = decode_hex(message["data"].as_str().ok_or(io::ErrorKind::InvalidData)?)?;
            let width = if message.get("lengthBytes").is_some() {
                let length_bytes = message["lengthBytes"].as_u64().filter(|n| *n <= 4)
                    .ok_or(io::ErrorKind::InvalidData)? as u8;
                if fixed != (length_bytes == 0) { return Err(io::ErrorKind::InvalidData.into()); }
                length_bytes
            } else { if fixed { 0 } else { 2 } };
            if batch {
                updates.push((id,width,data));
            } else {
                peers = base.push_wire_framed(id,width,data)?;
            }
        }
        if batch && !updates.is_empty() {
            peers = base.push_wire_updates(updates, live, outgoing["motionTimeUs"].as_u64())?;
        }
    }
    // Preserve the dependency order of callbacks and resource streams on 1219756.
    for item in ["sequence", "streams", "accountCalls"].iter()
        .filter_map(|key| outgoing[*key].as_array()).flatten() {
        if let Some(name) = item["name"].as_str() {
            let data = if name == "setServerTime" {
                (SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_secs() as u32)
                    .to_le_bytes().to_vec()
            } else {
                decode_hex(item["data"].as_str().ok_or(io::ErrorKind::InvalidData)?)?
            };
            peers = base.send_account_call(name, data)?;
        } else {
            let description = decode_hex(item["description"].as_str().ok_or(io::ErrorKind::InvalidData)?)?;
            let data = decode_hex(item["data"].as_str().ok_or(io::ErrorKind::InvalidData)?)?;
            let resource_id = item["resourceId"].as_u64().and_then(|v| u16::try_from(v).ok())
                .filter(|id| *id != 0).ok_or(io::ErrorKind::InvalidData)?;
            peers = base.push_resource(resource_id, &description, &data)?;
        }
    }
    Ok(peers)
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    let root = arguments.first().map(PathBuf::from).unwrap_or(std::env::current_dir()?);
    let state = root.join("state");
    fs::create_dir_all(&state)?;
    let key_path = state.join("local-login-private.pem");
    let key = if key_path.exists() {
        RsaPrivateKey::from_pkcs8_pem(&fs::read_to_string(&key_path)?)?
    } else {
        let key = RsaPrivateKey::new(&mut OsRng, 2048)?;
        fs::write(&key_path, key.to_pkcs8_pem(LineEnding::LF)?.as_bytes())?;
        key
    };
    fs::write(state.join("local-login-public.pem"), key.to_public_key().to_public_key_pem(LineEnding::LF)?)?;
    if arguments.iter().any(|value| value == "--generate-keys") {
        println!("Generated local-only login key pair");
        return Ok(());
    }
    let port_option = |name: &str, default: u16| -> io::Result<u16> {
        match arguments.iter().position(|value| value == name) {
            Some(index) => arguments.get(index + 1).and_then(|value| value.parse::<u16>().ok())
                .filter(|port| *port > 1024).ok_or_else(|| io::ErrorKind::InvalidInput.into()),
            None => Ok(default),
        }
    };
    let bind = SocketAddrV4::new(Ipv4Addr::LOCALHOST, port_option("--login-port", 20712)?);
    let base_address = SocketAddrV4::new(Ipv4Addr::LOCALHOST, port_option("--base-port", 20713)?);
    let mut app = login::App::new(bind.into())?;
    app.use_legacy_framing();
    app.set_encryption(Arc::new(key));
    let native_schema: serde_json::Value = serde_json::from_slice(&fs::read(root.join("data/native-schema.json"))?)?;
    let creation = account_bootstrap::creation_script(&native_schema)?;
    let mut base = wows_base::WowsBase::bind(base_address.into(), creation.static_components.len() as u8)?;
    base.use_legacy_framing();
    let native_experiment = arguments.iter().any(|value| value == "--native-port-experiment");
    let mut retries = local_login::LoginRetries::default();
    let initial_signup = native_experiment && arguments.iter().any(|value| value == "--initial-local-signup");
    let credentials = native_experiment.then(|| state.join(
        if std::env::var("WWS0712_UI_TEST").as_deref() == Ok("1") { "local-login-test.json" } else { "local-login.json" }));
    if native_experiment {
        let data: serde_json::Value = serde_json::from_slice(&fs::read(root.join("data/native-bootstrap.json"))?)?;
        if let Some(name) = data["playerName"].as_str() { base.set_player_name(name)?; }
    }
    let local_arena = native_experiment && arguments.iter().any(|value| value == "--local-arena")
        && bind.port() == 20712 && base_address.port() == 20713;
    let allow_battle_wire = local_arena || (arguments.iter().any(|value| value == "--battle-experiment")
        && state.join("battle-qa.json").is_file() && bind.port() != 20020 && base_address.port() != 20021);
    let mut log = OpenOptions::new().create(true).append(true).open(state.join("native-login-events.jsonl"))?;
    let mut counts = (0u64, 0u64, 0u64);
    let started = SystemTime::now().duration_since(UNIX_EPOCH)?;
    // Keep prior matches and the current session's processed responses off
    // the hot directory scan. Retain them for native protocol diagnostics.
    let ipc = fs::canonicalize(&state)?.join("native-ipc")
        .join(format!("{}-{}", std::process::id(), started.as_millis()));
    let requests_dir = ipc.join("native-requests");
    let responses_dir = ipc.join("native-responses");
    let processed_dir = ipc.join("processed");
    fs::create_dir_all(&requests_dir)?;
    fs::create_dir_all(&responses_dir)?;
    fs::create_dir_all(&processed_dir)?;
    fs::write(state.join("ready.json"), serde_json::to_vec_pretty(&json!({
        "pid": std::process::id(), "bind": bind.to_string(), "nativePortVerified": false,
        "state": "waiting-for-client", "baseAppReady": true,
        "baseTransportBind": base.address()?.to_string(), "accountReady": false,
        "localBasicConnectionExperiment": native_experiment,
        "battleWireExperiment": allow_battle_wire,
        "localArena": local_arena,
        "testProfile": std::env::var("WWS0712_UI_TEST").as_deref() == Ok("1"),
        "liveWireLengthHeaders": [0,1,2,3,4],
        "startedUnix": started.as_secs(), "nativeIpcDirectory": ipc
    }))?)?;
    println!("Listening on {bind}; native port and local scene enabled: {allow_battle_wire}");
    let mut request_sequence = 0u64;
    let mut bootstrap_due: Option<Instant> = None;
    let mut diagnostics_due = Instant::now();
    let mut last_battle_tick = None;
    let mut view = [None::<(Vec<u8>, Instant)>, None];
    while !state.join("stop.flag").exists() {
        if Instant::now() >= diagnostics_due {
            match fs::write(state.join("native-transport-diagnostics.json"), serde_json::to_vec(&base.diagnostics())?) {
                Ok(()) => {},
                Err(error) if queue_file_unavailable(&error) => {},
                Err(error) => return Err(error.into()),
            }
            diagnostics_due = Instant::now() + Duration::from_secs(1);
        }
        if bootstrap_due.is_some_and(|deadline| Instant::now() >= deadline) {
            let bootstrap: serde_json::Value = serde_json::from_slice(&fs::read(root.join("data/native-bootstrap.json"))?)?;
            let peers = send_streams(&mut base, &bootstrap, allow_battle_wire)?;
            record(&mut log, json!({"event":"native-account-bootstrap-sent", "peers":peers}))?;
            bootstrap_due = None;
        }
        let outbox = state.join("native-outbox.json");
        if native_experiment && outbox.exists() {
            let outgoing: serde_json::Value = serde_json::from_slice(&fs::read(&outbox)?)?;
            let peers = send_streams(&mut base, &outgoing, allow_battle_wire)?;
            fs::rename(&outbox, state.join(format!("native-outbox-processed-{}.json", SystemTime::now().duration_since(UNIX_EPOCH)?.as_millis())))?;
            let blocked = outgoing.get("wireMessages").is_some() && !allow_battle_wire;
            record(&mut log, json!({"event":if blocked { "native-battle-wire-blocked" } else { "native-outbox-sent" }, "peers":peers}))?;
        }
        if native_experiment {
            let mut responses = fs::read_dir(&responses_dir)?
                .filter(|entry| entry.as_ref().map_or(true, |e| e.file_name().to_string_lossy().ends_with(".json")))
                .collect::<Result<Vec<_>, _>>()?;
            responses.sort_by_key(|entry| entry.file_name());
            let mut work = wows_base::BattleWork::new(Instant::now());
            for entry in responses.into_iter().take(16) {
                let Some(claimed) = claim_response(&entry.path())? else { break; };
                let outgoing: serde_json::Value = serde_json::from_slice(&fs::read(&claimed)?)?;
                let transient = outgoing["transient"].as_bool() == Some(true);
                if outgoing["serverPid"].as_u64() == Some(std::process::id() as u64)
                    && outgoing["loginNumber"].as_u64() == Some(counts.1) {
                    if let Some(ms) = outgoing["frameUnixMs"].as_u64() {
                        let received = SystemTime::now().duration_since(UNIX_EPOCH)?.as_millis() as u64;
                        base.worker_frame(ms, received);
                    }
                    let peers = send_streams(&mut base, &outgoing, allow_battle_wire)?;
                    if !transient { record(&mut log, json!({"event":"native-request-response-sent", "request":outgoing["request"], "peers":peers}))?; }
                }
                let retired = if transient { fs::remove_file(&claimed) }
                    else { fs::rename(&claimed, processed_dir.join(entry.file_name()).with_extension("processed")) };
                if let Err(error) = retired {
                    if !queue_file_unavailable(&error) { return Err(error.into()); }
                }
                if allow_battle_wire && work.yield_due(Instant::now()) && base.in_battle() {
                    base.sync_battle_clock(&mut last_battle_tick)?;
                }
            }
        }
        if allow_battle_wire {
            base.sync_battle_clock(&mut last_battle_tick)?;
        }
        // Drain the game socket before waiting on LoginApp. The original client
        // sends frequent acknowledgment-only packets; reading one per 100 ms
        // lets them bury gameplay requests and makes a healthy channel time out.
        let in_battle = allow_battle_wire && base.in_battle();
        let mut work = wows_base::BattleWork::new(Instant::now());
        for _ in 0..128 {
            match base.poll(Duration::from_millis(1)) {
                Ok(Some(event)) => {
                    if event != "wows-idle-packet" && event != "wows-base-method id=0x92 bytes=8" { record(&mut log, json!({"event": event}))?; }
                    if native_experiment && event.contains("wows-account-creation-sent") && root.join("data/native-bootstrap.json").is_file() {
                        bootstrap_due = Some(Instant::now() + Duration::from_millis(350));
                    }
                },
                Ok(None) => break,
                Err(error) => record(&mut log, json!({"event":"base-protocol-error", "kind":format!("{:?}",error.kind()), "detail":error.to_string()}))?,
            }
            if in_battle && work.yield_due(Instant::now()) {
                base.sync_battle_clock(&mut last_battle_tick)?;
                break;
            }
        }
        for (peer, request_id, entity_type, method, data) in base.take_requests() {
            if in_battle && work.yield_due(Instant::now()) {
                base.sync_battle_clock(&mut last_battle_tick)?;
            }
            // 1219756 sends an unchanged camera position every rendered frame.
            // Discrete controls, including orders and button edges, always pass.
            if entity_type == 3 { view = [None, None]; }
            let transient = entity_type == 1 && request_id.is_none() && matches!(method, 42 | 43);
            if transient {
                let slot = &mut view[(method-42) as usize];
                if slot.as_ref().is_some_and(|(last, when)| *last == data ||
                    (method == 42 && when.elapsed() < Duration::from_millis(60))) { continue; }
                *slot = Some((data.clone(), Instant::now()));
            }
            if entity_type == 3 && method == 187 {
                let event = json!({"event":"client-ready", "serverPid":std::process::id(),
                    "loginNumber":counts.1, "build":"0.7.12.1219756",
                    "unix":SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs()});
                fs::write(state.join("port-ready.json"), serde_json::to_vec_pretty(&event)?)?;
                record(&mut log, event)?;
                if !allow_battle_wire { continue; }
            }
            // Keep platform-specific installation metadata out of the offline save.
            if entity_type == 3 && (method == 184 || method == 183 || method == 146) {
                record(&mut log, json!({"event":"account-request", "methodId":method, "size":data.len()}))?;
                continue;
            }
            request_sequence += 1;
            let payload = data.iter().map(|byte| format!("{byte:02x}")).collect::<String>();
            let document = json!({"serverPid":std::process::id(),"loginNumber":counts.1,"sequence":request_sequence,"entityType":entity_type,"methodId":method,"payload":payload,"peer":peer.to_string(),"requestId":request_id,"transient":transient});
            let name = format!("{}-{:012}", std::process::id(), request_sequence);
            let temporary = requests_dir.join(format!("{name}.tmp"));
            fs::write(&temporary, serde_json::to_vec(&document)?)?;
            fs::rename(temporary, requests_dir.join(format!("{name}.json")))?;
        }
        let login_wait_ms = if in_battle { 2 } else if allow_battle_wire { 10 } else { 100 };
        match app.poll_until(Instant::now() + Duration::from_millis(login_wait_ms)) {
            login::Event::Timeout => (),
            login::Event::Ping(ping) => {
                counts.0 += 1;
                record(&mut log, json!({"event":"ping-replied", "peer":ping.addr.to_string(), "number":counts.0}))?;
            }
            login::Event::Login(login) => {
                counts.1 += 1;
                record(&mut log, json!({"event":"login-decoded", "peer":login.addr.to_string(),
                    "protocol":login.request.protocol, "hasDigest":login.request.digest.is_some(),
                    "sessionKeyBytes":login.request.blowfish_key.len(), "number":counts.1}))?;
                match answer_local_login(&mut app, &mut base, base_address, credentials.as_deref(), initial_signup, &mut retries, login)? {
                    Some(true) => record(&mut log, json!({"event":"local-basic-session-issued", "nativePortVerified":false}))?,
                    Some(false) => record(&mut log, json!({"event":"local-basic-session-rejected"}))?,
                    None => (),
                }
            }
            login::Event::IoError(error) => {
                counts.2 += 1;
                record(&mut log, json!({"event":"protocol-error", "peer":error.addr.map(|addr|addr.to_string()),
                    "kind":format!("{:?}",error.error.kind()), "message":error.error.to_string(), "number":counts.2}))?;
            }
            login::Event::Challenge(challenge) => {
                record(&mut log,json!({"event":"challenge", "peer":challenge.addr.to_string()}))?;
            }
        }
    }
    fs::write(state.join("closed.json"), serde_json::to_vec(&json!({"pings":counts.0,"logins":counts.1,"errors":counts.2}))?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::thread;
    use wgtk::net::bundle::{Bundle, NextElementReader};

    #[cfg(windows)]
    #[test]
    fn locked_response_stays_queued_until_the_reader_releases_it() {
        use rand::RngCore;
        use std::os::windows::fs::OpenOptionsExt;

        let path = std::env::temp_dir().join(format!("wws-queue-test-{}-{}.json",
            std::process::id(), OsRng.next_u64()));
        fs::write(&path, b"{}").unwrap();
        let reader = OpenOptions::new().read(true).share_mode(1).open(&path).unwrap();
        assert!(claim_response(&path).unwrap().is_none());
        assert!(path.is_file());
        drop(reader);
        let claimed = claim_response(&path).unwrap().unwrap();
        assert_eq!(fs::read(&claimed).unwrap(), b"{}");
        assert!(claim_response(&path).unwrap().is_none());
        fs::remove_file(claimed).unwrap();
    }
    use wgtk::net::proto::Protocol;
    use wgtk::net::socket::PacketSocket;

    #[test]
    fn mercury_ping_round_trip_over_loopback() { ping_round_trip(false); }

    #[test]
    fn client_1219756_ping_over_loopback() { ping_round_trip(true); }

    fn ping_round_trip(legacy: bool) {
        let mut app = login::App::new("127.0.0.1:0".parse().unwrap()).unwrap();
        if legacy { app.use_legacy_framing(); }
        let server = app.addr().unwrap();
        let worker = thread::spawn(move || match app.poll_until(Instant::now() + Duration::from_secs(3)) {
            login::Event::Ping(ping) => assert!(ping.addr.ip().is_loopback()),
            event => panic!("Expected a loopback ping, received {event:?}"),
        });
        let mut socket = PacketSocket::bind("127.0.0.1:0".parse().unwrap()).unwrap();
        if legacy { socket.use_legacy_framing(); }
        socket.set_recv_timeout(Some(Duration::from_secs(3))).unwrap();
        let mut outgoing = Bundle::new();
        outgoing.element_writer().write_simple_request(login::element::Ping { num: 7 }, 42).unwrap();
        let mut protocol = Protocol::new();
        protocol.off_channel(server).prepare(&mut outgoing, false);
        socket.send_bundle_without_encryption(&outgoing, server).unwrap();
        let (packet, sender) = socket.recv().unwrap();
        assert_eq!(sender, server);
        let mut channel = protocol.accept(packet, sender).unwrap();
        let bundle = channel.next_bundle().unwrap();
        match bundle.element_reader().next().unwrap() {
            NextElementReader::Reply(reply) => assert_eq!(reply.request_id(), 42),
            _ => panic!("Expected a reply"),
        }
        worker.join().unwrap();
    }
}




