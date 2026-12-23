"""Online services with local intent parsing. Browser navigation is not playback proof."""
import re
import sys
import webbrowser
from urllib.parse import quote, quote_plus

ONLINE_ACTIONS = {'open_google', 'web_search', 'open_youtube', 'youtube_search',
                  'youtube_play', 'open_spotify', 'spotify_search', 'spotify_play',
                  'spotify_pause', 'spotify_resume', 'spotify_next', 'spotify_previous',
                  'spotify_devices'}
QUERY_ACTIONS = {'web_search', 'youtube_search', 'youtube_play', 'spotify_search', 'spotify_play'}


def parse_online(text):
    """Returns (operation, query) for common English phrases, or None."""
    raw = text.strip().rstrip('.!?').strip()
    lower = raw.lower()
    direct = {
        'open google': 'open_google', 'open my google': 'open_google',
        'open youtube': 'open_youtube', 'open my youtube': 'open_youtube',
        'open spotify': 'open_spotify', 'open my spotify': 'open_spotify',
        'pause spotify': 'spotify_pause', 'resume spotify': 'spotify_resume',
        'play spotify': 'spotify_resume', 'next song on spotify': 'spotify_next',
        'skip song on spotify': 'spotify_next', 'previous song on spotify': 'spotify_previous',
        'show spotify devices': 'spotify_devices',
    }
    if lower in direct:
        return direct[lower], ''
    match = re.fullmatch(r'(?:open (?:my )?)?(google|youtube|spotify) and search (?:for )?(.+)', raw, re.I)
    if not match:
        match = re.fullmatch(r'search (?:on )?(google|youtube|spotify)(?: for)? (.+)', raw, re.I)
    if match:
        service, query = match.groups()
        return {'google': 'web_search', 'youtube': 'youtube_search', 'spotify': 'spotify_search'}[service.lower()], query.strip()
    match = re.fullmatch(r'search (?:for )?(.+?) (?:on|using) (google|youtube|spotify)', raw, re.I)
    if match:
        query, service = match.groups()
        return {'google': 'web_search', 'youtube': 'youtube_search', 'spotify': 'spotify_search'}[service.lower()], query.strip()
    match = re.fullmatch(r'(?:google|search web for) (.+)', raw, re.I)
    if match:
        return 'web_search', match[1].strip()
    match = re.fullmatch(r'play(?: (.+?))? (?:on|using|in|from) (?:apple music|the music app|my music|my library|music)', raw, re.I)
    if match:
        song = (match[1] or '').strip()
        return 'music_play', '' if re.fullmatch(r'(?:some |a |my |the |any )?(?:music|songs?|something|tunes?)', song, re.I) else song
    match = re.fullmatch(r'play (.+?) (?:on|using|in) (youtube|spotify)', raw, re.I)
    if match:
        return match[2].lower() + '_play', match[1].strip()
    # "Play Believer by Imagine Dragons": a song on YouTube. Not "play pause", "play it" or "play music", which mean something else.
    match = re.fullmatch(r'play (?!(?:it|this|that|pause|next|previous|the (?:song|video|music)|a song|songs?|music|some music|something|spotify)$)(.{2,80})', raw, re.I)
    if match:
        return 'play_song', match[1].strip()
    match = re.fullmatch(r'open (?:my )?(youtube|spotify) and play (.+)', raw, re.I)
    if match:
        return match[1].lower() + '_play', match[2].strip()
    return None


def check_cancel(cancel_event):
    if cancel_event and cancel_event.is_set():
        raise ValueError('Command cancelled.')


# The browser the owner opened last. Pages open there instead of in the default browser.
BROWSER = ''


def open_page(url, cancel_event=None):
    check_cancel(cancel_event)
    if BROWSER and sys.platform == 'darwin':
        import subprocess
        if not subprocess.run(['open', '-a', BROWSER, url], capture_output=True, timeout=20).returncode:
            return
    if BROWSER and sys.platform == 'win32':
        import win_apps
        if win_apps.open_in(BROWSER, url):
            return
    if not webbrowser.open(url, new=2):
        raise RuntimeError('Your default browser could not be opened.')


def youtube_play(query, cancel_event=None):
    search_url = 'https://www.youtube.com/results?search_query=' + quote_plus(query)
    try:
        from yt_dlp import YoutubeDL
    except ImportError:
        open_page(search_url, cancel_event)
        return ('Opened YouTube search results. Automatic video selection needs yt-dlp. '
                'Install it with python -m pip install yt-dlp, or select a video with the voice grid.')
    try:
        with YoutubeDL({'quiet': True, 'no_warnings': True, 'extract_flat': True,
                        'socket_timeout': 15, 'retries': 1}) as client:
            results = client.extract_info('ytsearch1:' + query, download=False)
        entries = (results or {}).get('entries') or []
        video_id = entries[0].get('id', '') if entries else ''
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
            raise ValueError('No usable video returned.')
    except Exception:
        check_cancel(cancel_event)
        open_page(search_url, cancel_event)
        return ('YouTube automatic selection failed. Opened search results instead; '
                'use the voice grid to choose a video.')
    open_page('https://www.youtube.com/watch?v=' + video_id + '&autoplay=1', cancel_event)
    return ('Opened the first YouTube result for ' + query +
            '. Your browser may require a click on Play; I cannot verify that it started.')


def run_online(name, query, config, cancel_event=None):
    if name not in ONLINE_ACTIONS:
        raise ValueError('Unknown online action.')
    if name in QUERY_ACTIONS and (not query.strip() or len(query) > 500 or any(ord(c) < 32 for c in query)):
        raise ValueError('Provide a short, nonempty search phrase.')
    if name not in QUERY_ACTIONS and query:
        raise ValueError('This command takes no search phrase.')
    flag = 'allow_spotify' if 'spotify' in name else 'allow_youtube' if 'youtube' in name else 'allow_web'
    if not config.get(flag, False):
        raise ValueError('This online feature is disabled. Enable ' + flag + ' in config.json.')
    check_cancel(cancel_event)
    urls = {'open_google': 'https://www.google.com/',
            'web_search': 'https://www.google.com/search?q=' + quote_plus(query),
            'open_youtube': 'https://www.youtube.com/',
            'youtube_search': 'https://www.youtube.com/results?search_query=' + quote_plus(query),
            'open_spotify': 'https://open.spotify.com/',
            'spotify_search': 'https://open.spotify.com/search/' + quote(query, safe='')}
    if name in urls:
        open_page(urls[name], cancel_event)
        if name.endswith('search'):
            service = {'web_search': 'Google', 'youtube_search': 'YouTube', 'spotify_search': 'Spotify'}[name]
            return 'Opened ' + service + ' search results for ' + query + '.'
        return 'Opened ' + name.removeprefix('open_').title() + ' in your default browser.'
    if name == 'youtube_play':
        return youtube_play(query, cancel_event)
    # Optional Spotify API adapter; never claim playback when only a search was opened.
    from spotify_control import SpotifyControl, SpotifySetupRequired
    try:
        return SpotifyControl(config).run(name, query, cancel_event)
    except SpotifySetupRequired:
        if name == 'spotify_play':
            open_page('https://open.spotify.com/search/' + quote(query, safe=''), cancel_event)
            return ('Opened Spotify search results for ' + query +
                    '. Direct song playback needs Spotify Premium and the account setup in SPOTIFY_SETUP.md. '
                    'No playback command was sent.')
        raise ValueError('Spotify account setup is required for this command. See SPOTIFY_SETUP.md.') from None
