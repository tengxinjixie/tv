# -*- coding: utf-8 -*-
"""
千千影视 www.qqys01.com 的 TVBox 系播放器 py 源。

站点是苹果CMS(feifeicms)自改模板：
  首页        /
  分类        /vodtype/{tid}.html        （1 电影 2 连续剧 3 综艺 4 动漫 45 短剧）
  分类全量    /vodshow/{tid}-----------.html
  详情        /voddetail{id}.html
  播放        /vodplay/{id}-{sid}-{nid}.html
  搜索        /vodsearch.html?wd={kw}

播放策略（32 位电视不支持嗅探内核，故一律优先 parse=0 直连）：
  1. 播放页 var player_data={...} 的 url 用 base64(%xx) 解码；
  2. 解出来本身就是 m3u8/mp4 → 直接 parse=0；
  3. 解出来是腾讯视频网页(v.qq.com) → 用腾讯官方 getinfo API 解析出
     官方 CDN 直链（实测 13MB/s，远快于站点中转的 314KB/s），parse=0；
  4. 解出来是芒果网页(mgtv.com) → tk2 签名走三步 API 解析出 m3u8，parse=0；
  5. 解出来是爱奇艺/优酷网页 → 这两家要用私有签名（爱奇艺 vf=cmd5x 是
     asm.js/WASM 编译体，纯 Python 无等价实现；优酷 mtop 强风控），
     改为「同集换线」：用同片同集的其它 m3u8 线路播放，输出 parse=0；
     备选线路按固定优先级 BAOFENG > JISU > FEIFEI > MAOYAN > LZ 取第一条
     可用（不再现场测速：测的是插件侧网络，会对 LZ 的首片边缘缓存误判）；
  6. 解出来是 co_xxxx（「超清/无广」，短剧专用）→ 站点自建的 LLQ 加密
     播放器，直链要跑 JS（CryptoJS AES）才算得出，纯 HTTP 拿不到。
     把嗅探地址直接指向解析页，省掉一层播放页模板；
  7. 其余仍拿不到直链 → 才退回 parse=1 嗅探。

慢的根因：站点 playerconfig.js 把 qq/mgtv/qiyi 等线路都丢给
https://p.qqys01.com/?url= 中转站解析，那个中转只有 ~314KB/s。
插件自己解析官方直链即可绕开它，且不依赖嗅探内核（32 位电视可用）。

直连 header 必须是 JSON 字符串，且 Referer 要与媒体来源匹配：
腾讯官方 CDN 用 https://v.qq.com/，其他用媒体地址自身域名。
"""

import base64
import json
import os
import re
import ssl
import sys
import time
import uuid
from urllib import parse, request

__version__ = "1.0"

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def init(self, extend=""):
            pass

        def getDc(self):
            return {}


