"""Home Assistant REST integration for explicitly configured entities."""
from __future__ import annotations
import requests
from memory.config_manager import get_plugin_config

PLUGIN={"name":"home_assistant","description":"Control explicitly named Home Assistant entities (light, switch, scene, script, climate, cover) or query entity state. Requires a Home Assistant URL and long-lived access token in Plugin Settings.","parameters":{"type":"OBJECT","properties":{
 "action":{"type":"STRING","enum":["status","get_state","turn_on","turn_off","toggle","activate"]},
 "entity_id":{"type":"STRING","description":"Exact Home Assistant entity_id, such as light.living_room."},
 "domain":{"type":"STRING","description":"Optional service domain for activate; inferred from entity_id otherwise."},
 "service":{"type":"STRING","description":"Optional Home Assistant service, e.g. turn_on."},
 "brightness":{"type":"INTEGER","description":"Optional light brightness 1-255."}
},"required":["action"]}}
PLUGIN_SETTINGS={"namespace":"home_assistant","title":"Home Assistant","fields":[
 {"key":"base_url","type":"text","label":"Home Assistant URL","description":"Example https://home.example.com or http://homeassistant.local:8123"},
 {"key":"access_token","type":"password","label":"Long-lived access token"},
 {"key":"verify_tls","type":"checkbox","label":"Verify HTTPS certificates"}
]}

def _request(method,path,**kwargs):
 cfg=get_plugin_config("home_assistant"); base=str(cfg.get("base_url") or "").strip().rstrip("/"); token=str(cfg.get("access_token") or "").strip()
 if not base or not token:raise RuntimeError("Configure Home Assistant URL and long-lived access token in Plugin Settings.")
 if not base.startswith(("https://","http://")):raise RuntimeError("Home Assistant URL must start with http:// or https://")
 verify=cfg.get("verify_tls",True)
 r=requests.request(method,base+"/api/"+path.lstrip("/"),headers={"Authorization":f"Bearer {token}","Content-Type":"application/json"},timeout=15,verify=verify,**kwargs)
 r.raise_for_status(); return r.json() if r.content else {}

def run(parameters:dict,player=None,session_memory=None)->str:
 p=parameters or {}; action=str(p.get("action") or "status").lower(); entity=str(p.get("entity_id") or "").strip()
 try:
  if action=="status":
   data=_request("GET","/"); return f"Home Assistant API is connected ({data.get('message','OK')})."
  if action=="get_state":
   if not entity:return "An exact entity_id is required."
   data=_request("GET",f"states/{entity}"); return f"{entity}: {data.get('state','unknown')}"
  if action not in ("turn_on","turn_off","toggle","activate"):return "Unsupported Home Assistant action."
  if not entity or "." not in entity:return "Provide an exact entity_id, such as light.living_room."
  domain=entity.split(".",1)[0]; service=str(p.get("service") or ("turn_on" if action=="activate" else action)).lower()
  if domain not in ("light","switch","fan","cover","climate","scene","script","media_player","input_boolean"):
   return "This Home Assistant entity domain is not enabled by the JARVIS plugin."
  if service not in ("turn_on","turn_off","toggle","activate"):return "Service is not permitted by this plugin."
  if action=="activate" and domain not in ("scene","script"):return "activate is only allowed for scene.* or script.* entities."
  payload={"entity_id":entity}
  if "brightness" in p:
   b=int(p["brightness"])
   if not 1<=b<=255:return "Brightness must be between 1 and 255."
   payload["brightness"]=b
  result=_request("POST",f"services/{domain}/{service}",json=payload)
  return f"Home Assistant accepted {service} for {entity}. Verify the device state in Home Assistant."
 except Exception as exc:return f"Home Assistant request failed: {type(exc).__name__}: {exc}"
