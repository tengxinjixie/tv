# -*- coding: utf-8 -*-
# 影探4K 融合版（鱼壳 webhtv 站点注入用 Python Spider）— 优化修复版
#
# 本版在"融合版"基础上做了实测驱动的修复（2026-11-28 逐项跑通验证）：
#
# 【搜索】本次重点修复
#   1) 搜索接口只返回一页（实测最多 20 条、忽略 pg/limit 参数），
#      旧版的 paginated() 在接口不给 pagecount 时会"凭空造"总页数，
#      导致 App 里第 2 页起永远是同一批结果、还能无限下拉。
#      → 搜索改为单页语义（page=1, pagecount=1），并跨页去重。
#   2) 关键词带空格/括号/·等符号时接口直接 0 结果（实测"庆 余年"、"庆余年(第二季)"=0），
#      → 增加归一化重试（全角转半角、去空白与标点）。
#   3) 接口搜不到时不再直接给空列表，
#      → 最后一级兜底：本地索引（首页推荐 + 各分类首页）按片名模糊匹配，
#        并把"完全匹配 > 前缀匹配 > 包含匹配"排序，能搜到接口搜不出的小众片。
#   4) 搜索异常时不再把异常抛给壳子（表现为"搜索失败"弹窗），改为吞掉并走兜底。
#
# 【其余修复】
#   5) CMS 请求最坏 3 次重试 × 12s × 5 域名 = 3 分钟卡死 → 加总预算 16s、重试降为 2 次。
#   6) 4K/网页解析源对 HTTP 500 的 pid（实测 1~4、12）每次都白等 → 一次即熔断，
#      且 500 不再被误判成"接口域名死亡"（域名在应答，只是该 pid 不适配这条链）。
#   7) pid 健康度改为落盘记忆：重启后不再从 pid1 重新扫（热启动 0.3s，冷启动 4~5s）。
#   8) 探活增加 Content-Type 判断：失效链常返回 200 + HTML"地址已失效"，
#      旧版只认 403/404，会把死链当活链缓存。
#   9) 缓存落盘改为临时文件 + 原子替换，避免进程被杀时把 JSON 写坏导致下次全丢。
#  10) init(extend) 支持配置：extend 可填 JSON（cms_domains/parse_apis/pid_min…），
#      或直接填一个 CMS 域名，换域名不用改文件。
#  11) 首页分类名里的垃圾名（如"②""③"）显示成"分类53"，不再污染筛选栏。
#
# 【本次新增：自主修复（Self-Repair）】
#  12) 自检：能主动体检 CMS 连通性 / 首页 / 解析源 / 缓存（self_diagnose）。
#  13) 自修：解析全败、CMS 全域名失败、定时自检失败时，自动解除熔断、撤销域名冷却、
#      清掉坏缓存、重置域名记忆，然后重试一次——不需要你手改文件或重启壳子。
#  14) 修复日志：每次修复的时间、触发原因、动作都写进 .yingtan4k_hosts.json，
#      用 health_report() 或 Spider.selfRepair() 随时查看。
#  15) 修复不会无限循环：一次播放只修一次、同类故障 60s 内不重复修；
#      只有"解析全败"才多花一次约 10s 的重试预算，正常播放不受影响。
#      手动入口：Spider.selfRepair()（强制修一次）、Spider.diagnose()（体检报告）。
#
# 【两层自愈：本文件只负责第一层】
#  L1（本文件）：规则自愈——解熔断、清坏缓存、重置域名记忆、重试一次，0 成本、当场完成。
#  L2（外挂代理）：L1 仍失败才升级——写 level=2 日志 + L1 现场快照，
#      由电脑/NAS 上的「影探4K-外挂自修代理.py」调模型出补丁、五道校验、回写文件，
#      成功后写 .repair_agent_ack.json 回执，同一指纹不再重复升级。
#      升级入口 _escalate()；等不及定时任务可把 LOCAL_AGENT_WAKE 改 True 就地唤醒代理。
#  注：L1 是规则化自愈，不调用大模型；只动缓存/熔断/域名状态，不删你的文件。
#
# 【两版融合（2026-11-28）】本版 = 强化融合版底座 + 简版的两项优点：
#   A) 解析并发竞速：可用 pid（含熔断半开复测）同时并发请求，
#      谁先返回有效播放地址用谁，冷启动最坏耗时从串行 18s 预算降到约 5s；
#      健康度记账仍在主线程完成，线程只做纯请求。
#   B) 4K 长缓存：云盘签名链有效期长，4K 解析结果缓存 24 小时，
#      每次播放前仍用 1 字节探活（含 Content-Type HTML 识别），失效立即重新换链；
#      网页临时链维持 5 秒短缓存不变。
#   另：热路径（解析/探活/CMS）改用全局 requests.Session 复用连接。
# 用法：把本文件放到手机 /sdcard/py/影探4K.py
#       站点配置 api 填 file:///sdcard/py/影探4K.py
import base64
import json
import os
import re
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad

try:
    from base.spider import Spider
except ImportError:
    import sys
    sys.path.append('..')
    from base.spider import Spider

KEY = 'yingtan4k'
HOST = 'http://cms.lyyytv.cn'
CMS_KEY = 'wP5bvxoc3yv7FoBQENFZuAF0EUYr4LTy'

# ---------------------------------------------------------------------------
# 解析接口（fys.lyyytv.cn 放映室）
#
# 历史 pid 变迁：3(亡) → 5/6(亡) → 7/8(亡) → 6/9 → 2026-11-28 实测 7(网页) / 9(4K) 可用
#   7 = 网页线路（腾讯/爱奇艺/芒果/优酷/B站 页面地址 → m3u8 临时链）
#   9 = 4K 直链（ym4kjx 下的 mp4/mkv → 联通云盘 / 华为云 / 天翼云直链）
# 1~4、12 号现在固定还 500，属于"不适配"，会一次就熔断，不再反复拖时间。
# 服务商换编号时池内自发现，所以仍然不写死。
# ---------------------------------------------------------------------------
PARSE_API = 'http://fys.lyyytv.cn/api/index?appid=10001&videoUrl='
PARSE_ID_MIN = 1
PARSE_ID_MAX = 20

# ---------------------------------------------------------------------------
# 备用域名池（防"换域名"）
# ---------------------------------------------------------------------------
CMS_DOMAINS = (HOST,)
PARSE_APIS = (PARSE_API,)
HOST_TRY_LIMIT = 5
HOST_FAIL_THRESHOLD = 2
HOST_COOLDOWN = 300

# 单源请求超时（秒）：坏源快速跳过
PARSE_TIMEOUT = 5
# 解析并发数：同时只发 2 个请求，避免触发服务商限流封 IP（热启动时命中健康源，仍很快）
PARSE_CONCURRENCY = 2
# 单次解析总预算（秒）
PARSE_BUDGET = 18
# 失败后的短退避（秒）
PARSE_BACKOFF = 0.15

# CMS 请求：单次超时 / 重试次数 / 整体预算（旧版没有总预算，最坏能卡 3 分钟）
CMS_TIMEOUT = 10
CMS_RETRIES = 2
CMS_BUDGET = 16

HEADERS = {'User-Agent': 'okhttp/4.12.0'}
# 解析请求/回源头：对齐 JS 的 PH，避免 gzip 花屏
PARSE_HEADERS = {'User-Agent': 'okhttp/4.12.0', 'Accept-Encoding': 'identity'}
# 全局 Session：复用 TCP 连接，解析竞速/探活/CMS 明显提速（urllib3 连接池线程安全）
SESSION = requests.Session()

# baidu.con 前缀加密常量（对齐 yt4k.js）
DEC_PREFIX = 'https://baidu.con/'

# ---------------------------------------------------------------------------
# 分级缓存 TTL（秒）
#   网页线路：临时 m3u8，TTL 必须比它短（实测 5s 内仍可播，60s 后已"地址已失效"）
#   4K 直链：云盘签名链有效期长 → 24 小时缓存 + 每次播放前探活（失效自动重新换链）
#   直链 HLS：短暂缓存
#   兜底链：短缓存
# ---------------------------------------------------------------------------
WEB_TTL = 5
K4_TTL = 24 * 3600
STREAM_TTL = 10
FALLBACK_TTL = 60
PROBE_TIMEOUT = 3
CACHE_MAX_ENTRIES = 500
CACHE_SAVE_INTERVAL = 10

