use std::fs;
use std::io::{self, Write};
use std::path::Path;

use pbkdf2::pbkdf2_hmac;
use rand::{RngCore, rngs::OsRng};
use sha2::{Digest, Sha256};
use subtle::ConstantTimeEq;
use wgtk::app::login::element::LoginRequest;

const ROUNDS: u32 = 600_000;

pub struct LocalLogin {
    account: String,
    salt: [u8; 16],
    verifier: [u8; 32],
}

pub enum LoginAttempt {
    Accepted,
    Remembered(String),
    Registered(String),
    NeedsRegistration,
    InvalidCredentials,
    InvalidRegistration,
    AlreadyRegistered,
}

// The stock client persists token2 only when "remember password" is checked.
// Keep only a digest, scoped to this profile and invalidated by a password reset.
const TOKEN_LIFETIME: std::time::Duration = std::time::Duration::from_secs(30 * 86400);

fn token_digest(login: &LocalLogin, token: &str) -> [u8; 32] {
    Sha256::new().chain_update(b"offline-0712/remember/v1")
        .chain_update(login.verifier).chain_update(token.as_bytes()).finalize().into()
}

// A client may retransmit password login before entering the base session.
// Either success reply can be the one saved by the client.
#[derive(Default)]
pub struct LoginRetries(Option<(std::time::Instant, String)>);

impl LoginRetries {
    pub fn issue(&mut self, path: &Path) -> io::Result<String> {
        if let Some((when, token)) = &self.0 {
            if when.elapsed() < std::time::Duration::from_secs(15)
                && remembered(path, &LocalLogin::load(path)?.account, token).unwrap_or(false)
            {
                eprintln!("Local login: reused recent token for retry");
                return Ok(token.clone());
            }
        }
        let token = issue_token(path)?;
        self.0 = Some((std::time::Instant::now(), token.clone()));
        Ok(token)
    }
}

fn issue_token(path: &Path) -> io::Result<String> {
    let login = LocalLogin::load(path)?;
    let mut random = [0u8; 16];
    OsRng.fill_bytes(&mut random);
    let token: String = random.iter().map(|b| format!("{b:02x}")).collect();
    let target = path.with_extension("remember");
    let tmp = path.with_extension(format!("{}.tmp", OsRng.next_u64()));
    let mut file = fs::OpenOptions::new().create_new(true).write(true).open(&tmp)?;
    let result = file.write_all(&token_digest(&login, &token)).and_then(|_| file.sync_all());
    drop(file);
    if let Err(error) = result.and_then(|_| fs::rename(&tmp, target)) {
        let _ = fs::remove_file(tmp);
        return Err(error);
    }
    Ok(token)
}

fn remembered(path: &Path, account: &str, token: &str) -> io::Result<bool> {
    if token.len() != 32 || !token.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Ok(false);
    }
    let login = LocalLogin::load(path)?;
    if !account.eq_ignore_ascii_case(&login.account) { return Ok(false); }
    let file = path.with_extension("remember");
    let metadata = fs::metadata(&file)?;
    if metadata.len() != 32 || !matches!(metadata.modified()?.elapsed(), Ok(age) if age < TOKEN_LIFETIME) {
        return Ok(false);
    }
    Ok(bool::from(fs::read(file)?.as_slice().ct_eq(&token_digest(&login, token))))
}

fn valid_player_name(name: &str) -> bool {
    (2..=24).contains(&name.chars().count()) && name.chars().any(char::is_alphanumeric) &&
        name.chars().all(|c| c.is_alphanumeric() || matches!(c, ' ' | '_' | '-'))
}

