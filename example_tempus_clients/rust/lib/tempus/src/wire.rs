//! One tempus/2 connection under the frames: TCP with a PQNoise session on top (`pqnoise`), and TEMPUS's frames, a
//! 4-byte length and a body, cut from the session's stream of plaintext bytes. There is no TLS.
//!
//! One deadline bounds a whole connection, the handshake included. Reads and writes answer with values, not errors.
use crate::crypto::KemKey;
use crate::etf::FRAME_MAX;
use crate::pqnoise::{self, Failed, Session, PROLOGUE};
use std::io::Read;
use std::net::{Shutdown, TcpStream};
use std::time::{Duration, Instant};

/// How long a closing side keeps reading, so that its last frame is not lost to a TCP reset.
const LINGER: Duration = Duration::from_millis(500);

/// The node's audit texts for a session that did not come about.
pub(crate) const PQ_REFUSED: &str = "the session engine refused a handshake message or a transport message; the connection is closed";
pub(crate) const PQ_TIMEOUT: &str = "the handshake was not finished in time; the connection is closed";

/// The text of the node's pq_established audit line.
pub(crate) fn established(server: bool) -> String {
    format!("Noise_pqIK_MLKEM1024_AESGCM_SHA512, prologue tempus/2, mutual, as {}",
            if server { "responder: the initiator's first message opened" } else { "initiator" })
}

pub(crate) enum ReadResult {
    Frame(Vec<u8>),
    Oversize,
    Closed(String),
    Timeout,
    /// A sealed message did not open before any frame was read: there is no tempus/2 session with this peer.
    HandshakeFailed(String),
}

/// A session with one deadline for all of it.
pub(crate) struct Conn {
    session: Option<Session>,
    peer_key: Vec<u8>,
    frames_read: usize,
}

impl Conn {
    /// The PQNoise handshake of a tempus/2 connection on a connected stream. Dialing (`server` false): to the holder
    /// of `peer_key`, with this peer's token as the payload of message 1. Listening: the handshake, and then the
    /// dialer's first transport message is read (it stays in the session for the first frame read), so that the key
    /// of message 1 is the peer's. On failure the stream is closed.
    pub(crate) fn open(stream: TcpStream, identity: &KemKey, token: &[u8], server: bool, deadline: Instant, peer_key: Option<&[u8]>)
                       -> Result<Conn, Failed> {
        let session = if server {
            let mut s = pqnoise::respond(stream, identity, &[], deadline, PROLOGUE)?;
            s.confirm()?;
            s
        } else {
            pqnoise::initiate(stream, identity, peer_key.unwrap_or(&[]), token, deadline, PROLOGUE)?
        };
        let peer_key = session.peer().to_vec();
        Ok(Conn { session: Some(session), peer_key, frames_read: 0 })
    }

    /// The key of the handshake: the 1568 bytes the peer has proved it holds.
    pub(crate) fn peer_key(&self) -> &[u8] {
        &self.peer_key
    }

    /// True when the bytes were handed to the transport. A failure is not reported here: the next read says what happened.
    pub(crate) fn send(&mut self, data: &[u8]) -> bool {
        match self.session.as_mut() {
            Some(s) => s.write(data).is_ok(),
            None => false,
        }
    }

    fn failed(&self, why: Failed) -> ReadResult {
        match why {
            Failed::Timeout => ReadResult::Timeout,
            Failed::Closed(_) => ReadResult::Closed(String::new()),
            Failed::Refused(text) => if self.frames_read == 0 { ReadResult::HandshakeFailed(text) } else { ReadResult::Closed(text) },
        }
    }

    /// The next frame's body. A frame above the ceiling is refused from its length alone: no byte of its body is read.
    pub(crate) fn read(&mut self) -> ReadResult {
        let session = match self.session.as_mut() {
            Some(s) => s,
            None => return ReadResult::Closed(String::new()),
        };
        let head = match session.read(4) {
            Ok(h) => h,
            Err(why) => return self.failed(why),
        };
        let size = u32::from_be_bytes([head[0], head[1], head[2], head[3]]) as usize;
        if size > FRAME_MAX {
            return ReadResult::Oversize;
        }
        match session.read(size) {
            Ok(body) => {
                self.frames_read += 1;
                ReadResult::Frame(body)
            }
            Err(why) => self.failed(why),
        }
    }

    /// Reads and drops what the peer still sends, until it closes or the connection's bound passes (after a
    /// key_rotated frame: closing with the peer's bytes unread could reset the connection and destroy the frame).
    pub(crate) fn drain(&mut self) {
        while let Some(Ok(_)) = self.session.as_mut().map(|s| s.read_some()) {}
    }

    /// Close so that what was last written arrives: TCP end of writing, then read to the peer's end (at most LINGER).
    /// Closing with unread bytes would send a TCP reset, which can destroy a frame (a key_rotated, a reply) the peer
    /// has not yet read. A tempus/2 frame carries its length, so a stream cut short is seen as one: the session needs
    /// no closing message of its own.
    pub(crate) fn close(&mut self) {
        let session = match self.session.take() {
            Some(s) => s,
            None => return,
        };
        let stream = session.stream();
        let until = Instant::now() + LINGER;
        let _ = stream.shutdown(Shutdown::Write);
        let mut buf = [0u8; 4096];
        loop {
            let left = until.saturating_duration_since(Instant::now());
            if left.is_zero() {
                break;
            }
            let _ = stream.set_read_timeout(Some(left.max(Duration::from_millis(1))));
            let mut s = stream;
            match s.read(&mut buf) {
                Ok(0) => break,
                Ok(_) => continue,
                Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
                Err(_) => break,
            }
        }
    }
}

impl Drop for Conn {
    fn drop(&mut self) {
        self.close();
    }
}
