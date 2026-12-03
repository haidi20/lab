'''Penguji model gemini-4-hydrogen-sonar via Jerouter (OpenAI-compatible).

Jalankan langsung:
    python modules/9router/test_jerouter.py
    python modules/9router/test_jerouter.py --models
    python modules/9router/test_jerouter.py --loop-list
    python modules/9router/test_jerouter.py --prompt "halo"

Unit test (network dimock):
    python -m unittest modules.9router.test_jerouter

API key dibaca dari environment JEROUTER_API_KEY atau file .env di root repo.
'''

import argparse
import json
import os
import re
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import requests

API_KEY_ENV = 'JEROUTER_API_KEY'
BASE_URL = 'https://je.jerouter.web.id/v1'
CHAT_ENDPOINT = BASE_URL + '/chat/completions'
MODELS_ENDPOINT = BASE_URL + '/models'
# Catatan 2026-12-02: model ini MERAH (429 All providers busy).
MODEL_DEFAULT = 'gemini-4-hydrogen-sonar'
PERTANYAAN_DEFAULT = 'Halo, balas singkat dalam bahasa Indonesia.'
MODEL_LIST = [
    'auto',
    'deepseek-unrestricted',
    'deepseek-v4.1-flash-1017',
    'deepseek-v4.1-flash-1M',
    'grok-4.6',
    'ministral-14b-2512',
    'ministral-3b-2512',
    'ministral-8b-2512',
    'qwen-unrestricted',
    'qwen3.8-27b',
    'sensenova-6.8-flash-lite',
    'sensenova-flash-lite-unrestricted',
    'sensenova-flash-unrestricted',
]

# MERAH per 2026-12-02 (jangan dipakai sampai provider pulih):
# - ernie-5.5-flash-preview        : read timeout 20s
# - gemini-4-hydrogen-sonar        : 429 All providers busy
# - nemotron-3-ultra-550b-a55b     : read timeout 20s
# - nemotron-3-ultra-unrestricted  : read timeout 20s
# - nemotron-3.5-lightning         : read timeout 20s
# - nemotron-3.5-super-vl          : read timeout 20s
# - sensenova-6.8-flash            : read timeout 20s
REPO_ENV_PATH = Path(__file__).resolve().parents[2] / '.env'


def muat_env(path=None):
    '''Muat KEY=VALUE dari file .env tanpa menimpa environment yang sudah ada.'''
    env_path = Path(path) if path is not None else REPO_ENV_PATH
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding='utf-8-sig').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def ambil_api_key(api_key=None):
    kunci = api_key or os.environ.get(API_KEY_ENV, '')
    if not kunci:
        raise RuntimeError(API_KEY_ENV + ' belum diset. Isi di .env atau environment.')
    return kunci


def buat_header(api_key):
    return {
        'Authorization': 'Bearer ' + api_key,
        'Content-Type': 'application/json',
    }


def buat_payload(model, pertanyaan):
    return {
        'model': model,
        'messages': [{'role': 'user', 'content': pertanyaan}],
    }

def ekstrak_content(body):
    try:
        return body['choices'][0]['message']['content']
    except (KeyError, IndexError, TypeError):
        return json.dumps(body, ensure_ascii=False)


def status_error(obj):
    status = obj.get('status') if isinstance(obj, dict) else None
    if isinstance(status, int) and status >= 400:
        return status
    if isinstance(status, str) and status.isdigit() and int(status) >= 400:
        return int(status)
    return None


def pesan_error(obj):
    if not isinstance(obj, dict):
        return None
    error = obj.get('error')
    if isinstance(error, dict):
        return str(error.get('message') or error.get('code') or error)
    if error:
        return str(error)
    kode = status_error(obj)
    if kode is not None:
        return str(obj.get('message') or obj.get('detail') or kode)
    return None


def objek_dari_teks(teks):
    for baris in (teks or '').splitlines():
        isi = baris.strip()
        if isi.startswith('data:'):
            isi = isi[5:].strip()
        if not isi.startswith('{'):
            continue
        try:
            obj, _ = json.JSONDecoder().raw_decode(isi)
        except ValueError:
            continue
        if isinstance(obj, dict):
            yield obj


def ekor_error(teks):
    cocok = re.search(r'\(reset after [^)]+\)', teks or '')
    return ' ' + cocok.group(0) if cocok else ''


def baca_json(response):
    try:
        return response.json()
    except ValueError:
        for obj in objek_dari_teks(response.text or ''):
            return obj
        raise