class Spider(_BaseSpider):
    HOSTS = ["https://www.qqys01.com", "https://qqys01.com"]
    HOST = HOSTS[0]
    siteKey = "qqys01"
    siteName = "千千影视"
    UA = ("Mozilla/5.0 (Linux; Android 13; V2443A) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36")
    CLASSES = [
        ("1", "电影"), ("2", "连续剧"), ("3", "综艺"),
        ("4", "动漫"), ("45", "短剧"),
    ]

    def __init__(self):
        self._active = None
        self._extra_host = ""
        try:
            self._ctx = ssl._create_unverified_context()
        except Exception:
            self._ctx = None

    def init(self, extend=""):
        try:
            super(Spider, self).init(extend)
        except Exception:
            pass
        ext = (extend or "").strip()
        if ext.startswith("http"):
            self._extra_host = ext.rstrip("/")
        return None

    # ------------------------------------------------------------------ 网络
    def _headers(self, referer=None):
        return {
            "User-Agent": self.UA,
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept-Encoding": "identity",
            "Referer": referer or ((self._active or self.HOST) + "/"),
        }

    def _hosts(self):
        hs = []
        if self._extra_host:
            hs.append(self._extra_host)
        if self._active:
            hs.append(self._active)
        for h in self.HOSTS:
            if h not in hs:
                hs.append(h)
        return hs

    def _get(self, path, referer=None, timeout=10):
        if path.startswith("http"):
            targets = [(None, path)]
        else:
            targets = [(h, h + path) for h in self._hosts()]
        last = None
        for host, url in targets:
            try:
                req = request.Request(url, headers=self._headers(referer))
                resp = request.urlopen(req, timeout=timeout, context=self._ctx)
                raw = resp.read()
                txt = raw.decode("utf-8", "replace")
                if txt.strip():
                    if host:
                        self._active = host
                    return txt
                last = Exception("empty body: %s" % url)
            except Exception as e:
                last = e
        raise last if last else Exception("request failed")

    # ------------------------------------------------------------------ 工具
    @staticmethod
    def _clean(s):
        s = re.sub(r"<[^>]+>", "", s or "")
        s = (s.replace("&nbsp;", " ").replace("&amp;", "&")
              .replace("&quot;", '"').replace("&#39;", "'")
              .replace("&lt;", "<").replace("&gt;", ">"))
        return re.sub(r"\s+", " ", s).strip()

    def _abs(self, u):
        u = (u or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("/"):
            return (self._active or self.HOST) + u
        return u

    def _first(self, pat, html, default=""):
        m = re.search(pat, html, re.S)
        if not m:
            return default
        return self._clean(m.group(1)) if m.groups() else self._clean(m.group(0))

    @staticmethod
    def _is_media(u):
        if not u:
            return False
        if "m3u8" in u.lower():
            return True
        return bool(re.search(r"\.(mp4|flv|mkv|ts|avi|m4v)(\?|#|$)", u, re.I))

    def _decrypt(self, u):
        """播放页 player_data.url：base64(%xx 编码直链)，容错多次编码。"""
        s = (u or "").strip()
        if not s:
            return ""
        for _ in range(4):
            changed = False
            if "%" in s:
                n = parse.unquote(s)
                if n != s:
                    s, changed = n, True
            if not changed and re.match(r"^[A-Za-z0-9+/=]{16,}$", s):
                try:
                    n = base64.b64decode(s + "=" * (-len(s) % 4)).decode("utf-8", "ignore")
                    if n:
                        s, changed = n, True
                except Exception:
                    pass
            if not changed:
                break
        return s.strip()

    # ------------------------------------------------------------------ 列表
    def _parse_items(self, html):
        marks = list(re.finditer(r'href="(/voddetail(\d+)\.html)"', html))
        out, seen = [], set()
        for i, m in enumerate(marks):
            pos, href, vid = m.start(), m.group(1), m.group(2)
            if vid in seen:
                continue
            end = marks[i + 1].start() if i + 1 < len(marks) else min(len(html), pos + 1600)
            chunk = html[pos:end]
            name = self._first(r'<a[^>]+title="([^"]+)"', chunk)
            if not name:
                name = self._first(r"module-poster-item-title[^>]*>(.*?)<", chunk)
            note = self._first(r"module-item-note[^>]*>(.*?)<", chunk)
            pic = ""
            mp = re.search(r'data-original="([^"]+)"', chunk)
            if mp:
                pic = mp.group(1)
            else:
                mp = re.search(r'/upload/[^"\']+?\.(?:jpg|jpeg|png|webp)', chunk)
                if mp:
                    pic = mp.group(0)
            if not name:
                continue
            seen.add(vid)
            out.append({
                "vod_id": href,
                "vod_name": name,
                "vod_pic": self._abs(pic),
                "vod_remarks": note,
            })
        return out

    # ------------------------------------------------------------------ 入口
    def homeContent(self, filter=False):
        classes = [{"type_id": t, "type_name": n} for t, n in self.CLASSES]
        videos = []
        try:
            videos = self._parse_items(self._get("/"))
        except Exception:
            pass
        return {"class": classes, "filters": {}, "list": videos}

    def homeVideoContent(self):
        try:
            return {"list": self._parse_items(self._get("/"))}
        except Exception:
            return {"list": []}

    def _category_path(self, tid, pg):
        if tid in ("new", "hot"):
            return "/label/%s.html" % tid
        if str(pg) in ("1", "", None):
            return "/vodtype/%s.html" % tid
        return "/vodshow/%s-----------%s---.html" % (tid, pg)

    def categoryContent(self, tid, pg, filter=False, ext=""):
        pg = str(pg or "1")
        paths = [self._category_path(tid, pg)]
        if pg != "1":
            paths += [
                "/vodshow/%s-----------%s.html" % (tid, pg),
                "/vodtype/%s-%s.html" % (tid, pg),
                "/vodtype/%s/%s.html" % (tid, pg),
            ]
        videos = []
        for p in paths:
            try:
                videos = self._parse_items(self._get(p))
            except Exception:
                videos = []
            if videos:
                break
        return {
            "page": int(pg) if pg.isdigit() else 1,
            "pagecount": 9999,
            "limit": len(videos) or 90,
            "total": len(videos),
            "list": videos,
        }

    def searchContent(self, key, quick=False, pg="1"):
        q = parse.quote(key or "")
        paths = [
            "/vodsearch.html?wd=%s&page=%s" % (q, pg),
            "/vodsearch/%s----------%s---.html" % (q, pg),
            "/vodsearch.html?wd=%s" % q,
        ]
        videos = []
        for p in paths:
            try:
                videos = self._parse_items(self._get(p))
            except Exception:
                videos = []
            if videos:
                break
        return {"page": int(pg) if str(pg).isdigit() else 1, "list": videos}

    # ------------------------------------------------------------------ 详情
    # 站点这两条线路解出来的是官方网页（要私有签名才算得出直链），插件会改播
    # 同片同集的其它线路。在名称上直接标出来，避免点「优酷」却播了别家。
    _LINE_NOTE = (
        ("优酷", "(转BF/JS)"), ("爱奇艺", "(转BF/JS)"), ("奇异", "(转BF/JS)"),
    )

    @classmethod
    def _label_note(cls, label):
        for key, note in cls._LINE_NOTE:
            if key in label:
                return label + note
        return label

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        path = vid if str(vid).startswith("/") else "/voddetail%s.html" % vid
        html = self._get(path)

        name = self._first(r"<h1[^>]*>(.*?)</h1>", html)
        pic = ""
        mp = re.search(r'module-info-pic.*?data-original="([^"]+)"', html, re.S)
        if not mp:
            mp = re.search(r'data-original="([^"]+\.(?:jpg|jpeg|png|webp))"', html)
        if mp:
            pic = self._abs(mp.group(1))

        desc = ""
        md = re.search(r'<meta name="description" content="([^"]*)"', html)
        if md:
            desc = self._clean(md.group(1))
            desc = re.sub(r"^.*?剧情[:：]", "", desc).strip()
        if not desc:
            desc = self._first(r'class="[^"]*vod-content[^"]*"[^>]*>(.*?)</div>', html)

        tags = [self._clean(x) for x in re.findall(
            r'module-info-tag-link[^>]*>\s*<a[^>]*>(.*?)</a>', html, re.S)]
        year = tags[0] if tags else ""
        area = tags[1] if len(tags) > 1 else ""

        # 播放列表：tab 标签与播放列表块按「出现顺序」一一对应，
        # 不能按 sid-1 取标签（站点 tab 顺序与 sid 顺序不一致，会错位：
        # 例如「腾讯」其实是 sid=5，sid=1 是「LZ线路」）。
        labels = [self._clean(x) for x in re.findall(
            r'data-dropdown-value="([^"]+)"', html)]
        blocks = re.split(r'class="module-play-list-content[^"]*"', html)[1:]
        sid_by_order = []  # 按 tab 顺序的真实 sid
        for b in blocks:
            mb = re.search(r'/vodplay/(\d+)-(\d+)-\d+\.html', b)
            sid_by_order.append(int(mb.group(2)) if mb else None)

        groups = {}
        for m in re.finditer(
                r'<a[^>]+class="[^"]*module-play-list-link[^"]*"[^>]*href="(/vodplay/(\d+)-(\d+)-(\d+)\.html)"[^>]*>(.*?)</a>',
                html, re.S):
            url, _vid, sid, nid, inner = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
            ep = self._first(r"<span>(.*?)</span>", inner) or self._clean(inner) or ("第%s集" % nid)
            groups.setdefault(int(sid), []).append((int(nid), ep, url))

        # 按 tab 顺序（即官方线路排序）输出；未匹配到的 sid 追加在后
        ordered = []
        for i, sid in enumerate(sid_by_order):
            if sid and sid in groups and sid not in ordered:
                ordered.append((sid, labels[i] if i < len(labels) and labels[i] else ("线路%d" % sid)))
        for sid in sorted(groups):
            if sid not in [s for s, _ in ordered]:
                ordered.append((sid, "线路%d" % sid))

        froms, urls = [], []
        for sid, label in ordered:
            froms.append(self._label_note(label))
            eps = sorted(groups[sid], key=lambda x: x[0])
            urls.append("#".join("%s$%s" % (ep, self._abs(u)) for _n, ep, u in eps))

        vod = {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "vod_year": year,
            "vod_area": area,
            "vod_remarks": "",
            "vod_content": desc,
            "vod_play_from": "$$$".join(froms),
            "vod_play_url": "$$$".join(urls),
        }
        return {"list": [vod]}

    # ------------------------------------------------------------------ 播放
    def _player_data(self, html):
        m = re.search(r"var\s+player_data\s*=\s*(\{.*?\})\s*</script>", html, re.S)
        if not m:
            return {}
        try:
            return json.loads(m.group(1))
        except Exception:
            return {}

    @staticmethod
    def _media_referer(u):
        """从媒体地址取其站点根作为 Referer：CDN 只认自己域名，
        带播放页域名会被判定盗链并限速。"""
        try:
            p = parse.urlsplit(u)
            if p.scheme and p.netloc:
                return "%s://%s/" % (p.scheme, p.netloc)
        except Exception:
            pass
        return ""

    @staticmethod
    def _json_header(referer, ua):
        """header 必须是 JSON 字符串（框架规范），不能是 dict——
        dict 不会被解析，UA/Referer 全部失效。"""
        h = {"User-Agent": ua}
        if referer:
            h["Referer"] = referer
        return json.dumps(h, ensure_ascii=False)

    @staticmethod
    def _direct_result(u, ua):
        """直连：Referer 用媒体域名，header 用 JSON 字符串。"""
        return {
            "parse": 0, "playUrl": "", "url": u,
            "header": Spider._json_header(Spider._media_referer(u), ua),
        }

    # 是否允许在拿不到直链时回退嗅探（parse=1）。32 位电视不支持嗅探内核，
    # 可设为 False；此时拿不到直链的线路返回空 url，不会卡在嗅探上。
    ALLOW_SNIFF = True

    # 爱奇艺/优酷等「需私有签名」的线路解不出直链时，是否自动换成同集的
    # 其它 m3u8 线路播放（同片同集，内容一致）。False 则只回退嗅探。
    ALT_LINE_FALLBACK = True

    # ---- 腾讯官方 API：把 v.qq.com 视频页解析为官方 CDN 直链 ----
    def _tx_vid(self, url):
        """从腾讯视频页地址里提取 vid。
        形如 /x/cover/xxx/n4103er4ig4.html、/x/cover/n4103er4ig4.html、
        ?vid=xxx、/iframe/player.html?vid=xxx 等。"""
        if not url:
            return ""
        m = re.search(r"[?&]vid=([a-zA-Z0-9]+)", url)
        if m:
            return m.group(1)
        order = [
            r"/x/cover/[^/]+/([a-zA-Z0-9]{9,})\.html",
            r"/x/cover/([a-zA-Z0-9]{9,})\.html",
            r"/([a-zA-Z0-9]{11})\.html",
        ]
        for pat in order:
            mm = re.search(pat, url)
            if mm:
                return mm.group(1)
        return ""

    def _tencent_direct(self, page_url, defn="shd"):
        """调用腾讯官方 getinfo 接口，返回带 vkey 的 mp4/m3u8 直链。
        走官方 CDN，速度远快于站点 p.qqys01.com 中转；且无需嗅探内核。"""
        vid = self._tx_vid(page_url)
        if not vid:
            return ""
        api = ("https://vv.video.qq.com/getinfo?vids=%s"
               "&platform=101001&charge=0&otype=json&defn=%s" % (vid, defn))
        try:
            txt = self._get(api, referer="https://v.qq.com/", timeout=12)
            txt = re.sub(r"^QZOutputJson\s*=|;$", "", txt.strip())
            j = json.loads(txt)
            if int(j.get("em", 0)) != 0:
                return ""
            vl = j.get("vl") or {}
            vis = vl.get("vi") or []
            if not vis:
                return ""
            vi = vis[0]
            fn = vi.get("fn") or ""
            fvkey = vi.get("fvkey") or ""
            if not (fn and fvkey):
                return ""
            ui = ((vi.get("ul") or {}).get("ui") or [])
            hosts = [str(x.get("url")) for x in ui if x.get("url")]
            for host in hosts:
                if host.startswith("//"):
                    host = "https:" + host
                return "%s%s?vkey=%s" % (host, fn, fvkey)
        except Exception:
            pass
        # shd 失败再试默认清晰度
        if defn != "hd":
            return self._tencent_direct(page_url, "hd")
        return ""

    @staticmethod
    def _tencent_result(u):
        """腾讯官方 CDN 直连：Referer 用 v.qq.com（官方播放器来源）。"""
        return {
            "parse": 0, "playUrl": "", "url": u,
            "header": Spider._json_header("https://v.qq.com/", Spider.UA),
        }

    # ---- 芒果 TV 官方 API：三步解析出 m3u8（无需嗅探内核）----
    # 关键：DID 必须每次随机（uuid4）。写死一个固定 DID 会被芒果判定为异常设备，
    # 所有 CDN 节点统一限速到 ~100KB/s（实测 102KB/s 卡死）；换随机 DID 后同一部片
    # 同一节点可跑到 6~30MB/s。tk2 签名与 DID 绑定，故实例内固定、进程内复用。
    _MG_DID = ""
    # 关键：芒果按 UA 分配 CDN 节点。手机 UA 会被分到 sluicetx（实测仅 ~110KB/s，
    # 必然卡）；桌面 UA 分到 aliyun/hwyunott/cmobile-v6（实测 6~30MB/s）。
    # 故芒果整条链路（API + 播放 header）统一用桌面 UA，不跟随全局手机 UA。
    _MG_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/95.0.4638.54 Safari/537.36")

    def _mg_did(self):
        """随机设备 ID（懒生成一次，实例内复用，保证 tk2 与 DID 一致）。"""
        if not self._MG_DID:
            self._MG_DID = str(uuid.uuid4())
        return self._MG_DID

    def _mg_tk2(self):
        """芒果 tk2 签名：base64(did|pno|ver|clit) 后替换字符并反转。"""
        s = "did=%s|pno=1030|ver=0.3.0301|clit=%d" % (self._mg_did(), int(time.time()))
        b = base64.b64encode(s.encode()).decode()
        b = b.replace("+", "_").replace("/", "~").replace("=", "-")
        return b[::-1]

    def _mg_json(self, url):
        req = request.Request(url, headers={
            "User-Agent": self._MG_UA, "Referer": "https://www.mgtv.com/"})
        raw = request.urlopen(req, timeout=12, context=self._ctx).read()
        return json.loads(raw.decode("utf-8", "replace"))

    def _mgtv_direct(self, page_url):
        """芒果三步：player/video 拿 pm2 → getSource 拿流 → /atcl 拿真 m3u8。"""
        m = re.search(r"/b/(\d+)/(\d+)\.html", page_url) or re.search(r"video_id=(\d+)", page_url)
        if not m:
            return ""
        vid = m.group(2) if m.lastindex and m.lastindex >= 2 else m.group(1)
        did = self._mg_did()
        try:
            p1 = {"did": did, "suuid": str(uuid.uuid4()), "cxid": "", "tk2": self._mg_tk2(),
                  "type": "pch5", "video_id": vid, "_support": "10000000",
                  "auth_mode": "1", "src": "", "abroad": ""}
            r1 = self._mg_json("https://pcweb.api.mgtv.com/player/video?" + parse.urlencode(p1))
            pm2 = ((r1.get("data") or {}).get("atc") or {}).get("pm2") or ""
            if not pm2:
                return ""
            p2 = {"_support": "10000000", "tk2": self._mg_tk2(), "pm2": pm2,
                  "video_id": vid, "type": "pch5", "auth_mode": "1", "src": "", "abroad": ""}
            r2 = self._mg_json("https://pcweb.api.mgtv.com/player/getSource?" + parse.urlencode(p2))
            d = r2.get("data") or {}
            streams = [x for x in (d.get("stream") or []) if x.get("url")]
            if not streams:
                return ""
            best = max(streams, key=lambda x: int(x.get("def") or 0))
            doms = [d for d in (d.get("stream_domain") or []) if d]
            if not doms:
                return ""
            # 就用第一个域名：DID 随机后各节点都快（实测 6~30MB/s），
            # 不必再做多域名探测（那会多花好几秒起播时间）。
            for dom in doms[:2]:
                try:
                    atcl = dom.rstrip("/") + best["url"]
                    info = self._mg_json(atcl).get("info") or ""
                    if self._is_media(info):
                        return info
                except Exception:
                    continue
            return ""
        except Exception:
            return ""

    @staticmethod
    def _mgtv_result(u):
        """芒果官方 CDN 直连：Referer 用 mgtv.com，UA 用桌面 UA（节点是按 UA 分的）。"""
        return {
            "parse": 0, "playUrl": "", "url": u,
            "header": Spider._json_header("https://www.mgtv.com/", Spider._MG_UA),
        }

    # ---- 爱奇艺/优酷等「需签名站」的同集换线兜底 ----
    # 这两家的播放地址都要站点私有签名：爱奇艺 vf 由 cmd5x 计算，而 cmd5x 是
    # asm.js/WASM 编译产物（约 60KB，无 Python 等价实现）；优酷 mtop 要 utid 且
    # 有强风控。电视端没有 JS 引擎，插件里也跑不了 JS，故走「同集换线」：
    # 用同一影片同一集的其它 m3u8 线路播放，内容完全一致，且能直连。
    _SIGNED_SITE = ("iqiyi.com", "youku.com")

    # 三方 m3u8 源的固定优先级（数字越小越优先）。这里刻意不再「播放时测速挑
    # 最快」——测速跑在插件所在网络，量不到电视那一侧到 CDN 的真实路径，而且
    # lzcdn27 的首片常命中边缘缓存（一测 400KB/s+），持续拉流却掉到 30KB/s 甚至
    # 0，导致测速反而把最不稳定的源选成「最快」。改用真实设备验证过的稳定顺序：
    #   BAOFENG(实测整集 178KB/s 稳定) > JISU > FEIFEI > MAOYAN > LZ(常掉速)
    _LINE_PRIOR = (
        ("baofeng", 1), ("fengbao", 1), ("bfzy", 1),
        ("jisu", 2),
        ("feifei", 3), ("ffzy", 3),
        ("maoyan", 4),
        ("lzcdn", 9),
    )

    @classmethod
    def _line_rank(cls, media_url):
        """按媒体域名给线路排序权重，未知域名排在中游。"""
        host = (parse.urlparse(media_url).netloc or "").lower()
        for key, rank in cls._LINE_PRIOR:
            if key in host:
                return rank
        return 5

    def _media_ok(self, m3u8, timeout=6):
        """轻量校验：能取到 m3u8 且至少有一个分片，才算这条线可用。
        首次 TLS 握手偶尔慢到 4s 以上，失败重试一次，避免把好线路误判为不可用。"""
        host = parse.urlparse(m3u8).netloc
        body = None
        for _ in range(2):
            try:
                body = self._get(m3u8, referer="https://%s/" % host, timeout=timeout)
                break
            except Exception:
                body = None
        if not body or "#EXTM3U" not in body:
            return False
        for ln in body.splitlines():
            ln = ln.strip()
            if ln and not ln.startswith("#"):
                return True
        # master playlist：跟一层再确认
        mm = re.search(r"https?://[^\s#'\"]+\.m3u8[^\s#'\"]*", body)
        if mm:
            try:
                body2 = self._get(mm.group(0), referer="https://%s/" % host, timeout=timeout)
                return "#EXTM3U" in body2 and any(
                    l.strip() and not l.strip().startswith("#") for l in body2.splitlines())
            except Exception:
                return False
        return False

    # 同一部剧选定的备用线路（vid -> sid），复用可省掉每集重复测速
    _ALT_CHOICE = {}

    def _alt_resolve(self, u):
        """解析一个 /vodplay 页，返回 (类型, 目标地址, sid)；失败返回 None。"""
        mm = re.search(r"/vodplay/\d+-(\d+)-\d+\.html", u)
        sid = int(mm.group(1)) if mm else 0
        try:
            h2 = self._get(u)
            t = self._decrypt(str(self._player_data(h2).get("url", "")))
        except Exception:
            return None
        if "v.qq.com" in t:
            return ("qq", t, sid)
        if "mgtv.com" in t:
            return ("mgtv", t, sid)
        if self._is_media(t):
            return ("media", t, sid)
        return None

    def _alt_direct(self, page_url, html=""):
        """把 /vodplay/{vid}-{sid}-{nid}.html 换成同一集在别的线路上的地址，
        实测吞吐后返回最快那条的播放结果；全失败返回 None。"""
        m = re.search(r"/vodplay/(\d+)-(\d+)-(\d+)\.html", page_url)
        if not m:
            return None
        vid, sid, nid = m.group(1), int(m.group(2)), int(m.group(3))
        host = self._active or self.HOST

        def line_url(s):
            return "%s/vodplay/%s-%d-%d.html" % (host, vid, s, nid)

        def wrap(res):
            """把解析结果转成 playerContent 的返回结构。"""
            kind, t, s2 = res
            if kind == "qq":
                d = self._tencent_direct(t)
                if d:
                    self._ALT_CHOICE[vid] = s2
                    return self._tencent_result(d)
            elif kind == "mgtv":
                d = self._mgtv_direct(t)
                if d:
                    self._ALT_CHOICE[vid] = s2
                    return self._mgtv_result(d)
            elif kind == "media":
                if self._line_rank(t) < 9:
                    self._ALT_CHOICE[vid] = s2
                return self._direct_result(t, self.UA)
            return None

        # 1) 这部剧上次选中的线路先直接试（绝大多数情况下命中，省掉重新选线）
        pref = self._ALT_CHOICE.get(vid)
        if pref and pref != sid:
            res = self._alt_resolve(line_url(pref))
            # 缓存里若是 LZ 这类不稳定源，不再沿用，重新按优先级挑
            if res and not (res[0] == "media" and self._line_rank(res[1]) >= 9):
                r = wrap(res)
                if r:
                    return r
            self._ALT_CHOICE.pop(vid, None)

        # 2) 收集同一集的其它线路
        cands = []
        try:
            lk = str(self._player_data(html).get("link") or "") if html else ""
            mm2 = re.search(r"/vodplay/(\d+)-(\d+)-\d+\.html", lk)
            if mm2 and int(mm2.group(2)) != sid:
                cands.append("%s/vodplay/%s-%s-%d.html" % (host, mm2.group(1), mm2.group(2), nid))
        except Exception:
            pass
        try:
            det = self._get("%s/voddetail%s.html" % (host, vid))
            for mm in re.finditer(r"/vodplay/%s-(\d+)-(\d+)\.html" % vid, det):
                s2, n2 = int(mm.group(1)), int(mm.group(2))
                if s2 == sid or n2 != nid:
                    continue
                u = "%s/vodplay/%s-%d-%d.html" % (host, vid, s2, n2)
                if u not in cands:
                    cands.append(u)
        except Exception:
            pass
        cands = [u for u in cands if u != page_url][:7]
        if not cands:
            return None

        # 3) 并行解析所有候选（串行每条约 0.8s，7 条要 5s+，起播等太久）。
        #    按「先到先用」处理：一旦拿到优先级最高的 BAOFENG 源就不再等剩下的，
        #    个别线路页面卡住也就不会把起播拖到 10 秒。
        results = []
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            ex = ThreadPoolExecutor(max_workers=len(cands))
            futs = [ex.submit(self._alt_resolve, u) for u in cands]
            try:
                for f in as_completed(futs, timeout=7):
                    try:
                        r = f.result()
                    except Exception:
                        r = None
                    if not r:
                        continue
                    results.append(r)
                    if r[0] in ("qq", "mgtv") or (r[0] == "media" and self._line_rank(r[1]) <= 1):
                        break
            except Exception:
                pass
            ex.shutdown(wait=False)
        except Exception:
            for u in cands:
                r = self._alt_resolve(u)
                if r:
                    results.append(r)
        if not results:
            return None

        # 4) 腾讯 / 芒果官方源最快，有就直接用
        for kind, t, _s in results:
            if kind in ("qq", "mgtv"):
                r = wrap((kind, t, _s))
                if r:
                    print("干干影视: 该线路需签名解析，已改用同集官方源")
                    return r

        # 5) 其余 m3u8 线路按固定优先级取第一条可用的（不再现场测速，见
        #    _LINE_PRIOR 注释）。lzcdn27 排在最后，只有其它线路都不可用时才用它。
        medias = [(t, s2) for k, t, s2 in results if k == "media"]
        if not medias:
            return None
        seen, ordered = set(), []
        for t, s2 in sorted(medias, key=lambda x: self._line_rank(x[0])):
            if t in seen:
                continue
            seen.add(t)
            ordered.append((t, s2))
        for t, s2 in ordered[:3]:
            if not self._media_ok(t):
                continue
            self._ALT_CHOICE[vid] = s2
            print("干干影视: 该线路需签名解析，已改用同集线路 %d（%s）"
                  % (s2, parse.urlparse(t).netloc))
            return self._direct_result(t, self.UA)
        return None

    def playerContent(self, flag, id, vipFlags=None):
        url = id if str(id).startswith("http") else (self._active or self.HOST) + str(id)
        sniff_header = self._json_header(url, self.UA)

        def sniff(u=url, hdr=None):
            return {"parse": 1, "playUrl": "", "url": u,
                    "header": hdr if hdr is not None else self._json_header(u, self.UA)}

        try:
            html = self._get(url)
        except Exception:
            return sniff() if self.ALLOW_SNIFF else {"parse": 0, "playUrl": "", "url": "", "header": sniff_header}

        data = self._player_data(html)
        target = self._decrypt(str(data.get("url", "")))

        # 1) 解出来本身就是媒体直链（如 lzm3u8 线路）
        if self._is_media(target):
            return self._direct_result(target, self.UA)

        # 2) 腾讯网页 → 官方 API 换直链（关键：绕开站点慢中转，且不靠嗅探）
        if "v.qq.com" in target or self._tx_vid(target):
            direct = self._tencent_direct(target)
            if direct:
                return self._tencent_result(direct)
            return sniff(target) if self.ALLOW_SNIFF else {"parse": 0, "playUrl": "", "url": "", "header": sniff_header}

        # 2b) 芒果网页 → 官方 API 三步解析出 m3u8（不靠嗅探，32 位电视可播）
        if "mgtv.com" in target:
            direct = self._mgtv_direct(target)
            if direct:
                return self._mgtv_result(direct)
            return sniff(target) if self.ALLOW_SNIFF else {"parse": 0, "playUrl": "", "url": "", "header": sniff_header}

        # 2c) 爱奇艺 / 优酷：播放地址要专用签名（爱奇艺 vf=cmd5x 是 asm.js/WASM 编译体，
        #     优酷 mtop 需 utid 且强风控），纯 Python 无法复现、电视也没有 JS 引擎。
        #     故改用「同集换线」兜底：拿同一影片同一集的其它 m3u8 线路直连播放。
        if any(k in target for k in self._SIGNED_SITE):
            alt = self._alt_direct(url, html) if self.ALT_LINE_FALLBACK else None
            if alt:
                return alt
            return sniff(target) if self.ALLOW_SNIFF else {"parse": 0, "playUrl": "", "url": "", "header": sniff_header}

        # 2d) co 线路（「超清/无广」，短剧专用）：player_data.url 解出来是
        #     co_xxxxxxxx 这种内容 ID，不是地址。站点在 playerconfig.js 里把它
        #     交给 https://p.qqys01.com/?url= 的 LLQ 加密播放器（CryptoJS AES
        #     解 KEYS 才出直链，纯 HTTP 复现不了）。
        #     这里把嗅探地址直接指向那个解析页：少加载一层带广告的播放页模板，
        #     起播快 2~4 秒；解析页里 hls.js 拉 m3u8 时嗅探能正常抓到。
        if target.startswith("co_"):
            return {
                "parse": 1, "playUrl": "",
                "url": "https://p.qqys01.com/?url=" + parse.quote(target, safe=""),
                "header": self._json_header("https://p.qqys01.com/", self.UA),
            }

        # 3) 其他中间页：尝试从页面里直接抠 m3u8
        if target.startswith("http"):
            try:
                page2 = self._get(target, referer=url)
                mm = re.search(r'https?://[^\s"\'<>]+?\.m3u8[^\s"\'<>]*', page2)
                if mm:
                    return self._direct_result(mm.group(0), self.UA)
            except Exception:
                pass

        # 4) 实在拿不到才回退嗅探
        if self.ALLOW_SNIFF:
            return sniff(target if target.startswith("http") else url)
        return {"parse": 0, "playUrl": "", "url": "", "header": sniff_header}


# ---------------------------------------------------------------------- 自测
def _selftest():
    here = os.path.dirname(os.path.abspath(__file__))
    s = Spider()

    files = {}

    def fake_get(path, referer=None, timeout=10):
        for key, fn in (("vodplay", "play30.html"), ("voddetail", "detail30.html"),
                        ("vodtype", "type1.html"), ("/", "home.html")):
            if key in path:
                fp = os.path.join(here, fn)
                if os.path.exists(fp):
                    return open(fp, encoding="utf-8", errors="replace").read()
        raise Exception("no local fixture for %s" % path)

    s._get = fake_get
    home = s.homeContent(False)
    print("home classes=%d list=%d" % (len(home["class"]), len(home["list"])))
    print("  first:", home["list"][0] if home["list"] else None)
    cat = s.categoryContent("1", "1")
    print("category list=%d" % len(cat["list"]))
    print("  first:", cat["list"][0] if cat["list"] else None)
    det = s.detailContent(["/voddetail30.html"])["list"][0]
    print("detail name=%s year=%s area=%s pic=%s" % (det["vod_name"], det["vod_year"], det["vod_area"], det["vod_pic"][:60]))
    print("  from=", det["vod_play_from"])
    print("  first ep:", det["vod_play_url"].split("#")[0])
    print("  content:", det["vod_content"][:60])
    play = s.playerContent("", "/vodplay/30-1-1.html", None)
    print("play parse=%s" % play["parse"])
    print("play url=", play["url"])
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())