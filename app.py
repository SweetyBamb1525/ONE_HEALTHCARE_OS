"""ONE HEALTHCARE OS - core (local demo only). Python 3.10+, no packages needed."""
import hashlib, hmac, json, os, secrets, sqlite3, time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB = os.getenv("OHOS_DB", "demo.db")
SCHEMA = """
CREATE TABLE hospitals(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE users(id INTEGER PRIMARY KEY, hid INTEGER NOT NULL REFERENCES hospitals,
 email TEXT UNIQUE NOT NULL, role TEXT NOT NULL, salt BLOB, pw BLOB,
 fails INTEGER DEFAULT 0, locked_until REAL DEFAULT 0);
CREATE TABLE sessions(token TEXT PRIMARY KEY, uid INTEGER REFERENCES users, expires REAL);
CREATE TABLE patients(id INTEGER PRIMARY KEY, hid INTEGER NOT NULL REFERENCES hospitals,
 name TEXT NOT NULL, phone TEXT NOT NULL, UNIQUE(hid,id));
CREATE TABLE beds(id INTEGER PRIMARY KEY, hid INTEGER NOT NULL REFERENCES hospitals,
 label TEXT NOT NULL, patient_id INTEGER, UNIQUE(hid,label),
 FOREIGN KEY(hid,patient_id) REFERENCES patients(hid,id));
CREATE UNIQUE INDEX one_bed_per_patient ON beds(patient_id) WHERE patient_id IS NOT NULL;
CREATE TABLE appointments(id INTEGER PRIMARY KEY, hid INTEGER NOT NULL, patient_id INTEGER NOT NULL,
 doctor_id INTEGER NOT NULL REFERENCES users, slot TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'booked'
 CHECK(status IN ('booked','cancelled')), FOREIGN KEY(hid,patient_id) REFERENCES patients(hid,id));
CREATE UNIQUE INDEX one_booking_per_slot ON appointments(doctor_id,slot) WHERE status='booked';
CREATE TABLE audit(id INTEGER PRIMARY KEY, hid INTEGER, uid INTEGER, action TEXT, at REAL);
"""
PERMS = {"admin": {"patients.read", "beds.read", "beds.write", "audit.read", "appts.read"},
         "reception": {"patients.read", "patients.write", "beds.read", "beds.write", "appts.read", "appts.write"},
         "doctor": {"appts.read"},
         "pharmacist": set()}

class Err(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg

def connect():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def hashpw(pw, salt): return hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)

def seed(password):
    c = connect()
    c.executescript(SCHEMA)
    for hid, tag in ((1, "a"), (2, "b")):
        c.execute("INSERT INTO hospitals VALUES(?,?)", (hid, f"DEMO Hospital {tag.upper()}"))
        for role in PERMS:
            salt = os.urandom(16)
            c.execute("INSERT INTO users(hid,email,role,salt,pw) VALUES(?,?,?,?,?)",
                      (hid, f"{role}@{tag}.demo", role, salt, hashpw(password, salt)))
        for n in (1, 2, 3):
            c.execute("INSERT INTO beds(hid,label) VALUES(?,?)", (hid, f"W1-{n}"))
    c.commit(); c.close()

def text(body, key):
    v = body.get(key)
    if not isinstance(v, str) or not v.strip() or len(v) > 200: raise Err(400, f"invalid {key}")
    return v.strip()

def login(c, body):
    u = c.execute("SELECT * FROM users WHERE email=?", (text(body, "email"),)).fetchone()
    pw = text(body, "password")
    if not u or u["locked_until"] > time.time(): raise Err(401, "login failed")
    if not hmac.compare_digest(u["pw"], hashpw(pw, u["salt"])):
        fails = u["fails"] + 1
        c.execute("UPDATE users SET fails=?, locked_until=? WHERE id=?",
                  (fails % 5, time.time() + 900 if fails >= 5 else 0, u["id"]))
        c.commit()
        raise Err(401, "login failed")
    token = secrets.token_urlsafe(32)
    c.execute("UPDATE users SET fails=0 WHERE id=?", (u["id"],))
    c.execute("INSERT INTO sessions VALUES(?,?,?)",
              (hashlib.sha256(token.encode()).hexdigest(), u["id"], time.time() + 3600))
    return {"token": token, "role": u["role"]}

