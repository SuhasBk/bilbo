import importlib.util, json, os, pathlib, tempfile
spec = importlib.util.spec_from_file_location(
    'music', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'music', 'music.py'))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

# exact triggers only
assert m.parse_play_command('play group therapy on rivendell') == 'group therapy'
assert m.parse_play_command('Play Above & Beyond on Rivendell') == 'Above & Beyond'
assert m.parse_play_command('group therapy is great') is None
assert m.parse_play_command('play group therapy') is None
assert m.is_stop_command('stop music') and m.is_stop_command('Stop Music')
assert not m.is_stop_command('stop the music please')
print('trigger cases ok')

# allowlisted URLs, rebuilt canonically; everything else rejected
assert m.canonical_youtube_url('https://www.youtube.com/playlist?list=PL6RLee9oArCArCAjnOtZ17dlVZQxaHG8G&x=1') \
    == 'https://www.youtube.com/playlist?list=PL6RLee9oArCArCAjnOtZ17dlVZQxaHG8G'
assert m.canonical_youtube_url('https://youtu.be/dQw4w9WgXcQ') \
    == 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'
assert m.canonical_youtube_url('https://evil.example/playlist?list=PL6RLee9oArCArCAjnOtZ17dlVZQxaHG8G') is None
assert m.canonical_youtube_url('group therapy; rm -rf /') is None
print('url cases ok')

# deterministic scoring: official exact match beats a random live loop
official = {'title': 'Group Therapy Radio', 'channel': 'Above & Beyond'}
random_live = {'title': 'group therapy live loop 24/7', 'channel': 'Random Uploads'}
assert m.score_playlist('group therapy', official, 1) > m.score_playlist('group therapy', random_live, 0)
print('score cases ok')

with tempfile.TemporaryDirectory() as td:
    td = pathlib.Path(td)
    m.STATE_FILE, m.CACHE_FILE = td / 'music.json', td / 'music-cache.json'
    m.SOCKET_FILE, m.LOG_FILE = td / 'mpv.sock', td / 'mpv.log'

    # search -> rank -> geo-blocked winner falls through to next pick
    def fake_runner(argv):
        url = argv[-1]
        if 'results?search_query=' in url:
            assert 'sp=EgIQAw%3D%3D' in url  # playlists-only filter
            return {'entries': [
                {'id': 'PLblocked0001', 'title': 'Group Therapy Radio', 'channel': 'Above & Beyond'},
                {'id': 'PLplayable001', 'title': 'Group Therapy Episodes', 'channel': 'Above & Beyond'},
                {'id': 'short', 'title': 'not a playlist', 'channel': 'x'}]}
        if 'PLblocked0001' in url:
            raise RuntimeError('not available in your country')
        return {'title': 'Group Therapy Episodes', 'channel': 'Above & Beyond',
                'entries': [{'id': 'abc12345678', 'title': 'Group Therapy 708'}]}
    pick = m.pick_playlist('group therapy', runner=fake_runner, now=1000)
    assert pick['url'].endswith('PLplayable001'), pick
    assert json.loads(m.CACHE_FILE.read_text())['group therapy']['url'] == pick['url']
    print('pick/cache cases ok')

    # stop with nothing recorded, and with a stale/foreign pid: touches nothing
    assert m.stop_mpv() == {'ok': True, 'stopped': False, 'message': 'nothing playing'}
    m.STATE_FILE.write_text(json.dumps({'pid': os.getpid(), 'title': 'not bilbo mpv'}))
    assert m.stop_mpv()['stopped'] is False
    assert not m.STATE_FILE.exists()
    print('stop cases ok')

    # desktop session discovery for GUI launch from tmux
    runtime = td / 'run'; runtime.mkdir()
    (runtime / 'wayland-1').touch(); (runtime / 'wayland-1.lock').touch()
    env = m.desktop_env({'PATH': '/usr/bin'}, runtime_dir=runtime, x11_dir=str(td / 'no-x11'))
    assert env['WAYLAND_DISPLAY'] == 'wayland-1'
    assert env['DISPLAY'] == ':0'
    assert env['PATH'].startswith(str(pathlib.Path.home() / '.local/bin'))
    print('desktop env cases ok')

print('ALL MUSIC TESTS PASS')