fn valid_account(account: &str) -> bool {
    let valid_name_char = |byte: u8| byte.is_ascii_alphanumeric() || b"._+-".contains(&byte);
    if account.len() > 100 {
        return false;
    }
    match account.split_once('@') {
        Some((name, domain)) => !name.is_empty() && name.bytes().all(valid_name_char) &&
            domain.contains('.') && domain.split('.').all(|part|
                !part.is_empty() && part.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')),
        None => account.bytes().any(|b| b.is_ascii_alphanumeric()) && account.bytes().all(valid_name_char),
    }
}

fn valid_registration(account: &str, password: &str) -> bool {
    valid_account(account) && (8..=64).contains(&password.len()) &&
        password.bytes().all(|b| (32..=126).contains(&b))
}

pub fn attempt(path: &Path, request: &LoginRequest, initial_signup: bool) -> io::Result<LoginAttempt> {
    use LoginAttempt::*;
    let Ok(credentials) = serde_json::from_str::<serde_json::Value>(&request.username) else {
        return Ok(InvalidCredentials);
    };
    let Some(account) = credentials["login"].as_str() else { return Ok(InvalidCredentials); };
    let registration = match credentials["auth_method"].as_str() {
        Some("basic") => None,
        Some("token2") => {
            let token = credentials["token2"].as_str().unwrap_or_default();
            return Ok(if remembered(path, account, token).unwrap_or(false) {
                Remembered(token.to_owned())
            } else {
                eprintln!("Local login: remembered session rejected");
                InvalidCredentials
            });
        }
        Some(method) => match method.strip_prefix("offline_register:") {
            Some(name) => Some(name.trim()),
            None => return Ok(InvalidCredentials),
        },
        None => return Ok(InvalidCredentials),
    };
    match LocalLogin::load(path) {
        Ok(saved) => return Ok(if saved.verifies(account, &request.password) { Accepted }
            else if registration.is_some() { AlreadyRegistered } else { InvalidCredentials }),
        Err(error) if error.kind() == io::ErrorKind::NotFound => {},
        Err(error) => return Err(error),
    }
    // In the first-run game screen the stock submit button is labeled Register.
    let Some(name) = registration.or(initial_signup.then_some("")) else { return Ok(NeedsRegistration); };
    let name = if name.is_empty() { "OfflinePlayer" } else { name };
    if !valid_registration(account, &request.password) || !valid_player_name(name) { return Ok(InvalidRegistration); }

    let mut salt = [0; 16];
    let mut verifier = [0; 32];
    OsRng.fill_bytes(&mut salt);
    pbkdf2_hmac::<Sha256>(request.password.as_bytes(), &salt, ROUNDS, &mut verifier);
    let hex = |bytes: &[u8]| bytes.iter().map(|byte| format!("{byte:02x}")).collect::<String>();
    let document = serde_json::json!({"schema":1,"account":account,"salt":hex(&salt),"verifier":hex(&verifier),"playerName":name});
    let temporary = path.with_extension(format!("{}.tmp", OsRng.next_u64()));
    let mut output = fs::OpenOptions::new().write(true).create_new(true).open(&temporary)?;
    let written = output.write_all(&serde_json::to_vec(&document)?).and_then(|()| output.sync_all());
    drop(output);
    // Publish the complete verifier without replacing an existing account.
    let result = written.and_then(|()| fs::hard_link(&temporary, path));
    let _ = fs::remove_file(&temporary);
    match result {
        Ok(()) => Ok(Registered(name.to_owned())),
        Err(error) if error.kind() == io::ErrorKind::AlreadyExists => Ok(AlreadyRegistered),
        Err(error) => Err(error),
    }
}

impl LocalLogin {
    pub fn load(path: &Path) -> io::Result<Self> {
        let document: serde_json::Value = serde_json::from_slice(&fs::read(path)?)?;
        let invalid = || io::Error::new(io::ErrorKind::InvalidData, "Invalid local login verifier");
        let account = document["account"].as_str().filter(|s| !s.is_empty()).ok_or_else(invalid)?;
        let read_hex = |field: &str| super::decode_hex(document[field].as_str().ok_or_else(invalid)?);
        if document["schema"] != 1 {
            return Err(invalid());
        }
        Ok(Self {
            account: account.to_owned(),
            salt: read_hex("salt")?.try_into().map_err(|_| invalid())?,
            verifier: read_hex("verifier")?.try_into().map_err(|_| invalid())?,
        })
    }

    fn verifies(&self, account: &str, password: &str) -> bool {
        if !account.eq_ignore_ascii_case(&self.account) || password.is_empty() || password.len() > 256 {
            return false;
        }
        let mut calculated = [0u8; 32];
        pbkdf2_hmac::<Sha256>(password.as_bytes(), &self.salt, ROUNDS, &mut calculated);
        bool::from(calculated.ct_eq(&self.verifier))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn remembered_login_is_profile_bound_and_expires() {
        let path = std::env::temp_dir().join(format!("wws-remember-{}.json", OsRng.next_u64()));
        let write_profile = |v: &str| fs::write(&path, json!({
            "schema":1, "account":"local", "salt":"00".repeat(16), "verifier":v.repeat(32)
        }).to_string()).unwrap();
        write_profile("11");
        let accepts = |name: &str, token: &str| matches!(attempt(&path, &LoginRequest {
            username: json!({"auth_method":"token2","login":name,"token2":token}).to_string(),
            ..LoginRequest::default()
        }, true).unwrap(), LoginAttempt::Remembered(_));
        let mut retries = LoginRetries::default();
        let first = retries.issue(&path).unwrap();
        assert!(retries.issue(&path).unwrap() == first);
        assert!(accepts("LOCAL", &first));
        assert!(!accepts("other", &first));
        assert!(!accepts("local", ""));
        retries.0.as_mut().unwrap().0 -= std::time::Duration::from_secs(16);
        let second = retries.issue(&path).unwrap();
        assert!(!accepts("local", &first));
        assert!(accepts("local", &second));
        write_profile("22");
        assert!(!accepts("local", &second));
        let third = retries.issue(&path).unwrap();
        let file = path.with_extension("remember");
        fs::OpenOptions::new().write(true).open(&file).unwrap()
            .set_modified(std::time::SystemTime::now() - TOKEN_LIFETIME).unwrap();
        assert!(!accepts("local", &third));
        fs::remove_file(file).unwrap();
        assert!(!accepts("local", &third));
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn verifies_only_matching_local_basic_credentials() {
        let path = std::env::temp_dir().join(format!("wws-0712-legacy-login-{}.json", OsRng.next_u64()));
        let salt = [71; 16];
        let mut verifier = [0; 32];
        pbkdf2_hmac::<Sha256>(b"sample local password", &salt, ROUNDS, &mut verifier);
        let login = LocalLogin { account: "offline@local.test".into(), salt, verifier };
        let hex = |bytes: &[u8]| bytes.iter().map(|byte| format!("{byte:02x}")).collect::<String>();
        fs::write(&path, json!({"schema":1,"account":login.account,"salt":hex(&login.salt),"verifier":hex(&login.verifier)}).to_string()).unwrap();
        let username = json!({"login":"OFFLINE@LOCAL.TEST","auth_method":"basic"}).to_string();
        assert!(matches!(attempt(&path, &LoginRequest {
            username: username.clone(), password: "sample local password".into(), ..LoginRequest::default()
        }, false).unwrap(), LoginAttempt::Accepted));
        assert!(matches!(attempt(&path, &LoginRequest {
            username, password: "incorrect password".into(), ..LoginRequest::default()
        }, false).unwrap(), LoginAttempt::InvalidCredentials));
        for username in [json!({"login":"offline@local.test","auth_method":"steam"}).to_string(),
                         json!({"login":"somebody@local.test","auth_method":"basic"}).to_string()] {
            assert!(matches!(attempt(&path, &LoginRequest {
                username, password: "sample local password".into(), ..LoginRequest::default()
            }, true).unwrap(), LoginAttempt::InvalidCredentials));
        }
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn first_launch_registers_stock_native_submit() {
        let path = std::env::temp_dir().join(format!("wws-0712-first-launch-{}.json", OsRng.next_u64()));
        let request = LoginRequest {
            username: json!({"login":"0042","auth_method":"basic"}).to_string(),
            password: "local test-only password".into(),
            ..LoginRequest::default()
        };
        assert!(matches!(attempt(&path, &request, false).unwrap(), LoginAttempt::NeedsRegistration));
        assert!(matches!(attempt(&path, &request, true).unwrap(), LoginAttempt::Registered(name) if name == "OfflinePlayer"));
        assert!(matches!(attempt(&path, &request, false).unwrap(), LoginAttempt::Accepted));
        let saved = LocalLogin::load(&path).unwrap();
        assert_eq!(saved.account, "0042");
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn native_login_app_registers_and_authenticates_the_local_account() {
        use std::net::{Ipv4Addr, SocketAddrV4};
        use std::sync::Arc;
        use std::time::{Duration, Instant};
        use blowfish::{Blowfish, cipher::KeyInit};
        use rand::rngs::OsRng;
        use rsa::RsaPrivateKey;
        use wgtk::app::login::{App, Event, element::{LoginError, LoginResponse}};
        use wgtk::net::bundle::{Bundle, NextElementReader};
        use wgtk::net::proto::Protocol;
        use wgtk::net::socket::PacketSocket;

        let password = "local test-only password";
        let path = std::env::temp_dir().join(format!("wws-0712-native-login-{}.json", OsRng.next_u64()));
        let mut app = App::new("127.0.0.1:0".parse().unwrap()).unwrap();
        app.use_legacy_framing();
        let rsa = Arc::new(RsaPrivateKey::new(&mut OsRng, 1024).unwrap());
        let public_key = rsa.to_public_key();
        app.set_encryption(rsa);
        let server = app.addr().unwrap();
        let base_address = SocketAddrV4::new(Ipv4Addr::LOCALHOST, 20713);
        let server_path = path.clone();
        let worker = std::thread::spawn(move || {
            let mut base = crate::wows_base::WowsBase::bind("127.0.0.1:0".parse().unwrap(), 1).unwrap();
            let mut retries = LoginRetries::default();
            for expected in [false, false, true, false, false, true, true, true] {
                let Event::Login(request) = app.poll_until(Instant::now() + Duration::from_secs(6)) else {
                    panic!("Expected native login request");
                };
                assert_eq!(crate::answer_local_login(&mut app, &mut base, base_address, Some(&server_path), false, &mut retries, request).unwrap(), Some(expected));
            }
            assert!(matches!(app.poll_until(Instant::now() + Duration::from_millis(50)), Event::Timeout));
        });
        let mut socket = PacketSocket::bind("127.0.0.1:0".parse().unwrap()).unwrap();
        socket.use_legacy_framing();
        socket.set_recv_timeout(Some(Duration::from_secs(6))).unwrap();
        let key = vec![57; 16];
        let cipher = Blowfish::new_from_slice(&key).unwrap();
        let mut protocol = Protocol::new();
        let mut token = String::new();
        for (id, method, account, typed) in [(1, "basic", "0042", password),
            (2, "offline_register:海风07", "0042", "short"),
            (3, "offline_register:海风07", "0042", password),
            (4, "offline_register:另一个", "different@local.test", "other password"),
            (5, "basic", "0042", "incorrect password"),
            (6, "basic", "0042", password), (7, "basic", "0042", password),
            (8, "token2", "0042", "")] {
            let mut info = json!({"login":account,"auth_method":method});
            if id == 8 { info["token2"] = json!(token); }
            let request = LoginRequest {
                username: info.to_string(),
                password: typed.into(), blowfish_key: key.clone(), nonce: id, ..LoginRequest::default()
            };
            let mut outgoing = Bundle::new();
            outgoing.element_writer().write_request(request, id, &public_key).unwrap();
            protocol.off_channel(server).prepare(&mut outgoing, false);
            socket.send_bundle_without_encryption(&outgoing, server).unwrap();
            let (packet, sender) = socket.recv().unwrap();
            let mut channel = protocol.accept(packet, sender).unwrap();
            let bundle = channel.next_bundle().unwrap();
            let mut reader = bundle.element_reader();
            let NextElementReader::Reply(reply) = reader.next().unwrap() else {
                panic!("Expected native login reply");
            };
            assert_eq!(reply.request_id(), id);
            match (id, reply.read::<LoginResponse,_>(&cipher).unwrap()) {
                (1 | 2 | 4, LoginResponse::Error(LoginError::InvalidUser, _)) => (),
                (5, LoginResponse::Error(LoginError::InvalidPassword, _)) => (),
                (3 | 6 | 7 | 8, LoginResponse::Success(success)) => {
                    assert_ne!(success.login_key, 0);
                    let msg: serde_json::Value = serde_json::from_str(&success.server_message).unwrap();
                    let returned = msg["token2"].as_str().unwrap();
                    if id >= 7 { assert!(returned == token); }
                    else { token = returned.to_owned(); }
                    assert_eq!(token.len(), 32);
                }
                _ => panic!("Unexpected local login outcome"),
            }
        }
        worker.join().unwrap();
        fs::remove_file(path.with_extension("remember")).unwrap();
        let saved = fs::read_to_string(&path).unwrap();
        assert!(!saved.contains(password));
        assert_eq!(serde_json::from_str::<serde_json::Value>(&saved).unwrap()["playerName"], "海风07");
        assert!(LocalLogin::load(&path).unwrap().verifies("0042", password));
        fs::remove_file(path).unwrap();
    }
}