def tes_model(model=MODEL_DEFAULT, pertanyaan=PERTANYAAN_DEFAULT, api_key=None, timeout=60.0):
    headers = buat_header(ambil_api_key(api_key))
    payload = buat_payload(model, pertanyaan)
    mulai = time.perf_counter()
    try:
        response = requests.post(
            CHAT_ENDPOINT, headers=headers, json=payload, timeout=timeout
        )
    except requests.exceptions.RequestException as exc:
        return {
            'ok': False,
            'status_code': None,
            'model': model,
            'url': CHAT_ENDPOINT,
            'error': str(exc),
            'durasi': time.perf_counter() - mulai,
        }

    durasi = time.perf_counter() - mulai
    if response.status_code == 200:
        teks = response.text or ''
        try:
            body = baca_json(response)
        except ValueError:
            body = None
        if not isinstance(body, dict):
            body = None
        pesan = pesan_error(body) if body is not None else None
        kode = status_error(body) if body is not None else None
        if not pesan:
            for obj in objek_dari_teks(teks):
                pesan = pesan_error(obj)
                if pesan:
                    kode = status_error(obj)
                    break
        if pesan:
            return {
                'ok': False,
                'status_code': kode or 200,
                'model': model,
                'url': CHAT_ENDPOINT,
                'error': pesan + ekor_error(teks),
                'durasi': durasi,
            }
        if body is None:
            return {
                'ok': False,
                'status_code': 200,
                'model': model,
                'url': CHAT_ENDPOINT,
                'error': teks or 'respons tidak dikenali',
                'durasi': durasi,
            }
        pilihan = body.get('choices') or [{}]
        return {
            'ok': True,
            'status_code': 200,
            'model': model,
            'url': CHAT_ENDPOINT,
            'content': ekstrak_content(body),
            'finish_reason': (pilihan[0] or {}).get('finish_reason'),
            'usage': body.get('usage', {}),
            'durasi': durasi,
        }
    return {
        'ok': False,
        'status_code': response.status_code,
        'model': model,
        'url': CHAT_ENDPOINT,
        'error': response.text,
        'durasi': durasi,
    }

def format_hasil(hasil):
    if hasil['ok']:
        baris = [
            'Model   : ' + hasil['model'],
            'URL     : ' + hasil['url'],
            'Status  : ' + str(hasil['status_code']) + ' OK',
            'Durasi  : ' + format(hasil['durasi'], '.2f') + 's',
            'Jawaban : ' + str(hasil['content']),
        ]
        usage = hasil.get('usage') or {}
        if usage:
            baris.append('Usage   : ' + json.dumps(usage, ensure_ascii=False))
        return baris
    return [
        'Model   : ' + hasil['model'],
        'URL     : ' + hasil['url'],
        'Status  : GAGAL (' + str(hasil['status_code']) + ')',
        'Durasi  : ' + format(hasil['durasi'], '.2f') + 's',
        'Error   : ' + str(hasil['error']),
    ]


def daftar_model(api_key=None, timeout=30.0):
    headers = buat_header(ambil_api_key(api_key))
    response = requests.get(MODELS_ENDPOINT, headers=headers, timeout=timeout)
    if response.status_code != 200:
        raise RuntimeError(
            'GET ' + MODELS_ENDPOINT + ' gagal: '
            + str(response.status_code) + ' ' + response.text
        )
    body = baca_json(response)
    return [item.get('id') for item in body.get('data', []) if item.get('id')]


def saring_model(model_ids, kata=None, limit=None):
    hasil = [m for m in model_ids if not kata or kata.lower() in m.lower()]
    if limit is not None:
        hasil = hasil[:limit]
    return hasil


def _ringkas_error(pesan, batas=160):
    satu = ' '.join(str(pesan).split())
    if len(satu) > batas:
        satu = satu[:batas] + '...'
    return satu


def cek_semua(model_ids, pertanyaan=PERTANYAAN_DEFAULT, api_key=None,
              timeout=60.0, jeda=0.0, penguji=None):
    penguji = penguji or tes_model
    hasil = []
    for model in model_ids:
        hasil.append(penguji(model, pertanyaan, api_key=api_key, timeout=timeout))
        if jeda:
            time.sleep(jeda)
    return hasil


