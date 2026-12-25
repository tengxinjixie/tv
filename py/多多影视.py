# coding = utf-8
#!/usr/bin/python
# ============================================================
# 多多影视 (dduotv.com) —— FongMi / TVBox Python Spider 正式版
#
# 协议来源：多多影视 Web 端 + 1.6.1 APK 逆向实测
#   1) 数据全部走官网 Web API：/api.php/web/index|search|filter|vod|decode
#      请求头 web-sign / X-Client 为官网前端固定值，无需登录态
#      实测首页 / 分类 / 搜索 / 详情均返回 code=200
#   2) 播放地址是编码串（PAN1-xxx / zijian_xxx / CO4K_xxx ...），
#      必须调用 /api.php/web/decode/url 换取真实 m3u8 直链
#      该接口是 protobuf POST，签名由 WASM 生成，本插件已纯 Python 复现：
#        sign = SHA256(
#          finger=<F>&id=com.web.player&nonce=<32hex>&sk=<S>&time=<ms>&v=1
#        ).hexdigest().upper()
#      finger/sk 常量由 libsbrg.so / wasm XOR 解码得到（见下方 FINGER / SK）
#   3) 解码响应 protobuf：field1=code(1成功) field2=msg field3=直链
#   4) 线路按 vodplayer 的 sort 排序
#   5) 播放直链走 App 通道 /api.php/app/decode/url/（JSON GET，响应
#      AES-128-GCM 加密，密钥在 libsbrg.so 内置表中，按 mcg821-a 索引；
#      本插件已完整复现签名与解密，web 通道解不了的 CO4K/BBA 等线路
#      经 App 通道均可解码）
#      请求头：web-sign 网关校验 + x-aid/x-ave/x-time/x-nonc/x-sign
#      签名 = SHA256("finger=WF-..&id=com.web.player&nonce=..&sk=WEB-..&time=..&v=1").upper()
# ============================================================
import re
import os
import sys
import json
import time
import hashlib
import urllib.parse
from base.spider import Spider

sys.path.append('..')

# 官网 Web API 固定头（web-sign 官网前端/网关会不定期改，见 _refresh_sign 自动协商）
WEB_SIGN = 'ddtvf65f3a83d6d9ad6f'   # 2026-12-25 网关当前只认第15位 6
X_CLIENT = '8f3d2a1c7b6e5d4c9a0b1f2e3d4c5b6a'
# 历史/备用签名池：456/457 时自动从官网前端 JS 提取新值并逐个试，命中即缓存
SIGN_FALLBACK = ('ddtvf65f3a83d6d9ad6f', 'ddtvf65f3a83d8d9ad6f')
_SIGN_LIVE = None

# 解码签名常量（web 端 wasm / app 端 libsbrg.so 均校验此组）
DECODE_FINGER = 'WF-2c064bc5b3400788f31b848849bc3a60f835423ba2dfe69d7ea93974c216e4f2'
DECODE_SK = 'WEB-50a8e9c84a1dc05669a692ded99a2dac46527229e607a7be15db88dbc59059d1'
DECODE_AID = 'com.web.player'

# App 通道响应解密密钥表（libsbrg.so .rodata 内置，按出现顺序）
APP_RESP_KEYS = [
    'R5cH2wN9eM7qP4vD', 'A7mQ9vL2pX4rZ8tN', 'T8mC3yQ6rL9pV2Nw', 'r4Mp8Tq1Zc6Vn9Ly',
    'h2Zq8Vn4Kp7Sx5Mc', 's8Kp4Xn7Cw2Vq9Md', 'u8Lr4Cq7Nw2Vp5Yz', 'y4Rk8Pz1Md6Lq3Vs',
    'n5Rk2Pz8Xq4Vt7Ls', 'B7xQ2vK9pR5Lm3Ts', 'M4vS7rQ2bT9hX6kE', 'C7hL2qT5vN9xB3Wp',
    'k7Tq1Wv5Zn8Pc4Ms', 'X6pL3rV8Cq2Ny9Kt', 'K2wF6tM8yQ4sH7Np', 'q5Nw8Zr3Kp6Mt2Va',
    'V2cT9yL5Rq8Nw4Ks', 'Q4vN9cL3Mp6Yx2Rk', 'D6rM1tY8pL3zQ5Vx', 'm2Qz7Kp4Vx9Ts5Rc',
    'Y9cV5nL2Rq8Pw3Kx', 'z6Pj9Rb3Lc8Vx1Tm', 'w9Qv5Ck2Nr8Ty4Lp', 'P3xL7mR9qV2cN6Ty',
    'x8Lk1Zp6Cw3Nq9Ty', 'N8qC4yL7pS2dK5Wa', 't3Vx9Mn6Qp4Rs8Yk', 'L9pX2cQ7tV4nR8Hy',
    'b3Tn6Yq8Kp2Vx5Ls', 'p9Dq3Lx8Vn5Cz2Ra',
]

