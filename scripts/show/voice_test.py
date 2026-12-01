#!/usr/bin/env python3
"""voice_test.py — one passage voiced three ways, so Sailor can hear whether Ted can carry inflection (2026-11-26).
Writes data/show/voice_test/A_now.mp3, B_looser.mp3, C_v3_tags.mp3. Nothing in any episode is touched."""
import json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(__file__)); import tts
ep = json.load(open(os.path.join(tts.ROOT, 'data', 'show', 'jr02.json'))); v = ep['voice']; api = tts.key()
out = os.path.join(tts.ROOT, 'data', 'show', 'voice_test'); os.makedirs(out, exist_ok=True)
PLAIN = "The daily historical process is like a wheel. A wheel that turns as if it were put in motion by the ever constant turning of night to day. By the sun, and the moon, and the stars. I lived and slept between the tides. So what do you do with a wheel that never stops? You find the thing it turns around."
PACED = 'The daily historical process is like a wheel. <break time="0.6s" /> A wheel that turns as if it were put in motion by the ever constant turning of night to day. By the sun... and the moon... and the stars. <break time="0.8s" /> I lived and slept between the tides. <break time="1.0s" /> So what do you do with a wheel that never stops? <break time="0.5s" /> You find the thing it turns around.'
TAGGED = "[thoughtful] The daily historical process is like a wheel. [pause] A wheel that turns as if it were put in motion by the ever constant turning of night to day. By the sun... and the moon... and the stars. [quietly] I lived and slept between the tides. [pause] [curious] So what do you do with a wheel that never stops? [warmly] You find the thing it turns around."
def say(name, text, model, settings):
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{v['voice_id']}?output_format=mp3_44100_128"
    req = urllib.request.Request(url, data=json.dumps({'text': text, 'model_id': model, 'voice_settings': settings}).encode(), headers={'xi-api-key': api, 'content-type': 'application/json'})
    ctx = None
    try:
        import ssl, certifi; ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception: pass
    try:
        with urllib.request.urlopen(req, timeout=180, context=ctx) as r: open(os.path.join(out, name + '.mp3'), 'wb').write(r.read())
        print('✓', name, '·', model)
    except urllib.error.HTTPError as e: print('✗', name, '·', model, '·', e.code, e.read().decode('utf-8', 'replace')[:400])
    except Exception as e: print('✗', name, '·', type(e).__name__, str(e)[:200])
UP1 = "[upbeat] The daily historical process is like a wheel. A wheel that turns as if it were put in motion by the ever constant turning of night to day. By the sun, and the moon, and the stars. I lived and slept between the tides. [curious] So what do you do with a wheel that never stops? [brightly] You find the thing it turns around."
UP2 = "[warm, energetic, conversational] The daily historical process is like a wheel. A wheel that turns as if it were put in motion by the ever constant turning of night to day. By the sun, and the moon, and the stars. I lived and slept between the tides. So what do you do with a wheel that never stops? You find the thing it turns around."
if '--v4' in sys.argv:   # 11-26, third test: the newest model with the same direction and the steadier setting Sailor liked (C4). The model id is from a secondary source; if it is wrong the error line will say so
    say('C5_v4_upbeat_steadier', UP1, 'eleven_v4', {'stability': 1.0, 'similarity_boost': 0.8})
    say('C4_again_v3', UP1, 'eleven_v3', {'stability': 1.0, 'similarity_boost': 0.8})
    print('files in', out); sys.exit(0)
if '--c' in sys.argv:   # 11-26, second test: no ellipses and no [pause] (they made the long gaps), brighter direction; D is the steadier setting
    say('C2_v3_upbeat', UP1, 'eleven_v3', {'stability': 0.5, 'similarity_boost': 0.8})
    say('C3_v3_one_direction', UP2, 'eleven_v3', {'stability': 0.5, 'similarity_boost': 0.8})
    say('C4_v3_upbeat_steadier', UP1, 'eleven_v3', {'stability': 1.0, 'similarity_boost': 0.8})
    print('files in', out); sys.exit(0)
say('A_now', PLAIN, v.get('model_id', 'eleven_multilingual_v2'), {'stability': v.get('stability', 0.45), 'similarity_boost': v.get('similarity', 0.8), 'style': v.get('style', 0.2), 'use_speaker_boost': True})
say('B_looser', PACED, 'eleven_multilingual_v2', {'stability': 0.3, 'similarity_boost': 0.8, 'style': 0.45, 'use_speaker_boost': True})
say('C_v3_tags', TAGGED, 'eleven_v3', {'stability': 0.5, 'similarity_boost': 0.8})
print('files in', out)