def format_ringkasan(hasil_semua):
    baris = []
    for hasil in hasil_semua:
        if hasil['ok']:
            baris.append('HIJAU  ' + hasil['model'])
        else:
            status = 'network' if hasil.get('status_code') is None else str(hasil['status_code'])
            baris.append(
                'MERAH  ' + hasil['model'] + '  [' + status + '] '
                + _ringkas_error(hasil.get('error', ''))
            )
    hijau = sum(1 for h in hasil_semua if h['ok'])
    baris.append('')
    baris.append('Total: ' + str(hijau) + ' hijau / ' + str(len(hasil_semua)) + ' diuji')
    return baris


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Uji model gemini-4-hydrogen-sonar via Jerouter.'
    )
    parser.add_argument('--model', default=MODEL_DEFAULT)
    parser.add_argument('--prompt', default=PERTANYAAN_DEFAULT)
    parser.add_argument('--timeout', type=float, default=60.0)
    parser.add_argument(
        '--models',
        action='store_true',
        help='Tampilkan daftar model yang tersedia.',
    )
    parser.add_argument('--loop-list', action='store_true',
                        help='Uji semua model di MODEL_LIST.')
    parser.add_argument('--cek-semua', action='store_true',
                        help='Uji semua model dan tandai hijau/merah.')
    parser.add_argument('--filter', default=None, help='Filter nama model.')
    parser.add_argument('--limit', type=int, default=None, help='Batasi jumlah model.')
    parser.add_argument('--jeda', type=float, default=0.5, help='Jeda antar model (detik).')
    args = parser.parse_args(argv)

    muat_env()
    try:
        if args.loop_list:
            print('Menguji ' + str(len(MODEL_LIST)) + ' model dari MODEL_LIST...')
            semua = cek_semua(
                MODEL_LIST, pertanyaan=args.prompt, timeout=args.timeout, jeda=args.jeda
            )
            print('\n'.join(format_ringkasan(semua)))
            return 0
        if args.cek_semua:
            kandidat = saring_model(daftar_model(), args.filter, args.limit)
            if not kandidat:
                print('Tidak ada model yang cocok dengan filter.')
                return 1
            print('Menguji ' + str(len(kandidat)) + ' model...')
            semua = cek_semua(
                kandidat, pertanyaan=args.prompt, timeout=args.timeout, jeda=args.jeda
            )
            print('\n'.join(format_ringkasan(semua)))
            return 0
        if args.models:
            for model_id in daftar_model():
                print(model_id)
            return 0
        hasil = tes_model(
            model=args.model, pertanyaan=args.prompt, timeout=args.timeout
        )
    except RuntimeError as exc:
        print('ERROR: ' + str(exc))
        return 2

    print('\n'.join(format_hasil(hasil)))
    return 0 if hasil['ok'] else 1