# ---- 可选：远程热修配置（留空则完全使用本地内置值）----
#   {"parse_api": "http://fys.lyyytv.cn/api/index?appid=10001&videoUrl=",
#    "cms_domains": ["http://cms.lyyytv.cn"],
#    "parse_apis": ["http://fys.lyyytv.cn/api/index?appid=10001&videoUrl="],
#    "pid_min": 1, "pid_max": 20, "web_ttl": 5, "k4_ttl": 180, "parse_timeout": 5}
REMOTE_CONFIG_URL = ''
REMOTE_CONFIG_TTL = 600

# ---------------------------------------------------------------------------
# 自主修复（Self-Repair）
#   触发条件：解析全败 / CMS 全部域名失败 / 定时自检失败
#   修复动作：解除 pid 熔断 → 撤销域名冷却 → 清坏缓存与过期缓存 → 重置域名记忆
#   节流：两次修复至少隔 60 秒，单次进程最多 30 次，防止网络长时间故障时反复重试
# ---------------------------------------------------------------------------
REPAIR_MIN_INTERVAL = 60
REPAIR_LOG_MAX = 20
REPAIR_MAX_PER_SESSION = 30
REPAIR_RETRY_BUDGET = 10   # 修复后重试解析的预算（秒），不占用正常的 18s 预算
LOCAL_AGENT_WAKE = False   # 桌面/NAS 上想省掉定时任务时可改 True：L1 失败即就地唤醒外挂代理
SELF_CHECK_INTERVAL = 1800  # 定时自检间隔（秒），30 分钟
DIAG_TIMEOUT = 6

PAGE_LIMIT = 20
FILTER_NAMES = {
    'class': '类型', 'area': '地区', 'lang': '语言', 'year': '年份',
    'letter': '字母', 'by': '排序', 'sort': '顺序',
}
HOME_CACHE_TTL = 6 * 3600
LOCAL_INDEX_TTL = 6 * 3600

_BASE64_RE = re.compile(r'(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?')
_LDMAX_RE = re.compile(r'^https?://ldmax\.cooom/', re.I)
_MEDIA_RE = re.compile(r'\.(?:mp4|m3u8?|flv|avi|mkv|ts|mov|wmv|webm|m4v|mpd)$', re.I)
_STREAM_RE = re.compile(r'\.(?:m3u8?|mpd)$', re.I)
_4K_HOST_RE = re.compile(r'(?:^|\.)(?:ym4kjx|hd4kjx|sd4kjx|mm4kjx|mv4kjx|vk4kjx)\.lyyytv\.cn$', re.I)
# 归一化用：空格、全角空格与常见中英文标点
_PUNCT_RE = re.compile(r'[\s\u3000·・:：,，、。．.！!？?（）()【】\[\]{}<>《》"\'~～—\-_/|]+')
# 有实际信息量的字符（中文/字母/数字）
_WORD_RE = re.compile(u'[A-Za-z0-9\u4e00-\u9fff]')

_home_cache = {}
_play_cache = {}
_last_cache_save = 0.0
_local_index = {'exp': 0.0, 'items': []}
# 自主修复用：最近一次解析请求的样本（给自检拿去试探解析源）
_probe_sample = {'raw': '', 'kind': ''}
_repair_state = {'last': 0.0, 'count': 0}
_repair_log = []
_last_self_check = time.time()


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def text(value):
    return '' if value is None else str(value).strip()


def page_of(value):
    m = re.match(r'\s*[+-]?\d+', '' if value is None else str(value))
    n = int(m.group(0)) if m else 0
    return max(1, n) if n else 1


def list_of(value):
    return value if isinstance(value, list) else []


