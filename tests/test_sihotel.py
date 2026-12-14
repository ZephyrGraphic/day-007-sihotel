import os, sys, tempfile, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app

T = date.today()
D = lambda n: (T + timedelta(days=n)).isoformat()

class SihotelTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db"); os.close(fd)
        self.conn = app.init_db(self.path)
        self.std = app.create_room_type(self.conn, {"code": "STD", "name": "Standard",
                                                    "base_rate": 350000, "capacity": 2})
        self.room = app.create_room(self.conn, {"number": "101", "room_type_id": self.std, "floor": 1})
        self.room2 = app.create_room(self.conn, {"number": "102", "room_type_id": self.std, "floor": 1})
        self.guest = app.create_guest(self.conn, {"name": "Budi Santoso", "email": "budi@example.id"})

    def tearDown(self):
        self.conn.close(); os.unlink(self.path)

    def book(self, room=None, ci=0, co=2, guests=2, **kw):
        return app.create_reservation(self.conn, {
            "guest_id": self.guest, "room_id": room or self.room,
            "check_in": D(ci), "check_out": D(co), "guests_count": guests, **kw})

    def test_nights_and_total(self):
        r = self.book(ci=0, co=3)
        self.assertEqual(r["nights"], 3)
        self.assertEqual(r["total_amount"], 3 * 350000)
        self.assertTrue(r["code"].startswith("RSV-"))

    def test_checkout_must_be_after_checkin(self):
        with self.assertRaises(ValueError): self.book(ci=2, co=2)
        with self.assertRaises(ValueError): self.book(ci=3, co=1)

    def test_overlap_rejected_adjacent_allowed(self):
        self.book(ci=0, co=2)
        with self.assertRaises(ValueError): self.book(ci=1, co=3)
        with self.assertRaises(ValueError): self.book(ci=-1, co=1)
        r = self.book(ci=2, co=4)  # check-in tepat saat tamu sebelumnya check-out: boleh
        self.assertEqual(r["nights"], 2)

    def test_overlap_other_room_allowed(self):
        self.book(ci=0, co=2)
        self.assertEqual(self.book(room=self.room2, ci=0, co=2)["nights"], 2)

    def test_cancelled_frees_room(self):
        r = self.book(ci=0, co=2)
        app.cancel_reservation(self.conn, r["id"])
        self.assertEqual(self.book(ci=0, co=2)["nights"], 2)

    def test_capacity_enforced(self):
        with self.assertRaises(ValueError): self.book(guests=3)

    def test_maintenance_room_cannot_be_booked(self):
        app.set_room_status(self.conn, self.room, "MAINTENANCE")
        with self.assertRaises(ValueError): self.book()

    def test_duplicate_room_number_and_type_code(self):
        with self.assertRaises(ValueError):
            app.create_room(self.conn, {"number": "101", "room_type_id": self.std})
        with self.assertRaises(ValueError):
            app.create_room_type(self.conn, {"code": "STD", "name": "X", "base_rate": 1, "capacity": 1})

    def test_guest_email_validation(self):
        with self.assertRaises(ValueError):
            app.create_guest(self.conn, {"name": "X", "email": "bukan-email"})

    def test_payment_rules(self):
        r = self.book(ci=0, co=2)  # total 700.000
        out = app.add_payment(self.conn, r["id"], {"amount": 300000, "method": "QRIS"})
        self.assertEqual(out["outstanding"], 400000)
        with self.assertRaises(ValueError):  # melebihi sisa
            app.add_payment(self.conn, r["id"], {"amount": 400001, "method": "QRIS"})
        with self.assertRaises(ValueError):  # metode tidak valid
            app.add_payment(self.conn, r["id"], {"amount": 1, "method": "BITCOIN"})
        app.add_payment(self.conn, r["id"], {"amount": 400000, "method": "TUNAI"})
        with self.assertRaises(ValueError):  # sudah lunas
            app.add_payment(self.conn, r["id"], {"amount": 1, "method": "TUNAI"})

    def test_checkin_flow_and_room_status(self):
        r = self.book(ci=0, co=2)
        app.check_in(self.conn, r["id"])
        status = self.conn.execute("SELECT status FROM rooms WHERE id=?", (self.room,)).fetchone()[0]
        self.assertEqual(status, "TERISI")
        with self.assertRaises(ValueError): app.check_in(self.conn, r["id"])  # dua kali

    def test_checkin_before_schedule_rejected(self):
        r = self.book(ci=3, co=5)
        with self.assertRaises(ValueError): app.check_in(self.conn, r["id"])

    def test_checkin_dirty_room_rejected(self):
        r = self.book(ci=0, co=2)
        app.set_room_status(self.conn, self.room, "KOTOR")
        with self.assertRaises(ValueError): app.check_in(self.conn, r["id"])

    def test_checkout_requires_full_payment_and_creates_hk(self):
        r = self.book(ci=0, co=1)
        app.check_in(self.conn, r["id"])
        with self.assertRaises(ValueError): app.check_out(self.conn, r["id"])  # belum bayar
        app.add_payment(self.conn, r["id"], {"amount": r["total_amount"], "method": "KARTU"})
        out = app.check_out(self.conn, r["id"])
        self.assertIsNotNone(out["housekeeping_task_id"])
        status = self.conn.execute("SELECT status FROM rooms WHERE id=?", (self.room,)).fetchone()[0]
        self.assertEqual(status, "KOTOR")

    def test_housekeeping_advance_restores_room(self):
        r = self.book(ci=0, co=1)
        app.check_in(self.conn, r["id"])
        app.add_payment(self.conn, r["id"], {"amount": r["total_amount"], "method": "TUNAI"})
        task = app.check_out(self.conn, r["id"])["housekeeping_task_id"]
        self.assertEqual(app.advance_hk_task(self.conn, task)["status"], "IN_PROGRESS")
        self.assertEqual(self.conn.execute("SELECT status FROM rooms WHERE id=?",
                                           (self.room,)).fetchone()[0], "DIBERSIHKAN")
        self.assertEqual(app.advance_hk_task(self.conn, task)["status"], "DONE")
        self.assertEqual(self.conn.execute("SELECT status FROM rooms WHERE id=?",
                                           (self.room,)).fetchone()[0], "TERSEDIA")
        with self.assertRaises(ValueError): app.advance_hk_task(self.conn, task)

    def test_occupied_room_status_locked(self):
        r = self.book(ci=0, co=1); app.check_in(self.conn, r["id"])
        with self.assertRaises(ValueError):
            app.set_room_status(self.conn, self.room, "TERSEDIA")

    def test_availability_excludes_booked_and_maintenance(self):
        self.book(ci=0, co=2)
        app.set_room_status(self.conn, self.room2, "MAINTENANCE")
        self.assertEqual(app.available_rooms(self.conn, D(0), D(2)), [])
        avail = app.available_rooms(self.conn, D(2), D(3))
        self.assertEqual([a["number"] for a in avail], ["101"])

    def test_dashboard_kpis(self):
        r = self.book(ci=-1, co=2)
        app.add_payment(self.conn, r["id"], {"amount": 350000, "method": "QRIS"})
        self.conn.execute("UPDATE reservations SET status='CHECKED_IN' WHERE id=?", (r["id"],))
        self.conn.execute("UPDATE rooms SET status='TERISI' WHERE id=?", (self.room,))
        self.conn.commit()
        d = app.dashboard(self.conn, today=D(0))
        self.assertEqual(d["total_kamar"], 2)
        self.assertEqual(d["kamar_terisi"], 1)
        self.assertEqual(d["okupansi_persen"], 50.0)
        self.assertEqual(d["pendapatan_terbayar"], 350000)
        self.assertEqual(d["sisa_tagihan_aktif"], 3 * 350000 - 350000)
        self.assertEqual(d["adr"], 350000)

    def test_password_hash_roundtrip(self):
        h = app.hash_password("rahasia")
        self.assertTrue(app.verify_password("rahasia", h))
        self.assertFalse(app.verify_password("salah", h))

if __name__ == "__main__":
    unittest.main()
