# coding: utf-8
# 影探4K（cms.lyyytv.cn）· TVBox / FongMi Python 站源
# 站型：苹果CMS 的 app 接口（/api.php/app/*）
# 线路策略（2026-12-04 定稿）：
#   只保留网页线路（youku/qq/qiyi/bilibili 等），fys 解析（常用 pid=13，
#   失败走 pid 1~20 动态竞速池）解出真实 m3u8。
#   4K 自托管直链（ym4kjx...）防盗极严、服务端对外关闭且"一露头就封"
#   （连稀饭聚合源都时好时坏）→ 默认隐藏，仅在该片无网页线时兜底保留。
# 关键教训：该站 CDN 会用 HTTP 200 包着 JSON 错误返回，只看状态码的探活
#          会被骗 → 必须看响应体；解析结果也要内容校验并过滤透传死链。
import base64
import json
import re
import threading
import time
import urllib.parse
import urllib.request
import urllib.error

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

HOST = "http://cms.lyyytv.cn"
UA = "okhttp/4.12.0"
CHAIN_API = "http://fys.lyyytv.cn/api/index?parsesId=6&appid=10001&videoUrl="
PARSE_API = "http://fys.lyyytv.cn/api/index?parsesId=5&appid=10001&videoUrl="
CMS_KEY = "wP5bvxoc3yv7FoBQENFZuAF0EUYr4LTy"
DEC_PREFIX = "https://baidu.con/"
YT4K_HOST = re.compile(r"(?:^|\.)(?:ym4kjx|hd4kjx|sd4kjx|mm4kjx|mv4kjx|vk4kjx)\.lyyytv\.cn$", re.I)
# 六个4K节点域名同指一个IP(42.193.196.154),靠Host头分流;
# ym4kjx 网关已坏(返回JSON"解析出错"),其它节点403地区防护(海外IP被拒,
# 国内设备可能放行)→ 播放死链时轮换节点域名是最后的自救手段
ALT_HOSTS = ["hd4kjx", "sd4kjx", "mm4kjx", "mv4kjx", "vk4kjx"]
MEDIA_RE = re.compile(r"\.(?:mp4|m3u8|m3u|flv|mkv|ts|mov|webm|m4v|mpd)(?:[?#]|$)", re.I)
FILTER_KEYS = [("class", "类型"), ("area", "地区"), ("lang", "语言"), ("year", "年份"),
               ("letter", "字母"), ("by", "排序"), ("sort", "顺序"), ("star", "主演"),
               ("director", "导演"), ("state", "状态"), ("version", "版本")]

# ---------------------------------------------------------------- AES（解密用）
def _gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _build_sbox():
    inv = [0] * 256
    for i in range(1, 256):
        r, base, e = 1, i, 254
        while e:
            if e & 1:
                r = _gmul(r, base)
            base = _gmul(base, base)
            e >>= 1
        inv[i] = r

    def rotl(x, n):
        return ((x << n) | (x >> (8 - n))) & 0xFF

    return [inv[i] ^ rotl(inv[i], 1) ^ rotl(inv[i], 2) ^ rotl(inv[i], 3) ^ rotl(inv[i], 4) ^ 0x63
            for i in range(256)]


SBOX = _build_sbox()
INV_SBOX = [0] * 256
for _i, _v in enumerate(SBOX):
    INV_SBOX[_v] = _i
RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36, 0x6C, 0xD8, 0xAB, 0x4D]


