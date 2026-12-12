"""Run once on your own machine to get a Spotify refresh token.

1. Create an app at https://developer.spotify.com/dashboard
2. Add this exact Redirect URI to the app: http://127.0.0.1:8888/callback
3. python scripts/get_spotify_token.py
"""
import base64
import http.server
import json
import urllib.parse
import urllib.request
import webbrowser

REDIRECT = "http://127.0.0.1:8888/callback"
SCOPE = "user-read-currently-playing user-read-recently-played"

client_id = input("Client ID: ").strip()
client_secret = input("Client secret: ").strip()
result = {}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        result["code"] = query.get("code", [""])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Done. You can close this tab and go back to the terminal.")

    def log_message(self, *args):
        pass


url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode(
    {"client_id": client_id, "response_type": "code", "redirect_uri": REDIRECT, "scope": SCOPE}
)
server = http.server.HTTPServer(("127.0.0.1", 8888), Handler)
print("Opening your browser. Approve access there.")
webbrowser.open(url)
server.handle_request()

basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
req = urllib.request.Request(
    "https://accounts.spotify.com/api/token",
    data=urllib.parse.urlencode(
        {"grant_type": "authorization_code", "code": result["code"], "redirect_uri": REDIRECT}
    ).encode(),
    headers={"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"},
)
with urllib.request.urlopen(req) as resp:
    print("\nYour refresh token (save it as the SPOTIFY_REFRESH_TOKEN secret):\n")
    print(json.load(resp)["refresh_token"])
