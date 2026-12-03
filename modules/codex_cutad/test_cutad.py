"""Penguji model CutadAI via /v1/chat/completions (TDD)."""

import argparse
import json
import os
import time
import unittest
from pathlib import Path
from unittest import mock

import requests

API_KEY_ENV = 'CUTAD_API_KEY'
BASE_URL = 'https://ai.cutad.web.id'
CHAT_ENDPOINT = BASE_URL + '/v1/chat/completions'
MODEL_DEFAULT = 'deepseek-v4-pro'
PERTANYAAN_DEFAULT = 'pingg'
MAX_TOKENS_DEFAULT = 8
REPO_ENV_PATH = Path(__file__).resolve().parents[2] / '.env'


def muat_env(path=None):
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


def buat_payload(model, pertanyaan, max_tokens=MAX_TOKENS_DEFAULT):
    return {
        'model': model,
        'messages': [{'role': 'user', 'content': pertanyaan}],
        'max_tokens': max_tokens,
    }


def baca_json(response):
    try:
        return response.json()
    except ValueError:
        teks = response.text or ''
        akhir = teks.rfind('}')
        if akhir == -1:
            raise
        return json.loads(teks[:akhir + 1])


def pesan_error(body):
    if not isinstance(body, dict):
        return None
    error = body.get('error')
    if isinstance(error, dict):
        return str(error.get('message') or error.get('code') or error)
    if error:
        return str(error)
    status = body.get('status')
    if isinstance(status, int) and status >= 400:
        return str(body.get('message') or status)
    return None


def ekstrak_content(body):
    try:
        return body['choices'][0]['message']['content']
    except (KeyError, IndexError, TypeError):
        return json.dumps(body, ensure_ascii=False)