def handle(c, method, path, token, body):
    if (method, path) == ("POST", "/login"): return login(c, body)
    u = c.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.uid WHERE token=? AND expires>?",
                  (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
    if not u: raise Err(401, "not signed in")
    hid = u["hid"]  # always from the session, never from the request

    def need(p):
        if p not in PERMS[u["role"]]: raise Err(403, "not allowed")
    def log(a):
        c.execute("INSERT INTO audit(hid,uid,action,at) VALUES(?,?,?,?)", (hid, u["id"], a, time.time()))
    def rows(q): return [dict(r) for r in c.execute(q, (hid,))]

    if (method, path) == ("GET", "/patients"):
        need("patients.read"); log("patients.list")
        return rows("SELECT id,name,phone FROM patients WHERE hid=? ORDER BY id DESC LIMIT 100")
    if (method, path) == ("POST", "/patients"):
        need("patients.write")
        pid = c.execute("INSERT INTO patients(hid,name,phone) VALUES(?,?,?)",
                        (hid, text(body, "name"), text(body, "phone"))).lastrowid
        log(f"patient.create:{pid}")
        return {"id": pid}
    if (method, path) == ("GET", "/beds"):
        need("beds.read")
        return rows("SELECT id,label,patient_id FROM beds WHERE hid=? ORDER BY label")
    if method == "POST" and path in ("/beds/assign", "/beds/release"):
        need("beds.write")
        bed = body.get("bed_id")
        if path == "/beds/release":
            n = c.execute("UPDATE beds SET patient_id=NULL WHERE id=? AND hid=? AND patient_id IS NOT NULL",
                          (bed, hid)).rowcount
        else:
            pid = body.get("patient_id")
            if not c.execute("SELECT 1 FROM patients WHERE id=? AND hid=?", (pid, hid)).fetchone():
                raise Err(404, "patient not found")
            # single conditional update: two requests cannot both take one bed
            n = c.execute("UPDATE beds SET patient_id=? WHERE id=? AND hid=? AND patient_id IS NULL",
                          (pid, bed, hid)).rowcount
        if not n: raise Err(409, "bed unavailable")
        log(f"{path[1:]}:{bed}")
        return {"ok": True}
    if (method, path) == ("GET", "/appointments"):
        need("appts.read"); log("appointments.list")
        mine = f" AND a.doctor_id={int(u['id'])}" if u["role"] == "doctor" else ""
        return rows("SELECT a.id,a.slot,a.status,p.name AS patient,d.email AS doctor FROM appointments a "
                    "JOIN patients p ON p.id=a.patient_id JOIN users d ON d.id=a.doctor_id "
                    "WHERE a.hid=?" + mine + " ORDER BY a.slot DESC LIMIT 100")
    if (method, path) == ("GET", "/doctors"):
        need("appts.write")
        return rows("SELECT id,email FROM users WHERE hid=? AND role='doctor'")
    if (method, path) == ("POST", "/appointments"):
        need("appts.write")
        pid, did, slot = body.get("patient_id"), body.get("doctor_id"), text(body, "slot")
        try:
            ok = datetime.strptime(slot, "%Y-%m-%dT%H:%M")
        except ValueError:
            raise Err(400, "invalid slot")
        if ok.minute % 15 or ok.strftime("%Y-%m-%dT%H:%M") != slot:
            raise Err(400, "use 15-minute slots")
        if not c.execute("SELECT 1 FROM patients WHERE id=? AND hid=?", (pid, hid)).fetchone() or not \
           c.execute("SELECT 1 FROM users WHERE id=? AND hid=? AND role='doctor'", (did, hid)).fetchone():
            raise Err(404, "patient or doctor not found")
        aid = c.execute("INSERT INTO appointments(hid,patient_id,doctor_id,slot) VALUES(?,?,?,?)",
                        (hid, pid, did, slot)).lastrowid
        log(f"appointment.book:{aid}")
        return {"id": aid}
    if (method, path) == ("POST", "/appointments/cancel"):
        need("appts.write")
        aid = body.get("id")
        if not c.execute("UPDATE appointments SET status='cancelled' WHERE id=? AND hid=? AND status='booked'",
                         (aid, hid)).rowcount:
            raise Err(404, "booking not found")
        log(f"appointment.cancel:{aid}")
        return {"ok": True}
    if (method, path) == ("GET", "/audit"):
        need("audit.read")
        return rows("SELECT uid,action,at FROM audit WHERE hid=? ORDER BY id DESC LIMIT 100")
    raise Err(404, "not found")

def dispatch(method, path, token="", body=None):
    c = connect()
    try:
        out = handle(c, method, path, token, body or {})
        c.commit()
        return 200, out
    except Err as e:
        return e.code, {"error": e.msg}
    except (sqlite3.IntegrityError, sqlite3.InterfaceError, sqlite3.ProgrammingError, OverflowError):
        return 409, {"error": "conflicting or invalid data"}
    finally:
        c.close()

class H(BaseHTTPRequestHandler):
    def send(self, code, data, kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(data)
    def run(self):
        if self.command == "GET" and self.path == "/":
            with open(os.path.join(os.path.dirname(__file__), "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html")
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 <= n <= 10000: raise ValueError
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict): raise ValueError
        except ValueError:
            return self.send(400, b'{"error":"bad request"}')
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        code, out = dispatch(self.command, self.path, token, body)
        self.send(code, json.dumps(out).encode())
    do_GET = do_POST = run

if __name__ == "__main__":
    if not os.path.exists(DB):
        pw = secrets.token_urlsafe(9)
        seed(pw)
        print("DEMO password for all accounts (shown once):", pw)
    print("Open http://127.0.0.1:8000")
    ThreadingHTTPServer(("127.0.0.1", 8000), H).serve_forever()
