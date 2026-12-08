"""Penguji model CutadAI via /v1/chat/completions (TDD)."""

import argparse
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import requests

API_KEY_ENV = 'CUTAD_API_KEY'
BASE_URL = 'https://ai.cutad.web.id'
CHAT_ENDPOINT = BASE_URL + '/v1/chat/completions'
MODELS_ENDPOINT = BASE_URL + '/v1/models'
MODEL_DEFAULT = 'deepseek-v4-pro'
PERTANYAAN_DEFAULT = 'pingg'
MAX_TOKENS_DEFAULT = 8
ROUTER_BASE_URL = 'http://127.0.0.1:20128/v1'
ROUTER_CHAT_ENDPOINT = ROUTER_BASE_URL + '/chat/completions'
ROUTER_MODEL_PREFIX = 'cd/'
ROUTER_API_KEY_ENV = 'NINEROUTER_API_KEY'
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

def router_base_url():
    return os.environ.get('NINEROUTER_BASE_URL', ROUTER_BASE_URL).rstrip('/')

def router_chat_endpoint():
    return router_base_url() + '/chat/completions'

def router_api_key():
    return os.environ.get(ROUTER_API_KEY_ENV, '').strip()

def buat_header_router(api_key=None):
    headers = {'Content-Type': 'application/json'}
    kunci = router_api_key() if api_key is None else str(api_key).strip()
    if kunci:
        headers['Authorization'] = 'Bearer ' + kunci
    return headers

def model_lewat_router(model, prefix=ROUTER_MODEL_PREFIX):
    teks = str(model or '').strip()
    return teks if teks.startswith(prefix) else prefix + teks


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
              timeout=60.0, url=CHAT_ENDPOINT, max_tokens=MAX_TOKENS_DEFAULT,
              headers=None):
    if headers is None:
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

def tes_model_9router(model=MODEL_DEFAULT, pertanyaan=PERTANYAAN_DEFAULT,
                      api_key=None, timeout=60.0,
                      max_tokens=MAX_TOKENS_DEFAULT):
    """Uji model lewat 9router lokal (endpoint chat + prefix cd/)."""
    return tes_model(
        model=model_lewat_router(model),
        pertanyaan=pertanyaan,
        timeout=timeout,
        url=router_chat_endpoint(),
        max_tokens=max_tokens,
        headers=buat_header_router(api_key),
    )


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
              timeout=60.0, jeda=0.0, url=CHAT_ENDPOINT,
              max_tokens=MAX_TOKENS_DEFAULT, penguji=None,
              lewat_router=False):
    penguji = penguji or tes_model
    hasil = []
    for model in model_ids:
        if lewat_router:
            hasil.append(tes_model_9router(
                model, pertanyaan, timeout=timeout, max_tokens=max_tokens,
            ))
        else:
            hasil.append(penguji(
                model, pertanyaan, api_key=api_key, timeout=timeout,
                url=url, max_tokens=max_tokens,
            ))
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

def bandingkan(model=MODEL_DEFAULT, pertanyaan=PERTANYAAN_DEFAULT,
               timeout=60.0, max_tokens=MAX_TOKENS_DEFAULT):
    """Uji model yang sama ke Cutad langsung dan lewat 9router lokal."""
    return [
        tes_model(
            model=model, pertanyaan=pertanyaan,
            timeout=timeout, max_tokens=max_tokens,
        ),
        tes_model_9router(
            model=model, pertanyaan=pertanyaan,
            timeout=timeout, max_tokens=max_tokens,
        ),
    ]

def format_bandingan(hasil_semua):
    baris = ['=== Bandingan Cutad vs 9router ===']
    for hasil in hasil_semua:
        tanda = 'HIJAU' if hasil['ok'] else 'MERAH'
        baris.append(
            tanda + '  ' + hasil['url'] + ' | ' + hasil['model']
            + ' | ' + str(hasil['status_code'])
            + ' | ' + format(hasil['durasi'], '.2f') + 's'
        )
        if hasil['ok']:
            cuplikan = ' '.join(str(hasil.get('content', '')).split())
            if len(cuplikan) > 120:
                cuplikan = cuplikan[:120] + '...'
            baris.append('        Jawaban: ' + cuplikan)
        else:
            pesan = ' '.join(str(hasil.get('error', '')).split())
            if len(pesan) > 160:
                pesan = pesan[:160] + '...'
            baris.append('        Error  : ' + pesan)
    hijau = sum(1 for h in hasil_semua if h['ok'])
    baris.append('')
    baris.append('Total: ' + str(hijau) + ' hijau / ' + str(len(hasil_semua)) + ' diuji')
    return baris