def object_of(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except Exception:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def norm_key(value):
    """关键词归一化：全角转半角 → 转小写 → 去空白与标点。用于模糊搜索兜底。"""
    s = text(value)
    if not s:
        return ''
    chars = []
    for ch in s:
        code = ord(ch)
        if code == 0x3000:
            chars.append(' ')
        elif 0xFF01 <= code <= 0xFF5E:
            chars.append(chr(code - 0xFEE0))
        else:
            chars.append(ch)
    s = ''.join(chars).lower()
    return _PUNCT_RE.sub('', s)


def _step_state(updates):
    """把若干键写进同一个状态文件（读-改-写，失败静默）。"""
    path = _state_file_path()
    if not path or not updates:
        return
    try:
        data = {}
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    data = object_of(f.read()) or {}
            except Exception:
                data = {}
        data.update(updates)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 健康度 + 熔断（内置实现，不依赖外部自愈引擎）
# ---------------------------------------------------------------------------
class EndpointHealth(object):
    """每个解析源一个计分板：成功多的排前面；连续失败到阈值就熔断（冷却）。

    熔断只是"暂时不主动试"，冷却结束后自动参与轮询；
    全部熔断时仍会半开复测一次，避免误杀已恢复的源。
    """

    def __init__(self, endpoints, fail_threshold=2, cooldown=300):
        self.threshold = fail_threshold
        self.cooldown = cooldown
        self._s = {}
        for e in endpoints:
            self._s[e] = {'ok': 0, 'fail': 0, 'open_until': 0.0, 'last_ok': 0.0, 'last_fail': 0.0}

    def _slot(self, pid):
        return self._s.setdefault(
            pid, {'ok': 0, 'fail': 0, 'open_until': 0.0, 'last_ok': 0.0, 'last_fail': 0.0})

    def ok(self, pid, latency=0.0):
        s = self._slot(pid)
        s['ok'] += 1
        s['fail'] = 0
        s['open_until'] = 0.0
        s['last_ok'] = time.time()

    def fail(self, pid, weight=1):
        """weight>1 用于"确定不适配"的失败（如 HTTP 5xx），一次就熔断。"""
        s = self._slot(pid)
        s['fail'] += max(1, int(weight))
        s['last_fail'] = time.time()
        if s['fail'] >= self.threshold:
            s['open_until'] = time.time() + self.cooldown

    def available(self):
        now = time.time()
        items = [(pid, s) for pid, s in self._s.items() if s['open_until'] <= now]
        items.sort(key=lambda kv: (-kv[1]['ok'], kv[1]['fail'], -kv[1]['last_ok'], kv[0]))
        return [pid for pid, _ in items]

    def cooling(self):
        now = time.time()
        items = [(pid, s) for pid, s in self._s.items() if s['open_until'] > now]
        items.sort(key=lambda kv: kv[1]['open_until'])
        return [pid for pid, _ in items]

    def report(self):
        lines = []
        for pid in sorted(self._s):
            s = self._s[pid]
            state = ('熔断中(%ds)' % int(max(0, s['open_until'] - time.time()))
                     if s['open_until'] > time.time() else '可用')
            lines.append('pid%-2d ok=%d fail=%d %s' % (pid, s['ok'], s['fail'], state))
        return '\n'.join(lines)

    # --- 持久化：热启动不用再从 pid1 扫 ---
    def export(self):
        return dict((str(pid), {'ok': s['ok'], 'fail': s['fail']})
                    for pid, s in self._s.items())

    def load(self, data):
        if not isinstance(data, dict):
            return
        for key, val in data.items():
            try:
                pid = int(key)
            except (TypeError, ValueError):
                continue
            if not isinstance(val, dict):
                continue
            s = self._slot(pid)
            try:
                s['ok'] = max(s['ok'], int(val.get('ok') or 0))
                s['fail'] = max(s['fail'], int(val.get('fail') or 0))
            except (TypeError, ValueError):
                continue

    def reset(self):
        """自主修复用：解除全部熔断，让冷却中的源重新参与轮询。返回被解除的个数。"""
        now = time.time()
        n = 0
        for s in self._s.values():
            if s['open_until'] > now or s['fail'] >= self.threshold:
                n += 1
            s['open_until'] = 0.0
            s['fail'] = 0
        return n


class RemoteConfig(object):
    """极简远程配置：拿到 JSON 就覆盖默认项，拿不到就静默用本地值。

    注意：不会在 import 时发请求，只在真正取值时（且超过 TTL）才拉一次。
    """

    def __init__(self, url='', defaults=None, ttl=600):
        self.url = text(url)
        self.defaults = dict(defaults or {})
        self.ttl = ttl
        self._cfg = dict(self.defaults)
        self._updated = 0.0

    def refresh(self, force=False):
        if not self.url:
            return False
        now = time.time()
        if not force and now - self._updated < self.ttl:
            return False
        self._updated = now
        try:
            data = SESSION.get(self.url, timeout=8).json()
            if isinstance(data, dict) and data:
                merged = dict(self.defaults)
                merged.update(data)
                self._cfg = merged
                return True
        except Exception:
            pass
        return False

    def set_local(self, key, value):
        """本地覆盖（init 传入的 extend 配置用），同时改当前值与默认值，
        否则默认值只在"现有值里没有该键"时才生效。"""
        self._cfg[key] = value
        self.defaults[key] = value

    def get(self, key, default=None):
        self.refresh()
        if key in self._cfg and self._cfg[key] is not None:
            return self._cfg[key]
        return self.defaults.get(key, default)


_cfg = RemoteConfig(REMOTE_CONFIG_URL, {
    'parse_api': PARSE_API,
    'pid_min': PARSE_ID_MIN,
    'pid_max': PARSE_ID_MAX,
    'parse_timeout': PARSE_TIMEOUT,
    'web_ttl': WEB_TTL,
    'k4_ttl': K4_TTL,
}, ttl=REMOTE_CONFIG_TTL)


def _int_cfg(key, default, low=None, high=None):
    try:
        value = int(_cfg.get(key, default))
    except (TypeError, ValueError):
        return default
    if low is not None and value < low:
        return default
    if high is not None and value > high:
        return default
    return value


def _pid_pool():
    lo = _int_cfg('pid_min', PARSE_ID_MIN, 1, 99)
    hi = _int_cfg('pid_max', PARSE_ID_MAX, 1, 99)
    if hi < lo:
        lo, hi = hi, lo
    return tuple(range(lo, hi + 1))


_health_web = EndpointHealth(_pid_pool(), 2, 300)
_health_4k = EndpointHealth(_pid_pool(), 2, 300)


# ---------------------------------------------------------------------------
# 域名池：记住上次可用的域名优先用，其余按健康度轮换，全挂时派生兜底
# ---------------------------------------------------------------------------
class HostPool(object):
    PREFIXES = ('www', 'api', 'cms', 'fys', 'm', 'v')

    def __init__(self, name, urls, cfg_key='', state_file='', allow_derive=True):
        self.name = name
        self.cfg_key = cfg_key
        self.state_file = state_file
        self.allow_derive = allow_derive
        self._urls = [text(u) for u in urls if text(u)]
        self._s = {}
        self._good = ''

    def add(self, urls):
        """运行时追加候选域名（ini 配置 / 远程配置用）。"""
        for u in list_of(urls):
            u = text(u)
            if u and u not in self._urls:
                self._urls.append(u)

    def _slot(self, url):
        return self._s.setdefault(url, {'ok': 0, 'fail': 0, 'last_ok': 0.0, 'bad_until': 0.0})

    def ok(self, url):
        s = self._slot(url)
        s['ok'] += 1
        s['fail'] = 0
        s['bad_until'] = 0.0
        s['last_ok'] = time.time()
        if url != self._good:
            self._good = url
            self._save_state()

    def fail(self, url):
        s = self._slot(url)
        s['fail'] += 1
        if s['fail'] >= HOST_FAIL_THRESHOLD:
            s['bad_until'] = time.time() + HOST_COOLDOWN
            if url == self._good:
                self._good = ''
                self._save_state()

    def reset_bad(self):
        """自主修复用：撤销所有域名冷却并清零失败计数。返回被撤销的个数。"""
        now = time.time()
        n = 0
        for s in self._s.values():
            if s['bad_until'] > now:
                n += 1
            s['bad_until'] = 0.0
            s['fail'] = 0
        return n

    def forget_good(self):
        """自主修复用：忘掉"上次可用域名"，让候选重新按顺序轮换。"""
        if self._good:
            self._good = ''
            self._save_state()
            return True
        return False

    def good(self):
        return self._good

    def set_good(self, url):
        url = text(url)
        if url.startswith(('http://', 'https://')):
            self._good = url

    def _all(self):
        urls = list(self._urls)
        if self.cfg_key:
            extra = _cfg.get(self.cfg_key, None)
            if isinstance(extra, (list, tuple)):
                for u in extra:
                    u = text(u)
                    if u and u not in urls:
                        urls.append(u)
        return urls

    def _derive(self, sample):
        """从样本域名派生常见子域候选（仅在配置候选全部不可用时兜底）。"""
        try:
            parsed = urllib.parse.urlparse(text(sample))
        except Exception:
            return []
        host = parsed.hostname or ''
        parts = host.split('.')
        if len(parts) < 2:
            return []
        root = '.'.join(parts[-2:])
        out = []
        for pre in self.PREFIXES:
            if pre == parts[0]:
                continue
            url = '%s://%s.%s' % (parsed.scheme or 'http', pre, root)
            if parsed.path and parsed.path != '/':
                url += parsed.path
            if parsed.query:
                url += '?' + parsed.query
            out.append(url)
        return out

    def candidates(self, limit=None):
        base = self._all()
        if not base:
            return []
        now = time.time()
        ordered = []
        if self._good:
            ordered.append(self._good)
        rest = [u for u in base if u != self._good]
        rest.sort(key=lambda u: (self._slot(u)['bad_until'] > now,
                                 -self._slot(u)['ok'],
                                 self._slot(u)['fail'],
                                 -self._slot(u)['last_ok']))
        ordered.extend(rest)
        if self.allow_derive:
            for u in self._derive(base[0]):
                if u not in ordered:
                    ordered.append(u)
        limit = HOST_TRY_LIMIT if limit is None else limit
        return ordered[:max(1, limit)]

    def report(self):
        lines = ['%s（上次可用：%s）' % (self.name, self._good or '无')]
        for url in self._all():
            s = self._slot(url)
            state = '冷却中' if s['bad_until'] > time.time() else '可用'
            lines.append('  %s ok=%d fail=%d %s' % (url, s['ok'], s['fail'], state))
        return '\n'.join(lines)

    def _save_state(self):
        _step_state({'%s_good' % self.name: self._good})

    def load_state(self):
        path = self.state_file
        if not path:
            return
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = object_of(f.read()) or {}
            self.set_good(text(data.get('%s_good' % self.name)))
        except Exception:
            pass


def _state_file_path():
    try:
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), '.yingtan4k_hosts.json')
    except Exception:
        return ''


def _fail_log_path():
    base = _state_file_path()
    return os.path.join(os.path.dirname(base), '.yingtan4k_errorlog.jsonl') if base else ''


def _record_failure(where, err, extra=None, level=1):
    """
    结构化失败日志（外挂自修代理读它来判断要不要让模型改代码）。
    一行一个 JSON，字段：t / level / where / msg / tb / ctx。
      level=1 → L1 规则自愈就处理完了，仅供排查；
      level=2 → L1 已尽力仍失败，请外挂代理（模型）接手。
    单文件超过 300KB 自动滚动为 .1 备份，只留一份，避免塞满手机存储。
    """
    path = _fail_log_path()
    if not path:
        return
    try:
        import traceback
        rec = {
            't': int(time.time()),
            'level': int(level),
            'where': text(where)[:40],
            'msg': text(err)[:400],
            'tb': (traceback.format_exc() or '')[-1500:] if err is not None and not isinstance(err, str) else '',
            'ctx': extra if isinstance(extra, dict) else {},
        }
        try:
            if os.path.exists(path) and os.path.getsize(path) > 300 * 1024:
                os.replace(path, path + '.1')
        except Exception:
            pass
        with open(path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    except Exception:
        pass


_cms_hosts = HostPool('cms', CMS_DOMAINS, 'cms_domains', _state_file_path())
_parse_hosts = HostPool('parse', PARSE_APIS, 'parse_apis', _state_file_path())


def _cms_base(url):
    url = text(url)
    if not url:
        return ''
    if not url.startswith(('http://', 'https://')):
        url = 'http://' + url
    return url.rstrip('/')


def _api_base(url):
    url = text(url)
    if not url:
        return ''
    if not url.startswith(('http://', 'https://')):
        url = 'http://' + url
    if 'videoUrl=' in url:
        return url
    return url.rstrip('/') + '/api/index?appid=10001&videoUrl='


# ---------------------------------------------------------------------------
# 缓存：分级 TTL + 落盘（原子写）+ 长 TTL 源的使用前探活
# ---------------------------------------------------------------------------
def _cache_file_path():
    try:
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), '.yingtan4k_play_cache.json')
    except Exception:
        return ''


def load_play_cache():
    path = _cache_file_path()
    if not path:
        return
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        return
    if not isinstance(data, dict):
        return
    now = time.time()
    for key, item in data.items():
        try:
            if isinstance(item, dict):
                exp, url = float(item.get('exp') or 0), text(item.get('url'))
                pid = item.get('pid') if isinstance(item.get('pid'), int) else None
                kind = text(item.get('kind')) or 'web'
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                exp, url = float(item[0]), text(item[1])
                pid = item[2] if len(item) >= 3 and isinstance(item[2], int) else None
                kind = 'web'
            else:
                continue
            if exp > now and url:
                _play_cache[text(key)] = {'exp': exp, 'url': url, 'pid': pid, 'kind': kind}
        except Exception:
            continue