# ==================== 纯 Python AES-128-GCM ====================
_AES_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16")
_AES_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36]


def _aes_xtime(a):
    a <<= 1
    if a & 0x100:
        a ^= 0x11b
    return a & 0xff


def _aes_key_expansion(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = [t[1], t[2], t[3], t[0]]
            t = [_AES_SBOX[b] for b in t]
            t[0] ^= _AES_RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_AES_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _aes_encrypt_block(block, w, nr):
    s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]
    for r in range(4):
        for c in range(4):
            s[r][c] ^= w[c][r]
    for rnd in range(1, nr + 1):
        s = [[_AES_SBOX[b] for b in row] for row in s]
        for r in range(1, 4):
            s[r] = s[r][r:] + s[r][:r]
        if rnd != nr:
            ns = []
            for c in range(4):
                a0, a1, a2, a3 = s[0][c], s[1][c], s[2][c], s[3][c]
                x = a0 ^ a1 ^ a2 ^ a3
                ns.append([
                    a0 ^ x ^ _aes_xtime(a0 ^ a1),
                    a1 ^ x ^ _aes_xtime(a1 ^ a2),
                    a2 ^ x ^ _aes_xtime(a2 ^ a3),
                    a3 ^ x ^ _aes_xtime(a3 ^ a0),
                ])
            for c in range(4):
                for r in range(4):
                    s[r][c] = ns[c][r]
        for r in range(4):
            for c in range(4):
                s[r][c] ^= w[4 * rnd + c][r]
    return bytes(s[r][c] for c in range(4) for r in range(4))


def _gf_mul128(x, y):
    z = 0
    for i in range(128):
        if y & (1 << (127 - i)):
            z ^= x
        if x & 1:
            x = (x >> 1) ^ (0xe1 << 120)
        else:
            x >>= 1
        x &= (1 << 128) - 1
    return z


def _aes_gcm_decrypt(key, nonce, data):
    """data = nonce之后的内容(ct||tag)；校验失败抛 ValueError"""
    ct, tag = data[:-16], data[-16:]
    w, nr = _aes_key_expansion(key)
    h = int.from_bytes(_aes_encrypt_block(b'\x00' * 16, w, nr), 'big')
    j0 = int.from_bytes(nonce + b'\x00\x00\x00\x01', 'big')
    y = 0
    buf = ct
    buf += b'\x00' * ((16 - len(buf) % 16) % 16)
    for i in range(0, len(buf), 16):
        y = _gf_mul128(y ^ int.from_bytes(buf[i:i + 16], 'big'), h)
    lens = len(ct) * 8
    y = _gf_mul128(y ^ lens, h)
    s0 = _aes_encrypt_block(j0.to_bytes(16, 'big'), w, nr)
    calc = bytes(a ^ b for a, b in zip(y.to_bytes(16, 'big'), s0))
    if calc != tag:
        raise ValueError('tag mismatch')
    out = bytearray()
    counter = j0 + 1
    for off in range(0, len(ct), 16):
        ks = _aes_encrypt_block(counter.to_bytes(16, 'big'), w, nr)
        chunk = ct[off:off + 16]
        out.extend(bytes(a ^ b for a, b in zip(chunk, ks)))
        counter += 1
    return bytes(out)

# ==================== AES-GCM 结束 ====================