class TestMuatEnv(unittest.TestCase):
    def test_membaca_file_env_tanpa_menimpa_yang_sudah_ada(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            env_path = Path(folder) / '.env'
            env_path.write_text(
                '# komentar\nJEROUTER_API_KEY=kunci-file\nLAIN=1\n',
                encoding='utf-8',
            )
            with mock.patch.dict(os.environ, {API_KEY_ENV: 'kunci-env'}, clear=True):
                muat_env(env_path)
                self.assertEqual(os.environ[API_KEY_ENV], 'kunci-env')
                self.assertEqual(os.environ['LAIN'], '1')

    def test_bom_tidak_merusak_key(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            env_path = Path(folder) / '.env'
            env_path.write_bytes(b'\xef\xbb\xbfJEROUTER_API_KEY=kunci-bom\n')
            with mock.patch.dict(os.environ, {}, clear=True):
                muat_env(env_path)
                self.assertEqual(os.environ[API_KEY_ENV], 'kunci-bom')
    def test_file_env_tidak_ada_tidak_error(self):
        muat_env(Path('file-yang-tidak-ada.env'))


class TestKonfigurasi(unittest.TestCase):
    def test_model_default(self):
        self.assertEqual(MODEL_DEFAULT, 'gemini-4-hydrogen-sonar')

    def test_endpoint_chat_jerouter(self):
        self.assertEqual(
            CHAT_ENDPOINT, 'https://je.jerouter.web.id/v1/chat/completions'
        )

    def test_api_key_dibaca_dari_environment(self):
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'kunci-tes'}, clear=True):
            self.assertEqual(ambil_api_key(), 'kunci-tes')

    def test_api_key_hilang_memberi_error_jelas(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                ambil_api_key()
        self.assertIn(API_KEY_ENV, str(ctx.exception))

    def test_tidak_ada_api_key_hardcoded(self):
        with open(__file__, encoding='utf-8') as module_file:
            source = module_file.read()
        self.assertNotIn('jr' + '_cup_', source)


class TestRequest(unittest.TestCase):
    def _response(self, status_code=200, body=None, text=''):
        response = mock.Mock(status_code=status_code)
        response.text = text or json.dumps(body or {})
        if body is None:
            response.json.side_effect = ValueError('bukan json')
        else:
            response.json.return_value = body
        return response

    def test_payload_memakai_model_dan_pertanyaan(self):
        payload = buat_payload(MODEL_DEFAULT, 'halo')
        self.assertEqual(payload['model'], 'gemini-4-hydrogen-sonar')
        self.assertEqual(
            payload['messages'], [{'role': 'user', 'content': 'halo'}]
        )

    def test_header_bearer_dan_json(self):
        headers = buat_header('kunci-tes')
        self.assertEqual(headers['Authorization'], 'Bearer kunci-tes')
        self.assertEqual(headers['Content-Type'], 'application/json')

    def test_sukses_mengembalikan_hasil_terstruktur(self):
        body = {
            'choices': [
                {'message': {'content': 'Halo!'}, 'finish_reason': 'stop'}
            ],
            'usage': {
                'prompt_tokens': 3,
                'completion_tokens': 2,
                'total_tokens': 5,
            },
        }
        response = self._response(body=body)
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'kunci-tes'}, clear=True), \
                mock.patch.object(requests, 'post', return_value=response) as post:
            hasil = tes_model()

        self.assertTrue(hasil['ok'])
        self.assertEqual(hasil['status_code'], 200)
        self.assertEqual(hasil['content'], 'Halo!')
        self.assertEqual(hasil['model'], MODEL_DEFAULT)
        self.assertEqual(hasil['usage']['total_tokens'], 5)
        self.assertNotIn('error', hasil)
        kwargs = post.call_args.kwargs
        self.assertEqual(kwargs['json']['model'], MODEL_DEFAULT)
        self.assertEqual(kwargs['headers']['Authorization'], 'Bearer kunci-tes')
        self.assertGreaterEqual(kwargs['timeout'], 1)
    def test_status_gagal(self):
        r = self._response(status_code=404, text='{"error":"model tidak ada"}')
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'k'}, clear=True), \
                mock.patch.object(requests, 'post', return_value=r):
            h = tes_model()
        self.assertFalse(h['ok'])
        self.assertEqual(h['status_code'], 404)
        self.assertIn('model tidak ada', h['error'])

    def test_http_200_body_status_error_tetap_gagal(self):
        body = {
            'status': 404,
            'message': 'Upstream error. Contact support if this persists.',
        }
        r = self._response(status_code=200, body=body)
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'k'}, clear=True), \
                mock.patch.object(requests, 'post', return_value=r):
            h = tes_model()
        self.assertFalse(h['ok'])
        self.assertEqual(h['status_code'], 404)
        self.assertIn('Upstream error', h['error'])
    def test_http_200_body_error_dengan_ekor_reset_tetap_gagal(self):
        text = json.dumps({
            'status': 404,
            'message': 'Upstream error. Contact support if this persists.',
        }) + ' (reset after 22s), url: http://127.0.0.1:20128/v1/responses'
        r = self._response(status_code=200, text=text)
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'k'}, clear=True), \
                mock.patch.object(requests, 'post', return_value=r):
            h = tes_model()
        self.assertFalse(h['ok'])
        self.assertEqual(h['status_code'], 404)
        self.assertIn('Upstream error', h['error'])
        self.assertIn('reset after 22s', h['error'])
    def test_http_200_sse_error_event_tetap_gagal(self):
        text = 'data: ' + json.dumps({
            'status': 404,
            'message': 'Upstream error. Contact support if this persists.',
        }) + '\n\n'
        r = self._response(status_code=200, text=text)
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'k'}, clear=True), \
                mock.patch.object(requests, 'post', return_value=r):
            h = tes_model()
        self.assertFalse(h['ok'])
        self.assertEqual(h['status_code'], 404)
        self.assertIn('Upstream error', h['error'])
    def test_http_200_body_bukan_json_dianggap_gagal(self):
        r = self._response(status_code=200, text='bukan respons completion')
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'k'}, clear=True), \
                mock.patch.object(requests, 'post', return_value=r):
            h = tes_model()
        self.assertFalse(h['ok'])
        self.assertEqual(h['status_code'], 200)
        self.assertIn('bukan respons completion', h['error'])
    def test_error_jaringan(self):
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'k'}, clear=True), \
                mock.patch.object(requests, 'post',
                                  side_effect=requests.exceptions.ConnectionError('refused')):
            h = tes_model()
        self.assertFalse(h['ok'])
        self.assertIsNone(h['status_code'])
        self.assertIn('refused', h['error'])
    def test_sse(self):
        body = "{\"choices\":[{\"message\":{\"content\":\"Halo!\"}}]}data: [DONE]"
        r = mock.Mock(status_code=200)
        r.text = body
        r.json.side_effect = json.JSONDecodeError("Extra data", body, 10)
        with mock.patch.dict(os.environ, {API_KEY_ENV: "k"}, clear=True), \
                mock.patch.object(requests, "post", return_value=r):
            h = tes_model()
        self.assertTrue(h["ok"])
        self.assertEqual(h["content"], "Halo!")