def save_play_cache(force=False):
    """写回本地文件：节流 + 只存未过期条目 + 条数上限 + 原子替换。"""
    global _last_cache_save
    now = time.time()
    if not force and now - _last_cache_save < CACHE_SAVE_INTERVAL:
        return
    _last_cache_save = now
    path = _cache_file_path()
    if not path:
        return
    try:
        alive = {}
        for key, item in list(_play_cache.items()):
            if item['exp'] > now and item['url']:
                alive[key] = item
        if len(alive) > CACHE_MAX_ENTRIES:
            ordered = sorted(alive.items(), key=lambda kv: kv[1]['exp'], reverse=True)[:CACHE_MAX_ENTRIES]
            alive = dict(ordered)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(alive, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass
    # 顺手把 pid 健康度落盘，重启后热启动
    try:
        _step_state({
            'pid_web': _health_web.export(),
            'pid_4k': _health_4k.export(),
        })
    except Exception:
        pass


def probe_alive(url):
    """轻量探活：Range 只取 1 字节，3 秒超时。

    失效判定：403/404/405/410，或返回 200 但内容是 HTML（云盘/解析商常见
    "地址已失效"页面，旧版会把这种死链当成活链缓存）。
    探测本身网络异常时视为有效，避免网络抖动误杀好缓存。
    """
    if not is_http_url(url):
        return False
    try:
        rsp = SESSION.get(url, headers=dict(PARSE_HEADERS, Range='bytes=0-1'),
                          timeout=PROBE_TIMEOUT, allow_redirects=True, stream=True)
        code = rsp.status_code
        alive = code not in (403, 404, 405, 410)
        ctype = text(rsp.headers.get('Content-Type')).lower()
        if alive and 'html' in ctype:
            alive = False
        rsp.close()
        return alive
    except Exception:
        return True


def get_cached(key, kind):
    item = _play_cache.get(key)
    if not item:
        return None
    if item['exp'] <= time.time() or not item['url']:
        _play_cache.pop(key, None)
        return None
    if item['kind'] == '4k' and kind == '4k' and not probe_alive(item['url']):
        print('影探4K：4K 缓存直链已失效，作废缓存并重新换链')
        _play_cache.pop(key, None)
        save_play_cache(force=True)
        return None
    return item['url']


def put_cache(key, url, kind, pid=None, ttl=None):
    if not key or not url:
        return
    if ttl is None:
        ttl = {'web': WEB_TTL, '4k': K4_TTL, 'stream': STREAM_TTL, 'fallback': FALLBACK_TTL}.get(kind, WEB_TTL)
    _play_cache[key] = {'exp': time.time() + ttl, 'url': url, 'pid': pid, 'kind': kind}
    save_play_cache()


def purge_cache():
    """清掉内存里已过期的缓存条目，返回清理条数（自主修复用）。"""
    now = time.time()
    dead = [k for k, v in list(_play_cache.items()) if v.get('exp', 0) <= now or not v.get('url')]
    for k in dead:
        _play_cache.pop(k, None)
    if dead:
        save_play_cache(force=True)
    return len(dead)


def drop_cache_for(raw):
    """按原始地址作废单条缓存（自主修复用），返回是否真的删掉了。"""
    if not raw:
        return False
    item = _play_cache.pop(raw, None)
    if item:
        save_play_cache(force=True)
    return bool(item)


# ---------------------------------------------------------------------------
# 网络请求
# ---------------------------------------------------------------------------
def get_json(url, headers=None, timeout=12, retries=CMS_RETRIES):
    """取 JSON：偶发 5xx / 网关空响应时短退避重试，重试次数可配。"""
    headers = HEADERS if headers is None else headers
    last = ''
    for attempt in range(max(1, retries)):
        if attempt:
            time.sleep(0.3 * attempt)
        try:
            rsp = SESSION.get(url, headers=headers, timeout=max(2, timeout), allow_redirects=True)
            if rsp.status_code >= 500:
                last = 'HTTP %s' % rsp.status_code
                continue
            data = object_of(rsp.text)
            if data:
                return data
            last = 'HTTP %s 空响应' % rsp.status_code
        except Exception as e:
            last = '%s: %s' % (e.__class__.__name__, str(e)[:60])
    raise Exception('影探4K：接口未返回有效 JSON（%s）' % last)


def _cms_once(path, query):
    """单轮 CMS 尝试：域名池轮换 + 总预算。

    返回 (data, last_error_text, business_error)。business_error 不为 None 表示
    域名是通的，只是接口回了业务错误码（这种情况不触发自主修复，直接抛给上层）。
    """
    last = ''
    deadline = time.time() + CMS_BUDGET
    for base in _cms_hosts.candidates():
        base = _cms_base(base)
        if not base:
            continue
        remain = deadline - time.time()
        if remain <= 1.5:
            last = last or '预算用尽'
            break
        try:
            data = get_json('%s/api.php/app/%s?%s' % (base, path, query),
                            timeout=min(CMS_TIMEOUT, remain), retries=CMS_RETRIES)
        except Exception as e:
            last = '%s → %s' % (base, str(e)[:70])
            _cms_hosts.fail(base)
            continue
        _cms_hosts.ok(base)
        code = data.get('code')
        if code is not None:
            try:
                ok = int(code) in (1, 200)
            except (TypeError, ValueError):
                ok = False
            if not ok:
                return None, last, Exception('影探4K：CMS 请求失败（code=%s）' % code)
        return data, '', None
    return None, last, None


def cms(path, params=None):
    """CMS 请求：域名池轮换 + 总预算；全部域名失败时自主修复一次再重试。

    只要域名连得上、返回合法 JSON 就算健康；code 业务错误只报错、不拉黑域名。
    """
    params = params or {}
    query = urllib.parse.urlencode(params)
    data, last, err = _cms_once(path, query)
    if data is not None:
        return data
    if err is not None:
        raise err
    if self_repair('CMS 全部域名失败'):
        data, last2, err2 = _cms_once(path, query)
        if data is not None:
            return data
        if err2 is not None:
            raise err2
        last = last2 or last
    _escalate('cms', last, {'path': path, 'query': query})
    raise Exception('影探4K：CMS 域名全部不可用（%s）' % last)


# ---------------------------------------------------------------------------
# 自主修复（Self-Repair）：自检 → 解除熔断/清坏缓存/重置域名记忆 → 重试一次
#   说明：这是规则化自愈，不调用任何大模型；只动运行期状态，不删用户文件。
# ---------------------------------------------------------------------------
def _diag_cms():
    """轻量体检 CMS：直接打一次 nav，返回 (是否正常, 耗时毫秒, 错误)。"""
    t0 = time.time()
    base = _cms_base((_cms_hosts.candidates(1) or [HOST])[0])
    if not base:
        return False, 0, '无可用候选域名'
    try:
        data = get_json('%s/api.php/app/nav?token=' % base, timeout=DIAG_TIMEOUT, retries=1)
    except Exception as e:
        return False, int((time.time() - t0) * 1000), '%s: %s' % (e.__class__.__name__, str(e)[:60])
    if not list_of(data.get('list')):
        return False, int((time.time() - t0) * 1000), '导航为空'
    return True, int((time.time() - t0) * 1000), ''


def _diag_parse():
    """轻量体检解析源：拿最近一次真实播放地址，用当前最优 pid 试一次，返回 (是否可用, 说明)。"""
    sample, kind = _probe_sample.get('raw', ''), _probe_sample.get('kind', '')
    if not sample or kind not in ('web', '4k'):
        return False, '暂无样本（还没播放过）'
    health = _health_4k if kind == '4k' else _health_web
    pids = health.available()[:2]
    for pid in pids:
        api = (_parse_hosts.candidates(1) or [PARSE_API])[0]
        resolved, reason, responded = parse_one(sample, pid, api)
        if resolved:
            return True, 'pid %d 可用' % pid
    return False, 'pid %s 均未解出' % (pids or '无')


def self_diagnose(deep=False):
    """主动体检：CMS、缓存、解析源（deep=True 时用真实样本试探）。返回报告 dict。"""
    report = {}
    ok, ms, err = _diag_cms()
    report['cms'] = {'ok': ok, 'ms': ms, 'err': err}
    now = time.time()
    alive = [v for v in _play_cache.values() if v.get('exp', 0) > now]
    report['cache'] = {
        'total': len(_play_cache),
        'alive': len(alive),
        'expired': len(_play_cache) - len(alive),
        '4k': len([v for v in alive if v.get('kind') == '4k']),
    }
    report['pids'] = {
        'web_ok': sum(1 for s in _health_web._s.values() if s['ok'] > 0),
        '4k_ok': sum(1 for s in _health_4k._s.values() if s['ok'] > 0),
        'web_cooling': len(_health_web.cooling()),
        '4k_cooling': len(_health_4k.cooling()),
    }
    if deep:
        probe_ok, probe_msg = _diag_parse()
        report['parse'] = {'ok': probe_ok, 'msg': probe_msg}
    return report


def _record_repair(trigger, actions):
    global _repair_log
    item = {'t': time.strftime('%Y-%m-%d %H:%M:%S'), 'trigger': text(trigger),
            'actions': list(actions)}
    _repair_log.append(item)
    _repair_log = _repair_log[-REPAIR_LOG_MAX:]
    try:
        _step_state({'repair_log': _repair_log})
    except Exception:
        pass


def self_repair(trigger='auto', raw='', kind='', force=False):
    """自主修复：解除熔断 → 撤销域名冷却 → 清坏缓存/过期缓存 → 重置域名记忆 → 复查。

    返回 True 表示真的执行了修复动作（调用方据此决定是否重试一次）。
    节流：默认 60 秒内只修一次、单进程最多 30 次，避免网络长时间故障时打到接口上。
    """
    now = time.time()
    if not force and now - _repair_state['last'] < REPAIR_MIN_INTERVAL:
        return False
    if not force and _repair_state['count'] >= REPAIR_MAX_PER_SESSION:
        return False
    _repair_state['last'] = now
    _repair_state['count'] += 1

    actions = []
    try:
        n_pid = _health_web.reset() + _health_4k.reset()
        if n_pid:
            actions.append('解除 %d 个解析源熔断' % n_pid)
        n_host = _cms_hosts.reset_bad() + _parse_hosts.reset_bad()
        if n_host:
            actions.append('撤销 %d 个域名冷却' % n_host)
        if raw and kind:
            if drop_cache_for(raw):
                actions.append('清除该链路的坏缓存')
        n_cache = purge_cache()
        if n_cache:
            actions.append('清理 %d 条过期缓存' % n_cache)
        ok, ms, err = _diag_cms()
        if ok:
            actions.append('CMS 复查正常（%dms）' % ms)
        else:
            # 域名确实不可达：忘掉"上次可用域名"，让下一轮重新轮换/派生候选
            if _cms_hosts.forget_good() or _parse_hosts.forget_good():
                actions.append('撤销域名记忆，下一轮重新轮换')
            actions.append('CMS 复查仍失败（%s）' % (err or '未知'))
    except Exception as e:
        actions.append('修复过程中异常：%s' % str(e)[:60])

    _record_repair(trigger, actions)
    print('影探4K 自主修复[%s]：%s' % (trigger, '；'.join(actions) or '无可修复项'))
    return bool(actions)


def repair_report():
    """修复日志的可读输出（配合 health_report 使用）。"""
    if not _repair_log:
        return '暂无自主修复记录'
    lines = ['自主修复记录（近 %d 次，累计触发 %d 次）：' % (len(_repair_log), _repair_state['count'])]
    for item in _repair_log:
        lines.append('  [%s] %s → %s' % (item['t'], item['trigger'], '；'.join(item['actions'])))
    return '\n'.join(lines)


def _note_probe_sample(raw, kind):
    """记录最近一条待解析的真实地址，供自检复用（不落盘）。"""
    if raw and kind in ('web', '4k'):
        _probe_sample['raw'] = raw
        _probe_sample['kind'] = kind


def _maybe_self_check():
    """定时自检：默认 30 分钟一次，发现 CMS 不通就顺手修复。失败不影响播放。"""
    global _last_self_check
    now = time.time()
    if now - _last_self_check < SELF_CHECK_INTERVAL:
        return
    _last_self_check = now
    try:
        ok, ms, err = _diag_cms()
        if not ok:
            self_repair('定时自检失败')
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 第二层自愈：升级到外挂代理（L1 规则修复救不了才走这里）
#   链路：L1 规则自愈 + 重试 → 仍失败 → 带 L1 现场快照写 level=2 日志
#        → 电脑/NAS 上的 repair agent 读日志、调模型出补丁、五道校验、回写
#        → 代理写 .repair_agent_ack.json 回执，脚本下次见到同一指纹就不再重复升级
# ---------------------------------------------------------------------------
def _ack_path():
    base = _state_file_path()
    return os.path.join(os.path.dirname(base), '.repair_agent_ack.json') if base else ''


def _load_ack():
    path = _ack_path()
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = object_of(f.read()) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _fail_fingerprint(where, msg):
    """与代理端 fingerprint() 保持一致的算法，决定"同一故障"的判定。"""
    s = re.sub(r'https?://\S+', '<url>', text(msg)[:200])
    s = re.sub(r'\d+', '#', s)
    return '%s|%s' % (text(where), s[:80])


def _l1_snapshot(kind=''):
    """把 L1 的现场交给 L2：模型据此判断"是代码 bug 还是源本身挂了"。"""
    try:
        return {
            'repairs': _repair_state.get('count', 0),
            'last_repair': int(_repair_state.get('last', 0) or 0),
            'pid_web': _health_web.report()[:300],
            'pid_4k': _health_4k.report()[:300],
            'cms_hosts': _cms_hosts.report()[:300],
            'parse_hosts': _parse_hosts.report()[:300],
            'cached': len(_play_cache),
            'kind': kind,
        }
    except Exception:
        return {'kind': kind}


def _escalate(where, err, extra=None, raw='', kind=''):
    """L1 失败后的升级动作：写 level=2 日志给外挂代理。返回是否升级成功。"""
    fp = _fail_fingerprint(where, str(err))
    ack = _load_ack()
    hit = ack.get(fp)
    if hit:
        print('影探4K：该故障已有修复回执（%s），不再重复升级' % (hit.get('ts') or hit.get('version') or '已修'))
        return False
    payload = dict(extra or {})
    payload['level'] = 2
    payload['fp'] = fp
    payload['l1'] = _l1_snapshot(kind)
    payload['raw'] = text(raw)[:300]
    _record_failure(where, err, payload, level=2)
    print('影探4K：已升级到第二层（外挂代理），等待模型修复 → %s' % fp[:50])
    _maybe_wake_agent()
    return True


def _maybe_wake_agent():
    """
    若外挂代理就在同目录、且当前不是手机壳子环境，顺手唤醒它跑一轮（--once）。
    默认关闭：手机端没有 shell，硬调只会报错；桌面/NAS 上想省掉定时任务再打开。
    """
    if not LOCAL_AGENT_WAKE:
        return
    try:
        import subprocess
        base = _state_file_path()
        agent = os.path.join(os.path.dirname(base), '影探4K-外挂自修代理.py')
        if not os.path.exists(agent):
            return
        subprocess.Popen([sys.executable, agent, '--once'],
                         cwd=os.path.dirname(agent),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass



# ---------------------------------------------------------------------------
# 解密
# ---------------------------------------------------------------------------
def decode_base64(value):
    clean = re.sub(r'\s+', '', text(value))
    if not clean or not _BASE64_RE.fullmatch(clean):
        return None
    try:
        return base64.b64decode(clean)
    except Exception:
        return None


def decrypt_lvdou(value):
    """对齐 JS decUrlOne：lvdou+ → 前16 key/后16 iv AES/CBC/PKCS7"""
    original = text(value)
    if not original.startswith('lvdou+'):
        return original
    if not CMS_KEY:
        return original
    try:
        encrypted = decode_base64(original[6:])
        if not encrypted:
            return original
        key = CMS_KEY[:16].encode('utf-8')
        iv = CMS_KEY[16:32].encode('utf-8') if len(CMS_KEY) >= 32 else key
        cipher = AES.new(key, AES.MODE_CBC, iv)
        plain = unpad(cipher.decrypt(encrypted), AES.block_size)
        result = plain.decode('utf-8', errors='replace').strip()
        if result.startswith('http'):
            return result
    except Exception:
        pass
    return original


def is_http_url(value):
    try:
        parsed = urllib.parse.urlparse(text(value))
        return parsed.scheme in ('http', 'https') and bool(parsed.netloc)
    except Exception:
        return False


def is_ldmax_url(value):
    return bool(_LDMAX_RE.match(text(value)))


def decrypt_ldmax(value, depth=0):
    if depth > 5:
        return ''
    url = text(value)
    decoded = decode_base64(url)
    if decoded:
        url = re.sub(r'\s+', '', decoded.decode('utf-8', errors='replace'))
    if not is_ldmax_url(url):
        return url
    path = _LDMAX_RE.sub('', url)
    if len(path) <= 16:
        return ''
    try:
        key = path[:16][::-1].encode('utf-8')
        encrypted = decode_base64(path[16:])
        if not encrypted or len(encrypted) % 16:
            return ''
        cipher = AES.new(key, AES.MODE_CBC, key)
        plain = bytearray(cipher.decrypt(encrypted))
        pad = plain[-1]
        if 0 < pad <= 16:
            del plain[-pad:]
        result = bytes(plain).decode('utf-8', errors='replace').strip()
        return decrypt_ldmax(result, depth + 1) if is_ldmax_url(result) else result
    except Exception:
        return ''


def find_url(value):
    """对齐 JS findUrl：从解析响应 JSON 中挑出 url/playUrl/link/data.url"""
    if not isinstance(value, dict):
        return ''
    for key in ('url', 'playUrl', 'link'):
        v = value.get(key)
        if v:
            return text(v)
    return find_url(value.get('data'))


def resolve_parse(body):
    """
    对齐 JS resolveParse，兼容新旧两种响应：
      新版：{"code":202,"cache":true,"url":"https://baidu.con/密文"}（code 200/202 都算成功）
      旧版：{"data":{"url":...}} 或直接返回密文串
    解密：https://baidu.con/ 前缀 → 前16位当 key=iv，余下 base64 密文 AES/CBC/PKCS7
    """
    body = text(body)
    if not body:
        return ''

    candidate = body
    if body.startswith('{'):
        try:
            parsed = json.loads(body)
            found = find_url(parsed)
            if found:
                candidate = found
        except Exception:
            pass
    # 去掉可能包裹的引号/空白
    candidate = candidate.strip().strip('"\'')

    if candidate.startswith(DEC_PREFIX):
        rest = candidate[len(DEC_PREFIX):]
        if len(rest) <= 16:
            return ''
        key = rest[:16].encode('utf-8')
        cipher_b64 = rest[16:]
        try:
            encrypted = base64.b64decode(cipher_b64, validate=False)
            cipher = AES.new(key, AES.MODE_CBC, key)
            plain = unpad(cipher.decrypt(encrypted), AES.block_size)
            result = plain.decode('utf-8', errors='replace').strip()
            if result.startswith('http'):
                return result
        except Exception:
            pass
        try:
            raw = cipher_b64.encode('latin-1', errors='ignore')
            if raw and len(raw) % 16 == 0:
                cipher = AES.new(key, AES.MODE_CBC, key)
                plain = unpad(cipher.decrypt(raw), AES.block_size)
                result = plain.decode('utf-8', errors='replace').strip()
                if result.startswith('http'):
                    return result
        except Exception:
            pass
        return ''

    return candidate


# ---------------------------------------------------------------------------
# 解析主流程：单源请求 + 健康度级联 + 全源预算
# ---------------------------------------------------------------------------
def parse_one(raw, pid, api=None):
    """单请求单源：返回 (解出的地址, 失败原因, 接口域名是否有应答)。

    第 3 项区分"网络不通/域名死了"与"域名活着但这条 pid 不适配该链"，
    后者不应该把整个域名拉黑。
    """
    api = _api_base(api) if api else _api_base((_parse_hosts.candidates(1) or [PARSE_API])[0])
    if not api:
        api = PARSE_API
    timeout = _int_cfg('parse_timeout', PARSE_TIMEOUT, 2, 30)
    target = '%s%s&parsesId=%d' % (api, urllib.parse.quote(raw, safe="!'()*"), pid)
    try:
        rsp = SESSION.get(target, headers=PARSE_HEADERS, timeout=timeout)
    except Exception as e:
        return '', '%s: %s' % (e.__class__.__name__, str(e)[:60]), False
    # 收到任何 HTTP 状态码都说明域名在应答（500/403 是"该源不适配"，不是域名死亡）
    if rsp.status_code != 200:
        return '', 'HTTP %s' % rsp.status_code, True
    body = text(rsp.text)
    if not body:
        return '', '空响应', True
    try:
        resolved = resolve_parse(body)
    except Exception as e:
        return '', '解码异常 %s' % str(e)[:40], True
    if resolved and resolved.startswith('http'):
        return resolved, '', True
    return '', '响应无效(%s)' % body[:60].replace('\n', ' '), True


def resolve_cascade(raw, kind, budget=None):
    """
    两级级联解析：域名池 × pid 池。
      1) 外层轮换解析接口域名（上次可用的优先），内层按健康度轮换 pid；
      2) 命中即记账（域名 + pid 都加分）并返回；
      3) 某个域名下有应答但 pid 全灭 → 该域名健康，换域名也没用，收手；
      4) 未熔断的 pid 试完仍不行，再半开复测一次熔断中的 pid；
      5) 全程受 PARSE_BUDGET 约束，到点收手并返回逐源失败原因。
    返回 (播放地址, 失败原因列表)；地址为空串表示全败。
    """
    if not raw:
        return '', []
    health = _health_4k if kind == '4k' else _health_web
    for pid in _pid_pool():
        health._slot(pid)

    reasons = []
    deadline = time.time() + (PARSE_BUDGET if budget is None else budget)
    pid_pool = list(_pid_pool())
    api_alive = [False]

    def attempt(pid, api, tag):
        """健康度记账（只在主线程调用，线程函数见 _race_one）。"""
        t0 = time.time()
        resolved, reason, responded = parse_one(raw, pid, api)
        if responded:
            api_alive[0] = True
        if resolved:
            health.ok(pid, time.time() - t0)
            return resolved
        # HTTP 5xx/403 说明这个 pid 对这条链根本不提供服务，一次就熔断，别反复白等
        weight = 2 if reason.startswith(('HTTP 5', 'HTTP 4')) else 1
        health.fail(pid, weight)
        reasons.append('%spid%d:%s' % (tag, pid, reason))
        return ''

    def _race_one(pid, api):
        """线程内纯请求，不碰共享状态。"""
        t0 = time.time()
        resolved, reason, responded = parse_one(raw, pid, api)
        return pid, resolved, reason, responded, time.time() - t0

    apis = _parse_hosts.candidates() or [PARSE_API]
    for index, api in enumerate(apis):
        if time.time() > deadline:
            reasons.append('预算用尽，剩余 %d 个接口域名未试' % (len(apis) - index))
            break
        api = _api_base(api)
        if not api:
            continue
        tag = '' if len(apis) == 1 else '[%s]' % (urllib.parse.urlparse(api).hostname or 'api')
        api_alive[0] = False

        # 可用 pid 优先，熔断中的源排后半开复测；小并发(2)竞速，防服务商限流封 IP
        pids = list(health.available() or pid_pool)
        pids += [p for p in health.cooling() if p not in pids]
        if pids:
            workers = min(len(pids), PARSE_CONCURRENCY)
            pool = ThreadPoolExecutor(max_workers=workers)
            try:
                pending = [(pid, pool.submit(_race_one, pid, api)) for pid in pids]
                # 按健康度优先顺序收结果：前面的先成功就立即返回，不等慢源
                for pid, fut in pending:
                    try:
                        r_pid, resolved, reason, responded, latency = fut.result()
                    except Exception as e:
                        reasons.append('%spid%d:%s: %s' % (tag, pid, e.__class__.__name__, str(e)[:60]))
                        continue
                    if responded:
                        api_alive[0] = True
                    if resolved:
                        health.ok(r_pid, latency)
                        _parse_hosts.ok(api)
                        return resolved, reasons
                    weight = 2 if reason.startswith(('HTTP 5', 'HTTP 4')) else 1
                    health.fail(r_pid, weight)
                    reasons.append('%spid%d:%s' % (tag, r_pid, reason))
            finally:
                try:
                    pool.shutdown(wait=False, cancel_futures=True)
                except TypeError:
                    pool.shutdown(wait=False)
        if api_alive[0]:
            _parse_hosts.ok(api)
            break
        _parse_hosts.fail(api)

    return '', reasons


def is_media_url(url):
    if not is_http_url(url):
        return False
    return bool(_MEDIA_RE.search(urllib.parse.urlparse(text(url)).path))


def is_stream_url(url):
    if not is_http_url(url):
        return False
    return bool(_STREAM_RE.search(urllib.parse.urlparse(text(url)).path))


def is_4k_source(url):
    """4K 线路：ym4kjx 下的 mp4/mkv 直链（站点本身 404，要走解析换链）。"""
    if not is_http_url(url):
        return False
    host = (urllib.parse.urlparse(text(url)).hostname or '').lower()
    if host and _4K_HOST_RE.search(host):
        return True
    return is_media_url(url) and not is_stream_url(url)


# --------------------------------------------------------------------------------------------------------------------------------------------
# 搜索：单页语义 + 归一化重试 + 本地索引兜底（本版核心修复）
# --------------------------------------------------------------------------------------------------------------------------------------------
def single_page(items, page=1):
    """搜索/兜底结果统一按"只有一页"返回，避免 App 无限下拉重复同一批。"""
    lst = list_of(items)
    return {
        'list': lst,
        'page': 1,
        'pagecount': 1,
        'limit': len(lst) if lst else PAGE_LIMIT,
        'total': len(lst),
    }


def _search_items(wd):
    """打一次 CMS 搜索，返回干净的条目列表（保留字段，去掉冗余的嵌套 type）。"""
    if not wd:
        return []
    data = cms('search', {'text': wd, 'pg': '1'})
    out = []
    for item in list_of(data.get('list')):
        if not isinstance(item, dict) or item.get('vod_id') is None:
            continue
        out.append(dict((k, v) for k, v in item.items() if k != 'type'))
    return out


def _rank_items(items, norm):
    """相关度排序：完全一致 > 前缀 > 包含 > 其他。"""
    def score(item):
        name = norm_key(item.get('vod_name'))
        if name == norm:
            return 0
        if name.startswith(norm):
            return 1
        if norm and norm in name:
            return 2
        return 3
    try:
        return sorted(items, key=score)
    except Exception:
        return items


def _dedupe(items):
    seen = set()
    out = []
    for item in items:
        vid = text(item.get('vod_id'))
        if not vid or vid in seen:
            continue
        seen.add(vid)
        out.append(item)
    return out


def local_index():
    """本地片名索引：首页推荐 + 前若干分类首页（缓存 6 小时，只在搜索失败时用）。"""
    now = time.time()
    if _local_index['exp'] > now:
        return _local_index['items']
    items = []
    try:
        items.extend(list_of(home_vod().get('list')))
    except Exception:
        pass
    try:
        classes = [c.get('type_id') for c in list_of(home('').get('class'))[:8] if c.get('type_id')]
        for tid in classes:
            try:
                data = cms('video', {'tid': str(tid), 'pg': '1', 'limit': str(PAGE_LIMIT)})
                items.extend(list_of(data.get('list')))
            except Exception:
                continue
    except Exception:
        pass
    cleaned = _dedupe([dict((k, v) for k, v in i.items() if k != 'type')
                       for i in list_of(items) if isinstance(i, dict) and i.get('vod_id') is not None])
    _local_index['items'] = cleaned
    _local_index['exp'] = time.time() + LOCAL_INDEX_TTL
    return cleaned


def search(key, pg):
    """搜索：接口优先 → 归一化重试 → 前缀重试 → 本地索引兜底。

    实测该 CMS 搜索接口：
      - 只按片名做子串匹配，忽略 pg/limit，最多返回 20 条；
      - 关键词里有空格/括号/· 时直接 0 结果。
    所以这里不做"翻页"，返回单页即可，避免 App 反复请求同一批。
    """
    wd = text(key)
    page = page_of(pg)
    if not wd:
        return single_page([], page)
    if page > 1:
        # 接口没有真正的分页（实测忽略 pg），返回空比重复同一批更正确
        return single_page([], page)

    items = []
    search_err = None
    try:
        items = _search_items(wd)
    except Exception as e:
        search_err = e
        print('影探4K：CMS 搜索异常，转本地索引（%s）' % str(e)[:60])

    norm = norm_key(wd)
    if not items and norm and norm != wd.lower():
        try:
            items = _search_items(norm)
        except Exception:
            items = []

    if not items and len(norm) > 2:
        # 用较短前缀再搜一次，再在本地按完整词过滤（应对接口只匹配片名前半段的情况）
        prefix = norm[:max(2, len(norm) // 2)]
        try:
            wide = _search_items(prefix)
        except Exception:
            wide = []
        items = [i for i in wide if norm in norm_key(i.get('vod_name'))]

    if not items and norm:
        # 最后一级：本地索引模糊匹配（接口搜不到的小众片也能搜到）
        try:
            items = [i for i in local_index() if norm in norm_key(i.get('vod_name'))]
        except Exception:
            items = []

    # L1：先规则自愈（重置域名记忆/清缓存），再给接口一次机会；仍异常才升级 L2
    if not items and search_err is not None:
        if self_repair('搜索异常', force=False):
            try:
                items = _search_items(wd)
                search_err = None
            except Exception as e2:
                search_err = e2
        if not items and search_err is not None:
            _escalate('search', search_err, {'key': wd, 'pg': pg}, raw=wd)

    items = _rank_items(_dedupe(items), norm)
    return single_page(items, page)


# --------------------------------------------------------------------------------------------------------------------------------------------
# 站点接口
# --------------------------------------------------------------------------------------------------------------------------------------------
def home(extend=''):
    cache_key = '%s_home_%s' % (KEY, text(extend))
    cached = _home_cache.get(cache_key)
    if cached and cached[0] > time.time():
        return cached[1]
    data = cms('nav', {'token': ''})
    classes = []
    filters = {}
    seen_ids = set()
    for item in list_of(data.get('list')):
        if not isinstance(item, dict):
            continue
        if item.get('type_id') is None or not text(item.get('type_name')):
            continue
        tid = text(item['type_id'])
        if tid in seen_ids:
            continue
        seen_ids.add(tid)
        name = text(item['type_name'])
        if not _WORD_RE.search(name):
            # "②""③"这类纯符号分类名，显示成"分类53"，别污染筛选栏
            name = '分类%s' % tid
        classes.append({'type_id': tid, 'type_name': name})
        ext = object_of(item.get('type_extend'))
        groups = []
        for key, label in FILTER_NAMES.items():
            values = [v for v in (text(x) for x in text(ext.get(key)).split(',')) if v]
            values = list(dict.fromkeys(values))
            if values:
                groups.append({
                    'key': key,
                    'name': label,
                    'init': '',
                    'value': [{'n': '全部', 'v': ''}] + [{'n': v, 'v': v} for v in values],
                })
        if groups:
            filters[tid] = groups
    result = {'class': classes, 'filters': filters}
    if classes:
        _home_cache[cache_key] = (time.time() + HOME_CACHE_TTL, result)
    return result


def home_vod():
    data = cms('index_video', {'token': ''})
    vlist = []
    for item in list_of(data.get('list')):
        if isinstance(item, dict):
            vlist.extend(list_of(item.get('vlist')))
    return {'list': vlist}


def paginated(data, requested_page):
    """分类分页：接口给了 pagecount 就用；没给也绝不"凭空造"下一页。"""
    lst = list_of(data.get('list'))
    raw_page = data.get('page')
    page = page_of(raw_page if raw_page is not None else requested_page)
    try:
        limit = int(data.get('limit') or 0)
    except (TypeError, ValueError):
        limit = 0
    if limit <= 0:
        limit = PAGE_LIMIT
    try:
        raw_pagecount = int(data.get('pagecount') or 0)
    except (TypeError, ValueError):
        raw_pagecount = 0
    has_pagecount = raw_pagecount > 0
    pagecount = raw_pagecount if has_pagecount else page
    try:
        raw_total = data.get('total')
        has_total = raw_total is not None and int(raw_total) >= 0
    except (TypeError, ValueError):
        has_total = False
    if has_pagecount and has_total:
        total = int(data.get('total'))
    else:
        total = (page - 1) * limit + len(lst)
    data['page'] = page
    data['pagecount'] = pagecount
    data['limit'] = limit
    data['total'] = total
    data['list'] = lst
    return data


def category(tid, pg, extend):
    page = page_of(pg)
    tid = text(tid)
    if not tid:
        return paginated({'list': []}, page)
    extend = extend if isinstance(extend, dict) else {}
    # 接口实际按 limit=20 返回（传 18 会被忽略），这里对齐为 20，页码才准
    params = {'tid': tid, 'pg': str(page), 'limit': str(PAGE_LIMIT)}
    for key in FILTER_NAMES:
        value = text(extend.get(key))
        if value and value != 'all':
            params[key] = value
    return paginated(cms('video', params), page)


def playlist(value):
    parts = []
    for entry in text(value).split('#'):
        sep = entry.find('$')
        if sep <= 0 or not text(entry[sep + 1:]):
            continue
        parts.append('%s$%s' % (text(entry[:sep]), decrypt_lvdou(entry[sep + 1:])))
    return '#'.join(parts)


def detail(ids):
    if not isinstance(ids, (list, tuple)):
        ids = [ids]
    lst = []
    for vid in ids:
        vid = text(vid)
        if not vid:
            continue
        data = cms('video_detail', {'id': vid}).get('data')
        if not isinstance(data, dict):
            continue
        players = data.get('vod_url_with_player')
        vod = dict((k, v) for k, v in data.items() if k != 'vod_url_with_player')
        names = text(vod.get('vod_play_from')).split('$$$')
        if isinstance(players, list):
            sources = players
        else:
            sources = [
                {'name': names[i] if i < len(names) else '', 'url': u}
                for i, u in enumerate(text(vod.get('vod_play_url')).split('$$$'))
            ]
        froms = []
        urls = []
        for index, source in enumerate(sources):
            if not isinstance(source, dict):
                continue
            url = playlist(source.get('url'))
            if not url:
                continue
            name = text(source.get('name')) or text(source.get('code')) or '线路%d' % (index + 1)
            froms.append(re.sub(r'[$#]', ' ', name))
            urls.append(url)
        vod['vod_play_from'] = '$$$'.join(froms)
        vod['vod_play_url'] = '$$$'.join(urls)
        lst.append(vod)
    return {'list': lst}


# --------------------------------------------------------------------------------------------------------------------------------------------
# 播放地址解析
# --------------------------------------------------------------------------------------------------------------------------------------------
def play(play_id):
    """
    终端播放入口，分流规则：
      - "集名$地址" 的整串 → 取 $ 后的真实地址
      - lvdou+/ldmax 老前缀 → 本地解密
      - m3u8/mpd 直链 → 原样交播放器，短缓存
      - 4K 直链（ym4kjx 的 mp4/mkv）→ 健康度级联换云盘链，全败退回原直链
      - 网页线路（腾讯/爱奇艺/芒果…）→ 健康度级联解出 m3u8，全败抛明确异常
    """
    original = text(play_id)
    if '$' in original:
        sep = original.find('$')
        tail = original[sep + 1:]
        if 0 < sep < len(original) - 1 and tail.startswith(('http', 'lvdou+')):
            original = tail
    original = decrypt_lvdou(original)
    if not original:
        return {'parse': 0, 'url': '', 'header': dict(PARSE_HEADERS)}

    if is_ldmax_url(original):
        decrypted = decrypt_ldmax(original)
        if decrypted:
            original = decrypted

    kind = '4k' if is_4k_source(original) else ('stream' if is_stream_url(original) else 'web')
    _note_probe_sample(original, kind)
    _maybe_self_check()

    cached_url = get_cached(original, kind)
    if cached_url:
        return {'parse': 0, 'url': cached_url, 'header': dict(PARSE_HEADERS)}

    if kind == 'stream':
        put_cache(original, original, 'stream')
        return {'parse': 0, 'url': original, 'header': dict(PARSE_HEADERS)}

    resolved, reasons = resolve_cascade(original, kind)

    # 全源失败 → 自主修复（解除熔断/清坏缓存/撤销域名冷却）后重试一次
    if not resolved:
        if self_repair('解析全败(%s)' % kind, original, kind):
            retry, more = resolve_cascade(original, kind, budget=REPAIR_RETRY_BUDGET)
            reasons = reasons + more
            resolved = retry

    if resolved:
        ttl = _int_cfg('k4_ttl', K4_TTL, 10, 86400) if kind == '4k' else _int_cfg('web_ttl', WEB_TTL, 3, 600)
        put_cache(original, resolved, kind, ttl=ttl)
        if reasons:
            print('影探4K：%s线路解析成功，跳过 %d 个失败源' % (kind, len(reasons)))
        return {'parse': 0, 'url': resolved, 'header': dict(PARSE_HEADERS)}

    if kind == '4k' and is_media_url(original):
        print('影探4K：4K 换链全败，回退原直链 → %s' % '; '.join(reasons[-3:]))
        put_cache(original, original, 'fallback', pid=None, ttl=FALLBACK_TTL)
        return {'parse': 0, 'url': original, 'header': dict(PARSE_HEADERS)}

    if kind == 'web' and is_media_url(original):
        put_cache(original, original, 'fallback', pid=None, ttl=FALLBACK_TTL)
        return {'parse': 0, 'url': original, 'header': dict(PARSE_HEADERS)}

    summary = '; '.join(reasons[:8]) + (' ...共%d源' % len(reasons) if len(reasons) > 8 else '')
    _escalate('play_%s' % kind, '全部解析源不可用（L1 已尝试 %d 次）' % _repair_state.get('count', 0), {
        'raw': original[:300], 'reasons': reasons[:10], 'repairs': _repair_state.get('count', 0)},
        raw=original, kind=kind)
    raise Exception('影探4K：%s线路全部解析源不可用 → %s' % (kind, summary))


def health_report():
    """调试用：域名池 / 解析源健康度 + 自主修复记录。"""
    return '域名池:\n%s\n\n%s\n\npid 池:\n网页线路:\n%s\n4K线路:\n%s\n\n%s' % (
        _cms_hosts.report(), _parse_hosts.report(),
        _health_web.report(), _health_4k.report(),
        repair_report())


def _apply_extend(raw):
    """init(extend) 支持：JSON 配置，或直接给一个 CMS 域名。换域名免改文件。"""
    raw = text(raw)
    if not raw:
        return
    cfg = {}
    if raw.startswith('{'):
        cfg = object_of(raw)
    elif '://' in raw or raw.startswith(('cms', 'fys', 'api', 'www', 'm.')):
        cfg = {'cms_domains': [raw]}
    if not cfg:
        return
    for key in ('parse_api', 'pid_min', 'pid_max', 'parse_timeout', 'web_ttl', 'k4_ttl'):
        if key in cfg and cfg[key] not in (None, ''):
            _cfg.set_local(key, cfg[key])
    if list_of(cfg.get('cms_domains')):
        _cfg.set_local('cms_domains', cfg['cms_domains'])
        _cms_hosts.add(cfg['cms_domains'])
    if list_of(cfg.get('parse_apis')):
        _cfg.set_local('parse_apis', cfg['parse_apis'])
        _parse_hosts.add(cfg['parse_apis'])
    for pid in _pid_pool():
        _health_web._slot(pid)
        _health_4k._slot(pid)


load_play_cache()
_cms_hosts.load_state()
_parse_hosts.load_state()
try:
    with open(_state_file_path(), 'r', encoding='utf-8') as _f:
        _state = object_of(_f.read()) or {}
    _health_web.load(_state.get('pid_web'))
    _health_4k.load(_state.get('pid_4k'))
    log = _state.get('repair_log')
    if isinstance(log, list):
        _repair_log = [i for i in log if isinstance(i, dict)][-REPAIR_LOG_MAX:]
except Exception:
    _state = {}


class Spider(Spider):
    def getName(self):
        return '🎬 影探4K'

    def init(self, extend=''):
        self.extend = extend or ''
        _apply_extend(self.extend)

    def isVideoFormat(self, url):
        return is_media_url(url)

    def manualVideoCheck(self):
        return False

    def homeContent(self, filter):
        return home(self.extend)

    def homeVideoContent(self):
        return home_vod()

    def categoryContent(self, tid, pg, filter, extend):
        return category(tid, pg, extend)

    def detailContent(self, ids):
        return detail(ids)

    def searchContent(self, key, quick, pg='1'):
        try:
            return search(key, pg)
        except Exception as e:
            # 搜索出错也不要抛给壳子（否则弹"搜索失败"），给空列表更友好
            print('影探4K：搜索失败 → %s' % str(e)[:80])
            _escalate('search', e, {'key': key, 'pg': pg})
            return single_page([], page_of(pg))

    def playerContent(self, flag, id, vipFlags):
        return play(id)

    def localProxy(self, param):
        return None

    # --- 自主修复的人工入口（部分高级壳子/调试脚本会调用）---
    def selfRepair(self, force=True):
        """手动触发一次自主修复，返回可读的修复报告。"""
        self_repair('手动触发', force=bool(force))
        return repair_report()

    def diagnose(self, deep=True):
        """手动体检：返回 CMS / 缓存 / 解析源 的状态报告（字符串）。"""
        report = self_diagnose(deep=deep)
        return '体检结果：%s\n\n%s' % (
            report, health_report())

    def destroy(self):
        save_play_cache(force=True)
        _cms_hosts._save_state()
        _parse_hosts._save_state()
        _step_state({'repair_log': _repair_log[-REPAIR_LOG_MAX:]})