# 线路展示名（vodplayer.show），用于给播放线路友好的名字
LINE_SHOW = {
    'qiyi': '爱奇艺', 'bilibili': 'B站', 'youku': '优酷',
    'PAN1': 'PO蓝光', 'zijianm3u8': 'ZJ4K', 'mgtv': '芒果',
    'qq': '腾讯', 'CO4K': 'CO4K', 'co': 'CO蓝光',
    'NBY': 'NB蓝光', 'qsvip': '青山', 'BBA': 'BB蓝光',
    'jjkk': 'JK', '1080P': '1080P',
}

# 官网筛选配置（TypePage-Bx_l5sli.js 的 ie 常量原样照搬；
# 年份 = 当前年倒序到起始年 + 官网区间段，与官网函数 T 一致）
FILTER_CONFIG = {
    '电影': {
        'class': ['动作', '喜剧', '爱情', '科幻', '恐怖', '悬疑', '犯罪', '战争',
                  '动画', '冒险', '历史', '灾难', '纪录', '剧情'],
        'area': ['大陆', '香港', '台湾', '美国', '日本', '韩国', '泰国', '印度',
                 '英国', '法国', '德国', '加拿大', '西班牙', '意大利', '澳大利亚'],
        'year': (2016, ['2015-2011', '2010-2000', '90年代', '80年代', '更早']),
    },
    '剧集': {
        'class': ['爱情', '古装', '武侠', '历史', '家庭', '喜剧', '悬疑', '犯罪',
                  '战争', '奇幻', '科幻', '恐怖'],
        'area': ['大陆', '香港', '台湾', '美国', '日本', '韩国', '泰国', '英国'],
        'year': (2021, ['2020-2016', '2015-2011', '2010-2000', '更早']),
    },
    '综艺': {
        'class': ['真人秀', '音乐', '脱口秀', '歌舞', '爱情'],
        'area': ['大陆', '香港', '台湾', '美国', '日本', '韩国'],
        'year': (2011, ['更早']),
    },
    '动漫': {
        'class': ['冒险', '奇幻', '科幻', '武侠', '悬疑'],
        'area': ['大陆', '日本', '欧美'],
        'year': (2011, ['更早']),
    },
}
# 官网排序选项（de 常量）
FILTER_SORTS = [('人气', 'hits'), ('最新', 'time'), ('评分', 'score'), ('年份', 'year')]


