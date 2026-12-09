#fix with gpt-6.1-sol
#edit: 2026-12-09

import base64
import copy
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
import zlib
from urllib.parse import quote, urlsplit

from Crypto.Cipher import AES
from Crypto.PublicKey import ECC
from Crypto.Util.Padding import pad, unpad
from base.spider import Spider

try:
    import requests
    HAS_REQUESTS = True
except Exception:
    HAS_REQUESTS = False

API_HOSTS = [
    "http://103.45.132.22:19987",

]
API_PATH = "/app/bn/v2"
API_URL = API_HOSTS[0] + API_PATH

USER_AGENT = "Dart/3.10 (dart:io)"

APP_VERSION = "2.3.0"
BUILD_NUMBER = "20127"
APP_SIGNATURE = "9D4F0644C51EBE7D9E947A2738407FE35961476A2DB07557A4F62BB7B01A9FE7"
DEVICE_BUILD = "pangu-build-component-system-513739-s9vkd-rlxnj-p3rhm"
PACKAGE_NAME = "com.asjdhjhd.mgd.p5"
VERSION_GUARD_MARKERS = (
    "__v99_",
    "glgl.tv",
    "最新版下载地址",
    "shu.jpg",
)

FALLBACK_PARSERS = {43: {'name': '橘汁TOS4K',
      'url': 'https://jzjxbf.hzhcbkj.cn/imgurl.php?url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': ['tocyyds']},
 42: {'name': '咖啡VIP',
      'url': 'https://coffee.1ljx.com:32000/api/?key=a6e68ade-8d4b-4ef3-8cb3-753a5e01d5fa&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 41: {'name': '橘汁口子',
      'url': 'http://jzjxnb.hzhcbkj.cn/KZNBJX.php?url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 38: {'name': '新咕噜4K',
      'url': 'http://172.247.189.48:7788/dsxt/api.php?user=xt&key=969632c8da19b3ef8c56e5b51011d5e0&j=19227eae77225a30&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 37: {'name': '咕噜4K总接口',
      'url': 'https://xfyvideochandi.online/p.php?id=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 36: {'name': '咖啡全球接口',
      'url': 'https://coffee-api.1ljx.com/api/?key=a6e68ade-8d4b-4ef3-8cb3-753a5e01d5fa&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 33: {'name': '量子去广告',
      'url': 'http://111.170.58.215:7788/qgg.php?zy=lz&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 34: {'name': '暴风去广告',
      'url': 'http://111.170.58.215:7788/qgg.php?zy=bf&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 35: {'name': '非凡去广告',
      'url': 'http://111.170.58.215:7788/qgg.php?zy=ff&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 21: {'name': '花旗官解+切片',
      'url': 'https://api.huaqi.pro/api?key=3e7fb9be17a154b76b04e0ca991dc56f&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 28: {'name': '咕噜金牌',
      'url': 'http://111.170.58.215:4470/api.php?id=',
      'mode': 'json',
      'result_key': 'url',
      'server': False,
      'source_codes': []},
 22: {'name': '咖啡',
      'url': 'https://coffee.1ljx.com:32000/api/?key=a6e68ade-8d4b-4ef3-8cb3-753a5e01d5fa&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 29: {'name': '旋风红果+漫剧',
      'url': 'http://172.247.44.102:7788/dsxt/api.php?user=xt&key=118066f4cea9d46ce2187c136ffc77a6&j=f96409e57ad0db3e&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': False,
      'source_codes': []},
 23: {'name': '咖啡4K',
      'url': 'https://co4k.1ljx.com:32010/api/?key=6db7285d-c228-4cee-918e-67a01ef7c3f8&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 30: {'name': '旋风金牌',
      'url': 'http://111.170.58.215:4470/api.php?id=',
      'mode': 'json',
      'result_key': 'url',
      'server': False,
      'source_codes': []},
 32: {'name': '鲸澜解析',
      'url': 'https://jiexi.jdyx.pro/api/?key=8a94da668d980bae94fbc8dd3fd115ce&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 26: {'name': '熊出没',
      'url': 'https://jf.hxx2023.cc/api?key=Uw5rZokFSAywqcLN&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': False,
      'source_codes': []},
 27: {'name': '咕噜4K',
      'url': 'http://172.247.189.48:7788/dsxt/api.php?user=xt&key=e1234a9df0358c6d78f20721a1b7b055&j=b8582063bca37121&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 25: {'name': '蚂蚁',
      'url': 'https://api.nbyjson.top:7788/api/?key=8LJohkjTZHC2F9ct48&url=',
      'mode': 'json',
      'result_key': 'url',
      'server': True,
      'source_codes': []},
 39: {'name': '橘汁TOS',
      'url': 'http://glgl.hzhcbkj.cn/tos.php?url=',
      'mode': 'json',
      'result_key': 'main_url',
      'server': False,
      'source_codes': []}}

FALLBACK_PLAYERS = {'newxfyun': {'id': 125, 'name': '新咕噜4K', 'parser_ids': [38], 'headers': {}},
 'pylg': {'id': 127, 'name': '极速蓝光', 'parser_ids': [39], 'headers': {}},
 'tocyyds': {'id': 131, 'name': '咕噜4K-2', 'parser_ids': [43], 'headers': {}},
 'JD4K': {'id': 126, 'name': '鲸宝4K', 'parser_ids': [32], 'headers': {}},
 'zydj': {'id': 117, 'name': '短剧2K', 'parser_ids': [29], 'headers': {}},
 'CO4K': {'id': 100, 'name': '菲乐4K', 'parser_ids': [23], 'headers': {'User-Agent': 'CO4K'}},
 'covip': {'id': 130, 'name': '菲乐2K', 'parser_ids': [42], 'headers': {}},
 'jplink': {'id': 113, 'name': '精品2K', 'parser_ids': [28], 'headers': {}},
 'rose': {'id': 97, 'name': '咖啡', 'parser_ids': [22], 'headers': {}},
 'NBY': {'id': 104, 'name': '蚂蚁', 'parser_ids': [25], 'headers': {}},
 'qsvip': {'id': 123, 'name': '神话', 'parser_ids': [26], 'headers': {}},
 'cctv': {'id': 68,
          'name': 'CCTV直播',
          'parser_ids': [],
          'headers': {'UserAgent': 'cctv_app_tv', 'cctv_app_tv': '1234123122'}},
 'zhibo': {'id': 83, 'name': '直播', 'parser_ids': [], 'headers': {'Referer': 'https://www.sztv.com.cn/'}},
 'zhibo2': {'id': 98, 'name': '地方卫视合集', 'parser_ids': [], 'headers': {'Referer': 'https://tv.hoolo.tv/'}},
 'beiyong': {'id': 85, 'name': '备用线路', 'parser_ids': [], 'headers': {}},
 'qiyi': {'id': 52, 'name': '☆奇趣☆', 'parser_ids': [22], 'headers': {}},
 'qq': {'id': 50, 'name': '☆讯飞☆', 'parser_ids': [22], 'headers': {}},
 'youku': {'id': 51, 'name': '☆酷萌☆', 'parser_ids': [22], 'headers': {}},
 'mgtv': {'id': 53, 'name': '☆果汁☆', 'parser_ids': [22], 'headers': {}},
 'bilibili': {'id': 54, 'name': '☆哔狸☆', 'parser_ids': [22], 'headers': {}},
 'dyttm3u8': {'id': 61, 'name': '天堂', 'parser_ids': [13], 'headers': {}},
 'bfzym3u8': {'id': 20, 'name': '暴风', 'parser_ids': [34], 'headers': {}},
 'lzm3u8': {'id': 22, 'name': '量子', 'parser_ids': [33], 'headers': {}},
 'ffm3u8': {'id': 18, 'name': '非凡', 'parser_ids': [35], 'headers': {}}}

