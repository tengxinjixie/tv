# coding: utf-8
# 西饭短剧（独立站源）· TVBox / FongMi Python 站源
# 提取自多平台聚合短剧 JS 中的「西饭」平台逻辑。
# 接口链路（全部实测验证）：
#   分类  /xifan/drama/portalPage
#   详情  /xifan/drama/getDuanjuInfo → result.episodeList[].playUrl
#   播放  playUrl 为官方 302 链，直连可播（实测 206 真 MP4）
#   搜索  /xifan/search/getSearchList
# 规范（与实测搜索正常的瓜子.py 逐项对齐）：
#   直接 from base.spider import Spider；class Spider(Spider)；带 __init__；
#   searchContent(self, key, quick, pg=1) 整数默认；返回 dict，分页 9999/999999。

import json
import re
import ssl
import time
import urllib.parse
import urllib.request
from base.spider import Spider

UA = 'okhttp/3.12.11'
HOST = 'https://xifan-api-cn.youlishipin.com'
HEADERS_D = {
    'User-Agent': UA,
    'content-type': 'application/json; charset=utf-8',
    'Accept-Encoding': 'identity',
}
REQ_ID_SUFFIX = 'aa498144140ef297'
PAGE_SIZE = 30
# 搜索必须带 app 参数：不带时服务端只回“相关推荐”，关键词基本命不中，TVBox 端表现为搜不到
SEARCH_EXTRA = ('&appId=drama&pageID=page_search&version=2001001'
                '&androidVersionCode=28&teenMode=false&userBaseMode=false')
_TAG_RE = re.compile(r'</?tag>', re.I)


def _clean_title(s):
    """带 app 参数搜索时服务端会塞 <tag>高亮</tag>，不去掉会显示成标签并破坏关键词匹配"""
    return _TAG_RE.sub('', str(s or '')).strip()

CATEGORIES = [
    {'type_id': '61', 'type_name': '精选推荐'},
    {'type_id': '44', 'type_name': '都市'},
    {'type_id': '48', 'type_name': '热门短剧'},
    {'type_id': '56', 'type_name': '精选片库'},
    {'type_id': '62', 'type_name': '上新剧场'},
]


_CTX = None
_OPENER = None


def _ssl_ctx():
    """TVBox 内置 Python 常没有 CA 根证书，证书校验会直接失败，这里不校验"""
    global _CTX
    if _CTX is None:
        try:
            c = ssl.create_default_context()
            c.check_hostname = False
            c.verify_mode = ssl.CERT_NONE
            _CTX = c
        except Exception:
            _CTX = ssl._create_unverified_context()
    return _CTX


def _opener():
    global _OPENER
    if _OPENER is None:
        handlers = []
        try:
            handlers.append(urllib.request.HTTPSHandler(context=_ssl_ctx()))
        except Exception:
            pass
        _OPENER = urllib.request.build_opener(*handlers)
    return _OPENER


def _get(url, timeout=15):
    req = urllib.request.Request(url, headers=HEADERS_D)
    try:
        r = _opener().open(req, timeout=timeout)
    except Exception:
        # 兜底：个别 ROM 的 HTTPSHandler 不接受 context 参数
        r = urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx())
    return json.loads(r.read().decode('utf-8', 'ignore'))


def _request_id():
    return '%d%s' % (int(time.time()), REQ_ID_SUFFIX)


def _duanju_items(j):
    out = []
    for el in (j.get('result') or {}).get('elements') or []:
        dj = el.get('duanjuVo')
        if dj and dj.get('duanjuId'):
            out.append(dj)
            continue
        for c in el.get('contents') or []:
            dj = c.get('duanjuVo')
            if dj and dj.get('duanjuId'):
                out.append(dj)
    return out


