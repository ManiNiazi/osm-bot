"""Direct client for the OSM web API (web-api.onlinesoccermanager.com).
Endpoints and headers verified against the site's own JS bundle (osm.js v4.0.103)
on 2026-12-31. Credit: Mani. N
"""
import os
os.environ["NO_PROXY"] = "localhost,127.0.0.1"
os.environ["no_proxy"] = "localhost,127.0.0.1"
import httpx

BASE = "https://web-api.onlinesoccermanager.com/api"
CLIENT_ID = "jPs3vVbg4uYnxGoyunSiNf1nIqUJmSFnpqJSVgWrJleu6Ak7Ga"
CLIENT_SECRET = "ePOVDMfAvU8zcyfaxLMtqYSmND3n6vmmKx9ZlVnNGjGkzucMCt"
APP_VERSION = "4.0.103"  # site build version; API rejects older with "update the app"
PLATFORM_ID = "11"       # WebDesktop


class OsmApi:
    def __init__(self, access_token=None, refresh_token=None):
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.http = httpx.Client(timeout=30)

    def _headers(self, form=False):
        h = {"Accept": "application/json; charset=utf-8",
             "Content-Type": ("application/x-www-form-urlencoded; charset=utf-8"
                              if form else "application/json; charset=utf-8"),
             "PlatformId": PLATFORM_ID, "AppVersion": APP_VERSION}
        if self.access_token:
            h["Authorization"] = f"Bearer {self.access_token}"
        return h

    # --- auth ---
    def request_code(self, email):
        r = self.http.post(f"{BASE}/authorizationcodes",
                           json={"emailAddress": email}, headers=self._headers())
        return r.status_code, r.text[:500]

    def _token(self, payload):
        r = self.http.post(f"{BASE}/token", data=payload,
                           headers=self._headers(form=True))
        if r.status_code == 200:
            data = r.json()
            self.access_token = data.get("access_token")
            self.refresh_token = data.get("refresh_token") or self.refresh_token
        return r.status_code, r.text[:800]

    def login_with_code(self, email, code):
        return self._token({"userName": email, "code": code,
                            "grant_type": "authorization_code",
                            "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET})

    def refresh(self):
        if not self.refresh_token:
            return 0, "no refresh token"
        return self._token({"grant_type": "refresh_token",
                            "refresh_token": self.refresh_token,
                            "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET})

    # --- generic ---
    def _call(self, method, path, json_body=None):
        r = self.http.request(method, f"{BASE}/{path.lstrip('/')}",
                              json=json_body, headers=self._headers())
        try:
            data = r.json()
        except Exception:
            data = r.text[:1000]
        return r.status_code, data

    def get(self, path):
        return self._call("GET", path)

    def post(self, path, body=None):
        return self._call("POST", path, body or {})

    def put(self, path, body=None):
        return self._call("PUT", path, body or {})

    # --- account / team discovery ---
    def accounts(self):
        return self.get("/v1/user/accounts")

    def league_team(self):
        """Return (league_id, team_id, status, raw) for the first occupied slot."""
        status, data = self.accounts()
        if status != 200:
            return None, None, status, data
        slots = []
        if isinstance(data, dict):
            slots = (data.get("teamSlots") or data.get("TeamSlots")
                     or data.get("items") or [data])
        elif isinstance(data, list):
            slots = data
        for it in slots:
            if not isinstance(it, dict):
                continue
            league = it.get("leagueId") or it.get("LeagueId")
            team = it.get("teamId") or it.get("TeamId")
            if league and team:
                return league, team, status, data
            mgr = it.get("manager") or it.get("Manager") or {}
            if isinstance(mgr, dict):
                league = mgr.get("leagueId") or mgr.get("LeagueId")
                team = mgr.get("teamId") or mgr.get("TeamId")
                if league and team:
                    return league, team, status, data
        return None, None, status, data

    # --- verified read endpoints (from osm.js) ---
    def players(self, league, team):
        return self.get(f"/v1/leagues/{league}/teams/{team}/players")

    def finances(self, league, team):
        return self.get(f"/v1/leagues/{league}/teams/{team}/finances")

    def tactics(self, league, team):
        return self.get(f"/v1/leagues/{league}/teams/{team}/teamtactics")

    def event_notifications(self, league):
        return self.get(f"/v1/leagues/{league}/eventnotifications")

    def transfers(self, league, limit=20, offset=0):
        return self.get(f"/v1/leagues/{league}/transfers?limit={limit}&offset={offset}")

    def team_transfers(self, league, team):
        return self.get(f"/v1/leagues/{league}/team/{team}/transfers")

    # --- verified write endpoints (from osm.js) ---
    def autofill_lineup(self, league, team):
        return self.put(f"/v1/leagues/{league}/teams/{team}/players/autofilllineup")

    def save_tactics(self, league, team, body):
        return self.put(f"/v1/leagues/{league}/teams/{team}/teamtactics", body)