FALLBACK_FILTER_OPTIONS = {
    "1": {
        "class": [
            "喜剧",
            "爱情",
            "恐怖",
            "动作",
            "科幻",
            "剧情",
            "战争",
            "警匪",
            "犯罪",
            "动画",
            "奇幻",
            "武侠",
            "冒险",
            "枪战",
            "悬疑",
            "惊悚",
            "经典",
            "青春",
            "文艺",
            "微电影",
            "古装",
            "历史",
            "运动",
            "农村",
            "儿童",
            "网络电影",
            "其他"
        ],
        "year": [
            "2026",
            "2025",
            "2024",
            "2023",
            "2022",
            "2021",
            "2020",
            "2019",
            "2018",
            "2017",
            "2016",
            "2015",
            "2014",
            "2013",
            "2012",
            "2011",
            "2010",
            "2009",
            "2008",
            "2007",
            "2006",
            "2005",
            "2004",
            "2003",
            "2002",
            "2001",
            "2000",
            "1999",
            "1998",
            "1997",
            "1996",
            "1995",
            "1994",
            "1993",
            "1992",
            "1991",
            "1990"
        ],
        "area": [
            "大陆",
            "香港",
            "台湾",
            "美国",
            "法国",
            "英国",
            "日本",
            "韩国",
            "德国",
            "泰国",
            "印度",
            "意大利",
            "西班牙",
            "加拿大",
            "俄罗斯",
            "其他"
        ]
    },
    "2": {
        "class": [
            "纪录",
            "古装",
            "爱情",
            "战争",
            "悬疑",
            "恐怖",
            "科幻",
            "青春",
            "喜剧",
            "家庭",
            "犯罪",
            "动作",
            "奇幻",
            "剧情",
            "历史",
            "经典",
            "乡村",
            "情景",
            "商战",
            "网剧",
            "其他"
        ],
        "year": [
            "2026",
            "2025",
            "2024",
            "2023",
            "2022",
            "2021",
            "2020",
            "2019",
            "2018",
            "2017",
            "2016",
            "2015",
            "2014",
            "2013",
            "2012",
            "2011",
            "2010",
            "2009",
            "2008",
            "2007",
            "2006",
            "2005",
            "2004",
            "2003",
            "2002",
            "2001",
            "2000",
            "1999",
            "1998",
            "1997",
            "1996",
            "1995",
            "1994",
            "1993",
            "1992",
            "1991",
            "1990"
        ],
        "area": [
            "大陆",
            "韩国",
            "香港",
            "台湾",
            "日本",
            "美国",
            "泰国",
            "英国",
            "新加坡",
            "俄罗斯",
            "其他"
        ]
    },
    "3": {
        "class": [
            "选秀",
            "情感",
            "访谈",
            "播报",
            "旅游",
            "音乐",
            "美食",
            "纪实",
            "曲艺",
            "生活",
            "游戏互动",
            "财经",
            "求职",
            "其他"
        ],
        "year": [
            "2026",
            "2025",
            "2024",
            "2023",
            "2022",
            "2021",
            "2020",
            "2019",
            "2018",
            "2017",
            "2016",
            "2015",
            "2014",
            "2013",
            "2012",
            "2011",
            "2010",
            "2009",
            "2008",
            "2007",
            "2006",
            "2005",
            "2004",
            "2003",
            "2002",
            "2001",
            "2000",
            "1999",
            "1998",
            "1997",
            "1996",
            "1995",
            "1994",
            "1993",
            "1992",
            "1991",
            "1990"
        ],
        "area": [
            "大陆",
            "韩国",
            "美国",
            "日本",
            "台湾",
            "香港",
            "泰国",
            "英国",
            "新加坡",
            "俄罗斯",
            "其他"
        ]
    },
    "4": {
        "class": [
            "少儿",
            "亲子",
            "益智",
            "情感",
            "科幻",
            "热血",
            "推理",
            "搞笑",
            "冒险",
            "萝莉",
            "校园",
            "动作",
            "机战",
            "运动",
            "战争",
            "少年",
            "少女",
            "社会",
            "原创",
            "励志",
            "其他"
        ],
        "year": [
            "2026",
            "2025",
            "2024",
            "2023",
            "2022",
            "2021",
            "2020",
            "2019",
            "2018",
            "2017",
            "2016",
            "2015",
            "2014",
            "2013",
            "2012",
            "2011",
            "2010",
            "2009",
            "2008",
            "2007",
            "2006",
            "2005",
            "2004",
            "2003",
            "2002",
            "2001",
            "2000",
            "1999",
            "1998",
            "1997",
            "1996",
            "1995",
            "1994",
            "1993",
            "1992",
            "1991",
            "1990"
        ],
        "area": [
            "大陆",
            "日本",
            "美国",
            "韩国",
            "英国",
            "香港",
            "台湾",
            "泰国",
            "新加坡",
            "其他"
        ]
    },
    "5": {
        "class": [
            "逆袭",
            "甜宠",
            "马甲",
            "都市日常",
            "重生",
            "穿越",
            "亲情",
            "奇幻脑洞",
            "战神归来",
            "系统",
            "穿书",
            "赘婿逆袭",
            "传承觉醒",
            "异能",
            "玄幻仙侠",
            "无敌神医",
            "喜剧",
            "悬疑推理",
            "剧情",
            "打脸虐渣",
            "女性成长",
            "闪婚",
            "家庭伦理",
            "现代言情",
            "奇幻爱情",
            "豪门恩怨",
            "暗恋成真",
            "古风言情",
            "虐恋",
            "追妻",
            "破镜重圆",
            "古风权谋",
            "年代爱情"
        ],
        "year": [
            "2026",
            "2025",
            "2024",
            "2023",
            "2022",
            "2021",
            "2020"
        ]
    },
    "60": {
        "class": [
            "CCTV",
            "地方频道",
            "少儿频道",
            "体育频道",
            "游戏频道",
            "解说频道"
        ]
    }
}

ORDER_OPTIONS = [
    ("月热度", "vod_hits_month"), ("最新更新", "vod_time"),
    ("总热度", "vod_hits"), ("日热度", "vod_hits_day"), ("周热度", "vod_hits_week"),
]

