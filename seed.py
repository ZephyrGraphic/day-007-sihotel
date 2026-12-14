"""Seed demo SIHOTEL — tanggal relatif terhadap hari ini agar dashboard selalu terisi."""
from datetime import date, timedelta
from app import hash_password, create_room_type, create_room, create_guest, create_reservation, add_payment

def seed(conn):
    if conn.execute("SELECT id FROM users LIMIT 1").fetchone():
        return
    users = [("admin", "admin123", "Admin Hotel", "admin"),
             ("frontoffice", "fo123", "Resepsionis Front Office", "front_office"),
             ("housekeeping", "hk123", "Supervisor Housekeeping", "housekeeping"),
             ("viewer", "viewer123", "Pengamat", "viewer")]
    for username, pw, name, role in users:
        conn.execute("INSERT INTO users(username,password_hash,full_name,role) VALUES(?,?,?,?)",
                     (username, hash_password(pw), name, role))
    conn.commit()
    std = create_room_type(conn, {"code": "STD", "name": "Standard", "base_rate": 350000,
                                  "capacity": 2, "amenities": "AC, TV, shower"})
    dlx = create_room_type(conn, {"code": "DLX", "name": "Deluxe", "base_rate": 550000,
                                  "capacity": 3, "amenities": "AC, TV 43in, bathtub, balkon"})
    ste = create_room_type(conn, {"code": "STE", "name": "Suite Keluarga", "base_rate": 950000,
                                  "capacity": 5, "amenities": "2 kamar, ruang keluarga, bathtub"})
    rooms = {}
    for number, tid, floor in [("101", std, 1), ("102", std, 1), ("103", std, 1), ("104", dlx, 1),
                               ("201", std, 2), ("202", dlx, 2), ("203", dlx, 2), ("204", std, 2),
                               ("301", dlx, 3), ("302", ste, 3), ("303", std, 3), ("304", dlx, 3)]:
        rooms[number] = create_room(conn, {"number": number, "room_type_id": tid, "floor": floor})
    conn.execute("UPDATE rooms SET status='MAINTENANCE' WHERE number='303'")
    conn.execute("UPDATE rooms SET status='KOTOR' WHERE number='104'")
    conn.commit()
    guests = {}
    for name, phone, email in [
            ("Budi Santoso", "081234567801", "budi.santoso@example.id"),
            ("Sari Wulandari", "081234567802", "sari.w@example.id"),
            ("Andi Pratama", "081234567803", "andi.p@example.id"),
            ("Dewi Lestari", "081234567804", "dewi.l@example.id"),
            ("Rizky Ramadhan", "081234567805", "rizky.r@example.id"),
            ("Maya Kusuma", "081234567806", "maya.k@example.id"),
            ("Fajar Nugroho", "081234567807", "fajar.n@example.id"),
            ("Intan Permata", "081234567808", "intan.p@example.id")]:
        guests[name] = create_guest(conn, {"name": name, "phone": phone, "email": email,
                                           "id_card": "3202" + phone[-8:], "address": "Sukabumi"})
    t = date.today()
    d = lambda n: (t + timedelta(days=n)).isoformat()
    # Menginap sekarang (sudah check-in, kamar TERISI)
    r1 = create_reservation(conn, {"guest_id": guests["Budi Santoso"], "room_id": rooms["201"],
        "check_in": d(-1), "check_out": d(2), "guests_count": 2, "source": "OTA"})
    add_payment(conn, r1["id"], {"amount": r1["total_amount"], "method": "TRANSFER"})
    r2 = create_reservation(conn, {"guest_id": guests["Sari Wulandari"], "room_id": rooms["302"],
        "check_in": d(-2), "check_out": d(1), "guests_count": 4, "source": "WEBSITE"})
    add_payment(conn, r2["id"], {"amount": 1000000, "method": "QRIS"})
    r3 = create_reservation(conn, {"guest_id": guests["Andi Pratama"], "room_id": rooms["101"],
        "check_in": d(0), "check_out": d(1), "guests_count": 1, "source": "WALK_IN"})
    # Kedatangan hari ini + reservasi mendatang (BOOKED)
    create_reservation(conn, {"guest_id": guests["Dewi Lestari"], "room_id": rooms["202"],
        "check_in": d(0), "check_out": d(3), "guests_count": 2, "source": "TELEPON"})
    r5 = create_reservation(conn, {"guest_id": guests["Rizky Ramadhan"], "room_id": rooms["301"],
        "check_in": d(2), "check_out": d(5), "guests_count": 3, "source": "OTA"})
    add_payment(conn, r5["id"], {"amount": 550000, "method": "KARTU"})
    create_reservation(conn, {"guest_id": guests["Maya Kusuma"], "room_id": rooms["102"],
        "check_in": d(4), "check_out": d(6), "guests_count": 2, "source": "WEBSITE"})
    # Riwayat selesai + batal
    r7 = create_reservation(conn, {"guest_id": guests["Fajar Nugroho"], "room_id": rooms["203"],
        "check_in": d(-5), "check_out": d(-3), "guests_count": 2, "source": "OTA"})
    add_payment(conn, r7["id"], {"amount": r7["total_amount"], "method": "TUNAI"})
    r8 = create_reservation(conn, {"guest_id": guests["Intan Permata"], "room_id": rooms["204"],
        "check_in": d(3), "check_out": d(4), "guests_count": 2, "source": "TELEPON"})
    conn.execute("UPDATE reservations SET status='CHECKED_IN' WHERE id IN (?,?,?)",
                 (r1["id"], r2["id"], r3["id"]))
    conn.execute("UPDATE rooms SET status='TERISI' WHERE number IN ('201','302','101')")
    conn.execute("UPDATE reservations SET status='CHECKED_OUT' WHERE id=?", (r7["id"],))
    conn.execute("UPDATE reservations SET status='CANCELLED' WHERE id=?", (r8["id"],))
    conn.execute("INSERT INTO housekeeping_tasks(room_id,task_type,assigned_to,notes)"
                 " VALUES(?,'BERSIHKAN','Tim HK Pagi','Kamar kotor setelah check-out kemarin')",
                 (rooms["104"],))
    conn.execute("INSERT INTO housekeeping_tasks(room_id,task_type,assigned_to,notes,status)"
                 " VALUES(?,'INSPEKSI','Supervisor HK','Cek AC dan shower sebelum dijual lagi','PENDING')",
                 (rooms["303"],))
    conn.commit()