def _portal(category_id, page):
    url = ('%s/xifan/drama/portalPage?reqType=aggregationPage&offset=%d'
           '&categoryId=%s&categoryNames=&quickEngineVersion=-1&scene='
           '&categoryVersion=1&density=1.5&pageID=page_theater&version=2001001'
           '&androidVersionCode=28&requestId=%s&appId=drama&teenMode=false'
           '&userBaseMode=false') % (HOST, (page - 1) * PAGE_SIZE,
                                     urllib.parse.quote(str(category_id)),
                                     _request_id())
    return _duanju_items(_get(url))


def _to_vod(d):
    total = d.get('total') or ''
    status = d.get('updateStatus')
    remark = ('%s集 完结' % total) if status == 'over' else ('更新至%s集' % total)
    return {
        'vod_id': '%s@%s' % (d.get('duanjuId'), urllib.parse.quote(d.get('source') or '')),
        'vod_name': _clean_title(d.get('title')) or '未知',
        'vod_pic': d.get('coverImageUrl') or '',
        'vod_remarks': remark,
    }


# 分类目录本地索引：搜索接口搜不准时用它兜底（分类页就是首页在用的那条链路，必然可用）
_INDEX = {'ts': 0.0, 'items': []}
INDEX_TTL = 600
INDEX_PAGES = 2


def _fetch_page(cat_page):
    cat, page = cat_page
    try:
        return _portal(cat, page)
    except Exception:
        return []


def _catalog_index(force=False):
    now = time.time()
    if not force and _INDEX['items'] and (now - _INDEX['ts']) < INDEX_TTL:
        return _INDEX['items']
    tasks = [(c['type_id'], p) for c in CATEGORIES for p in range(1, INDEX_PAGES + 1)]
    out, seen = [], set()
    chunks = []
    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=5) as ex:
            chunks = list(ex.map(_fetch_page, tasks))
    except Exception:
        chunks = [_fetch_page(t) for t in tasks]
    for chunk in chunks:
        for d in chunk:
            key = d.get('duanjuId')
            if key and key not in seen:
                seen.add(key)
                out.append(d)
    if out:
        _INDEX['items'] = out
        _INDEX['ts'] = now
    return _INDEX['items']