class Spider(Spider):
    def __init__(self):
        self.name = '多多影视'
        # 官方主域名 duoduotv.top（App 内置配置），dduotv.com 为备用
        self.hosts = ['https://duoduotv.top', 'https://dduotv.com']
        self.host = self.hosts[0]
        self.ua = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                   '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
        # 详情缓存：vid -> {from: {show, sort}}，供 playerContent 使用
        self.play_meta = {}
        # 解码结果缓存，避免同一集重复解码
        self.decode_cache = {}
        # 线路探测缓存：from -> 是否可用
        self.line_ok = {}
        # App 响应密钥索引学习缓存：索引字符串 -> 密钥
        self._key_by_index = {}
        # 运行时协商出的有效 web-sign / X-Client（失效时自动从官网前端同步）
        self.web_sign = _SIGN_LIVE or WEB_SIGN
        self.x_client = X_CLIENT
        self._last_sign_sync = 0.0
        # ===== 诊断缓冲区（分类页可显示，排查用）=====
        self._diag = []

    def getName(self):
        return self.name

    def init(self, extend=''):
        pass

    # ---------------- 诊断 ----------------
    def _d(self, msg):
        try:
            line = str(msg)
            self._diag.append(line)
            if len(self._diag) > 80:
                self._diag.pop(0)
        except Exception:
            pass

    def _diag_result(self, title='诊断'):
        """把诊断缓冲包装成视频列表，供分类页直接显示错误原因"""
        items = []
        items.append({
            'vod_id': 'diag_title',
            'vod_name': '== ' + title + ' ==',
            'vod_remarks': '多多诊断',
        })
        for i, line in enumerate(self._diag[-60:]):
            items.append({
                'vod_id': 'diag_%d' % i,
                'vod_name': line[:120],
                'vod_remarks': str(i),
            })
        return {
            'list': items,
            'page': '1', 'pagecount': '1', 'limit': '99', 'total': str(len(items)),
        }

    # ---------------- 基础网络 ----------------
    def _headers(self, api=True):
        h = {
            'User-Agent': self.ua,
            'Accept': 'application/json',
        }
        if api:
            h['X-Client'] = self.x_client
            h['web-sign'] = self.web_sign
            h['Referer'] = self.host + '/'
        return h

    def _urlopen(self, url, data=None, headers=None, timeout=20):
        """统一网络层：URL 已含完整查询串（自己编码，避免框架对中文 params 处理异常）。
        优先框架 fetch/post（requests），多种调用方式重试，最后退回 urllib。"""
        headers = headers or self._headers()
        self._d('请求: ' + url[:150])
        # 1) 框架封装：先试带 verify=False，再试不带（部分框架 fetch 无 verify 形参）
        for kw in ({'verify': False}, {}):
            try:
                if data is not None:
                    rsp = self.post(url, data=data, headers=headers, timeout=timeout, **kw)
                else:
                    rsp = self.fetch(url, headers=headers, timeout=timeout, **kw)
                if rsp is not None:
                    if hasattr(rsp, 'content'):
                        self._d('框架fetch成功 kw=%s 字节=%d' % (kw, len(rsp.content)))
                        return rsp.content
                    if hasattr(rsp, 'text'):
                        self._d('框架fetch成功(text) kw=%s' % kw)
                        return rsp.text.encode('utf-8')
            except Exception as e:
                self._d('框架fetch失败 kw=%s: %s' % (kw, str(e)[:100]))
                continue
        # 2) 退回标准库 urllib（惰性导入，跳过证书校验）
        try:
            import ssl as _ssl
            import urllib.error as _urllib_error
            import urllib.request as _urllib_request
            req = _urllib_request.Request(url, data=data, headers=headers)
            ctx = _ssl._create_unverified_context()
            with _urllib_request.urlopen(req, timeout=timeout, context=ctx) as resp:
                b = resp.read()
                self._d('urllib成功 字节=%d' % len(b))
                return b
        except _urllib_error.HTTPError as e:
            # 网关鉴权失败会直接回 HTTP 456/457/458 并带 JSON body，
            # 必须把 body 交回上层，才能识别签名失效并触发自动协商
            try:
                b = e.read()
                self._d('urllib HTTP %s 字节=%d' % (e.code, len(b)))
                return b
            except Exception:
                return None
        except Exception as e:
            self._d('urllib失败: %s' % str(e)[:120])
            return None

    def _refresh_sign(self):
        """从官网前端 JS 提取当前 web-sign / X-Client，加入候选池。
        官网前端与网关签名有时不同步（如前端已更新、网关仍认旧值），
        因此只把抓到的值作为候选，最终以网关实际返回 code=200 为准。"""
        found = []
        for host in self.hosts:
            try:
                raw = self._urlopen(host + '/', headers={'User-Agent': self.ua}, timeout=10)
                if not raw:
                    continue
                html = raw.decode('utf-8', 'ignore')
                for js in re.findall(r'src="([^"]+\.js)"', html)[:6]:
                    if not js.startswith('http'):
                        js = host + ('/' + js.lstrip('/'))
                    try:
                        jraw = self._urlopen(js, headers={'User-Agent': self.ua}, timeout=10)
                    except Exception:
                        jraw = None
                    if not jraw:
                        continue
                    txt = jraw.decode('utf-8', 'ignore')
                    found.extend(re.findall(r'ddtvf[0-9a-f]{10,}', txt))
                    mc = re.search(r'"X-Client"\s*:\s*"([0-9a-f]{32})"', txt)
                    if mc:
                        self.x_client = mc.group(1)
                    if found:
                        break
            except Exception as e:
                self._d('签名同步异常: ' + str(e)[:80])
            if found:
                break
        self._d('前端签名候选: %s' % ','.join(dict.fromkeys(found)))
        return list(dict.fromkeys(found))

    def _api(self, path, params=None, retry=2):
        global _SIGN_LIVE
        params = params or {}
        # 自己编码查询串：中文 type_name 用 UTF-8 百分号编码，避免框架 params 处理差异
        qs = urllib.parse.urlencode(params)
        cands = [self.web_sign]
        for attempt in range(retry + 1):
            host = self.hosts[attempt % len(self.hosts)]
            url = host + path + ('?' + qs if qs else '')
            i = 0
            while i < len(cands):
                sign = cands[i]
                i += 1
                headers = self._headers()
                headers['web-sign'] = sign
                raw = self._urlopen(url, headers=headers)
                if not raw:
                    self._d('API无响应: %s' % path)
                    continue
                try:
                    obj = json.loads(raw.decode('utf-8'))
                except Exception as e:
                    self._d('API解析失败 %s: %s | 前80=%s' % (path, str(e)[:60], raw[:80]))
                    continue
                code = obj.get('code') if isinstance(obj, dict) else None
                if isinstance(obj, dict) and code == 200:
                    self.web_sign = sign
                    _SIGN_LIVE = sign
                    self.host = host
                    self._d('API %s code=200 sign=%s' % (path, sign))
                    return obj
                if code in (456, 457, 458) and time.time() - self._last_sign_sync > 20:
                    self._last_sign_sync = time.time()
                    self._d('签名失效 code=%s，自动同步官网前端' % code)
                    for s in self._refresh_sign() + list(SIGN_FALLBACK):
                        if s not in cands:
                            cands.append(s)
                else:
                    self._d('API %s code=%s' % (path, code))
        return None

    # ---------------- 字段提取 ----------------
    def _text(self, obj, *keys):
        if not isinstance(obj, dict):
            return ''
        for k in keys:
            v = obj.get(k)
            if v is not None and v != '' and not isinstance(v, (list, dict)):
                return str(v)
        return ''

    def _video(self, item):
        if not isinstance(item, dict):
            return {}
        return {
            'vod_id': self._text(item, 'vod_id', 'id'),
            'vod_name': self._text(item, 'vod_name', 'title', 'name'),
            'vod_pic': self._text(item, 'vod_pic', 'pic', 'cover'),
            'vod_remarks': self._text(item, 'vod_remarks', 'remarks', 'vod_sub'),
            'vod_year': self._text(item, 'vod_year', 'year'),
            'vod_class': self._text(item, 'vod_class', 'type_name', 'category'),
            'vod_actor': self._text(item, 'vod_actor', 'actor'),
        }

    def _valid_videos(self, arr):
        out = []
        if not isinstance(arr, list):
            return out
        for item in arr:
            v = self._video(item)
            if v.get('vod_id') and v.get('vod_name'):
                out.append(v)
        return out

    def _list_data(self, obj):
        """从 code=200 响应中取列表 data（Web API 的 data 直接是数组）"""
        if not isinstance(obj, dict):
            return []
        d = obj.get('data')
        if isinstance(d, list):
            return d
        if isinstance(d, dict):
            for k in ('videos', 'list', 'data', 'records'):
                if isinstance(d.get(k), list):
                    return d[k]
        return []

    # ---------------- 首页 / 分类 ----------------
    @staticmethod
    def _year_values(start, extras):
        """官网函数 T：当前年倒序到 start，再接区间段"""
        try:
            now = time.localtime().tm_year
        except Exception:
            now = 2026
        vals = [str(y) for y in range(now, start - 1, -1)]
        vals.extend(extras)
        return vals

    def _filters_for(self, tid):
        cfg = FILTER_CONFIG.get(tid)
        if not cfg:
            return None
        out = []
        for key, label in (('class', '类型'), ('area', '地区'), ('year', '年份')):
            vals = cfg.get(key) or []
            if key == 'year' and isinstance(vals, tuple):
                vals = self._year_values(vals[0], vals[1])
            if not vals:
                continue
            out.append({
                'key': key, 'name': label,
                'value': [{'n': '全部', 'v': ''}] + [{'n': x, 'v': x} for x in vals],
            })
        out.append({
            'key': 'sort', 'name': '排序',
            'value': [{'n': '默认', 'v': ''}] + [{'n': n, 'v': v} for n, v in FILTER_SORTS],
        })
        return out

    def homeContent(self, filter):
        result = {'class': [], 'filters': {}}
        data = self._api('/api.php/web/index/home')
        if data:
            d = data.get('data') or {}
            cats = d.get('categories') or []
            for c in cats:
                if not isinstance(c, dict):
                    continue
                name = self._text(c, 'type_name', 'name')
                if name:
                    result['class'].append({'type_id': name, 'type_name': name})
                    fl = self._filters_for(name)
                    if fl:
                        result['filters'][name] = fl
        # 兜底：官网实际分类
        if not result['class']:
            result['class'] = [
                {'type_id': '电影', 'type_name': '电影'},
                {'type_id': '剧集', 'type_name': '剧集'},
                {'type_id': '动漫', 'type_name': '动漫'},
                {'type_id': '综艺', 'type_name': '综艺'},
                {'type_id': '短剧', 'type_name': '短剧'},
            ]
            for c in result['class']:
                fl = self._filters_for(c['type_id'])
                if fl:
                    result['filters'][c['type_id']] = fl
        return result

    def homeVideoContent(self):
        data = self._api('/api.php/web/index/home')
        if not data:
            return {'list': []}
        d = data.get('data') or {}
        arr = []
        rec = d.get('recommend')
        if isinstance(rec, list):
            arr.extend(rec)
        # 各分类的首屏也作为首页推荐补充
        for cat in (d.get('categories') or []):
            if isinstance(cat, dict) and isinstance(cat.get('videos'), list):
                arr.extend(cat['videos'][:6])
        # 去重
        seen = set()
        out = []
        for v in self._valid_videos(arr):
            if v['vod_id'] in seen:
                continue
            seen.add(v['vod_id'])
            out.append(v)
        return {'list': out[:60]}

    def categoryContent(self, tid, pg, filter, extend, *args):
        # 签名与瓜子一致 (tid, pg, filter, extend)；*args 兼容多传参的框架
        try:
            return self._category(tid, pg, filter, extend)
        except Exception as e:
            self._d('categoryContent异常: ' + repr(e)[:150])
            return self._diag_result('分类异常 ' + str(tid))

    def _category(self, tid, pg, filter, extend):
        # 每次进分类清空诊断缓冲，只保留本次调用链的记录
        self._diag = []
        self._d('分类调用 tid=%s pg=%s filter=%s extend=%s' % (tid, pg, filter, extend))
        extend = extend or {}
        params = {'type_name': tid, 'page': str(pg)}
        # 短剧实际是「剧集」分类加 class=短剧 过滤（实测官网短剧入口）
        if tid == '短剧':
            params['type_name'] = '剧集'
            params['class'] = '短剧'
        elif extend.get('class'):
            params['class'] = str(extend['class'])
        for k in ('sort', 'area', 'year', 'class'):
            if extend.get(k) and k not in params:
                params[k] = str(extend[k])
        data = self._api('/api.php/web/filter/vod', params)
        arr = self._list_data(data)
        # 降级：filter 失败时用首页数据里对应分类的 videos 填充，避免分类空白
        if not arr:
            self._d('filter无数据，尝试首页降级')
            home = self._api('/api.php/web/index/home')
            if home:
                d = home.get('data') or {}
                for cat in (d.get('categories') or []):
                    if isinstance(cat, dict) and self._text(cat, 'type_name', 'name') == params.get('type_name'):
                        cv = cat.get('videos')
                        if isinstance(cv, list):
                            arr = cv
                            self._d('降级到首页分类videos n=%d' % len(cv))
                        break
        # 无数据：返回诊断列表，让 App 显示错误原因而不是"加载失败"
        if not arr:
            self._d('=> 全部失败，输出诊断')
            return self._diag_result('分类 ' + str(tid) + ' 无数据')
        page_count = str(data.get('pageCount', '1')) if isinstance(data, dict) else '1'
        total = str(data.get('total', len(arr))) if isinstance(data, dict) else str(len(arr))
        return {
            'list': self._valid_videos(arr),
            'page': str(pg),
            'pagecount': page_count,
            'limit': '24',
            'total': total,
        }

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick, pg='1'):
        params = {'wd': key, 'page': str(pg), 'limit': '24'}
        data = self._api('/api.php/web/search/index', params)
        arr = self._list_data(data)
        page_count = str(data.get('pageCount', '1')) if isinstance(data, dict) else '1'
        total = str(data.get('total', len(arr))) if isinstance(data, dict) else str(len(arr))
        return {
            'list': self._valid_videos(arr),
            'page': str(pg),
            'pagecount': page_count,
            'limit': '24',
            'total': total,
        }

    # ---------------- 详情 ----------------
    def _split_sources(self, text):
        if not text:
            return []
        text = str(text)
        for sep in ('$$$', ';;;', '###'):
            if sep in text:
                return [x.strip() for x in text.split(sep) if x.strip()]
        return [text.strip()]

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ''
        data = self._api('/api.php/web/vod/get_detail', {'vod_id': vid})
        if not data:
            return {'list': []}
        arr = self._list_data(data)
        if not arr:
            return {'list': []}
        item = arr[0] if isinstance(arr[0], dict) else {}
        v = self._video(item)
        v['vod_content'] = self._text(item, 'vod_content', 'content', 'description')
        v['vod_director'] = self._text(item, 'vod_director', 'director')
        v['vod_class'] = self._text(item, 'vod_class', 'type_name')
        v['vod_year'] = self._text(item, 'vod_year', 'year')

        # 顶层 vodplayer：线路元信息（show/sort/decode_status）
        players = data.get('vodplayer')
        meta = {}
        if isinstance(players, list):
            for p in players:
                if isinstance(p, dict) and p.get('from'):
                    meta[str(p['from'])] = p
        self.play_meta[vid] = meta

        froms = self._split_sources(item.get('vod_play_from'))
        urls = self._split_sources(item.get('vod_play_url'))
        # 按 sort 升序排列线路（与官方 App 一致：BB蓝光0.1 → 青山1.1 → NB1.2）
        def sort_key(src):
            try:
                return float(meta.get(src, {}).get('sort', 0) or 0)
            except Exception:
                return 0.0
        order = sorted(froms, key=sort_key, reverse=False)

        play_from, play_url = [], []
        for src in order:
            idx = froms.index(src)
            eps = urls[idx] if idx < len(urls) else ''
            pairs = []
            for ep in str(eps).split('#'):
                ep = ep.strip()
                if not ep or '$' not in ep:
                    continue
                title, url = ep.split('$', 1)
                title, url = title.strip(), url.strip()
                if not url:
                    continue
                # 每集地址后附 |||<原始线路名>，解码接口 vod_from 必须用原始 from
                # （展示名 ZJ4K/NB蓝光 等服务器不认）
                payload = urllib.parse.quote(url, safe='') + '|||' + urllib.parse.quote(src, safe='')
                pairs.append(title + '$' + payload)
            if pairs:
                show = LINE_SHOW.get(src, meta.get(src, {}).get('show', src))
                play_from.append(show)
                play_url.append('#'.join(pairs))
        v['vod_play_from'] = '$$$'.join(play_from)
        v['vod_play_url'] = '$$$'.join(play_url)
        return {'list': [v]}

    def _decode_url(self, url, vod_from):
        """App 通道解码：GET /api.php/app/decode/url/ 换取真实直链。
        响应为 AES-128-GCM 加密 JSON（mcg821-a 索引选密钥）。
        成功返回直链，否则返回空串。"""
        ck = vod_from + '|' + url
        if ck in self.decode_cache:
            return self.decode_cache[ck]
        # 已探测为不可用的线路直接跳过，避免反复请求
        if self.line_ok.get(vod_from) is False:
            return ''
        result = ''
        for host in self.hosts:
            qs = urllib.parse.urlencode({'url': url, 'vodFrom': vod_from,
                                         '_t': str(int(time.time() * 1000))})
            raw = self._urlopen(host + '/api.php/app/decode/url/?' + qs,
                                headers=self._app_headers(), timeout=10)
            if not raw:
                self._d('decode无响应: %s' % vod_from)
                continue
            obj = self._unwrap_app_response(raw, host)
            if not isinstance(obj, dict):
                self._d('decode响应异常: %s | 前40=%s' % (vod_from, raw[:40]))
                continue
            code = obj.get('code')
            msg = str(obj.get('msg', ''))
            data = obj.get('data')
            if code == 1 and isinstance(data, str) and data.startswith('http'):
                result = data
                break
            if code == 0 and ('停用' in msg or '维护' in msg):
                self.line_ok[vod_from] = False
                self._d('线路停用标记: %s (%s)' % (vod_from, msg[:40]))
                break
            self._d('decode失败 %s code=%s msg=%s' % (vod_from, code, msg[:60]))
        self.decode_cache[ck] = result
        return result

    # ---------------- App 通道签名与解密 ----------------
    def _app_headers(self):
        """App 通道请求头：网关 web-sign + x-* 签名（v=1）"""
        nonce = os.urandom(16).hex()
        ts = int(time.time() * 1000)
        raw = ('finger=' + DECODE_FINGER +
               '&id=' + DECODE_AID +
               '&nonce=' + nonce +
               '&sk=' + DECODE_SK +
               '&time=' + str(ts) +
               '&v=1')
        return {
            'User-Agent': self.ua,
            'Accept': 'application/json',
            'web-sign': self.web_sign,
            'x-aid': DECODE_AID,
            'x-ave': '1',
            'x-time': str(ts),
            'x-nonc': nonce,
            'x-sign': hashlib.sha256(raw.encode('utf-8')).hexdigest().upper(),
        }

    def _unwrap_app_response(self, raw, host=''):
        """App 通道响应处理：可能是明文 JSON 或 AES-GCM 加密体"""
        if not raw:
            return None
        # 明文 JSON
        try:
            return json.loads(raw.decode('utf-8'))
        except Exception:
            pass
        # 加密体：nonce(12) + ct + tag(16)
        if len(raw) < 30:
            return None
        nonce, body = raw[:12], raw[12:]
        # 1) 优先用已学习的密钥索引（mcg821-a 的值无法从框架响应头拿到，
        #    改用学习缓存：命中过的密钥直接复用）
        tried = []
        for k in self._key_by_index.values():
            tried.append(k)
            try:
                pt = _aes_gcm_decrypt(k, nonce, body)
                return json.loads(pt.decode('utf-8'))
            except Exception:
                continue
        # 2) 全量密钥表尝试，成功后记录（用于后续加速）
        for key in APP_RESP_KEYS:
            kb = key.encode('utf-8')
            if kb in self._key_by_index.values():
                continue
            try:
                pt = _aes_gcm_decrypt(kb, nonce, body)
                self._key_by_index[key] = kb
                self._d('密钥学习成功: %s (host=%s)' % (key, host))
                return json.loads(pt.decode('utf-8'))
            except Exception:
                continue
        self._d('解密失败 host=%s len=%d' % (host, len(raw)))
        return None

    # ---------------- 播放 ----------------
    @staticmethod
    def _is_direct(url):
        u = (url or '').split('?', 1)[0].lower()
        return (u.startswith('http://') or u.startswith('https://')
                or u.startswith('rtmp://') or '.m3u8' in u or '.mp4' in u)

    def playerContent(self, flag, id, vipFlags):
        raw = str(id or '')
        vod_from = flag or ''
        # 解析 detailContent 附加的 |||<原始线路名>
        if '|||' in raw:
            enc_url, enc_from = raw.rsplit('|||', 1)
            try:
                raw = urllib.parse.unquote(enc_url)
                vod_from = urllib.parse.unquote(enc_from)
            except Exception:
                pass
        else:
            try:
                raw = urllib.parse.unquote(raw)
            except Exception:
                pass
        # 已经是直链：直接用
        if self._is_direct(raw):
            return {
                'parse': 0, 'playUrl': '', 'url': raw,
                'header': json.dumps({'User-Agent': self.ua}, ensure_ascii=False),
            }
        # 编码地址：调用 decode/url 换取直链（用原始线路名）
        decoded = self._decode_url(raw, vod_from)
        if decoded:
            return {
                'parse': 0, 'playUrl': '', 'url': decoded,
                'header': json.dumps({'User-Agent': self.ua}, ensure_ascii=False),
            }
        # 解码失败：直接空地址快速失败，避免播放器进入嗅探无限转圈
        return {
            'parse': 0, 'playUrl': '', 'url': '',
            'header': json.dumps({'User-Agent': self.ua}, ensure_ascii=False),
        }

    def localProxy(self, param):
        return None
