"""Spotify Connect controls via Spotify Web API (OAuth refresh token required)."""
from __future__ import annotations
import base64
import requests
from memory.config_manager import get_plugin_config

PLUGIN = {
    "name": "spotify_control",
    "description": "Control Spotify Connect playback: status, play, pause, next, previous, set volume, or play a Spotify URI. Requires Spotify developer OAuth credentials and an active Spotify Connect device.",
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "enum": ["status", "play", "pause", "next", "previous", "volume"]},
        "uri": {"type": "STRING", "description": "Optional Spotify track, album, playlist, or context URI for play."},
        "volume": {"type": "INTEGER", "description": "Volume from 0 to 100."},
        "device_id": {"type": "STRING", "description": "Optional Spotify Connect device ID."}
    }, "required": ["action"]}
}
PLUGIN_SETTINGS = {"namespace":"spotify_control","title":"Spotify Connect","fields":[
 {"key":"client_id","type":"text","label":"Spotify Client ID"},
 {"key":"client_secret","type":"password","label":"Spotify Client Secret"},
 {"key":"refresh_token","type":"password","label":"Spotify OAuth Refresh Token","description":"Requires user authorization with playback-modify and playback-read scopes."},
]}


def _token(cfg):
    cid, secret, refresh = (str(cfg.get(k) or "").strip() for k in ("client_id","client_secret","refresh_token"))
    if not all((cid,secret,refresh)):
        raise RuntimeError("Configure Spotify Client ID, Client Secret and OAuth Refresh Token in Plugin Settings.")
    basic=base64.b64encode(f"{cid}:{secret}".encode()).decode()
    r=requests.post("https://accounts.spotify.com/api/token",headers={"Authorization":f"Basic {basic}"},data={"grant_type":"refresh_token","refresh_token":refresh},timeout=15)
    r.raise_for_status(); data=r.json()
    if data.get("refresh_token"):
        from memory.config_manager import save_plugin_config
        save_plugin_config("spotify_control",{"refresh_token":data["refresh_token"]})
    return data["access_token"]


def run(parameters:dict, player=None, session_memory=None)->str:
    p=parameters or {}; action=str(p.get("action") or "status").lower(); cfg=get_plugin_config("spotify_control")
    try:
        token=_token(cfg); headers={"Authorization":f"Bearer {token}"}; base="https://api.spotify.com/v1/me/player"
        device=str(p.get("device_id") or "").strip(); params={"device_id":device} if device else None
        if action=="status":
            r=requests.get(base,headers=headers,timeout=15)
            if r.status_code==204:return "Spotify is connected, but no playback is active. Open Spotify on a Connect device."
            r.raise_for_status(); d=r.json(); item=d.get("item") or {}
            return f"Spotify: {'playing' if d.get('is_playing') else 'paused'} — {item.get('name','Unknown track')} by {', '.join(a.get('name','') for a in item.get('artists',[]))}."
        if action=="play":
            body={}
            uri=str(p.get("uri") or "").strip()
            if uri:
                if not uri.startswith("spotify:"):return "Invalid Spotify URI. Use a spotify:track:, spotify:album:, or spotify:playlist: URI."
                if uri.startswith("spotify:track:"):body={"uris":[uri]}
                else:body={"context_uri":uri}
            r=requests.put(base+"/play",headers=headers,params=params,json=body or None,timeout=15)
        elif action=="pause":r=requests.put(base+"/pause",headers=headers,params=params,timeout=15)
        elif action=="next":r=requests.post(base+"/next",headers=headers,params=params,timeout=15)
        elif action=="previous":r=requests.post(base+"/previous",headers=headers,params=params,timeout=15)
        elif action=="volume":
            v=int(p.get("volume"));
            if not 0<=v<=100:return "Volume must be between 0 and 100."
            r=requests.put(base+"/volume",headers=headers,params={**(params or {}),"volume_percent":v},timeout=15)
        else:return "Unsupported Spotify action."
        if r.status_code==404:return "No active Spotify Connect device found. Open Spotify on a device and try again."
        if r.status_code==403:return "Spotify denied this playback action. Check account eligibility and OAuth scopes."
        r.raise_for_status()
        return f"Spotify {action} request accepted by Spotify." 
    except Exception as exc:return f"Spotify control failed: {type(exc).__name__}: {exc}"
