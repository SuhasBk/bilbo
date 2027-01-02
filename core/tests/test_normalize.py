import importlib.util, pathlib, sys, types
# stub resolve_source dependency by loading module with env present; normalize only calls it for media_player+source
import os
spec = importlib.util.spec_from_file_location('bilbo_agent', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'home', 'bilbo_agent.py'))
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
mod.find_app_in_request = lambda eid, req: 'YouTube' if 'youtube' in req.lower() else None
mod.resolve_source = lambda eid, name: {'youtube':'YouTube','jellyfin':'Jellyfin'}.get(name.lower(), name)
n = mod.normalize
TV='media_player.terminal_vision'; R='remote.terminal_vision'
cases = [
 ([{'domain':'remote','entity_id':R,'service':'send_command','command':'select','source':'ok'}],
  [{'domain':'remote','entity_id':R,'service':'send_command','command':'select'}]),
 ([{'domain':'media_player','entity_id':TV,'service':'turn_on','source':'youtube'}],
  [{'domain':'media_player','entity_id':TV,'service':'select_source','source':'YouTube'}]),
 ([{'domain':'media_player','entity_id':TV,'service':'select_source','command':'select'}], []),
 ([{'domain':'media_player','entity_id':TV,'service':'select_source','command':'select','source':'Jellyfin'}],
  [{'domain':'media_player','entity_id':TV,'service':'select_source','source':'Jellyfin'}]),
 ([{'domain':'media_player','entity_id':TV,'service':'media_pause','command':'play','source':''}],
  [{'domain':'media_player','entity_id':TV,'service':'media_pause'}]),
 ([{'domain':'switch','entity_id':'switch.kitchen_light','service':'turn_on','source':'x','command':'up'}],
  [{'domain':'switch','entity_id':'switch.kitchen_light','service':'turn_on'}]),
 ([{'domain':'remote','entity_id':R,'service':'send_command','command':'down'}]*3,
  [{'domain':'remote','entity_id':R,'service':'send_command','command':'down'}]*3),  # repeated buttons are a sequence
 ([{'domain':'remote','entity_id':R,'service':'turn_on'}], []),
 ([{'domain':'sensor','entity_id':'sensor.x','service':'turn_on'}], []),
 ([{'domain':'media_player','entity_id':TV,'service':'select_source','command':'play'}],
  []),
 ([{'domain':'remote','entity_id':'remote.terminal_vision','service':'send_command','command':'select','source':'home'}],
  [{'domain':'remote','entity_id':'remote.terminal_vision','service':'send_command','command':'select'}]),
 ([{'domain':'media_player','entity_id':TV,'service':'play_media','video_id':'https://www.youtube.com/watch?v=dQw4w9WgXcQ'}],
  [{'domain':'media_player','entity_id':TV,'service':'play_media','video_id':'dQw4w9WgXcQ'}]),
 # lock capability removed Dec 27, 2026: lock actions always dropped
 ([{'domain':'lock','entity_id':'lock.front_door_lock','service':'unlock'}], []),
 ([{'domain':'lock','entity_id':'lock.front_door_lock','service':'lock'}], []),
 ([{'domain':'lock','entity_id':'lock.front_door_lock','service':'turn_on'}], []),
]
for i,(inp,exp) in enumerate(cases,1):
    got=n([dict(x) for x in inp], "open youtube on tv" if i==11 else "home button on tv" if i==12 else "")
    assert got==exp, f'case {i}: {got} != {exp}'
    print(f'case {i} ok')
print(f'ALL {len(cases)} TESTS PASS')

# --- transition_delay: harness-owned timing ---
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'home'))
from bilbo_agent import transition_delay, post_action_delay
assert transition_delay(None, {"service": "turn_on"}) == 0
assert transition_delay({"service": "turn_on"}, {"service": "select_source"}) == 10
assert transition_delay({"service": "select_source"}, {"service": "send_command", "command": "down"}) == 10
assert transition_delay({"service": "send_command", "command": "down"}, {"service": "send_command", "command": "select"}) == 0
assert post_action_delay({"service": "send_command", "command": "down"}) == 2
assert post_action_delay({"service": "send_command", "command": "select"}) == 2
assert post_action_delay({"service": "send_command", "command": "volume_up"}) == 0
assert post_action_delay({"service": "turn_on"}) == 0
assert transition_delay({"service": "send_command", "command": "select"}, {"service": "send_command", "command": "select"}) == 0
assert transition_delay({"service": "turn_on"}, {"service": "turn_off"}) == 0
print("transition_delay tests passed")
