"""Direct client for OSM web API (web-api.onlinesoccermanager.com). Credit: Mani. N"""
import os
os.environ["NO_PROXY"]="localhost,127.0.0.1"
os.environ["no_proxy"]="localhost,127.0.0.1"
import httpx

BASE = "https://web-api.onlinesoccermanager.com/api"
CLIENT_ID = "jPs3vVbg4uYnxGoyunSiNf1nIqUJmSFnpqJSVgWrJleu6Ak7Ga"
CLIENT_SECRET = "ePOVDMfAvU8zcyfaxLMtqYSmND3n6vmmKx9ZlVnNGjGkzucMCt"


class OsmApi:
    def __init__(self, access_token=None, refresh_token=None):
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.http = httpx.Client(timeout=30)

    def _headers(self):
        h = {"Content-Type": "application/json", "Accept": "application/json",
             "PlatformId": "11", "AppVersion": "4.0.103"}
        if self.access_token:
            h["Authorization"] = f"Bearer {self.access_token}"
        return h

    def request_code(self, email):
        r = self.http.post(f"{BASE}/authorizationcodes",
                           json={"emailAddress": email}, headers=self._headers())
        return r.status_code, r.text[:500]

    def login_with_code(self, email, code):
        r = self.http.post(f"{BASE}/token", data={
            "userName": email, "code": code, "grant_type": "authorization_code",
            "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET},
            headers={**self._headers(), "Content-Type": "application/x-www-form-urlencoded"})
        if r.status_code == 200:
            data = r.json()
            self.access_token = data.get("access_token")
            self.refresh_token = data.get("refresh_token")
        return r.status_code, r.text[:500]

    def login_with_password(self, username, password):
        r = self.http.post(f"{BASE}/token", data={
            "userName": username, "password": password, "grant_type": "password",
            "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET},
            headers={**self._headers(), "Content-Type": "application/x-www-form-urlencoded"})
        if r.status_code == 200:
            data = r.json()
            self.access_token = data.get("access_token")
            self.refresh_token = data.get("refresh_token")
        return r.status_code, r.text[:500]

    def get(self, path):
        r = self.http.get(f"{BASE}/{path.lstrip('/')}", headers=self._headers())
        return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text[:1000])

    def accounts(self):
        return self.get("/user/accounts")

    def post(self, path, data=None):
        r = self.http.post(f"{BASE}/{path.lstrip('/')}", data=data or {}, headers=self._headers())
        return r.status_code, r.text[:1000]

    def put(self, path, data=None):
        r = self.http.put(f"{BASE}/{path.lstrip('/')}", data=data or {}, headers=self._headers())
        return r.status_code, r.text[:1000]

    def league_team(self):
        status, data = self.accounts()
        if status != 200:
            return None, None, status, data
        items = data if isinstance(data, list) else data.get("items", [data])
        for it in items:
            if isinstance(it, dict):
                league = it.get("leagueId") or it.get("LeagueId")
                team = it.get("teamId") or it.get("TeamId")
                if league and team:
                    return league, team, status, data
        return None, None, status, data

    def training_status(self):
        league, team, status, data = self.league_team()
        if not league:
            return status, data
        return self.get(f"/leagues/{league}/teams/{team}/trainingsessions")

    def specialists(self):
        return self.get("/user/crew")

    def event_notifications(self):
        league, team, status, data = self.league_team()
        if not league:
            return status, data
        return self.get(f"/leagues/{league}/eventnotifications")