def main(argv=None):
    parser = argparse.ArgumentParser(description='Uji model CutadAI.')
    parser.add_argument('--model', default=MODEL_DEFAULT)
    parser.add_argument('--prompt', default=PERTANYAAN_DEFAULT)
    parser.add_argument('--max-tokens', type=int, default=MAX_TOKENS_DEFAULT)
    parser.add_argument('--timeout', type=float, default=60.0)
    parser.add_argument('--url', default=CHAT_ENDPOINT)
    parser.add_argument('--via-9router', action='store_true',
                        help='Uji lewat 9router lokal (model diberi prefix cd/).')
    parser.add_argument('--banding', action='store_true',
                        help='Bandingkan Cutad langsung vs lewat 9router.')
    parser.add_argument('--models', action='store_true',
                        help='Tampilkan daftar model yang tersedia.')
    parser.add_argument('--cek-semua', action='store_true',
                        help='Uji semua model dan tandai hijau/merah.')
    parser.add_argument('--filter', default=None, help='Filter nama model.')
    parser.add_argument('--limit', type=int, default=None, help='Batasi jumlah model.')
    parser.add_argument('--jeda', type=float, default=0.3, help='Jeda antar model (detik).')
    args = parser.parse_args(argv)

    muat_env()
    try:
        if args.models:
            for model_id in daftar_model():
                print(model_id)
            return 0
        if args.banding:
            print('Membandingkan Cutad langsung vs 9router untuk '
                  + args.model + '...')
            hasil_semua = bandingkan(
                model=args.model, pertanyaan=args.prompt,
                timeout=args.timeout, max_tokens=args.max_tokens,
            )
            print('\n'.join(format_bandingan(hasil_semua)))
            return 0 if all(h['ok'] for h in hasil_semua) else 1
        if args.cek_semua:
            kandidat = saring_model(daftar_model(), args.filter, args.limit)
            if not kandidat:
                print('Tidak ada model yang cocok dengan filter.')
                return 1
            print('Menguji ' + str(len(kandidat)) + ' model...')
            semua = cek_semua(
                kandidat, pertanyaan=args.prompt, timeout=args.timeout,
                jeda=args.jeda, url=args.url, max_tokens=args.max_tokens,
                lewat_router=args.via_9router,
            )
            print('\n'.join(format_ringkasan(semua)))
            return 0
        if args.via_9router:
            hasil = tes_model_9router(
                model=args.model, pertanyaan=args.prompt,
                timeout=args.timeout, max_tokens=args.max_tokens,
            )
        else:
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


class TestDaftarModel(unittest.TestCase):
    def test_mengembalikan_id_model(self):
        body = {'data': [{'id': 'a'}, {'id': 'b'}]}
        r = mock.Mock(status_code=200)
        r.json.return_value = body
        with mock.patch.dict(os.environ, {API_KEY_ENV: 'k'}, clear=True), \
                mock.patch.object(requests, 'get', return_value=r) as get:
            ids = daftar_model()
        self.assertEqual(ids, ['a', 'b'])
        self.assertEqual(get.call_args.args[0], MODELS_ENDPOINT)
        self.assertEqual(
            get.call_args.kwargs['headers']['Authorization'], 'Bearer k'
        )


class TestCekSemua(unittest.TestCase):
    def test_saring_filter_dan_limit(self):
        ids = ['a-1', 'b-2', 'a-3']
        self.assertEqual(saring_model(ids, 'a', 1), ['a-1'])
        self.assertEqual(saring_model(ids), ids)

    def test_cek_semua_memanggil_penguji_per_model(self):
        dipanggil = []

        def penguji(model, pertanyaan, api_key=None, timeout=None, url=None,
                    max_tokens=None):
            dipanggil.append(model)
            return {'ok': True, 'model': model, 'status_code': 200,
                    'durasi': 0.1}

        hasil = cek_semua(['a', 'b'], penguji=penguji)
        self.assertEqual(dipanggil, ['a', 'b'])
        self.assertEqual([h['model'] for h in hasil], ['a', 'b'])

    def test_format_ringkasan_menandai_hijau_merah(self):
        hasil = [
            {'ok': True, 'model': 'a', 'status_code': 200},
            {'ok': False, 'model': 'b', 'status_code': 404, 'error': 'x'},
        ]
        teks = '\n'.join(format_ringkasan(hasil))
        self.assertIn('HIJAU', teks)
        self.assertIn('MERAH', teks)
        self.assertIn('1 hijau / 2', teks)

    def test_main_cek_semua_menguji_semua_model(self):
        hasil = {'ok': True, 'model': 'x', 'status_code': 200,
                 'content': 'ok', 'usage': {}, 'durasi': 0.0}
        with mock.patch.object(
                sys.modules[__name__], 'daftar_model', return_value=['x']
        ), mock.patch.object(
                sys.modules[__name__], 'tes_model', return_value=hasil
        ) as t:
            kode = main(['--cek-semua', '--jeda', '0', '--timeout', '1'])
        self.assertEqual(kode, 0)
        self.assertEqual(t.call_count, 1)