def tes_model(model=MODEL_DEFAULT, pertanyaan=PERTANYAAN_DEFAULT, api_key=None,
              timeout=60.0, url=CHAT_ENDPOINT, max_tokens=MAX_TOKENS_DEFAULT):
    headers = buat_header(ambil_api_key(api_key))
    payload = buat_payload(model, pertanyaan, max_tokens)
    mulai = time.perf_counter()
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=timeout)
    except requests.exceptions.RequestException as exc:
        return {
            'ok': False, 'status_code': None, 'model': model, 'url': url,
            'error': str(exc), 'durasi': time.perf_counter() - mulai,
        }

    durasi = time.perf_counter() - mulai
    if response.status_code == 200:
        body = baca_json(response)
        pesan = pesan_error(body)
        if pesan:
            status_body = body.get('status')
            kode = status_body if isinstance(status_body, int) else response.status_code
            return {
                'ok': False, 'status_code': kode, 'model': model, 'url': url,
                'error': pesan, 'durasi': durasi,
            }
        pilihan = body.get('choices') or [{}]
        return {
            'ok': True, 'status_code': 200, 'model': model, 'url': url,
            'content': ekstrak_content(body),
            'finish_reason': (pilihan[0] or {}).get('finish_reason'),
            'usage': body.get('usage', {}),
            'durasi': durasi,
        }

    pesan = None
    try:
        pesan = pesan_error(response.json())
    except ValueError:
        pass
    if pesan:
        pesan = pesan + ' (body: ' + response.text + ')'
    else:
        pesan = response.text
    return {
        'ok': False, 'status_code': response.status_code, 'model': model,
        'url': url, 'error': pesan, 'durasi': durasi,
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


def main(argv=None):
    parser = argparse.ArgumentParser(description='Uji model CutadAI.')
    parser.add_argument('--model', default=MODEL_DEFAULT)
    parser.add_argument('--prompt', default=PERTANYAAN_DEFAULT)
    parser.add_argument('--max-tokens', type=int, default=MAX_TOKENS_DEFAULT)
    parser.add_argument('--timeout', type=float, default=60.0)
    parser.add_argument('--url', default=CHAT_ENDPOINT)
    args = parser.parse_args(argv)

    muat_env()
    try:
        hasil = tes_model(
            model=args.model, pertanyaan=args.prompt, timeout=args.timeout,
            url=args.url, max_tokens=args.max_tokens,
        )
    except RuntimeError as exc:
        print('ERROR: ' + str(exc))
        return 2

    print('\n'.join(format_hasil(hasil)))
    return 0 if hasil['ok'] else 1

class TestKonfigurasi(unittest.TestCase):
    def test_endpoint(self):
        self.assertEqual(
            CHAT_ENDPOINT, 'https://ai.cutad.web.id/v1/chat/completions'
        )

    def test_model_default(self):
        self.assertEqual(MODEL_DEFAULT, 'deepseek-v4-pro')

    def test_api_key_dari_environment(self):
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'kunci-tes'}, clear=True):
            self.assertEqual(ambil_api_key(), 'kunci-tes')

    def test_api_key_hilang_error_jelas(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                ambil_api_key()
        self.assertIn(API_KEY_ENV, str(ctx.exception))

    def test_tidak_ada_key_hardcoded(self):
        with open(__file__, encoding='utf-8') as f:
            self.assertNotIn('cag' + '_', f.read())


class TestPayload(unittest.TestCase):
    def test_payload_model_messages_max_tokens(self):
        payload = buat_payload('deepseek-v4-pro', 'pingg')
        self.assertEqual(payload['model'], 'deepseek-v4-pro')
        self.assertEqual(
            payload['messages'], [{'role': 'user', 'content': 'pingg'}]
        )
        self.assertEqual(payload['max_tokens'], 8)

    def test_header_bearer(self):
        headers = buat_header('kunci')
        self.assertEqual(headers['Authorization'], 'Bearer kunci')
        self.assertEqual(headers['Content-Type'], 'application/json')


class TestDeteksiError(unittest.TestCase):
    def test_error_json_status_404(self):
        body = {'status': 404,
                'message': 'Upstream error. Contact support if this persists.'}
        pesan = pesan_error(body)
        self.assertIn('Upstream error', pesan)

    def test_error_json_nested(self):
        body = {'error': {'code': '11128',
                          'message': 'Upstream error. Contact support.'}}
        self.assertIn('Upstream error', pesan_error(body))

    def test_body_normal_bukan_error(self):
        body = {'choices': [{'message': {'content': 'ok'}}]}
        self.assertIsNone(pesan_error(body))


class TestTesModel(unittest.TestCase):
    def _response(self, status_code=200, body=None, text=''):
        r = mock.Mock(status_code=status_code)
        r.text = text or json.dumps(body or {})
        if body is None:
            r.json.side_effect = ValueError('bukan json')
        else:
            r.json.return_value = body
        return r

    def test_sukses(self):
        body = {'choices': [{'message': {'content': 'pong'}}],
                'usage': {'total_tokens': 2}}
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'kunci'}, clear=True), \
                mock.patch.object(requests, 'post',
                                  return_value=self._response(body=body)) as post:
            hasil = tes_model()
        self.assertTrue(hasil['ok'])
        self.assertEqual(hasil['content'], 'pong')
        self.assertEqual(post.call_args.kwargs['json']['model'], MODEL_DEFAULT)
        self.assertEqual(post.call_args.kwargs['json']['max_tokens'], 8)

    def test_http_404_error_json_terdeteksi(self):
        body = {'status': 404,
                'message': 'Upstream error. Contact support if this persists.'}
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'kunci'}, clear=True), \
                mock.patch.object(requests, 'post',
                                  return_value=self._response(status_code=404, body=body)):
            hasil = tes_model()
        self.assertFalse(hasil['ok'])
        self.assertEqual(hasil['status_code'], 404)
        self.assertIn('Upstream error', hasil['error'])

    def test_http_200_tapi_body_error_tetap_gagal(self):
        body = {'status': 404, 'message': 'Upstream error. Contact support.'}
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'kunci'}, clear=True), \
                mock.patch.object(requests, 'post',
                                  return_value=self._response(body=body)):
            hasil = tes_model()
        self.assertFalse(hasil['ok'])
        self.assertIn('Upstream error', hasil['error'])

    def test_error_jaringan(self):
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'kunci'}, clear=True), \
                mock.patch.object(requests, 'post',
                                  side_effect=requests.exceptions.ConnectionError('refused')):
            hasil = tes_model()
        self.assertFalse(hasil['ok'])
        self.assertIsNone(hasil['status_code'])

    def test_url_override(self):
        body = {'choices': [{'message': {'content': 'ok'}}]}
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'kunci'}, clear=True), \
                mock.patch.object(requests, 'post',
                                  return_value=self._response(body=body)) as post:
            tes_model(url='http://127.0.0.1:20128/v1/responses')
        self.assertEqual(
            post.call_args.args[0], 'http://127.0.0.1:20128/v1/responses'
        )


class TestMuatEnv(unittest.TestCase):
    def test_bom_dan_tidak_menimpa(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / '.env'
            p.write_bytes(b'\xef\xbb\xbfCUTAD_API_KEY=kunci-file\n')
            with mock.patch.dict(os.environ, {}, clear=True):
                muat_env(p)
                self.assertEqual(os.environ[API_KEY_ENV], 'kunci-file')


if __name__ == '__main__':
    raise SystemExit(main())
