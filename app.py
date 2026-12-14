#!/usr/bin/env python3
"""SIHOTEL — Reservasi & Housekeeping Hotel. Python 3.12 stdlib + SQLite."""
import csv, hashlib, hmac, io, json, os, re, secrets, sqlite3
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

BASE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("SIHOTEL_DB", BASE / "sihotel.db"))
SESSIONS = {}
ROLES_WRITE = {"admin", "front_office", "housekeeping"}
ROOM_STATUSES = ("TERSEDIA", "TERISI", "KOTOR", "DIBERSIHKAN", "MAINTENANCE")
PAY_METHODS = ("TUNAI", "TRANSFER", "QRIS", "KARTU")
SOURCES = ("WALK_IN", "TELEPON", "OTA", "WEBSITE")
ACTIVE_RES = ("BOOKED", "CHECKED_IN")

def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000)
    return f"{salt}${dk.hex()}"

def verify_password(pw, stored):
    try:
        salt, _ = stored.split("$", 1)
        return hmac.compare_digest(hash_password(pw, salt), stored)
    except Exception:
        return False

def connect(db_path=None):
    conn = sqlite3.connect(db_path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db(db_path=None):
    conn = connect(db_path)
    conn.executescript((BASE / "schema.sql").read_text(encoding="utf-8"))
    conn.commit(); return conn

def audit(conn, user_id, action, entity, entity_id=None, detail=""):
    conn.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,detail) VALUES(?,?,?,?,?)",
                 (user_id, action, entity, entity_id, detail))

def nights(check_in, check_out):
    ci, co = date.fromisoformat(str(check_in)), date.fromisoformat(str(check_out))
    n = (co - ci).days
    if n <= 0: raise ValueError("Tanggal check-out harus setelah check-in (minimal 1 malam)")
    return n

def create_room_type(conn, data, user_id=None):
    code = str(data.get("code", "")).strip().upper()
    name = str(data.get("name", "")).strip()
    if not code or not name: raise ValueError("Kode dan nama tipe kamar wajib diisi")
    rate, cap = int(data["base_rate"]), int(data["capacity"])
    if rate <= 0: raise ValueError("Tarif per malam harus positif")
    if cap <= 0: raise ValueError("Kapasitas tamu harus positif")
    if conn.execute("SELECT id FROM room_types WHERE code=?", (code,)).fetchone():
        raise ValueError("Kode tipe kamar sudah dipakai")
    cur = conn.execute("INSERT INTO room_types(code,name,base_rate,capacity,amenities) VALUES(?,?,?,?,?)",
                       (code, name, rate, cap, str(data.get("amenities", ""))))
    audit(conn, user_id, "CREATE", "room_types", cur.lastrowid, code); conn.commit()
    return cur.lastrowid

def create_room(conn, data, user_id=None):
    number = str(data.get("number", "")).strip()
    if not number: raise ValueError("Nomor kamar wajib diisi")
    type_id = int(data["room_type_id"])
    if not conn.execute("SELECT id FROM room_types WHERE id=?", (type_id,)).fetchone():
        raise ValueError("Tipe kamar tidak ditemukan")
    if conn.execute("SELECT id FROM rooms WHERE number=?", (number,)).fetchone():
        raise ValueError("Nomor kamar sudah ada")
    status = str(data.get("status") or "TERSEDIA").upper()
    if status not in ROOM_STATUSES: raise ValueError("Status kamar tidak valid")
    cur = conn.execute("INSERT INTO rooms(number,room_type_id,floor,status) VALUES(?,?,?,?)",
                       (number, type_id, int(data.get("floor") or 1), status))
    audit(conn, user_id, "CREATE", "rooms", cur.lastrowid, number); conn.commit()
    return cur.lastrowid

def set_room_status(conn, room_id, status, user_id=None):
    if status not in ROOM_STATUSES: raise ValueError("Status kamar tidak valid")
    r = conn.execute("SELECT id,status FROM rooms WHERE id=?", (room_id,)).fetchone()
    if not r: raise ValueError("Kamar tidak ditemukan")
    if r["status"] == "TERISI" and status != "TERISI":
        raise ValueError("Kamar sedang terisi tamu; lakukan check-out dulu")
    conn.execute("UPDATE rooms SET status=? WHERE id=?", (status, room_id))
    audit(conn, user_id, "STATUS", "rooms", room_id, status); conn.commit()

def create_guest(conn, data, user_id=None):
    name = str(data.get("name", "")).strip()
    if not name: raise ValueError("Nama tamu wajib diisi")
    email = str(data.get("email", "")).strip()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Format email tidak valid")
    cur = conn.execute("INSERT INTO guests(name,phone,email,id_card,address) VALUES(?,?,?,?,?)",
                       (name, str(data.get("phone", "")), email,
                        str(data.get("id_card", "")), str(data.get("address", ""))))
    audit(conn, user_id, "CREATE", "guests", cur.lastrowid, name); conn.commit()
    return cur.lastrowid

