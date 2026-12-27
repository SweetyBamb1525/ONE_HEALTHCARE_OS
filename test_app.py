import os, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
import app

class T(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        app.DB = os.path.join(self.dir.name, "t.db")
        app.seed("test-pass")
    def tearDown(self): self.dir.cleanup()
    def tok(self, who):
        return app.dispatch("POST", "/login", body={"email": who, "password": "test-pass"})[1]["token"]
    def patient(self, t):
        return app.dispatch("POST", "/patients", t, {"name": "Test", "phone": "000"})[1]["id"]

    def test_auth_and_roles(self):
        self.assertEqual(app.dispatch("GET", "/patients")[0], 401)
        self.assertEqual(app.dispatch("GET", "/patients", self.tok("pharmacist@a.demo"))[0], 403)
        self.assertEqual(app.dispatch("GET", "/audit", self.tok("reception@a.demo"))[0], 403)

    def test_hospital_isolation(self):
        a, b = self.tok("reception@a.demo"), self.tok("reception@b.demo")
        pid = self.patient(a)
        self.assertEqual(app.dispatch("GET", "/patients", b)[1], [])
        self.assertEqual(app.dispatch("POST", "/beds/assign", b, {"bed_id": 4, "patient_id": pid})[0], 404)
        self.assertEqual(app.dispatch("POST", "/beds/assign", a, {"bed_id": 4, "patient_id": pid})[0], 409)

    def test_concurrent_bed_booking(self):
        a = self.tok("reception@a.demo")
        ids = [self.patient(a) for _ in range(8)]
        with ThreadPoolExecutor(8) as ex:
            codes = list(ex.map(lambda p: app.dispatch("POST", "/beds/assign", a, {"bed_id": 1, "patient_id": p})[0], ids))
        self.assertEqual(sorted(codes), [200] + [409] * 7)

    def test_lockout(self):
        for _ in range(5):
            app.dispatch("POST", "/login", body={"email": "admin@a.demo", "password": "wrong"})
        self.assertEqual(app.dispatch("POST", "/login", body={"email": "admin@a.demo", "password": "test-pass"})[0], 401)

    def test_appointments(self):
        a, b = self.tok("reception@a.demo"), self.tok("reception@b.demo")
        doc = app.dispatch("GET", "/doctors", a)[1][0]["id"]
        req = {"patient_id": self.patient(a), "doctor_id": doc, "slot": "2027-01-05T10:00"}
        with ThreadPoolExecutor(8) as ex:
            res = list(ex.map(lambda _: app.dispatch("POST", "/appointments", a, req), range(8)))
        self.assertEqual(sorted(r[0] for r in res), [200] + [409] * 7)
        aid = next(r[1]["id"] for r in res if r[0] == 200)
        self.assertEqual(app.dispatch("POST", "/appointments/cancel", b, {"id": aid})[0], 404)
        self.assertEqual(app.dispatch("POST", "/appointments", b, req)[0], 404)
        self.assertEqual(app.dispatch("POST", "/appointments/cancel", a, {"id": aid})[0], 200)
        self.assertEqual(app.dispatch("POST", "/appointments", a, req)[0], 200)
        d = self.tok("doctor@a.demo")
        self.assertEqual(len(app.dispatch("GET", "/appointments", d)[1]), 2)
        self.assertEqual(app.dispatch("POST", "/appointments", d, req)[0], 403)

if __name__ == "__main__": unittest.main()