def _page_number(value):
    try:
        return max(1, int(value or 1))
    except (TypeError, ValueError, OverflowError):
        return 1

def _normalise_filters(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return {}
    if not isinstance(value, dict):
        return {}
    result = {}
    for key, aliases in (("class", ("class", "genre")), ("area", ("area", "country")),
                         ("year", ("year",)), ("order", ("order", "sort"))):
        for alias in aliases:
            item = value.get(alias)
            if isinstance(item, (str, int)) and str(item).strip():
                result[key] = str(item).strip()
                break
    allowed_orders = {item[1] for item in ORDER_OPTIONS}
    if result.get("order") not in allowed_orders:
        result.pop("order", None)
    return result

def _category_filters(options):
    filters = []
    for key, name in (("class", "剧情"), ("area", "地区"), ("year", "年份")):
        values = [str(v).strip() for v in options.get(key, []) if str(v).strip() and not str(v).startswith("【")]
        values = list(dict.fromkeys(values))
        if values:
            filters.append({"key": key, "name": name,
                            "value": [{"n": "全部", "v": ""}] + [{"n": v, "v": v} for v in values]})
    filters.append({"key": "order", "name": "排序",
                    "value": [{"n": name, "v": value} for name, value in ORDER_OPTIONS]})
    return filters

def _varint(value):
    if value < 0:
        raise ValueError("negative protobuf varint")
    output = bytearray()
    while value >= 0x80:
        output.append((value & 0x7F) | 0x80)
        value >>= 7
    output.append(value)
    return bytes(output)

def _field_bytes(number, value):
    if isinstance(value, str):
        value = value.encode("utf-8")
    return _varint((number << 3) | 2) + _varint(len(value)) + value

def _field_varint(number, value):
    return _varint(number << 3) + _varint(value)

def _read_varint(data, position):
    value = 0
    shift = 0
    while position < len(data) and shift < 70:
        byte = data[position]
        position += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, position
        shift += 7
    raise ValueError("invalid protobuf varint")

def _parse_fields(data):
    fields = []
    position = 0
    while position < len(data):
        key, position = _read_varint(data, position)
        number, wire = key >> 3, key & 7
        if number == 0:
            raise ValueError("invalid protobuf field zero")
        if wire == 0:
            value, position = _read_varint(data, position)
        elif wire == 1:
            value = data[position:position + 8]
            position += 8
        elif wire == 2:
            size, position = _read_varint(data, position)
            value = data[position:position + size]
            position += size
        elif wire == 5:
            value = data[position:position + 4]
            position += 4
        else:
            raise ValueError(f"unsupported protobuf wire type {wire}")
        if position > len(data):
            raise ValueError("truncated protobuf field")
        fields.append((number, wire, value))
    return fields

def _field_values(data, number, wire=None):
    return [
        value
        for field_number, field_wire, value in _parse_fields(data)
        if field_number == number and (wire is None or field_wire == wire)
    ]

def _field_value(data, number, default=None, wire=None):
    values = _field_values(data, number, wire)
    return values[-1] if values else default

def _protobuf_headers(data, number):
    headers = {}
    for item in _field_values(data, number, wire=2):
        key = _text(_field_value(item, 1, b"", wire=2))
        value = _text(_field_value(item, 2, b"", wire=2))
        if key:
            headers[key] = value
    return headers

def _text(value, default=""):
    if not isinstance(value, bytes):
        return value
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return default

def _packed_varints(data):
    values = []
    position = 0
    while position < len(data):
        value, position = _read_varint(data, position)
        values.append(value)
    return values

def _raw_deflate(data):
    compressor = zlib.compressobj(
        level=9,
        method=zlib.DEFLATED,
        wbits=-15,
        memLevel=8,
        strategy=zlib.Z_RLE,
    )
    return compressor.compress(data) + compressor.flush()

def _derive_key(session_id, shared_x):
    prk = hmac.new(session_id.encode("ascii"), shared_x, hashlib.sha256).digest()
    return hmac.new(prk, b"v2-session\x01", hashlib.sha256).digest()

_P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_P256_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B

def _sec1_export_public(key):
    point = key.public_key().pointQ
    x = int(point.x).to_bytes(32, "big")
    y = int(point.y).to_bytes(32, "big")
    return b"\x04" + x + y

def _sec1_import_public(data):
    raw = bytes(data or b"")
    if len(raw) == 65 and raw[0] == 4:
        x = int.from_bytes(raw[1:33], "big")
        y = int.from_bytes(raw[33:65], "big")
    elif len(raw) == 33 and raw[0] in (2, 3):
        x = int.from_bytes(raw[1:], "big")
        y2 = (pow(x, 3, _P256_P) - 3 * x + _P256_B) % _P256_P
        y = pow(y2, (_P256_P + 1) // 4, _P256_P)
        if (y & 1) != (raw[0] & 1):
            y = _P256_P - y
    else:
        raise ValueError("invalid P-256 SEC1 public key")
    return ECC.construct(curve="P-256", point_x=x, point_y=y)

class _RetryableProtocolError(RuntimeError):
    def __init__(self, message, switch_host=False):
        super().__init__(message)
        self.switch_host = switch_host

def _is_session_error(message):
    text = str(message or "").lower()
    return (
        "session" in text
        and any(word in text for word in ("invalid", "expired", "not found", "missing", "unknown"))
    ) or (
        "会话" in text
        and any(word in text for word in ("失效", "过期", "不存在", "无效"))
    )

class _GuluProtocol:
    def __init__(self, timeout=(3.05, 12)):
        self.timeout = timeout
        self.http = requests.Session() if HAS_REQUESTS else None
        self.session_id = ""
        self.session_key = b""
        self.session_host = ""
        self.bootstrapped = False
        self._request_depth = 0
        self.device_id = secrets.token_hex(8)
        self.request_id = 0
        self.players = {}
        self.parsers = {}
        self.categories = []
        self.filter_options = {}
        self.last_detail_error = ""
        self.last_search_guarded = False
        self.lock = threading.RLock()

        self.api_hosts = list(API_HOSTS)
        self.host_index = 0

    def _host(self):
        return self.api_hosts[self.host_index % len(self.api_hosts)]

    @staticmethod
    def _netloc(url):
        text = str(url or "")
        if "://" in text:
            text = text.split("://", 1)[1]
        return text.split("/", 1)[0]

    def reset_session(self):
        with self.lock:
            self.session_id = ""
            self.session_key = b""
            self.session_host = ""
            self.request_id = 0
            self.bootstrapped = False

    def ensure_ready(self):
        with self.lock:
            if self.session_host and self.session_host != self._host():
                self.reset_session()
            if not self.session_id or not self.bootstrapped:
                self.boot()

    def _post(self, body, header_name, header_value, extra_headers=None):

        if not HAS_REQUESTS:
            raise RuntimeError("当前环境缺少 requests 模块，无法运行新版咕噜咕噜")
        if not self.api_hosts:
            raise RuntimeError("未配置任何后端地址")
        host = self._host()
        headers = {
            "user-agent": USER_AGENT,
            header_name: header_value,
            "content-type": "application/x-protobuf",
            "accept-encoding": "gzip",
            "content-length": str(len(body)),
            "host": self._netloc(host),
        }
        if extra_headers:
            headers.update(extra_headers)
        try:
            resp = self.http.post(
                host.rstrip("/") + API_PATH,
                data=body,
                headers=headers,
                timeout=self.timeout,
                stream=False,
            )
        except requests.exceptions.RequestException as error:
            raise _RetryableProtocolError(
                "请求失败 %s: %s" % (host, error), switch_host=True
            ) from error
        if resp.status_code >= 500:
            raise _RetryableProtocolError(
                "HTTP %s: %s" % (resp.status_code, resp.text[:200]), switch_host=True
            )
        if not 200 <= resp.status_code < 300:
            message = "HTTP %s: %s" % (resp.status_code, resp.text[:200])
            if _is_session_error(resp.text):
                raise _RetryableProtocolError(message)
            raise RuntimeError(message)
        return resp.content

    def handshake(self):
        with self.lock:
            self.reset_session()
            private_key = ECC.generate(curve="P-256")
            public_key = _sec1_export_public(private_key)
            capabilities = _field_varint(1, 1) + _field_varint(2, 0) + _field_varint(3, 1)
            request = (
                _field_bytes(1, public_key)
                + _field_bytes(2, b"1.0.0")
                + _field_bytes(3, capabilities)
            )
            handshake_key = secrets.token_hex(16)
            iv = secrets.token_bytes(16)
            cipher = AES.new(handshake_key.encode("ascii"), AES.MODE_CBC, iv)
            encrypted = base64.b64encode(
                iv + cipher.encrypt(pad(zlib.compress(request, 4), AES.block_size))
            )
            content = self._post(encrypted, "x-handshake-key", handshake_key)
            raw = base64.b64decode(content)
            response_cipher = AES.new(handshake_key.encode("ascii"), AES.MODE_CBC, raw[:16])
            plain = zlib.decompress(unpad(response_cipher.decrypt(raw[16:]), AES.block_size))
            session_id = _field_value(plain, 1, wire=2)
            server_public = _field_value(plain, 2, wire=2)
            if not session_id or not server_public:
                raise RuntimeError("invalid handshake response")
            server_key = _sec1_import_public(server_public)
            shared_point = server_key.pointQ * int(private_key.d)
            shared_x = int(shared_point.x).to_bytes(32, "big")
            self.session_id = session_id.decode("ascii")
            self.session_key = _derive_key(self.session_id, shared_x)
            self.session_host = self._host()
            self.request_id = 0

    def _encrypt(self, data):
        nonce = secrets.token_bytes(12)
        cipher = AES.new(self.session_key, AES.MODE_GCM, nonce=nonce, mac_len=16)
        ciphertext, tag = cipher.encrypt_and_digest(_raw_deflate(data))
        return nonce + ciphertext + tag

    def _decrypt(self, data):
        if len(data) < 28:
            raise ValueError("invalid GCM payload")
        nonce, ciphertext, tag = data[:12], data[12:-16], data[-16:]
        compressed = AES.new(
            self.session_key, AES.MODE_GCM, nonce=nonce, mac_len=16
        ).decrypt_and_verify(ciphertext, tag)
        return zlib.decompress(compressed, -15)

    def request(self, method, payload=b"", scope=3, extra_headers=None):
        with self.lock:
            if not self.api_hosts:
                raise RuntimeError("未配置任何后端地址")

            attempts = 1 if self._request_depth else max(2, len(self.api_hosts))
            self._request_depth += 1
            try:
                for attempt in range(attempts):
                    try:
                        if self.session_host and self.session_host != self._host():
                            self.reset_session()
                        if not self.session_id:
                            self.handshake()
                        if scope != 1 and not self.bootstrapped:
                            self.boot()
                        return self._request_once(method, payload, scope, extra_headers)
                    except _RetryableProtocolError as error:
                        self.reset_session()
                        if attempt + 1 == attempts:
                            raise
                        if error.switch_host:
                            self.host_index = (self.host_index + 1) % len(self.api_hosts)
            finally:
                self._request_depth -= 1

    def _request_once(self, method, payload, scope, extra_headers):
        self.request_id += 1
        request_id = self.request_id
        core = (
            _field_varint(1, request_id)
            + _field_varint(2, scope)
            + _field_varint(3, method)
            + _field_bytes(4, self.device_id)
            + _field_bytes(5, b"")
            + _field_bytes(6, payload)
            + _field_varint(7, int(time.time() * 1000))
        )
        body = _field_varint(1, request_id) + _field_bytes(2, self._encrypt(core))
        content = self._post(
            body, "x-session-id", self.session_id, extra_headers=extra_headers
        )
        encrypted = _field_value(content, 2, wire=2)
        if encrypted is None:
            error = _text(_field_value(content, 3, b"", wire=2))
            if _is_session_error(error):
                raise _RetryableProtocolError(error)
            raise RuntimeError(error or "server rejected request")
        try:
            plain = self._decrypt(encrypted)
        except ValueError as error:
            raise _RetryableProtocolError("响应解密失败，需重新建立会话") from error
        status = _text(_field_value(plain, 3, b"", wire=2))
        if status and status not in ("ok", "success"):
            if _is_session_error(status):
                raise _RetryableProtocolError(status)
            raise RuntimeError(status)
        return plain

    def boot(self):
        with self.lock:
            self.bootstrapped = False
            self._boot()

    def _boot(self):
        now_us = int(time.time() * 1_000_000)
        app = (
            _field_bytes(1, "咕噜咕噜")
            + _field_bytes(2, APP_VERSION)
            + _field_bytes(3, PACKAGE_NAME.encode("utf-8"))
            + _field_bytes(4, APP_SIGNATURE)
            + _field_bytes(5, BUILD_NUMBER)
            + _field_varint(6, now_us)
            + _field_varint(7, now_us)
        )
        device = (
            _field_bytes(1, self.device_id)
            + _field_varint(2, 1)
            + _field_bytes(3, b"15")
            + _field_bytes(4, b"Redmi K50 Ultra")
            + _field_bytes(5, b"Redmi/diting/diting:15/AQ3A.240912.001/OS2.0.215.0.VOACNXM:user/release-keys")
            + _field_bytes(6, b"Redmi")
            + _field_bytes(7, b"qcom")
            + _field_varint(8, 0)
            + _field_bytes(9, b"unknown")
            + _field_bytes(10, DEVICE_BUILD)
            + _field_varint(11, 0)
            + _field_varint(12, 35)
        )
        payload = (
            _field_bytes(1, b"v2")
            + _field_bytes(2, b"android")
            + _field_bytes(3, b"gulu")
            + _field_bytes(4, app)
            + _field_bytes(5, device)
        )
        response = self.request(0, payload, scope=1)
        config = _field_value(response, 4, b"", wire=2)
        if not config:
            raise RuntimeError("初始化响应缺少配置")
        players = {}
        for item in _field_values(config, 4, wire=2):
            code = _text(_field_value(item, 3, b"", wire=2))
            if not code:
                continue
            parser_ids = []
            for number, wire, value in _parse_fields(item):
                if number == 8:
                    if wire == 0:
                        parser_ids.append(value)
                    elif wire == 2:
                        parser_ids.extend(_packed_varints(value))
            players[code] = {
                "id": _field_value(item, 1, 0, wire=0),
                "name": _text(_field_value(item, 4, b"", wire=2)),
                "parser_ids": parser_ids,
                "headers": _protobuf_headers(item, 12),
            }
        parsers = {}
        for item in _field_values(config, 7, wire=2):
            parser_id = _field_value(item, 1, 0, wire=0)
            if parser_id:
                parsers[parser_id] = {
                    "name": _text(_field_value(item, 2, b"", wire=2)),
                    "url": _text(_field_value(item, 3, b"", wire=2)),
                    "mode": _text(_field_value(item, 4, b"", wire=2)),
                    "result_key": _text(_field_value(item, 10, b"url", wire=2)),
                    "server": bool(_field_value(item, 20, 0, wire=0)),
                    "source_codes": [code.strip() for value in _field_values(item, 6, wire=2)
                                     for code in _text(value).split(",") if code.strip()],
                }

        for parser_id, parser in parsers.items():
            for code in parser["source_codes"]:
                if code in players and parser_id not in players[code]["parser_ids"]:
                    players[code]["parser_ids"].append(parser_id)
        if not players:
            raise RuntimeError("初始化配置缺少播放源，请检查接口版本")
        categories = []
        filter_options = {}
        for group in _field_values(config, 12, wire=2):
            for item in _field_values(group, 1, wire=2):
                category_id = str(_field_value(item, 1, 0, wire=0))
                name = _text(_field_value(item, 3, b"", wire=2))
                if category_id == "0" or not name:
                    continue
                categories.append({"id": category_id, "name": name})
                choices = {}
                for option in _field_values(item, 6, wire=2):
                    for number, key in ((1, "class"), (3, "year"), (6, "area")):
                        choices.setdefault(key, []).extend(
                            _text(v) for v in _field_values(option, number, wire=2)
                        )
                filter_options[category_id] = choices
        self.players = players
        self.parsers = parsers
        self.categories = categories
        self.filter_options = filter_options
        self.bootstrapped = True

    def search(self, keyword, page=1, limit=21, category_id="", extend=None):
        self.last_search_guarded = False
        page = _page_number(page)
        selected = _normalise_filters(extend)
        order = selected.get("order", "vod_hits_month")
        filters = _field_bytes(18, order) + _field_varint(19, 1)
        order_enum = {"vod_time": 6, "vod_hits": 8, "vod_hits_day": 9, "vod_hits_week": 10}
        if order in order_enum:
            filters += _field_varint(20, order_enum[order])
        category_id = str(category_id or "").strip()
        if category_id:
            filters += _field_bytes(3, category_id)
        for key, number in (("area", 6), ("class", 8), ("year", 12)):
            if selected.get(key):
                filters += _field_bytes(number, selected[key])
        payload = (
            _field_bytes(1, keyword)
            + _field_varint(2, int(page))
            + _field_varint(3, int(limit))
            + _field_bytes(5, filters)
        )
        response = self.request(61, payload)
        data = _field_value(response, 4, b"", wire=2)
        videos = []
        for message in _field_values(data, 1, wire=2):
            classes = [_text(v) for v in _field_values(message, 17, wire=2)]

            title = _text(_field_value(message, 3, b"", wire=2))
            if any(marker in title.lower() for marker in VERSION_GUARD_MARKERS):
                self.last_search_guarded = True
                continue
            videos.append({
                "vod_id": str(_field_value(message, 1, 0, wire=0)),
                "vod_name": _text(_field_value(message, 3, b"", wire=2)),
                "vod_pic": _text(_field_value(message, 6, b"", wire=2)),
                "vod_remarks": _text(_field_value(message, 11, b"", wire=2)),
                "vod_year": str(_field_value(message, 2, 0, wire=0)),
                "vod_content": _text(_field_value(message, 20, b"", wire=2)),
                "type_name": ",".join(classes),
                "vod_area": _text(_field_value(message, 16, b"", wire=2)),
                "vod_actor": ",".join(_text(v) for v in _field_values(message, 14, wire=2)),
                "vod_director": ",".join(_text(v) for v in _field_values(message, 15, wire=2)),
                "_type": _field_value(message, 4, 0, wire=0),
            })
        page_info = _field_value(data, 2, b"", wire=2)
        result = {
            "videos": videos,
            "page": _field_value(page_info, 1, int(page), wire=0),
            "pagecount": _field_value(page_info, 3, 1, wire=0),
            "limit": _field_value(page_info, 2, int(limit), wire=0),
            "total": _field_value(page_info, 4, len(videos), wire=0),
        }
        if self.last_search_guarded:
            result["error"] = "服务器要求更新咕噜咕噜版本，搜索接口暂不可用"
        return result

    def detail(self, vod_id):
        self.last_detail_error = ""
        payload = (
            _field_varint(1, int(vod_id))
            + _field_bytes(3, APP_VERSION)
            + _field_bytes(4, b"1")
            + _field_varint(5, 1)
        )
        response = self.request(
            62,
            payload,
            extra_headers={"x-player-page-protection": "1"},
        )
        data = _field_value(response, 4, b"", wire=2)
        name = _text(_field_value(data, 5, b"", wire=2))
        guard_text = " ".join(
            [_text(_field_value(data, field, b"", wire=2)) for field in (5, 13, 21)]
            + [
                _text(_field_value(source, 1, b"", wire=2))
                for source in _field_values(data, 75, wire=2)
            ]
        ).lower()
        if any(marker in guard_text for marker in VERSION_GUARD_MARKERS):
            self.last_detail_error = "server_version_guard"
            return None
        if not name or name.startswith("最新版本下载地址") or _field_value(data, 1, 0, wire=0) == 0:
            self.last_detail_error = "invalid_detail"
            return None
        sources = []
        for source in _field_values(data, 75, wire=2):
            code = _text(_field_value(source, 1, b"", wire=2))
            if not code or code.startswith("__v99_"):
                continue
            config = self.players.get(code, {})
            episodes = []
            for episode in _field_values(source, 2, wire=2):
                episode_id = _text(_field_value(episode, 3, b"", wire=2))
                if not episode_id:
                    continue
                episodes.append({
                    "index": _field_value(episode, 1, len(episodes) + 1, wire=0),
                    "id": episode_id,
                    "name": _text(_field_value(episode, 4, b"", wire=2)) or f"第{len(episodes) + 1}集",
                })
            if episodes:
                sources.append({
                    "code": code,
                    "name": config.get("name", code),
                    "parser_id": (config.get("parser_ids") or [0])[0],
                    "parser_ids": list(config.get("parser_ids") or []),
                    "headers": dict(config.get("headers") or {}),
                    "episodes": episodes,
                })
        return {
            "id": str(_field_value(data, 1, vod_id, wire=0)),
            "name": name,
            "pic": _text(_field_value(data, 13, b"", wire=2)),
            "remarks": _text(_field_value(data, 22, b"", wire=2)),
            "content": _text(_field_value(data, 21, b"", wire=2)),
            "classes": [
                _text(value) for value in _field_values(data, 12, wire=2)
            ],
            "area": _text(_field_value(data, 28, b"", wire=2)),
            "year": _text(_field_value(data, 30, b"", wire=2)),
            "sources": sources,
        }

    def play(self, parser_id, play_id):
        payload = _field_varint(1, int(parser_id)) + _field_bytes(2, play_id)
        response = self.request(69, payload)
        data = _field_value(response, 4, b"", wire=2)
        return _text(_field_value(data, 2, b"", wire=2))

class Spider(Spider):
    def __init__(self):
        self.ext = ""
        self.name = "咕噜咕噜"
        self.version_name = APP_VERSION
        self.build_number = BUILD_NUMBER
        self.package = PACKAGE_NAME
        self.api_version = "v2"
        self.ua = USER_AGENT

        self.categories = [
            {"id": "1", "name": "电影"},
            {"id": "2", "name": "电视剧"},
            {"id": "3", "name": "综艺"},
            {"id": "4", "name": "动漫"},
            {"id": "5", "name": "短剧"},
            {"id": "60", "name": "直播"},
        ]
        self.player_config = copy.deepcopy(FALLBACK_PLAYERS)
        self.parser_apis = copy.deepcopy(FALLBACK_PARSERS)
        self.protocol = _GuluProtocol()
        self.last_error = ""
        self.verify_play = False
        self._resolved_urls = set()
        self._cache = {}
        self._cache_lock = threading.RLock()
        self.protocol.players = dict(self.player_config)
        self.protocol.parsers = dict(self.parser_apis)

    def getName(self):
        return "咕噜咕噜"

    def getDependence(self):
        return []

    def setExtendInfo(self, extend):
        self.ext = extend or ""
        self._apply_extend(self.ext)
        return None

    def _apply_extend(self, extend):
        text = str(extend or "")
        hosts = []
        for part in re.split(r"[;\n,]+", text):
            part = part.strip()
            if not part:
                continue
            if "=" in part:
                key, value = part.split("=", 1)
                key, value = key.strip().lower(), value.strip()
                if key == "host" and value:
                    hosts.append(value.rstrip("/"))
                elif key == "verify":
                    self.verify_play = value in ("1", "true", "yes", "on")
            elif part.startswith("http"):
                hosts.append(part.rstrip("/"))
        if hosts:
            with self.protocol.lock:
                previous_host = self.protocol._host()
                self.protocol.api_hosts = list(dict.fromkeys(hosts + self.protocol.api_hosts))
                self.protocol.host_index = 0
                if self.protocol._host() != previous_host:
                    self.protocol.reset_session()
                    with self._cache_lock:
                        self._cache.clear()
                        self._resolved_urls.clear()

    def homeLayout(self):
        return 0

    def init(self, extend=""):
        if not hasattr(self, "protocol") or self.protocol is None:
            self.__init__()
        self.ext = extend or getattr(self, "ext", "") or ""
        self._apply_extend(self.ext)

        self.last_error = ""

    def _cached(self, key, loader, ttl=30):
        with self._cache_lock:
            entry = self._cache.get(key)
            if entry and entry[0] > time.monotonic():
                return copy.deepcopy(entry[1])
        previous_host = self.protocol._host()
        result = loader()

        if result is not None and not result.get("error") and self.protocol._host() == previous_host:
            with self._cache_lock:
                if len(self._cache) >= 64:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[key] = (time.monotonic() + ttl, copy.deepcopy(result))
        return result

    def destroy(self):
        with self.protocol.lock:
            if self.protocol.http is not None:
                self.protocol.http.close()
            self.protocol.reset_session()
        with self._cache_lock:
            self._cache.clear()
            self._resolved_urls.clear()

    def _search(self, keyword, page=1, limit=21, category_id="", extend=None):
        self.last_error = ""
        page = _page_number(page)
        keyword = str(keyword or "").strip()
        category_id = str(category_id or "").strip()
        selected = _normalise_filters(extend)
        args = (keyword, page, limit, category_id)
        try:
            return self._cached(
                ("search", self.protocol._host(), keyword, page, limit, category_id,
                 tuple(sorted(selected.items()))),
                lambda: self.protocol.search(*args, selected) if selected else self.protocol.search(*args),
            )
        except Exception as error:
            self.last_error = "query:%s:%s" % (type(error).__name__, error)
            self.log("[咕噜] " + self.last_error)
            return {
                "videos": [], "page": page, "pagecount": 1,
                "limit": limit, "total": 0, "error": self.last_error,
            }

    def homeContent(self, filter=False):
        categories = self.protocol.categories or self.categories
        options = self.protocol.filter_options or FALLBACK_FILTER_OPTIONS
        result = {
            "class": [
                {"type_id": item["id"], "type_name": item["name"]}
                for item in categories
            ],
            "filters": {item["id"]: _category_filters(options.get(item["id"], {}))
                        for item in categories} if filter else {},
        }
        if getattr(self, "last_error", ""):
            result["msg"] = "初始化异常: " + self.last_error
        return result

    def homeVideoContent(self):
        result = self._search("", 1, 21)
        videos = result.get("videos", [])
        for item in videos:
            item.pop("_type", None)
        response = {"list": videos[:20]}
        if result.get("error"):
            response["msg"] = result["error"]
        return response

    def categoryContent(self, tid, pg, filter, extend):
        page = _page_number(pg)
        category_id = str(tid or "").strip()
        result = self._search("", page, 21, category_id, extend)
        videos = result.get("videos", [])
        for item in videos:
            item.pop("_type", None)
        response = {
            "page": int(result.get("page", page) or page),
            "pagecount": int(result.get("pagecount", 1) or 1),
            "limit": int(result.get("limit", 21) or 21),
            "total": int(result.get("total", len(videos)) or 0),
            "list": videos,
        }
        if result.get("error"):
            response["msg"] = result["error"]
        return response

    def searchContent(self, key, quick, pg="1"):
        page = _page_number(pg)
        result = self._search(key, page, 21)
        for item in result["videos"]:
            item.pop("_type", None)
        response = {
            "list": result["videos"],
            "page": int(result.get("page", page) or page),
            "pagecount": int(result.get("pagecount", 1) or 1),
            "limit": int(result.get("limit", 21) or 21),
            "total": int(result.get("total", len(result["videos"])) or 0),
        }
        if result.get("error"):
            response["msg"] = result["error"]
        return response

    def _detail_id(self, ids):
        pending = [ids]
        while pending:
            value = pending.pop(0)
            if isinstance(value, (list, tuple, set)):
                pending[0:0] = list(value)
                continue
            if isinstance(value, dict):
                for key in ("vod_id", "vodId", "id", "key"):
                    if key in value:
                        pending.insert(0, value[key])
                        break
                continue
            if isinstance(value, bytes):
                value = value.decode("utf-8", "ignore")
            if value is None:
                continue
            text = str(value).strip()
            if not text:
                continue
            if text[:1] in ("[", "{"):
                try:
                    pending.insert(0, json.loads(text))
                    continue
                except (TypeError, ValueError):
                    pass
            if text.isdigit():
                return text
            match = re.search(r"(?:^|[^0-9])(\d{1,12})(?:$|[^0-9])", text)
            if match:
                return match.group(1)
        return ""

    @staticmethod
    def _encode_play_id(raw_id, parser_id, vod_name, episode_index, context=None):

        values = [raw_id, parser_id, vod_name, episode_index]
        if context:

            values.append(context)
        data = json.dumps(
            values, ensure_ascii=False, separators=(",", ":"),
        ).encode("utf-8")
        return "gulu:" + base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")

    @staticmethod
    def _decode_play_id(value):
        text = str(value or "")
        if text.startswith("gulu:"):
            encoded = text[5:]
            values = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
            if not isinstance(values, list) or len(values) not in (4, 5):
                raise ValueError("无效的播放ID")
            raw_id, parser_id, vod_name, episode_index = values[:4]
            return str(raw_id), int(parser_id or 0), str(vod_name), str(episode_index)

        parts = text.rsplit("@", 3)
        if len(parts) == 4:
            try:
                return parts[0], int(parts[1] or 0), parts[2], parts[3]
            except ValueError:
                pass

        parts = text.split("@", 2)
        if len(parts) == 3 and "@" in parts[2]:
            try:
                parser_id = int(parts[1] or 0)
                vod_name, episode_index = parts[2].rsplit("@", 1)
                return parts[0], parser_id, vod_name, episode_index
            except ValueError:
                pass
        return text, 0, "", "1"

    def detailContent(self, ids):
        vod_id = self._detail_id(ids)
        if not vod_id:
            return {"list": [], "msg": "无效的视频ID"}
        try:
            if not hasattr(self, "protocol") or self.protocol is None:
                self.init("")
            detail = self._cached(("detail", self.protocol._host(), vod_id),
                                  lambda: self.protocol.detail(vod_id))
            if not detail:
                result = {"list": []}
                if getattr(self.protocol, "last_detail_error", "") == "server_version_guard":
                    result["msg"] = "服务器要求更新咕噜咕噜版本，详情接口暂不可用"
                else:
                    result["msg"] = "获取详情失败，视频可能已下架"
                return result
            play_from = []
            play_blocks = []
            for source in detail["sources"]:
                episodes = []
                for episode in source["episodes"]:

                    if not source["parser_id"] and not self._is_resolved_url(episode["id"]):
                        continue
                    index = episode["index"] or len(episodes) + 1
                    encoded = self._encode_play_id(
                        episode["id"], source["parser_id"], detail["name"], index,
                        {"code": source["code"], "headers": source.get("headers", {}),
                         "parser_ids": source.get("parser_ids", [])},
                    )
                    episodes.append(f"{episode['name']}${encoded}")
                if episodes:

                    display_name = self._clean_display_name(source["name"])
                    play_from.append(display_name)
                    play_blocks.append("#".join(episodes))
            paired = list(zip(play_from, play_blocks))
            vod = {
                "vod_id": detail["id"],
                "vod_name": detail["name"],
                "vod_pic": detail["pic"],
                "vod_remarks": detail["remarks"],
                "vod_year": detail["year"],
                "vod_content": detail["content"],
                "type_name": ",".join(detail["classes"]),
                "vod_area": detail["area"],
                "vod_actor": "",
                "vod_director": "",
                "vod_play_from": "$$$".join(item[0] for item in paired),
                "vod_play_url": "$$$".join(item[1] for item in paired),
            }
            return {"list": [vod]}
        except Exception as error:
            self.log("[咕噜] detailContent error: %s" % error)
            return {"list": [], "msg": "获取详情失败: %s" % error}

    def _clean_display_name(self, name):
        if not isinstance(name, str) or not name:
            return name or ""

        clean = re.sub(r'[【\[\(（].*?[】\]）)]', '', name)

        clean = re.sub(
            r'\s+(?:HD|VIP|备用|推荐|极速|高清|标清|蓝光|超清|试看|抢先|预告|新版|旧版)\s*$',
            '', clean, flags=re.I
        )

        clean = re.sub(r'\s+', ' ', clean).strip()
        return clean

    def _is_playable_url(self, value):
        if not self._is_resolved_url(value):
            return False
        parsed = urlsplit(value.strip())
        return bool(re.search(r"\.(m3u8|mp4|mkv|flv|ts|mov|avi|webm|mpd)$", parsed.path, re.I)
                    or parsed.path.lower().endswith("/m.php")
                    or re.search(r"(?:^|&)data=", parsed.query))

    @staticmethod
    def _is_resolved_url(value):
        if not isinstance(value, str):
            return False
        try:
            parsed = urlsplit(value.strip())
            return (
                parsed.scheme.lower() in ("http", "https")
                and bool(parsed.hostname)
                and not re.search(r"\.(png|jpg|jpeg|gif|webp|bmp|svg|avif|ico|html?)(?:$|/)", parsed.path, re.I)
            )
        except ValueError:
            return False

    @staticmethod
    def _merge_headers(*groups):
        headers = {}
        for group in groups:
            if isinstance(group, str):
                try:
                    group = json.loads(group)
                except (TypeError, ValueError):
                    continue
            if not isinstance(group, dict):
                continue
            for key, value in group.items():
                if not isinstance(key, str) or not isinstance(value, (str, int, float)):
                    continue
                for old_key in list(headers):
                    if old_key.lower() == key.lower():
                        del headers[old_key]
                headers[key] = str(value)
        return headers

    def _play_config(self, flag, parser_id):

        configs = list(self.protocol.players.items()) + list(self.player_config.items())
        for code, config in configs:
            name = config.get("name", code)
            if flag in (code, name, self._clean_display_name(name)) or (
                code == "pylg" and flag == "极速"
            ):
                return config
        for _code, config in configs:
            if parser_id and parser_id in config.get("parser_ids", []):
                return config
        return {}

    def _extract_play_result(self, value, preferred_key="url"):
        if isinstance(value, str):
            value = value.strip()

            if self._is_resolved_url(value):
                return {"url": value, "header": {}}
            return {}
        if isinstance(value, dict):
            headers = self._merge_headers(value.get("headers"), value.get("header"))
            keys = [preferred_key, "main_url", "url", "play_url", "playUrl", "m3u8", "data", "backup_url"]
            for key in dict.fromkeys(keys):
                if key in value:
                    found = self._extract_play_result(value[key], preferred_key)
                    if found:
                        found["header"] = self._merge_headers(headers, found.get("header"))
                        return found
        elif isinstance(value, (list, tuple)):
            for item in value:
                found = self._extract_play_result(item, preferred_key)
                if found:
                    return found
        return {}

    def _extract_play_url(self, value, preferred_key="url"):
        return self._extract_play_result(value, preferred_key).get("url", "")

    def _external_play(self, parser_id, play_id):
        parser = self.protocol.parsers.get(parser_id, {})
        api_url = str(parser.get("url") or "").strip()
        if not api_url:
            return {}
        encoded = quote(str(play_id), safe="")
        if "{url}" in api_url:
            target = api_url.replace("{url}", encoded)
        elif api_url.endswith("="):
            target = api_url + encoded
        else:

            separator = "" if api_url.endswith(("?", "&")) else ("&" if urlsplit(api_url).query else "?")
            target = api_url + separator + "url=" + encoded
        response = self.fetch(target, headers={"User-Agent": USER_AGENT}, timeout=(3.05, 8))
        if isinstance(response, (dict, list, str)):
            payload = response
        else:
            try:
                if not 200 <= response.status_code < 300:
                    return {}
                try:
                    payload = response.json()
                except (TypeError, ValueError):
                    payload = response.text
            finally:
                response.close()
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except (TypeError, ValueError):
                pass
        return self._extract_play_result(payload, parser.get("result_key") or "url")

    def playerContent(self, flag, id, vipFlags):
        default_headers = {"User-Agent": USER_AGENT}
        try:
            raw_id, parser_id, vod_name, episode_index = self._decode_play_id(id)
            context = {}
            if str(id).startswith("gulu:"):
                encoded = str(id)[5:]
                values = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
                if len(values) == 5 and isinstance(values[4], dict):
                    context = values[4]
        except (TypeError, ValueError):
            return {"parse": 0, "jx": 0, "url": "", "header": default_headers,
                    "msg": "无效的播放ID，请重新打开视频详情"}
        self.last_error = ""
        direct = self._is_playable_url(raw_id) or (not parser_id and self._is_resolved_url(raw_id))
        resolved = {"url": raw_id, "header": {}} if direct else {}
        config = self._play_config(context.get("code") or flag, parser_id)
        if direct and not context and not self.protocol.bootstrapped and config.get("headers"):

            try:
                self.protocol.ensure_ready()
            except Exception:
                pass
            config = self._play_config(flag, parser_id)

        if (parser_id or (raw_id and config)) and (not direct or parser_id in (33, 34)):
            ready = True
            try:
                self.protocol.ensure_ready()
            except Exception as error:
                ready = False
                self.last_error = "init:%s" % type(error).__name__
            config = self._play_config(context.get("code") or flag, parser_id)
            candidates = list(config.get("parser_ids") or []) + [parser_id] + list(context.get("parser_ids") or [])
            for candidate in list(dict.fromkeys(candidates))[:3]:
                if not candidate:
                    continue
                parser = self.protocol.parsers.get(candidate, {})
                result = {}
                if parser and not parser.get("server", True):
                    try:
                        result = self._external_play(candidate, raw_id)
                    except Exception as error:
                        self.last_error = "parse:%s" % type(error).__name__
                result = self._extract_play_result(result)
                if not result and ready:
                    try:
                        result = self._extract_play_result(self.protocol.play(candidate, raw_id))
                    except Exception as error:
                        self.last_error = "play:%s" % type(error).__name__
                if result:
                    resolved = result
                    break
        url = resolved.get("url", "")
        headers = self._merge_headers(default_headers, context.get("headers"),
                                      config.get("headers"), resolved.get("header"))

        if url and self.verify_play:
            try:
                probe = self.protocol.http.head(url, headers=headers, timeout=(3.05, 5), allow_redirects=True)
                try:
                    content_type = (probe.headers.get("Content-Type") or "").lower()
                    if probe.status_code in (404, 410) or (
                        200 <= probe.status_code < 300 and content_type.startswith(("image/", "text/html"))
                    ):
                        url = ""
                finally:
                    probe.close()
            except requests.exceptions.RequestException:
                pass
        if not url:

            official = {"qq": "qq.com", "qiyi": "iqiyi.com", "mgtv": "mgtv.com",
                        "youku": "youku.com", "bilibili": "bilibili.com"}
            try:
                page = urlsplit(raw_id)
                hostname = (page.hostname or "").lower()
                for code, domain in official.items():
                    source = self.protocol.players.get(code) or self.player_config.get(code, {})
                    source_names = (code, source.get("name"), self._clean_display_name(source.get("name", "")))
                    if (context.get("code") == code or flag in source_names) and (
                        page.scheme.lower() in ("http", "https") and (hostname == domain or hostname.endswith("." + domain))
                    ):
                        return {"parse": 1, "jx": 1, "url": raw_id, "header": headers,
                                "msg": "上游解析暂无结果，已交由播放器解析官方页面"}
            except ValueError:
                pass
            return {"parse": 0, "jx": 0, "url": "", "header": headers,
                    "msg": "此线路未返回有效播放地址，请切换极速蓝光、天堂或非凡"}
        self.last_error = ""
        with self._cache_lock:
            if len(self._resolved_urls) >= 128:
                self._resolved_urls.pop()
            self._resolved_urls.add(url)
        result = {"parse": 0, "jx": 0, "url": url, "header": headers}
        if vod_name:
            try:
                proxy_base = self.getProxyUrl().split("?", 1)[0]
            except (AttributeError, TypeError):
                proxy_base = "http://127.0.0.1:9978/proxy"
            result["danmaku"] = (proxy_base + "?do=appdanmu&vodName=" + quote(vod_name, safe="")
                                  + "&vodIndex=" + quote(episode_index, safe="") + "&vodUrl=")
        return result

    def isVideoFormat(self, url):

        with self._cache_lock:
            return self._is_playable_url(url) or url in self._resolved_urls

    def manualVideoCheck(self):
        return False

    def proxy(self, params):
        return self.localProxy(params)

    def localProxy(self, params):

        if not isinstance(params, dict):
            return [400, "text/plain; charset=utf-8", "无效的代理参数", {}]
        url = str(params.get("url") or "").strip()
        if not self._is_resolved_url(url):
            return [400, "text/plain; charset=utf-8", "无效的媒体地址", {}]
        headers = self._merge_headers({"User-Agent": USER_AGENT}, params.get("headers"), params.get("header"))
        return {"url": url, "header": headers,
                "type": "m3u8" if re.search(r"\.m3u8$", urlsplit(url).path, re.I) else ""}