def _overlap(conn, room_id, check_in, check_out, exclude_id=None):
    """Reservasi aktif yang tumpang tindih [check_in, check_out)."""
    return conn.execute(
        "SELECT id,code FROM reservations WHERE room_id=? AND status IN ('BOOKED','CHECKED_IN')"
        " AND check_in < ? AND check_out > ? AND (? IS NULL OR id<>?) LIMIT 1",
        (room_id, check_out, check_in, exclude_id, exclude_id)).fetchone()

def create_reservation(conn, data, user_id=None):
    guest_id, room_id = int(data["guest_id"]), int(data["room_id"])
    if not conn.execute("SELECT id FROM guests WHERE id=?", (guest_id,)).fetchone():
        raise ValueError("Tamu tidak ditemukan")
    room = conn.execute(
        "SELECT r.id,r.number,r.status,t.base_rate,t.capacity FROM rooms r"
        " JOIN room_types t ON t.id=r.room_type_id WHERE r.id=?", (room_id,)).fetchone()
    if not room: raise ValueError("Kamar tidak ditemukan")
    if room["status"] == "MAINTENANCE":
        raise ValueError(f"Kamar {room['number']} sedang maintenance, tidak bisa direservasi")
    ci, co = str(data["check_in"]), str(data["check_out"])
    n = nights(ci, co)
    guests = int(data.get("guests_count") or 1)
    if guests <= 0: raise ValueError("Jumlah tamu harus positif")
    if guests > room["capacity"]:
        raise ValueError(f"Kapasitas kamar {room['number']} hanya {room['capacity']} tamu")
    source = str(data.get("source") or "WALK_IN").upper()
    if source not in SOURCES: raise ValueError("Sumber reservasi tidak valid")
    clash = _overlap(conn, room_id, ci, co)
    if clash:
        raise ValueError(f"Kamar {room['number']} sudah dipesan pada rentang itu ({clash['code']})")
    rate = int(data.get("nightly_rate") or room["base_rate"])
    if rate <= 0: raise ValueError("Tarif per malam harus positif")
    total = rate * n
    code = "RSV-" + secrets.token_hex(3).upper()
    while conn.execute("SELECT id FROM reservations WHERE code=?", (code,)).fetchone():
        code = "RSV-" + secrets.token_hex(3).upper()
    cur = conn.execute(
        "INSERT INTO reservations(code,guest_id,room_id,check_in,check_out,guests_count,"
        "nightly_rate,total_amount,source,notes) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (code, guest_id, room_id, ci, co, guests, rate, total, source, str(data.get("notes", ""))))
    audit(conn, user_id, "CREATE", "reservations", cur.lastrowid, f"{code} {n} malam total={total}")
    conn.commit()
    return {"id": cur.lastrowid, "code": code, "nights": n, "total_amount": total}

def _reservation(conn, res_id):
    r = conn.execute("SELECT id,code,room_id,status,total_amount,check_in,check_out"
                     " FROM reservations WHERE id=?", (res_id,)).fetchone()
    if not r: raise ValueError("Reservasi tidak ditemukan")
    return r

def paid_amount(conn, res_id):
    return conn.execute("SELECT COALESCE(SUM(amount),0) n FROM payments WHERE reservation_id=?",
                        (res_id,)).fetchone()["n"]

def add_payment(conn, res_id, data, user_id=None):
    r = _reservation(conn, res_id)
    if r["status"] in ("CANCELLED", "NO_SHOW"):
        raise ValueError(f"Reservasi {r['status']} tidak bisa menerima pembayaran")
    method = str(data.get("method", "")).upper()
    if method not in PAY_METHODS: raise ValueError("Metode bayar tidak valid")
    amount = int(data["amount"])
    if amount <= 0: raise ValueError("Nominal pembayaran harus positif")
    outstanding = r["total_amount"] - paid_amount(conn, res_id)
    if outstanding <= 0: raise ValueError("Reservasi sudah lunas")
    if amount > outstanding:
        raise ValueError(f"Pembayaran melebihi sisa tagihan Rp{outstanding:,}")
    cur = conn.execute("INSERT INTO payments(reservation_id,amount,method) VALUES(?,?,?)",
                       (res_id, amount, method))
    audit(conn, user_id, "PAY", "reservations", res_id, f"{method} {amount}"); conn.commit()
    return {"id": cur.lastrowid, "outstanding": outstanding - amount}

def check_in(conn, res_id, user_id=None, today=None):
    r = _reservation(conn, res_id)
    if r["status"] != "BOOKED":
        raise ValueError(f"Hanya reservasi BOOKED yang bisa check-in (sekarang {r['status']})")
    t = today or date.today().isoformat()
    if t < r["check_in"]:
        raise ValueError(f"Belum waktunya check-in; jadwal masuk {r['check_in']}")
    if t >= r["check_out"]:
        raise ValueError("Rentang menginap sudah lewat; tandai NO_SHOW atau buat reservasi baru")
    room = conn.execute("SELECT number,status FROM rooms WHERE id=?", (r["room_id"],)).fetchone()
    if room["status"] not in ("TERSEDIA",):
        raise ValueError(f"Kamar {room['number']} berstatus {room['status']}, belum siap dihuni")
    conn.execute("UPDATE reservations SET status='CHECKED_IN' WHERE id=?", (res_id,))
    conn.execute("UPDATE rooms SET status='TERISI' WHERE id=?", (r["room_id"],))
    audit(conn, user_id, "CHECK_IN", "reservations", res_id, r["code"]); conn.commit()

def check_out(conn, res_id, user_id=None):
    r = _reservation(conn, res_id)
    if r["status"] != "CHECKED_IN":
        raise ValueError(f"Hanya tamu CHECKED_IN yang bisa check-out (sekarang {r['status']})")
    outstanding = r["total_amount"] - paid_amount(conn, res_id)
    if outstanding > 0:
        raise ValueError(f"Masih ada sisa tagihan Rp{outstanding:,}; lunasi dulu sebelum check-out")
    conn.execute("UPDATE reservations SET status='CHECKED_OUT' WHERE id=?", (res_id,))
    conn.execute("UPDATE rooms SET status='KOTOR' WHERE id=?", (r["room_id"],))
    cur = conn.execute("INSERT INTO housekeeping_tasks(room_id,task_type,notes)"
                       " VALUES(?,'BERSIHKAN',?)", (r["room_id"], f"Setelah check-out {r['code']}"))
    audit(conn, user_id, "CHECK_OUT", "reservations", res_id,
          f"{r['code']} tugas HK #{cur.lastrowid}"); conn.commit()
    return {"housekeeping_task_id": cur.lastrowid}

def cancel_reservation(conn, res_id, user_id=None):
    r = _reservation(conn, res_id)
    if r["status"] != "BOOKED":
        raise ValueError(f"Hanya reservasi BOOKED yang bisa dibatalkan (sekarang {r['status']})")
    conn.execute("UPDATE reservations SET status='CANCELLED' WHERE id=?", (res_id,))
    audit(conn, user_id, "CANCEL", "reservations", res_id, r["code"]); conn.commit()

def create_hk_task(conn, data, user_id=None):
    room_id = int(data["room_id"])
    if not conn.execute("SELECT id FROM rooms WHERE id=?", (room_id,)).fetchone():
        raise ValueError("Kamar tidak ditemukan")
    task_type = str(data.get("task_type") or "BERSIHKAN").upper()
    if task_type not in ("BERSIHKAN", "GANTI_LINEN", "INSPEKSI", "PERBAIKAN_RINGAN"):
        raise ValueError("Jenis tugas housekeeping tidak valid")
    cur = conn.execute("INSERT INTO housekeeping_tasks(room_id,task_type,assigned_to,notes)"
                       " VALUES(?,?,?,?)", (room_id, task_type,
                       str(data.get("assigned_to", "")), str(data.get("notes", ""))))
    audit(conn, user_id, "CREATE", "housekeeping_tasks", cur.lastrowid, task_type); conn.commit()
    return cur.lastrowid

def advance_hk_task(conn, task_id, user_id=None):
    """PENDING -> IN_PROGRESS (kamar DIBERSIHKAN) -> DONE (kamar TERSEDIA bila tidak terisi)."""
    t = conn.execute("SELECT id,room_id,status,task_type FROM housekeeping_tasks WHERE id=?",
                     (task_id,)).fetchone()
    if not t: raise ValueError("Tugas housekeeping tidak ditemukan")
    if t["status"] == "DONE": raise ValueError("Tugas sudah selesai")
    room = conn.execute("SELECT status FROM rooms WHERE id=?", (t["room_id"],)).fetchone()
    if t["status"] == "PENDING":
        conn.execute("UPDATE housekeeping_tasks SET status='IN_PROGRESS' WHERE id=?", (task_id,))
        if room["status"] == "KOTOR":
            conn.execute("UPDATE rooms SET status='DIBERSIHKAN' WHERE id=?", (t["room_id"],))
        new = "IN_PROGRESS"
    else:
        conn.execute("UPDATE housekeeping_tasks SET status='DONE',completed_at=datetime('now')"
                     " WHERE id=?", (task_id,))
        if room["status"] in ("KOTOR", "DIBERSIHKAN"):
            conn.execute("UPDATE rooms SET status='TERSEDIA' WHERE id=?", (t["room_id"],))
        new = "DONE"
    audit(conn, user_id, "HK_" + new, "housekeeping_tasks", task_id, t["task_type"]); conn.commit()
    return {"status": new}

def available_rooms(conn, check_in, check_out, guests=1):
    nights(check_in, check_out)
    rows = conn.execute(
        "SELECT r.id,r.number,r.floor,r.status,t.name AS type_name,t.base_rate,t.capacity"
        " FROM rooms r JOIN room_types t ON t.id=r.room_type_id"
        " WHERE r.status<>'MAINTENANCE' AND t.capacity>=?"
        " AND NOT EXISTS (SELECT 1 FROM reservations v WHERE v.room_id=r.id"
        "   AND v.status IN ('BOOKED','CHECKED_IN') AND v.check_in < ? AND v.check_out > ?)"
        " ORDER BY t.base_rate,r.number LIMIT 100",
        (int(guests), check_out, check_in)).fetchall()
    return [dict(r) for r in rows]

def dashboard(conn, today=None):
    t = today or date.today().isoformat()
    one = lambda sql, p=(): conn.execute(sql, p).fetchone()["n"]
    total_rooms = one("SELECT COUNT(*) n FROM rooms")
    occupied = one("SELECT COUNT(*) n FROM rooms WHERE status='TERISI'")
    sellable = one("SELECT COUNT(*) n FROM rooms WHERE status<>'MAINTENANCE'")
    revenue_paid = one("SELECT COALESCE(SUM(amount),0) n FROM payments")
    outstanding = one(
        "SELECT COALESCE(SUM(v.total_amount - COALESCE(p.paid,0)),0) n FROM reservations v"
        " LEFT JOIN (SELECT reservation_id,SUM(amount) paid FROM payments GROUP BY reservation_id) p"
        " ON p.reservation_id=v.id WHERE v.status IN ('BOOKED','CHECKED_IN')")
    room_nights_sold = one(
        "SELECT COALESCE(SUM(julianday(check_out)-julianday(check_in)),0) n FROM reservations"
        " WHERE status IN ('CHECKED_IN','CHECKED_OUT')")
    room_revenue = one(
        "SELECT COALESCE(SUM(total_amount),0) n FROM reservations"
        " WHERE status IN ('CHECKED_IN','CHECKED_OUT')")
    return {
        "tanggal": t, "total_kamar": total_rooms, "kamar_terisi": occupied,
        "okupansi_persen": round(100 * occupied / sellable, 1) if sellable else None,
        "kamar_tersedia": one("SELECT COUNT(*) n FROM rooms WHERE status='TERSEDIA'"),
        "kamar_kotor": one("SELECT COUNT(*) n FROM rooms WHERE status IN ('KOTOR','DIBERSIHKAN')"),
        "kamar_maintenance": one("SELECT COUNT(*) n FROM rooms WHERE status='MAINTENANCE'"),
        "kedatangan_hari_ini": one("SELECT COUNT(*) n FROM reservations WHERE status='BOOKED' AND check_in=?", (t,)),
        "keberangkatan_hari_ini": one("SELECT COUNT(*) n FROM reservations WHERE status='CHECKED_IN' AND check_out=?", (t,)),
        "reservasi_aktif": one("SELECT COUNT(*) n FROM reservations WHERE status IN ('BOOKED','CHECKED_IN')"),
        "pendapatan_terbayar": revenue_paid, "sisa_tagihan_aktif": outstanding,
        "adr": round(room_revenue / room_nights_sold) if room_nights_sold else None,
        "tugas_hk_terbuka": one("SELECT COUNT(*) n FROM housekeeping_tasks WHERE status<>'DONE'"),
        "status_kamar": [dict(r) for r in conn.execute(
            "SELECT status,COUNT(*) n FROM rooms GROUP BY status ORDER BY status LIMIT 10")],
        "sumber_reservasi": [dict(r) for r in conn.execute(
            "SELECT source,COUNT(*) n FROM reservations WHERE status<>'CANCELLED'"
            " GROUP BY source ORDER BY n DESC LIMIT 10")],
    }

HTML = r"""<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SIHOTEL — Reservasi & Housekeeping</title>
<style>
:root{--bg:#f4f6f8;--card:#fff;--ink:#17202a;--mut:#5b6b7a;--acc:#0f766e;--line:#d9e1e8;--bad:#b42318}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--ink)}
header{background:#134e4a;color:#fff;padding:14px 20px;display:flex;justify-content:space-between;align-items:center}
main{max-width:1180px;margin:20px auto;padding:0 16px 40px}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:14px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.kpi b{font-size:26px;display:block}.kpi span{color:var(--mut);font-size:13px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{border-bottom:1px solid var(--line);padding:8px;text-align:left}th{color:var(--mut)}
input,select,textarea{padding:9px;border:1px solid var(--line);border-radius:7px;margin:4px 4px 4px 0;font:inherit}
button{background:var(--acc);color:#fff;border:0;border-radius:7px;padding:9px 14px;cursor:pointer;font:inherit}
button.ghost{background:#e6eef2;color:var(--ink)}.err{color:var(--bad)}.mut{color:var(--mut)}.row{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.badge{display:inline-block;padding:2px 8px;border-radius:99px;background:#e6eef2;font-size:12px}
:focus-visible{outline:3px solid #5eead4;outline-offset:2px}@media(max-width:640px){table{font-size:12px}}
</style></head><body>
<header><strong>SIHOTEL — Hotel Nusantara Sukabumi</strong><span id="who"></span></header>
<main>
<section class="card" id="loginBox"><h2>Masuk</h2>
<p class="mut">Demo: admin/admin123 · frontoffice/fo123 · housekeeping/hk123 · viewer/viewer123</p>
<div class="row"><input id="u" placeholder="Username" autocomplete="username"><input id="p" type="password" placeholder="Password" autocomplete="current-password">
<button onclick="login()">Masuk</button></div><p class="err" id="loginErr" role="alert"></p></section>
<div id="app" hidden>
<section class="grid" id="kpis" aria-live="polite"></section>
<section class="card"><h2>Papan Kamar</h2><div class="row"><button class="ghost" onclick="loadAll()">Muat ulang</button>
<a href="/api/export/reservations.csv"><button class="ghost" type="button">Ekspor CSV reservasi</button></a>
<a href="/api/export/rooms.csv"><button class="ghost" type="button">Ekspor CSV kamar</button></a></div>
<table><thead><tr><th>Kamar</th><th>Tipe</th><th>Lantai</th><th>Tarif/malam</th><th>Kapasitas</th><th>Status</th></tr></thead>
<tbody id="rooms"></tbody></table></section>
<section class="card"><h2>Reservasi</h2>
<table><thead><tr><th>Kode</th><th>Tamu</th><th>Kamar</th><th>Check-in</th><th>Check-out</th><th>Total</th><th>Terbayar</th><th>Status</th><th>Aksi</th></tr></thead>
<tbody id="reservations"></tbody></table><p class="mut" id="resEmpty"></p>
<h3>Reservasi baru</h3><div class="row">
<select id="rGuest" aria-label="Tamu"></select><select id="rRoom" aria-label="Kamar"></select>
<input id="rIn" type="date" aria-label="Check-in"><input id="rOut" type="date" aria-label="Check-out">
<input id="rGuests" type="number" value="2" min="1" style="width:80px" aria-label="Jumlah tamu">
<select id="rSource"><option>WALK_IN</option><option>TELEPON</option><option>OTA</option><option>WEBSITE</option></select>
<button onclick="addReservation()">Buat reservasi</button>
<button class="ghost" onclick="checkAvail()">Cek kamar kosong</button></div>
<p class="mut" id="avail"></p>
<h3>Tamu baru</h3><div class="row"><input id="gName" placeholder="Nama tamu"><input id="gPhone" placeholder="Telepon">
<input id="gEmail" placeholder="Email"><input id="gId" placeholder="No. KTP/paspor">
<button onclick="addGuest()">Simpan tamu</button></div></section>
<section class="card"><h2>Housekeeping</h2>
<table><thead><tr><th>Kamar</th><th>Tugas</th><th>Petugas</th><th>Catatan</th><th>Status</th><th>Aksi</th></tr></thead>
<tbody id="hk"></tbody></table><p class="mut" id="hkEmpty"></p></section>
<p class="err" id="err" role="alert"></p>
</div></main>
<script>
const $=id=>document.getElementById(id), rp=n=>'Rp'+Number(n||0).toLocaleString('id-ID');
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path,opt={}){const r=await fetch(path,{headers:{'Content-Type':'application/json'},...opt});
 const d=await r.json().catch(()=>({})); if(!r.ok) throw new Error(d.error||('HTTP '+r.status)); return d;}
async function login(){try{const me=await api('/api/login',{method:'POST',body:JSON.stringify({username:$('u').value,password:$('p').value})});
 $('who').textContent=me.full_name+' ('+me.role+')';$('loginBox').hidden=true;$('app').hidden=false;loadAll();}
 catch(e){$('loginErr').textContent=e.message}}
async function loadAll(){try{$('err').textContent='';const d=await api('/api/dashboard');
 const k=[['Okupansi',d.okupansi_persen==null?'-':d.okupansi_persen+'%'],['Kamar terisi',d.kamar_terisi+' / '+d.total_kamar],
 ['Kamar tersedia',d.kamar_tersedia],['Kotor/dibersihkan',d.kamar_kotor],
 ['Kedatangan hari ini',d.kedatangan_hari_ini],['Keberangkatan hari ini',d.keberangkatan_hari_ini],
 ['Pendapatan terbayar',rp(d.pendapatan_terbayar)],['Sisa tagihan aktif',rp(d.sisa_tagihan_aktif)],
 ['ADR',d.adr==null?'-':rp(d.adr)],['Tugas HK terbuka',d.tugas_hk_terbuka]];
 $('kpis').innerHTML=k.map(x=>`<div class="card kpi"><b>${esc(x[1])}</b><span>${esc(x[0])}</span></div>`).join('');
 const [rooms,guests,res,hk]=await Promise.all([api('/api/rooms?limit=100'),api('/api/guests?limit=100'),
  api('/api/reservations?limit=50'),api('/api/housekeeping?limit=50')]);
 $('rooms').innerHTML=rooms.items.map(r=>`<tr><td><b>${esc(r.number)}</b></td><td>${esc(r.type_name)}</td><td>${r.floor}</td>
 <td>${rp(r.base_rate)}</td><td>${r.capacity} tamu</td><td><span class="badge">${esc(r.status)}</span></td></tr>`).join('');
 $('rRoom').innerHTML=rooms.items.filter(r=>r.status!=='MAINTENANCE')
  .map(r=>`<option value="${r.id}">${esc(r.number)} — ${esc(r.type_name)} (${rp(r.base_rate)})</option>`).join('');
 $('rGuest').innerHTML=guests.items.map(g=>`<option value="${g.id}">${esc(g.name)}</option>`).join('');
 $('reservations').innerHTML=res.items.map(v=>`<tr><td>${esc(v.code)}</td><td>${esc(v.guest_name)}</td><td>${esc(v.room_number)}</td>
 <td>${esc(v.check_in)}</td><td>${esc(v.check_out)}</td><td>${rp(v.total_amount)}</td><td>${rp(v.paid)}</td>
 <td><span class="badge">${esc(v.status)}</span></td><td>${resActions(v)}</td></tr>`).join('');
 $('resEmpty').textContent=res.items.length?'':'Belum ada reservasi.';
 $('hk').innerHTML=hk.items.map(t=>`<tr><td><b>${esc(t.room_number)}</b></td><td>${esc(t.task_type)}</td>
 <td>${esc(t.assigned_to)||'-'}</td><td>${esc(t.notes)}</td><td><span class="badge">${esc(t.status)}</span></td>
 <td>${t.status!=='DONE'?`<button onclick="advanceHk(${t.id})">${t.status==='PENDING'?'Mulai':'Selesai'}</button>`:''}</td></tr>`).join('');
 $('hkEmpty').textContent=hk.items.length?'':'Tidak ada tugas housekeeping.';
 const t=new Date(), t2=new Date(Date.now()+864e5);
 $('rIn').value=t.toISOString().slice(0,10);$('rOut').value=t2.toISOString().slice(0,10);
 }catch(e){$('err').textContent=e.message}}
function resActions(v){let a='';
 if(v.status==='BOOKED')a+=`<button onclick="resAct(${v.id},'check-in')">Check-in</button> <button class="ghost" onclick="resAct(${v.id},'cancel')">Batal</button> `;
 if(v.status==='CHECKED_IN')a+=`<button onclick="resAct(${v.id},'check-out')">Check-out</button> `;
 if(['BOOKED','CHECKED_IN'].includes(v.status)&&v.paid<v.total_amount)
  a+=`<button class="ghost" onclick="payRes(${v.id},${v.total_amount-v.paid})">Bayar sisa ${rp(v.total_amount-v.paid)}</button>`;
 return a||'-'}
async function act(fn){try{await fn();await loadAll()}catch(e){$('err').textContent=e.message}}
const addReservation=()=>act(()=>api('/api/reservations',{method:'POST',body:JSON.stringify(
 {guest_id:+$('rGuest').value,room_id:+$('rRoom').value,check_in:$('rIn').value,check_out:$('rOut').value,
  guests_count:+$('rGuests').value,source:$('rSource').value})}));
const addGuest=()=>act(()=>api('/api/guests',{method:'POST',body:JSON.stringify(
 {name:$('gName').value,phone:$('gPhone').value,email:$('gEmail').value,id_card:$('gId').value})}));
const resAct=(id,a)=>act(()=>api(`/api/reservations/${id}/${a}`,{method:'POST',body:'{}'}));
const payRes=(id,amt)=>act(()=>api(`/api/reservations/${id}/pay`,{method:'POST',body:JSON.stringify({amount:amt,method:'QRIS'})}));
const advanceHk=id=>act(()=>api(`/api/housekeeping/${id}/advance`,{method:'POST',body:'{}'}));
async function checkAvail(){try{const d=await api(`/api/availability?check_in=${$('rIn').value}&check_out=${$('rOut').value}&guests=${$('rGuests').value}`);
 $('avail').textContent=d.items.length?('Kamar kosong: '+d.items.map(r=>r.number+' ('+r.type_name+')').join(', ')):'Tidak ada kamar kosong pada rentang itu.';
 }catch(e){$('err').textContent=e.message}}
</script></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_json(self, obj, code=200, headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}
    def current_user(self):
        m = re.search(r"session=([A-Za-z0-9_-]+)", self.headers.get("Cookie", ""))
        return SESSIONS.get(m.group(1)) if m else None
    def require(self, roles=None):
        u = self.current_user()
        if not u: self.send_json({"error": "Belum login"}, 401); return None
        if roles and u["role"] not in roles:
            self.send_json({"error": "Peran Anda tidak berhak melakukan aksi ini"}, 403); return None
        return u
    def do_GET(self):
        parsed = urlparse(self.path); path = parsed.path; qs = parse_qs(parsed.query)
        if path == "/":
            body = HTML.encode(); self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        if path == "/health": return self.send_json({"status": "ok", "app": "SIHOTEL"})
        u = self.require()
        if not u: return
        conn = connect()
        try:
            limit = min(max(int(qs.get("limit", ["50"])[0]), 1), 200)
            offset = max(int(qs.get("offset", ["0"])[0]), 0)
            if path == "/api/me": return self.send_json(u)
            if path == "/api/dashboard": return self.send_json(dashboard(conn))
            if path == "/api/room-types":
                rows = conn.execute("SELECT id,code,name,base_rate,capacity,amenities FROM room_types"
                                    " ORDER BY base_rate LIMIT ? OFFSET ?", (limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/rooms":
                rows = conn.execute(
                    "SELECT r.id,r.number,r.floor,r.status,t.name AS type_name,t.code AS type_code,"
                    "t.base_rate,t.capacity FROM rooms r JOIN room_types t ON t.id=r.room_type_id"
                    " ORDER BY r.floor,r.number LIMIT ? OFFSET ?", (limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/guests":
                q = f"%{qs.get('q',[''])[0]}%"
                rows = conn.execute("SELECT id,name,phone,email,id_card,address FROM guests"
                                    " WHERE name LIKE ? ORDER BY name LIMIT ? OFFSET ?",
                                    (q, limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/reservations":
                status = qs.get("status", [""])[0]
                rows = conn.execute(
                    "SELECT v.id,v.code,v.check_in,v.check_out,v.guests_count,v.nightly_rate,"
                    "v.total_amount,v.status,v.source,g.name AS guest_name,r.number AS room_number,"
                    "COALESCE(p.paid,0) AS paid FROM reservations v"
                    " JOIN guests g ON g.id=v.guest_id JOIN rooms r ON r.id=v.room_id"
                    " LEFT JOIN (SELECT reservation_id,SUM(amount) paid FROM payments"
                    "   GROUP BY reservation_id) p ON p.reservation_id=v.id"
                    " WHERE (?='' OR v.status=?) ORDER BY v.check_in DESC,v.id DESC LIMIT ? OFFSET ?",
                    (status, status, limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/availability":
                try:
                    items = available_rooms(conn, qs.get("check_in", [""])[0],
                                            qs.get("check_out", [""])[0],
                                            qs.get("guests", ["1"])[0])
                except (ValueError, TypeError) as e:
                    return self.send_json({"error": str(e)}, 400)
                return self.send_json({"items": items})
            if path == "/api/housekeeping":
                rows = conn.execute(
                    "SELECT h.id,h.task_type,h.status,h.assigned_to,h.notes,h.created_at,h.completed_at,"
                    "r.number AS room_number,r.status AS room_status FROM housekeeping_tasks h"
                    " JOIN rooms r ON r.id=h.room_id"
                    " ORDER BY CASE h.status WHEN 'PENDING' THEN 0 WHEN 'IN_PROGRESS' THEN 1 ELSE 2 END,"
                    "h.id DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path == "/api/audit":
                if u["role"] != "admin": return self.send_json({"error": "Khusus admin"}, 403)
                rows = conn.execute("SELECT a.id,a.action,a.entity,a.entity_id,a.detail,a.created_at,u.username"
                    " FROM audit_log a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT ? OFFSET ?",
                    (limit, offset)).fetchall()
                return self.send_json({"items": [dict(r) for r in rows]})
            if path in ("/api/export/reservations.csv", "/api/export/rooms.csv"):
                out = io.StringIO(); w = csv.writer(out)
                if path.endswith("reservations.csv"):
                    w.writerow(["kode", "tamu", "kamar", "check_in", "check_out", "tamu_jumlah",
                                "tarif_per_malam", "total", "terbayar", "status", "sumber"])
                    rows = conn.execute(
                        "SELECT v.code,g.name,r.number,v.check_in,v.check_out,v.guests_count,"
                        "v.nightly_rate,v.total_amount,COALESCE(p.paid,0),v.status,v.source"
                        " FROM reservations v JOIN guests g ON g.id=v.guest_id"
                        " JOIN rooms r ON r.id=v.room_id"
                        " LEFT JOIN (SELECT reservation_id,SUM(amount) paid FROM payments"
                        "   GROUP BY reservation_id) p ON p.reservation_id=v.id"
                        " ORDER BY v.check_in DESC LIMIT 5000").fetchall()
                    fname = "reservasi-sihotel.csv"
                else:
                    w.writerow(["kamar", "tipe", "lantai", "tarif_per_malam", "kapasitas", "status"])
                    rows = conn.execute(
                        "SELECT r.number,t.name,r.floor,t.base_rate,t.capacity,r.status FROM rooms r"
                        " JOIN room_types t ON t.id=r.room_type_id ORDER BY r.floor,r.number LIMIT 5000").fetchall()
                    fname = "kamar-sihotel.csv"
                w.writerows([tuple(r) for r in rows])
                body = out.getvalue().encode()
                self.send_response(200); self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f"attachment; filename={fname}")
                self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
            return self.send_json({"error": "Endpoint tidak ditemukan"}, 404)
        finally: conn.close()
    def do_POST(self):
        path = urlparse(self.path).path
        try: data = self.body_json()
        except Exception: return self.send_json({"error": "JSON tidak valid"}, 400)
        conn = connect()
        try:
            if path == "/api/login":
                row = conn.execute("SELECT id,username,password_hash,full_name,role FROM users WHERE username=? AND is_active=1",
                                   (str(data.get("username", "")),)).fetchone()
                if not row or not verify_password(str(data.get("password", "")), row["password_hash"]):
                    return self.send_json({"error": "Username atau password salah"}, 401)
                token = secrets.token_urlsafe(32)
                user = {"id": row["id"], "username": row["username"], "full_name": row["full_name"], "role": row["role"]}
                SESSIONS[token] = user
                return self.send_json(user, headers={"Set-Cookie": f"session={token}; HttpOnly; Path=/; SameSite=Lax"})
            u = self.require(ROLES_WRITE)
            if not u: return
            if path == "/api/logout":
                m = re.search(r"session=([A-Za-z0-9_-]+)", self.headers.get("Cookie", ""))
                if m: SESSIONS.pop(m.group(1), None)
                return self.send_json({"ok": True})
            fo = ("admin", "front_office"); hk = ("admin", "housekeeping")
            if path == "/api/room-types":
                if u["role"] != "admin":
                    return self.send_json({"error": "Hanya admin yang mengelola tipe kamar"}, 403)
                return self.send_json({"id": create_room_type(conn, data, u["id"])}, 201)
            if path == "/api/rooms":
                if u["role"] != "admin":
                    return self.send_json({"error": "Hanya admin yang mengelola kamar"}, 403)
                return self.send_json({"id": create_room(conn, data, u["id"])}, 201)
            m = re.fullmatch(r"/api/rooms/(\d+)/status", path)
            if m:
                if u["role"] not in hk:
                    return self.send_json({"error": "Hanya admin/housekeeping yang mengubah status kamar"}, 403)
                set_room_status(conn, int(m.group(1)), str(data.get("status", "")).upper(), u["id"])
                return self.send_json({"ok": True})
            if path == "/api/guests":
                if u["role"] not in fo:
                    return self.send_json({"error": "Hanya admin/front office yang mengelola tamu"}, 403)
                return self.send_json({"id": create_guest(conn, data, u["id"])}, 201)
            if path == "/api/reservations":
                if u["role"] not in fo:
                    return self.send_json({"error": "Hanya admin/front office yang membuat reservasi"}, 403)
                return self.send_json(create_reservation(conn, data, u["id"]), 201)
            m = re.fullmatch(r"/api/reservations/(\d+)/(check-in|check-out|cancel|pay)", path)
            if m:
                if u["role"] not in fo:
                    return self.send_json({"error": "Hanya admin/front office yang memproses reservasi"}, 403)
                res_id, action = int(m.group(1)), m.group(2)
                if action == "check-in":
                    check_in(conn, res_id, u["id"]); return self.send_json({"ok": True})
                if action == "check-out":
                    return self.send_json(check_out(conn, res_id, u["id"]))
                if action == "cancel":
                    cancel_reservation(conn, res_id, u["id"]); return self.send_json({"ok": True})
                return self.send_json(add_payment(conn, res_id, data, u["id"]), 201)
            if path == "/api/housekeeping":
                if u["role"] not in hk:
                    return self.send_json({"error": "Hanya admin/housekeeping yang membuat tugas HK"}, 403)
                return self.send_json({"id": create_hk_task(conn, data, u["id"])}, 201)
            m = re.fullmatch(r"/api/housekeeping/(\d+)/advance", path)
            if m:
                if u["role"] not in hk:
                    return self.send_json({"error": "Hanya admin/housekeeping yang memproses tugas HK"}, 403)
                return self.send_json(advance_hk_task(conn, int(m.group(1)), u["id"]))
            return self.send_json({"error": "Endpoint tidak ditemukan"}, 404)
        except (ValueError, KeyError, TypeError) as e:
            conn.rollback(); return self.send_json({"error": str(e)}, 400)
        except sqlite3.IntegrityError as e:
            conn.rollback(); return self.send_json({"error": f"Data melanggar aturan database: {e}"}, 400)
        finally: conn.close()

def main():
    from seed import seed
    conn = init_db(); seed(conn); conn.close()
    port = int(os.environ.get("PORT", "8007"))
    print(f"SIHOTEL berjalan di http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()

if __name__ == "__main__":
    main()