class Spider(Spider):
    def __init__(self):
        self.name = '西饭短剧'

    def getName(self):
        return self.name

    def init(self, extend='', *args, **kwargs):
        pass

    def isVideoFormat(self, url):
        return True

    def isTextFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    # 各分支调用时传的参数个数不一致（2~5 个），统一用 *args 兜住，避免多传一个就直接 TypeError 被吞掉
    def homeContent(self, filter=False, *args, **kwargs):
        return {'class': list(CATEGORIES), 'filters': {}}

    def homeVideoContent(self, *args, **kwargs):
        videos = []
        try:
            videos = [_to_vod(d) for d in _portal('61', 1)[:12]]
        except Exception:
            pass
        return {'list': videos}

    # ---------------------------------------------------------------- 分类
    def categoryContent(self, tid=None, pg=1, filter=None, extend=None, *args, **kwargs):
        try:
            page = max(1, int(str(pg).strip() or 1))
        except Exception:
            page = 1
        videos = []
        try:
            videos = [_to_vod(d) for d in _portal(tid, page)]
        except Exception:
            pass
        return {
            'list': videos,
            'page': page,
            'pagecount': page if not videos else page + 1,
            'limit': PAGE_SIZE,
            'total': len(videos),
        }

    # ---------------------------------------------------------------- 搜索
    # 逐字对齐瓜子.py：pg=1 整数默认；返回 dict；分页字段 9999/999999
    @staticmethod
    def _safe_page(pg):
        """框架搜索第一页可能传 None/''/'0' 等非数字，统一归一到 >=1 的整数。"""
        try:
            p = int(pg)
        except (TypeError, ValueError):
            p = 1
        return p if p >= 1 else 1

    def searchContent(self, key='', quick=0, pg=1, *args, **kwargs):
        videos = []
        page = self._safe_page(pg)
        # 自检开关：搜索框输入 !!selftest，能出下面这条就说明客户端确实调用了本源的搜索
        if str(key).strip() == '!!selftest':
            return {'list': [{'vod_id': 'diag@', 'vod_name': '【西饭】搜索已调用 OK',
                              'vod_pic': '', 'vod_remarks': '自检通过'}],
                    'page': 1, 'pagecount': 1, 'limit': 1, 'total': 1}
        reason = ''
        try:
            url = ('%s/xifan/search/getSearchList?reqType=search&offset=%d'
                   '&keyword=%s&quickEngineVersion=-1&scene=&requestId=%s%s'
                   % (HOST, (page - 1) * PAGE_SIZE, urllib.parse.quote(str(key)),
                      _request_id(), SEARCH_EXTRA))
            videos = [_to_vod(d) for d in _duanju_items(_get(url))]
        except Exception as e:
            reason = type(e).__name__

        k = str(key).strip().lower()
        if k:
            hit = [v for v in videos if k in v['vod_name'].lower()]
            if not hit:
                # 接口只回“相近推荐”时标题不含关键词，客户端会直接过滤成空白；
                # 这里再用分类目录做本地匹配兜底（分类页与首页同一条链路，必然可用）
                try:
                    hit = [_to_vod(d) for d in _catalog_index()
                           if k in (_clean_title(d.get('title')) or '').lower()]
                except Exception as e:
                    reason = reason or type(e).__name__
            videos = hit[:PAGE_SIZE] if hit else videos

        if not videos and reason:
            videos = [{'vod_id': 'diag@', 'vod_name': '【西饭】搜索失败：%s' % reason,
                       'vod_pic': '', 'vod_remarks': '点开看诊断'}]
        # 该接口不吃 offset（第二页与第一页相同），只给一页，别再报 9999 页
        return {'list': videos, 'page': page,
                'pagecount': page, 'limit': PAGE_SIZE, 'total': len(videos)}

    def searchContentPage(self, key='', quick=0, pg=1, *args, **kwargs):
        # 部分框架搜索入口是 searchContentPage，统一转发
        return self.searchContent(key, quick, pg)

    def localProxy(self, params=None, *args, **kwargs):
        return None

    # ---------------------------------------------------------------- 详情
    def detailContent(self, ids=None, *args, **kwargs):
        vid = str(ids[0]) if ids else ''
        duanju_id, _, source = vid.partition('@')
        source = urllib.parse.unquote(source)
        vod = {'vod_id': vid, 'vod_name': '加载失败', 'vod_pic': '',
               'vod_remarks': '', 'vod_content': '',
               'vod_play_from': '西饭短剧', 'vod_play_url': ''}
        try:
            url = ('%s/xifan/drama/getDuanjuInfo?duanjuId=%s&source=%s'
                   % (HOST, urllib.parse.quote(duanju_id), urllib.parse.quote(source)))
            result = (_get(url).get('result') or {})
            eps = [e for e in (result.get('episodeList') or []) if e.get('playUrl')]
            if eps:
                play = '#'.join(
                    '%s$%s' % (e.get('index') or (i + 1), e.get('playUrl') or '')
                    for i, e in enumerate(eps))
                total = result.get('total') or len(eps)
                status = result.get('updateStatus')
                vod = {
                    'vod_id': vid,
                    'vod_name': _clean_title(result.get('title')) or '未知',
                    'vod_pic': result.get('coverImageUrl') or '',
                    'vod_remarks': ('%s集 完结' % total) if status == 'over'
                                   else ('更新至%s集' % total),
                    'vod_content': result.get('desc') or '',
                    'vod_play_from': '西饭短剧',
                    'vod_play_url': play,
                }
        except Exception:
            pass
        return {'list': [vod]}

    # ---------------------------------------------------------------- 播放
    def playerContent(self, flag='', id='', vipFlags=None, *args, **kwargs):
        return {
            'parse': 0,
            'playUrl': '',
            'url': str(id or ''),
            'header': {'User-Agent': UA},
        }