class TestBandingan9Router(unittest.TestCase):
    def test_endpoint_9router_default(self):
        self.assertEqual(ROUTER_BASE_URL, 'http://127.0.0.1:20128/v1')
        self.assertEqual(
            ROUTER_CHAT_ENDPOINT, 'http://127.0.0.1:20128/v1/chat/completions'
        )

    def test_model_diberi_prefix_cd_sekali(self):
        self.assertEqual(
            model_lewat_router('deepseek-v4-pro'), 'cd/deepseek-v4-pro'
        )
        self.assertEqual(
            model_lewat_router('cd/deepseek-v4-pro'), 'cd/deepseek-v4-pro'
        )

    def test_header_router_tanpa_key_tidak_kirim_authorization(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            headers = buat_header_router()
        self.assertNotIn('Authorization', headers)
        self.assertEqual(headers['Content-Type'], 'application/json')

    def test_header_router_pakai_key_dari_environment(self):
        with mock.patch.dict(
                os.environ, {'NINEROUTER_API_KEY': 'kunci-lokal'}, clear=True
        ):
            headers = buat_header_router()
        self.assertEqual(headers['Authorization'], 'Bearer kunci-lokal')

    def test_tes_model_9router_kirim_model_prefix_dan_endpoint(self):
        body = {'choices': [{'message': {'content': 'pong'}}]}
        respons = mock.Mock(status_code=200)
        respons.text = json.dumps(body)
        respons.json.return_value = body
        with mock.patch.object(requests, 'post', return_value=respons) as post:
            hasil = tes_model_9router(
                'deepseek-v4-pro', 'ping', timeout=5, max_tokens=8
            )
        self.assertTrue(hasil['ok'])
        self.assertEqual(post.call_args.args[0], ROUTER_CHAT_ENDPOINT)
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['model'], 'cd/deepseek-v4-pro')
        self.assertNotIn('Authorization', post.call_args.kwargs['headers'])

    def test_bandingkan_memanggil_dua_jalur(self):
        hasil = {'ok': True, 'model': 'x', 'status_code': 200,
                 'durasi': 0.0, 'content': 'ok'}
        with mock.patch.object(
                sys.modules[__name__], 'tes_model', return_value=hasil
        ) as langsung, mock.patch.object(
                sys.modules[__name__], 'tes_model_9router', return_value=hasil
        ) as lewat:
            keluaran = bandingkan('deepseek-v4-pro', 'ping')
        self.assertEqual(langsung.call_count, 1)
        self.assertEqual(lewat.call_count, 1)
        self.assertEqual(len(keluaran), 2)

    def test_format_bandingan_menampilkan_hijau_merah(self):
        hasil_semua = [
            {'ok': True, 'model': 'deepseek-v4-pro', 'url': CHAT_ENDPOINT,
             'status_code': 200, 'durasi': 1.0, 'content': 'halo'},
            {'ok': False, 'model': 'cd/deepseek-v4-pro',
             'url': ROUTER_CHAT_ENDPOINT, 'status_code': 400,
             'durasi': 0.5, 'error': 'invalid'},
        ]
        teks = '\n'.join(format_bandingan(hasil_semua))
        self.assertIn('HIJAU', teks)
        self.assertIn('MERAH', teks)
        self.assertIn('1 hijau / 2', teks)

    def test_main_banding_mengembalikan_nol_saat_kedua_jalur_hijau(self):
        hijau = {'ok': True, 'model': 'x', 'status_code': 200,
                 'content': 'ok', 'durasi': 0.1, 'url': CHAT_ENDPOINT}
        with mock.patch.object(
                sys.modules[__name__], 'bandingkan', return_value=[hijau, hijau]
        ):
            kode = main(['--banding', '--model', 'deepseek-v4-pro'])
        self.assertEqual(kode, 0)

    def test_main_via_9router_memakai_tes_model_9router(self):
        hijau = {'ok': True, 'model': 'cd/deepseek-v4-pro',
                 'status_code': 200, 'content': 'ok', 'durasi': 0.1,
                 'url': ROUTER_CHAT_ENDPOINT}
        with mock.patch.object(
                sys.modules[__name__], 'tes_model_9router', return_value=hijau
        ) as lewat:
            kode = main(['--via-9router', '--model', 'deepseek-v4-pro'])
        self.assertEqual(kode, 0)
        self.assertEqual(lewat.call_count, 1)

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