class _AES(object):
    def __init__(self, key):
        if len(key) not in (16, 24, 32):
            raise ValueError("bad key")
        self.nk = len(key) // 4
        self.nr = self.nk + 6
        self.rk = self._expand(key)

    def _expand(self, key):
        w = [list(key[i:i + 4]) for i in range(0, len(key), 4)]
        for i in range(self.nk, 4 * (self.nr + 1)):
            t = list(w[i - 1])
            if i % self.nk == 0:
                t = t[1:] + t[:1]
                t = [SBOX[b] for b in t]
                t[0] ^= RCON[i // self.nk - 1]
            elif self.nk > 6 and i % self.nk == 4:
                t = [SBOX[b] for b in t]
            w.append([w[i - self.nk][j] ^ t[j] for j in range(4)])
        return w

    def _add(self, s, rnd):
        for c in range(4):
            for r in range(4):
                s[r][c] ^= self.rk[rnd * 4 + c][r]

    def enc(self, block):
        s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]
        self._add(s, 0)
        for rnd in range(1, self.nr + 1):
            for r in range(4):
                for c in range(4):
                    s[r][c] = SBOX[s[r][c]]
            for r in range(1, 4):
                s[r] = s[r][r:] + s[r][:r]
            if rnd != self.nr:
                for c in range(4):
                    a0, a1, a2, a3 = s[0][c], s[1][c], s[2][c], s[3][c]
                    s[0][c] = _gmul(a0, 2) ^ _gmul(a1, 3) ^ a2 ^ a3
                    s[1][c] = a0 ^ _gmul(a1, 2) ^ _gmul(a2, 3) ^ a3
                    s[2][c] = a0 ^ a1 ^ _gmul(a2, 2) ^ _gmul(a3, 3)
                    s[3][c] = _gmul(a0, 3) ^ a1 ^ a2 ^ _gmul(a3, 2)
            self._add(s, rnd)
        return bytes(s[r][c] for c in range(4) for r in range(4))

    def dec(self, block):
        s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]
        self._add(s, self.nr)
        for rnd in range(self.nr - 1, -1, -1):
            for r in range(1, 4):
                s[r] = s[r][-r:] + s[r][:-r]
            for r in range(4):
                for c in range(4):
                    s[r][c] = INV_SBOX[s[r][c]]
            self._add(s, rnd)
            if rnd != 0:
                for c in range(4):
                    a0, a1, a2, a3 = s[0][c], s[1][c], s[2][c], s[3][c]
                    s[0][c] = _gmul(a0, 14) ^ _gmul(a1, 11) ^ _gmul(a2, 13) ^ _gmul(a3, 9)
                    s[1][c] = _gmul(a0, 9) ^ _gmul(a1, 14) ^ _gmul(a2, 11) ^ _gmul(a3, 13)
                    s[2][c] = _gmul(a0, 13) ^ _gmul(a1, 9) ^ _gmul(a2, 14) ^ _gmul(a3, 11)
                    s[3][c] = _gmul(a0, 11) ^ _gmul(a1, 13) ^ _gmul(a2, 9) ^ _gmul(a3, 14)
        return bytes(s[r][c] for c in range(4) for r in range(4))


def _aes_cbc_enc(data, key, iv):
    aes = _AES(key)
    n = 16 - len(data) % 16
    data = data + bytes([n]) * n
    out, prev = bytearray(), iv
    for i in range(0, len(data), 16):
        blk = bytes(data[i + j] ^ prev[j] for j in range(16))
        enc = aes.enc(blk)
        out += enc
        prev = enc
    return bytes(out)


def _aes_cbc_dec(data, key, iv):
    aes = _AES(key)
    out, prev = bytearray(), iv
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        dec = aes.dec(blk)
        out += bytes(dec[j] ^ prev[j] for j in range(16))
        prev = blk
    n = out[-1]
    return bytes(out[:-n])

# ---------------------------------------------------------------- 工具


def _clean(s):
    s = str(s or "")
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("&amp;nbsp;", " ").replace("&nbsp;", " ").replace("&amp;", "&")
    return " ".join(s.split()).strip()


def _safe(s):
    return _clean(s).replace("$", " ").replace("#", " ").strip()


def _fix(u):
    u = str(u or "").strip()
    if u.startswith("//"):
        u = "http:" + u
    return u