class TestFormatHasil(unittest.TestCase):
    def test_sukses(self):
        h = {"ok": True, "status_code": 200, "model": MODEL_DEFAULT,
             "url": CHAT_ENDPOINT, "content": "Halo!",
             "usage": {"total_tokens": 5}, "durasi": 1.25}
        t = "\n".join(format_hasil(h))
        self.assertIn("gemini-4-hydrogen-sonar", t)
        self.assertIn("200", t)
        self.assertIn("Halo!", t)

    def test_gagal(self):
        h = {"ok": False, "status_code": 401, "model": MODEL_DEFAULT,
             "url": CHAT_ENDPOINT, "error": "unauthorized", "durasi": 0.2}
        t = "\n".join(format_hasil(h))
        self.assertIn("GAGAL", t)
        self.assertIn("unauthorized", t)


class TestDaftarModel(unittest.TestCase):
    def test_mengembalikan_id_model(self):
        body = {"data": [{"id": MODEL_DEFAULT}, {"id": "lain"}]}
        r = mock.Mock(status_code=200)
        r.json.return_value = body
        r.text = json.dumps(body)
        with mock.patch.dict(os.environ, {API_KEY_ENV: "k"}, clear=True), \
                mock.patch.object(requests, "get", return_value=r) as g:
            m = daftar_model()
        self.assertEqual(m, [MODEL_DEFAULT, "lain"])
        self.assertEqual(g.call_args.args[0], MODELS_ENDPOINT)
        self.assertEqual(g.call_args.kwargs["headers"]["Authorization"], "Bearer k")


class TestModelList(unittest.TestCase):
    def test_isi_model_list(self):
        self.assertEqual(len(MODEL_LIST), 13)
        self.assertEqual(MODEL_LIST[0], 'auto')
        self.assertEqual(len(set(MODEL_LIST)), len(MODEL_LIST))
        for merah in ('gemini-4-hydrogen-sonar', 'ernie-5.5-flash-preview',
                      'nemotron-3.5-lightning', 'sensenova-6.8-flash'):
            self.assertNotIn(merah, MODEL_LIST)

    def test_main_loop_list_menguji_semua_model(self):
        hasil = {'ok': True, 'status_code': 200, 'model': 'x',
                 'url': CHAT_ENDPOINT, 'content': 'ok', 'usage': {}, 'durasi': 0.0}
        with mock.patch.object(sys.modules[__name__], 'tes_model', return_value=hasil) as t:
            kode = main(['--loop-list', '--jeda', '0', '--timeout', '1'])
        self.assertEqual(t.call_count, len(MODEL_LIST))
        self.assertEqual(kode, 0)

if __name__ == "__main__":
    raise SystemExit(main())


class TestCekSemua(unittest.TestCase):
    def test_saring_model_filter_dan_limit(self):
        ids = ['a-1', 'b-2', 'a-3']
        self.assertEqual(saring_model(ids, 'a', 1), ['a-1'])
        self.assertEqual(saring_model(ids), ids)

    def test_cek_semua_memanggil_penguji_per_model(self):
        dipanggil = []

        def penguji(model, pertanyaan, api_key=None, timeout=None):
            dipanggil.append(model)
            ok = model == 'hijau'
            return {'ok': ok, 'status_code': 200 if ok else 404,
                    'model': model, 'durasi': 0.0, 'url': CHAT_ENDPOINT,
                    'content': 'x', 'error': 'e'}

        hasil = cek_semua(['merah', 'hijau'], penguji=penguji)
        self.assertEqual(dipanggil, ['merah', 'hijau'])
        self.assertEqual([h['model'] for h in hasil], ['merah', 'hijau'])

    def test_format_ringkasan_menandai_hijau_merah(self):
        hasil = [
            {'ok': True, 'model': 'a', 'status_code': 200, 'durasi': 0.1},
            {'ok': False, 'model': 'b', 'status_code': 404, 'durasi': 0.1,
             'error': 'model tidak ada'},
        ]
        teks = '\n'.join(format_ringkasan(hasil))
        self.assertIn('HIJAU', teks)
        self.assertIn('MERAH', teks)
        self.assertIn('1 hijau / 2', teks)
