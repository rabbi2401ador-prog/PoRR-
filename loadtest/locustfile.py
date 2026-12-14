"""Locust scenarios for the PoRR LOAD-TEST COPY. Role mix approximates real usage:
most traffic is UORM browsing; fewer Team ERM, BORG/SORG and PoRR Desk users. Exports excluded
(measured separately) — they are single-request heavy operations.
"""
import os, random
from locust import HttpUser, task, between

PW = os.environ["LT_PASSWORD"]
UORM_CIFS = [c.strip() for c in os.environ.get("LT_UORM_CIFS", "894045").split(",") if c.strip()]
FPLC = os.environ.get("LT_FPLC", "1")
ST = "&status=VALID&status=EXPIRED&status=NA"


class PorrUser(HttpUser):
    abstract = True
    wait_time = between(1, 3)
    cif = None

    def on_start(self):
        self.client.get("/", name="GET login page")
        token = self.client.cookies.get("csrftoken", "")
        with self.client.post("/", {"cif_number": self.pick_cif(), "password": PW, "csrfmiddlewaretoken": token},
                              name="POST login", allow_redirects=False, catch_response=True) as r:
            if r.status_code != 302:
                r.failure(f"login failed {r.status_code}")

    def pick_cif(self):
        return self.cif


class UormUser(PorrUser):
    weight = 7
    def pick_cif(self):
        return random.choice(UORM_CIFS)
    @task(5)
    def dashboard(self): self.client.get("/dashboard/", name="UORM dashboard")
    @task(3)
    def register(self): self.client.get("/documents/", name="UORM register")
    @task(1)
    def report(self): self.client.get("/reports/?report_type=category&report_type=unit&report_type=details" + ST, name="UORM report")


class TeamErmUser(PorrUser):
    weight = 1
    cif = "119890"
    @task(3)
    def dashboard(self): self.client.get("/dashboard/", name="ERM dashboard")
    @task(2)
    def register(self): self.client.get("/documents/", name="ERM register (all approved)")


class DivisionHeadUser(PorrUser):
    weight = 1
    cif = "098765"
    @task(3)
    def dashboard(self): self.client.get("/dashboard/", name="BORG dashboard")
    @task(1)
    def register(self): self.client.get("/documents/", name="BORG register")


class AdminUser(PorrUser):
    weight = 1
    cif = "654321"
    @task(3)
    def dashboard(self): self.client.get("/dashboard/", name="ADMIN dashboard")
    @task(2)
    def queue(self): self.client.get("/approvals/", name="ADMIN approval queue")
    @task(1)
    def company(self): self.client.get(f"/dashboard/?company={FPLC}", name="ADMIN company dashboard")