def _decrypt_baidu(url):
    """https://baidu.con/<16 chars key><base64(ct)> → AES-CBC(key,key) 明文"""
    if not url or not url.startswith(DEC_PREFIX):
        return ""
    body = url[len(DEC_PREFIX):]
    if len(body) <= 16:
        return ""
    key = body[:16].encode()
    ct = body[16:]
    try:
        raw = base64.b64decode(ct + "=" * (-len(ct) % 4))
    except Exception:
        return ""
    if not raw or len(raw) % 16:
        return ""
    try:
        text = _aes_cbc_dec(raw, key, key).decode("utf-8", "ignore")
    except Exception:
        return ""
    return text if text.startswith("http") else ""


# ---------------------------------------------------------------- 可视化诊断
# 用法:首页 -> 点「📋诊断报告」-> 点条目 -> 长按简介整段复制/截图发我。
# 全部纯本地渲染,不发网络请求,不会转圈。
_DIAG = []
_DIAG_MAX = 40

# 动态 pid 竞速池状态(模块级,实例重建也不丢)
_PID_SCORE = {}     # pid -> 命中次数(正数优先)
_PID_COOL = {}      # pid -> 冷却截止时间戳
_RACE_CACHE = {}    # 原始链 -> (解出地址, 时间戳)
RACE_CONCURRENCY = 4


def _shrink(text):
    """压缩长 URL:只留 域名 + 末段文件名,避免诊断占满几屏。"""
    s = str(text)

    def repl(m):
        u = m.group(0)
        hm = re.match(r'(https?://[^/]+)', u)
        if not hm:
            return u[:40]
        host = hm.group(1).replace('https://', '').replace('http://', '')
        tail = u[hm.end():]
        parts = [p for p in tail.split('/') if p]
        last = parts[-1][:40] if parts else ''
        return host + ('/.../' + last if len(parts) > 1 else '/' + last)

    return re.sub(r'https?://[^\s\'",;)\]}]+', repl, s)


def _dlog(tag, msg):
    """写入诊断缓冲(供「诊断报告」分类显示)与控制台;同标签只留首条。"""
    try:
        s = _shrink(str(msg)).replace('\n', ' ').replace('\r', ' ')[:220]
    except Exception:
        s = str(msg)[:220]
    try:
        if not any(t == tag for t, _ in _DIAG):
            _DIAG.append((tag, s))
        if len(_DIAG) > _DIAG_MAX:
            del _DIAG[:-_DIAG_MAX]
    except Exception:
        pass
    try:
        print("影探4K[%s] %s" % (tag, s))
    except Exception:
        pass


def _diag_report():
    if not _DIAG:
        return "（暂无诊断，请先进入任意影片点一次播放/搜索）"
    head = "==影探4K诊断 %s==" % time.strftime("%H:%M:%S")
    lines = [head]
    for i, (tag, msg) in enumerate(_DIAG, 1):
        lines.append("%02d[%s]%s" % (i, tag, msg))
    return "\n".join(lines)


class Spider(BaseSpider):
    def getName(self):
        return "影探4K"

    def getDependence(self):
        return []

    def setExtendInfo(self, extend):
        pass

    def init(self, extend=""):
        self.host = HOST
        self._probe_cache = {}   # 播放地址测活缓存 {url: (alive, 状态码)}
        self._probe_time = {}    # 缓存时间戳,10分钟过期
        try:
            if isinstance(extend, str) and extend.strip().startswith("{"):
                cfg = json.loads(str(extend))
                if cfg.get("host"):
                    self.host = str(cfg["host"]).rstrip("/")
        except Exception:
            pass

    # ---------------------------------------------------------------- HTTP
    def _get(self, url, timeout=20):
        h = {"User-Agent": UA, "Accept-Encoding": "identity", "Accept": "application/json"}
        for _ in range(2):
            try:
                r = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout)
                txt = r.read().decode("utf-8", "ignore")
                try:
                    return json.loads(txt)
                except Exception:
                    return {"__raw": txt[:200]}
            except Exception:
                time.sleep(0.4)
        return {}

    def _cms(self, action, params):
        q = urllib.parse.urlencode(params or {})
        return self._get("%s/api.php/app/%s?%s" % (self.host, action, q))

    # ---------------------------------------------------------------- 首页
    def homeContent(self, filter):
        j = self._cms("nav", {"token": ""})
        classes, filters = [], {}
        for c in (j.get("list") or []):
            tid = str(c.get("type_id") or "")
            name = _clean(c.get("type_name"))
            if not tid or not name:
                continue
            classes.append({"type_id": tid, "type_name": name})
            fl = []
            ext = c.get("type_extend") or {}
            if filter:
                for key, label in FILTER_KEYS:
                    raw = _clean(ext.get(key))
                    if not raw:
                        continue
                    vals = []
                    seen = set()
                    for v in raw.split(","):
                        v = v.strip()
                        if not v or v in seen:
                            continue
                        seen.add(v)
                        vals.append({"n": v, "v": v})
                    if len(vals) > 1:
                        fl.append({"key": key, "name": label,
                                   "value": [{"n": "全部", "v": ""}] + vals})
            filters[tid] = fl or []
        if not classes:
            classes = [{"type_id": "1", "type_name": "电影"}]
        classes.append({"type_id": "diag_report", "type_name": "📋诊断报告"})
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        j = self._cms("index_video", {"token": ""})
        out = []
        for block in (j.get("list") or []):
            for it in (block.get("vlist") or []) if isinstance(block, dict) else []:
                v = self._item(it)
                if v:
                    out.append(v)
        return {"list": out}

    def _item(self, it):
        if not isinstance(it, dict):
            return None
        vid = str(it.get("vod_id") or it.get("id") or "")
        name = _clean(it.get("vod_name") or it.get("name"))
        if not vid or not name:
            return None
        pic = _fix(it.get("vod_pic") or it.get("vod_pic_thumb") or "")
        remarks = _clean(it.get("vod_remarks") or "")
        if not remarks and it.get("vod_score") and str(it.get("vod_score")) not in ("0.0", "0"):
            remarks = "评分 %s" % it.get("vod_score")
        return {"vod_id": vid, "vod_name": name, "vod_pic": pic, "vod_remarks": remarks}

    # ---------------------------------------------------------------- 分类
    def categoryContent(self, tid, pg, filter, extend):
        # 诊断报告分类:两个纯本地条目(点开长按简介即可复制整段)
        if str(tid) == 'diag_report':
            return {
                'list': [
                    {'vod_id': 'diag_report', 'vod_name': '① 诊断报告（长按简介复制/截图）',
                     'vod_pic': '', 'vod_remarks': '诊断', 'vod_content': _diag_report()},
                ],
                'page': 1, 'pagecount': 1, 'limit': 1, 'total': 1,
            }
        try:
            page = max(1, int(str(pg).strip() or 1))
        except Exception:
            page = 1
        ext = extend if isinstance(extend, dict) else {}
        params = {"tid": str(tid), "pg": str(page), "limit": "20"}
        for key, _ in FILTER_KEYS:
            v = str(ext.get(key) or "").strip()
            if v and v != "all":
                params[key] = v
        j = self._cms("video", params)
        lst = [self._item(x) for x in (j.get("list") or [])]
        lst = [x for x in lst if x]
        try:
            pages = int(j.get("pagecount") or 0)
        except Exception:
            pages = 0
        try:
            limit = int(j.get("limit") or 20)
        except Exception:
            limit = 20
        if pages <= 0:
            pages = page + 1 if len(lst) >= limit else page
        try:
            total = int(j.get("total") or 0)
        except Exception:
            total = 0
        return {"page": page, "pagecount": pages, "limit": limit,
                "total": total, "list": lst}

    # ---------------------------------------------------------------- 详情
    def detailContent(self, ids):
        # 诊断条目:纯本地渲染,绝不发网络请求(否则详情页转圈)
        if ids and str(ids[0]).startswith('diag_report'):
            return {'list': [{
                'vod_id': ids[0],
                'vod_name': '诊断报告',
                'vod_content': _diag_report(),
                'vod_play_from': '诊断',
                'vod_play_url': '',
            }]}
        vid = str(ids[0] or "")
        if not vid:
            return {"list": []}
        j = self._cms("video_detail", {"id": vid})
        d = j.get("data") or {}
        if not d:
            _dlog("详情失败", "id=%s 响应=%s" % (vid, str(j)[:200]))
            return {"list": []}
        froms = [x for x in str(d.get("vod_play_from") or "").split("$$$") if x]
        raw_urls = [x for x in str(d.get("vod_play_url") or "").split("$$$")]
        urls = []
        for grp in raw_urls:
            eps = []
            for part in grp.split("#"):
                part = part.strip()
                if not part:
                    continue
                if "$" in part:
                    t, u = part.split("$", 1)
                else:
                    t, u = "正片", part
                t = _safe(t) or "正片"
                u = u.strip()
                if u:
                    eps.append("%s$%s" % (t, u))
            urls.append("#".join(eps))
        while len(froms) < len(urls):
            froms.append("线路%d" % (len(froms) + 1))
        pairs = [(f, u) for f, u in zip(froms, urls) if u]

        # ===== 线路筛选:只留网页线路(优酷/qq/爱奇艺/哔哩等) =====
        # 4K 自托管直链(ym4kjx...)防盗极严、一露头就封(连稀饭聚合都时好时坏),
        # 播不了还拖慢详情页 → 常规直接隐藏;整部片只有 4K 线时才保留兜底(标⚠️)
        web, k4 = [], []
        for f, u in pairs:
            first = ""
            for part in u.split('#'):
                if '$' in part:
                    first = part.split('$', 1)[1]
                    break
            (k4 if (first and MEDIA_RE.search(first)) else web).append((f, u))
        if web:
            _dlog("线路筛选", "id=%s 留网页线=%s / 隐藏4K线=%s"
                  % (vid, [p[0] for p in web], [p[0] for p in k4]))
            pairs = web
        elif k4:
            _dlog("线路筛选", "id=%s 无网页线,4K线兜底=%s" % (vid, [p[0] for p in k4]))
            pairs = k4

        pairs = self._sort_alive(pairs)
        _dlog("详情线路", "id=%s 线路=%s" % (vid, [p[0] for p in pairs]))

        vod = {
            "vod_id": vid,
            "vod_name": _clean(d.get("vod_name")),
            "vod_pic": _fix(d.get("vod_pic") or d.get("vod_pic_thumb")),
            "type_name": _clean(d.get("vod_class")),
            "vod_year": str(d.get("vod_year") or ""),
            "vod_area": _clean(d.get("vod_area")),
            "vod_lang": _clean(d.get("vod_lang")),
            "vod_remarks": _clean(d.get("vod_remarks")),
            "vod_actor": _clean(d.get("vod_actor")),
            "vod_director": _clean(d.get("vod_director")),
            "vod_content": _clean(d.get("vod_content") or d.get("vod_blurb")),
            "vod_play_from": "$$$".join([p[0] for p in pairs]),
            "vod_play_url": "$$$".join([p[1] for p in pairs]),
        }
        if not pairs:
            vod["vod_play_from"] = "网页"
            vod["vod_play_url"] = "正片$%s/api.php/app/video_detail?id=%s" % (self.host, vid)
        return {"list": [vod]}

    # ---------------------------------------------------------------- 探活
    def _probe(self, url, timeout=3.0):
        """快速探测播放地址是否真的可播。

        返回:True(可播) / False(确认死链) / None(状态不明,如403防护)
        关键:该站 CDN 会用 HTTP 200 包 JSON 错误体({"code":404,"msg":"解析出错"})
        或 HTML 404 页返回,只看状态码会被骗成"可用" → 必须校验响应体内容。
        结果缓存 10 分钟,避免详情页每次都探测。
        """
        now = time.time()
        c = self._probe_cache.get(url)
        if c is not None and now - self._probe_time.get(url, 0) < 600:
            return c
        status = None
        try:
            h = {"User-Agent": UA, "Range": "bytes=0-511", "Accept-Encoding": "identity"}
            r = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout)
            body = r.read(512)
            status = r.status
            head = body[:64].lstrip().lower()
            if head.startswith(b'{"code"') or b"\xe8\xa7\xa3\xe6\x9e\x90" in body[:64]:
                alive = False            # JSON 错误体(HTTP200假可用)
            elif head.startswith(b'<') or b'404 not found' in head or b'not found' in head:
                alive = False            # HTML 错误页
            elif not body:
                alive = False            # 空响应
            else:
                alive = True             # 二进制(m3u8/mp4/ts)内容
        except urllib.error.HTTPError as e:
            status = e.code
            alive = False if e.code in (404, 410) else None
        except Exception as ex:
            status = type(ex).__name__
            alive = None
        self._probe_cache[url] = alive
        self._probe_time[url] = now
        _dlog("探活@%s" % (urllib.parse.urlparse(url).hostname or url[:30]),
              "%s -> %s%s" % (_shrink(url), {True: "可播", False: "死链", None: "状态不明"}[alive],
                              "" if status is None else "(%s)" % status))
        return alive

    def _sort_alive(self, pairs, max_probe=4):
        """对线路组按第一集实测结果排序:可播 > 未测 > 死链(稳定排序)。

        - 媒体直链:内容级探活(该站会用HTTP200包JSON错误体骗探活)
        - 网页线路:用 parsesId=13 实测解析一次(只测第一条网页线,控制耗时)
        - 超出 max_probe 的线路不探测,按"未测"参与排序(旧版直接排最后,
          导致可播的网页线被死链压在底下)
        """
        if len(pairs) <= 1:
            return pairs
        rank = {True: 0, None: 1, False: 2}
        scored = []
        web_tested = 0
        for idx, (f, eps_str) in enumerate(pairs):
            first_ep = ""
            for part in eps_str.split('#'):
                if '$' in part:
                    first_ep = part.split('$', 1)[1]
                    break
            alive = None
            if first_ep and MEDIA_RE.search(first_ep):
                if idx < max_probe:
                    alive = self._probe(first_ep)
            elif first_ep:
                # 网页线路:实测解析一次(最多测1条,避免详情页变慢)
                if web_tested < 1 and idx < max_probe:
                    web_tested += 1
                    real = ""
                    try:
                        real = self._parse(first_ep, parsesId=13) or ""
                    except Exception:
                        real = ""
                    if real:
                        alive = True if self._probe(real, timeout=5.0) is not False else False
                    else:
                        alive = None
                # 未实测的网页线:保持"未测"
            scored.append((rank.get(alive, 1), idx, f, eps_str, alive))
        scored.sort()
        out = []
        for _, i, f, eps_str, alive in scored:
            # 死链线路打标(⚠️),用户一眼看出哪条播不了
            if alive is False:
                f = f + "⚠️"
            out.append((f, eps_str))
        return out

    # ---------------------------------------------------------------- 搜索
    def searchContent(self, key, quick, pg="1"):
        try:
            page = max(1, int(str(pg).strip() or 1))
        except Exception:
            page = 1
        j = self._cms("search", {"text": str(key or ""), "pg": str(page)})
        lst = [self._item(x) for x in (j.get("list") or [])]
        return {"list": [x for x in lst if x], "page": page}

    # ---------------------------------------------------------------- 播放
    def playerContent(self, flag, id, vipFlags):
        # 诊断条目不播放,直接返回空(防止框架误触发转圈)
        if str(flag) == '诊断' or str(id).startswith('diag_'):
            return {"parse": 0, "playUrl": "", "url": ""}
        url = str(id or "").strip()
        _dlog("播放入参", "flag=%s url=%s" % (flag, url))
        try:
            if url.startswith("lvdou+"):
                url = self._decrypt_lvdou(url) or url
            if MEDIA_RE.search(url):
                host = urllib.parse.urlparse(url).hostname or ""
                if YT4K_HOST.search(host) or "lyyytv.cn" in host:
                    # 本站4K自托管直链:先内容级探活(该站会用HTTP200包JSON错误体骗人)
                    alive = self._probe(url, timeout=5.0)
                    if alive:
                        _dlog("最终返回", "直链内容校验通过,直连")
                        return {"parse": 0, "playUrl": "", "url": url,
                                "header": '{"User-Agent":"%s"}' % UA}
                    # 竞速解析:pid 1~20 动态池,解出国内云盘签名链(移动云cmecloud等)
                    real = self._race_parse(url, prefer=(14, 13), budget=10.0)
                    if real:
                        _dlog("最终返回", "竞速解出云盘签名链")
                        return {"parse": 0, "playUrl": "", "url": real,
                                "header": '{"User-Agent":"%s"}' % UA}
                    if alive is False:
                        # 死链自救:六节点同一IP不同vhost,同路径换节点域名再试
                        # 注意:脚本跑在用户设备上,探活403=用户网络也被拒,
                        # 这种备用直链交给播放器必然再转圈 → 只返回确认可播的
                        try:
                            p = urllib.parse.urlsplit(url)
                            for alt in ALT_HOSTS[:3]:
                                alt_url = urllib.parse.urlunsplit(
                                    p._replace(netloc="%s.lyyytv.cn" % alt))
                                if self._probe(alt_url, timeout=4.0):
                                    _dlog("最终返回", "主节点死链,备用节点%s可播" % alt)
                                    return {"parse": 0, "playUrl": "", "url": alt_url,
                                            "header": '{"User-Agent":"%s"}' % UA}
                        except Exception:
                            pass
                        # 竞速与换节点均未解出:快速失败,不交必死链(免转圈)
                        _dlog("最终返回", "4K直链死链且竞速/换节点均未解出 -> parse:1")
                        return {"parse": 1, "playUrl": "", "url": url, "header": ""}
                    # 403等状态不明:仍给直链(用户网络环境可能不同),只发UA不发Referer
                    _dlog("最终返回", "直链状态不明(403防护?),交直连尝试")
                    return {"parse": 0, "playUrl": "", "url": url,
                            "header": '{"User-Agent":"%s"}' % UA}
                # 其它媒体域名:探活后直连
                alive = self._probe(url, timeout=5.0)
                if alive is False:
                    _dlog("最终返回", "直链死链 -> parse:1 交框架嗅探")
                else:
                    _dlog("最终返回", "直连")
                return {"parse": 0 if alive is False else 0, "playUrl": "", "url": url,
                        "header": '{"User-Agent":"%s"}' % UA}
            # 网页源(youku/qq/qiyi/bilibili):先打一发 pid=13(实测常用),
            # 失败则进动态竞速池(pid 编号服务商会换,写死必挂)
            real = ""
            try:
                real = self._parse(url, parsesId=13)
            except Exception:
                real = ""
            if real and self._probe(real, timeout=5.0) is False:
                real = ""
            if not real:
                real = self._race_parse(url, prefer=(13,), budget=12.0)
            if real:
                _dlog("最终返回", "网页解析成功")
                return {"parse": 0, "playUrl": "", "url": real,
                        "header": '{"User-Agent":"%s"}' % UA}
            _dlog("最终返回", "全部解析失败 -> parse:1 交框架嗅探")
            return {"parse": 1, "playUrl": "", "url": url, "header": ""}
        except Exception as e:
            _dlog("播放异常", str(e))
        return {"parse": 1, "playUrl": "", "url": url, "header": ""}

    def _decrypt_lvdou(self, s):
        """lvdou+<b64> → AES-CBC(key=CMS_KEY[0:16], iv=CMS_KEY[16:32])"""
        key = CMS_KEY[:16].encode()
        iv = (CMS_KEY[16:32] if len(CMS_KEY) >= 32 else CMS_KEY[:16]).encode()
        body = s[6:].strip()
        try:
            raw = base64.b64decode(body + "=" * (-len(body) % 4))
            out = _aes_cbc_dec(raw, key, iv).decode("utf-8", "ignore")
            return out if out.startswith("http") else ""
        except Exception:
            return ""

    def _parse(self, page_url, parsesId=5):
        api = "http://fys.lyyytv.cn/api/index?parsesId=%d&appid=10001&videoUrl=" % parsesId
        j = self._get(api + urllib.parse.quote(page_url, safe=""), timeout=25)
        url = str(j.get("url") or "")
        if url.startswith(DEC_PREFIX):
            return _decrypt_baidu(url)
        if not url.startswith("http"):
            _dlog("解析%d" % parsesId, "响应=%s" % str(j)[:200])
            return ""
        return url

    # ---------------------------------------------- 动态 pid 竞速池(移植自稀饭聚合)
    # 经验:parsesId 编号服务商会随时换(同一天 4K 线可能只有 pid=14 能解出),
    # 写死必挂。改为 1~20 并发竞速 + 健康度记忆 + 失败冷却 + 6h 结果缓存。
    # 解出的 4K 地址是国内云盘签名链(cmecloud 等),海外 IP 解不出属正常。
    def _parse_one(self, raw, pid):
        api = ("http://fys.lyyytv.cn/api/index?appid=10001&videoUrl=%s&parsesId=%d"
               % (urllib.parse.quote(raw, safe="!'()*"), pid))
        j = self._get(api, timeout=8)
        if not j:
            return ""
        u = str(j.get("url") or "")
        if u.startswith(DEC_PREFIX):
            return _decrypt_baidu(u)
        if u.startswith("http"):
            return u
        return ""

    def _pid_order(self, prefer=()):
        now = time.time()
        pids = list(range(1, 21))
        pids.sort(key=lambda p: (-_PID_SCORE.get(p, 0),
                                 1 if (_PID_COOL.get(p, 0) > now) else 0,
                                 0 if p in prefer else p))
        return pids

    def _race_parse(self, raw, prefer=(), budget=10.0, ttl=21600):
        """并发竞速全部 pid:谁先解出有效地址(≠原链)用谁。

        passthrough 型 pid(原样返回死链)会被 real != raw 过滤掉。
        结果缓存 ttl 秒(4K 云盘签名链有效期长,默认 6 小时)。
        """
        if not raw:
            return ""
        now = time.time()
        c = _RACE_CACHE.get(raw)
        if c and now - c[1] < ttl:
            return c[0]
        deadline = now + budget
        box = {}

        def work(pid):
            try:
                real = self._parse_one(raw, pid)
            except Exception:
                real = ""
            if real and real != raw:
                box.setdefault("url", real)
                box.setdefault("pid", pid)

        pids = self._pid_order(prefer)
        while pids and time.time() < deadline and not box:
            batch, pids = pids[:RACE_CONCURRENCY], pids[RACE_CONCURRENCY:]
            ths = []
            for pid in batch:
                th = threading.Thread(target=work, args=(pid,))
                th.daemon = True
                th.start()
                ths.append((pid, th))
            for pid, th in ths:
                th.join(min(8.0, max(0.05, deadline - time.time())))
            if box:
                # 内容校验:解出来的地址若仍是死链(JSON错误体),换下个 pid 继续
                real = box["url"]
                if self._probe(real, timeout=5.0) is False:
                    _PID_SCORE[box["pid"]] = max(-6, _PID_SCORE.get(box["pid"], 0) - 1)
                    del box["url"]
                    continue
                pid = box["pid"]
                _PID_SCORE[pid] = min(99, _PID_SCORE.get(pid, 0) + 3)
                _PID_COOL.pop(pid, None)
                _dlog("竞速命中", "pid=%s -> %s" % (pid, _shrink(real)))
                _RACE_CACHE[raw] = (real, time.time())
                return real
            for pid, _ in ths:
                _PID_SCORE[pid] = max(-6, _PID_SCORE.get(pid, 0) - 1)
                if _PID_SCORE.get(pid, 0) <= -3:
                    _PID_COOL[pid] = time.time() + 300
        _dlog("竞速结果", "pid池全部未解出(%d条目标)" % 1)
        return ""
